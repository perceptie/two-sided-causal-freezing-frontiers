"""Stability over the full open positive orthant for nested hitting-set families.

For a fixed bad L, its worst weights decrease on L and increase outside L.
Separating an equivalent competitor reduces to an ordinary minimum cover at
these weights. For any competitor S the cut is W(L)-W(S) <= eps*|L xor S|.
Beyond the first zero coordinate an upward-closed competitor can include every
negative coordinate of the signed corner, giving exactly the clipped separator.
"""
from __future__ import annotations

import heapq
import itertools
import math
from fractions import Fraction
from .frontiers import choose_backend, solve_exact, _cbc


def _feasible(s, edges):
    return all(not s.isdisjoint(e) for e in edges)


def _cost(s,w):
    return math.fsum(w[r] for r in s)


def adversarial_weights(weights, witness, epsilon, *, strict=True):
    """Return the clipped corner, or a strictly positive point just inside it."""
    if epsilon<0:
        raise ValueError("negative perturbation")
    corner = {r:max(0.,v-epsilon) if r in witness else v+epsilon for r,v in weights.items()}
    if strict and epsilon:
        step = 2.**-45
        return {r:(1-step)*z+step*weights[r] for r,z in corner.items()}
    return corner


def _cover(edges,w,backend):
    return solve_exact(edges,w,backend=backend).locks


def _bad_model(direct, equivalent, vertices):
    import pulp as lp
    m = lp.LpProblem("nonequivalent_cover",lp.LpMinimize)
    x = {r:lp.LpVariable(f"x{i}",cat="Binary") for i,r in enumerate(vertices)}
    bad = [lp.LpVariable(f"miss{i}",cat="Binary") for i in range(len(equivalent))]
    for edge in direct:
        m += lp.lpSum(x[r] for r in edge) >= 1
    for e,b in zip(equivalent,bad):
        for r in e:
            m += x[r]+b <= 1
    m += lp.lpSum(bad) >= 1
    return m,x


def _bad_optimum(direct,equivalent,w,backend):
    # One disjunctive problem: the BR root branches on a missed edge. Empty
    # residual edges certify that the corresponding branch is infeasible.
    possible = [e for e in equivalent if not any(d <= e for d in direct)]
    if not possible:
        return None
    if backend=="milp":
        import pulp as lp
        m,x = _bad_model(direct,possible,w)
        m.setObjective(lp.lpSum(w[r]*v for r,v in x.items()))
        _cbc(m)
        return frozenset(r for r,v in x.items() if v.value()>.5)
    return min((_cover([d-e for d in direct],w,"br") for e in possible),
               key=lambda s:(_cost(s,w),tuple(sorted(s))))


def _piecewise(s,q,w):
    outside,inside = q-s,s-q
    gain = sum(w[r] for r in outside)-sum(w[r] for r in inside)
    if gain>=0:
        return Fraction(0)
    left = Fraction(0)
    for right in sorted({w[r] for r in inside}):
        slope = len(outside)+sum(w[r]>left for r in inside)
        next_gain = gain+slope*(right-left)
        if next_gain>=0:
            return left-gain/slope
        left,gain = right,next_gain
    return left-gain/len(outside)


def _enumerate(direct,equivalent,w,piecewise):
    if len(w)>14:
        raise ValueError("subset verifier is limited to 14 resources")
    vertices = sorted(w)
    eq, bad = [], []
    rational = {r:Fraction(str(v)) for r,v in w.items()}
    for k in range(len(w)+1):
        for subset in itertools.combinations(vertices,k):
            s = frozenset(subset)
            if _feasible(s,equivalent):
                eq.append((s,sum(rational[r] for r in s)))
            elif _feasible(s,direct):
                bad.append((s,sum(rational[r] for r in s)))
    minimal = []
    if piecewise:
        for q,_ in eq:
            if not any(a<=q for a in minimal):
                minimal.append(q)
    radius,witness = math.inf,None
    for s,c in bad:
        delta = (max(_piecewise(s,q,rational) for q in minimal) if piecewise
                 else max(Fraction(0),max((c-v)/len(s^q) for q,v in eq)))
        if delta < radius:
            radius,witness = delta,s
    return float(radius),witness,len(bad)


def _separator(equivalent,w,s,delta,backend):
    # Include every nonpositive signed coordinate. Upward closure preserves
    # feasibility and this choice minimizes signed cost as well as clipped cost.
    free = frozenset(r for r in s if w[r]<=delta)
    signed = {r:(v-delta if r in s else v+delta) for r,v in w.items() if r not in free}
    return free|_cover([e for e in equivalent if e.isdisjoint(free)],signed,backend)


def _threshold(s,equivalent,w,best):
    """Finite Dinkelbach separation. Stop early if a cut excludes the incumbent."""
    delta = 0.
    while True:
        if delta >= best:
            return delta
        q = _separator(equivalent,w,s,delta,"br")
        ratio = (_cost(s,w)-_cost(q,w))/len(s^q)
        if ratio <= delta + 1e-13*max(1,abs(delta)):
            return delta
        delta = ratio


def _kbest(direct,equivalent,w,bad):
    """Lawler best-first partition of the binary cube by its first differing bit."""
    vertices = tuple(sorted(w))
    heap = []
    sequence = itertools.count()
    def insert(fixed):
        yes = frozenset(vertices[i] for i,b in enumerate(fixed) if b)
        no = frozenset(vertices[:len(fixed)])-yes
        residual = [e-no for e in direct if not e & yes]
        if all(residual):
            s = yes | _cover(residual,w,"br")
            heapq.heappush(heap,(_cost(s,w),next(sequence),s,fixed))
    best, witness, count = _threshold(bad,equivalent,w,math.inf),bad,0
    min_eq = _cost(_cover(equivalent,w,"br"),w)
    insert(())
    while heap:
        c,_,s,fixed = heapq.heappop(heap)
        if c-min_eq >= best*len(w):
            break
        count += 1
        if not _feasible(s,equivalent):
            delta = _threshold(s,equivalent,w,best)
            if delta < best:
                best,witness = delta,s
        prefix = list(fixed)
        for r in vertices[len(fixed):]:
            bit = r in s
            insert(tuple(prefix+[not bit]))
            prefix.append(bit)
    return best,witness,count


def _cutting_plane(direct,equivalent,w):
    import pulp as lp
    m,x = _bad_model(direct,equivalent,w)
    # Every finite ratio is at most sum(w): the denominator is at least one
    # and the numerator at most W(L). This is only a product-linearization M.
    cap = math.fsum(w.values())
    eps = lp.LpVariable("epsilon",0,cap)
    z = {r:lp.LpVariable(f"product{i}",0,cap) for i,r in enumerate(w)}
    for r in w:
        m += z[r] <= eps
        m += z[r] <= cap*x[r]
        m += z[r] >= eps-cap*(1-x[r])
    m.setObjective(eps)
    def add(q):
        lhs = lp.lpSum(w[r]*x[r] for r in w)-_cost(q,w)
        dist = lp.lpSum([eps-z[r] if r in q else z[r] for r in w])
        m.addConstraint(lhs <= dist)
    q = _cover(equivalent,w,"milp")
    cuts = set()
    while q not in cuts:
        cuts.add(q)
        add(q)
        status = m.solve(lp.PULP_CBC_CMD(msg=False,gapRel=0,gapAbs=0))
        if status != lp.LpStatusOptimal:
            raise RuntimeError("uncertified stability master")
        s = frozenset(r for r in w if x[r].value()>.5)
        # Reconstruct an exact ratio for the integer incumbent; the CBC
        # solution text rounds continuous columns to roughly eight digits.
        lower = max(0.,max((_cost(s,w)-_cost(c,w))/len(s^c) for c in cuts))
        q = _separator(equivalent,w,s,lower,"milp")
        ratio = (_cost(s,w)-_cost(q,w))/len(s^q)
        if ratio <= lower+1e-12:
            return lower,s,len(cuts)
    raise ArithmeticError("stability separation stalled")


def stability_radius(direct, equivalent, weights, *, backend="auto", algorithm="oracle"):
    """Compute base premium, all-optima membership and the positive-orthant radius."""
    backend = choose_backend(backend)
    if algorithm not in ("oracle","enumerate","piecewise"):
        raise ValueError("unknown radius algorithm")
    w = dict(weights)
    if any(not math.isfinite(v) or v<=0 for v in w.values()):
        raise ValueError("strictly positive weights required")
    d,e = list(map(frozenset,direct)),list(map(frozenset,equivalent))
    if any(not edge or not edge<=set(w) for edge in d+e):
        raise ValueError("empty edge or unknown vertex")
    if not all(any(q<=p for q in e) for p in d):
        raise ValueError("stability theorem requires nested feasible families")
    od,oe = _cover(d,w,backend),_cover(e,w,backend)
    premium = _cost(oe,w)-_cost(od,w)
    bad = _bad_optimum(d,e,w,backend)
    rho_one = bad is None or _cost(bad,w)>_cost(od,w)
    if premium>0 or not rho_one:
        value,witness,count = 0.,bad,0
    elif bad is None:
        value,witness,count = math.inf,None,0
    elif algorithm!="oracle":
        value,witness,count = _enumerate(d,e,w,algorithm=="piecewise")
    elif backend=="milp":
        value,witness,count = _cutting_plane(d,e,w)
    else:
        value,witness,count = _kbest(d,e,w,bad)
    return dict(premium=premium,rho_one=rho_one,radius=value,witness=witness,eq_subset_direct=True,
                beyond_min_weight=math.isfinite(value) and value>min(w.values(),default=math.inf),
                iterations=count,backend=backend)


def candidate_stability(public, old_plan, candidate, obs, t_prot, t_prepare, weights,
                        family="causal_eq", direct_family=None, **options):
    from .frontiers import frontier_problem
    matching = {"static_eq":"direct","causal_eq":"causal_direct","causal_eq_certified":"prec_direct"}
    if family not in matching:
        raise ValueError("expected an equivalence frontier")
    args = public,old_plan,candidate,obs,t_prot,t_prepare
    d = frontier_problem(matching[family] if direct_family is None else direct_family,*args,weights=weights)
    e = frontier_problem(family,*args,weights=weights)
    return stability_radius(d["edges"],e["edges"],d["weights"],**options)



def _minimal_covers(edges):
    """Berge transversal expansion, pruning supersets after each edge."""
    family = [frozenset()]
    for edge in sorted(set(map(frozenset,edges)), key=lambda e:(len(e),tuple(sorted(e)))):
        hit = [q for q in family if not q.isdisjoint(edge)]
        candidates = {q | {r} for q in family if q.isdisjoint(edge) for r in edge}
        # Incomparable parents that both miss this edge remain incomparable
        # after extending each by one edge member. Only an old hit can dominate.
        family = hit + [q for q in candidates if not any(h <= q for h in hit)]
    return family


def compare_radius_formulas(direct, equivalent, weights):
    """Exact rational clipped, full-family, and minimal-members-only thresholds.

    An optimal outsider can be chosen minimal for the clipped objective.
    For each minimal equivalent Q the worst signed ratio over its supersets
    adds a cheapest prefix from L minus Q. Adding a vertex outside both only
    weakens any positive ratio. All arithmetic uses integer or rational prices.
    """
    d,e = list(map(frozenset,direct)),list(map(frozenset,equivalent))
    w={r:Fraction(str(v)) for r,v in weights.items()}
    if any(v<=0 for v in w.values()) or any(not h or not h <= w.keys() for h in d+e):
        raise ValueError('invalid edge or operational weights')
    if not all(any(q<=h for q in e) for h in d):
        raise ValueError('non-nested families')
    # Integer scaling keeps optimization decisions exact on decimal prices.
    scale=math.lcm(*(x.denominator for x in w.values()))
    prices={r:int(x*scale) for r,x in w.items()}
    cheapest=_cover(d,prices,'br')
    equivalent_best=_cover(e,prices,'br')
    bad=_bad_optimum(d,e,prices,'br')
    cost=lambda q:sum(w[r] for r in q)
    premium=cost(equivalent_best)-cost(cheapest)
    zero=Fraction(0)
    if bad is None:
        return math.inf,math.inf,math.inf,None,premium,'infinite'
    if cost(bad)==cost(cheapest):
        return zero,zero,zero,bad,premium,'positive_premium' if premium else 'boundary'
    outsiders=[q for q in _minimal_covers(d) if not _feasible(q,e)]
    members=_minimal_covers(e)
    root=full=naive=math.inf
    witness=None
    for L in sorted(outsiders,key=lambda q:(len(q),tuple(sorted(q)))):
        clipped=signed=restricted=zero
        for Q in members:
            clipped=max(clipped,_piecewise(L,Q,w))
            gap=cost(L)-cost(Q)
            distance=len(L^Q)
            restricted=max(restricted,gap/distance)
            signed=max(signed,gap/distance)
            for r in sorted(L-Q,key=w.__getitem__):
                gap-=w[r]
                distance-=1
                signed=max(signed,gap/distance)
        if clipped<root:
            root,witness=clipped,L
        full=min(full,signed)
        naive=min(naive,restricted)
    return root,full,naive,witness,premium,'positive_finite'
