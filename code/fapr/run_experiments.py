"""FAPR computational campaign. One atomic JSON checkpoint per independent job; 16 serial-CBC workers."""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import csv
import gzip
import hashlib
import itertools
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import platform
import random
import sys
import time

os.environ["OMP_NUM_THREADS"]="1"
os.environ["OPENBLAS_NUM_THREADS"]="1"
if __package__ in ("",None):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fapr.causal_bounds import obs_started
from fapr.frontiers import (LEX, _dual, _greedy, canonical_cover, exposure, frontier_problem,
                            solve_exact, solve_fast)
from fapr.instances import make_instance, TOPOLOGIES
from fapr.repair import METHODS, _focus, _forecast_instance, _neighbors
from fapr.simulator import (base_plan, digest, observe, phase_clock, public_instance, resources,
                            run_rolling_episode, simulate, transaction)
from fapr.stability_radius import adversarial_weights, stability_radius

STUDIES=["exp1_frontier_hierarchy","exp2_closed_loop_rolling","exp3_uncertainty_robustness",
         "exp4_scalability_solvers","exp5_stability_radius","exp6_mechanism_trace"]
SCALES=[(8,50),(16,100),(32,200),(64,400)]
GRID=(0,1,2,3,5)
PARETO=(.1,.5,1.,5.,20.)
FIXED=("no_lease","old_edge","static_eq","causal_eq","lex_direct","prec_direct","da_direct")
ROBUST=("no_repair","no_lease","old_edge","static_eq","causal_eq","da_direct","fapr_risk","fapr_safe")
ROOT=Path(__file__).resolve().parents[2]
OUT=None
INPUT=None
ARCHIVE=None
VERSION=None


def dump(path,obj):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n")
    os.replace(tmp,path)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def prepare_archive(output):
    """Copy the exact archived candidates and verify their original serialization hashes."""
    p=ROOT/"results"
    source_files={}
    def read(path):
        source_files[str(path.relative_to(ROOT))]=sha(path)
        return json.loads(path.read_text())
    legacy=read(p/"cross_latency/data/candidates.json")
    classes=read(p/"cross_latency/data/ties_latency3.json")
    ranges={(r["instance"],r["source"]):r for r in classes}
    cases={}
    for group,records in (("original",legacy),("fresh",[read(f) for f in sorted((p/"fresh_instances/candidates").glob("*.json"))])):
        for r in records:
            name=r["instance"]
            path=(p/"base_20261011/inputs"/name if group=="original" else p/"fresh_instances/inputs"/(name+".json"))
            inst=read(path)
            assert sha(path)==r["instance_sha256"]
            cand={int(k):v for k,v in r["candidate"].items()}
            sep=None if group=="original" else (",",":")
            assert hashlib.sha256(json.dumps(cand,sort_keys=True,separators=sep).encode()).hexdigest()==r["candidate_sha256"]
            key=group+"-"+r["source"]+"-"+Path(name).stem
            cases[key]=dict(instance=inst,candidate=cand,source=r["source"],cohort=group,
                            original_name=name,original_sha256=r["instance_sha256"],
                            original_candidate_sha256=r["candidate_sha256"],
                            complete_class=ranges.get((name,r["source"])))
    assert len(cases)==96 and len(classes)==48 and all(r["exhaustive"] for r in classes)
    dump(output,dict(cases=cases,source_sha256=source_files))


def jobs(study,archive):
    if study in (0,4):
        for key,r in sorted(archive.items()):
            if study==0 or r["cohort"]=="original":
                yield dict(key=key,kind="legacy")
        for si,(n,m) in enumerate(SCALES):
            for k,load,seed in itertools.product((2,3,4),("dense","sparse"),range(1001,1006)):
                top=TOPOLOGIES[(seed-1001+si+k-2)%5]
                ix=((si*3+k-2)*2+int(load=="sparse"))*5+seed-1001
                yield dict(key=f"generated-{n}-{k}-{load}-{seed}",kind="generated",scale=n,tasks=m,K=k,
                           load=load,seed=seed,topology=top,sweep=ix%4==0)
    elif study in (1,2):
        for top in TOPOLOGIES:
            for n,m in (SCALES[1:3] if study==1 else [SCALES[1]]):
                for seed in (range(2001,2011) if study==1 else range(3001,3007)):
                    for regime in (["delay_only"] if study==1 else ["delay_only","two_sided","miss_05","miss_10","miss_20","miss_30"]):
                        latencies=GRID if study==1 and n==16 and seed<=2005 else (3,)
                        for latency in latencies:
                            yield dict(key=f"{top}-{n}-{seed}-{regime}-l{latency}",topology=top,scale=n,tasks=m,
                                       K=(2+(seed-2001)%3) if study==1 else 3,load="dense",seed=seed,
                                       regime=regime,latency=latency)
    else:
        for n,m in [(4,20)]+SCALES+[(96,600),(128,800),(200,1000)]:
            for top,seed in itertools.product(("random_dag","spatial_warehouse"),range(4001,4011)):
                k=2+(seed-4001)%3
                yield dict(key=f"{top}-{n}-{seed}",topology=top,scale=n,tasks=m,K=k,load="dense",seed=seed)


def build(spec,uncertainty="delay_only"):
    return make_instance(spec["seed"],spec["scale"],spec["tasks"],K=spec["K"],topology=spec["topology"],
                         load=spec["load"],uncertainty=uncertainty)


def fixed_input(spec):
    if spec.get("kind")=="legacy":
        r=ARCHIVE[spec["key"]]
        a=r["instance"]
        c={int(i):v for i,v in r["candidate"].items()}
    else:
        a=build(spec)
        c=None
    s=simulate(a,until=a["trigger_time"])
    public=public_instance(a,s["plan"])
    old=s["plan"]
    obs=[observe(a,s,old[a["trigger_task"]]["team"][0])]
    nominal=_forecast_instance(public,obs)
    forecast=simulate(nominal)
    if c is None:
        eligible={i for i in old if i not in obs_started(obs) and forecast["started"][i]>s["time"]}
        focus=_focus(public,forecast,a["trigger_task"],eligible,12)
        at=simulate(nominal,until=s["time"])
        candidates=list(_neighbors(public,old,focus,s["time"],forecast,24))
        # Fixed-bundle studies condition on an attempted multi-task edit. Choose
        # the best public blind forecast among nonempty multi-task alternatives,
        # including ones worse than the incumbent. Closed-loop runs may abstain.
        multi=[x for x in candidates if sum(x[i]!=old[i] for i in x)>=2]
        def score(x):
            st=simulate(nominal,resume=at,plan=x)
            return st["makespan"],math.fsum(st["finished"].values())
        c=min(multi or candidates,key=score) if candidates else old
    return a,s,public,obs,forecast,c


def problem_data(data,lat):
    a,s,p,obs,f,c=data
    clock=phase_clock(s["time"],lat)
    prep,prot=clock["prepare"],clock["protect"]
    gamma=exposure(p,f,prot,prep)
    args=p,s["plan"],c,obs,prot,prep
    problems={kind:frontier_problem(kind,*args,gamma=gamma) for kind in
              ("direct","prec_direct","static_eq","causal_eq","causal_eq_certified","causal_direct","da_direct")}
    return problems


def collateral(locks,problem):
    return math.fsum(g for e,g in problem["collateral"].values() if e & set(locks))


def choose(method,problems,data,alpha=LEX):
    a,s,p,obs,f,c=data
    if method=="no_lease":
        return set()
    if method=="rescue_pause":
        return set().union(*(resources(p,s["plan"],i) for i in set(c)-obs_started(obs)))
    if method=="old_edge":
        return set(problems["direct"]["weights"])
    if method=="lex_direct":
        # B&R uses the exact frozen cardinality/lexical tie convention.
        return canonical_cover(problems["direct"]["edges"],problems["direct"]["weights"],"br")
    return solve_exact(**problems[method],alpha=alpha).locks


def metadata(spec,a):
    return dict(case=spec["key"],seed=a["seed"],scale=a["nrobots"],tasks=len(a["tasks"]),
                K=len(a.get("role_groups",[0,1])),topology=a.get("topology","random_dag"),
                load=a.get("load","dense"),instance_hash=digest(a))


def fixed_study(spec):
    data=fixed_input(spec)
    a,s,p,obs,f,c=data
    original=spec["kind"]=="legacy"
    src=ARCHIVE[spec["key"]] if original else {}
    latencies=(0,1,2,3) if original else GRID if a["nrobots"] in (16,32) else (3,)
    labels=list(FIXED)+(["causal_eq_certified"] if original else ["rescue_pause"])
    pareto=original or spec["sweep"]
    rows=[]
    md=dict(metadata(spec,a),cohort=src.get("cohort","generated"),source=src.get("source","LNS"),
            candidate_hash=digest(c),changed_tasks=sum(row!=s["plan"][i] for i,row in c.items()))
    for lat in latencies:
        probs=problem_data(data,lat)
        peers=[r for r in range(a["nrobots"]) if r!=obs[0]["robot"]][:(a["nrobots"]+1)//2]
        batch=max(1,(len(peers)+3)//4)
        rounds=[peers[j*batch:(j+1)*batch] for j in range(4)]
        block=[]
        for name,method,alpha in [(m,m,LEX) for m in labels]+(
              [(f"da_alpha_{v:g}","da_direct",v) for v in PARETO] if pareto else []):
            tic=time.perf_counter()
            L=choose(method,probs,data,alpha)
            ms=(time.perf_counter()-tic)*1000
            _,r=transaction(a,s,c,L,lat,finish=True,query_rounds=rounds)
            block.append(dict(md,latency=lat,method=name,alpha=alpha if method=="da_direct" else None,
                        status=r["status"],committed=int(r["committed"]),attempts=int(r["status"]!="NO_CHANGE"),
                        locks=len(L),lease_set=sorted(L),RT_acct=r["RT_acct"],RT_hold_all=r["RT_hold_all"],
                        makespan=r["makespan"],sum_completion=r["sum_completion_times"],messages=r["messages"],
                        disruption=collateral(L,probs["da_direct"]),solver_ms=ms,trace_hash=r["trace_sha256"],
                        window_rows=len(probs["causal_eq"]["edges"]),static_rows=len(probs["static_eq"]["edges"])))
        reference=next(row for row in block if row["method"]=="old_edge")
        for row in block:
            row["trace_matches_old"]=int(row["trace_hash"]==reference["trace_hash"])
        assert next(r for r in block if r["method"]=="causal_eq")["trace_matches_old"]==1
        rows+=block
    return dict(rows=rows,candidate=c,original_evidence={k:src.get(k) for k in
                ("original_name","original_sha256","original_candidate_sha256")} if original else None)


def mission_input(spec,study):
    regime=spec["regime"]
    a=build(spec,"delay_only" if regime=="delay_only" else "two_sided")
    nominal=simulate(dict(a,actual_durations=[t["duration"] for t in a["tasks"]]))
    order=sorted(nominal["finished"],key=lambda i:(nominal["finished"][i],i))
    ranks=(.15,.35,.55,.75) if study==1 else (.2,.45,.7)
    triggers=[order[math.ceil(q*len(order))-1] for q in ranks]
    for i in triggers:
        a["actual_durations"][i]=max(a["actual_durations"][i],1.25*a["tasks"][i]["duration"])
    if regime.startswith("miss_"):
        rng=random.Random(39301+spec["seed"])
        ids=list(range(len(order))); rng.shuffle(ids)
        for i in ids[:round(len(order)*int(regime[-2:])/100)]:
            a["actual_durations"][i]=a["tasks"][i]["d_min"]*rng.uniform(.85,.95)
    return a,triggers


def record_episode(a,triggers,method,latency,*,focus_limit=12):
    from unittest.mock import patch
    from contextlib import ExitStack
    from fapr import repair,frontiers
    solver_seconds=0.
    def timed(fn):
        def wrapper(*args,**kwargs):
            nonlocal solver_seconds
            t=time.perf_counter()
            result=fn(*args,**kwargs)
            solver_seconds+=time.perf_counter()-t
            return result
        return wrapper
    tic=time.perf_counter()
    with ExitStack() as stack:
        for module,fn in ((repair,"solve_fast"),(repair,"solve_exact"),(frontiers,"canonical_cover")):
            stack.enter_context(patch.object(module,fn,timed(getattr(module,fn))))
        result=run_rolling_episode(a,method,triggers,latency=latency,query_budget=2,neighbor_limit=24,focus_limit=focus_limit)
    sec=time.perf_counter()-tic
    tx=result["transactions"]
    commits=sum(r["status"]=="COMMITTED" for r in tx)
    attempts=sum(r["status"]!="NO_CHANGE" for r in tx)
    row=dict(method=method,makespan=result["makespan"],sum_completion=result["sum_completion_times"],
         trace_hash=result["trace_sha256"],RT_hold_all=sum(r["RT_hold_all"] for r in tx),
         RT_acct=sum(r["RT_acct"] for r in tx),locks=sum(len(r["locks"]) for r in tx),
         messages=sum(r["messages"] for r in tx),committed=commits,attempts=attempts,aborts=attempts-commits,
         commit_rate=100*commits/attempts if attempts else None,abort_rate=100*(attempts-commits)/attempts if attempts else None,
         triggers=len(tx),skipped=len(result["skipped_triggers"]),planning_ms=1000*sum(r["policy"]["planning_seconds"] for r in tx),
         # Frontier diagnostics measure final exact solver calls with an explicit receipt.
         frontier_receipt_ms=1000*sum(r["policy"].get("frontier",{}).get("seconds",0.) for r in tx),
         solver_ms=1000*solver_seconds,wall_ms=1000*sec)
    return row,result


def rolling_study(spec,study):
    a,triggers=mission_input(spec,study)
    md=dict(metadata(spec,a),regime=spec["regime"],latency=spec["latency"],
            designated_triggers=triggers,duration_floor_misses=sum(d<t["d_min"] for d,t in zip(a["actual_durations"],a["tasks"])))
    rows=[]; summaries={}
    for m in METHODS if study==1 else ROBUST:
        row,result=record_episode(a,triggers,m,spec["latency"])
        rows.append(dict(md,**row))
        summaries[m]=[dict(trigger=r["trigger"],time=r["trigger_time"],status=r["status"],locks=r["locks"],
                           plan_hash=digest(r["proposed_plan"]),changed=r.get("changed_tasks",[]),
                           rt=r["RT_hold_all"]) for r in result["transactions"]]
        if m=="oracle_ref":
            lb=result["transactions"][0]["policy"]["makespan_lower_bound"]
            rows.append(dict(md,method="oracle_lb",makespan=lb,diagnostic="certified lower bound at first trigger"))
    baseline=rows[0]["makespan"]
    old=next(r["trace_hash"] for r in rows if r["method"]=="old_edge")
    for r in rows:
        r["reduction_pct"]=100*(baseline-r["makespan"])/baseline
        if r["method"]!="oracle_lb":
            r["trace_matches_old"]=int(r["trace_hash"]==old)
        if r["method"]=="fapr_safe" and not spec["regime"].startswith("miss_"):
            assert r["aborts"]==0,(spec,r)
        if r["method"]=="causal_eq" and not spec["regime"].startswith("miss_"):
            assert r["trace_matches_old"]==1,(spec,r)
    return dict(rows=rows,transactions=summaries)


def brute(p,timeout=5.):
    v=sorted(set().union(*p["edges"]))
    if len(v)>20:
        return None,"size_cap"
    start=time.perf_counter()
    masks=[sum(1<<v.index(r) for r in e) for e in p["edges"]]
    best=None
    for size in range(len(v)+1):
        found=False
        for ids in itertools.combinations(range(len(v)),size):
            if time.perf_counter()-start>=timeout:
                return None,"timeout"
            mask=sum(1<<i for i in ids)
            if all(mask&e for e in masks):
                s=frozenset(v[i] for i in ids)
                value=collateral(s,p)
                if best is None or value<best[0]:
                    best=(value,s)
                found=True
        if found: break
    return best[1],"optimal"


def scale_study(spec):
    data=fixed_input(spec); a,s,p,obs,f,c=data
    probs=problem_data(data,3)
    row,_=record_episode(a,[a["trigger_task"]],"fapr_safe",3)
    md=dict(metadata(spec,a),candidate_hash=digest(c),latency=3,online_wall_ms=row["wall_ms"],
            online_planning_ms=row["planning_ms"],online_status="COMMITTED" if row["committed"] else "NO_CHANGE")
    rows=[]
    for family in ("direct","causal_eq","da_direct"):
        pr=probs[family]
        for solver in ("exact","raw_cbc","fast","primal_dual","greedy","enumeration"):
            tic=time.perf_counter(); diag={}; status="feasible"
            if solver in ("exact","raw_cbc","fast"):
                sol=(solve_fast(**pr) if solver=="fast" else solve_exact(**pr,kernel=solver=="exact",backend="milp"))
                L=sol.locks
                if solver!="fast": status="optimal"
                diag=sol.diagnostics
            elif solver=="primal_dual":
                L=_dual(pr["edges"],pr["weights"])
            elif solver=="greedy":
                L=_greedy(pr["edges"],pr["weights"],{},LEX)
            else:
                L,status=brute(pr)
            sec=time.perf_counter()-tic
            cost=None if L is None else sum(pr["weights"][r] for r in L)
            coll=None if L is None else collateral(L,pr)
            if solver=="exact":
                ref_cost,ref_coll=cost,coll
                kernel=diag
            gap=100*(cost-ref_cost)/ref_cost if cost is not None and ref_cost else (0. if cost==ref_cost else None)
            tie_gap=coll-ref_coll if L is not None and cost==ref_cost else None
            if status=="optimal":
                assert gap==0 and abs(tie_gap)<1e-6,(spec,solver,family,tie_gap)
            rows.append(dict(md,family=family,solver=solver,solver_ms=sec*1000,status=status,locks=cost,
                disruption=coll,gap_pct=gap,tied_disruption_gap=tie_gap,optimal_cost=ref_cost,optimal_disruption=ref_coll,
                universe=len(pr["weights"]),**{k:kernel[k] for k in ("input_edges","output_edges","input_vertices",
                "output_vertices","components","forced")},vertex_reduction_pct=100*(1-kernel["output_vertices"]/kernel["input_vertices"])
                if kernel["input_vertices"] else 0.,edge_reduction_pct=100*(1-kernel["output_edges"]/kernel["input_edges"])
                if kernel["input_edges"] else 0.))
    return dict(rows=rows,candidate=c)


def stability_study(spec):
    data=fixed_input(spec); a,s,p,obs,f,c=data
    probs=problem_data(data,3)
    md=dict(metadata(spec,a),candidate_hash=digest(c),cohort=spec.get("kind"),latency=3)
    rows=[]
    for direct,eq in (("direct","static_eq"),("causal_direct","causal_eq"),("prec_direct","causal_eq_certified")):
        d,e=probs[direct],probs[eq]
        w=d["weights"]; tic=time.perf_counter()
        r=stability_radius(d["edges"],e["edges"],w)
        radius=r["radius"]
        category=("positive_premium" if r["premium"]>0 else "zero_unstable_mixed" if not r["rho_one"]
                  else "coincident_infinite" if math.isinf(radius) else "clipped_beyond_min_weight"
                  if r["beyond_min_weight"] else "interior_finite_radius")
        below=above=None
        def premium(delta):
            pert=adversarial_weights(w,r["witness"],delta)
            return solve_exact(e["edges"],pert,backend="br").cost-solve_exact(d["edges"],pert,backend="br").cost
        if r["witness"] is not None:
            if radius>0:
                below=premium(max(0,radius-1e-5))
                assert abs(below)<1e-8
            above=premium(radius+1e-5)
            assert above>1e-9,(spec,r,above)
        rows.append(dict(md,direct=direct,equivalent=eq,radius=None if math.isinf(radius) else radius,
                         category=category,rho_one=r["rho_one"],premium=r["premium"],below_premium=below,
                         above_premium=above,witness=None if r["witness"] is None else sorted(r["witness"]),
                         solver_ms=1000*(time.perf_counter()-tic)))
    if spec.get("kind")=="legacy":
        ref=ARCHIVE[spec["key"]]["complete_class"]
        assert ref["exhaustive"]
        mm=[]
        for v in ref["outcomes"]:
            _,rec=transaction(a,s,c,v["locks"],3,finish=True)
            assert rec["makespan"]==v["makespan"]
            mm.append(rec["makespan"])
        outcomes={}
        for method in ("da_direct","lex_direct","old_edge"):
            locks=choose(method,probs,data)
            _,rec=transaction(a,s,c,locks,3,finish=True)
            outcomes[method]=rec["makespan"]
        for row in rows:
            row.update(M_min=min(mm),M_max=max(mm),optimum_count=len(mm),M_da=outcomes["da_direct"],
                       M_lex=outcomes["lex_direct"],M_old=outcomes["old_edge"])
    return dict(rows=rows)


def mechanism(out):
    paths=sorted((out/STUDIES[1]/"checkpoints").glob("*.json"))
    candidates=[]
    for path in paths:
        job=json.loads(path.read_text())
        spec=job["spec"]
        if spec["scale"]!=16 or spec["latency"]!=3 or spec["K"]!=3 or spec["topology"] not in ("industrial_workcell","spatial_warehouse"):
            continue
        rows={r["method"]:r for r in job["rows"]}
        old,lex,eq,da,safe=[rows[m] for m in ("old_edge","lex_direct","causal_eq","da_direct","fapr_safe")]
        gates=dict(less_lock_integral=eq["RT_hold_all"]<.8*old["RT_hold_all"],equivalent=eq["trace_hash"]==old["trace_hash"],
                   lex_spike=lex["makespan"]>old["makespan"]+1e-8,
                   da_recovers=da["makespan"]<=old["makespan"]+1e-8 and da["makespan"]<lex["makespan"]-1e-8,
                   safe_commits=safe["attempts"]>0 and safe["committed"]==safe["attempts"],
                   safe_faster=safe["makespan"]<min(old["makespan"],lex["makespan"],da["makespan"])-1e-8)
        candidates.append((spec,gates,rows))
    if not candidates:
        raise ValueError("study 2 mechanism cohort unavailable")
    qualifying=sum(all(g.values()) for _,g,_ in candidates)
    spec,gates,rows=min(candidates,key=lambda v:(-sum(v[1].values()),v[0]["key"]))
    a,triggers=mission_input(spec,1)
    replayed={}
    for m in ("no_repair","old_edge","lex_direct","causal_eq","da_direct","fapr_safe"):
        _,result=record_episode(a,triggers,m,spec["latency"])
        assert result["trace_sha256"]==rows[m]["trace_hash"]
        replayed[m]=dict(events=result["state"]["events"],terminal_completions=result["state"]["finished"],
                 transactions=[{k:r[k] for k in ("trigger","trigger_time","changed_tasks","proposed_plan","locks","status","participants",
                        "lease_activation","lease_release","t_prepare","phases","lock_intervals","RT_hold_all","messages")}
                               for r in result["transactions"]],row=rows[m])
    first_differences={}
    for label in ("lex_direct","da_direct","fapr_safe"):
        ref=replayed["old_edge"]["events"]
        actual=replayed[label]["events"]
        first_differences[label]=next((dict(i=i,old=e,other=f) for i,(e,f) in enumerate(zip(ref,actual)) if e!=f),None)
    payload=dict(case=spec["key"],spec=spec,qualifying_cases=qualifying,examined=len(candidates),gates=gates,
              selection="all criteria; otherwise highest number satisfied, then case ID",eligible_cases=[
              dict(case=s["key"],gates=g) for s,g,_ in candidates],triggers=triggers,instance=a,
              methods=replayed,first_divergent_events=first_differences)
    dump(out/"exp6_mechanism_trace.json",payload)


def init_worker(out,archive,version):
    global OUT,ARCHIVE,VERSION
    OUT=Path(out); ARCHIVE=archive; VERSION=version


def execute(task):
    study,spec=task
    folder=OUT/STUDIES[study]/"checkpoints"
    path=folder/(spec["key"]+".json")
    if path.exists():
        prior=json.loads(path.read_text())
        if prior["version"]!=VERSION or prior["spec"]!=spec:
            raise RuntimeError(f"checkpoint protocol differs: {path}")
        return "resumed"
    t=time.perf_counter()
    if study==0:
        payload=fixed_study(spec)
    elif study in (1,2):
        payload=rolling_study(spec,study)
    elif study==3:
        payload=scale_study(spec)
    else:
        payload=stability_study(spec)
    dump(path,dict(payload,version=VERSION,spec=spec,seconds=time.perf_counter()-t))
    return "computed"


def csv_rows(path,rows):
    fields=sorted({k for r in rows for k in r})
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",newline="") as fp:
        w=csv.DictWriter(fp,fieldnames=fields)
        w.writeheader()
        for row in rows:
            w.writerow({k:(json.dumps(v,sort_keys=True,separators=(",",":")) if isinstance(v,(dict,list)) else v)
                        for k,v in row.items()})


def collect(out,i,specs):
    rows=[]
    for s in specs:
        rows.extend(json.loads((out/STUDIES[i]/"checkpoints"/(s["key"]+".json")).read_text())["rows"])
    csv_rows(out/STUDIES[i]/"rows.csv",rows)
    dump(out/STUDIES[i]/"summary.json",dict(jobs=len(specs),rows=len(rows),methods=dict(Counter(
        r.get("method",r.get("solver",r.get("equivalent"))) for r in rows))))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--prepare-archive",action="store_true")
    parser.add_argument("--workers",type=int,default=16,choices=range(1,17))
    parser.add_argument("--studies",nargs="+",type=int,default=list(range(1,7)),choices=range(1,7))
    args=parser.parse_args(); out=args.out.resolve()
    path=out/"inputs"/"frozen_candidates.json"
    if args.prepare_archive:
        prepare_archive(path)
        return
    import pulp
    data=json.loads(path.read_text())["cases"]
    package=Path(__file__).resolve().parent
    hashes={p.name:sha(p) for p in sorted(package.glob("*.py")) if p.name!="analyze_experiments.py"}
    version=digest([hashes,sha(path)])
    protocol=dict(version=version,hashes=hashes,archive_sha256=sha(path),python=platform.python_version(),
        pulp=pulp.__version__,host=platform.node(),workers=args.workers,omp_threads=1,openblas_threads=1,
        search=dict(focus_limit=12,neighbor_limit=24),query_budget=2,primary_latency=3,latency_grid=GRID,
        unit_weights=True,jobs={STUDIES[i]:list(jobs(i,data)) for i in range(5)},
        study3="Nested miss subsets of the paired two-sided tape. Missing duration is 85–95% of d_min.",
        study4="Ten seeds per scale and topology, rotating K=2,3,4 in seed order; 140 main instances plus 20 extreme probes.",
        fixed_candidates="Generative probe favors the best forecast among multi-task candidates; online methods can abstain.",
        study6="First all-gate case, otherwise most gates then case ID. Significant lock reduction threshold = 20%.")
    if (out/"protocol.json").exists() and json.loads((out/"protocol.json").read_text())["version"]!=version:
        raise RuntimeError("output already contains another campaign version")
    dump(out/"protocol.json",protocol)
    for i in sorted(set(k-1 for k in args.studies)):
        if i==5:
            mechanism(out)
            continue
        work=protocol["jobs"][STUDIES[i]]
        tic=time.perf_counter(); counts=Counter()
        with mp.get_context("fork").Pool(args.workers,initializer=init_worker,initargs=(out,data,version)) as pool:
            for n,status in enumerate(pool.imap_unordered(execute,((i,s) for s in work)),1):
                counts[status]+=1
                if n%25==0 or n==len(work):
                    print(STUDIES[i],n,len(work),dict(counts),round(time.perf_counter()-tic,1),flush=True)
        collect(out,i,work)


if __name__=="__main__":
    main()
