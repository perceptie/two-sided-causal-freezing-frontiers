"""Check the fixed-window costs in S3.2 and the unit-price separation in S9.
Use python3 -I -B -S check_lease_costs.py from the extracted archive.
"""

from collections import Counter
from graphlib import TopologicalSorter
from itertools import combinations
from math import isqrt
from pathlib import Path
import csv
import hashlib
import json
import sys

if not __debug__:
    raise ValueError("Run with assertions enabled")
HERE = Path(__file__).resolve().parent
DATA = HERE if (HERE / "study6_forensic_case.json").exists() else HERE.parent / "data"
sys.path[:0] = [str(HERE), str(HERE.parent)]
from verify_artifact import source_tree


def minimum_size(rows, universe):
    for k in range(len(universe) + 1):
        for lease in combinations(sorted(universe), k):
            if all(not row.isdisjoint(lease) for row in rows):
                return k
    raise AssertionError("An empty row has no cover")


def fixed():
    """Enumerate the two sufficient covers directly from their rows."""
    import compare_guarantees as template
    import theory_probe_audit as toy
    from fapr.twosided import compute_twosided_bounds

    meta = json.loads((DATA / "semantics_exact.json").read_text())
    with (HERE / "guarantees.csv").open(newline="") as f:
        ref = list(csv.DictReader(f))
    digest = hashlib.sha256()
    data = []
    for spec in template.cases(toy, meta["instances"], meta["seed"]):
        digest.update((json.dumps(spec) + "\n").encode())
        i, tasks, edits, travel, a, b = spec
        rec = ref[i]
        assert int(rec["instance"]) == i
        positions = [(0, 0), (1, 0), (2, 0)] if travel else None
        public = toy.public_instance(toy.toy(tasks, coords=positions))
        floors = compute_twosided_bounds(public, [], a)["starts"]
        ancestors = []
        edges = []
        for robot, station, service, before in tasks:
            ancestors.append(set(before).union(*(ancestors[j] for j in before)))
            edges.append({"r%d" % robot, "s%d" % station})
        roots = [j for j in edits if ancestors[j].isdisjoint(edits)]
        certified = min(floors[j] for j in roots) > a
        assert int(rec["certified"]) == certified
        if not certified:
            continue
        universe = set().union(*(edges[j] for j in edits))
        assert 2 ** len(universe) == int(rec["leases"])

        def size(ids, col):
            rows = [edges[j] for j in ids]
            ways = sum(all(not row.isdisjoint(lease) for row in rows) for lease in toy.subsets(universe))
            assert ways == int(rec[col])
            return minimum_size(rows, universe)

        core = size(roots, "core")
        window = size([j for j in roots if floors[j] <= b], "screened")
        tr, ins = int(rec["trace_min"]), int(rec["install_min"])
        assert ins <= window <= core and ins <= tr
        data.append((tr, ins, core, window))
    assert len(ref) == meta["instances"] and digest.hexdigest() == meta["corpus_sha256"]
    print("Common certified instances", len(data))
    print("Trace, installation, all minima, window minima", list(map(sum, zip(*data))))
    print("Cost reductions by size", sorted(Counter((m, b) for t, i, m, b in data if b < m).items()))
    print(
        "Window cover cheaper, same, dearer than trace",
        *(sum((b > t) - (b < t) == k for t, i, m, b in data) for k in (-1, 0, 1)),
    )
    print(
        "Trace pairs missed",
        {
            label: meta["counts"]["Exact"]["leases"] - meta["counts"][label]["leases"]
            for label in ("DAG", "ST", "JPS", "JPS+root", "WC_cap")
        },
    )


def optional_rows_example():
    """Finite checks for the unbounded family in S2.3. General argument in the text."""
    import theory_probe_audit as toy
    from fapr.twosided import compute_twosided_bounds

    for count in (1, 2, 4):
        # The first three jobs are gates. Job 3 is unchanged. Task Y and
        # job 3 use station 3. All X jobs have disjoint resources.
        jobs = [(0, 0, 1, []), (1, 1, 3, []), (2, 2, 9, []), (3, 3, 1, [1]), (4, 3, 1, [2])]
        jobs += [(j, j, 1, [3]) for j in range(5, 5 + count)]
        ins = toy.toy(jobs)
        public = toy.public_instance(ins)
        old = toy.base_plan(public)
        times = compute_twosided_bounds(public, [], 2)["starts"]
        assert times[3] == 3 and times[4] == 9 and all(x == 4 for x in times[5:])
        edges = [toy.resources(public, old, j) for j in range(4, len(jobs))]
        domain = frozenset().union(*edges)
        assert toy.resources(public, old, 3) & domain == {"s3"}
        pre = toy.simulate(ins, until=2)
        ref = toy.simulate(ins, resume=pre, until=7, locks=domain)["events"]
        joint, stacked = [], []
        for lease in toy.subsets(domain):
            trial = toy.simulate(ins, resume=pre, until=7, locks=lease)
            both = trial["events"] == ref and all(j < 4 for j in trial["started"])
            assert both == ("s3" in lease)
            if both:
                joint.append(len(lease))
                if all(edge.intersection(lease) for edge in edges[1:]):
                    stacked.append(len(lease))
        assert min(joint) == 1 and min(stacked) == count + 1
        print("S2.3", count, "joint", min(joint), "with direct cover", min(stacked))


def distance2(x, y):
    return sum((a - b) ** 2 for a, b in zip(x, y))


def floors(public, reports, use_pairs):
    """Conservative integer floors using nominal service and only reported visits.
    No service ceiling, projection, fault multiplier or inferred start is needed.
    """
    jobs, points = public["tasks"], public["station_coords"]
    assert public["robot_speed"] == 1 and public["travel_enabled"]
    assert len(reports) == 1 and not reports[0]["active"]
    report = reports[0]
    visits = {r["task"]: r for r in report["completed"]}
    lower, finish = {}, {}
    for j in TopologicalSorter({j: t["preds"] for j, t in enumerate(jobs)}).static_order():
        task = jobs[j]
        d = task["d_min"]
        assert d == task["duration"] and int(d) == d
        h = max((finish[p] for p in task["preds"]), default=0)
        if j in visits:
            h = max(h, visits[j]["start"])
        elif report["robot"] in task["team"]:
            h = max(h, report["sampled_at"])
        if use_pairs:
            for i, visit in sorted(visits.items(), key=lambda kv: kv[1]["start"]):
                if i == j:
                    continue
                if jobs[i]["station"] == task["station"]:
                    lag = 0
                elif set(jobs[i]["team"]).intersection(task["team"]):
                    lag = isqrt(distance2(points[jobs[i]["station"]], points[task["station"]]))
                else:
                    continue
                if h + d + lag > visit["start"]:
                    h = max(h, visit["end"] + lag)
        lower[j] = h
        finish[j] = max(h + d, visits.get(j, {}).get("end", 0))
    return lower


def warehouse():
    from cohorts import missions, instance
    from fapr.simulator import digest

    log = json.loads((DATA / "study6_forensic_case.json").read_text())["complete_episode"]
    txn = log["transactions"][0]
    evidence = txn["forensic"]
    public, reports = evidence["public"], evidence["observations"]
    spec = next(s for s in missions() if s["mission"] == log["mission"])
    world, triggers = instance(spec)
    assert digest(world) == log["instance_hash"]
    jobs, points = public["tasks"], public["station_coords"]
    assert jobs == world["tasks"] and points == list(map(list, world["station_coords"]))
    assert all(i == t["id"] for i, t in enumerate(jobs))
    assert all(isinstance(c, int) for xy in points for c in xy)
    assert triggers[0] == 6 and public["fault_announcements"] == [
        {"factor": 2.8, "robots": [7], "time": 66.0, "trigger_task": 6}
    ]
    selected = {int(i) for i in txn["selected_edits"]}
    rows = [{"r%d" % r for r in t["team"]} | {"s%d" % t["station"]} for t in jobs]
    universe = set().union(*(rows[i] for i in selected))
    assert len(universe) == 13 and set(txn["selected_core"]) == {20, 42, 75, 84, 86}
    assert 84 in jobs[86]["preds"]
    dag, pair = (floors(public, reports, use) for use in (False, True))
    print("Precedence and visit floors for task 20", dag[20], pair[20])
    minima = (20, 42, 75, 84)
    print("Conservative start floors", [(j, pair[j]) for j in minima])
    assert all(pair[j] > 69 and "r7" in rows[j] for j in minima)
    assert dag[20] == 37 and pair[20] == 71

    def check(exempt=None, alternative=False):
        # Check the incumbent through dispatch at 69, then the full freeze
        # up to 82 or the first exempt start. This specific record admits
        # integer event times. Check open intervals too, without rounding.
        tape = list(world["actual_durations"])
        if alternative:
            assert (tape[3], tape[4], tape[10]) == (14, 11, 11)
            tape[3], tape[4], tape[10] = 16, 22, 8
        starts, ends, last = {}, {}, {}
        trace = []
        order = sorted(range(len(jobs)), key=lambda j: (jobs[j]["priority"], j))

        def unblocked(i, held):
            return (
                i not in starts
                and rows[i].isdisjoint(busy)
                and (i == exempt or rows[i].isdisjoint(held))
                and all(ends.get(j, 83) <= now for j in jobs[i]["preds"])
            )

        def ready(i, t, strict=False):
            for r in jobs[i]["team"]:
                if r in last:
                    clock, location = last[r]
                    slack = (t - clock) ** 2 - distance2(points[location], points[jobs[i]["station"]])
                    if slack < 0 or (strict and slack == 0):
                        return False
            return True

        for now in range(83):
            for i in sorted(j for j in ends if ends[j] == now):
                trace.append(("finish", i, now))
                for robot in jobs[i]["team"]:
                    last[robot] = (now, jobs[i]["station"])
            busy = set().union(*(rows[j] for j, t in ends.items() if t > now))
            held = universe if now > 69 else set()
            for i in order:
                if unblocked(i, held) and ready(i, now):
                    if i == exempt and now > 69:
                        return now
                    starts[i] = now
                    trace.append(("start", i, now))
                    # No job using r7 starts after degradation in these
                    # prefixes before the relevant exempt event.
                    assert now < 66 or 7 not in jobs[i]["team"]
                    p = tape[i]
                    assert p == int(p) and p >= jobs[i]["d_min"]
                    ends[i] = now + int(p)
                    busy.update(rows[i])
            if now == 69:
                assert ends[6] == 66 and not set(triggers[1:]).intersection(starts)
                if not alternative:
                    assert trace == [
                        (e["kind"], e["task"], e["time"]) for e in log["events"] if e["time"] <= 69
                    ]
                    assert starts[13] == 26 and ends[13] == 43
                obs = [
                    {"task": j, "start": starts[j], "end": ends[j]}
                    for j in sorted(starts)
                    if starts[j] <= 66 and 0 in jobs[j]["team"]
                ]
                assert reports == [{"robot": 0, "sampled_at": 66, "completed": obs, "active": []}]
                if alternative:
                    assert 13 not in starts and 20 not in starts
                    return "unstarted"
            if now < 82:
                held = universe if now >= 69 else set()
                # After the scan, an earlier fractional event would require
                # an unblocked job reaching all its stations before now+1.
                assert all(not ready(i, now + 1, True) for i in order if unblocked(i, held))
        assert not set(triggers[1:]).intersection(starts)
        return [(i, t) for i, t in starts.items() if t > 69]

    assert check(alternative=True) == "unstarted"
    print("Full-freeze starts after activation", check())
    witnesses = []
    for i in [63, 71, 56, 23, 78]:
        row = rows[i] & universe
        when = check(i)
        assert isinstance(when, int) and 69 < when <= 82
        assert row and all(row.isdisjoint(other) for other in witnesses)
        witnesses.append(row)
        print("Exemption", i, when, sorted(row))
    print("Trace lower bound", len(witnesses), "installation upper bound", 1)


if __name__ == "__main__":
    with source_tree() as (root, _):
        sys.path[:0] = [str(root / "code"), str(root / "campaign")]
        warehouse()
        optional_rows_example()
        fixed()
