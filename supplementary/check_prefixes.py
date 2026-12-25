"""Direct post hoc test of the event prefix, ending after the scan at b
and before validation. Run python3 -I -B -S check_prefixes.py in the extracted
archive. The optional --workers flag sets the size of a local worker pool.
No campaign code or record is modified. The reported agreement concerns the
replayed cells, not arbitrary durations or rounding errors.
"""

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch
import argparse
import csv
import math
import sys

if not __debug__:
    raise ValueError("Run with assertions enabled")
HERE = Path(__file__).resolve().parent
DATA = HERE if (HERE / "mission_rows.csv").exists() else HERE.parent / "data"
sys.path[:0] = [str(HERE), str(HERE.parent)]
from verify_artifact import source_tree


def init(base):
    sys.path[:0] = [str(base / "code"), str(base / "campaign")]


def snapshot_transaction(ins, state, proposal, locks, lat, rounds=None):
    from fapr import simulator as sim

    advance = sim.simulate
    ref = []

    def capture(*args, **kwargs):
        st = advance(*args, **kwargs)
        # Activation, four query rounds, decision, preparation. These may
        # share a timestamp. Count the calls, not distinct clock values.
        if len(ref) < 7:
            ref.append(None)
            if len(ref) == 7:
                assert st["time"] == sim.phase_clock(state["time"], lat)["prepare"]
                ref[-1] = (sim.digest(st["events"]), frozenset(st["started"]))
        return st

    assert state["plan"] != proposal
    with patch.object(sim, "simulate", capture):
        final, r = sim.transaction(ins, state, proposal, locks, lat, finish=True, query_rounds=rounds)
    assert len(ref) == 7
    p = ref[-1]
    assert set(r["invalidated_tasks"]) == set(r["changed_tasks"]) & p[1]
    return p, r


def test_boundary():
    import theory_probe_audit as toy
    from fapr import simulator as sim

    x = toy.toy([(2, 2, 1, []), (0, 0, 2, []), (0, 3, 1, [1]), (1, 1, 7, []), (1, 3, 1, [3])])
    a = sim.simulate(x, until=1)
    p = sim.base_plan(x)
    p[2]["priority"] = 0.5
    small, r = snapshot_transaction(x, a, p, {"r0"}, 1)
    large, t = snapshot_transaction(x, a, p, {"r0", "s3"}, 1)
    assert r["status"] == t["status"] == "ABORTED"
    assert r["trace_sha256"] == t["trace_sha256"]
    assert small[0] != large[0] and small[1] - large[1] == {4}
    print("Two rejections, identical final event digest, different prefixes at validation")


def one(args):
    spec, archive = args
    from fapr import run_experiments as exp
    from fapr.causal_bounds import public_bounds, window_active_projected_tasks
    from fapr.frontiers import solve_exact
    from fapr.simulator import digest, phase_clock, resources
    from fapr.twosided import guarded_bounds, compute_twosided_bounds
    from fapr.spacetime import compute_spacetime_bounds

    ins, state, public, obs, _, proposal = exp.fixed_input(spec)
    pair = digest(ins), digest(proposal)
    old = state["plan"]
    peers = [i for i in range(ins["nrobots"]) if i != obs[0]["robot"]][: (ins["nrobots"] + 1) // 2]
    batch = max(1, (len(peers) + 3) // 4)
    rounds = [peers[j * batch : (j + 1) * batch] for j in range(4)]
    result = Counter()
    for lat in exp.GRID:
        clock = phase_clock(state["time"], lat)
        a, b = clock["protect"], clock["prepare"]
        for name in (
            "old_edge",
            "static_eq",
            "dag_causal_eq",
            "st_causal_eq",
            "2s_unbounded_causal_eq",
            "2s_bounded_causal_eq",
            "cap_2",
        ):
            public_step = dict(
                public,
                decision_time=state["time"],
                d_max_mult=2 if name == "cap_2" else 1.8,
                fault_free_until=a,
            )
            blocked = set()
            if name in ("2s_bounded_causal_eq", "cap_2", "2s_unbounded_causal_eq"):
                if name == "2s_unbounded_causal_eq":
                    env = compute_twosided_bounds(public_step, obs, a)
                else:
                    env = guarded_bounds(public_step, obs, a)[0]
                lower, blocked = env["starts"], env["must_start"]
            else:
                rule = compute_spacetime_bounds if name == "st_causal_eq" else public_bounds
                lower = rule(public_step, obs)[0]
            sets = window_active_projected_tasks(public_step, old, proposal, obs, a, b, starts=lower)
            domain = sets["universe"]
            active = sets["static"] if name == "static_eq" else sets["causal"] - blocked
            edges = [resources(public_step, old, i) & domain for i in sorted(active)]
            locks = domain if name == "old_edge" else solve_exact(edges, {i: 1.0 for i in domain}).locks
            pref, r = snapshot_transaction(ins, state, proposal, locks, lat, rounds)
            if name == "old_edge":
                reference = pref, r
                result["reference_rejected"] += int(r["status"] == "ABORTED")
            if name != "cap_2":
                z = archive[lat, name]
                assert (z["instance_hash"], z["candidate_hash"]) == pair
                assert int(z["lock_count"]) == len(locks)
                assert math.isclose(r["RT_hold_all"], float(z["integral"]), abs_tol=1e-8)
                assert z["trace_hash"] == r["trace_sha256"]
            assert r["trace_sha256"] == reference[1]["trace_sha256"]
            assert pref == reference[0] and r["status"] == reference[1]["status"], (
                spec["key"],
                lat,
                name,
            )
            result[name] += 1
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=1)
    opts = ap.parse_args()
    refs = defaultdict(dict)
    with (DATA / "mission_rows.csv").open(newline="") as f:
        for z in csv.DictReader(f):
            if z["stage"] == "hierarchy":
                row = refs[z["mission"]]
                k = int(z["latency"]), z["method"]
                assert k not in row
                row[k] = z
    with source_tree() as (tree, _):
        init(tree)
        test_boundary()
        from fapr import run_experiments as exp

        specs = [s for s in exp.jobs(4, {}) if s["kind"] == "generated"]
        assert len(specs) == len(refs) == 120 and all(len(v) == 30 for v in refs.values())
        out = Counter()
        with ProcessPoolExecutor(max_workers=opts.workers, initializer=init, initargs=(tree,)) as pool:
            for d in pool.map(one, [(s, refs[s["key"]]) for s in specs]):
                out.update(d)
    print("Replayed cells with matching event prefix and started set, by rule")
    for k, c in sorted(out.items()):
        if k != "reference_rejected":
            assert c == 600
        print(k, c)


if __name__ == "__main__":
    main()
