"""Reconcile the moving-clock comparison and replay selected decisions at logged times.

--replay rebuilds the 30 public inputs and replays each of the 360 two-sided
executions. It takes the choice of proposal and the elapsed time as recorded.
It does not rerun search or timing. Standard library only.
"""
import argparse
from collections import defaultdict
import csv
from itertools import product
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
POLICIES = ("fapr_2s_safe", "fapr_2s_layered")
RATES = (0., .5, 1.)


def audit(data):
    source = json.loads((HERE / "clock_receipts.json").read_text(encoding="utf-8"))
    manifest = next(data / name for name in ("campaign_manifest_sha256.json", "manifest_sha256_blinded.json")
                    if (data / name).is_file())
    files = json.loads(manifest.read_bytes())["files"]
    panel = defaultdict(dict)
    with (data / "mission_rows.csv").open(newline="",encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if row["stage"]=="deadline" and row["method"].startswith("fapr_2s_"):
                slot = panel[row["mission"]]
                k = row["method"],float(row["gamma"])
                assert k not in slot
                slot[k] = row
    assert len(panel)==30 and panel.keys()==source.keys()
    nchecks = trimmed = abstain = kept = previous = 0
    delta = {True: [], False: []}
    for m, record in source.items():
        assert files["deadline/"+m+".json"]==record["checkpoint"]
        rows = panel[m]
        assert len(rows)==12
        for policy,rate in product(POLICIES,RATES):
            item = record[policy]
            now = item["bundle"]
            before = set(item["selected_core"])
            orig = set(map(int,item["selected_edits"]))
            assert before<=orig
            left, right = (rows[policy+suffix,rate] for suffix in ("","_recert"))
            for row in (left,right):
                assert row["instance_hash"]==record["instance_hash"] and int(row["serviced"])==1
                assert int(row["core"])==int(row["core_accepted"])
            assert int(left["core"])==len(before) and int(left["edited"])==len(orig)
            previous += len(before)
            pruned = item["pruned"].get(str(rate))
            after = before if pruned is None else set(pruned["selected_core"])
            lost = before-after
            assert after<=before and len(after)==int(right["core"])
            assert len(lost)==int(right["recert_trimmed"])
            assert len(orig-lost)==int(right["edited"])
            assert int(right["recert_abstained"])==int(bool(orig) and orig==lost)
            if pruned:
                assert lost and set(pruned["recert_minima"])<=after
                assert pruned["effective_activation"]==now+3+rate*float(right["planning_s"])
                if after:
                    assert pruned["recert_min_lower"]>pruned["effective_activation"]
            kept += len(after)
            trimmed += len(lost)
            abstain += int(right["recert_abstained"])
            nchecks += int(right["recert_rechecks"])
            if int(left["scale"])==200 and rate==1 and policy==POLICIES[1]:
                delta[bool(lost)].append(float(right["makespan"])-float(left["makespan"]))
    assert (nchecks,trimmed,abstain,kept,previous)==(354,20,5,571,591)
    print("180 pairs, retained cores:",kept,"originally designated:",previous,
          "checks:",nchecks,"trimmed:",trimmed,"abstained:",abstain)
    assert len(delta[True])==2 and len(delta[False])==8 and max(delta[True])<0
    print("Layered, N=200 at unit conversion, summed makespan changes by subset:",
          {("with pruning" if k else "without pruning"):round(math.fsum(v),4) for k,v in delta.items()})
    print("Mean change over all ten:",round(math.fsum(delta[True]+delta[False])/10,4),flush=True)
    return source,panel


def replay(root, data, panel):
    sys.path[:0]=[str(root/"code"),str(root/"campaign")]
    from cohorts import instance
    from fapr import repair,run_experiments
    from fapr.causal_bounds import obs_started,precedence_minimal_changed
    from fapr.online_planner import cover,pinned_checkpoint,NoPrefix,compute_twosided_bounds,exposure
    from fapr.partial_commit import units,transaction
    from fapr.simulator import simulate,observe,base_plan,public_instance,resources,digest
    count,continued,outside_count = 0,0,0
    for s in run_experiments.jobs(3,{}):
        m=s["key"]
        if m not in data:
            continue
        record=data[m]
        a,(trigger,)=instance(dict(s,group="scale"))
        assert digest(a)==record["instance_hash"]
        state=simulate(a,resume=simulate(a,until=0),stop_on={trigger})
        now=state["time"]
        public=public_instance(a,state["plan"],state=state)
        old=base_plan(public)
        public.update(decision_time=now,wc_epoch=0.,prior_start_upper={})
        owners=repair.select_observers(public,trigger,2)
        obs=[observe(a,state,owners[0])]
        rounds=[[r] for r in owners[1:]]+[[]]*(4-len(owners[1:]))
        bundle=digest([public,obs,trigger,now,3])
        starts=compute_twosided_bounds(public,obs,now+3)["starts"]
        safe={i for i in old if starts[i]>now+3}-obs_started(obs)
        nominal=repair._forecast_instance(public,obs)
        try:
            prefix=pinned_checkpoint(public,obs,now,nominal)
            prefix=dict(prefix,time=math.nextafter(now,math.inf))
        except NoPrefix:
            prefix=simulate(nominal,until=now)
        forecast=simulate(nominal,resume=prefix)
        charges=exposure(public,forecast,now+3,now+16)
        for method in POLICIES:
            item=record[method]
            mode="atomic" if method==POLICIES[0] else "task"
            assert (trigger,now,bundle)==(item["tid"],item["bundle"],item["bundle_hash"])
            changes={int(k):v for k,v in item["selected_edits"].items()}
            assert set(changes)&safe==set(item["selected_core"])
            prop={**old,**changes}
            L0=cover(public,old,prop,obs,now+3,now+16,charges,starts,safe,mode,False,True) if changes else set()
            core0=set(item["selected_core"])
            groups0=units(public,old,prop,mode)
            for rate,check in product(RATES,(False,True)):
                row=panel[m][method+("_recert" if check else ""),rate]
                late=rate*float(row["planning_s"])
                clock=now+3+late
                proposals,locks,groups,core=prop,set(L0),groups0,core0
                nchecks=0
                while check:
                    mins=precedence_minimal_changed(public,core)
                    nchecks+=len(mins)
                    invalid={i for i in mins if starts[i]<=clock}
                    if not invalid:
                        break
                    remove=set().union(*(g for g in groups if g & invalid))
                    assert remove
                    proposals={i:old[i] if i in remove else v for i,v in proposals.items()}
                    groups=[g for g in groups if g.isdisjoint(remove)]
                    core=core-remove
                    locks=(locks|{min(resources(public,old,i)) for i in precedence_minimal_changed(public,core)}
                           if groups else set())
                assert nchecks==int(row["recert_rechecks"]),(m,method,rate,check,nchecks)
                assert len(core0-core)==int(row["recert_trimmed"])
                key=m,method,rate,check
                def run(plan,reservations,partition,protected):
                    end,t=transaction(a,state,plan,reservations,partition,protected,3,rounds,late)
                    return simulate(a,resume=end),t
                end,t=run(proposals,locks,groups,core)
                assert digest(end["events"])==row["trace_hash"],key
                assert end["makespan"]==float(row["makespan"]),key
                for k in ("integral","lock_count","core","core_accepted","failed","any_reject","partial",
                          "edited","accepted","units","unit_failures"):
                    assert t[k]==float(row[k]),(key,k)
                count+=1
                if core!=core0:
                    receipt=item["pruned"][str(rate)]
                    assert sorted(core)==receipt["selected_core"] and sorted(mins)==receipt["recert_minima"]
                    assert min((starts[i] for i in mins),default=None)==receipt["recert_min_lower"]
                    assert t["actual_rejected"]==receipt["actual_rejected"]
                    if groups:
                        continued+=1
                        retained=set().union(*groups)
                        domain=set().union(*(resources(public,old,i) for i in retained))
                        outside=sorted(locks-domain)
                        outside_count+=bool(outside)
                        other,_=run(prop,L0,groups0,core0)
                        print(m,rate,"removed",sorted(core0-core),"activation",clock,"leases",sorted(locks),
                              "outside",outside,"makespan change at fixed delay",
                              end["makespan"]-other["makespan"],flush=True)
        if count%60==0:
            print(count,"matched clock replays",flush=True)
    assert (count,continued,outside_count)==(360,5,3)
    print("Continued after pruning:",continued,"with retained leases outside the reduced domain:",outside_count)


def main():
    if not __debug__:
        raise RuntimeError("Assertion checks are required")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=HERE.parent)
    parser.add_argument("--data",type=Path)
    parser.add_argument("--replay",action="store_true")
    args=parser.parse_args()
    root=args.root.resolve()
    source,panel=audit(args.data or root/"data")
    if args.replay:
        replay(root,source,panel)


if __name__=="__main__":
    main()
