"""Wave 3 local audit. Run with -B. Results go to stdout only."""

import argparse
import hashlib
import json
import platform
import sys
from collections import Counter, defaultdict
from copy import copy, deepcopy
from dataclasses import dataclass
from itertools import product
from math import inf, isqrt, isfinite
from pathlib import Path
from random import Random

sys.dont_write_bytecode = True
from fapr.twosided import compute_twosided_bounds
import theory_bounds_audit as v2
from theory_bounds_audit import w


def lag_ceil(pub, i, j, lower):
    """Upper, not lower, bound on direct travel between visits (integer coordinates)."""
    if lower is None or not pub.get("travel_enabled"):
        return lower
    first, second = (pub["tasks"][k] for k in (i, j))
    if not set(first["team"]).intersection(second["team"]):
        return 0
    coords = pub["station_coords"]

    def point(station):
        return coords[str(station)] if isinstance(coords, dict) and station not in coords else coords[station]

    squared = sum((x-y)**2 for x, y in zip(point(first["station"]), point(second["station"])))
    scaled = squared * 1024**2
    lo = isqrt(scaled)
    return (lo + (lo*lo < scaled)) / (1024 * pub.get("robot_speed", 1))


class Model:
    def __init__(self, pub, obs, a, first_arrival=None, epoch_floor=0):
        if not 0 <= epoch_floor <= a or any(view["sampled_at"] > a for view in obs):
            raise ValueError("activation precedes the observations")
        self.pub, self.tasks, self.obs, self.a = pub, pub["tasks"], obs, a
        self.epoch_floor = epoch_floor
        self.ids = range(len(self.tasks))
        self.old = w.base_plan(pub)
        self.use = [w.resources(pub, self.old, j) for j in self.ids]
        self.rank = [(self.old[j]["priority"], j) for j in self.ids]
        self.lower_lag = [[w.shared_lag(pub, i, j) for j in self.ids] for i in self.ids]
        self.upper_lag = [[lag_ceil(pub, i, j, self.lower_lag[i][j]) for j in self.ids] for i in self.ids]
        self.competitors = [[i for i in self.ids if i != j and self.lower_lag[i][j] is not None] for j in self.ids]
        self.seed_arcs = {(p, j): 0 for j in self.ids for p in self.tasks[j]["preds"]}
        self.dag_s, self.dag_f = w.cb.public_bounds(pub, obs)
        self.observed_s = [inf] * len(self.ids)
        self.observed_f = [inf] * len(self.ids)
        for view in obs:
            for kind in ("active", "completed"):
                for row in view[kind]:
                    i = row["task"]
                    latest = row.get("start")
                    if latest is None:
                        latest = view["sampled_at"] if kind == "active" else row["end"]-self.tasks[i]["d_min"]
                    self.observed_s[i] = min(self.observed_s[i], latest)
                    if kind == "completed":
                        self.observed_f[i] = min(self.observed_f[i], row["end"])
        self.seen = w.cb.obs_started(obs)
        # FAPR's public mission-origin contract allows zero travel on a robot's first visit.
        # A caller with an unknown depot/availability can instead supply +inf per robot/row.
        self.first_arrival = first_arrival if first_arrival is not None else [
            {r: 0 for r in task["team"]} for task in self.tasks
        ]

    def propagate(self, arcs, floors):
        parents = [[] for _ in self.ids]
        for i, j in arcs:
            parents[j].append(i)
        order, _ = w.cb.graph({"tasks": [{"id": j, "preds": ps} for j, ps in enumerate(parents)]})
        past = [set() for _ in self.ids]
        s, f = [bounds.copy() for bounds in floors]
        service = [0] * len(s)
        for j in order:
            for i in parents[j]:
                past[j].update(past[i], (i,))
                s[j] = max(s[j], f[i]+arcs[i, j])
            jobs = defaultdict(list)
            for i in sorted(past[j]):
                for r in self.use[i]:
                    jobs[r].append((s[i], service[i], self.lower_lag[i][j] or 0))
            for queue in jobs.values():
                s[j] = max(s[j], v2.energy(queue))
            service[j] = self.tasks[j]["d_min"] * w.degradation_factor(
                self.tasks[j]["team"], s[j], self.pub.get("fault_announcements", ())
            )
            f[j] = max(f[j], s[j]+service[j])
        return s, f, past

    def first_witness(self, j, lower, finish_upper, past):
        """Earliest continuous time passing WC-Z for these inputs."""
        t = max([self.epoch_floor]+[finish_upper[p] for p in self.tasks[j]["preds"]])
        for r, initial in self.first_arrival[j].items():
            if initial:
                prior = min((finish_upper[c] for c in self.competitors[j]
                             if r in self.tasks[c]["team"]), default=inf)
                t = max(t, min(initial, prior))
        while t <= self.a:
            required = t
            for c in self.competitors[j]:
                if j in past[c] or lower[c] > t or (lower[c] == t and self.rank[c] > self.rank[j]):
                    continue
                required = max(required, finish_upper[c]+self.upper_lag[c][j])
            if required == t:
                return t
            t = required
        return inf

    def upper_closure(self, lower, past, durations, use_wc):
        B = self.observed_s.copy()
        for depth in range(len(B)+1):
            Q = [min(self.observed_f[i], B[i]+durations[i]) for i in self.ids]
            if not use_wc:
                return B, Q
            new = [min(B[j], self.first_witness(j, lower, Q, past)) for j in self.ids]
            if new == B:
                return B, Q
            B = new
        raise AssertionError("upper proof depth exceeded n")


@dataclass
class Envelope:
    s: list
    f: list
    B: list
    Q: list
    arcs: dict
    past: list
    firing: Counter


def solve(m, durations, *, base=None):
    """First saturate JPS alone, then add WC and count extra ST2 firings."""
    arcs = dict(m.seed_arcs if base is None else base.arcs)
    floors = (m.dag_s, m.dag_f) if base is None else (base.s, base.f)
    firing = Counter()
    for iteration in range(2*len(m.ids)**2+2):
        s, f, past = m.propagate(arcs, floors)
        floors = (s, f)
        B, Q = m.upper_closure(s, past, durations, use_wc=base is not None)
        add = {}
        for j in m.ids:
            for k in m.competitors[j]:
                lag = m.lower_lag[k][j]
                if lag <= arcs.get((k, j), -1):
                    continue
                reverse_floor = f[j]+m.lower_lag[j][k]
                if k in past[j] or reverse_floor > B[k]:
                    add[k, j] = lag
                    if k not in past[j] and base is not None:
                        firing["new_ST2"] += 1
                        if reverse_floor <= m.observed_s[k]:
                            firing["direct_feedback"] += 1
                            firing["positive_anchor"] += B[k] > 0
                            firing["unobserved_anchor"] += k not in m.seen
        if not add:
            firing["outer_rounds"] = iteration
            return Envelope(s, f, B, Q, arcs, past, firing)
        arcs.update(add)
    raise AssertionError("too many arc additions")


def certificates(m, candidate, b, bounded):
    unbounded = [inf] * len(m.ids)
    base = solve(m, unbounded)
    jps_s, jps_f, _ = v2.closure(m.pub, m.obs)
    assert base.s == jps_s and base.f == jps_f
    st_s, _, _ = w.st_bounds(m.pub, m.obs)
    no = solve(m, unbounded, base=base)
    yes = solve(m, bounded, base=base)
    assert all(no.s[i] <= yes.s[i]+w.EPS and yes.B[i] <= no.B[i] for i in m.ids)
    stages = {"DAG": m.dag_s, "ST": st_s, "JPS": base.s, "WC_inf": no.s, "WC_cap": yes.s}
    rows = {}
    for name, start in stages.items():
        bound = w.cb.window_active_projected_tasks(m.pub, m.old, candidate, m.obs, m.a, b, starts=start)
        rows[name] = bound["causal"]
        if name in ("WC_inf", "WC_cap"):
            e = no if name == "WC_inf" else yes
            rows[name] -= {i for i in m.ids if e.B[i] <= m.a}
    for before, after in zip(stages, list(stages)[1:]):
        assert rows[after] <= rows[before]
    return stages, rows, bound["universe"], base, no, yes


def check_bounds(m, env, truth, counts):
    for i in m.ids:
        start, finish = truth["started"][i], truth["finished"][i]
        assert env.s[i] <= start and env.f[i] <= finish, (i, env.s[i], start, env.f[i], finish)
        assert start <= env.B[i] and finish <= env.Q[i], (i, start, env.B[i], finish, env.Q[i])
        if env.B[i] <= m.a:
            assert start <= m.a
        counts["task_quads"] += 1
        counts["finite_start_upper"] += isfinite(env.B[i])
        counts["finite_finish_upper"] += isfinite(env.Q[i])


def signature(digest, row):
    digest.update((json.dumps(row)+"\n").encode())


def families(m, universe, rows):
    edges = [m.use[j] & universe for j in m.ids]
    # Ascending size and sorted resource order provide a deterministic minimum lease.
    leases = list(w.subsets(universe))
    return {name: [L for L in leases if all(L & edges[j] for j in active)]
            for name, active in rows.items()}


def exact_case(i, rng, sums, digest):
    specs = [(rng.randrange(3), rng.randrange(3), 1+rng.randrange(2),
              [p for p in range(j) if rng.random() < .25]) for j in range(5)]
    changed = rng.sample(range(5), 1+i%2)
    travel, a, b = bool(i%2), i%3, i%3+1+i%4
    signature(digest, [i, specs, changed, travel, a, b])
    ins = w.toy(specs, coords=[(0, 0), (1, 0), (2, 0)] if travel else None)
    m = Model(w.public_instance(ins), [], a)
    candidate = deepcopy(m.old)
    for j in changed:
        candidate[j]["priority"] += 10
    cap = [task[2]+(2 if j<2 else 0) for j, task in enumerate(specs)]
    _, rows, U, base, no, yes = certificates(m, candidate, b, cap)
    static = {j for j in m.ids if m.use[j] & U}
    equiv = set(w.subsets(U))
    exposed = set()
    for delta in product((0, 2), repeat=2):
        tape = [task[2]+(delta[j] if j<2 else 0) for j, task in enumerate(specs)]
        ins["actual_durations"] = tape
        truth = w.simulate(ins)
        p = dict(m.pub, tasks=[dict(task,d_max=upper) for task,upper in zip(m.tasks,cap)],
                 fault_free_until=a)
        for mode in ('unbounded','bounded'):
            for history in ('full','trigger_only'):
                bound = compute_twosided_bounds(p, [], a, mode, history)
                assert all(bound['starts'][j] <= truth['started'][j]+w.EPS and
                           truth['started'][j] <= bound['start_upper'][j]+w.EPS and
                           bound['finishes'][j] <= truth['finished'][j]+w.EPS for j in m.ids)
                sums['production_'+mode+'_'+history].update(worlds=1, Z=len(bound['must_start']))
        for label, env in (("WC_inf", no), ("WC_cap", yes)):
            check_bounds(m, env, truth, sums[label])
        prefix = w.simulate(ins, until=a)
        _, ref = v2.tiny_replay(specs, tape, travel, a, b, static)
        for L in w.subsets(U):
            veto = {j for j in static if m.use[j] & L}
            _, trial = v2.tiny_replay(specs, tape, travel, a, b, veto)
            replay = w.simulate(ins, resume=prefix, until=b, locks=L)
            assert trial == [(e["time"], e["kind"], e["task"]) for e in replay["events"]]
            if trial != ref:
                equiv.discard(L)
            sums["audit"]["world_leases"] += 1
        for j in static:
            st, _ = v2.tiny_replay(specs, tape, travel, a, b, static-{j})
            if a < st.get(j, inf) <= b:
                exposed.add(j)
    zero = set()
    for j in sorted(m.ids, key=m.rank.__getitem__):
        if not specs[j][3] and all(m.use[j].isdisjoint(m.use[k]) for k in zero):
            zero.add(j)
    assert zero == {j for j in m.ids if no.B[j] == 0}
    rows["JPS+root"] = rows["JPS"]-zero
    assert exposed <= rows["WC_cap"] <= rows["WC_inf"] <= rows["JPS+root"]
    rows["Exact"] = exposed
    fam = families(m, U, rows)
    assert set(fam["Exact"]) == equiv
    for label, active in rows.items():
        assert set(fam[label]) <= equiv
        sums[label].update(rows=len(active), leases=len(fam[label]), gap=(set(fam[label]) != equiv))
    for label, env in (("WC_inf", no), ("WC_cap", yes)):
        tally(sums[label], m, env, base, [inf]*5 if label == "WC_inf" else cap)


def tally(count, m, env, base, durations):
    before_feedback, _ = m.upper_closure(base.s, base.past, durations, True)
    fixed_lower, _ = m.upper_closure(base.s, env.past, durations, True)
    dag_lower, _ = m.upper_closure(m.dag_s, base.past, durations, True)
    Z = {i for i in m.ids if i not in m.seen and env.B[i] <= m.a}
    positive = {i for i in Z if env.B[i] > 0}
    count.update(Z=len(Z), positive_B=len(positive), snapshots_Z=bool(Z),
                 snapshots_positive_B=bool(positive),
                 JPS_numeric_unlocks=sum(dag_lower[i] > m.a >= before_feedback[i] for i in m.ids),
                 feedback_numeric_unlocks=sum(fixed_lower[i] > m.a for i in Z),
                 feedback_unlocked_Z=sum(before_feedback[i] > m.a for i in Z),
                 feedback_improved_B=sum(env.B[i] < before_feedback[i] for i in m.ids),
                 snapshots_feedback=bool(env.firing["direct_feedback"]))
    count.update({k: env.firing[k] for k in ("direct_feedback", "positive_anchor", "unobserved_anchor", "new_ST2")})
    count["max_outer_rounds"] = max(count["max_outer_rounds"], env.firing["outer_rounds"])


def exact_audit(n, seed):
    rng, digest, baseline = Random(seed), hashlib.sha256(), Counter()
    sums = defaultdict(Counter)
    for i in range(n):
        # Frozen Wave 1 interleaves six probes on a single PRNG.
        w.execution_probes(i, rng, baseline, seed)
        exact_case(i, rng, sums, digest)
        w.flowshop_gates(rng, baseline)
        w.optimization_probes(rng, baseline)
        w.economics(rng, baseline)
        w.voi_example(rng, baseline)
    if n == 1024 and seed == w.SEED:
        assert digest.hexdigest() == "8a16774708e4b2829e0b4e690bebc3acfde1554dfb90532e804bc377bc9a3c72"
        for key, pair in {"ST": (3053, 609), "JPS": (3064, 607), "JPS+root": (3888, 263),
                          "Exact": (4459, 0)}.items():
            assert (sums[key]["leases"], sums[key]["gap"]) == pair
    return {"seed": seed, "instances": n, "corpus_sha256": digest.hexdigest(), "counts": sums}


def mid_instance(i, seed):
    k, n = 2+i%3, 16+(i//5)%5
    spatial, degraded = bool(i%2), bool((i//2)%2)
    topology = w.TOPOLOGIES[i%5]
    ins = w.make_instance(seed+17*i, 3*k, n, K=k, topology=topology, uncertainty="two_sided",
                          travel_enabled=spatial, robot_speed=1+i%3)
    if degraded:
        nominal_run = w.simulate(ins)
        trigger = sorted(nominal_run["finished"], key=nominal_run["finished"].get)[n//5]
        ins["degradation_events"] = [dict(trigger_task=trigger, robots=ins["tasks"][trigger]["team"][:1],
                                          factor=2., binding="executing_slots")]
    return ins, topology, spatial, degraded


def mid_view(ins, at, rng):
    # Strict subset of peers, oldest sample >= 0.55*at; at least one partial history.
    robots = rng.sample(range(ins["nrobots"]), rng.randint(1, ins["nrobots"]-1))
    obs = []
    for pos, r in enumerate(robots):
        t = at if pos == 0 else at*rng.choice((.55, .8, 1.))
        view = w.observe(ins, w.simulate(ins, until=t), r)
        if pos == 0 or rng.random() < .45:
            view["complete_history"] = False
            for kind in ("active", "completed"):
                view[kind] = [row for row in view[kind] if rng.random() < .7]
        for row in view["completed"]+view["active"]:
            if rng.random() < .15:
                row.pop("start", None)
        obs.append(view)
    return obs


def mid_snapshot(ins, truth, at, latency, rng, degraded, sums, by_cell, digest):
    prefix = w.simulate(ins, until=at)
    clock = w.phase_clock(at, latency)
    a, b = clock["protect"], clock["prepare"]
    assert 0 < at <= a <= b
    obs = mid_view(ins, at, rng)
    m = Model(w.public_instance(ins, state=prefix), obs, a)
    pool = sorted(set(m.ids)-m.seen)
    changed = rng.sample(pool, min(len(pool), rng.randint(1, 3)))
    candidate = deepcopy(m.old)
    for j in changed:
        candidate[j]["priority"] -= 100
        if rng.getrandbits(1):
            team = candidate[j]["team"]
            team[0] = rng.choice(ins["role_groups"][ins["tasks"][j]["required_roles"][0]])
    signature(digest, [at, latency, m.pub, obs, candidate])
    # Public contract, not the hidden fault target/time: healthy arm 1, fault arm <= 2.
    cap = [1.8*task["duration"]*(2 if degraded else 1) for task in m.tasks]
    stages, rows, U, base, no, yes = certificates(m, candidate, b, cap)
    fam = families(m, U, rows)
    activated = w.simulate(ins, until=a, resume=prefix)
    p = dict(m.pub, decision_time=at, d_max_mult=3.6 if degraded else 1.8, fault_free_until=a)
    for mode in ('unbounded', 'bounded'):
        for history in ('full','trigger_only'):
            bound = compute_twosided_bounds(p, obs, a, mode, history)
            for j in m.ids:
                assert bound['starts'][j] <= truth['started'][j]+w.EPS
                assert bound['finishes'][j] <= truth['finished'][j]+w.EPS
                assert truth['started'][j] <= bound['start_upper'][j]+w.EPS
            assert bound['must_start'] <= activated['started'].keys()
            sums['production_'+mode+'_'+history].update(snapshots=1, Z=len(bound['must_start']),
                        safe=sum(x>a for x in bound['starts']), doom=bool(bound['must_start'] & set(changed)))
    arbitrary = [r for r in sorted(U) if rng.getrandbits(1)]
    taped = w.simulate(ins, resume=w.simulate(ins, until=b, resume=activated, locks=arbitrary))
    reference, rc = w.transaction(ins, prefix, candidate, U, latency, finish=True)
    sums["audit"].update(snapshots=1, task_rows=len(m.ids), observed=len(m.seen), unobserved=len(pool),
                         candidates=bool(changed), actual_aborts=rc["status"] == "ABORTED",
                         known_fault=bool(m.pub.get("fault_announcements")))
    for label, start in stages.items():
        safe = {i for i in pool if start[i] > a}
        assert all(truth["started"][i] > a for i in safe)
        count = sums[label]
        count.update(rows=len(rows[label]), leases=len(fam[label]), min_locks=len(fam[label][0]), safe=len(safe))
        count["smaller_min_vs_JPS"] += len(fam[label][0]) < len(fam["JPS"][0])
        count["more_leases_vs_JPS"] += len(fam[label]) > len(fam["JPS"])
        if label not in ("WC_inf", "WC_cap"):
            continue
        env = no if label == "WC_inf" else yes
        for replay in (truth, taped):
            check_bounds(m, env, replay, count)
        tally(count, m, env, base, [inf]*len(m.ids) if label == "WC_inf" else cap)
        Z = {i for i in pool if env.B[i] <= a}
        _, receipt = compare_trace(ins, prefix, candidate, fam[label][0], latency, reference, rc)
        doomed = bool(Z.intersection(changed))
        assert not doomed or receipt["status"] == "ABORTED"
        assert Z <= activated["started"].keys() and safe.isdisjoint(Z)
        count.update(doomed=doomed, doomed_units=len(Z.intersection(changed)), full_traces=1,
                     Z_truth_after_zero=sum(truth["started"][i] > 0 for i in Z),
                     Z_truth_after_trigger=sum(truth["started"][i] > at for i in Z),
                     Z_cert_after_trigger=sum(env.s[i] > at for i in Z),
                     snapshots_extra_safe=any(env.s[i] > a >= base.s[i] for i in pool))
        by_cell[label].update(snapshots=1, Z=len(Z), positive_B=sum(env.B[i] > 0 for i in Z),
                              doomed=doomed, direct_feedback=env.firing["direct_feedback"])

    # Paired evidence ablation: no WC before trigger, unknown first availability/location.
    # A completed, certified visit on the robot may still rule out its first-visit branch.
    local = copy(m)
    local.epoch_floor = at
    local.first_arrival = [{r: inf for r in task["team"]} for task in m.tasks]
    cold_rows = {}
    for label, durations, full in (("epoch_inf", [inf]*len(m.ids), no), ("epoch_cap", cap, yes)):
        env = solve(local, durations, base=base)
        Z = {i for i in pool if env.B[i] <= a}
        assert all(full.B[i] <= env.B[i]+w.EPS for i in m.ids)
        check_bounds(local, env, truth, sums[label])
        check_bounds(local, env, taped, sums[label])
        bound = w.cb.window_active_projected_tasks(local.pub, local.old, candidate, obs, a, b, starts=env.s)
        cold_rows[label] = bound["causal"]-Z
        doomed = bool(Z.intersection(changed))
        assert not doomed or rc["status"] == "ABORTED"
        sums[label].update(Z=len(Z), snapshots_Z=bool(Z), direct_feedback=env.firing["direct_feedback"],
                           safe=sum(env.s[i] > a for i in pool), doomed=doomed, rows=len(cold_rows[label]))
    for label, family in families(m, U, cold_rows).items():
        compare_trace(ins, prefix, candidate, family[0], latency, reference, rc)
        sums[label].update(leases=len(family), min_locks=len(family[0]), full_traces=1)

    # A different compatible world for the infinity arm: past completions unchanged,
    # every unfinished service (including active service) gets base duration 4*d_nom.
    stress = dict(ins, actual_durations=[old if i in prefix["finished"] else 4*task["duration"]
                                        for i, (old, task) in enumerate(zip(ins["actual_durations"], m.tasks))])
    tail_prefix = w.simulate(stress, until=at)
    assert tail_prefix["events"] == prefix["events"] and w.public_instance(stress, state=tail_prefix) == m.pub
    tail = w.simulate(stress, resume=tail_prefix)
    check_bounds(m, no, tail, sums["tail_inf"])
    tail_ref, tail_rc = w.transaction(stress, tail_prefix, candidate, U, latency, finish=True)
    compare_trace(stress, tail_prefix, candidate, fam["WC_inf"][0], latency, tail_ref, tail_rc)
    if any(no.B[i] <= a for i in changed):
        assert tail_rc["status"] == "ABORTED"
    sums["tail_inf"].update(full_traces=1, extended_durations=len(m.ids)-len(prefix["finished"]))


def compare_trace(ins, prefix, candidate, L, latency, reference, rc):
    actual, receipt = w.transaction(ins, prefix, candidate, L, latency, finish=True)
    assert actual["events"] == reference["events"] and actual["makespan"] == reference["makespan"]
    assert receipt["status"] == rc["status"] and receipt["invalidated_tasks"] == rc["invalidated_tasks"]
    return actual, receipt


def mid_audit(n, seed):
    sums, cells = defaultdict(Counter), {}
    digest = hashlib.sha256()
    for i in range(n):
        ins, topology, spatial, degraded = mid_instance(i, seed)
        truth = w.simulate(ins)
        times = sorted(set(truth["finished"].values()))
        assert len(times) >= 4
        cell = cells.setdefault(f"travel={int(spatial)},fault={int(degraded)}", defaultdict(Counter))
        sums["instances"][topology] += 1
        for e, at in enumerate((times[len(times)//4], times[3*len(times)//5])):
            rng = Random(seed+65537*i+1009*e)
            mid_snapshot(ins, truth, at, (i//4+e)%4, rng, degraded, sums, cell, digest)
    return {"seed": seed, "instances": n, "snapshots_per_instance": 2,
            "view_sha256": digest.hexdigest(), "counts": sums, "cells": cells}


def fixtures():
    # A lower-priority task admitted while the target waits for a predecessor.
    trap = w.toy([(0, 0, 2, []), (1, 1, 1, [0]), (1, 2, 7, [])])
    at = w.simulate(trap, until=2)
    m = Model(w.public_instance(trap), [w.observe(trap, at, 0)], 2)
    no = solve(m, [inf]*3, base=solve(m, [inf]*3))
    assert no.B[1] == inf and w.simulate(trap)["started"][1] == 7

    # Lower-priority c cannot start before DAG readiness at 1. Its gate opens at 2,
    # and it starts while the target's second resource is still busy until 4.
    trap = w.toy([(0, 3, 1, []), (1, 4, 2, []), (2, 0, 4, []),
                  (3, 0, 1, [0]), (3, 1, 7, [1])])
    state = w.simulate(trap)
    assert tuple(state["started"][j] for j in (3, 4)) == (9, 2)
    m = Model(w.public_instance(trap), [], 4)
    env = solve(m, [1, 2, 4, 1, 7], base=solve(m, [inf]*5))
    assert m.dag_s[4] >= 1 and env.B[3] == inf

    # Earliest feasible finish plus direct ceiling travel, including irrational distances.
    travel = w.toy([(0, 0, 1, []), (0, 1, 1, [0])], coords=[(0, 0), (1, 1)])
    m = Model(w.public_instance(travel), [], 1+w.shared_lag(w.public_instance(travel), 0, 1))
    env = solve(m, [1, 1], base=solve(m, [inf]*2))
    assert m.a < w.simulate(travel)["started"][1] and env.B[1] == inf
    m = Model(w.public_instance(travel), [], 10, first_arrival=[{0: inf}, {0: inf}])
    env = solve(m, [1, 1], base=solve(m, [inf]*2))
    assert env.B == [inf, inf]

    # Positive mid-mission unobserved start, direct feedback arc, and an extra safe row.
    ex = w.toy([(0, 0, 2, []), (1, 1, 4, [0]), (1, 2, 1, [0])])
    obs = [w.observe(ex, w.simulate(ex, until=2), 0)]
    m = Model(w.public_instance(ex), obs, 3)
    base = solve(m, [inf]*3)
    env = solve(m, [inf]*3, base=base)
    assert env.B[1] == 2 and (1, 2) in env.arcs and base.s[2] == 2 and env.s[2] == 6
    assert 1 not in m.seen and env.firing["positive_anchor"] >= 1
    candidate = deepcopy(m.old)
    for j in (1, 2):
        candidate[j]["priority"] += 10
    prefix = w.simulate(ex, until=2)
    for groups, accepted in (([{1}, {2}], {2}), ([{1, 2}], set())):
        installed, _ = w.partial(ex, prefix, candidate, {"r1"}, 3, 4, 5, groups)
        assert installed == accepted

    # Hold the graph available to WC fixed: raising the high-priority competitor's
    # lower bound alone unlocks the unrelated station peer at t=0.
    blocks = w.toy([(0, 0, 4, []), (0, 1, 1, []), (1, 1, 1, [])])
    m = Model(w.public_instance(blocks), [], 0)
    base = solve(m, [inf]*3)
    env = solve(m, [inf]*3, base=base)
    before, _ = m.upper_closure(base.s, base.past, [inf]*3, True)
    after, _ = m.upper_closure(env.s, base.past, [inf]*3, True)
    assert before[2] == inf and env.s[1] == 4 and after[2] == env.B[2] == 0
    return {"priority_trap": 7, "multi_resource_trap": 9, "spatial_rounding": True,
            "unknown_initial_arrival": True, "mid_positive_B": 2, "feedback_safe_L": 6,
            "partial_group_controls": 2, "numeric_lower_unlock": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=("all", "fixtures", "exact", "mid"), default="all")
    parser.add_argument("--exact-n", type=int, default=1024)
    parser.add_argument("--mid-n", type=int, default=512)
    args = parser.parse_args()
    if not __debug__:
        raise ValueError("assertions required")
    print(json.dumps({"python": platform.python_version(), "numpy": v2.np.__version__,
                      "scipy": v2.scipy.__version__, "file_sha256": {
                          p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in [
                              Path(__file__), Path(v2.__file__), Path(w.__file__), Path(w.cb.__file__),
                              Path(w.simulate.__code__.co_filename), Path(w.make_instance.__code__.co_filename)
                          ]}}, sort_keys=True), flush=True)
    for name, run in (("fixtures", fixtures), ("exact", lambda: exact_audit(args.exact_n, w.SEED)),
                      ("mid", lambda: mid_audit(args.mid_n, w.SEED+30))):
        if args.part in ("all", name):
            print(json.dumps({name: run()}, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
