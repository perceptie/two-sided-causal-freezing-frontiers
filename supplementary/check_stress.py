#!/usr/bin/env python3
"""Replay the Study 3 'both' stress regime on the unrepaired trajectories.

Run python3 -I -B -S supplementary/check_stress.py [--root REPOSITORY].
Only code/fapr/ and data/mission_rows.csv are needed.
"""

import argparse
import csv
import math
import random
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
MODES = ("unbounded", "bounded")
METHODS = ("fapr_2s_safe", "fapr_2s_layered")
TOL = 1e-8


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_rows(path):
    rows = {}
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["stage"] != "stress" or row["group"] != "both" or row["envelope"] not in MODES:
                continue
            key = row["mission"], row["envelope"], row["method"]
            require(key not in rows, f"duplicate Study 3 row {key}")
            require(row["mission"] == f"{row['topology']}-{row['scale']}-{row['seed']}-both",
                    f"inconsistent mission metadata {key}")
            rows[key] = row
    return rows


def snapshots(instance):
    from fapr.repair import select_observers
    from fapr.simulator import observe, public_instance, simulate

    # Choose trigger IDs by nominal rank, then observe at their actual finishes.
    durations = [task["duration"] for task in instance["tasks"]]
    nominal = simulate(dict(instance, actual_durations=durations))["finished"]
    order = sorted(nominal, key=lambda i: (nominal[i], i))
    truth = simulate(instance)
    for q in (0.2, 0.45, 0.7):
        trigger = order[math.ceil(q * len(order)) - 1]
        t = truth["finished"][trigger]
        public = dict(public_instance(instance), decision_time=t, d_max_mult=1.8,
                      fault_free_until=t + 3)
        owner = select_observers(public, trigger, 2)[0]
        obs = [observe(instance, simulate(instance, until=t), owner)]
        yield trigger, public, obs, truth


def replay(instance):
    from fapr.twosided import compute_twosided_bounds, guarded_bounds

    counts = {mode: Counter() for mode in MODES}
    n = len(instance["tasks"])
    for trigger, public, obs, truth in snapshots(instance):
        activation = public["fault_free_until"]
        for mode, count in counts.items():
            count["snapshots"] += 1
            try:
                if mode == "bounded":
                    bounds, excess, cycle = guarded_bounds(public, obs, activation)
                    count["precheck_fallback"] += int(bool(excess))
                    count["raw_bounded_cycle"] += cycle
                else:
                    bounds = compute_twosided_bounds(public, obs, activation, mode)
            except ValueError as err:
                if str(err) != "precedence graph must be acyclic":
                    raise
                count["inconsistent_snapshots"] += 1
                continue

            require(len(bounds["starts"]) == len(bounds["finishes"]) == n,
                    f"incomplete bounds at trigger {trigger} in {mode}")
            # Intersect within one snapshot: a task can recur at later triggers.
            starts = {i for i in range(n) if bounds["starts"][i] > truth["started"][i] + TOL}
            finishes = {i for i in range(n) if bounds["finishes"][i] > truth["finished"][i] + TOL}
            count.update(audited_pairs=n, start=len(starts), finish=len(finishes),
                         intersection=len(starts & finishes), union=len(starts | finishes),
                         bound_violations=len(starts) + len(finishes))
    return counts


def audit(root):
    sys.path.insert(0, str(root / "code"))
    from fapr.instances import TOPOLOGIES, make_instance
    from fapr.simulator import digest

    rows = read_rows(root / "data" / "mission_rows.csv")
    totals = {mode: Counter() for mode in MODES}
    missions = set()
    for i, seed in enumerate(range(3001, 3011)):
        for offset in (0, 2):
            topology = TOPOLOGIES[(i + offset) % len(TOPOLOGIES)]
            mission = f"{topology}-16-{seed}-both"
            instance = make_instance(seed, 16, 100, topology=topology, K=2 + i % 3,
                                     load="dense", uncertainty="two_sided")
            rng = random.Random(seed + 7937)
            instance["actual_durations"] = [t["duration"] * rng.uniform(0.5, 2.5)
                                            for t in instance["tasks"]]
            fingerprint = digest(instance)
            for mode, count in replay(instance).items():
                # The two policy rows share these diagnostics. Count them once.
                for method in METHODS:
                    key = mission, mode, method
                    require(key in rows, f"missing Study 3 row {key}")
                    row = rows.pop(key)
                    require(row["instance_hash"] == fingerprint, f"instance hash mismatch {key}")
                    for field in ("audited_pairs", "inconsistent_snapshots", "bound_violations",
                                  "precheck_fallback", "raw_bounded_cycle"):
                        require(int(row[field]) == count[field], f"{field} mismatch {key}")
                totals[mode].update(count)
            missions.add(mission)

    require(not rows and len(missions) == 20, "unexpected Study 3 grid")
    for mode, count in totals.items():
        fields = ("snapshots", "inconsistent_snapshots", "audited_pairs", "start", "finish",
                  "intersection", "union", "bound_violations")
        observed = tuple(count[field] for field in fields)
        require(observed == (60, 8, 5200, 25, 54, 9, 70, 79),
                f"Study 3 summary mismatch for {mode}: {observed}")
    return len(missions), totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="public repository root (default: parent of supplementary/)")
    args = parser.parse_args()
    missions, totals = audit(args.root.resolve())
    print(f"Study 3 (both): {missions} instances verified, shared Safe/Layered diagnostics")
    for mode, c in totals.items():
        pairs = c["audited_pairs"]
        print(f"{mode}: excluded={c['inconsistent_snapshots']}/{c['snapshots']}, "
              f"pairs={pairs}, start={c['start']}, finish={c['finish']}, "
              f"intersection={c['intersection']}, union={c['union']}, "
              f"scalar={c['bound_violations']}/{2 * pairs}")


if __name__ == "__main__":
    main()
