"""Replay untimed policy decisions against mission records, without regenerating timing data.

The default is the illustrative warehouse episode. Use --scope policies for the
14 decision rules in the policies stage (2,800 episodes). The baselines
and prices scopes cover 2,600 and 4,800 additional runs respectively.
Timing and clock-rate experiments are excluded. The baselines use PuLP with CBC.
The ties scope also runs the branch-and-reduce backend on the same baselines.
The remaining scopes require only the Python standard library.
"""
import argparse
import csv
import hashlib
from itertools import combinations
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys


def setup(root):
    sys.path[:0]=[str(root/"code"),str(root/"campaign")]
    sys.dont_write_bytecode=True


def compare_case(episode,instance,case):
    from fapr.simulator import digest,phase_clock,resources,base_plan
    from fapr.twosided import compute_twosided_bounds
    from fapr.spacetime import compute_spacetime_bounds
    from fapr.causal_bounds import precedence_minimal_changed
    tx=episode["transactions"][case["epoch_index"]]
    ref=case["complete_episode"]["transactions"][case["epoch_index"]]
    for k in ("candidate_screen","selected_core","selected_edits","feedback_edges","actual_rejected",
              "unobs_Z","integral","edited","accepted","bundle_hash"):
        assert json.loads(json.dumps(tx[k]))==ref[k],k
    fx=tx["forensic"]
    old=fx["old_edge_counterfactuals"][0]
    hashes=dict(instance=digest(instance),episode_events=digest(episode["events"]),
                public_bundle=tx["bundle_hash"],counterfactual_events=digest(old["actual_events"]))
    assert hashes==case["verified_sha256"]
    assert old["receipt"]["status"]=="ABORTED"
    assert len(old["old_edge"])==11 and len(tx["candidate_screen"])==24
    assert sum(94 in r["changed"] for r in tx["candidate_screen"])==10
    public,obs=fx["public"],fx["observations"]
    a=tx["effective_activation"]
    b=phase_clock(tx["bundle"],3)["prepare"]
    bounds=compute_twosided_bounds(public,obs,a)
    x=bounds["starts"]
    assert x==ref["forensic"]["lower_bounds_2s"]
    assert compute_spacetime_bounds(public,obs)[0]==ref["forensic"]["lower_bounds_st"]
    assert bounds["start_upper"][94]==0
    assert abs(x[2]-(10+52**.5))<1e-9 and (x[20],x[84])==(71,81)
    M=precedence_minimal_changed(public,set(tx["selected_core"]))
    Mb={i for i in M if x[i]<=b}
    assert M=={20,42,75,84} and Mb=={20,84} and all(x[i]>a for i in M)
    plan=base_plan(public)
    E={i:resources(public,plan,i) for i in tx["selected_edits"]}
    U=sorted(set().union(*E.values()))
    def hit(S):
        return [L for n in range(len(U)+1) for L in combinations(U,n) if all(E[i].intersection(L) for i in S)]
    base,screen=hit(M),hit(Mb)
    assert (len(U),len(base),len(screen))==(13,6016,7168)
    assert [u for u, in filter(lambda L:len(L)==1,screen)]==["r1","r7","s4"]
    assert fx["chosen_locks"]==["r7"] and tx["integral"]==103
    print("Warehouse replay: 4 digests, 24 candidates, 100 time bounds, 154 feedback arcs and",
          len(base),"vs",len(screen),"certified leases verified.",flush=True)
    assert len(tx["feedback_edges"])==154
    # Change only the acceptance partition. The illustrated proposal is the
    # first revision, with a known unmodified history through its cutoff.
    from fapr.simulator import simulate
    from fapr.partial_commit import units,transaction
    from fapr.repair import select_observers
    assert case["epoch_index"]==0
    past=simulate(instance,until=tx["bundle"])
    assert past["events"]==fx["actual_prefix_events"]
    proposal=dict(plan)
    proposal.update(tx["selected_edits"])
    readers=select_observers(public,tx["tid"],2)
    rounds=[[r] for r in readers[1:]]+[[]]*(4-len(readers[1:]))
    activation=simulate(instance,resume=past,until=a)
    at_b=simulate(instance,resume=activation,until=b,locks=fx["chosen_locks"])
    assert set(tx["selected_edits"]).intersection(at_b["started"])=={13}
    for mode,count,occupancy in (("atomic",0,13),("task",8,103)):
        groups=units(public,plan,proposal,mode)
        _,r=transaction(instance,past,proposal,fx["chosen_locks"],groups,set(tx["selected_core"]),3,rounds)
        assert (r["edited"],r["accepted"],r["integral"])==(9,count,occupancy)
    print("Same nine changes and lease: 0 atomic / 8 task-level installations.",flush=True)


def run(item):
    from cohorts import instance
    from episode import episode
    from fapr.simulator import digest
    s,method,ref,case=item
    a,ts=instance(s)
    key=(s["mission"],method)
    assert digest(a)==ref["instance_hash"] and ts==json.loads(ref["designated_triggers"]),key
    r=episode(a,ts,s,method,capture=bool(case))
    assert r["trace_hash"]==ref["trace_hash"],(key,r["trace_hash"],ref["trace_hash"])
    for k in ("makespan","integral","lock_count","attempts","serviced","edited","accepted",
              "core","core_accepted","failed","partial","pin_attempt","pin_success"):
        assert r[k]==float(ref[k]),(key,k,r[k],ref[k])
    if case:
        compare_case(r,a,case)
    stats=Counter()
    for i,t in enumerate(r["transactions"]):
        if method=="fapr_2s_layered" and s["group"]=="B":
            partial=bool(t["partial"] and t["core"] and t["core"]==t["core_accepted"])
            flagged=bool(t["doom_proposals"])
            feedback=bool(t["feedback_arcs"] and t["unobs_Z"])
            stats["features_"+str(sum((partial,flagged,feedback)))]+=1
            if partial and flagged and feedback:
                assert case and i==case["epoch_index"],key
    return key,r["trace_hash"],stats


def compare_ties(a,ts,s,original,ref,width):
    """Change only the exact backend. Price the first different lease on the common input."""
    from fractions import Fraction as Q
    from unittest.mock import patch
    from fapr import frontiers, repair, run_experiments as exp
    recorded=[]
    def capture(**kw):
        assert kw["alpha"]==frontiers.LEX
        result=frontiers.solve_exact(**kw)
        recorded.append((kw,result.locks))
        return result
    with patch.object(frontiers,"cbc_available",return_value=False), patch.object(repair,"solve_exact",capture):
        other,replay=exp.record_episode(a,ts,original["method"],3,focus_limit=width)
    i=0
    for x,y in zip(ref["transactions"],replay["transactions"]):
        assert x["trigger"]==y["trigger"] and x["proposed_plan"]==y["proposed_plan"]
        if set(x["locks"])!=set(y["locks"]):
            p,chosen=recorded[i]
            assert chosen==set(y["locks"])
            edges,jobs=frontiers._data(p["edges"],p["weights"],p.get("collateral"),p["alpha"])
            def cost(lease):
                assert all(lease & e for e in edges)
                return (sum(Q(p["weights"][r]) for r in lease),
                        sum(Q(c) for support,c in jobs.values() if support & lease))
            assert cost(chosen)==cost(set(x["locks"]))
            return dict(mission=s["mission"],method=original["method"],trigger=x["trigger"],
                        cbc=sorted(x["locks"]),branch=sorted(y["locks"]),cost=list(map(str,cost(chosen))),
                        different_events=original["trace_hash"]!=other["trace_hash"],
                        makespans=[original["makespan"],other["makespan"]],
                        occupancy=[original["RT_hold_all"],other["RT_hold_all"]])
        assert x["status"]==y["status"]
        if original["method"]!="oracle_ref":  # No repair transaction on the full-information path.
            i+=bool(y["changed_tasks"])
    assert len(ref["transactions"])==len(replay["transactions"])
    for k in ("trace_hash","makespan","RT_hold_all"):
        assert original[k]==other[k],(s["mission"],original["method"],k)
    return None


def panel(job):
    from cohorts import instance
    from episode import episode
    from fapr import run_experiments as exp, repair
    from fapr.simulator import digest
    from study2 import EV, KAPPAS
    s,records,folds,ties=job
    differences=[]
    a,ts=instance(s)
    fingerprint=digest(a)
    traces=[]
    def check(row,ref,keys):
        ident=s["mission"],ref["policy"]
        assert fingerprint==ref["instance_hash"] and ts==json.loads(ref["designated_triggers"]),ident
        assert row["trace_hash"]==ref["trace_hash"],(ident,row["trace_hash"],ref["trace_hash"])
        assert row["method"]==ref["method"]
        for k in keys:
            assert row[k]==float(ref[k]),(ident,k,row[k],ref[k])
        traces.append((*ident,row["trace_hash"]))
    if folds is None:
        assert {r["method"] for r in records}==set(repair.METHODS)
        for ref in records:
            width=16 if s["group"]=="B" else 12
            r,history=exp.record_episode(a,ts,ref["method"],3,focus_limit=width)
            check(r,ref,("makespan","sum_completion","RT_hold_all","RT_acct","locks","messages",
                         "committed","attempts","aborts","triggers","skipped"))
            if ties:
                d=compare_ties(a,ts,s,r,history,width)
                if d is not None:
                    differences.append(d)
    else:
        lookup={(r["method"],float(r["kappa"])):r for r in records}
        assert len(lookup)==len(records)==len(EV)*len(KAPPAS)
        for method in EV:
            memo={}
            outcome="cluster" if "cluster" in method else "task" if "layered" in method else "atomic"
            mode=("two_" if "2s_" in method else "st_")+outcome
            fit=folds[mode]
            assert s["seed"] not in fit["training_seeds"] and len(fit["training_seeds"])==9
            for kappa in KAPPAS:
                r=episode(a,ts,s,method,kappa,fit["bins"],memo=memo)
                check(r,lookup[method,kappa],("makespan","integral","lock_count","attempts","serviced",
                          "core","core_accepted","failed","partial","edited","accepted","any_reject",
                          "units","unit_failures","withdrawn","pin_attempt","pin_success"))
    return traces,differences


def replay_panel(root,scope,nproc):
    from cohorts import missions
    from collections import defaultdict
    cells=defaultdict(list)
    baseline=scope in ("baselines","ties")
    if baseline:
        from fapr.frontiers import cbc_available
        if not cbc_available():
            raise RuntimeError("The baseline replay needs PuLP with CBC. The campaign used PuLP 3.3.2 "
                               "and CBC 2.10.3. Other optimal solvers may select a different tied lease.")
        import pulp,subprocess
        msg=subprocess.check_output([pulp.PULP_CBC_CMD(msg=False).path,"-stop"],text=True)
        version=next((s.strip() for s in msg.splitlines() if "Version:" in s),"unreported version")
        print("PuLP",pulp.__version__,"CBC",version,flush=True)
    stage="baseline" if baseline else "ev"
    with (root/"data/mission_rows.csv").open(newline="") as stream:
        for r in csv.DictReader(stream):
            if r["stage"]==stage:
                cells[r["mission"]].append(r)
    fits=json.loads((root/"data/calibration.json").read_text()) if not baseline else None
    jobs=[(s,cells[s["mission"]],None if baseline else fits[s["group"]][str(s["seed"])],scope=="ties")
          for s in sorted(missions(),key=lambda s:s["mission"])]
    assert len(cells)==len(jobs)==200
    result=[]
    different=[]
    with ProcessPoolExecutor(nproc,initializer=setup,initargs=(root,)) as workers:
        for i,(records,details) in enumerate(workers.map(panel,jobs),1):
            result.extend(records)
            different.extend(details)
            if i%25==0:
                print(scope,i,"missions matched.",flush=True)
    assert len(result)==len(set(t[:2] for t in result))==(2600 if baseline else 4800)
    if scope=="ties":
        for d in different:
            print(json.dumps(d,sort_keys=True))
        print("A different lease was selected in",len(different),"runs. Changed event digests:",
              sum(d["different_events"] for d in different))
        for k in ("makespans","occupancy"):
            print("Differences in",k,sum(d[k][0]!=d[k][1] for d in different))
    trace=hashlib.sha256()
    for record in sorted(result):
        trace.update((" ".join(record)+"\\n").encode())
    print(len(result),scope,"replays verified. Digest of sorted event receipts:",trace.hexdigest())


def main():
    if not __debug__:raise RuntimeError("Enable assertion checks")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument("--scope",choices=("case","selection","policies","baselines","prices","ties"),default="case")
    p.add_argument("--workers",type=int,default=1)
    args=p.parse_args()
    root=args.root.resolve()
    setup(root)
    if args.scope in ("baselines","prices","ties"):
        return replay_panel(root,args.scope,args.workers)
    from cohorts import missions
    rows={}
    case=json.loads((root/"data/study6_forensic_case.json").read_text())
    with (root/"data/mission_rows.csv").open(newline="") as stream:
        for r in csv.DictReader(stream):
            if r["stage"]!="policies":continue
            key=r["mission"],r["method"]
            if args.scope=="case" and key!=(case["mission"],case["method"]):continue
            if args.scope=="selection" and (r["group"]!="B" or r["method"]!=case["method"]):continue
            assert key not in rows
            rows[key]=r
    assert len(rows)==dict(case=1,selection=100,policies=2800)[args.scope]
    specs={s["mission"]:s for s in missions()}
    jobs=[(specs[m],policy,rows[m,policy],case if (m,policy)==(case["mission"],case["method"]) else None)
          for m,policy in sorted(rows)]
    def report(results):
        stats=Counter()
        receipt=hashlib.sha256()
        for index,(key,digest,features) in enumerate(results,1):
            stats.update(features)
            receipt.update((" ".join((*key,digest))+"\n").encode())
            if not index%200:print("Matched",index,flush=True)
        if args.scope!="case":
            assert stats==Counter(features_0=153,features_1=128,features_2=15,features_3=1),stats
            print("B layered transactions by number of selection features:",sorted(stats.items()))
        print(len(jobs),"mission-policy replays verified. Digest of sorted event receipts:",receipt.hexdigest())
    if args.workers==1:report(map(run,jobs))
    else:
        with ProcessPoolExecutor(args.workers,initializer=setup,initargs=(root,)) as pool:
            report(pool.map(run,jobs))


if __name__=="__main__":main()
