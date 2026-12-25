"""Fixed-hardware sensitivity and old-plan lower-bound tests on the same Study 2B cells."""
from __future__ import annotations
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
from pathlib import Path
import sys
os.environ["OPENBLAS_NUM_THREADS"]=os.environ["OMP_NUM_THREADS"]="1"
if __package__ in (None,""):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fapr.causal_bounds import public_bounds
from fapr.degradation_study import STUDY,specs
from fapr.instances import make_degradation_instance
from fapr.frontiers import frontier_problem,solve_exact
from fapr.repair import METHODS,plan_repair
from fapr.run_experiments import csv_rows,dump,record_episode
from fapr.simulator import observe,phase_clock,public_instance,simulate,transaction

def check_cell(job):
    out,s=job
    base=out/STUDY
    key=f"{s['mission']}-l{s['latency']}"
    primary=json.loads((base/"checkpoints"/(key+".json")).read_text())
    old={r["method"]:r for r in primary["rows"]}
    a=make_degradation_instance(s["seed"],s["nrobots"],s["ntasks"],s["topology"],s["K"])
    for f in a["degradation_events"]:
        f["binding"]="physical"
    triggers=[f["trigger_task"] for f in a["degradation_events"]]
    targets={f["trigger_task"]:set(f["robots"]) for f in a["degradation_events"]}
    rows=[]
    introduced_unstaffed=0
    for m in METHODS:
        # Before the first discrepancy, shared public inputs, tie breaks, admissions
        # and commitments are identical. The oracle alone looks through hypothetical
        # future visits and must be recomputed on every cell.
        src=old[m]
        mismatch=any(set(n["robots"])!=targets[n["trigger_task"]] for n in src["fault_realizations"])
        replay=mismatch or m=="oracle_ref"
        if replay:
            r,res=record_episode(a,triggers,m,s["latency"],focus_limit=16)
            for n in res["state"]["fault_announcements"]:
                assert set(n["robots"])==targets[n["trigger_task"]]
                introduced_unstaffed+=len(set(n["robots"])-set(res["state"]["execution_teams"][n["trigger_task"]]))
        else:
            r=src
        rows.append(dict(s,method=m,makespan=r["makespan"],locks=r["locks"],RT_hold_all=r["RT_hold_all"],
                         attempts=r["attempts"],committed=r["committed"],aborts=r["aborts"],trace_hash=r["trace_hash"],
                         recomputed=replay,operation_bound_makespan=src["makespan"],
                         hardware_minus_operation=r["makespan"]-src["makespan"]))
    found={r["method"]:r for r in rows}
    assert found["causal_eq"]["trace_hash"]==found["old_edge"]["trace_hash"]
    assert found["fapr_safe"]["aborts"]==0
    lower_count=duration_count=0
    statuses=[]
    if s["latency"]==3:
        truth=simulate(a)
        notices=truth["fault_announcements"]
        for t in a["tasks"]:
            i=t["id"]; team=truth["execution_teams"][i]; start=truth["started"][i]
            factor=max([1.]+[n["factor"] for n in notices if n["time"]<=start and set(n["robots"])&set(team)])
            assert math.isclose(truth["finished"][i]-start,a["actual_durations"][i]*factor,abs_tol=1e-9)
            assert t["d_min"]*factor<=truth["finished"][i]-start+1e-9
            duration_count+=1
        for fault in notices:
            t=fault["time"]; state=simulate(a,until=t)
            obs=[observe(a,state,a["tasks"][fault["trigger_task"]]["team"][0])]
            pub=public_instance(a,state["plan"],state=state)
            proposal,_,_=plan_repair(pub,obs,fault["trigger_task"],t,3,"no_lease",backend="br",focus_limit=16)
            clock=phase_clock(t,3)
            outcomes=[]
            for kind in ("direct","prec_direct"):
                p=frontier_problem(kind,pub,state["plan"],proposal,obs,clock["protect"],clock["prepare"])
                lease=solve_exact(**p,backend="br").locks
                outcomes.append(transaction(a,state,proposal,lease,3)[1]["status"])
            assert outcomes[0]==outcomes[1]
            statuses.append(outcomes[0])
            lower,upper=public_bounds(pub,obs)
            for i in range(s["ntasks"]):
                assert lower[i]<=truth["started"][i]+1e-9 and upper[i]<=truth["finished"][i]+1e-9
                lower_count+=1
    return rows,introduced_unstaffed,lower_count,duration_count,statuses

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True);p.add_argument("--workers",type=int,default=16)
    args=p.parse_args()
    if not 1<=args.workers<=16: p.error("workers must be 1..16")
    out=args.output.resolve()
    with ProcessPoolExecutor(args.workers) as pool:
        records=list(pool.map(check_cell,[(out,s) for s in specs()]))
    rows=[r for rs,*_ in records for r in rs]
    csv_rows(out/STUDY/"fixed_hardware_sensitivity.csv",rows)
    from fapr.analyze_degradation import PAIRS
    from fapr.analyze_experiments import compare
    effects=[]
    compare(effects,STUDY,"fixed_hardware_primary",[r for r in rows if r["latency"]==3],PAIRS,("makespan","RT_hold_all","locks","aborts"),lambda r:r["mission"])
    statistics=dict(cells=len(records),rows=len(rows),physically_fixed_targets=True,by_induction_or_actual_replay=True,
                    replayed_rows=sum(r["recomputed"] for r in rows),makespan_differed_rows=sum(abs(r["hardware_minus_operation"])>1e-9 for r in rows),
                    fixed_robot_absent_from_actual_trigger_crew=sum(x[1] for x in records),
                    certified_old_plan_task_bounds=sum(x[2] for x in records),effective_duration_checks=sum(x[3] for x in records),
                    direct_precedence_frozen_pairs=sum(len(x[4]) for x in records),
                    direct_precedence_outcomes={name:sum(x[4].count(name) for x in records) for name in ("COMMITTED","NEGATIVE_ACK","ABORTED","NO_CHANGE")},
                    violations=0,safe_aborts=sum(r["aborts"] for r in rows if r["method"]=="fapr_safe"),primary_paired=effects)
    dump(out/STUDY/"fixed_hardware_sensitivity.json",statistics)
    print({k:v for k,v in statistics.items() if k!="primary_paired"})

if __name__=="__main__":
    main()
