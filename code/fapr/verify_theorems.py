"""Reproducible property checks. Run python -B code/fapr/verify_theorems.py.

Default counts are fixed before inspection. An assertion stops at the first
counterexample. --smoke measures one declared 128-robot, 800-task repair.
"""
from __future__ import annotations

import argparse
import copy
from collections import Counter
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path
import platform
import random
import sys
import time

if __package__ in (None,""):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from fapr.causal_bounds import public_bounds, obs_started, graph
from fapr.frontiers import LEX, choose_backend, exposure, frontier_problem, solve_exact, solve_fast, PARETO_ALPHAS
from fapr.instances import make_instance, TOPOLOGIES
from fapr.repair import METHODS, plan_repair
from fapr.simulator import (base_plan, commit, digest, observe, phase_clock, public_instance, replay,
                            resources, run_rolling_episode, simulate, transaction)
from fapr.stability_radius import stability_radius, adversarial_weights


def reference():
    return json.loads(gzip.decompress((Path(__file__).parent/"tests/legacy_reference.json.gz").read_bytes()))


def verify_legacy():
    ref = reference()
    counts = Counter()
    for name,a in ref["inputs"].items():
        for t,h in zip((0.,a["trigger_time"],None),ref["states"][name]):
            assert digest(simulate(a,until=t))==h,name
            counts["engine_states"] += 1
        s = simulate(a,until=a["trigger_time"])
        for i,h in ref["commits"][name]:
            c = dict(s["plan"])
            if i is not None:
                c[i] = dict(c[i],priority=-100.)
            assert digest(commit(a,s,c,1.))==h,(name,i)
            counts["engine_commits"] += 1
        generated = make_instance(a["seed"],a["nrobots"],len(a["tasks"]),a["load"])
        assert digest(simulate(a))==digest(simulate(generated)),name
        counts["generators"] += 1
    for case,c in ref["candidates"].items():
        a = ref["inputs"][case.split("/")[1]]
        candidate = {int(i):v for i,v in c.items()}
        cache = {}
        for source in ("frozen","recorded"):
            for latency,schedule,method,expected in ref[source][case]:
                key = latency,schedule,tuple(expected["locks"])
                if key not in cache:
                    cache[key] = replay(a,candidate,key[2],latency,schedule)
                row = cache[key]
                for field,v in expected.items():
                    assert row[field]==v,(case,source,method,key,field,row[field],v)
                counts[source+"_rows"] += 1
    return dict(counts,discrepancies=0)


def _families(vertices,edges):
    return [frozenset(c) for k in range(len(vertices)+1) for c in itertools.combinations(vertices,k)
            if all(set(c)&e for e in edges)]


def _random_edges(rng,v):
    return [frozenset(rng.sample(v,rng.randint(1,min(5,len(v))))) for _ in range(rng.randint(1,len(v)+2))]


def structural(d,e,u):
    direct,equivalent = _families(u,d),_families(u,e)
    criterion = all(any(x<=y for x in d) for y in e)
    assert criterion==(set(direct)==set(equivalent))
    assert all(frozenset([r]) in e for r in u)==(equivalent==[frozenset(u)])
    a = min(map(len,direct))
    b = min(map(len,equivalent))
    assert (a==b)==any(len(s)==a for s in equivalent)
    for edge in e:
        if not any(x<=edge for x in d):
            w = {r:len(u)+1 if r in edge else 1 for r in u}
            assert min(sum(w[r] for r in s) for s in direct)<min(sum(w[r] for r in s) for s in equivalent)
            break


def verify_solvers(backend, n=120):
    from fapr.tests.rational_lp import lp_threshold
    abstract = reference()["structural"]
    for row in abstract:
        structural(list(map(frozenset,row["direct_edges"])),list(map(frozenset,row["equivalent_edges"])),row["U"])
    worst_ratio = 1.
    largest_radius_error = 0.
    rng = random.Random(708511)
    boundary = Counter()
    for seed in range(n):
        v = list(range(rng.randint(4,8)))
        edges = _random_edges(rng,v)
        extra = _random_edges(rng,v)
        weights = {r:rng.randint(1,9) for r in v}
        jobs = {j:(e,rng.randint(0,9)/2) for j,e in enumerate(extra)}
        structural(edges,edges+extra,v)
        covers = _families(v,edges)
        pure = min(sum(weights[r] for r in s) for s in covers)
        for alpha in (LEX,0.,math.inf,PARETO_ALPHAS[seed%6]):
            def score(s):
                w = sum(weights[r] for r in s)
                g = sum(x for e,x in jobs.values() if e&s)
                if alpha==LEX:
                    return w,g
                return (g,w) if math.isinf(alpha) else (w+alpha*g,)
            oracle = min(map(score,covers))
            for charges in (jobs,{}):
                exact = solve_exact(edges,weights,charges,alpha,backend)
                raw = solve_exact(edges,weights,charges,alpha,backend,kernel=False)
                if charges:
                    assert score(exact.locks)==oracle and score(raw.locks)==oracle,(seed,alpha,oracle,exact)
                else:
                    assert exact.cost==raw.cost==pure
        approx = solve_fast(edges,weights)
        freq = max(sum(r in e for e in edges) for r in v)
        ratio = approx.cost/pure
        assert ratio <= min(max(map(len,edges)),sum(1/i for i in range(1,freq+1)))+1e-12
        worst_ratio = max(worst_ratio,ratio)
        # Independent exhaustive and oracle calculations on unconditioned
        # families include mixed optima, unbounded radii and positive premiums.
        args = edges,edges+extra,weights
        a = stability_radius(*args,backend="br",algorithm="enumerate")
        b = stability_radius(*args,backend=backend)
        assert (a["rho_one"],a["premium"])==(b["rho_one"],b["premium"])
        c = stability_radius(*args,backend="br",algorithm="piecewise")
        diff = 0. if a["radius"]==b["radius"]==c["radius"] else max(abs(a["radius"]-b["radius"]),abs(c["radius"]-b["radius"]))
        assert diff<1e-9,(seed,a,b)
        largest_radius_error = max(largest_radius_error,diff)
        boundary["infinite" if math.isinf(a["radius"]) else "zero_radius" if a["radius"]==0 else
                 "beyond_min_weight" if a["beyond_min_weight"] else "interior"] += 1
        # A separate constructed cohort has guaranteed interior switch points
        # (independent positive weights, redundant extra covering constraints).
        # This tests both sides on every case, without discarding cap cases.
        pairs = list(zip(v[::2],v[1::2]))
        direct = [frozenset(pair) for pair in pairs]
        eq = direct + [frozenset([x]) for x,y in pairs[:rng.randint(1,len(pairs))]]
        for x,y in pairs:
            weights[x] = rng.randint(12,36)
            weights[y] = weights[x]+rng.randint(1,8)
        if len(v)%2:
            weights[v[-1]] = 10
        args = direct,eq,weights
        a = stability_radius(*args,backend="br",algorithm="enumerate")
        b = stability_radius(*args,backend=backend)
        expected = min((weights[y]-weights[x])/2 for x,y in pairs if frozenset([x]) in eq)
        diff = max(abs(a["radius"]-b["radius"]),abs(b["radius"]-expected))
        assert diff<1e-9 and b["rho_one"] and b["witness"] is not None,(seed,a,b)
        largest_radius_error = max(largest_radius_error,diff)
        for delta,positive in ((-1e-5,False),(1e-5,True)):
            w = adversarial_weights(weights,b["witness"],expected+delta)
            # Use an independent all-subset oracle for perturbed premiums.
            best = lambda family:min(math.fsum(w[r] for r in s) for s in _families(v,family))
            premium = best(eq)-best(direct)
            assert (premium>1e-10)==positive,(seed,delta,premium,b)
        # In this cohort an outsider loses a positive coordinate before the
        # first tie. Check the closed-box LP, exact clipped roots, full-family
        # ratios, and the production oracle independently, plus strict witnesses.
        d=[frozenset((0,2)),frozenset((1,2))]
        e=d+[frozenset([2])]
        ww={0:rng.randint(1,3),1:rng.randint(17,41),2:rng.randint(2,8)}
        ext=frozenset((0,1))
        eqsets=_families(range(3),e)
        ref=float(lp_threshold(ext,eqsets,[ww[r] for r in range(3)]))
        assert ref>min(ww.values())
        for algorithm,engine in (("enumerate","br"),("piecewise","br"),("oracle",backend)):
            out=stability_radius(d,e,ww,backend=engine,algorithm=algorithm)
            error=abs(out["radius"]-ref)
            assert error<1e-9,(seed,algorithm,out,ref)
            largest_radius_error=max(largest_radius_error,error)
        for delta,positive in ((-1e-5,False),(1e-5,True)):
            pert=adversarial_weights(ww,ext,ref+delta)
            assert min(pert.values())>0
            cost=lambda family:min(sum(pert[r] for r in s) for s in _families(range(3),family))
            assert (cost(e)-cost(d)>1e-10)==positive
    return dict(abstract_boundary_inputs=len(abstract),random_structural=n,kernel_problems=8*n,
                random_radius=n,interior_radius=n,clipped_rational_LP=n,adversarial_perturbations=4*n,
                radius_max_absolute_difference=largest_radius_error,random_radius_outcomes=dict(boundary),
                approx_cases=n,worst_observed_ratio=worst_ratio,discrepancies=0)


def generated(seed):
    K = 2+seed%3
    return make_instance(291001+seed,3*K,18+seed%9,K=K,topology=TOPOLOGIES[seed%5],
                         travel_enabled=bool((seed//3)%2),load=("dense","sparse")[seed%2],
                         uncertainty=("delay_only","two_sided")[(seed//2)%2])


def verify_execution(backend, n=540):
    counts = Counter()
    stale_witnesses = []
    for seed in range(n):
        a = generated(seed)
        original = simulate(a)
        order = sorted(original["finished"],key=lambda i:(original["finished"][i],i))
        triggers = [a["trigger_task"]]
        if seed%2:
            triggers.append(order[3*len(order)//4])
        latency = (0.,.35,1.,2.)[seed%4]
        episode = run_rolling_episode(a,"fapr_safe",triggers,latency,2,backend=backend,neighbor_limit=8)
        counts["episodes"] += 1
        counts["multi_trigger_episodes" if len(episode["transactions"])>1 else "single_trigger_episodes"] += 1
        old = base_plan(a)
        for idx,row in enumerate(episode["transactions"]):
            public = public_instance(a,old)
            obs = row["observations"]
            starts,ends = public_bounds(public,obs)
            occupancy_starts,_ = public_bounds(public,obs,include_resource_occupancy=True)
            mission_starts,mission_ends = public_bounds(public,obs,earliest_reassignment=row["t_dec"]+3*latency)
            # The old team/station incidence is valid up to replacement. Also
            # check every task in the uninterrupted old-plan counterfactual.
            prior = simulate(a,until=row["trigger_time"]) if idx==0 else simulate(
                a,until=row["trigger_time"],resume=released)
            old_rollout = simulate(a,resume=prior)
            next_commit = next((r["lease_release"] for r in episode["transactions"][idx:] if r["committed"]),math.inf)
            for i in old:
                assert mission_starts[i]<=episode["state"]["started"][i]+1e-9,(seed,i,"mission start")
                assert mission_ends[i]<=episode["state"]["finished"][i]+1e-9,(seed,i,"mission finish")
                assert starts[i]<=episode["state"]["started"][i]+1e-9 and ends[i]<=episode["state"]["finished"][i]+1e-9
                counts["realized_mission_task_bounds"] += 1
                assert starts[i] <= old_rollout["started"][i]+1e-9,(seed,i,"old start")
                assert ends[i] <= old_rollout["finished"][i]+1e-9,(seed,i,"old finish")
                counts["old_plan_task_bounds"] += 1
                if episode["state"]["started"][i]<next_commit or i in obs_started(obs):
                    assert starts[i]<=episode["state"]["started"][i]+1e-9,(seed,i,"actual")
                    counts["realized_epoch_start_bounds"] += 1
                # Cross-epoch check on the realized mission, measured separately.
                if occupancy_starts[i]>episode["state"]["started"][i]+1e-9:
                    counts["stale_occupancy_exceptions"] += 1
                    stale_witnesses.append(dict(seed=seed,task=i,old_bound=occupancy_starts[i],
                            actual_start=episode["state"]["started"][i],next_commit=next_commit))
            assert row["status"]!="ABORTED",(seed,idx,row)
            counts["safe_"+row["status"].lower()] += 1
            changed = row["changed_tasks"]
            assert all(starts[i]>row["t_prot"] and i not in obs_started(obs) for i in changed)
            released,rep = transaction(a,prior,row["proposed_plan"],row["locks"],latency)
            if row["committed"]:
                old = row["proposed_plan"]
                new_public = public_instance(a,old)
                fresh = [observe(a,released,old[row["trigger"]]["team"][0])]
                new_starts,_ = public_bounds(new_public,fresh)
                until = next((r["lease_release"] for r in episode["transactions"][idx+1:]
                              if r["committed"]),math.inf)
                for i,actual_start in episode["state"]["started"].items():
                    if actual_start<until:
                        assert new_starts[i]<=actual_start+1e-9,(seed,i,"new plan epoch")
                        counts["post_commit_fresh_bounds"] += 1
            assert rep["status"]==row["status"]
        if seed>=min(330,n):
            continue
        state = simulate(a,until=a["trigger_time"])
        old = state["plan"]
        public = public_instance(a,old)
        obs = [observe(a,state,r) for r in range(seed%min(4,a["nrobots"])+1)]
        pending = sorted(set(old)-obs_started(obs))
        rng = random.Random(seed+511)
        edits = rng.sample(pending,min(len(pending),rng.randint(1,4)))
        # Include comparable edited pairs when available.
        if edits and seed%2:
            children = [j for j in pending if edits[0] in a["tasks"][j]["preds"]]
            edits += children[:1]
        proposal = dict(old)
        for i in edits:
            proposal[i] = dict(old[i],priority=-i-10.)
        t = state["time"]
        clock = phase_clock(t,latency)
        args = public,old,proposal,obs,clock["protect"],clock["prepare"]
        U = set().union(*(resources(public,old,i) for i in edits))
        rows = {}
        for kind in ("old_edge","direct","prec_direct","causal_eq"):
            if kind=="old_edge":
                locks = U
            else:
                p = frontier_problem(kind,*args)
                locks = solve_exact(**p,backend=backend).locks
            _,r = transaction(a,state,proposal,locks,latency,finish=True)
            rows[kind] = r
            success = r["committed"]
            expected = len(locks)*(r["t_prepare"]-r["t_prot"])+int(success)*2*latency*len(r["participants"])
            assert abs(r["RT_hold_all"]-expected)<1e-8 and abs(r["RT_acct"]-r["RT_hold_L"])<1e-8
            counts["lock_integral_checks"] += 1
        assert rows["direct"]["status"]==rows["prec_direct"]["status"],seed
        counts["direct_"+rows["direct"]["status"].lower()] += 1
        for field in ("trace_sha256","deadline_events_sha256","status","makespan","sum_completion_times"):
            assert rows["old_edge"][field]==rows["causal_eq"][field],(seed,field)
        counts["direct_prec_pairs"] += 1
        counts["old_causal_trace_pairs"] += 1
    assert counts["safe_committed"]>0,counts
    return dict(counts,valid_epoch_violations=0,stale_bound_witnesses=stale_witnesses)


def smoke(backend):
    tic = time.perf_counter()
    instance = make_instance(20261130,128,800,K=4,topology="spatial_warehouse",uncertainty="two_sided")
    created = time.perf_counter()
    result = run_rolling_episode(instance,"fapr_safe",latency=1.,backend=backend)
    row = result["transactions"][0]
    episode_seconds = time.perf_counter()-created
    # A separate, predeclared fixed candidate exercises a real CDFP and commit
    # even if online joint repair prefers leaving the incumbent unchanged.
    state = simulate(instance,until=instance["trigger_time"])
    public,old = public_instance(instance,state["plan"]),state["plan"]
    obs = row["observations"]
    prot,prepare = row["t_prot"],row["t_prepare"]
    starts,_ = public_bounds(public,obs)
    edits = [i for i in old if i not in obs_started(obs) and starts[i]>prot][:12]
    assert len(edits)==12
    proposal = dict(old)
    for i in edits:
        proposal[i] = dict(old[i],priority=-100.-i)
    nominal = simulate(dict(public,actual_durations=[t["duration"] for t in public["tasks"]]))
    gamma = exposure(public,nominal,prot,prepare)
    p = frontier_problem("da_direct",public,old,proposal,obs,prot,prepare,gamma=gamma)
    tic_solve = time.perf_counter()
    exact = solve_exact(**p,backend=backend,kernel=False)
    elapsed = time.perf_counter()-tic_solve
    final,receipt = transaction(instance,state,proposal,exact.locks,1.,finish=True)
    assert receipt["committed"] and final["complete"]
    return dict(robots=128,tasks=800,roles=4,seed=20261130,topology=instance["topology"],
                build_seconds=created-tic,episode_seconds=episode_seconds,
                fixed_safe_candidate=dict(edits=len(edits),locks=len(exact.locks),cover_edges=len(p["edges"]),
                    collateral_tasks=len(p["collateral"]),solver_seconds=elapsed,status=receipt["status"],
                    trace_sha256=receipt["trace_sha256"]),
                status=row["status"],evaluated=row["policy"]["candidates_evaluated"],
                events=len(result["state"]["events"]),makespan=result["makespan"],trace_sha256=result["trace_sha256"])


def verify_observations(backend):
    checks=0
    nonempty=Counter()
    for seed in range(8):
        a=generated(seed)
        state=simulate(a,until=a["trigger_time"])
        other=copy.deepcopy(a)
        for i in range(len(a["tasks"])):
            if i not in state["finished"]:
                other["actual_durations"][i]+=17+i
        new_state=simulate(other,until=state["time"])
        pub=public_instance(a)
        other_pub=public_instance(other)
        obs=[observe(a,state,r) for r in range(3)]
        new_obs=[observe(other,new_state,r) for r in range(3)]
        assert (pub,obs)==(other_pub,new_obs)
        for method in METHODS:
            if method=="oracle_ref":
                continue
            params=a["trigger_task"],state["time"],1.,method
            c,l,h=plan_repair(pub,obs,*params,backend=backend,neighbor_limit=4)
            c2,l2,h2=plan_repair(other_pub,new_obs,*params,backend=backend,neighbor_limit=4)
            assert (c,l,h["input_hash"])==(c2,l2,h2["input_hash"]),(seed,method)
            checks+=1
            if l:
                nonempty[method]+=1
    assert nonempty["fapr_safe"] and nonempty["fapr_risk"]
    return dict(policy_pairs=checks,nonempty_selections=dict(nonempty),discrepancies=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend",choices=["auto","br","milp"],default="auto")
    parser.add_argument("--smoke",action="store_true")
    parser.add_argument("--output",type=Path,help="write the final JSON evidence")
    args = parser.parse_args()
    backend = choose_backend(args.backend)
    tic = time.perf_counter()
    report = dict(backend=backend,python=platform.python_version())
    package = Path(__file__).resolve().parent
    sources = sorted(package.glob("*.py"))+sorted((package/"tests").glob("*.py"))
    sources.append(package/"tests/legacy_reference.json.gz")
    report["source_sha256"] = {str(p.relative_to(package)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    if backend=="milp":
        import pulp
        report["pulp_version"] = pulp.__version__
    for key,fn in (("legacy",verify_legacy),("execution",lambda:verify_execution(backend)),
                   ("optimization",lambda:verify_solvers(backend)),("A4",lambda:verify_observations(backend))):
        start = time.perf_counter()
        report[key] = dict(fn(),seconds=time.perf_counter()-start)
        print(json.dumps({key:report[key]},sort_keys=True),flush=True)
    if args.smoke:
        report["smoke"] = smoke(backend)
    report["total_seconds"]=time.perf_counter()-tic
    if args.output:
        args.output.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(report,sort_keys=True),flush=True)


if __name__=="__main__":
    main()

