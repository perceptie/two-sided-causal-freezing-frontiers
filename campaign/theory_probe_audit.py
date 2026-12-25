#!/usr/bin/env python3
"""Local, seed-fixed research probes. Execute with python3 -B theory_probe_audit.py.
The imported fapr package supplies the read-only dispatcher, instance generator and baseline bounds.
No external data files, third-party Python packages, solver installations or network services are required.
"""

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from fractions import Fraction
from itertools import combinations, product
from math import inf, isqrt
from pathlib import Path
from random import Random
import sys

sys.dont_write_bytecode = True

from fapr import causal_bounds as cb
from fapr.instances import make_instance, TOPOLOGIES
from fapr.simulator import (
    base_plan,
    degradation_factor,
    normalize_plan,
    observe,
    phase_clock,
    public_instance,
    resources,
    simulate,
    transaction,
)

SEED = 20261201
EPS = 1e-8  # comparisons against the floating-point executor, not admission decisions


def subsets(items):
    items = tuple(sorted(items))
    for k in range(len(items) + 1):
        yield from map(frozenset, combinations(items, k))


def hit(L, edges):
    return all(L & e for e in edges)


def ancestors(tasks):
    order, _ = cb.graph({"tasks": tasks})
    result = [set() for _ in tasks]
    for j in order:
        for i in tasks[j]["preds"]:
            result[j].update(result[i], (i,))
    return result


def shared_lag(pub, k, j):
    """Return None for disjoint edges, otherwise a lower bound on the direct travel lag."""
    x, y = pub["tasks"][k], pub["tasks"][j]
    robot = bool(set(x["team"]) & set(y["team"]))
    if not robot and x["station"] != y["station"]:
        return None
    if not robot or not pub.get("travel_enabled"):
        return 0
    coords = pub["station_coords"]

    def pt(i):
        return coords[str(i)] if isinstance(coords, dict) and i not in coords else coords[i]

    a, b = pt(x["station"]), pt(y["station"])
    # Integer-coordinate probes: lower-bound Euclidean length by a dyadic rational.
    squared = sum((u - v) ** 2 for u, v in zip(a, b))
    return isqrt(squared * 1024**2) / (1024 * pub.get("robot_speed", 1))


def st_bounds(pub, obs):
    """Monotone order inference on an unchanged old-plan continuation, using only public data."""
    tasks = pub["tasks"]
    n = len(tasks)
    starts, finishes = cb.public_bounds(pub, obs)
    latest = {}
    for sample in obs:
        for kind in ("active", "completed"):
            for row in sample[kind]:
                k = row["task"]
                upper = row.get("start")
                if upper is None:
                    upper = (
                        sample["sampled_at"]
                        if kind == "active"
                        else row["end"] - tasks[k]["d_min"]
                    )
                latest[k] = min(latest.get(k, inf), upper)
    links = {(p, t["id"]): 0 for t in tasks for p in t["preds"]}
    rounds = 0
    while True:
        added = {}
        parents = [[] for _ in tasks]
        for k, j in links:
            parents[j].append(k)
        past = ancestors([{"id": j, "preds": parents[j]} for j in range(n)])
        for k in range(n):
            upper = latest.get(k, inf)
            for j, t in enumerate(tasks):
                if j == k:
                    continue
                lag = shared_lag(pub, k, j)
                if lag is None or lag <= links.get((k, j), -1):
                    continue
                # A completed j and a subsequent k would require f_j+travel(j,k) <= s_k.
                if k in past[j] or finishes[j] + lag > upper:
                    added[k, j] = lag
        if not added:
            return starts, finishes, rounds
        rounds += 1
        links.update(added)
        ps = [[] for _ in tasks]
        for (k, j), lag in links.items():
            ps[j].append((k, lag))
        order, _ = cb.graph(
            {"tasks": [{"id": i, "preds": [k for k, _ in ps[i]]} for i in range(n)]}
        )
        for j in order:
            starts[j] = max([starts[j]] + [finishes[k] + lag for k, lag in ps[j]])
            factor = degradation_factor(
                tasks[j]["team"], starts[j], pub.get("fault_announcements", ())
            )
            finishes[j] = max(finishes[j], starts[j] + tasks[j]["d_min"] * factor)
        assert rounds <= n * n + 1


def capacity_bounds(pub, starts, finishes):
    """Separate, optional ancestor-workload pass; the ST comparison excludes this add-on."""
    tasks = pub["tasks"]
    order, _ = cb.graph(pub)
    anc = ancestors(tasks)
    old = base_plan(pub)
    s = list(starts)
    f = list(finishes)
    for j in order:
        s[j] = max([s[j]] + [f[i] for i in tasks[j]["preds"]])
        jobs = defaultdict(list)
        for i in anc[j]:
            for r in resources(pub, old, i):
                jobs[r].append((s[i], tasks[i]["d_min"]))
        for work in jobs.values():
            total = 0
            for release, duration in sorted(work, reverse=True):
                total += duration
                s[j] = max(s[j], release + total)
        factor = degradation_factor(tasks[j]["team"], s[j], pub.get("fault_announcements", ()))
        f[j] = max(f[j], s[j] + tasks[j]["d_min"] * factor)
    return s, f


def minimal(unit, anc):
    return {j for j in unit if not (anc[j] & unit)}


def greedy_cover(edges, rng):
    L = set()
    for edge in sorted(edges, key=lambda e: (len(e), sorted(e))):
        if not L & edge:
            L.add(rng.choice(sorted(edge)))
    return frozenset(L)


def partition(C, old, candidate, pub, couple):
    if not couple:
        return [{j} for j in sorted(C)]
    touch = {i: resources(pub, old, i) | resources(pub, candidate, i) for i in C}
    components = []
    unseen = set(C)
    while unseen:
        todo = [min(unseen)]
        group = set()
        while todo:
            i = todo.pop()
            if i not in unseen:
                continue
            unseen.remove(i)
            group.add(i)
            todo.extend(j for j in unseen if touch[i] & touch[j])
        components.append(group)
    return components


def partial(instance, prefix, candidate, L, a, b, c, groups):
    """One joint snapshot and one atomic install of a hybrid. No independent drifting epochs."""
    old = prefix["plan"]
    pre = simulate(instance, until=a, resume=prefix)
    val = simulate(instance, until=b, resume=pre, locks=L)
    accepted = set().union(*(g for g in groups if not g.intersection(val["started"])))
    if not accepted:
        return accepted, simulate(instance, resume=val)
    P = set().union(
        *(resources(instance, old, j) | resources(instance, candidate, j) for j in accepted)
    )
    end = simulate(instance, until=c, resume=val, locks=P)
    assert accepted.isdisjoint(end["started"])
    hybrid = {i: candidate[i] if i in accepted else old[i] for i in old}
    normalize_plan(instance, hybrid)
    return accepted, simulate(instance, resume=end, plan=hybrid)


def sampled_instance(i, seed):
    k = 2 + i % 3
    n = k * 3
    ntasks = 16 + i % 5
    topo = TOPOLOGIES[i % len(TOPOLOGIES)]
    instance = make_instance(
        seed + 17 * i,
        n,
        ntasks,
        topology=topo,
        K=k,
        uncertainty="two_sided",
        travel_enabled=i % 4 != 0,
        robot_speed=(1 + i % 3),
    )
    if i % 4 != 1:
        finished = simulate(instance)["finished"]
        ranked = sorted(finished, key=finished.get)
        f = ranked[len(ranked) // 5]
        instance["degradation_events"] = [
            dict(
                trigger_task=f,
                robots=instance["tasks"][f]["team"][:1],
                factor=2.0,
                binding="executing_slots",
            )
        ]
    return instance


def execution_probes(i, rng, c, seed):
    ins = sampled_instance(i, seed)
    c["execution instances"] += 1
    if ins["travel_enabled"] and ins.get("degradation_events"):
        c["spatial plus degradation instances"] += 1
    truth = simulate(ins)
    at = sorted(truth["finished"].values())[rng.randrange(1, len(ins["tasks"]) * 2 // 3)]
    prefix = simulate(ins, until=at)
    pub = public_instance(ins, state=prefix)
    old = base_plan(pub)
    obs = []
    for position, r in enumerate(
        rng.sample(range(ins["nrobots"]), rng.randint(1, ins["nrobots"]))
    ):
        t = at if position % 3 == 0 else at * rng.choice((0.55, 0.8, 1.0))
        view = observe(ins, simulate(ins, until=t), r)
        if rng.random() < 0.45:
            view["complete_history"] = False
            for kind in ("active", "completed"):
                view[kind] = [row for row in view[kind] if rng.random() < 0.7]
        for row in view["completed"] + view["active"]:
            if rng.random() < 0.15:
                row.pop("start", None)
        obs.append(view)
    s0, f0 = cb.public_bounds(pub, obs)
    st, ft, rounds = st_bounds(pub, obs)
    cap_s, cap_f = capacity_bounds(pub, st, ft)
    c["maximum closure rounds"] = max(c["maximum closure rounds"], rounds)
    for j in old:
        assert s0[j] <= st[j] + EPS and f0[j] <= ft[j] + EPS
        assert st[j] <= truth["started"][j] + EPS and ft[j] <= truth["finished"][j] + EPS
        assert cap_s[j] <= truth["started"][j] + EPS and cap_f[j] <= truth["finished"][j] + EPS
        c["strict workload start improvements beyond ST"] += cap_s[j] > st[j] + EPS
        c["paired task start/finish checks"] += 1
    clock = phase_clock(at, i % 4)
    a, b, end = (clock[k] for k in ("protect", "prepare", "commit"))
    seen = cb.obs_started(obs)
    pool = [j for j in old if j not in seen]
    safe0 = {j for j in pool if s0[j] > a}
    safe1 = {j for j in pool if st[j] > a}
    assert safe0 <= safe1
    c["safe pool baseline"] += len(safe0)
    c["safe pool ST"] += len(safe1)
    c["strictly larger safe pool cases"] += safe0 != safe1
    C = set(rng.sample(pool or list(old), min(len(pool or old), 1 + i % 4))) if i % 47 else set()
    if i % 13 == 0 and C:
        C.add(rng.choice(sorted(prefix["started"])))
    candidate = deepcopy(old)
    for j in C:
        candidate[j]["priority"] -= 100
        if rng.random() < 0.5:
            role = ins["tasks"][j]["required_roles"][0]
            candidate[j]["team"][0] = rng.choice(ins["role_groups"][role])
    baseline = cb.window_active_projected_tasks(pub, old, candidate, obs, a, b, starts=s0)
    up = cb.window_active_projected_tasks(pub, old, candidate, obs, a, b, starts=st)
    assert up["causal"] <= baseline["causal"]
    c["causal rows baseline"] += len(baseline["causal"])
    c["causal rows ST"] += len(up["causal"])
    c["strictly smaller causal set cases"] += baseline["causal"] != up["causal"]
    fewer = obs[::2]
    early, _, _ = st_bounds(pub, fewer)
    initial = cb.window_active_projected_tasks(pub, old, candidate, fewer, a, b, starts=early)
    assert up["causal"] <= initial["causal"]
    assert {j for j in old if j not in cb.obs_started(fewer) and early[j] > a} <= safe1
    c["consistent-report monotonicity checks"] += 1
    U = up["universe"]
    # This may be an uncertified lease. Release at b and continue on the OLD
    # plan to test the lower bounds on an independent dispatch trajectory.
    arbitrary = {r for k, r in enumerate(sorted(U)) if (k + i) % 3}
    activated = simulate(ins, until=a, resume=prefix)
    val = simulate(ins, until=b, resume=activated, locks=arbitrary)
    old_end = simulate(ins, resume=val)
    for j in old:
        assert cap_s[j] <= old_end["started"][j] + EPS and cap_f[j] <= old_end["finished"][j] + EPS
        assert st[j] <= old_end["started"][j] + EPS and ft[j] <= old_end["finished"][j] + EPS
        c["bounds under additional old-plan lease replays"] += 1

    def edge(j):
        return U & resources(pub, old, j)

    L = greedy_cover([edge(j) for j in up["causal"]], rng)
    ref, rc = transaction(ins, prefix, candidate, U, clock["protect"] - at, finish=True)
    actual, ac = transaction(ins, prefix, candidate, L, clock["protect"] - at, finish=True)
    assert (
        actual["events"] == ref["events"]
        and ac["status"] == rc["status"]
        and actual["makespan"] == ref["makespan"]
    )
    c["full ordered Old-Edge trace comparisons"] += 1
    for mode, req in (("baseline", baseline), ("ST", up)):
        # Exact minimum cardinality via one branch for each vertex of an uncovered edge.
        def cover(rows):
            if not rows:
                return 0
            return 1 + min(cover([e for e in rows if r not in e]) for r in min(rows, key=len))

        c["minimum certified leases " + mode] += cover([edge(j) for j in req["causal"]])
    anc = ancestors(ins["tasks"])
    for couple in (False, True):
        groups = partition(C, old, candidate, pub, couple)
        safe = [g for g in groups if all(st[j] > a for j in minimal(g, anc))]
        hard = [edge(j) for g in safe for j in minimal(g, anc)]
        held = greedy_cover(hard, rng)
        installed, terminal = partial(ins, prefix, candidate, held, a, b, end, groups)
        assert terminal["complete"] and all(g <= installed for g in safe)
        c["safe units installed"] += len(safe)
        c["unit protocol replays"] += 1
        c["strictly partial installations"] += bool(installed and installed != C)


def toy(specs, tape=None, coords=None):
    """Rows are (robot, station, duration floor, predecessors), one required role."""
    nr = max(r for r, _, _, _ in specs) + 1
    tasks = [
        dict(
            id=i,
            team=[r],
            station=s,
            required_roles=[0],
            duration=d,
            d_min=d,
            preds=list(ps),
            priority=float(i),
        )
        for i, (r, s, d, ps) in enumerate(specs)
    ]
    return dict(
        tasks=tasks,
        nrobots=nr + 1,
        role_groups=[list(range(nr)), [nr]],
        actual_durations=list(tape or [x[2] for x in specs]),
        travel_enabled=coords is not None,
        station_coords=coords or [],
        robot_speed=1,
    )


def ghost_copy(ins):
    """A never-reused private teammate realizes an individual task veto with the original simulator."""
    g = deepcopy(ins)
    for t in g["tasks"]:
        r = g["nrobots"]
        g["nrobots"] += 1
        g["role_groups"][1].append(r)
        t["required_roles"].append(1)
        t["team"].append(r)
    return g


def exact_family_probes(i, rng, c):
    specs = [
        (
            rng.randrange(3),
            rng.randrange(3),
            1 + rng.randrange(2),
            [p for p in range(j) if rng.random() < 0.25],
        )
        for j in range(5)
    ]
    ins = toy(specs, coords=[(0, 0), (1, 0), (2, 0)] if i % 2 else None)
    g = ghost_copy(ins)
    old = base_plan(ins)
    candidate = deepcopy(old)
    C = rng.sample(range(5), 1 + i % 2)
    for j in C:
        candidate[j]["priority"] += 10
    U = frozenset().union(*(resources(ins, old, j) for j in C))
    edges = [U & resources(ins, old, j) for j in old]
    S = {j for j, e in enumerate(edges) if e}
    a = i % 3
    b = a + 1 + i % 4
    exposed = set()
    equivalent = set(subsets(U))
    for delta in product((0, 2), repeat=2):
        g["actual_durations"] = list(ins["actual_durations"])
        for j, t in enumerate(delta):
            g["actual_durations"][j] += t
        prefix = simulate(g, until=a)

        def events(locks):
            return simulate(g, resume=prefix, until=b, locks=locks)["events"]

        ref = events(U)
        original = deepcopy(ins)
        original["actual_durations"] = list(g["actual_durations"])
        real_prefix = simulate(original, until=a)
        real_trace = simulate(original, resume=real_prefix, until=b, locks=U)["events"]
        signature = lambda trace: [(e["time"], e["kind"], e["task"], e["team"][0]) for e in trace]
        assert signature(real_trace) == signature(ref)
        c["private-veto instrumentation controls"] += 1
        ghost = lambda j: "r" + str(g["tasks"][j]["team"][-1])
        for j in S:
            trace = events({ghost(k) for k in S - {j}})
            if trace != ref:
                assert (
                    next(
                        e
                        for e in trace[len(prefix["events"]) :]
                        if e["kind"] == "start" and e["task"] in S
                    )["task"]
                    == j
                )
                exposed.add(j)
        for L in subsets(U):
            if events(L) != ref:
                equivalent.discard(L)
            c["finite-world lease comparisons"] += 1
    st, _, _ = st_bounds(public_instance(ins), [])
    A = cb.window_active_projected_tasks(
        public_instance(ins), old, candidate, [], a, b, starts=st
    )["causal"]
    assert exposed <= A
    exact = {L for L in subsets(U) if hit(L, [edges[j] for j in exposed])}
    cert = {L for L in subsets(U) if hit(L, [edges[j] for j in A])}
    assert exact == equivalent and cert <= exact
    assert (cert == exact) == all(any(edges[k] <= edges[j] for k in exposed) for j in A)
    c["exact robust families over finite support"] += 1
    c["strict semantic improvements over ST certificates"] += cert != exact


def flowshop_gates(rng, c):
    # Two jobs on three machines. Enumerate every sequence on each machine and
    # the earliest schedule it permits. Gate releases encode each feasible sequence.
    m = 3
    nj = 2
    n = m * nj
    p = [rng.randint(1, 4) for _ in range(n)]
    machine = lambda j: j % m
    preds = [[j - 1] if j % m else [] for j in range(n)]
    specs = [(m + i, m + i, 1, []) for i in range(n)]
    specs.extend((machine(j), 2 * n + j, p[j], [j] + [n + k for k in preds[j]]) for j in range(n))
    specs.append((m + n, 3 * n, 1, [n + j for j in range(n)]))
    optimum = inf
    observed = inf
    best_starts = None
    for bits in product((0, 1), repeat=m):
        arcs = [list(row) for row in preds]
        for k, bit in enumerate(bits):
            first, second = (k, k + m) if bit == 0 else (k + m, k)
            arcs[second].append(first)
        try:
            order, _ = cb.graph({"tasks": [{"id": j, "preds": row} for j, row in enumerate(arcs)]})
        except ValueError:
            continue
        end = [0] * n
        for j in order:
            end[j] = p[j] + max((end[k] for k in arcs[j]), default=0)
        if max(end) < optimum:
            optimum = max(end)
            best_starts = [end[j] - p[j] for j in range(n)]
        tape = [1 + end[j] - p[j] for j in range(n)] + p + [1]
        state = simulate(toy(specs, tape))
        assert all(state["started"][n + j] == tape[j] for j in range(n))
        observed = min(observed, state["started"][2 * n] - 1)
        c["realized machine-order schedules"] += 1
    assert optimum == observed
    # Encode both sides of the makespan deadline in the actual frozen phase clock.
    # All gates start at zero; a separate private task triggers at time one.
    for D in (optimum - 1, optimum):
        clock = phase_clock(1, D)
        a = clock["protect"]
        gated = [(r, s, a + 1, ps) for r, s, _, ps in specs[:n]]
        gated += [(r, s, 4 * d, ps) for r, s, d, ps in specs[n : 2 * n]]
        gated += [specs[-1], (m + n + 1, 3 * n + 1, 1, [])]
        tape = [a + 1 + 4 * t for t in best_starts] + [4 * d for d in p] + [1, 1]
        ins = toy(gated, tape)
        prefix = simulate(ins, until=1)
        candidate = base_plan(ins)
        candidate[2 * n]["priority"] += 1
        U = resources(ins, prefix["plan"], 2 * n)
        locked, rc = transaction(ins, prefix, candidate, U, D, finish=True)
        free, fc = transaction(ins, prefix, candidate, (), D, finish=True)
        assert (locked["events"] != free["events"]) == (optimum <= D)
        assert rc["status"] == "COMMITTED" and (fc["status"] == "ABORTED") == (optimum <= D)
        c["phase-clock hardness boundary replays"] += 1
    c["gated flow-shop instances"] += 1


def brute(V, H, Q, J, w):
    def cost(L):
        return (
            sum(w[r] for r in L)
            + sum(b for e, b in Q if not e & L)
            + sum(g for e, g in J if e & L)
        )

    return min((cost(L), len(L), tuple(sorted(L))) for L in subsets(V) if hit(L, H))


def reduced(V, H, Q, J, w, c):
    V = set(V)
    H = list(H)
    Q = list(Q)
    J = list(J)
    F = set()
    offset = 0
    while True:
        offset += sum(b for e, b in Q if not e)
        Q = [(e, b) for e, b in Q if e and b]
        J = [(e, g) for e, g in J if e and g]
        H = list({e for e in H if not any(h < e for h in H)})
        forced = set().union(*(e for e in H if len(e) == 1))
        if forced:
            c["forced hard singleton vertices"] += len(forced)
            offset += sum(w[r] for r in forced) + sum(g for e, g in J if e & forced)
            F.update(forced)
            V -= forced
            H = [e for e in H if not e & forced]
            Q = [(e, b) for e, b in Q if not e & forced]
            J = [(e, g) for e, g in J if not e & forced]
            continue
        drop = next(
            (
                r
                for r in sorted(V)
                for s in sorted(V - {r})
                if w[s] <= w[r]
                and all(r not in e or s in e for e in H)
                and all(r not in e or s in e for e, _ in Q)
                and all(s not in e or r in e for e, _ in J)
            ),
            None,
        )
        if drop is None:
            break
        c["sequential signed-dominance removals"] += 1
        V.remove(drop)
        H = [e - {drop} for e in H]
        Q = [(e - {drop}, b) for e, b in Q]
        J = [(e - {drop}, g) for e, g in J]
    while V:
        comp = {next(iter(V))}
        while True:
            grow = comp.union(*(e for e in H + [e for e, _ in Q + J] if e & comp))
            if grow == comp:
                break
            comp = grow
        val, _, ids = brute(
            comp,
            [e for e in H if e & comp],
            [(e, b) for e, b in Q if e & comp],
            [(e, g) for e, g in J if e & comp],
            w,
        )
        offset += val
        F.update(ids)
        V -= comp
        c["residual components solved"] += 1
    return offset, F


def optimization_probes(rng, c):
    V = set(range(rng.randint(2, 8)))

    def edge(nonempty):
        return frozenset(rng.sample(sorted(V), rng.randint(int(nonempty), min(4, len(V)))))

    H = [edge(True) for _ in range(rng.randrange(6))]
    Q = [(edge(False), rng.randrange(7)) for _ in range(rng.randrange(7))]
    J = [(edge(False), rng.randrange(7)) for _ in range(rng.randrange(7))]
    w = {r: rng.randrange(5) for r in V}
    opt, _, _ = brute(V, H, Q, J, w)
    val, L = reduced(V, H, Q, J, w, c)
    assert hit(L, H) and opt == val == sum(w[r] for r in L) + sum(
        b for e, b in Q if not e & L
    ) + sum(g for e, g in J if e & L)
    # Check the binary-program epigraphs by enumerating every indicator of a
    # small subproblem, including zero coefficients and empty optional/soft rows.
    for L in subsets(V):
        if not hit(L, H):
            continue
        q, j = Q[:2], J[:2]
        candidates = []
        for z in product((0, 1), repeat=len(q)):
            if any(a > len(e & L) for a, (e, _) in zip(z, q)):
                continue
            for y in product((0, 1), repeat=len(j)):
                if any(a < int(bool(e & L)) for a, (e, _) in zip(y, j)):
                    continue
                candidates.append(
                    sum(b * (1 - a) for a, (_, b) in zip(z, q))
                    + sum(g * a for a, (_, g) in zip(y, j))
                )
        assert min(candidates) == sum(b for e, b in q if not e & L) + sum(g for e, g in j if e & L)
        c["feasible fixed-lease linearization checks"] += 1
    # Exercise LP threshold rounding on arbitrary feasible fractional inputs.
    # The same inequality at an LP optimum gives the approximation guarantee.
    rank = max([1] + [len(e) for e in H] + [len(e) + 1 for e, _ in Q])
    x = {r: Fraction(rng.randrange(13), 12) for r in V}
    for e in H:
        if sum(x[r] for r in e) < 1:
            for r in e:
                x[r] = max(x[r], Fraction(1, len(e)))
    misses = [max(0, 1 - sum(x[r] for r in e)) for e, _ in Q]
    exposures = [max((x[r] for r in e), default=0) for e, _ in J]
    rounded = {r for r in V if x[r] >= Fraction(1, rank)}
    paid = (
        sum(w[r] for r in rounded)
        + sum(b for e, b in Q if not e & rounded)
        + sum(g for e, g in J if e & rounded)
    )
    rel = (
        sum(w[r] * x[r] for r in V)
        + sum(b * u for (_, b), u in zip(Q, misses))
        + sum(g * y for (_, g), y in zip(J, exposures))
    )
    assert hit(rounded, H) and paid <= rank * rel
    c["LP threshold certificates on fractional points"] += 1
    c["signed prize/penalty reduction optima"] += 1


def economics(rng, c):
    actions = [(Fraction(rng.randrange(7), 6), Fraction(rng.randrange(10), 2)) for _ in range(8)]
    actions.append((Fraction(0), Fraction(rng.randrange(6, 14))))
    points = {Fraction(0)}
    for (p, m), (q, n) in combinations(actions, 2):
        if p != q and (n - m) / (p - q) >= 0:
            points.add((n - m) / (p - q))
    ks = sorted(points)
    ks = sorted(points | {(a + b) / 2 for a, b in zip(ks, ks[1:])} | {ks[-1] + 1})
    prior = []
    for k in ks:
        best = min(m + p * k for p, m in actions)
        active = [(p, m) for p, m in actions if m + p * k == best]
        assert all(p <= q and m >= n for p, m in active for q, n in prior)
        prior = active
    assert all(p == 0 and m == min(n for q, n in actions if not q) for p, m in prior)
    c["economic lower envelopes"] += 1


def voi_example(rng, c):
    # k=2 and j=3 share a station. Partial k-positive and complete j-negative
    # reports arrive from different robots. Neither report alone orders both.
    h = rng.randint(3, 7)
    a = h + 2
    b = a + 2
    spec = [(2, 2, 1, []), (3, 3, 1, []), (0, 0, 7, [0]), (1, 0, 1, [1])]
    ins = toy(spec, [h, a + 2, 7, 1])
    pub = public_instance(ins)
    old = base_plan(ins)
    candidate = deepcopy(old)
    candidate[3]["priority"] += 3
    A = observe(ins, simulate(ins, until=a), 0)
    A["complete_history"] = False
    B = observe(ins, simulate(ins, until=a - 1), 1)

    def outcomes(obs):
        s, _, _ = st_bounds(pub, obs)
        active = cb.window_active_projected_tasks(pub, old, candidate, obs, a, b, starts=s)[
            "causal"
        ]
        return len(active), int(s[3] > a)

    sizes, pools = zip(*(outcomes(o) for o in ([], [A], [B], [A, B])))
    assert sizes[0] - sizes[2] < sizes[1] - sizes[3]
    assert pools[2] - pools[0] < pools[3] - pools[1]
    c["VoI complementarities in both objectives"] += 1
    return sizes, pools


def witnesses():
    # Positive observation alone does not place a forgotten earlier job after k.
    ins = toy([(0, 0, 1, []), (0, 1, 4, [0])], coords=[(0, 0), (2, 0)])
    truth = simulate(ins)
    sample = observe(ins, simulate(ins, until=4), 0)
    sample["complete_history"] = False
    sample["completed"] = []
    s, _, _ = st_bounds(public_instance(ins), [sample])
    assert truth["started"][0] == 0 and s[0] == 0
    # Hidden intermediary on the same robot. Only the k-positive partial
    # report is available; a predecessor bound already excludes reverse order.
    ins = toy([(0, 0, 2, []), (0, 1, 1, [0]), (0, 2, 1, [1])], coords=[(0, 0), (1, 0), (4, 0)])
    obs = observe(ins, simulate(ins, until=1), 0)
    obs["complete_history"] = False
    s, f, _ = st_bounds(public_instance(ins), [obs])
    assert f[0] == 2 and s[2] >= 6 and simulate(ins)["started"][2] == 7
    assert 1 + 1 + 1 < 10  # nonmetric travel 1,1 via intermediate of duration 1 versus direct 10
    # Two prerequisites on one robot fit separately but cannot both finish by b.
    ins = toy([(0, 0, 4, []), (0, 1, 4, []), (1, 2, 1, [0, 1])])
    s, _, _ = st_bounds(public_instance(ins), [])
    assert s[2] == 4 and simulate(ins)["started"][2] == 8
    assert s[2] <= 6 < 8
    assert (
        capacity_bounds(public_instance(ins), s, st_bounds(public_instance(ins), [])[1])[0][2] == 8
    )
    # A resource-isolated root must start at zero before activation, regardless of its duration.
    ins = toy([(0, 0, 1, [])])
    pub = public_instance(ins)
    old = base_plan(ins)
    cand = deepcopy(old)
    cand[0]["priority"] += 1
    assert cb.window_active_projected_tasks(pub, old, cand, [], 0, 2)["causal"] == {0}
    for d in (1, 2, 10):
        ins["actual_durations"] = [d]
        p = simulate(ins, until=0)
        assert (
            simulate(ins, resume=p, until=2, locks={"r0"})["events"]
            == simulate(ins, resume=p, until=2)["events"]
        )
    # Rejected urgent move leaves a contested robot on its old job.
    ins = toy([(0, 0, 10, []), (2, 2, 3, []), (1, 1, 4, [1])])
    # Robot 3 is an additional healthy member of the first role.
    ins["role_groups"] = [[0, 1, 2, 3], [4]]
    ins["nrobots"] = 5
    old = base_plan(ins)
    cand = deepcopy(old)
    cand[0]["team"] = [3]
    cand[2]["team"] = [0]
    p = simulate(ins, until=0)
    ok, state = partial(ins, p, cand, {"s1"}, 0, 1, 2, [{0}, {2}])
    assert ok == {2} and state["makespan"] == 14 and simulate(ins)["makespan"] == 10
    assert partition({0, 2}, old, cand, ins, True) == [{0, 2}]
    # A pending accepted job can start in (b,c) if its old participants are not held.
    ins = toy([(0, 0, 2, []), (1, 1, 1, [0])])
    p = simulate(ins, until=1)
    assert 1 in simulate(ins, until=3, resume=p)["started"]
    assert 1 not in simulate(ins, until=3, resume=p, locks={"r1"})["started"]
    # Independent private release gates give an exposure witness for each
    # target even when no single shared duration tape was specified.
    ins = toy([(2, 2, 1, []), (3, 3, 1, []), (0, 0, 1, [0]), (1, 1, 1, [1])])
    g = ghost_copy(ins)
    old = base_plan(ins)
    U = resources(ins, old, 2) | resources(ins, old, 3)
    for j in (2, 3):
        g["actual_durations"] = [8, 8, 1, 1]
        g["actual_durations"][j - 2] = 3
        p = simulate(g, until=2)
        lock_other = {"r" + str(g["tasks"][5 - j]["team"][-1])}
        assert j in simulate(g, until=3, resume=p, locks=lock_other)["started"]
        assert j not in simulate(g, until=3, resume=p, locks=U)["started"]
    # An unknown initial location does not impose depot travel before first service.
    ins = toy([(0, 1, 1, [])], coords=[(0, 0), (100, 0)])
    assert simulate(ins)["started"][0] == 0
    # Optional/soft singletons cannot force a resource. Hard-only dominance misses lost prize.
    assert brute({0}, [], [(frozenset({0}), 1)], [], {0: 3})[2] == ()
    assert brute({0}, [], [], [(frozenset({0}), 5)], {0: 0})[2] == ()
    # Empty hard families can still favor selection if the avoided prize is large.
    assert brute({0}, [], [(frozenset({0}), 5)], [], {0: 1})[2] == (0,)
    V = {0, 1}
    H = [frozenset(V)]
    Q = [(frozenset({0}), 4)]
    assert brute(V, H, Q, [], {0: 1, 1: 1})[2] == (0,)
    # Unhit optional edges can still commit (e.g. the precedence gate above).
    # Two independent fair bits determine which action costs zero under XOR.
    states = list(product((0, 1), repeat=2))

    def bayes_loss(observers):
        outcomes = defaultdict(list)
        for bits in states:
            outcomes[tuple(bits[i] for i in observers)].append(bits[0] ^ bits[1])
        return sum(min(tags.count(0), tags.count(1)) for tags in outcomes.values()) / len(states)

    assert [bayes_loss(peers) for peers in ((), (0,), (1,), (0, 1))] == [0.5, 0.5, 0.5, 0]
    # The conservatively safe pool need not describe the cheapest zero-risk action.
    assert (
        min(
            [(0, 7, "certified"), (0, 3, "outside"), (1, 0, "risky")],
            key=lambda x: x[1] + 100 * x[0],
        )[2]
        == "outside"
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cases", type=int, default=1024)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    if not __debug__ or args.cases < 1:
        raise SystemExit("Enable assertions and supply a positive case count.")
    rng = Random(args.seed)
    c = Counter()
    witnesses()
    for i in range(args.cases):
        execution_probes(i, rng, c, args.seed)
        exact_family_probes(i, rng, c)
        flowshop_gates(rng, c)
        optimization_probes(rng, c)
        economics(rng, c)
        voi_example(rng, c)
    print(f"PASS seed={args.seed} cases={args.cases}")
    for label in sorted(c):
        print(f"{label}: {c[label]}")


if __name__ == "__main__":
    main()
