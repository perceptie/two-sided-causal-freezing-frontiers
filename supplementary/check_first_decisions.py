"""Post hoc first-decision comparison for the B missions in S4 and S9.

Run python3 -B check_first_decisions.py in the extracted Online Resource 2.
The calculation reconstructs two choices per initial report. There is no timing
or simulation of subsequent decisions. The output is CSV on standard output.
"""

import csv
import json
import sys
import math
from collections import defaultdict
from graphlib import TopologicalSorter
from pathlib import Path
from statistics import fmean

if not __debug__:
    raise RuntimeError("Assertions must be enabled.")

HERE = Path(__file__).resolve().parent
DATA = HERE if (HERE / "mission_rows.csv").exists() else HERE.parent / "data"
sys.path[:0] = [str(HERE), str(HERE.parent)]
from verify_artifact import source_tree

POLICIES = ("pinned_layered_task", "fapr_2s_layered")


def first_report(s):
    from cohorts import instance
    from fapr import repair
    from fapr.simulator import simulate, observe, public_instance, digest

    ins, triggers = instance(s)
    state = simulate(ins, until=0)
    pending = set(triggers).difference(state["finished"])
    state = simulate(ins, resume=state, stop_on=pending)
    tid = min(pending.intersection(state["finished"]))
    v = public_instance(ins, state["plan"], state=state)
    reporter = repair.select_observers(v, tid, 2)[0]
    return digest(ins), v, [observe(ins, state, reporter)], tid, state["time"]


def roots(tasks):
    """Initial dispatch depends only on the original assignments and priorities."""
    used, selected = set(), set()
    for i in sorted(range(len(tasks)), key=lambda i: (tasks[i]["priority"], i)):
        task = tasks[i]
        res = set(task["team"]) | {("station", task["station"])}
        if not task["preds"] and used.isdisjoint(res):
            selected.add(i)
            used.update(res)
    return selected


def workload(queue):
    """Evaluate the release/tail rectangles of the projection directly."""
    best = 0.0
    for tail in {q for _, _, q in queue}:
        duration = 0.0
        for release, length, q in sorted(queue, reverse=True):
            if q >= tail:
                duration += length
                best = max(best, release + duration + tail)
    return best - 4 * len(queue) * math.ulp(best)


def propagate(public, obs, caps, project):
    from fapr.simulator import degradation_factor, distance
    from fapr.causal_bounds import public_bounds

    tasks = public["tasks"]
    lo, end = public_bounds(public, obs)
    ids = range(len(tasks))
    res = [set(t["team"]) | {("station", t["station"])} for t in tasks]
    positions = public.get("station_coords", {})
    notices = public.get("fault_announcements", ())

    def point(j):
        k = tasks[j]["station"]
        return positions[str(k)] if isinstance(positions, dict) and k not in positions else positions[k]

    def lag(i, j):
        if not public.get("travel_enabled") or tasks[i]["station"] == tasks[j]["station"]:
            return 0.0
        return distance(point(i), point(j)) / public.get("robot_speed", 1.0)

    travel = [{i: lag(i, j) for i in ids if i != j and res[i] & res[j]} for j in ids]
    pred = {j: set(tasks[j]["preds"]) for j in ids}
    length = [0.0] * len(tasks)
    while True:
        prev = {}
        for j in TopologicalSorter(pred).static_order():
            before = prev[j] = set(pred[j])
            for i in pred[j]:
                before.update(prev[i])
                lo[j] = max(lo[j], end[i] + travel[j].get(i, 0.0))
            if project:
                loads = defaultdict(list)
                for i in before:
                    for r in res[i]:
                        loads[r].append((lo[i], length[i], travel[j].get(i, 0.0)))
                for queue in loads.values():
                    lo[j] = max(lo[j], workload(queue))
            length[j] = tasks[j]["d_min"] * degradation_factor(tasks[j]["team"], lo[j], notices)
            end[j] = max(end[j], lo[j] + length[j])
        change = False
        for j in ids:
            for i, delay in travel[j].items():
                if i not in pred[j] and (
                    (i in prev[j] and delay > 0) or end[j] + delay > caps.get(i, math.inf) + 1e-10
                ):
                    pred[j].add(i)
                    change = True
        if not change:
            return lo


def compare(s, rows, writer):
    from fapr.online_planner import select
    from fapr.causal_bounds import obs_started
    from fapr.simulator import digest
    from fapr.spacetime import compute_spacetime_bounds
    from fapr.twosided import compute_twosided_bounds

    inst, v, obs, tid, now = first_report(s)
    view = dict(v, decision_time=now, wc_epoch=0.0, prior_start_upper={})
    act = now + 3
    assert not v.get("initial_robot_stations")
    choices = []
    for method, record in zip(POLICIES, (v, view)):
        r = rows[s["mission"], method]
        assert inst == r["instance_hash"]
        *_, diag = select(record, obs, tid, now, 3, method, 16)
        choices.append((diag["selected_edits"], set(diag["selected_core"])))
    st, two = choices
    same = st[0] == two[0]
    record = [s["mission"], tid, now, digest(st[0]), digest(two[0]), len(st[1]), len(two[1]), int(same)]
    if not same:
        writer.writerow(record + [""] * 4)
        return None
    chosen = set(st[0])
    assert chosen and chosen.isdisjoint(obs_started(obs))
    caps = {
        a["task"]: a["start"]
        for snapshot in obs
        for key in ("completed", "active")
        for a in snapshot[key]
    }
    assert all(e["trigger_task"] in caps for e in v.get("fault_announcements", ()))
    anchored = dict(caps)
    anchored.update({j: 0.0 for j in roots(v["tasks"])})
    layers = [
        compute_spacetime_bounds(v, obs)[0],
        propagate(v, obs, caps, False),
        propagate(v, obs, caps, True),
        propagate(v, obs, anchored, True),
        compute_twosided_bounds(view, obs, act)["starts"],
    ]
    sets = [{j for j in chosen if floors[j] > act} for floors in layers]
    assert sets[0] == st[1] and sets[-1] == two[1]
    assert all(a <= b for a, b in zip(sets, sets[1:])), s["mission"]
    for j in sorted(sets[-1] - sets[-2]):
        print(
            "Additional protection after the initial scan",
            s["mission"], "task", j, "activation", act,
            "successive floors", [floors[j] for floors in layers],
            file=sys.stderr,
        )
    gap = min(abs(floors[j] - act) for j in chosen for floors in layers)
    writer.writerow(record + [len(z) for z in sets[1:-1]] + [gap])
    for floors, passed in zip(layers, sets):
        assert all(floors[j] - act > 1e-8 for j in passed), (s["mission"], act, passed)
    return tuple(map(len, sets))


def check_histories(spec):
    """A compatibility witness, not a new sample from the generator."""
    from cohorts import instance
    from fapr.simulator import simulate, public_instance, digest, observe
    from fapr.repair import select_observers

    case = json.loads((DATA / "study6_forensic_case.json").read_text())
    transaction = case["complete_episode"]["transactions"][0]
    saved = transaction["forensic"]
    obs = saved["observations"]
    caps = {
        a["task"]: a["start"] for report in obs for key in ("completed", "active") for a in report[key]
    }
    # Fix the nine edits from the two-sided policy, even if the other policy
    # would choose a different proposal in this episode.
    chosen = {int(j) for j in transaction["selected_edits"]}
    assert len(chosen) == 9
    pair = propagate(saved["public"], obs, caps, False)
    certified = {j for j in chosen if pair[j] > 69}
    assert certified == set(transaction["selected_core"]) and len(certified) == 5
    assert saved["lower_bounds_st"][20] == 54 and pair[20] == 71
    assert pair[84] >= 71 and pair[75] > 82
    print("Warehouse pairwise floors:", sorted((j, pair[j]) for j in chosen), file=sys.stderr)
    assert saved["pinned"]["missing"] == [94] and not saved["z_aware"]["missing"]
    assert saved["pinned"]["started"]["2"] == 15
    assert math.isclose(saved["z_aware"]["started"]["2"], 10 + math.sqrt(52), rel_tol=0, abs_tol=1e-12)
    for changed in (False, True):
        ins, triggers = instance(spec)
        tape = ins["actual_durations"]
        assert (tape[3], tape[4], tape[10]) == (14, 11, 11)
        if changed:
            for j, value in ((3, 16), (4, 22), (10, 8)):
                assert ins["tasks"][j]["d_min"] <= value <= 2 * ins["tasks"][j]["duration"]
                tape[j] = value
        init = simulate(ins, until=0)
        state = simulate(ins, resume=init, stop_on=set(triggers))
        assert state["time"] == 66 and set(triggers).intersection(state["finished"]) == {6}
        public = public_instance(ins, state["plan"], state=state)
        public.update(decision_time=state["time"], wc_epoch=0.0, prior_start_upper={})
        reporter = select_observers(public, 6, 2)[0]
        assert digest(public) == digest(saved["public"])
        assert digest([observe(ins, state, reporter)]) == digest(saved["observations"])
        prefix = simulate(ins, resume=state, until=69.0)
        assert 20 not in prefix["started"]
        if changed:
            assert 13 not in prefix["started"]
        else:
            assert prefix["started"][13] == 26 and prefix["finished"][13] == 43
    print(
        "Warehouse public record and observations identical. Task 13 finished at 43 "
        "or still pending after dispatch at 69.",
        file=sys.stderr,
    )


def main():
    rows = {}
    with (DATA / "mission_rows.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            if r["stage"] == "policies" and r["group"] == "B" and r["policy"] in POLICIES:
                rows[r["mission"], r["policy"]] = r
    assert len(rows) == 200
    with source_tree() as (tree, _):
        sys.path[:0] = [str(tree / "code"), str(tree / "campaign")]
        from cohorts import missions

        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(
            [
                "mission",
                "trigger",
                "cutoff",
                "edits_st",
                "edits_2s",
                "protected_st",
                "protected_2s",
                "same_proposal",
                "pairs",
                "pairs_workload",
                "pairs_workload_initial",
                "min_abs_gap",
            ]
        )
        check_histories(next(s for s in missions() if s["mission"] == "spatial_warehouse-16-6008"))
        pairs = [compare(s, rows, writer) for s in missions() if s["group"] == "B"]
    fixed = [p for p in pairs if p is not None]
    totals = [sum(layer) for layer in zip(*fixed)]
    print(
        "All pairs, matched, matched with a gain:",
        len(pairs),
        len(fixed),
        sum(p[-1] > p[0] for p in fixed),
        file=sys.stderr,
    )
    print("Protected totals by stage:", *totals, file=sys.stderr)
    print("Successive increments:", *(b - a for a, b in zip(totals, totals[1:])), file=sys.stderr)
    for field in ("planning_s", "closure_s", "integral", "accepted"):
        print(
            field,
            "ST and 2S:",
            *(
                fmean(float(r[field]) for (m, k), r in rows.items() if k == method)
                for method in POLICIES
            ),
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
