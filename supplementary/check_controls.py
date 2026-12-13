#!/usr/bin/env python3
"""Reproduce post hoc controls from Study 2 and recompute all calibration scores.

The default reads only distributed tables. Add --replay to regenerate all four
behavior policies and all labels, without refitting an evaluation policy.
Use --intervals to reproduce the paired percentile intervals (NumPy required).
"""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean
import argparse
import csv
import json
import math
import sys

HERE = Path(__file__).resolve().parent
FIELDS = ("group", "mission", "seed", "method", "instance_hash", "trace_hash", "makespan",
          "attempts", "failed", "any_reject", "partial", "edited", "accepted", "integral")
METHODS = ("cal_fapr_risk", "cal_no_lease", "cal_2s_atomic", "cal_2s_layered")


def setup(root):
    sys.path[:0] = [str(root / "code"), str(root / "campaign")]
    sys.dont_write_bytecode = True


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def regenerate(s):
    from cohorts import instance
    from episode import episode
    from fapr.simulator import digest

    a, triggers = instance(s)
    samples, records = [], []
    for policy in METHODS:
        r = episode(a, triggers, s, policy)
        r["instance_hash"] = digest(a)
        records.append({k: str(r[k]) for k in FIELDS})
        for tr in r["transactions"]:
            for mode, (x, y) in tr.get("cal_labels", {}).items():
                samples.append(dict(group=s["group"], seed=s["seed"], mission=s["mission"], tid=tr["tid"],
                                    behavior=policy, bundle_hash=tr["bundle_hash"], margin=x, label=y,
                                    mode=("two_" if "2s_" in policy else "st_") + mode))
    return records, samples


def calibration(data, labels, groups):
    """Check scores by the max-min formula for weighted monotone regression."""
    fits = json.loads((data / "calibration.json").read_text())
    for g in ("A", "B"):
        seeds = sorted(groups[g])
        for mode in ("st_atomic", "st_cluster", "two_atomic", "two_task"):
            rows = [r for r in labels if (r["mode"], r["group"]) == (mode, g)]
            scores, constants = [], []
            for seed in seeds:
                train = [r for r in rows if r["seed"] != seed]
                test = [r for r in rows if r["seed"] == seed]
                fold = fits[g][str(seed)][mode]
                assert sorted(fold["training_seeds"]) == [s for s in seeds if s != seed]
                assert (len(train), len(test)) == (fold["n_train"], fold["n_test"])
                pos = [2*(j+.5)/5 for j in range(5)]
                size = [2]*5
                for r in train:
                    i = min(4, int(5*r["margin"]))
                    pos[i] += r["label"]
                    size[i] += 1
                blocks = {(i,j): sum(pos[i:j+1])/sum(size[i:j+1]) for i in range(5) for j in range(i,5)}
                fitted = [max(min(blocks[i,j] for j in range(k,5)) for i in range(k+1)) for k in range(5)]
                assert all(abs(x-y) < 1e-12 for x,y in zip(fitted,fold["bins"])) and len(fold["bins"]) == 5
                assert sum(r["label"] for r in train) == fold["events"]
                if not test:
                    assert fold["heldout_brier"] is None
                    continue
                p = mean(r["label"] for r in train)
                b = mean((fitted[min(4,int(5*r["margin"]))]-r["label"])**2 for r in test)
                assert abs(b-fold["heldout_brier"]) < 1e-12
                scores.append(b)
                constants.append(mean((p-r["label"])**2 for r in test))
            print(g, mode, "labels / contexts / test folds", len(rows), len({r["bundle_hash"] for r in rows}),
                  len(scores), f"fit {mean(scores):.4f}  training rate {mean(constants):.4f}")


def compare(data, controls, intervals):
    runs, groups = {}, defaultdict(set)
    for r in read_csv(data / "mission_rows.csv"):
        if r["stage"] not in ("policies","baseline"):
            continue
        k = (r["mission"], r["method"])
        assert k not in runs
        runs[k] = r
        groups[r["group"]].add(int(r["seed"]))
    assert {g:len(s) for g,s in groups.items()} == {"A":10,"B":10}
    records = {(r["mission"],r["method"]):r for r in controls}
    assert len(records) == len(controls) == 800
    for g in ("A","B"):
        rows = sorted(r["mission"] for r in controls if r["method"]=="cal_2s_atomic" and r["group"]==g)
        assert len(rows) == 100
        blocks, totals = defaultdict(list), defaultdict(list)
        for m in rows:
            layer = runs[m,"fapr_2s_layered"]
            atomic = records[m,"cal_2s_atomic"]
            match = records[m,"cal_2s_layered"]
            traced = [runs[m,k] for k in ("old_edge","static_eq","causal_eq")]
            for r in traced + [records[m,method] for method in METHODS]:
                assert (r["instance_hash"],r["seed"],r["group"]) == (layer["instance_hash"],layer["seed"],g)
            assert len({r["trace_hash"] for r in traced}) == 1
            assert len({r["makespan"] for r in traced}) == 1
            for k in FIELDS:
                if k not in ("method",):
                    assert layer[k] == match[k] or float(layer[k])==float(match[k]), (m,k)
            for r in traced:
                totals[r["method"]].append(float(r["integral"]))
            for k in ("makespan","attempts","failed"):
                totals[k].append(float(atomic[k]))
            blocks[int(layer["seed"])].append(float(layer["makespan"])-float(atomic["makespan"]))
        assert len(blocks)==10 and all(len(v)==10 for v in blocks.values())
        xs = [mean(blocks[s]) for s in sorted(blocks)]
        print(g, "old/static/causal equal traces, mean occupancy",
              *(f"{mean(totals[k]):.2f}" for k in ("old_edge","static_eq","causal_eq")))
        print(g, "risky atomic", f"{mean(totals['makespan']):.4f}", "attempts/rejections",
              int(sum(totals["attempts"])), int(sum(totals["failed"])), "layered minus atomic",
              f"{mean(xs):.4f}", "shorter blocks", sum(x<0 for x in xs))
        if intervals:
            import numpy as np
            ix = np.random.default_rng(20261209).integers(10,size=(10000,10),dtype=np.uint16)
            print(g, "percentile interval", np.quantile(np.asarray(xs)[ix].mean(axis=1),[.025,.975]))
    return groups


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=HERE.parent)
    p.add_argument("--replay",action="store_true")
    p.add_argument("--workers",type=int,default=1)
    p.add_argument("--intervals",action="store_true")
    args = p.parse_args()
    root = args.root.resolve()
    data = root / "data"
    controls = list(read_csv(HERE / "calibration_controls.csv"))
    labels = json.loads((data/"calibration_samples.json").read_text())
    assert len(labels)==1084
    groups = compare(data, controls, args.intervals)
    calibration(data, labels, groups)
    if args.replay:
        setup(root)
        from cohorts import missions
        cells = sorted(missions(),key=lambda s:s["mission"])
        rows, obs = [], []
        with ProcessPoolExecutor(args.workers, initializer=setup, initargs=(root,)) as pool:
            for out, sample in pool.map(regenerate, cells):
                rows.extend(out)
                obs.extend(sample)
        assert rows == controls, "behavior missions differ"
        assert obs == labels, "label records differ"
        print("Matched all 800 behavior episodes and 1,084 labels.")


if __name__ == "__main__":
    main()
