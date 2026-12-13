#!/usr/bin/env python3
"""Replay the two Study 1 comparisons that depend on boundary assumptions.

This is a post hoc sensitivity analysis. No archival row or algorithm is edited.
Run without -O. Loading the campaign's audit model requires NumPy and SciPy.
"""
import argparse
from collections import Counter
import csv
import json
import math
from pathlib import Path
import sys
from unittest.mock import patch


def mid(data):
    import twosided_semantics_audit as audit

    record = json.loads((data / "semantics_mid.json").read_text())
    args = record["instances"], record["seed"]
    original = audit.mid_audit(*args)
    assert original == record, "the archived mid-mission sample did not reproduce"

    class PositiveEpoch(audit.Model):
        def first_witness(self, j, lower, finish_upper, past):
            """Check the activation interval's first eligible time and every
            competitor's possible release. A tie is usable at a positive
            epoch only after the initial instant.
            """
            if self.epoch_floor == 0:
                return super().first_witness(j, lower, finish_upper, past)
            start = max([self.epoch_floor] + [finish_upper[p] for p in self.tasks[j]["preds"]])
            for robot, arrival in self.first_arrival[j].items():
                first_release = min((finish_upper[c] for c in self.competitors[j]
                                     if robot in self.tasks[c]["team"]), default=math.inf)
                start = max(start, min(arrival, first_release))
            if start > self.a:
                return math.inf
            release = {c: finish_upper[c] + self.upper_lag[c][j] for c in self.competitors[j]
                       if j not in past[c]}
            candidates = {start} | {r for r in release.values() if start < r <= self.a}
            for t in sorted(candidates):
                if all(lower[c] > t or r <= t or
                       (t > self.epoch_floor and lower[c] == t and self.rank[j] < self.rank[c])
                       for c, r in release.items()):
                    return t
            return math.inf

    with patch.object(audit, "Model", PositiveEpoch):
        result = audit.mid_audit(*args)
    assert result["view_sha256"] == record["view_sha256"]
    for name, value in record["counts"].items():
        if name not in ("epoch_inf", "epoch_cap"):
            assert result["counts"][name] == value, name
    assert result["cells"] == record["cells"]
    return {key: result[key] for key in ("instances", "seed", "snapshots_per_instance", "view_sha256",
                                         "counts")}


def fixed(data):
    from fapr import run_experiments as exp
    from fapr.causal_bounds import obs_started, window_active_projected_tasks
    from fapr.frontiers import solve_exact
    from fapr.simulator import digest, phase_clock, resources, simulate, transaction
    from fapr.twosided import guarded_bounds

    reference = {}
    with (data / "mission_rows.csv").open(encoding="utf-8", newline="") as stream:
        for r in csv.DictReader(stream):
            if r["stage"] == "hierarchy":
                k = r["mission"], int(r["latency"]), r["method"]
                assert k not in reference
                reference[k] = r
    assert len(reference) == 3600
    summaries = {str(t): {str(x): Counter() for x in (1.8, 2.0)} for t in exp.GRID}
    failures = []
    specs = [s for s in exp.jobs(4, {}) if s["kind"] == "generated"]
    assert len(specs) == 120
    support_excess = set()
    inputs, traces = set(), set()
    for spec in specs:
        key = spec["key"]
        ins, state, public, obs, _, proposal = exp.fixed_input(spec)
        old = state["plan"]
        truth = simulate(ins)
        over = {i for i, (task, service) in enumerate(zip(public["tasks"], ins["actual_durations"]))
                if service > 1.8 * task["duration"] + 1e-8}
        assert all(d <= 2 * t["duration"] for t, d in zip(public["tasks"], ins["actual_durations"]))
        if over:
            support_excess.add(key)
        unseen = over - obs_started(obs)
        changed = {i for i in old if proposal[i] != old[i]}
        peers = [i for i in range(ins["nrobots"]) if i != obs[0]["robot"]][:(ins["nrobots"]+1)//2]
        batch = max(1, (len(peers)+3)//4)
        rounds = [peers[j*batch:(j+1)*batch] for j in range(4)]
        pair = digest(ins), digest(proposal)
        inputs.add(pair)
        for lat in exp.GRID:
            clock = phase_clock(state["time"], lat)
            a, b = clock["protect"], clock["prepare"]
            target = reference[key, lat, "old_edge"]
            logged = reference[key, lat, "2s_bounded_causal_eq"]
            assert all(pair == (row["instance_hash"], row["candidate_hash"]) for row in (target, logged))
            if lat == 3:
                traces.add((pair[1], target["trace_hash"]))
            for mult in (1.8, 2.0):
                c = summaries[str(lat)][str(mult)]
                p = dict(public, decision_time=state["time"], d_max_mult=mult, fault_free_until=a)
                env, excess, cycle = guarded_bounds(p, obs, a)
                fallback = bool(excess or cycle)
                starts, Z = env["starts"], env["must_start"]
                upper = {i: u for i, u in enumerate(env["start_upper"]) if math.isfinite(u)}
                wrong = {i: u for i, u in upper.items() if truth["started"][i] > u + 1e-8}
                for i, u in wrong.items():
                    failures.append([key, lat, mult, i, u, truth["started"][i], fallback])
                assert all(t <= truth["started"][i] + 1e-8 for i, t in enumerate(starts))
                assert all(t <= truth["finished"][i] + 1e-8 for i, t in enumerate(env["finishes"]))
                assert all(truth["started"][i] <= a + 1e-8 for i in Z)
                if mult == 2:
                    assert not wrong and not fallback
                sets = window_active_projected_tasks(p, old, proposal, obs, a, b, starts=starts)
                domain = sets["universe"]
                edges = [resources(p, old, i) & domain for i in sorted(sets["causal"] - Z)]
                locks = solve_exact(edges, {r: 1.0 for r in domain}).locks
                _, receipt = transaction(ins, state, proposal, locks, lat, finish=True, query_rounds=rounds)
                assert receipt["trace_sha256"] == target["trace_hash"]
                if mult == 1.8:
                    assert receipt["trace_sha256"] == logged["trace_hash"]
                    assert int(logged["observed_cap_excess_count"]) == excess
                    assert int(logged["raw_bounded_cycle"]) == cycle
                    assert int(logged["lock_count"]) == len(locks)
                    assert math.isclose(float(logged["integral"]), receipt["RT_hold_all"], abs_tol=1e-8)
                c.update(cells=1, locks=len(locks), occupancy=receipt["RT_hold_all"],
                         trace_equal=1, predicted_abort=bool(changed & Z),
                         changed_lock_count=len(locks) != int(logged["lock_count"]),
                         visible_excess=bool(excess), cycle=cycle, fallback=fallback,
                         accepted_cap=not fallback, unchecked_excess=(mult == 1.8 and not fallback and
                         any(truth["started"][i] <= a for i in unseen)),
                         finite_without_fallback=0 if fallback else len(upper), early_upper=len(wrong),
                         affected=bool(wrong))
    return dict(cells=len(specs), distinct_inputs=len(inputs), distinct_proposal_traces_at_3=len(traces),
                exceed_1_8=len(support_excess), by_latency=summaries, early_upper_events=failures)


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    root = p.parse_args().root.resolve()
    sys.path[:0] = [str(root / "code"), str(root / "campaign")]
    data = root / "data"
    checked = mid(data)
    print("Mid-mission observations and both epoch rules replayed.", file=sys.stderr, flush=True)
    comparison = fixed(data)
    print("Fixed proposals replayed at both ceilings and all five delays.", file=sys.stderr)
    print(json.dumps(dict(mid=checked, fixed=comparison), indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
