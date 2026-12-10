"""Paired analysis, trace audit and additive archive seal for Study 2B."""
from __future__ import annotations
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import statistics as st
import sys
import shutil

if __package__ in (None,""):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fapr.analyze_experiments import bootstrap,compare,describe,paired
from fapr.degradation_study import STUDY,GRID,SOURCE,specs
from fapr.instances import TOPOLOGIES
from fapr.repair import METHODS
from fapr.run_experiments import csv_rows,dump,sha
from fapr.simulator import digest

METRICS=("makespan","reduction_pct","sum_completion","RT_hold_all","RT_acct","locks","messages","planning_ms","solver_ms","wall_ms","aborts","commit_rate")
PAIRS=list(dict.fromkeys([("causal_eq","old_edge"),("causal_eq","static_eq"),("da_direct","lex_direct")]+
    [(m,b) for m in ("fapr_safe","fapr_risk") for b in METHODS if b!=m and b!="oracle_ref" and (m,b)!=("fapr_risk","fapr_safe")]))

def summary(rows,scope,level):
    result=[]
    for m in (*METHODS,"oracle_lb"):
        selected=[r for r in rows if r["method"]==m]
        row=dict(scope=scope,level=level,method=m,n=len(selected))
        for key in METRICS+("no_repair_degradation_pct","healthy_no_repair"):
            d=describe([r.get(key) for r in selected])
            for k in ("mean","sd","median","iqr","min","max"):
                row[key+"_"+k]=d[k]
        if m!="oracle_lb":
            att=sum(r["attempts"] for r in selected)
            comm=sum(r["committed"] for r in selected)
            row.update(attempts=att,committed=comm,aborts=att-comm,commit_pct=100*comm/att if att else None)
        result.append(row)
    return result

def audit(records):
    assert {tuple(sorted(p["spec"].items())) for p in records}=={tuple(sorted(s.items())) for s in specs()}
    equiv=safe=success=attempts=repeat_n=id_changed=0
    by_method=Counter()
    control={}
    for p in records:
        s=p["spec"]; rows={r["method"]:r for r in p["rows"]}
        assert set(rows)==set(METHODS)|{"oracle_lb"}
        assert len(rows)==len(p["rows"]) and len(p["fault_spec"])==3
        eq=rows["causal_eq"]; old=rows["old_edge"]
        assert (eq["trace_hash"],eq["makespan"],eq["fault_realizations"])==(old["trace_hash"],old["makespan"],old["fault_realizations"])
        assert [x["status"] for x in p["transactions"]["causal_eq"]]==[x["status"] for x in p["transactions"]["old_edge"]]
        equiv+=1
        assert rows["fapr_safe"]["aborts"]==0
        safe+=1; success+=rows["fapr_safe"]["committed"]; attempts+=rows["fapr_safe"]["attempts"]
        want={x["trigger_task"]:set(x["robots"]) for x in p["fault_spec"]}
        prefix=control.setdefault(s["mission"],(p["base_tape_hash"],p["healthy_trace_hash"],p["fault_spec"],rows["no_repair"]["trace_hash"]))
        assert prefix==(p["base_tape_hash"],p["healthy_trace_hash"],p["fault_spec"],rows["no_repair"]["trace_hash"])
        for m in METHODS:
            notes=rows[m]["fault_realizations"]; ids=[r for x in notes for r in x["robots"]]
            assert len(ids)==(3 if s["nrobots"]==16 else 6)
            repeated=len(ids)-len(set(ids))
            repeat_n+=repeated
            if repeated: by_method[m]+=repeated
            id_changed+=sum(set(x["robots"])!=want[x["trigger_task"]] for x in notes)
    return dict(cells=len(records),rows=14*len(records),unique_missions=len(control),trace_equivalent_cells=equiv,
                safe_zero_abort_cells=safe,safe_commits=success,safe_attempts=attempts,
                count_robot_hits_repeated_in_mission=repeat_n,repeated_by_method=dict(by_method),
                announcements_different_from_nominal_participant_set=id_changed,
                total_announcements=len(METHODS)*3*len(records))

def case_study(out,records):
    base=out/STUDY
    eligible=sorted((p for p in records if "case_gates" in p),key=lambda x:x["spec"]["mission"])
    def delta(p):
        m={r["method"]:r["makespan"] for r in p["rows"]}
        return m["no_repair"]-m["fapr_safe"]
    candidates=[dict(mission=p["spec"]["mission"],gates=p["case_gates"],safe_gain=delta(p)) for p in eligible]
    selected=min(eligible,key=lambda p:(-sum(p["case_gates"].values()),-delta(p),p["spec"]["mission"]))
    key=selected["spec"]["mission"]
    path=base/"case_traces"/(key+"-l3.json.gz")
    assert sha(path)==selected["case_trace_sha256"]
    raw=json.loads(gzip.decompress(path.read_bytes()))
    for m,trace in raw["methods"].items():
        assert digest(trace["events"])==trace["trace_hash"]
        assert trace["makespan"]==max(trace["terminal_completions"].values())
        assert all(n["time"]==trace["terminal_completions"][str(n["trigger_task"])] for n in trace["fault_announcements"])
    witness=selected["differential_veto"]
    if witness:
        for m,k in (("lex_direct","lex_start"),("da_direct","da_start")):
            assert any(e["task"]==witness["task"] and e["time"]==witness[k] and e["kind"]=="start" for e in raw["methods"][m]["events"])
    result=dict(eligible=len(eligible),all_gates_count=sum(all(p["case_gates"].values()) for p in eligible),
                selected=key,all_gates_met=all(selected["case_gates"].values()),gates=selected["case_gates"],
                rows=selected["rows"],ranked_cohort=candidates,counterfactual_old_edge=selected["old_veto"],
                counterfactual_lex_da=witness,archived_trace_sha256=selected["case_trace_sha256"],**raw)
    dump(out/"exp6_mechanism_degradation.json",result)
    return result

def fmt(v,n=2):
    return "—" if v is None else format(v,"."+str(n)+"f")

def report(out,main,lat,stats,audit,case,penalty,hardware):
    by={r["method"]:r for r in main if r["scope"]=="primary"}
    txt=["# Study 2B · Persistent robot degradation","",
         "At latency 3, 100 missions used three operation-triggered shocks, factor 2.8, and the same hidden base-duration tape across policies. The no-slowdown control retains all three trigger delays. The latency sweep uses the same 25 small missions at every latency. Oracle-LB is a certified bound; Oracle-Ref is a feasible zero-latency search incumbent.","",
         f"Without repair, persistent slowdown increased makespan by a paired mean of {fmt(penalty['mean'])}% (SD {fmt(penalty['sd'])}%, range {fmt(penalty['min'])}% to {fmt(penalty['max'])}%) relative to the healthy control. Healthy mean makespan was {fmt(by['no_repair']['healthy_no_repair_mean'])}.","",
         "## Primary results, 100 missions","","|Method|Mean makespan|Gain vs no repair (%)|Committed / attempted|Mean locks|Mean total lock integral|Mean messages|Mean planner ms|","|---|---:|---:|---:|---:|---:|---:|---:|"]
    for m,r in by.items():
        ratio=f"{r['committed']}/{r['attempts']}" if r.get("attempts") else "—"
        txt.append(f"|{m}|{fmt(r['makespan_mean'])}|{fmt(r['reduction_pct_mean'])}|{ratio}|{fmt(r['locks_mean'])}|{fmt(r['RT_hold_all_mean'])}|{fmt(r['messages_mean'])}|{fmt(r['planning_ms_mean'])}|")
    for title,data,levels in [("Mean makespan by topology, 20 missions each",[r for r in main if r["scope"]=="topology"],TOPOLOGIES),
                              ("Mean makespan by latency, 25 matched missions each",lat,GRID)]:
        txt+=["","## "+title,"","|Method|"+"|".join(map(str,levels))+"|","|---|"+"---:|"*len(levels)]
        lookup={(r["method"],r["level"]):r for r in data}
        for m in by:
            txt.append("|"+m+"|"+"|".join(fmt(lookup[m,k]["makespan_mean"]) for k in levels)+"|")
    txt+=["","## Primary paired makespan comparisons","","Differences use the first method minus its reference. Wins indicate a shorter makespan. Percentile intervals use 10,000 mission-level paired resamples. The confirmatory Holm family covers all declared contrasts across makespan, total lock integral, lock count and abort count within each stratum. The statistical dataset also reports the full Study 2 endpoint family and each method’s paired latency contrasts.","",
          "|Method|Reference|Mean difference|Bootstrap 95% CI|W / T / L|Holm p|Cliff δ|Paired dᶻ|","|---|---|---:|---:|---:|---:|---:|---:|"]
    for x in stats:
        if x["scope"]!="primary" or x["metric"]!="makespan": continue
        lo,hi=x["bootstrap95"]
        txt.append(f"|{x['method']}|{x['reference']}|{fmt(x['difference']['mean'])}|[{fmt(lo)}, {fmt(hi)}]|{x['wins']} / {x['ties']} / {x['losses']}|{x['p_holm']:.4g}|{fmt(x['cliffs_delta'],3)}|{fmt(x['paired_cohen_dz'],3)}|")
    txt+=["","## Integrity and mechanism","",
          f"Causal-Eq and Old-Edge matched the execution hash, realized fault history, commit outcomes and makespan in {audit['trace_equivalent_cells']}/{audit['cells']} cells. FAPR-Safe committed {audit['safe_commits']}/{audit['safe_attempts']} attempted transactions across those cells.",
          "",f"Faults attach to a predeclared operation and prefer its designated executing slots. Across {audit['total_announcements']} announcements, {audit['announcements_different_from_nominal_participant_set']} involved a crew different from the nominal target set. There were {audit['count_robot_hits_repeated_in_mission']} repeated robot hits within a mission-policy run.",
          "",f"Of {case['eligible']} eligible recorded missions, {case['all_gates_count']} met all five mechanism criteria. The predeclared ranking selected `{case['selected']}`.",
          "","|Case method|Makespan|Locks|Lock integral|Committed / attempted|","|---|---:|---:|---:|---:|"]
    for r in case["rows"]:
        if r["method"] in ("no_repair","old_edge","causal_eq","lex_direct","da_direct","fapr_safe","fapr_risk"):
            txt.append(f"|{r['method']}|{fmt(r['makespan'])}|{r['locks']}|{fmt(r['RT_hold_all'])}|{r['committed']}/{r['attempts']}|")
    old=case["counterfactual_old_edge"]; veto=case["counterfactual_lex_da"]
    if old:
        txt+=["",f"At trigger {old['trigger']}, Old-Edge delayed unchanged task {old['task']} until {fmt(old['old_edge_start'])}. Replaying the same prefix and removing only {', '.join(old['removed_resources'])} admitted it at {fmt(old['remove_only_veto_start'])}."]
    if veto:
        txt+=["",f"At trigger {veto['trigger']}, task {veto['task']} began at {fmt(veto['lex_start'])} with Lex-Direct and at {fmt(veto['da_start'])} with DA-Direct. Removing only {', '.join(veto['lex_veto'])} from the Lex frontier reproduced the earlier start at {fmt(veto['lex_partial_unlock_start'])}."]
    txt+=["","The raw selected traces, unchanged-task interventions, transaction intervals and all candidate scores are in the sibling file `exp6_mechanism_degradation.json`. The four `plot_data/degradation_*.csv` files include all strata. Per-cell effect sizes, exposure histories, attempt denominators and raw checkpoints remain available for audit.",""]
    primary_stats={(x["method"],x["reference"]):x for x in stats if x["scope"]=="primary" and x["metric"]=="makespan"}
    txt+=["## Interpretation","",
          f"The 95% paired bootstrap interval for mean slowdown without repair is [{fmt(penalty['bootstrap95'][0])}%, {fmt(penalty['bootstrap95'][1])}%]. {penalty['within_15_to_35']} of 100 missions fall within the anticipated 15%–35% range. The task generator, multiplier and seeds were held fixed.",
          "",f"No-Lease aborted {by['no_lease']['aborts']}/{by['no_lease']['attempts']} attempted transactions at primary latency. Both joint policies reduced mean makespan against No-Repair. FAPR-Safe took {fmt(primary_stats['fapr_safe','no_lease']['difference']['mean'])} more time units than No-Lease on average. FAPR-Risk had the shortest average makespan among online methods. Its comparison against No-Lease has Holm-adjusted p = {primary_stats['fapr_risk','no_lease']['p_holm']:.4g}.",
          "",f"On the selected mission, DA-Direct started the collateral task earlier. Its terminal makespan was {fmt(next(r['makespan'] for r in case['rows'] if r['method']=='da_direct'))}, compared with {fmt(next(r['makespan'] for r in case['rows'] if r['method']=='lex_direct'))} for Lex-Direct.",
          "","## Fixed physical equipment sensitivity","",
          "A second interpretation attaches each trigger to the same predeclared physical robot IDs across all policies, even after its triggering operation changes crew. Online paths with matching realized identities coincide by induction until the first divergent announcement. All divergent paths and all full-information oracle paths were executed separately.",
          "",f"Across {hardware['rows']} policy cells, {hardware['replayed_rows']} required replay, {hardware['makespan_differed_rows']} had a different makespan and FAPR-Safe experienced {hardware['safe_aborts']} aborts. In {hardware['fixed_robot_absent_from_actual_trigger_crew']} target-robot occurrences the designated equipment was outside the executing trigger crew.",
          "",f"The cohort-wide audit checked {hardware['certified_old_plan_task_bounds']:,} task start/finish pairs, {hardware['effective_duration_checks']:,} realized-duration and effective-floor identities under No-Repair, and commit status for {hardware['direct_precedence_frozen_pairs']} identical candidate bundles with Direct and Prec-Direct. It found {hardware['violations']} violations.",
          "","|Method|Reference|Mean fixed-hardware difference|95% paired CI|Holm p|","|---|---|---:|---:|---:|"]
    for x in hardware["primary_paired"]:
        if x["metric"]=="makespan" and x["method"] in ("fapr_risk","fapr_safe") and x["reference"] in ("no_repair","no_lease","old_edge"):
            lo,hi=x["bootstrap95"]
            txt.append(f"|{x['method']}|{x['reference']}|{fmt(x['difference']['mean'])}|[{fmt(lo)}, {fmt(hi)}]|{x['p_holm']:.4g}|")
    (out/STUDY/"SUMMARY_2B.md").write_text("\n".join(txt))

def analyze(out):
    base=out/STUDY
    records=[json.loads(p.read_text()) for p in sorted((base/"checkpoints").glob("*.json"))]
    audit_result=audit(records)
    rows=[r for p in records for r in p["rows"]]
    primary=[r for r in rows if r["latency"]==3]
    sweep=[r for r in rows if r["nrobots"]==16 and r["seed"]<=6005]
    assert len(primary)==1400 and len(sweep)==1750
    main=summary(primary,"primary","all"); latency=[]; stats=[]
    def contrasts(rs,scope):
        compare(stats,STUDY,scope,rs,PAIRS,("makespan","RT_hold_all","locks","aborts"),lambda r:r["mission"])
    contrasts(primary,"primary")
    # Preserve the confirmatory family above. The existing Study 2 convention is
    # also reported in its own explicitly named family, including timing endpoints.
    legacy_metrics=("makespan","sum_completion","reduction_pct","committed","attempts","commit_rate",
                    "RT_hold_all","locks","messages","planning_ms","solver_ms","wall_ms")
    compare(stats,STUDY,"study2_full_endpoints_primary",primary,PAIRS,legacy_metrics,lambda r:r["mission"])
    for top in TOPOLOGIES:
        subset=[r for r in primary if r["topology"]==top]
        main.extend(summary(subset,"topology",top)); contrasts(subset,top)
    for l in GRID:
        subset=[r for r in sweep if r["latency"]==l]
        latency.extend(summary(subset,"latency",l)); contrasts(subset,"latency_"+str(l))
    for method in METHODS:
        matched=[dict(r,method="lambda"+str(r["latency"])) for r in sweep if r["method"]==method]
        compare(stats,STUDY,"within_method_latency_"+method,matched,
                [("lambda"+str(l),"lambda3") for l in GRID if l!=3],legacy_metrics,lambda r:r["mission"])
    baseline=[r for r in primary if r["method"]=="no_repair"]
    values=[r["no_repair_degradation_pct"] for r in baseline]
    penalty=dict(describe(values),bootstrap95=bootstrap(values,"2b-no-repair-paired-percent"),
                 within_15_to_35=sum(15<=v<=35 for v in values),
                 makespan_test=paired({r["mission"]:r["makespan"] for r in baseline},{r["mission"]:r["healthy_no_repair"] for r in baseline},"2b-healthy-control",True))
    hardware=json.loads((base/"fixed_hardware_sensitivity.json").read_text())
    case=case_study(out,records)
    plot=out/"plot_data"
    csv_rows(plot/"degradation_summary.csv",main)
    csv_rows(plot/"degradation_latency.csv",latency)
    chain=("old_edge","causal_eq","prec_direct","da_direct","fapr_risk","fapr_safe")
    changes=[]
    for p in records:
        by={r["method"]:r for r in p["rows"]}
        for a,b in zip(chain,chain[1:]):
            changes.append(dict(p["spec"],method=b,reference=a,**{key:by[b][key]-by[a][key] for key in ("makespan","RT_hold_all","locks","messages","aborts")}))
    csv_rows(plot/"degradation_ablation.csv",changes)
    flat=[]
    for r in stats:
        f={k:v for k,v in r.items() if k not in ("left","right","difference","bootstrap95")}
        if r["pairs"]:
            for side in ("left","right","difference"):
                f.update({side+"_"+k:v for k,v in r[side].items()})
            f["ci_low"],f["ci_high"]=r["bootstrap95"]
        flat.append(f)
    csv_rows(plot/"degradation_paired_stats.csv",flat)
    dump(base/"statistical_summary.json",dict(audit=audit_result,primary_and_topology=main,latency=latency,
         no_repair_degradation_pct=penalty,fixed_hardware_audit={k:v for k,v in hardware.items() if k!="primary_paired"},paired=stats,mechanism={k:case[k] for k in ("eligible","selected","all_gates_count","gates")}))
    report(out,main,latency,stats,audit_result,case,penalty,hardware)

def seal(out):
    base=out/STUDY
    source=base/"code"/"fapr"
    for path in sorted(SOURCE.glob("*.py"))+sorted((SOURCE/"tests").glob("*.py"))+[SOURCE/"README.md",SOURCE/"tests"/"legacy_reference.json.gz"]:
        dest=source/path.relative_to(SOURCE)
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(path,dest)
    mpath=out/"manifest_sha256.json"
    entries=json.loads(mpath.read_text())
    def new(k):
        return k.startswith(STUDY+"/") or k.startswith("plot_data/degradation_") or k=="exp6_mechanism_degradation.json"
    old={k:v for k,v in entries.items() if not new(k)}
    for k,v in old.items():
        if sha(out/k)!=v: raise ValueError(f"prior archive changed: {k}")
    fresh=[p for p in base.rglob("*") if p.is_file()]+list((out/"plot_data").glob("degradation_*.csv"))+[out/"exp6_mechanism_degradation.json"]
    for p in fresh:
        old[p.relative_to(out).as_posix()]=sha(p)
    dump(mpath,old)
    print("Manifest files:",len(old),"new:",len(fresh),"sha256:",sha(mpath))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--seal",action="store_true")
    args=parser.parse_args()
    if args.seal: seal(args.output.resolve())
    else: analyze(args.output.resolve())
