"""Exact and approximate positive-weight hitting sets with union-valued disruption."""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

from .causal_bounds import graph, precedence_minimal_changed, window_active_projected_tasks
from .simulator import resources

PARETO_ALPHAS = (.1, .5, 1., 2., 5., 20., math.inf)
LEX = "lex"


@lru_cache(None)
def cbc_available():
    try:
        import pulp
        return bool(pulp.PULP_CBC_CMD(msg=False).available())
    except (ImportError, OSError):
        return False


def choose_backend(backend):
    if backend not in ("auto", "milp", "br"):
        raise ValueError("unknown exact backend")
    if backend == "milp" and not cbc_available():
        raise RuntimeError("PuLP/CBC is unavailable")
    return ("milp" if cbc_available() else "br") if backend == "auto" else backend


def _edges(rows):
    return sorted(set(map(frozenset, rows)), key=lambda e: (len(e), tuple(sorted(e))))


def _data(edges, weights, collateral, alpha):
    edges = list(map(frozenset, edges))
    if any(not e for e in edges):
        raise ValueError("infeasible empty hyperedge")
    vertices = frozenset().union(*edges)
    if any(not math.isfinite(weights[r]) or weights[r] < 0 for r in vertices):
        raise ValueError("weights must be finite and nonnegative")
    if alpha != LEX and (math.isnan(alpha) or alpha < 0):
        raise ValueError("invalid alpha")
    jobs = {}
    for j,(e,g) in (collateral or {}).items():
        if not math.isfinite(g) or g < 0:
            raise ValueError("invalid disruption exposure")
        if g and vertices.intersection(e):
            jobs[j] = (frozenset(e) & vertices, g)
    return edges, jobs


@dataclass
class Solution:
    locks: frozenset
    cost: float
    disruption: float
    objective: float
    diagnostics: dict


def _key(selected, weights, jobs, alpha, total=math.fsum):
    w = total(weights[r] for r in selected)
    g = total(v for e,v in jobs.values() if not selected.isdisjoint(e))
    if alpha == LEX:
        objectives = w,g
    elif math.isinf(alpha):
        objectives = g,w
    else:
        objectives = w+alpha*g,w
    return *objectives, len(selected), tuple(sorted(selected))


def _result(selected, weights, jobs, alpha, diagnostics):
    selected = frozenset(selected)
    return Solution(selected, math.fsum(weights[r] for r in selected),
                    math.fsum(g for e,g in jobs.values() if e & selected),
                    _key(selected, weights, jobs, alpha)[0], diagnostics)


def kernelize(edges, weights, collateral=None, alpha=LEX):
    """Fix singletons, remove supersets and dominated vertices to a fixed point.

    Positive exposure links components even when no covering edge links them.
    Charges already paid by a forced vertex are constants in every completion.
    """
    tic = time.perf_counter()
    original, jobs = _data(edges, weights, collateral, alpha)
    if alpha == 0:
        jobs = {}
    edges = _edges(original)
    initial = frozenset().union(*edges)
    fixed = set()
    while edges:
        singles = {next(iter(e)) for e in edges if len(e)==1}
        if singles:
            fixed.update(singles)
            edges = [e for e in edges if e.isdisjoint(singles)]
            jobs = {j:(e,g) for j,(e,g) in jobs.items() if e.isdisjoint(singles)}
            continue
        minimal = []
        for e in edges:
            if not any(a <= e for a in minimal):
                minimal.append(e)
        edges = minimal
        vertices = sorted(frozenset().union(*edges))
        incidence = {r: {i for i,e in enumerate(edges) if r in e} for r in vertices}
        exposure = {r: {j for j,(e,_) in jobs.items() if r in e} for r in vertices}
        # Order true twins by ID to avoid deleting both representatives.
        drop = {r for r in vertices if any(weights[s] <= weights[r]
                and incidence[r] <= incidence[s] and exposure[s] <= exposure[r]
                and (weights[s] < weights[r] or incidence[r] < incidence[s]
                     or exposure[s] < exposure[r] or s < r) for s in vertices)}
        if not drop:
            break
        edges = _edges(e-drop for e in edges)
    vertices = frozenset().union(*edges)
    jobs = {j:(e & vertices,g) for j,(e,g) in jobs.items() if e & vertices}
    parent = {r:r for r in vertices}
    def root(r):
        while parent[r] != r:
            parent[r] = parent[parent[r]]
            r = parent[r]
        return r
    for e in edges + [e for e,_ in jobs.values()]:
        first = root(next(iter(e)))
        for r in e:
            parent[root(r)] = first
    groups = {}
    for r in sorted(vertices):
        groups.setdefault(root(r),set()).add(r)
    components = [(list(e for e in edges if e & group),
                   {j:(e,g) for j,(e,g) in jobs.items() if e & group}) for group in groups.values()]
    diagnostics = dict(input_vertices=len(initial), input_edges=len(original), output_vertices=len(vertices),
                       output_edges=len(edges), components=len(components), forced=len(fixed),
                       kernel_seconds=time.perf_counter()-tic)
    return fixed, components, diagnostics


def _delete(chosen, edges, weights):
    chosen = set(chosen)
    for r in sorted(chosen, key=lambda r:(-weights[r],r)):
        if all(e & (chosen-{r}) for e in edges):
            chosen.remove(r)
    return frozenset(chosen)


def _greedy(edges, weights, jobs, alpha):
    chosen = frozenset()
    remaining = list(edges)
    while remaining:
        def gain(r):
            count = sum(r in e for e in remaining)
            delta = sum(g for e,g in jobs.values() if r in e and e.isdisjoint(chosen))
            base = weights[r]/count
            if alpha==LEX:
                return base,delta/count,r
            if math.isinf(alpha):
                return delta/count,base,r
            return (weights[r]+alpha*delta)/count,base,r
        r = min(frozenset().union(*remaining), key=gain)
        chosen = chosen | {r}
        remaining = [e for e in remaining if r not in e]
    return _delete(chosen,edges,weights)


def _dual(edges, weights):
    residual = dict(weights)
    chosen = set()
    for e in _edges(edges):
        if not chosen & e:
            pivot = min(e,key=lambda r:(residual[r],r))
            delta = residual[pivot]
            for r in e:
                residual[r] -= delta
                if residual[r] == 0:
                    chosen.add(r)
    return _delete(chosen,edges,weights)


def solve_fast(edges, weights, collateral=None, alpha=LEX):
    tic = time.perf_counter()
    edges,jobs = _data(edges, weights, collateral, alpha)
    key = lambda s:_key(s,weights,jobs,alpha)
    best = min((_greedy(edges,weights,jobs,alpha), _dual(edges,weights)),key=key)
    if jobs and alpha!=0:
        vertices = frozenset().union(*edges)
        while True:
            previous = best
            for r in sorted(previous):
                partial = previous-{r}
                missed = [e for e in edges if e.isdisjoint(partial)]
                allowed = set.intersection(*(set(e) for e in missed)) if missed else vertices
                for s in sorted(allowed-previous):
                    trial = _delete(partial|{s},edges,weights)
                    if key(trial) < key(best):
                        best = trial
            if best == previous:
                break
    return _result(best,weights,jobs,alpha,dict(backend="fast",seconds=time.perf_counter()-tic))


def _integer_grid(values):
    """Express finite input numbers in their exact common unit, including binary floats."""
    ratios = [Fraction(value) for value in values]
    denominator = math.lcm(*(v.denominator for v in ratios))
    numerators = [v.numerator * (denominator // v.denominator) for v in ratios]
    divisor = math.gcd(*numerators) or 1
    coefficients = [n // divisor for n in numerators]
    # Keep a full unit of objective separation in CBC's numerical range.
    # A 1e-6 perturbation of each binary variable must cost less than half a unit.
    cbc_safe = divisor * 1_000_000 >= denominator and 2 * sum(coefficients) < 1_000_000
    return coefficients, cbc_safe


def _branch(edges, weights, jobs, alpha):
    """Branch with integer objectives and integer packing bounds."""
    edges = _edges(edges)
    best = _dual(edges,weights)
    best_key = _key(best,weights,jobs,alpha,sum)
    memo = {}
    def visit(remaining, selected, paid):
        nonlocal best, best_key
        key = _key(selected,weights,jobs,alpha,sum)
        if not remaining:
            if key < best_key:
                best, best_key = selected,key
            return
        state = (remaining,paid)
        if state in memo and memo[state] <= key:
            return
        memo[state] = key
        used = set()
        packing = []
        for i in remaining:
            edge = edges[i]
            if edge.isdisjoint(used):
                packing.append(min(weights[r] for r in edge))
                used.update(edge)
        lb = key[0] + (0 if alpha==math.inf else sum(packing))
        if lb > best_key[0]:
            return
        edge = edges[remaining[0]]
        for r in sorted(edge,key=lambda r:(weights[r],r)):
            visit(tuple(i for i in remaining if r not in edges[i]), selected|{r},
                  paid|{j for j,(e,_) in jobs.items() if r in e})
    visit(tuple(range(len(edges))),frozenset(),frozenset())
    return best


def _cbc(model):
    import pulp
    status = model.solve(pulp.PULP_CBC_CMD(msg=False, gapRel=0, gapAbs=0))
    if status != pulp.LpStatusOptimal:
        raise RuntimeError("CBC did not certify an optimum: "+pulp.LpStatus[status])


def _milp(edges, weights, jobs, alpha, canonical=False, *, primary_only=False):
    import pulp as lp
    vertices = sorted(frozenset().union(*edges))
    model = lp.LpProblem("frontier", lp.LpMinimize)
    x = {r:lp.LpVariable(f"x{i}",cat="Binary") for i,r in enumerate(vertices)}
    y = {j:lp.LpVariable(f"y{i}",cat="Binary") for i,j in enumerate(jobs)}
    for e in edges:
        model += lp.lpSum(x[r] for r in e) >= 1
    for j,(e,_) in jobs.items():
        for r in e:
            model += y[j] >= x[r]
    w = lp.lpSum(weights[r]*x[r] for r in vertices)
    g = lp.lpSum(gamma*y[j] for j,(_,gamma) in jobs.items())
    size = lp.lpSum(x.values())
    if canonical:
        first,second = w,size
    elif not jobs or alpha==LEX:
        first,second = w,g
    elif math.isinf(alpha):
        first,second = g,w
    else:
        first,second = w+alpha*g,None
    model.setObjective(first)
    _cbc(model)

    def incumbent():
        return frozenset(r for r in vertices if x[r].value()>.5)

    chosen = incumbent()
    if any(e.isdisjoint(chosen) for e in edges):
        return None
    if not primary_only and second is not None and (jobs or canonical):
        first_value = _key(chosen, weights, jobs, alpha, sum)[0]
        model += first <= first_value
        model.setObjective(second)
        _cbc(model)
        chosen = incumbent()
        if _key(chosen, weights, jobs, alpha, sum)[0] != first_value:
            return None
        if canonical:
            min_size = len(chosen)
            model += size == min_size
            for r in vertices:
                model.setObjective(-x[r])
                _cbc(model)
                model += x[r] == round(x[r].value())
            chosen = incumbent()
            if len(chosen) != min_size or _key(chosen, weights, jobs, alpha, sum)[0] != first_value:
                return None
    return None if any(e.isdisjoint(chosen) for e in edges) else chosen


def _exact_block(edges, weights, jobs, alpha, backend, *, canonical=False):
    """Keep each objective order exactly when converting its coefficients to integers."""
    vertices = sorted(frozenset().union(*edges))
    prices = [weights[r] for r in vertices]
    charges = [g for _,g in jobs.values()]
    if alpha == LEX or math.isinf(alpha):
        prices, price_safe = _integer_grid(prices)
        charges, charge_safe = _integer_grid(charges)
        cbc_safe = price_safe and charge_safe
    else:
        # A scalarized objective needs the same unit for prices and weighted charges.
        coefficients, cbc_safe = _integer_grid(prices + [Fraction(alpha)*Fraction(g) for g in charges])
        prices, charges = coefficients[:len(vertices)], coefficients[len(vertices):]
        alpha = 1
    weights = dict(zip(vertices, prices))
    jobs = {j:(jobs[j][0],charge) for j,charge in zip(jobs,charges)}
    if backend == "milp" and cbc_safe:
        try:
            chosen = _milp(edges, weights, jobs, alpha, canonical=canonical)
        except RuntimeError:
            # CBC did not certify the staged model. The original cover is feasible.
            chosen = None
        if chosen is not None:
            return chosen, False
    return _branch(edges,weights,jobs,alpha), backend=="milp"


def solve_exact(edges, weights, collateral=None, alpha=LEX, backend="auto", *, kernel=True):
    """Optimize the supplied coefficient values; br_fallbacks counts CBC blocks solved by B&R."""
    tic = time.perf_counter()
    edges,jobs = _data(edges,weights,collateral,alpha)
    backend = choose_backend(backend)
    if kernel:
        chosen, blocks, diag = kernelize(edges,weights,jobs,alpha)
    else:
        chosen,blocks,diag = set(), ([(edges,jobs if alpha!=0 else {})] if edges else []), {}
    fallbacks = 0
    for block,charges in blocks:
        selected, fallback = _exact_block(block, weights, charges, alpha, backend)
        chosen.update(selected)
        fallbacks += int(fallback)
    diag.update(backend=backend, br_fallbacks=fallbacks, residual_subproblems=len(blocks),
                seconds=time.perf_counter()-tic)
    return _result(chosen,weights,jobs,alpha,diag)


def pareto_sweep(edges, weights, collateral, backend="auto", alphas=PARETO_ALPHAS):
    return {a:solve_exact(edges,weights,collateral,a,backend) for a in alphas}


def canonical_cover(edges, weights, backend="auto"):
    """Minimize weight, cardinality, and sorted resource tuple, successively."""
    edges,jobs = _data(edges,weights,None,LEX)
    backend = choose_backend(backend)
    if not edges:
        return frozenset()
    return _exact_block(edges,weights,jobs,LEX,backend,canonical=True)[0]


def exposure(public, forecast, t_prot, t_prepare):
    """Nominal start proximity times task and downstream workload, discounted by slack."""
    order,succ = graph(public)
    downstream = {}
    end = max(forecast["finished"].values(),default=0)
    out = {}
    for i in reversed(order):
        downstream[i] = max((public["tasks"][j]["duration"]+downstream[j] for j in succ[i]),default=0.)
        s,f = forecast["started"][i],forecast["finished"][i]
        slack = max(0.,end-f-downstream[i])
        proximity = (.05 if s<t_prot-1e-9 else 1. if s<=t_prepare+1e-9 else .25/(1.+s-t_prepare))
        out[i] = proximity*(public["tasks"][i]["duration"]+downstream[i])/(1.+slack)
    return out


def frontier_problem(kind, public, old_plan, candidate, obs, t_prot, t_prepare, *, gamma=None,
                     weights=None, starts=None):
    sets = window_active_projected_tasks(public,old_plan,candidate,obs,t_prot,t_prepare,starts=starts)
    U,C = sets["universe"],sets["changed"]
    minimal = precedence_minimal_changed(public,C)
    req = {"direct": C, "prec_direct": minimal, "static_eq":sets["static"], "causal_eq":sets["causal"],
           "causal_eq_certified":sets["causal"] | minimal, "causal_direct":sets["causal"] & C}
    if kind == "da_direct":
        if gamma is None:
            raise ValueError("CDFP needs nominal public exposure")
        required = req["prec_direct"]
    else:
        required = req[kind]
    edge = lambda i:resources(public,old_plan,i) & U
    jobs = {j:(edge(j),gamma[j]) for j in sets["causal"]-C} if kind == "da_direct" else {}
    return dict(edges=[edge(i) for i in sorted(required)], weights={r:1. if weights is None else weights[r] for r in U},
                collateral=jobs)

