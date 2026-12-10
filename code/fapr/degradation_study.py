"""Study 2B. Example: python -m fapr.degradation_study --output ../experiments --workers 16."""
from __future__ import annotations
import argparse
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
import math
import os
from pathlib import Path
import platform
import shutil
import sys
import time

os.environ["OMP_NUM_THREADS"]="1"
os.environ["OPENBLAS_NUM_THREADS"]="1"
if __package__ in (None,""):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fapr.instances import TOPOLOGIES, make_degradation_instance
from fapr.repair import METHODS
from fapr.run_experiments import csv_rows, dump, record_episode, sha
from fapr.simulator import digest, resources, simulate, transaction

STUDY="exp2b_degradation_shocks"
SOURCE=Path(__file__).resolve().parent
GRID=(0,1,2,3,5)
VERSION_FILES=("simulator.py","repair.py","causal_bounds.py","frontiers.py","instances.py","run_experiments.py","degradation_study.py","analyze_experiments.py")
CASE_METHODS=("no_repair","no_lease","old_edge","causal_eq","lex_direct","da_direct","fapr_safe","fapr_risk")

def specs():
    for top in TOPOLOGIES:
        for n in (16,32):
            for seed in range(6001,6011):
                for latency in GRID if n==16 and seed<=6005 else (3,):
                    yield dict(topology=top,nrobots=n,ntasks=100 if n==16 else 200,seed=seed,
                               K=2+(seed-6001)%3,latency=latency,mission=f"{top}-{n}-{seed}")

def old_veto(a,result,latency):
    """Paired intervention at the observed prefix; remove only the unchanged task's veto."""
    prior=simulate(a,until=0)
    for receipt in result["transactions"]:
        state=simulate(a,until=receipt["trigger_time"],resume=prior)
        plan=receipt["proposed_plan"]
        locks=set(receipt["locks"])
        prior,_=transaction(a,state,plan,locks,latency)
        if not locks:
            continue
        act=simulate(a,resume=state,until=receipt["t_prot"])
        prep=receipt["t_prepare"]
        blocked=simulate(a,resume=act,until=prep,locks=locks)
        free=simulate(a,resume=act,until=prep)
        for i,t in sorted(free["started"].items(),key=lambda x:(x[1],x[0])):
            if i in receipt["changed_tasks"] or t<=act["time"] or t>=blocked["started"].get(i,math.inf)-1e-9:
                continue
            veto=locks & resources(a,state["plan"],i)
            if not veto:
                continue
            cf=simulate(a,resume=act,until=prep,locks=locks-veto)
            if cf["started"].get(i,math.inf)<blocked["started"].get(i,math.inf)-1e-9:
                return dict(task=i,trigger=receipt["trigger"],old_edge_start=result["state"]["started"][i],
                            remove_only_veto_start=cf["started"][i],removed_resources=sorted(veto),
                            protect=act["time"],prepare=prep,prefix_hash=digest(state["events"]))
    return None

def record(result):
    state=result["state"]
    return dict(events=state["events"],terminal_completions=state["finished"],execution_teams=state["execution_teams"],
                transactions=result["transactions"],skipped_triggers=result["skipped_triggers"],
                fault_announcements=state["fault_announcements"],full_trace_sha256=result["full_trace_sha256"],makespan=result["makespan"],trace_hash=result["trace_sha256"])

def execute(job):
    out,s,version=job
    base=Path(out)/STUDY
    key=f"{s['mission']}-l{s['latency']}"
    path=base/"checkpoints"/(key+".json")
    case=s["latency"]==3 and s["nrobots"]==16 and s["topology"] in ("industrial_workcell","spatial_warehouse")
    timeline=base/"case_traces"/(key+".json.gz")
    if path.exists():
        cached=json.loads(path.read_text())
        if cached["version"]!=version:
            raise ValueError(f"stale checkpoint {path}")
        if not case or (timeline.exists() and sha(timeline)==cached["case_trace_sha256"]):
            return key
    a=make_degradation_instance(s["seed"],s["nrobots"],s["ntasks"],s["topology"],s["K"])
    ids=[x["trigger_task"] for x in a["degradation_events"]]
    healthy=dict(a); healthy.pop("degradation_events")
    control=simulate(healthy)
    rows=[]; receipts={}; traces={}; results={}
    for m in METHODS:
        row,res=record_episode(a,ids,m,s["latency"],focus_limit=16)
        notices=res["state"]["fault_announcements"]
        assert len(notices)==3 and {x["trigger_task"] for x in notices}==set(ids)
        for note in notices:
            assert set(note["robots"])<=set(res["state"]["execution_teams"][note["trigger_task"]])
            assert note["time"]==res["state"]["finished"][note["trigger_task"]]
        receipts[m]=[dict(trigger=x["trigger"],time=x["t_bundle"],status=x["status"],locks=x["locks"],
                          changed=x.get("changed_tasks",[]),known_faults=x.get("fault_announcements",[]),
                          input_hash=x["policy"].get("input_hash"),rt=x["RT_hold_all"]) for x in res["transactions"]]
        for x in receipts[m]:
            assert x["known_faults"]==[n for n in notices if n["time"]<=x["time"]]
        rows.append(dict(s,**row,healthy_no_repair=control["makespan"],physical_shocks=len(notices),
                         distinct_faulted_robots=len({r for n in notices for r in n["robots"]}),
                         fault_realizations=notices))
        if m=="oracle_ref":
            lb=res["transactions"][0]["policy"]["makespan_lower_bound"]
            rows.append(dict(s,method="oracle_lb",makespan=lb,healthy_no_repair=control["makespan"]))
        if case and m in CASE_METHODS:
            results[m]=res
            traces[m]=record(res)
    by={r["method"]:r for r in rows}
    baseline=by["no_repair"]["makespan"]
    penalty=100*(baseline-control["makespan"])/control["makespan"]
    for r in rows:
        r["no_repair_degradation_pct"]=penalty
        r["reduction_pct"]=100*(baseline-r["makespan"])/baseline
        if r["method"]!="oracle_lb":
            r["trace_matches_old"]=int(r["trace_hash"]==by["old_edge"]["trace_hash"])
    assert by["causal_eq"]["trace_matches_old"] and by["fapr_safe"]["aborts"]==0
    payload=dict(version=version,spec=s,rows=rows,transactions=receipts,base_tape_hash=digest(a["actual_durations"]),
                 fault_spec=a["degradation_events"],healthy_trace_hash=digest(control["events"]))
    if case:
        from fapr.analyze_experiments import collision_witness
        collateral=collision_witness(a,results["lex_direct"],results["da_direct"])
        # The differential starts must persist on both recorded trajectories.
        if collateral and not collateral["da_start"]<collateral["lex_start"]-1e-9:
            collateral=None
        stalled=old_veto(a,results["old_edge"],s["latency"])
        gates=dict(substantial_degradation=penalty>=15.,
                   unchanged_old_edge_veto=bool(stalled),
                   equivalence_and_lower_locks=bool(by["causal_eq"]["trace_matches_old"] and by["causal_eq"]["locks"]<by["old_edge"]["locks"] and by["causal_eq"]["RT_hold_all"]<by["old_edge"]["RT_hold_all"]),
                   lex_da_differential_veto=bool(collateral),
                   safe_commit_and_improvement=bool(by["fapr_safe"]["committed"]>0 and by["fapr_safe"]["aborts"]==0 and all(by["fapr_safe"]["makespan"]<by[b]["makespan"]-1e-9 for b in ("no_repair","old_edge","lex_direct"))))
        timeline.parent.mkdir(parents=True,exist_ok=True)
        tmp=timeline.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(json.dumps(dict(instance=a,methods=traces,healthy_control=control["events"]),sort_keys=True,allow_nan=False,separators=(",",":")).encode(),compresslevel=3,mtime=0))
        tmp.replace(timeline)
        payload.update(case_gates=gates,old_veto=stalled,differential_veto=collateral,case_trace_sha256=sha(timeline))
    dump(path,payload)
    return key

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--output",required=True,type=Path); p.add_argument("--workers",default=16,type=int)
    args=p.parse_args()
    if not 1<=args.workers<=16:
        p.error("worker count must be 1..16")
    out=args.output.resolve()
    src={f:sha(SOURCE/f) for f in VERSION_FILES}
    import pulp
    manifest=dict(study=STUDY,matrix=list(specs()),methods=list(METHODS)+["oracle_lb"],focus_limit=16,neighbor_limit=24,
                  factor=2.8,rank_fractions=[.15,.4,.65],rank_band=.05,
                  trigger_selection="maximum remaining nominal participant workload within rank band; nearest rank then ID; fallback wider if insufficient participants",
                  physical_binding="operation-triggered fault, actual participant slot preferred, then fresh actual crew member",
                  shock_delay="add max(2, 0.5 times nominal duration) to the common hidden base tape of each trigger",
                  control="same hidden base durations including trigger delays; no slowdown and no repair",
                  primary="100 paired missions at latency 3",sweep="same 25 small missions at all five latencies",
                  case_rule="all 20 eligible missions; require >=15% degradation, unchanged-task Old-Edge veto, causal trace equivalence and lower lock count/integral, paired Lex/DA differential veto, safe nonempty perfect commit and strictly smaller M than No-Repair, Old-Edge and Lex; rank by fulfilled gates, then largest safe improvement vs no-repair, then mission ID",
                  statistics="paired differences, two-sided Wilcoxon and within-stratum Holm across contrasts and endpoints; fixed-seed 10000-resample paired percentile bootstrap",
                  seed_range=[6001,6010],source_sha256=src,python=platform.python_version(),platform=platform.platform(),
                  pulp=pulp.__version__,cbc=pulp.PULP_CBC_CMD(msg=False).available(),workers=args.workers,
                  thread_env={k:os.environ[k] for k in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS")})
    assert manifest["cbc"]
    version=digest(src)
    dump(out/STUDY/"protocol.json",manifest)
    jobs=[(out,x,version) for x in specs()]
    tic=time.monotonic()
    with ProcessPoolExecutor(args.workers) as pool:
        for n,key in enumerate(pool.map(execute,jobs,chunksize=1),1):
            if n%20==0: print(n,len(jobs),key,round(time.monotonic()-tic,1),flush=True)
    records=[json.loads(f.read_text()) for f in sorted((out/STUDY/"checkpoints").glob("*.json"))]
    assert len(records)==200 and all(p["version"]==version for p in records)
    rows=[r for p in records for r in p["rows"]]
    assert len(rows)==2800
    csv_rows(out/STUDY/"rows.csv",rows)
    print("Completed",len(rows),"rows",round(time.monotonic()-tic,2),"s",flush=True)

if __name__=="__main__":
    main()
