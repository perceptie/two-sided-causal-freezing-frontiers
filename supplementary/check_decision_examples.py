"""Reconstruct the additional examples and price comparisons in S2, S4, S5 and S9.
Run python3 -I -B -S check_decision_examples.py in the extracted Online Resource 2.
The counterfactual changes a single filter on the first decision only. It leaves
the recorded trajectory and the campaign source unmodified.
"""

from pathlib import Path
from fractions import Fraction as F
from collections import defaultdict
from statistics import fmean
from unittest.mock import patch
import csv
import json
import math
import sys

if not __debug__:
    raise ValueError("Run with assertions enabled")
HERE = Path(__file__).resolve().parent
DATA = HERE if (HERE / "mission_rows.csv").exists() else HERE.parent / "data"
sys.path[:0] = [str(HERE), str(HERE.parent)]
from verify_artifact import source_tree


def feedback_example():
    from theory_probe_audit import toy
    from fapr import simulator as sm
    from fapr.twosided import compute_twosided_bounds
    from fapr.causal_bounds import window_active_projected_tasks

    ins = toy(
        [(0, 0, 4, []), (0, 1, 4, [0]), (1, 2, 8, []), (0, 3, 4, [1]), (1, 3, 4, [2])],
        coords=[[4, 4], [3, 3], [0, 0], [2, 2]],
    )
    st = sm.simulate(ins, until=8)
    pub = dict(sm.public_instance(ins), decision_time=8)
    obs = [sm.observe(ins, st, 1)]
    old = sm.base_plan(ins)
    new = {**old, 3: dict(old[3], priority=0.5)}
    assert obs[0]["completed"] == [dict(task=2, start=0, end=8)] and not obs[0]["active"]
    # Exact readiness times represented as (constant, coefficient of sqrt(2)).
    route3 = (4 + 4, 1 + 1)
    route4 = (8, 2)
    assert route3 == route4 and (11 - 8) ** 2 > 2 * 2**2
    assert old[3]["priority"] < old[4]["priority"]
    # Thus 3 starts first. At its end 4 uses robot 1 and the shared station.
    assert sm.resources(pub, old, 4).isdisjoint({"r0"})
    assert sm.resources(pub, old, 4) & sm.resources(pub, old, 3) == {"s3"}
    assert 11 < 8 + 4 and (24 - 12) ** 2 > 2 * 2**2
    print("Real arithmetic: task 3 starts at 8 + 2 sqrt(2), then 4 at 12 + 2 sqrt(2) unless blocked")
    for jps in (False, True):
        env = compute_twosided_bounds(pub, obs, 11, use_jps=jps)
        active = window_active_projected_tasks(pub, old, new, obs, 11, 24, starts=env["starts"])
        frontier = active["causal"] - env["must_start"]
        assert frontier == {1, 3} and (4, 3) in env["feedback_edges"]
        assert env["starts"][3] > 14 and 4 in env["must_start"]
        assert all("r0" in sm.resources(pub, old, j) for j in frontier)
        print(
            "Binary64 with JPS", jps, "feedback", env["feedback_edges"], "start floor", env["starts"][3]
        )
    acts = sm.simulate(ins, resume=st, until=11)
    assert 4 in acts["started"] and 3 not in acts["started"]
    p, q = [sm.simulate(ins, resume=acts, until=24, locks=l) for l in ({"r0"}, {"r0", "s3"})]
    assert p["events"] == q["events"]
    print("Matching simulated prefixes do not resolve the real-arithmetic tie")
    import core_bounds as cb

    floors, a, previous, _, _ = cb.derive(pub, obs, 8, 3, 0, {})
    assert floors[3] <= a and 4 not in previous
    print("Integer audit declines the unsupported task 3 floor and task 4 start claim")


def radius_example():
    import theory_probe_audit as toy

    ins = toy.toy(
        [
            (0, 0, 1, []),
            (1, 1, 3, []),
            (2, 2, 9, []),
            (3, 3, 1, [1]),
            (4, 3, 1, [2]),
            (5, 5, 1, [3]),
            (6, 6, 1, [3]),
        ]
    )
    pre = toy.simulate(ins, until=2)
    domain = frozenset({"s3", "r4", "r5", "s5", "r6", "s6"})
    w = {r: 10 if r in {"r6", "s6"} else 1 for r in domain}
    ref = toy.simulate(ins, resume=pre, until=7, locks=domain)
    strong, base = set(), set()
    for s in toy.subsets(domain):
        L = frozenset(s)
        shot = toy.simulate(ins, resume=pre, until=7, locks=L)
        if shot["events"] == ref["events"]:
            strong.add(L)
        if {4, 5, 6}.isdisjoint(shot["started"]):
            base.add(L)
    assert strong <= base and (len(strong), len(base)) == (32, 50)

    def minimal(sets):
        return {v for v in sets if not any(z < v for z in sets)}

    def value(v):
        return sum(w[r] for r in v)

    def radius(pool, family):
        return min(max([F(0)] + [F(value(v) - value(z), len(v ^ z)) for z in family]) for v in pool)

    out = base - strong
    a = radius(out, strong)
    b = radius(minimal(base) - strong, minimal(strong))
    c = radius(out, minimal(strong))
    assert (a, b, c) == (F(9, 2), F(10, 3), F(12, 5))
    print(
        "S2.4: trace, installation",
        len(strong),
        len(base),
        "radii: all, both minimal, strong minimal",
        a,
        b,
        c,
    )


def warehouse():
    import cohorts
    from fapr import online_planner as op
    from fapr import simulator as sm
    from fapr.partial_commit import transaction

    case = json.loads((DATA / "study6_forensic_case.json").read_text())
    s = next(v for v in cohorts.missions() if v["mission"] == case["mission"])
    ins, ids = cohorts.instance(s)
    initial = sm.simulate(ins, until=0)
    st = sm.simulate(ins, resume=initial, stop_on=ids)
    tid = min(set(ids) & st["finished"].keys())
    public = dict(
        sm.public_instance(ins, st["plan"], state=st),
        decision_time=st["time"],
        wc_epoch=0.0,
        prior_start_upper={},
    )
    owners = op.repair.select_observers(public, tid, 2)
    obs = [sm.observe(ins, st, owners[0])]
    ref = case["complete_episode"]["transactions"][0]
    assert sm.digest(public) == sm.digest(ref["forensic"]["public"])
    assert sm.digest(obs) == sm.digest(ref["forensic"]["observations"])
    assert tid == 6 and st["time"] == 66 and s.get("latency", 3) == 3
    rounds = [[r] for r in owners[1:]] + [[]] * (4 - len(owners[1:]))
    bounds = op.compute_twosided_bounds

    def except94(*args, **kwargs):
        data = bounds(*args, **kwargs)
        check = data["doom_check"]
        return dict(data, doom_check=lambda changed: check(changed) - {94})

    def select(fn):
        with patch.object(op, "compute_twosided_bounds", fn):
            prop, lease, groups, safe, diag = op.select(
                public, obs, tid, 66, 3, case["method"], 16, capture=True
            )
        _, row = transaction(ins, st, prop, lease, groups, safe, 3, rounds)
        assert lease == {"r7"}
        return prop, row, diag

    proposal, base, info = select(bounds)
    _, alt, other = select(except94)
    assert info["candidate_screen"] == ref["candidate_screen"]
    assert [d["candidate_hash"] for d in info["candidate_screen"]] == [
        d["candidate_hash"] for d in other["candidate_screen"]
    ]
    assert sm.digest(info["selected_edits"]) == sm.digest(ref["selected_edits"])
    old = sm.base_plan(public)
    sources = []
    for x in info["doom_proposals"]:
        raw = {**old, **x["edits"]}
        if 94 in x["doomed"] and {**raw, 94: old[94]} == proposal:
            sources.append(sm.digest(raw))
    assert sources == [ref["candidate_screen"][10]["candidate_hash"]]
    assert len(ref["candidate_screen"][10]["changed"]) == 10
    for k in ("edited", "accepted", "integral", "actual_rejected"):
        assert base[k] == ref[k]
    assert (base["edited"], base["accepted"], base["integral"], base["actual_rejected"]) == (
        9,
        8,
        103,
        [13],
    )
    assert (alt["edited"], alt["accepted"], alt["integral"], alt["actual_rejected"]) == (
        8,
        6,
        115,
        [13, 94],
    )
    print("S9: one ten-edit source for the selected nine. Same 24 raw proposals, same lease")
    for tag, r in [("Recorded rule", base), ("Allow 94 through the filter", alt)]:
        print(
            tag,
            "edits, installed, occupancy, rejected",
            r["edited"],
            r["accepted"],
            r["integral"],
            r["actual_rejected"],
        )


def reprice():
    k0, k1, k2 = "fapr_2s_layered", "pinned_layered_task", "fapr_2s_safe"
    K = lambda penalty: "fapr_2s_ev_layered[" + str(penalty) + "]"
    cases = defaultdict(dict)
    with (DATA / "mission_rows.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            if r["group"] == "B" and r["stage"] in ("policies", "ev", "baseline"):
                assert r["policy"] not in cases[r["mission"]]
                cases[r["mission"]][r["policy"]] = r
    assert len(cases) == 100
    for price in (40, 100):
        methods = K(price), k0, k2
        scores = defaultdict(list)
        grouped = defaultdict(list)
        for name, group in sorted(cases.items()):
            rows = [group[k] for k in methods]
            assert len({(r["instance_hash"], r["seed"]) for r in rows}) == 1
            for r in rows:
                assert int(r["partial"]) + int(r["failed"]) == int(r["any_reject"])
                scores[r["policy"]].append(float(r["makespan"]) + price * int(r["any_reject"]))
            grouped[rows[0]["seed"]].append(scores[methods[0]][-1] - scores[k2][-1])
        assert len(grouped) == 10 and all(len(v) == 10 for v in grouped.values())
        print(
            "B, price",
            price,
            "fitted, default, safe",
            *("%.2f" % fmean(scores[m]) for m in methods),
            "seed blocks with lower cost than safe",
            sum(fmean(x) < 0 for x in grouped.values()),
        )
    for key in (k2, "fapr_2s_ev_atomic[inf]"):
        assert all(int(d[key]["any_reject"]) == 0 for d in cases.values())
        print(
            key,
            "no rejections, mean makespan",
            round(fmean(float(d[key]["makespan"]) for d in cases.values()), 4),
        )
    gaps = {m: float(d[k0]["makespan"]) - float(d[k1]["makespan"]) for m, d in cases.items()}
    print(
        "2S minus online ST: sum and largest shortening",
        round(math.fsum(gaps.values()), 4),
        min(gaps, key=gaps.get),
        round(min(gaps.values()), 4),
    )
    oracle = [x["oracle_ref"] for x in cases.values()]
    print(
        "Layered shorter than reference",
        sum(float(d[k0]["makespan"]) < float(d["oracle_ref"]["makespan"]) for d in cases.values()),
    )
    assert all(int(r["triggers"]) - int(r["skipped"]) == int(r["attempts"]) for r in oracle)
    print("Oracle trigger count", sum(int(row["attempts"]) for row in oracle))
    print(
        "Planning difference layered minus safe",
        fmean(float(d[k0]["planning_s"]) - float(d[k2]["planning_s"]) for d in cases.values()),
    )


if __name__ == "__main__":
    with source_tree() as (folder, _):
        sys.path[:0] = [str(folder / "code"), str(folder / "campaign")]
        feedback_example()
        radius_example()
        warehouse()
        reprice()
