"""Local Wave 2 probes. Read-only Wave 1 generator/dispatcher; no output files.

Run with Python 3.12, SciPy/HiGHS and NumPy. The protected code is imported
with bytecode disabled. Each experiment has an independent fixed random stream.
"""

import argparse
import hashlib
import heapq
import json
import platform
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from fractions import Fraction
from functools import partial
from itertools import combinations, permutations, product
from math import inf
from random import Random
from statistics import mean, median
from time import perf_counter_ns
from unittest.mock import patch

sys.dont_write_bytecode = True
import numpy as np
import scipy
from scipy.optimize import linprog
from scipy.stats import binomtest

import theory_probe_audit as w


def energy(jobs):
    """Preemptive earliest-deadline schedule with deadlines T - exit_lag."""
    released = sorted(jobs, reverse=True)
    ready = []
    now = 0
    result = 0
    while released or ready:
        if not ready:
            now = max(now, released[-1][0])
        while released and released[-1][0] <= now:
            _, duration, tail = released.pop()
            heapq.heappush(ready, (-tail, duration))
        negative_tail, duration = heapq.heappop(ready)
        until_release = released[-1][0] - now if released else inf
        if duration <= until_release:
            now += duration
            result = max(result, now - negative_tail)
        else:
            now = released[-1][0]
            heapq.heappush(ready, (negative_tail, duration - until_release))
    return result


def closure(pub, obs):
    tasks = pub["tasks"]
    n = len(tasks)
    starts, finishes = w.cb.public_bounds(pub, obs)
    old = w.base_plan(pub)
    use = [w.resources(pub, old, j) for j in range(n)]
    lag = [[w.shared_lag(pub, i, j) for j in range(n)] for i in range(n)]
    upper = [inf] * n
    for view in obs:
        for kind in ("active", "completed"):
            for row in view[kind]:
                i = row["task"]
                time = row.get("start")
                if time is None:
                    time = (
                        view["sampled_at"] if kind == "active" else row["end"] - tasks[i]["d_min"]
                    )
                upper[i] = min(upper[i], time)
    arcs = {(p, j): 0 for j, task in enumerate(tasks) for p in task["preds"]}
    for iteration in range(n * n + 2):
        ps = [[] for _ in tasks]
        for i, j in arcs:
            ps[j].append(i)
        graph = [{"id": j, "preds": ps[j]} for j in range(n)]
        order, _ = w.cb.graph({"tasks": graph})
        past = [set() for _ in tasks]
        duration = [0] * n
        for j in order:
            for i in ps[j]:
                past[j].update(past[i], (i,))
                starts[j] = max(starts[j], finishes[i] + arcs[i, j])
            machines = defaultdict(list)
            for i in sorted(past[j]):
                for r in use[i]:
                    machines[r].append((starts[i], duration[i], lag[i][j] or 0))
            for jobs in machines.values():
                starts[j] = max(starts[j], energy(jobs))
            duration[j] = tasks[j]["d_min"] * w.degradation_factor(
                tasks[j]["team"], starts[j], pub.get("fault_announcements", ())
            )
            finishes[j] = max(finishes[j], starts[j] + duration[j])
        add = {
            (i, j): lag[i][j]
            for i in range(n)
            for j in range(n)
            if i != j
            and lag[i][j] is not None
            and lag[i][j] > arcs.get((i, j), -1)
            and (i in past[j] or finishes[j] + lag[j][i] > upper[i])
        }
        if not add:
            return starts, finishes, iteration
        arcs.update(add)
    raise AssertionError("order closure did not terminate")


def tiny_replay(
    specs, durations, travel, a, b, veto, *, ranks=None, relax_robot=False, relax_station=False
):
    """Independent integer-clock replay for the Wave 1 five-task corpus only.

    Post-activation controls retain the entire original prefix including time a.
    Robot relaxation removes both robot occupancy and between-visit travel.
    """
    n = len(specs)
    starts = {}
    ends = {}
    last = {}
    events = []
    for t in range(b + 1):
        for i in range(n):
            if ends.get(i) == t:
                last[specs[i][0]] = (t, specs[i][1])
                events.append((t, "finish", i))
        order = ranks if t > a and ranks is not None else range(n)
        for i in order:
            if i in starts or (t > a and i in veto):
                continue
            r, station, _, ps = specs[i]
            if any(ends.get(p, inf) > t for p in ps):
                continue
            busy = [j for j in starts if ends[j] > t]
            if not (t > a and relax_station) and any(specs[j][1] == station for j in busy):
                continue
            if not (t > a and relax_robot):
                if any(specs[j][0] == r for j in busy):
                    continue
                if travel and r in last and last[r][0] + abs(station - last[r][1]) > t:
                    continue
            starts[i] = t
            ends[i] = t + durations[i]
            events.append((t, "start", i))
    return starts, events


def exact_case(i, rng, stats, digest):
    # Copy exactly the two random draws made in the Wave 1 exact-family probe.
    specs = [
        (
            rng.randrange(3),
            rng.randrange(3),
            1 + rng.randrange(2),
            [p for p in range(j) if rng.random() < 0.25],
        )
        for j in range(5)
    ]
    changed = rng.sample(range(5), 1 + i % 2)
    travel = bool(i % 2)
    a, b = i % 3, i % 3 + 1 + i % 4
    digest.update((json.dumps([i, specs, changed, travel, a, b]) + "\n").encode())
    ins = w.toy(specs, coords=[(0, 0), (1, 0), (2, 0)] if travel else None)
    pub = w.public_instance(ins)
    old = w.base_plan(ins)
    candidate = deepcopy(old)
    for j in changed:
        candidate[j]["priority"] += 10
    U = frozenset().union(*(w.resources(ins, old, j) for j in changed))
    edges = [U & w.resources(ins, old, j) for j in old]
    S = {j for j, edge in enumerate(edges) if edge}
    leases = list(w.subsets(U))
    equiv = set(leases)
    exposed = set()
    histories = defaultdict(list)
    for delta in product((0, 2), repeat=2):
        tape = [s[2] + (delta[j] if j < 2 else 0) for j, s in enumerate(specs)]
        _, ref = tiny_replay(specs, tape, travel, a, b, S)
        frozen = deepcopy(ins)
        frozen["actual_durations"] = tape
        prefix = w.simulate(frozen, until=a)
        for L in leases:
            veto = {j for j in S if edges[j] & L}
            _, trial = tiny_replay(specs, tape, travel, a, b, veto)
            control = w.simulate(frozen, resume=prefix, until=b, locks=L)["events"]
            assert trial == [(e["time"], e["kind"], e["task"]) for e in control]
            if trial != ref:
                equiv.discard(L)
            stats["world-lease traces"] += 1
        for j in S:
            st, _ = tiny_replay(specs, tape, travel, a, b, S - {j})
            histories[j].append((tape, st.get(j, inf)))
            if a < st.get(j, inf) <= b:
                exposed.add(j)
    dag, _ = w.cb.public_bounds(pub, [])
    st, ft, _ = w.st_bounds(pub, [])
    cap, _ = w.capacity_bounds(pub, st, ft)
    jps, _, _ = closure(pub, [])
    stages = {}
    for name, start in (("dag", dag), ("st", st), ("cap", cap), ("jps", jps)):
        stages[name] = w.cb.window_active_projected_tasks(
            pub, old, candidate, [], a, b, starts=start
        )["causal"]
    stages["exact"] = exposed
    # Additional attribution control available only with a public initial state:
    # every robot initially unused, fixed priorities, eager time-zero dispatch.
    occupied, started_zero = set(), set()
    for j in sorted(old, key=lambda j: (old[j]["priority"], j)):
        needed = w.resources(ins, old, j)
        if not specs[j][3] and occupied.isdisjoint(needed):
            started_zero.add(j)
            occupied.update(needed)
    assert exposed.isdisjoint(started_zero)
    prefix_control_rows = stages["jps"] - started_zero
    prefix_control = {L for L in leases if all(L & edges[j] for j in prefix_control_rows)}
    assert prefix_control <= equiv
    stats["JPS plus public time-zero gap cases"] += prefix_control != equiv
    stats["JPS plus public time-zero leases"] += len(prefix_control)
    previous = S
    previous_family = set()
    for name, rows in stages.items():
        family = {L for L in leases if all(L & edges[j] for j in rows)}
        assert rows <= previous and family <= equiv
        if previous_family:
            stats[name + " cases gaining leases vs previous"] += family != previous_family
        stats[name + " rows"] += len(rows)
        stats[name + " leases"] += len(family)
        stats[name + " gap cases"] += family != equiv
        if name == "exact":
            assert family == equiv
        previous = rows
        previous_family = family
        if name == "st":
            st_family = family
        if name == "jps":
            stats["JPS cases gaining leases vs ST"] += family != st_family
    for j in stages["jps"] - exposed:
        if any(edges[k] <= edges[j] for k in exposed):
            stats["family-redundant residual rows"] += 1
            continue
        flags = set()
        pending = [tape for tape, time in histories[j] if time > a]
        if not pending:
            reason = "all prefix root" if not specs[j][3] else "all prefix nonroot"
            stats["family-relevant public time-zero rows"] += j in started_zero
        else:
            mixed = len(pending) < len(histories[j])
            reason = "mixed prefix/late" if mixed else "always late"
            for name, veto, opts in (
                ("lift other vetoes", set(), {}),
                ("promote target", S - {j}, {"ranks": [j] + [k for k in old if k != j]}),
                ("relax robot", S - {j}, {"relax_robot": True}),
                ("relax station", S - {j}, {"relax_station": True}),
                ("relax both", S - {j}, {"relax_robot": True, "relax_station": True}),
            ):
                for tape in pending:
                    ss, _ = tiny_replay(specs, tape, travel, a, b, veto, **opts)
                    if a < ss.get(j, inf) <= b:
                        flags.add(name)
                        break
            for flag in flags:
                stats["diagnostic " + flag] += 1
            stats["diagnostic neither single but both"] += (
                "relax both" in flags and not flags.intersection(("relax robot", "relax station"))
            )
            stats["diagnostic no reversal"] += not flags
        stats["residual " + reason] += 1


def semantic_audit(n, seed):
    rng = Random(seed)
    counts, baseline = Counter(), Counter()
    digest = hashlib.sha256()
    original_st = w.st_bounds
    for i in range(n):
        # Wave 1 interleaved six probes on one PRNG. Run the unchanged neighbors
        # (not a reseeded approximation). Tap the first full-information ST call.
        snapshots = []

        def capture(pub, obs, snapshots=snapshots):
            if not snapshots:
                snapshots.append((pub, obs))
            return original_st(pub, obs)

        with patch.object(w, "st_bounds", capture):
            w.execution_probes(i, rng, baseline, seed)
        pub, obs = snapshots[0]
        st, ft, _ = original_st(pub, obs)
        cap, fc = w.capacity_bounds(pub, st, ft)
        s, f, rounds = closure(pub, obs)
        ins = w.sampled_instance(i, seed)
        truth = w.simulate(ins)
        at = max(view["sampled_at"] for view in obs)
        clock = w.phase_clock(at, i % 4)
        pre = w.simulate(ins, until=clock["protect"])
        old = w.base_plan(pub)
        all_resources = sorted(set().union(*(w.resources(pub, old, j) for j in old)))
        held = all_resources[i % 3 :: 3]
        val = w.simulate(ins, resume=pre, until=clock["prepare"], locks=held)
        switched = w.simulate(ins, resume=val)
        for j in range(len(s)):
            assert cap[j] <= s[j] + w.EPS and fc[j] <= f[j] + w.EPS
            assert s[j] <= truth["started"][j] + w.EPS and f[j] <= truth["finished"][j] + w.EPS
            assert (
                s[j] <= switched["started"][j] + w.EPS and f[j] <= switched["finished"][j] + w.EPS
            )
            counts["large JPS > cap"] += s[j] > cap[j] + w.EPS
            counts["large JPS > ST"] += s[j] > st[j] + w.EPS
        counts["largest JPS arc rounds"] = max(counts["largest JPS arc rounds"], rounds)
        exact_case(i, rng, counts, digest)
        w.flowshop_gates(rng, baseline)
        w.optimization_probes(rng, baseline)
        w.economics(rng, baseline)
        w.voi_example(rng, baseline)
    counts["large cap > ST"] = baseline["strict workload start improvements beyond ST"]
    counts["large tasks"] = baseline["paired task start/finish checks"]
    if (seed, n) == (w.SEED, 1024):
        assert (counts["st gap cases"], counts["world-lease traces"], counts["large cap > ST"]) == (
            609,
            31488,
            3365,
        )
    return {"corpus_sha256": digest.hexdigest(), **dict(sorted(counts.items()))}


def objective(L, weights, optional, soft):
    return (
        sum(weights[r] for r in L)
        + sum(b for e, b in optional if not e & L)
        + sum(g for e, g in soft if e & L)
    )


def extended_rows(weights, hard, optional):
    return [tuple(sorted(e)) for e in hard] + [
        tuple(sorted(e)) + (len(weights) + i,) for i, (e, _) in enumerate(optional)
    ]


def split_pd(weights, hard, optional, soft, check=True):
    """One shared budget per soft edge, one private budget per real/dummy vertex.

    Row growth is synchronous; a vertex draws on its first nonempty account.
    A budget event empties an account permanently. The cursor never rewinds.
    """
    n = len(weights)
    private = list(weights) + [b for _, b in optional]
    m = len(private)
    budget = list(map(Fraction, private + [g for _, g in soft]))
    accounts = [[r] for r in range(m)]
    for j, (edge, _) in enumerate(soft):
        for r in edge:
            accounts[r].append(m + j)
    cursor = [0] * m
    extended = extended_rows(weights, hard, optional)
    selected = set()
    dual = [Fraction(0)] * len(extended)
    mu = Counter()
    for i, edge in enumerate(extended):
        if any(r in selected for r in edge):
            continue
        while True:
            active = {}
            for r in edge:
                while cursor[r] < len(accounts[r]) and budget[accounts[r][cursor[r]]] == 0:
                    cursor[r] += 1
                if cursor[r] == len(accounts[r]):
                    selected.add(r)
                    break
                active[r] = accounts[r][cursor[r]]
            else:
                load = Counter(active.values())
                step = min(budget[p] / v for p, v in load.items())
                dual[i] += step
                for p, v in load.items():
                    budget[p] -= step * v
                if check:
                    for r, p in active.items():
                        if p >= m:
                            mu[p - m, r] += step
                continue
            break
    L = selected.intersection(range(n))
    if check:
        usage = Counter()
        for edge, lam in zip(extended, dual):
            assert selected.intersection(edge)
            for r in edge:
                usage[r] += lam
        allow = Counter()
        for j, (e, g) in enumerate(soft):
            assert sum(mu[j, r] for r in e) <= g
            for r in e:
                allow[r] += mu[j, r]
        assert all(usage[r] <= private[r] + allow[r] for r in range(m))
        rank = max([1] + [len(e) for e in extended])
        assert objective(L, weights, optional, soft) <= rank * sum(dual)
    return L, sum(dual)


def linear_pd(weights, hard, optional, soft):
    """Unconditional incidence-linear modular PD with full standalone charges."""
    remaining = list(weights) + [b for _, b in optional]
    for edge, g in soft:
        for r in edge:
            remaining[r] += g
    chosen = set()
    # Sets need no comparison sorting in this algorithm; tie break by vertex id.
    for edge in [tuple(e) for e in hard] + [
        (*e, len(weights) + i) for i, (e, _) in enumerate(optional)
    ]:
        if chosen.isdisjoint(edge):
            r = min(edge, key=lambda v: (remaining[v], v))
            amount = remaining[r]
            for v in edge:
                remaining[v] -= amount
            chosen.add(r)
    return chosen.intersection(range(len(weights)))


def greedy(weights, hard, optional, soft, marginal):
    rows = extended_rows(weights, hard, optional)
    cost = list(weights) + [b for _, b in optional]
    n = len(weights)
    selected = set()
    while rows:
        coverage = Counter(v for row in rows for v in row)

        def key(r, coverage=coverage):
            extra = sum(g for e, g in soft if r in e and not selected & e) if marginal else 0
            return (Fraction(cost[r] + extra, coverage[r]), r)

        pick = min(coverage, key=key)
        selected.add(pick)
        rows = [row for row in rows if pick not in row]
    return selected.intersection(range(n))


def lp_round(weights, hard, optional, soft):
    n = len(weights)
    extended = extended_rows(weights, hard, optional)
    h = max([1] + [len(e) for e in hard] + [len(e) for e, _ in optional])
    k = max([1] + [len(e) for e in extended])
    costs = list(weights) + [b for _, b in optional] + [g for _, g in soft]
    matrix, rhs = [], []
    for e in extended:
        row = np.zeros(len(costs))
        row[list(e)] = -1
        matrix.append(row)
        rhs.append(-1)
    for j, (edge, _) in enumerate(soft):
        for r in edge:
            row = np.zeros(len(costs))
            row[r] = 1
            row[n + len(optional) + j] = -1
            matrix.append(row)
            rhs.append(0)
    result = linprog(
        costs,
        A_ub=np.array(matrix) if matrix else None,
        b_ub=rhs if matrix else None,
        bounds=(0, 1),
        method="highs",
    )
    assert result.success
    x = result.x[:n]

    def select(t):
        return {i for i, v in enumerate(x) if v >= t - 1e-9}

    rounded = select(1 / k)
    # Every threshold interval with positive length has a right endpoint here.
    candidates = [select(t) for t in {1 / h, *(v for v in x if 1e-8 < v <= 1 / h)}]
    best = min(candidates, key=lambda L: objective(L, weights, optional, soft))
    assert objective(best, weights, optional, soft) <= h * result.fun + 1e-6
    return rounded, result.fun, best


def optimization_case(kind, rng, samples):
    n = rng.randint(3, 9)
    weights = [rng.randrange(7) for _ in range(n)]

    def edge(low, high):
        return frozenset(rng.sample(range(n), rng.randint(low, high)))

    hard = [edge(1, min(4, n)) for _ in range(rng.randint(1, 8))]
    optional = (
        [(edge(0, min(4, n)), rng.randint(1, 9)) for _ in range(rng.randint(1, 6))]
        if kind == "Layered"
        else []
    )
    soft = [(edge(1, n), rng.randint(1, 9)) for _ in range(rng.randint(1, 6))]
    opt = min(objective(L, weights, optional, soft) for L in w.subsets(range(n)) if w.hit(L, hard))

    def cost(L):
        assert w.hit(L, hard)
        return objective(L, weights, optional, soft)

    rounded, lower, best = lp_round(weights, hard, optional, soft)
    pd, dual = split_pd(weights, hard, optional, soft)
    linear = linear_pd(weights, hard, optional, soft)
    k = max(map(len, extended_rows(weights, hard, optional)))
    width = max(len(e) for e, _ in soft)
    assert dual <= opt and float(dual) <= lower + 1e-7 and lower <= opt + 1e-7
    assert cost(rounded) <= k * lower + 1e-7 and cost(linear) <= k * width * opt
    for name, L in (
        ("naive", greedy(weights, hard, optional, soft, False)),
        ("marginal", greedy(weights, hard, optional, soft, True)),
        ("threshold", rounded),
        ("split", pd),
        ("linear", linear),
        ("best threshold", best),
    ):
        val = cost(L)
        assert val >= opt and (opt or val == 0 or name in ("naive", "marginal"))
        samples[kind, name]["optimum"].append(val == opt)
        samples[kind, name]["excess"].append(val - opt)
        if opt:
            samples[kind, name]["ratio"].append(val / opt)
        else:
            samples[kind, name]["zero positive"].append(val > 0)
    samples[kind, "LP"]["gap"].append(opt / lower if lower > 1e-8 else 1)


def optimization(ncases, seed):
    rng = Random(seed)
    samples = defaultdict(lambda: defaultdict(list))
    for kind in ("CDFP", "Layered"):
        for _ in range(ncases):
            optimization_case(kind, rng, samples)
    output = {}
    for (kind, name), s in samples.items():
        if name == "LP":
            output[kind + " " + name] = {"max gap": max(s["gap"]), "mean gap": mean(s["gap"])}
        else:
            output[kind + " " + name] = {
                "optima": sum(s["optimum"]),
                "mean excess": mean(s["excess"]),
                "mean ratio": mean(s["ratio"]),
                "max ratio": max(s["ratio"]),
                "positive opt": len(s["ratio"]),
                "zero opt errors": sum(s["zero positive"]),
            }
    return output


def public_templates(pub, targets, peers, start_band, a):
    """Recover one public forecast witness per target on the disjoint motif generator.

    Real deployments can have alternative witnesses; their union needs deduplication.
    start_band is a model of a future positive report, never a certificate.
    """
    tasks = pub["tasks"]
    _, finishes = w.cb.public_bounds(pub, [])
    past = w.ancestors(tasks)
    result = {}
    for x, (_, complete) in peers.items():
        if complete:
            continue
        lo, hi = start_band[x]
        for k, job in enumerate(tasks):
            if x not in job["team"]:
                continue
            for j in targets:
                lag = w.shared_lag(pub, k, j)
                if j == k or lo + job["d_min"] + (lag or 0) <= a:
                    continue
                reverse_lag = w.shared_lag(pub, j, k)
                if k in past[j] or (reverse_lag is not None and finishes[j] + reverse_lag > hi):
                    witness = (x,)
                elif lag is not None:
                    possible = [
                        y
                        for y in tasks[j]["team"]
                        if y in peers
                        and peers[y][1]
                        and peers[y][0] + tasks[j]["d_min"] + reverse_lag > hi
                    ]
                    if not possible:
                        continue
                    assert len(possible) == 1
                    witness = (x, possible[0])
                else:
                    continue
                assert j not in result
                result[j] = witness
    return result


def query_case(case, rng):
    regime = ("complement-rich", "balanced", "singleton-only")[min(case % 5 // 2, 2)]
    a = 9
    specs, tape, peer_samples, targets = [], [], {}, set()

    def add(robot, station, floor, actual, ps=()):
        task = len(specs)
        specs.append((robot, station, floor, list(ps)))
        tape.append(actual)
        return task

    for block in range(4):
        anchor = 10 * block
        site = 20 * block
        is_pair = block < 2 and regime != "singleton-only"
        size = rng.randint(4, 8) if is_pair and regime == "complement-rich" else rng.randint(1, 4)
        if not is_pair and regime == "complement-rich":
            size = rng.randint(1, 2)
        q = add(anchor + 2, site + 2, 1, rng.randint(5, 6))
        k = add(anchor, site, 6, 6, [q])
        peer_samples[anchor] = (a, False)
        if is_pair:
            gate = add(anchor + 3, site + 3, 1, rng.randint(11, 14))
            peer_samples[anchor + 1] = (a - 1, True)
        for _ in range(size):
            j = (
                add(anchor + 1, site, 1, 1, [gate])
                if is_pair
                else add(anchor + 4, site + 4, 1, 1, [k])
            )
            targets.add(j)
    ins = w.toy(specs, tape)
    pub = w.public_instance(ins)
    peers = list(peer_samples)
    rng.shuffle(peers)
    probability = {r: rng.choice((0.55, 0.70, 0.85, 1.0)) for r in peers}
    band = {r: (5, 6) for r, (_, complete) in peer_samples.items() if not complete}
    templates = public_templates(pub, targets, peer_samples, band, a)
    assert templates.keys() == targets
    # The selection functions receive only public motifs and the receipt model.
    # Read a Bernoulli outcome only when evaluating a selected peer's reply.
    delivery = {r: rng.random() < probability[r] for r in peers}
    pairs = list(combinations(peers, 2))
    benefit = Counter(tuple(sorted(req)) for req in templates.values())
    single = {r: benefit[r,] * probability[r] for r in peers}

    def bonus(x, y):
        return benefit[tuple(sorted((x, y)))]

    pair = max(
        pairs,
        key=lambda p: (
            single[p[0]] + single[p[1]] + bonus(*p) * probability[p[0]] * probability[p[1]]
        ),
    )
    first = max(peers, key=single.get)
    second = max(
        (r for r in peers if r != first),
        key=lambda r: single[r] + bonus(first, r) * delivery[first] * probability[r],
    )

    truth = w.simulate(ins)
    prefix = {t: w.simulate(ins, until=t) for t in {a, a - 1}}
    sample = {}

    def actual(P):
        obs = []
        for r in P:
            if not delivery[r]:
                continue
            if r not in sample:
                time, complete = peer_samples[r]
                view = w.observe(ins, prefix[time], r)
                view["complete_history"] = complete
                sample[r] = view
            obs.append(sample[r])
        starts, _, _ = w.st_bounds(pub, obs)
        safe = {j for j, s in enumerate(starts) if s > a and j not in w.cb.obs_started(obs)}
        assert all(truth["started"][j] > a for j in safe)
        assert safe <= targets
        assert len(safe) == sum(
            all(r in P and delivery[r] for r in req) for req in templates.values()
        )
        return len(safe)

    assert actual(()) == 0
    return regime, (actual(pair), actual((first, second)))


def query_audit(ncases, seed):
    rng = Random(seed)
    groups = defaultdict(list)
    for case in range(ncases):
        regime, result = query_case(case, rng)
        groups[regime].append(result)
    all_rows = [v for values in groups.values() for v in values]
    output = {}
    for name, rows in {**groups, "all": all_rows}.items():
        d = np.array([x - y for x, y in rows])
        win, loss = int(sum(d > 0)), int(sum(d < 0))
        output[name] = {
            "n": len(rows),
            "pair": sum(v[0] for v in rows),
            "myopic": sum(v[1] for v in rows),
            "W/T/L": [win, len(rows) - win - loss, loss],
            "mean difference": float(d.mean()),
            "two-sided sign p": binomtest(win, win + loss).pvalue if win + loss else 1.0,
        }
    bootstrap = np.random.default_rng(seed + 1)
    totals = np.zeros(10000)
    for values in groups.values():
        d = np.array([x - y for x, y in values])
        totals += bootstrap.choice(d, (len(totals), len(d)), replace=True).sum(axis=1)
    output["all"]["stratified 95% CI"] = np.percentile(totals / len(all_rows), [2.5, 97.5]).tolist()
    return output


def timings():
    rng = Random(20261207)
    timings_by_method = defaultdict(list)
    for i in range(164):
        n = rng.randint(4, 9)

        def edge(lo, hi, n=n):
            return frozenset(rng.sample(range(n), rng.randint(lo, hi)))

        wts = [rng.randrange(7) for _ in range(n)]
        hard = [edge(1, 4) for _ in range(rng.randint(2, 7))]
        opt = [(edge(1, 4), rng.randint(1, 9)) for _ in range(3)] if i % 2 else []
        soft = [(edge(1, n), rng.randint(1, 9)) for _ in range(rng.randint(2, 6))]
        args = (wts, hard, opt, soft)
        methods = [
            ("naive", partial(greedy, *args, marginal=False)),
            ("marginal", partial(greedy, *args, marginal=True)),
            ("split", partial(split_pd, *args, check=False)),
            ("linear", partial(linear_pd, *args)),
            ("LP + two rounding rules", partial(lp_round, *args)),
        ]
        rng.shuffle(methods)
        for name, fn in methods:
            times = []
            for _ in range(3):
                begin = perf_counter_ns()
                fn()
                times.append((perf_counter_ns() - begin) / 1000)
            if i >= 4:
                timings_by_method[name].append(median(times))
    return {
        name: np.percentile(vals, [50, 95]).round(2).tolist()
        for name, vals in timings_by_method.items()
    }


def fixtures():
    rng = Random(99871)
    for _ in range(200):
        jobs = [
            (rng.randrange(7), rng.randint(1, 5), rng.randrange(6))
            for _ in range(rng.randint(1, 6))
        ]
        # Exact feasibility of EDF with common due time T and job-specific tails
        # equals all release/deadline interval workload inequalities.
        dual_bound = max(
            t + q + sum(d for r, d, h in jobs if r >= t and h >= q)
            for t in {r for r, _, _ in jobs}
            for q in {h for _, _, h in jobs}
            if any(r >= t and h >= q for r, _, h in jobs)
        )
        assert energy(jobs) == dual_bound
        zero = [(r, d, 0) for r, d, _ in jobs]

        def serial(order):
            t = 0
            for r, d, _ in order:
                t = max(t, r) + d
            return t

        assert energy(zero) == min(map(serial, permutations(zero)))
    ins = w.toy([(0, 0, 4, []), (0, 0, 4, []), (0, 1, 1, [0, 1])], coords=[(0, 0), (3, 0)])
    pub = w.public_instance(ins)
    s, f, _ = w.st_bounds(pub, [])
    assert (
        s[2],
        w.capacity_bounds(pub, s, f)[0][2],
        closure(pub, [])[0][2],
        w.simulate(ins)["started"][2],
    ) == (7, 8, 11, 11)
    # K_ST contains a previously unordered anchor alongside two DAG predecessors.
    ins = w.toy(
        [
            (3, 3, 1, []),
            (4, 4, 1, []),
            (0, 0, 4, [0]),
            (0, 1, 2, [1]),
            (0, 2, 2, [1]),
            (1, 0, 1, [3, 4]),
        ],
        tape=[3, 9, 4, 2, 2, 1],
    )
    pub = w.public_instance(ins)
    obs = w.observe(ins, w.simulate(ins, until=3), 0)
    obs["complete_history"] = False
    s, f, _ = w.st_bounds(pub, [obs])
    assert (s[5], w.capacity_bounds(pub, s, f)[0][5], closure(pub, [obs])[0][5]) == (7, 7, 9)
    assert w.simulate(ins)["started"][5] >= 9
    # Idle healthy replacement with a faster finish can harm a later critical job.
    ins = w.toy(
        [
            (0, 0, 1, []),
            (0, 1, 1, [0]),
            (1, 2, 10, [1]),
            (2, 3, 3, []),
            (1, 4, 1, [3]),
            (3, 5, 20, [4]),
        ]
    )
    ins["role_groups"] = [[0, 1, 2, 3, 4], [5]]
    ins["nrobots"] = 6
    ins["degradation_events"] = [{"trigger_task": 0, "robots": [0], "factor": 4}]
    new = w.base_plan(ins)
    new[1]["team"] = [4]
    assert (w.simulate(ins)["makespan"], w.simulate(ins, plan=new)["makespan"]) == (24, 33)
    # Two isolated serial chains. Each replacement robot is private to one row.
    chain_replays = 0
    for _ in range(32):
        coords = [(rng.randrange(7), 0) for _ in range(8)]
        ins = w.toy(
            [(j // 4, j, rng.randint(1, 4), [j - 1] if j % 4 else []) for j in range(8)],
            coords=coords,
        )
        ins["role_groups"] = [list(range(10)), [10]]
        ins["nrobots"] = 11
        ins["fault_announcements"] = [{"time": 0, "robots": [0, 1], "factor": 2}]
        edit = {0, 2, 5, 7}
        ends = {}
        for L in w.subsets(edit):
            cand = w.base_plan(ins)
            for j in L:
                cand[j]["team"] = [j + 2]
            ends[L] = w.simulate(ins, plan=cand)["finished"]
            for j in L:
                assert all(ends[L][i] <= ends[L - {j}][i] for i in ends[L])
            chain_replays += 1
    # Downset criterion for two blocks on every five-node ordered DAG.
    n = 5
    possible = list(combinations(range(n), 2))
    all_sets = list(w.subsets(range(n)))
    checked = 0
    for bits in range(1 << len(possible)):
        pred = [set() for _ in range(n)]
        for b, (i, j) in enumerate(possible):
            if bits & (1 << b):
                pred[j].add(i)
        down = w.ancestors([{"id": j, "preds": list(ps)} for j, ps in enumerate(pred)])
        ideals = [S for S in all_sets if all(down[j] <= S for j in S)]
        for donor in all_sets[1:]:
            for consumer in all_sets[1:]:
                if donor & consumer:
                    continue
                guaranteed = all(bool(consumer & S) or not donor & S for S in ideals)
                assert guaranteed == all(bool((down[d] | {d}) & consumer) for d in donor)
                checked += 1
    for k in range(2, 7):
        e = frozenset(range(k))
        assert lp_round([0] * k, [e], [], [(e, k)])[1] == 1
        assert min(objective(L, [0] * k, [], [(e, k)]) for L in w.subsets(e) if L & e) == k
    n, k = 5, 3
    hard = list(map(frozenset, combinations(range(n), k)))
    small = list(map(frozenset, combinations(range(n), k - 1)))
    soft = [(e, 1) for e in small]
    optional = [(e, Fraction(1, len(small))) for e in small]
    assert min(
        objective(L, [1] * n, optional, soft) for L in w.subsets(range(n)) if w.hit(L, hard)
    ) == Fraction(121, 10)
    assert abs(lp_round([1] * n, hard, optional, soft)[1] - 16 / 3) < 1e-8
    # Full-cost duplication: rank-two independent hard pairs, one shared soft fee.
    m = 9
    hard = [frozenset((i, m + i)) for i in range(m)]
    soft = [(frozenset(range(m)), 10)]
    weights = [0] * m + [9] * m
    assert objective(linear_pd(weights, hard, [], soft), weights, [], soft) == 9 * m
    pd, dual = split_pd(weights, hard, [], soft)
    assert objective(pd, weights, [], soft) <= 2 * 10 and dual <= 10
    return {
        "EDF/interval and permutation checks": 200,
        "DAG/ordered-block checks": checked,
        "finite exact LP gap ranks": [2, 3, 4, 5, 6],
        "healthy move makespans": [24, 33],
        "isolated chain replays": chain_replays,
        "positive three-term IP/LP": ["121/10", "16/3"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--part", choices=("all", "semantic", "opt", "query", "fixtures", "timing"), default="all"
    )
    parser.add_argument("--semantic-cases", type=int, default=1024)
    parser.add_argument("--opt-per-class", type=int, default=1000)
    parser.add_argument("--snapshots", type=int, default=500)
    args = parser.parse_args()
    if not __debug__ or min(args.semantic_cases, args.opt_per_class, args.snapshots) < 1:
        raise SystemExit("Assertions and positive sample sizes are required.")
    print(
        json.dumps(
            {
                "Python": platform.python_version(),
                "NumPy": np.__version__,
                "SciPy": scipy.__version__,
            }
        ),
        flush=True,
    )
    jobs = {
        "fixtures": fixtures,
        "semantic": lambda: semantic_audit(args.semantic_cases, 20261201),
        "opt": lambda: optimization(args.opt_per_class, 20261203),
        "query": lambda: query_audit(args.snapshots, 20261205),
        "timing": timings,
    }
    for name, run in jobs.items():
        if args.part in (name, "all"):
            print(json.dumps({name: run()}, ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
