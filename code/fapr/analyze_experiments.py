"""Paired campaign analysis, plot-ready tables and content-addressed evidence bundle."""
from __future__ import annotations

import argparse
import bisect
from collections import Counter,defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
import statistics as st

os.environ["OMP_NUM_THREADS"]="1"
os.environ["OPENBLAS_NUM_THREADS"]="1"
import numpy as np
if __package__ in ("",None):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fapr.run_experiments import STUDIES, csv_rows, dump, sha, mission_input, record_episode, build, problem_data, brute
from fapr.frontiers import solve_exact
from fapr.repair import _forecast_instance
import time
from fapr.simulator import base_plan, digest, observe, phase_clock, public_instance, resources, simulate, transaction
from fapr.causal_bounds import window_active_projected_tasks

BOOT=10000
SEED=20261130
LOWER={"committed":False,"commit_rate":False,"trace_matches_old":False,"reduction_pct":False}


def describe(x):
    x=[float(v) for v in x if v is not None and math.isfinite(v)]
    if not x:
        return dict(n=0,mean=None,sd=None,median=None,q25=None,q75=None,iqr=None,min=None,max=None,p95=None)
    q1,median,q3,p95=np.percentile(x,[25,50,75,95])
    return dict(n=len(x),mean=st.fmean(x),sd=st.stdev(x) if len(x)>1 else None,median=float(median),
                q25=float(q1),q75=float(q3),iqr=float(q3-q1),min=min(x),max=max(x),p95=float(p95))


def wilcoxon(differences):
    """Drop absolute differences <=1e-9, average tied ranks, then sign-flip."""
    x=sorted((abs(v),v>0) for v in differences if abs(v)>1e-9)
    n=len(x)
    if not x:
        return 1.,"all_ties",0
    ranks2=[]
    i=0
    while i<n:
        j=i+1
        while j<n and x[j][0]==x[i][0]:
            j+=1
        ranks2.extend([i+1+j]*(j-i))
        i=j
    signed=sum(r for r,(_,positive) in zip(ranks2,x) if positive)
    total=sum(ranks2)
    if n<=50:
        # Exact null for average ranks with ties; doubled ranks are integral.
        hist={0:1}
        for r in ranks2:
            nxt=dict(hist)
            for k,count in hist.items():
                nxt[k+r]=nxt.get(k+r,0)+count
            hist=nxt
        tail=min(signed,total-signed)
        p=min(1.,2*sum(v for k,v in hist.items() if k<=tail)/(2**n))
        return p,"exact_sign_permutation",n
    variance=sum(r*r for r in ranks2)/4
    # Continuity correction equals half the lattice spacing of the signed rank sum.
    spacing=math.gcd(*ranks2)
    z=max(0.,abs(signed-total/2)-spacing/2)/math.sqrt(variance)
    return math.erfc(z/math.sqrt(2)),"normal_average_rank_tie_variance",n


def bootstrap(x,key):
    if all(v==x[0] for v in x):
        return [x[0],x[0]]
    rng=np.random.default_rng(int.from_bytes(hashlib.sha256(f"{SEED}:{key}".encode()).digest()[:8],"big"))
    arr=np.array(x)
    draws=[]
    for _ in range(20):
        draws.extend(np.mean(arr[rng.integers(0,len(x),size=(BOOT//20,len(x)))],axis=1))
    return list(map(float,np.percentile(draws,[2.5,97.5])))


def paired(left,right,key,lower):
    names=sorted(set(left)&set(right))
    if not names:
        return dict(pairs=0)
    a=[left[i] for i in names]; b=[right[i] for i in names]
    d=[x-y for x,y in zip(a,b)]
    p,method,nz=wilcoxon(d)
    sd=st.stdev(d) if len(d)>1 else 0.
    ordered=sorted(b); n=len(a)
    cliffs=sum(bisect.bisect_left(ordered,v)-(n-bisect.bisect_right(ordered,v)) for v in a)/(n*n)
    win=sum(v< -1e-9 if lower else v>1e-9 for v in d)
    tie=sum(abs(v)<=1e-9 for v in d)
    return dict(pairs=n,left=describe(a),right=describe(b),difference=describe(d),wins=win,ties=tie,losses=n-win-tie,
                p_value=p,wilcoxon_method=method,nonzero_pairs=nz,bootstrap95=bootstrap(d,key),
                cliffs_delta=cliffs,paired_cohen_dz=st.fmean(d)/sd if sd else None,
                dz_note=None if sd else "zero or undefined SD of paired differences")


def holm(rows):
    seq=sorted((r for r in rows if r["pairs"]),key=lambda r:r["p_value"])
    prior=0.
    for i,r in enumerate(seq):
        prior=max(prior,min(1.,(len(seq)-i)*r["p_value"]))
        r["p_holm"]=prior
        r["holm_family_size"]=len(seq)


def by(rows,keys):
    groups=defaultdict(list)
    for r in rows:
        groups[tuple(r[k] for k in keys)].append(r)
    return groups


def metadata(keys,values):
    return dict(zip(keys,values))


def summaries(rows,keys,metrics):
    out=[]
    for values,rs in sorted(by(rows,keys).items()):
        for m in metrics:
            out.append(dict(metadata(keys,values),metric=m,**describe([r.get(m) for r in rs])))
    return out


def compare(out,study,scope,rows,pairs,metrics,unit):
    # Collapse replicated measurements within a mission/instance before inference.
    allrows=defaultdict(lambda:defaultdict(list))
    for r in rows:
        for m in metrics:
            if r.get(m) is not None:
                allrows[r["method"],m][unit(r)].append(r[m])
    family=[]
    for a,b in pairs:
        for m in metrics:
            x={k:st.fmean(v) for k,v in allrows[a,m].items()}
            y={k:st.fmean(v) for k,v in allrows[b,m].items()}
            tag="|".join((study,scope,a,b,m))
            result=paired(x,y,tag,LOWER.get(m,True))
            family.append(dict(study=study,scope=scope,method=a,reference=b,metric=m,**result))
    # Predeclared family: all method contrasts and endpoints within this study stratum.
    holm(family)
    out.extend(family)


def read_rows(out,i):
    allrows=[]
    for p in sorted((out/STUDIES[i]/"checkpoints").glob("*.json")):
        allrows+=json.loads(p.read_text())["rows"]
    expected=json.loads((out/STUDIES[i]/"summary.json").read_text())
    assert expected["rows"]==len(allrows)
    return allrows


FIX_PAIRS=[("causal_eq","static_eq"),("causal_eq","old_edge"),("prec_direct","lex_direct"),
           ("da_direct","lex_direct"),("da_direct","prec_direct"),("da_direct","old_edge")]
ROLL_PAIRS=[(a,b) for a in ("fapr_safe","fapr_risk") for b in
            ("no_repair","no_lease","rescue_pause","old_edge","cbba_pr_freeze","da_direct")]
CHAIN=["old_edge","causal_eq","prec_direct","da_direct","fapr_risk","fapr_safe"]
ROLL_PAIRS=list(dict.fromkeys(ROLL_PAIRS+FIX_PAIRS+list(zip(CHAIN[1:],CHAIN[:-1]))))


def projection_counts(out):
    archive=json.loads((out/"inputs/frozen_candidates.json").read_text())["cases"]
    rows=[]
    for path in sorted((out/STUDIES[0]/"checkpoints").glob("*.json")):
        q=json.loads(path.read_text())
        spec=q["spec"]
        a=archive[spec["key"]]["instance"] if spec["kind"]=="legacy" else build(spec)
        s=simulate(a,until=a["trigger_time"]); old=s["plan"]; p=public_instance(a,old)
        obs=[observe(a,s,old[a["trigger_task"]]["team"][0])]
        c={int(i):x for i,x in q["candidate"].items()}
        for lat,rs in by(q["rows"],["latency"]).items():
            timing=phase_clock(s["time"],lat[0])
            sets=window_active_projected_tasks(p,old,c,obs,timing["protect"],timing["prepare"])
            # Check the archived count of surviving causal-window rows.
            assert len(sets["causal"])==rs[0]["window_rows"] and len(sets["static"])==rs[0]["static_rows"]
            rows.append(dict(case=spec["key"],latency=lat[0],source=rs[0]["source"],cohort=rs[0]["cohort"],
                static=len(sets["static"]),window=len(sets["window"]),causal=len(sets["causal"]),
                removed_by_window=len(sets["static"]-sets["window"]),
                removed_by_ancestry=len(sets["window"]-sets["causal"]),U=len(sets["universe"]),
                changed=len(sets["changed"])))
    csv_rows(out/"plot_data/projection_counts.csv",rows)


def collision_witness(a,lex,da):
    """A same-prefix intervention removing only the collateral task's Lex veto."""
    def prefixes(result):
        prior=simulate(a,until=0)
        phases={}
        for r in result["transactions"]:
            s=simulate(a,until=r["trigger_time"],resume=prior)
            phases[r["trigger"]]=(s,r)
            prior,_=transaction(a,s,r["proposed_plan"],r["locks"],3)
        return phases
    x,y=prefixes(lex),prefixes(da)
    for trigger in sorted(set(x)&set(y)):
        state,l=x[trigger]; other,d=y[trigger]
        if (state["time"]!=other["time"] or digest(state["events"])!=digest(other["events"]) or
                state["plan"]!=other["plan"] or l["proposed_plan"]!=d["proposed_plan"] or not l["changed_tasks"]):
            continue
        old=state["plan"]; edges={i:resources(a,old,i) for i in old}
        prot=l["t_prot"]; prep=l["t_prepare"]
        start=simulate(a,until=prot,resume=state)
        lx=set(l["locks"]); dx=set(d["locks"])
        locked=simulate(a,until=prep,resume=start,locks=lx)
        da_state=simulate(a,until=prep,resume=start,locks=dx)
        for i,t in sorted(da_state["started"].items(),key=lambda v:(v[1],v[0])):
            if i in l["changed_tasks"] or t<=prot or t>=locked["started"].get(i,math.inf)-1e-9:
                continue
            veto=edges[i]&lx
            if not veto or edges[i]&dx: continue
            freed=simulate(a,until=prep,resume=start,locks=lx-veto)
            if freed["started"].get(i,math.inf)>=locked["started"].get(i,math.inf)-1e-9:
                continue
            return dict(trigger=trigger,task=i,common_prefix=digest(state["events"]),candidate=digest(l["proposed_plan"]),
                protect=prot,prepare=prep,lex_veto=sorted(veto),da_start=t,lex_start=lex["state"]["started"][i],
                lex_partial_unlock_start=freed["started"][i],incidence_degree={r:sum(r in e for e in edges.values()) for r in veto})
    return None


def verify_mechanism(out):
    initial=json.loads((out/"exp6_mechanism_trace.json").read_text())
    ranked=[]
    for entry in initial["eligible_cases"]:
        q=json.loads((out/STUDIES[1]/"checkpoints"/(entry["case"]+".json")).read_text())
        spec=q["spec"]; rows={r["method"]:r for r in q["rows"]}; a,ts=mission_input(spec,1)
        _,lex=record_episode(a,ts,"lex_direct",3); _,da=record_episode(a,ts,"da_direct",3)
        wit=collision_witness(a,lex,da)
        gates=dict(entry["gates"],fewer_selected_locks=rows["causal_eq"]["locks"]<rows["old_edge"]["locks"],
                   verified_collateral_veto=wit is not None)
        ranked.append((spec,gates,wit,rows))
    spec,gates,wit,rows=min(ranked,key=lambda v:(-sum(v[1].values()),v[0]["key"]))
    a,ts=mission_input(spec,1); methods={}
    for method in ("no_repair","old_edge","lex_direct","causal_eq","da_direct","fapr_safe"):
        _,res=record_episode(a,ts,method,3)
        assert res["trace_sha256"]==rows[method]["trace_hash"]
        methods[method]=dict(events=res["state"]["events"],terminal_completions=res["state"]["finished"],
                            transactions=[{k:r[k] for k in ("trigger","trigger_time","changed_tasks","proposed_plan","locks",
                            "status","participants","lease_activation","lease_release","t_prepare","phases","lock_intervals",
                            "RT_hold_all","messages")} for r in res["transactions"]],row=rows[method])
    traces={m:next((dict(index=i,reference=x,actual=y) for i,(x,y) in enumerate(zip(methods["old_edge"]["events"],
            r["events"])) if x!=y),None) for m,r in methods.items()}
    dump(out/"exp6_mechanism_trace.json",dict(case=spec["key"],spec=spec,qualifying_cases=sum(all(g.values())
         for _,g,_,_ in ranked),examined=len(ranked),gates=gates,selection="maximize eight Boolean criteria then case ID",
         eligible_cases=[dict(case=s["key"],gates=g,collision_witness=w) for s,g,w,_ in ranked],instance=a,
         triggers=ts,methods=methods,first_divergent_events=traces,collision_witness=wit))


def supplemental_br(out,scales):
    """Time the second exact backend independently on each saved frontier."""
    csv_path=out/"plot_data/solver_br_records.csv"
    receipt=out/"plot_data/solver_br_records.json"
    protocol=json.loads((out/"protocol.json").read_text())
    if receipt.exists():
        saved=json.loads(receipt.read_text())
        if saved["protocol"]!=protocol["version"]:
            raise ValueError("solver benchmark protocol mismatch")
        return saved["rows"]
    ref={(r["case"],r["family"]):r for r in scales if r["solver"]=="exact"}
    rows=[]
    for path in sorted((out/STUDIES[3]/"checkpoints").glob("*.json")):
        job=json.loads(path.read_text())
        a=build(job["spec"])
        state=simulate(a,until=a["trigger_time"]); old=state["plan"]; public=public_instance(a,old)
        obs=[observe(a,state,old[a["trigger_task"]]["team"][0])]
        c={int(i):v for i,v in job["candidate"].items()}
        f=simulate(_forecast_instance(public,obs))
        ps=problem_data((a,state,public,obs,f,c),3)
        for fam in ("direct","causal_eq","da_direct"):
            base=ref[job["spec"]["key"],fam]
            tic=time.perf_counter(); sol=solve_exact(**ps[fam],backend="br"); ms=1000*(time.perf_counter()-tic)
            assert sol.cost==base["optimal_cost"] and abs(sol.disruption-base["optimal_disruption"])<1e-6
            rows.append(dict(base,solver="exact_br",solver_ms=ms))
    csv_rows(csv_path,rows)
    dump(receipt,dict(protocol=protocol["version"],rows=rows))
    return rows


def full_universe_enumeration(out,scales):
    """Benchmark the literal candidate U alongside the hard-incidence implementation."""
    receipt=out/"plot_data/enumeration_full_U.json"
    protocol=json.loads((out/"protocol.json").read_text())["version"]
    if receipt.exists():
        data=json.loads(receipt.read_text())
        assert data["protocol"]==protocol
        return data["rows"]
    lookup={(r["case"],r["family"]):r for r in scales if r["solver"]=="enumeration"}
    rows=[]
    for path in sorted((out/STUDIES[3]/"checkpoints").glob("*.json")):
        job=json.loads(path.read_text()); case=job["spec"]["key"]; ps=None
        for fam in ("direct","causal_eq","da_direct"):
            ref=lookup[case,fam]
            rr=dict(ref,solver="enumeration_full_U")
            if ref["universe"]>20:
                rr.update(status="size_cap",solver_ms=None,locks=None,disruption=None,gap_pct=None,tied_disruption_gap=None)
            elif ref["input_vertices"]!=ref["universe"]:
                if ps is None:
                    a=build(job["spec"]); state=simulate(a,until=a["trigger_time"]); old=state["plan"]
                    pub=public_instance(a,old); obs=[observe(a,state,old[a["trigger_task"]]["team"][0])]
                    f=simulate(_forecast_instance(pub,obs)); c={int(i):v for i,v in job["candidate"].items()}
                    ps=problem_data((a,state,pub,obs,f,c),3)
                pr=ps[fam]; U=frozenset(pr["weights"])
                tic=time.perf_counter()
                # Redundant universe row forces the literal unreduced enumeration domain.
                L,status=brute(dict(pr,edges=pr["edges"]+[U])) if pr["edges"] else (frozenset(),"optimal")
                elapsed=time.perf_counter()-tic
                cost=None if L is None else len(L)
                g=None if L is None else sum(w for e,w in pr["collateral"].values() if e&L)
                if status=="optimal":
                    assert cost==ref["optimal_cost"] and abs(g-ref["optimal_disruption"])<1e-6
                rr.update(status=status,solver_ms=1000*elapsed,locks=cost,disruption=g,
                          gap_pct=0. if status=="optimal" else None,tied_disruption_gap=0. if status=="optimal" else None)
            rows.append(rr)
    dump(receipt,dict(protocol=protocol,rows=rows))
    return rows


def analyze(out):
    projection_counts(out)
    verify_mechanism(out)
    stats=[]
    rr=[read_rows(out,i) for i in range(5)]
    plots=out/"plot_data"
    fixed,rolling,robust,scales,radii=rr
    fxmetrics=("makespan","sum_completion","locks","RT_acct","RT_hold_all","disruption","solver_ms","committed")
    csv_rows(plots/"fixed_summary.csv",summaries(fixed,["cohort","source","latency","method"],fxmetrics))
    # Repeated latencies and both candidate sources share the same physical input.
    for coh in ("original","fresh","generated"):
        group=[r for r in fixed if r["cohort"]==coh]
        for lat in sorted({r["latency"] for r in group}):
            sub=[r for r in group if r["latency"]==lat]
            compare(stats,"study1",f"{coh}_lambda{lat}",sub,FIX_PAIRS+[(f"da_alpha_{v:g}","da_direct") for v in (.1,.5,1.,5.,20.)],fxmetrics,lambda r:r["instance_hash"])
        for src in sorted({r["source"] for r in group}):
            sub=[r for r in group if r["latency"]==3 and r["source"]==src]
            if coh!="generated":
                compare(stats,"study1",f"{coh}_{src}_lambda3",sub,FIX_PAIRS,fxmetrics,lambda r:r["instance_hash"])
    spikes=[]
    for (case,lat),rs in by(fixed,["case","latency"]).items():
        methods={r["method"]:r for r in rs}
        old,lex,da=[methods[x]["makespan"] for x in ("old_edge","lex_direct","da_direct")]
        spikes.append(dict(case=case,latency=lat,cohort=rs[0]["cohort"],source=rs[0]["source"],
            old=old,lex=lex,da=da,lex_penalty=lex-old,da_penalty=da-old,
            adverse=lex>old+1e-9,eliminated=lex>old+1e-9 and da<=old+1e-9,
            mitigated=lex>old+1e-9 and da<lex-1e-9))
    csv_rows(plots/"adverse_spikes.csv",spikes)
    pareto_spikes=[]
    for (case,lat),rs in by(fixed,["case","latency"]).items():
        methods={r["method"]:r for r in rs}
        lex,old=(methods[m]["makespan"] for m in ("lex_direct","old_edge"))
        for m,r in methods.items():
            if m.startswith("da_"):
                pareto_spikes.append(dict(case=case,latency=lat,cohort=r["cohort"],source=r["source"],method=m,
                    makespan=r["makespan"],lex=lex,old=old,locks=r["locks"],disruption=r["disruption"],
                    adverse=int(lex>old+1e-9),eliminated=int(lex>old+1e-9 and r["makespan"]<=old+1e-9)))
    csv_rows(plots/"pareto_spike_outcomes.csv",pareto_spikes)
    witness=next(r for r in spikes if r["case"]=="original-sequential-instance_20261006316_16_dense" and r["latency"]==3)
    mission_metrics=("makespan","sum_completion","reduction_pct","committed","attempts","commit_rate","RT_hold_all",
                     "locks","messages","planning_ms","solver_ms","wall_ms")
    csv_rows(plots/"rolling_summary.csv",summaries(rolling,["topology","scale","latency","method"],mission_metrics))
    for lat in sorted({r["latency"] for r in rolling}):
        sub=[r for r in rolling if r["latency"]==lat and r["method"]!="oracle_lb"]
        compare(stats,"study2",f"lambda{lat}",sub,ROLL_PAIRS,mission_metrics,lambda r:r["case"])
    for m in sorted({r["method"] for r in rolling if r["method"]!="oracle_lb"}):
        sweep=[dict(r,method="lambda"+str(r["latency"])) for r in rolling if r["method"]==m and r["scale"]==16 and r["seed"]<=2005]
        compare(stats,"study2_latency",m,sweep,[(f"lambda{lat}","lambda3") for lat in (0,1,2,5)],
                mission_metrics,lambda r:(r["topology"],r["seed"]))
    ablation=[]
    for (case,),rs in by(rolling,["case"]).items():
        methods={r["method"]:r for r in rs}
        for a,b in zip(CHAIN[1:],CHAIN[:-1]):
            ablation.append(dict(case=case,latency=rs[0]["latency"],method=a,reference=b,
                **{q:methods[a][q]-methods[b][q] if methods[a].get(q) is not None and methods[b].get(q) is not None else None
                   for q in mission_metrics}))
    csv_rows(plots/"rolling_ablation.csv",ablation)
    robust_metrics=("makespan","committed","attempts","commit_rate","abort_rate","RT_hold_all","trace_matches_old")
    csv_rows(plots/"uncertainty_summary.csv",summaries(robust,["regime","method"],robust_metrics))
    for regime in sorted({r["regime"] for r in robust}):
        sub=[r for r in robust if r["regime"]==regime]
        names={r["method"] for r in sub}
        pairs=[(a,b) for a,b in ROLL_PAIRS if a in names and b in names]
        compare(stats,"study3",regime,sub,pairs,robust_metrics,lambda r:r["case"])
    for m in sorted({r["method"] for r in robust}):
        sub=[dict(r,method=r["regime"]) for r in robust if r["method"]==m]
        compare(stats,"study3_regimes",m,sub,[(x,"two_sided") for x in ("delay_only","miss_05","miss_10","miss_20","miss_30")],
                robust_metrics,lambda r:(r["topology"],r["seed"]))
    pooled=[]
    for study,rs,keys in (("study2",rolling,["latency","method"]),("study3",robust,["regime","method"])):
        for val,sub in sorted(by([r for r in rs if r["method"]!="oracle_lb"],keys).items()):
            n=sum(r["attempts"] for r in sub); s=sum(r["committed"] for r in sub)
            pooled.append(dict(study=study,**metadata(keys,val),missions=len(sub),attempts=n,commits=s,aborts=n-s,
                         commit_pct=100*s/n if n else None,trace_equal=sum(r["trace_matches_old"] for r in sub),
                         mean_makespan=st.fmean(r["makespan"] for r in sub),
                         mean_delta_pct=st.fmean(r["reduction_pct"] for r in sub)))
    csv_rows(plots/"pooled_commit_rates.csv",pooled)
    scales=scales+supplemental_br(out,scales)+full_universe_enumeration(out,scales)
    for r in scales:
        g=r["tied_disruption_gap"]; opt=r["optimal_disruption"]
        r["tied_disruption_gap_pct"]=None if g is None or (opt==0 and g>0) else (100*g/opt if opt else 0.)
    csv_rows(plots/"solver_quality.csv",scales)
    csv_rows(plots/"solver_summary.csv",summaries(scales,["scale","family","solver"],
             ["solver_ms","gap_pct","tied_disruption_gap","tied_disruption_gap_pct","vertex_reduction_pct","edge_reduction_pct"]))
    status=Counter((r["scale"],r["family"],r["solver"],r["status"]) for r in scales)
    csv_rows(plots/"solver_status.csv",[dict(scale=q[0],family=q[1],solver=q[2],status=q[3],count=v) for q,v in sorted(status.items())])
    exact=[r for r in scales if r["solver"]=="exact" and r["family"]=="direct"]
    csv_rows(plots/"online_scalability.csv",summaries(exact,["scale","topology"],["online_wall_ms","online_planning_ms"]))
    for fam in sorted({r["family"] for r in scales}):
        sub=[dict(r,method=r["solver"]) for r in scales if r["family"]==fam and r["status"] in ("optimal","feasible")]
        compare(stats,"study4",fam,sub,[(m,"exact") for m in ("raw_cbc","exact_br","fast","enumeration_full_U","enumeration","greedy","primal_dual")],
                ("solver_ms","gap_pct","tied_disruption_gap","tied_disruption_gap_pct"),lambda r:r["case"])
    classes=Counter((r["cohort"],r["direct"],r["equivalent"],r["category"]) for r in radii)
    csv_rows(plots/"radius_classes.csv",[dict(cohort=q[0],direct=q[1],equivalent=q[2],category=q[3],count=c)
             for q,c in sorted(classes.items())])
    csv_rows(plots/"radius_distribution.csv",summaries(radii,["cohort","direct","equivalent"],["radius","premium","solver_ms"]))
    opt=[r for r in radii if r.get("M_lex") is not None and r["direct"]=="direct"]
    csv_rows(plots/"complete_optimum_classes.csv",opt)
    sub=[dict(case=r["case"],method=m,makespan=r[key]) for r in opt for m,key in
         (("da_direct","M_da"),("lex_direct","M_lex"),("class_min","M_min"),("class_max","M_max"))]
    compare(stats,"study5","complete_classes",sub,[("da_direct",m) for m in ("lex_direct","class_min","class_max")],
            ["makespan"],lambda r:r["case"].split("-",2)[2])
    dump(out/"statistical_summary.json",dict(bootstrap_samples=BOOT,seed=SEED,difference="method minus reference",
         experimental_unit="physical instance or mission; shared source values averaged within instance",
         adjustment="Holm over all endpoints and contrasts per study and displayed scope",
         cliffs_delta="unpaired marginal stochastic dominance; positive means larger raw method values",
         comparisons=stats))
    flat=[]
    for r in stats:
        row={k:v for k,v in r.items() if k not in ("left","right","difference","bootstrap95")}
        for field in ("left","right","difference"):
            for k,x in r.get(field,{}).items(): row[field+"_"+k]=x
        if r.get("bootstrap95"):
            row["ci_low"],row["ci_high"]=r["bootstrap95"]
        flat.append(row)
    csv_rows(plots/"paired_statistics.csv",flat)
    return rr,stats,spikes,witness,pooled


def report(out,rr,stats,spikes,witness,pooled):
    protocol=json.loads((out/"protocol.json").read_text())
    mech=json.loads((out/"exp6_mechanism_trace.json").read_text())
    eq=[r for r in rr[0] if r["method"]=="causal_eq"]
    primary=[r for r in spikes if r["latency"]==3]
    adv=[r for r in primary if r["adverse"]]
    scale=[r for r in rr[3] if r["solver"]=="exact" and r["family"]=="direct" and r["scale"]==128]
    lines=["# FAPR Computational Summary", "",
        f"Executed with Python {protocol['python']} and PuLP {protocol['pulp']} using {protocol['workers']} worker processes (1 thread/process).",
        "", "## Study Coverage", "", "| Study | Jobs | Rows |","|---|---:|---:|"]
    for i,rs in enumerate(rr):
        lines.append(f"| {STUDIES[i]} | {len(protocol['jobs'][STUDIES[i]])} | {len(rs)} |")
    lines.extend(["", "## Fixed-Candidate Traces", "",
        f"Causal-Eq matched Old-Edge on {sum(r['trace_matches_old'] for r in eq)}/{len(eq)} realizations. "
        f"At lambda=3, {len(adv)}/{len(primary)} Lex-Direct cases increased makespan relative to Old-Edge; "
        f"DA-Direct mitigated {sum(r['mitigated'] for r in adv)} and eliminated {sum(r['eliminated'] for r in adv)}.",
        f"Witness {witness['case']}: Old-Edge={witness['old']:g}, Lex-Direct={witness['lex']:g}, DA-Direct={witness['da']:g}.",
        "", "## Rolling Missions", "",
        "| Method | Mean makespan | Mean delta (%) | Commits / Attempts |","|---|---:|---:|---:|"])
    for r in pooled:
        if r["study"]=="study2" and r["latency"]==3:
            lines.append(f"| {r['method']} | {r['mean_makespan']:.3f} | {r['mean_delta_pct']:.2f}% | {r['commits']} / {r['attempts']} |")
    lines.extend(["","| Duration model | Causal-Eq trace match | FAPR-Safe commits / attempts |","|---|---:|---:|"])
    for regime in sorted({r["regime"] for r in rr[2]}):
        q={r["method"]:r for r in pooled if r["study"]=="study3" and r["regime"]==regime}
        lines.append(f"| {regime} | {q['causal_eq']['trace_equal']} / {q['causal_eq']['missions']} | {q['fapr_safe']['commits']} / {q['fapr_safe']['attempts']} |")
    lines.extend(["","## Scaling, Stability Radii, and Mechanism Replay","",
        f"At N=128 (800 tasks), exact solver online median was {st.median(r['online_wall_ms'] for r in scale)/1000:.3f} s "
        f"(max {max(r['online_wall_ms'] for r in scale)/1000:.3f} s). "
        f"Computed {len(rr[4])} stability radii; screened {mech['examined']} candidates ({mech['qualifying_cases']} qualifying).",
        "", "## Paired Statistics", "",
        f"Total pre-specified contrasts: {len(stats)} (exported in plot_data/paired_statistics.csv).", "",
        "| Scope | Method / Reference | Pairs | Mean diff [95% CI] | W / T / L | Holm p |","|---|---|---:|---:|---:|---:|"])
    for r in stats:
        if r["study"] not in ("study1","study2","study3") or r["metric"]!="makespan" or not r["pairs"]:
            continue
        if r["scope"] not in ("lambda3","original_lambda3","fresh_lambda3","generated_lambda3","two_sided","delay_only","miss_30"):
            continue
        ci=r["bootstrap95"]
        lines.append(f"| {r['scope']} | {r['method']} / {r['reference']} | {r['pairs']} | {r['difference']['mean']:.3f} [{ci[0]:.3f}, {ci[1]:.3f}] | {r['wins']} / {r['ties']} / {r['losses']} | {r['p_holm']:.3g} |")
    (out/"SUMMARY_REPORT.md").write_text("\n".join(lines))


def audit_outputs(out,rr,stats):
    protocol=json.loads((out/"protocol.json").read_text())
    counts=[len(protocol["jobs"][name]) for name in STUDIES[:5]]
    assert counts==[216,200,180,160,168]
    fixed,rolling,robust,scales,radii=rr
    assert [len(x) for x in rr]==[8322,2800,1440,2880,504]
    for i,name in enumerate(STUDIES[:5]):
        specs={s["key"]:s for s in protocol["jobs"][name]}
        for path in (out/name/"checkpoints").glob("*.json"):
            q=json.loads(path.read_text())
            assert specs.pop(path.stem)==q["spec"] and q["version"]==protocol["version"]
        assert not specs
    groups=by(fixed,["case","latency"])
    strata=Counter()
    for rs in groups.values():
        assert len({r["candidate_hash"] for r in rs})==1 and len({r["method"] for r in rs})==len(rs)
        eq=next(r for r in rs if r["method"]=="causal_eq")
        assert eq["trace_matches_old"]==1
        strata[eq["cohort"]]+=1
    assert strata=={"original":192,"fresh":192,"generated":360}
    assert all(len(rs)==14 for rs in by(rolling,["case"]).values())
    assert all(len(rs)==8 for rs in by(robust,["case"]).values())
    safe=[r for r in rolling+robust if r["method"]=="fapr_safe" and not r["regime"].startswith("miss")]
    assert all(r["aborts"]==0 for r in safe)
    assert all(abs(r["gap_pct"])<=1e-8 and abs(r["tied_disruption_gap"])<=1e-6 for r in scales if r["status"]=="optimal")
    full=[r for r in radii if r["direct"]=="direct" and r["cohort"]=="legacy"]
    assert len(full)==48
    for r in stats:
        if r["pairs"]:
            assert r["wins"]+r["ties"]+r["losses"]==r["pairs"]
            assert 0<=r["p_value"]<=r["p_holm"]<=1
            assert r["bootstrap95"][0]<=r["bootstrap95"][1]
    mech=json.loads((out/"exp6_mechanism_trace.json").read_text())
    for m,r in mech["methods"].items():
        assert r["row"]["trace_hash"]==digest(r["events"])
        assert max(r["terminal_completions"].values())==r["row"]["makespan"]
        rt=sum((x["end"]-x["start"])*len(x["locks"]) for tx in r["transactions"] for x in tx["lock_intervals"])
        assert abs(rt-r["row"]["RT_hold_all"])<1e-8
    archive=json.loads((out/"inputs/frozen_candidates.json").read_text())["cases"]
    key="original-sequential-instance_20261006316_16_dense"
    item=archive[key]; a=item["instance"]; c={int(i):x for i,x in item["candidate"].items()}
    state=simulate(a,until=a["trigger_time"]); methods={}
    for row in groups[key,3]:
        final,r=transaction(a,state,c,row["lease_set"],3,finish=True)
        assert r["trace_sha256"]==row["trace_hash"]
        methods[row["method"]]=dict(leases=row["lease_set"],makespan=r["makespan"],events=final["events"],
            task31=dict(start=final["started"][31],end=final["finished"][31]),lock_intervals=r["lock_intervals"])
    dump(out/"plot_data/task31_witness.json",dict(case=key,candidate_hash=digest(c),methods=methods))
    dump(out/"campaign_audit.json",dict(protocol=protocol["version"],independent_jobs=counts,raw_rows=[len(r) for r in rr],
        fixed_trace_pairs=dict(strata),well_specified_safe_attempts=sum(r["attempts"] for r in safe),well_specified_aborts=0,
        complete_classes=48,class_members_replayed=sum(r["optimum_count"] for r in full),
        supplemental_BandR_rows=len(json.loads((out/"plot_data/solver_br_records.json").read_text())["rows"]),
        paired_contrasts=len(stats),witness_mission_replays=len(mech["methods"]),task31_replays=len(methods),
        discrepancies=0))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--finalize-existing",action="store_true",help="re-audit completed analysis and seal manifest")
    args=parser.parse_args(); out=args.out.resolve()
    # Independently check the exact signed-rank implementation on tied ranks.
    import itertools
    v=[1.,-1.,2.,-3.]
    ranks=(1.5,1.5,3.,4.)
    signed=sum(r for r,x in zip(ranks,v) if x>0)
    null=[sum(r*b for r,b in zip(ranks,bits)) for bits in itertools.product((0,1),repeat=len(v))]
    assert abs(wilcoxon(v)[0]-min(1,2*sum(x<=min(signed,sum(ranks)-signed) for x in null)/len(null)))<1e-12
    if args.finalize_existing:
        rr=[read_rows(out,i) for i in range(5)]
        stats=json.loads((out/"statistical_summary.json").read_text())["comparisons"]
        import csv
        with (out/"plot_data/adverse_spikes.csv").open() as fp:
            spikes=[{**r,"latency":int(float(r["latency"])),**{k:float(r[k]) for k in ("lex","old","da")},
                    **{k:r[k]=="True" for k in ("adverse","eliminated","mitigated")}} for r in csv.DictReader(fp)]
        witness=next(r for r in spikes if r["case"]=="original-sequential-instance_20261006316_16_dense" and r["latency"]==3)
        with (out/"plot_data/pooled_commit_rates.csv").open() as fp:
            pooled=[{**r,**{k:int(r[k]) for k in ("attempts","commits","trace_equal","missions")},
                    "latency":int(r["latency"]) if r.get("latency") else None,
                    "mean_makespan":float(r["mean_makespan"]),"mean_delta_pct":float(r["mean_delta_pct"])}
                    for r in csv.DictReader(fp)]
    else:
        rr,stats,spikes,witness,pooled=analyze(out)
    audit_outputs(out,rr,stats)
    report(out,rr,stats,spikes,witness,pooled)
    source=Path(__file__).resolve().parent
    bundle=out/"code"/"fapr"
    bundle.mkdir(parents=True,exist_ok=True)
    shutil.copytree(source,bundle,dirs_exist_ok=True,ignore=shutil.ignore_patterns("__pycache__","*.pyc"))
    manifest={str(p.relative_to(out)):sha(p) for p in sorted(out.rglob("*")) if p.is_file() and p.name!="manifest_sha256.json"}
    dump(out/"manifest_sha256.json",manifest)
    print(json.dumps(dict(study_rows=[len(r) for r in rr],comparisons=len(stats),manifest_files=len(manifest),
                          mechanism_witness=json.loads((out/"exp6_mechanism_trace.json").read_text())["qualifying_cases"])))


if __name__=="__main__":
    main()
