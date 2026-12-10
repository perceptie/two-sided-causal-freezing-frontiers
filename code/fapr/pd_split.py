"""Shared-budget primal-dual cover for union-valued collateral charges.

Each uncovered hard edge raises a dual price y. Every vertex on that edge
pays the increase from its own weight or a collateral account incident to it.
One shared account has one budget across *all* its vertices.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from math import fsum, inf
from time import perf_counter_ns

from .frontiers import LEX, _data, _greedy, _key


@dataclass
class DualCertificate:
    """Prices follow the input hard-edge order. Splits map job -> vertex -> charge."""
    edge_prices: tuple
    splits: dict


def _problem(edges, weights, gamma, alpha, collateral):
    if collateral is not None and gamma is not None:
        raise ValueError("specify only one exposure mapping")
    return _data(edges, weights, gamma if gamma is not None else collateral, alpha)


def _job_budget(exposure, alpha):
    if alpha == LEX:
        return Fraction()
    if alpha == inf:
        return Fraction(exposure)
    return Fraction(alpha) * Fraction(exposure)


def verify_dual_certificate(edges, weights, certificate, gamma=None, alpha=LEX, *, collateral=None):
    """Return Σy as an exact Fraction, or raise ValueError on any dual violation.

    For each hard vertex r, Σ(y_e : r∈e) <= w_r + Σ_j split[j,r].
    Each job's nonnegative splits are confined to its incident vertices and
    sum to at most its price. LEX prices only primary lock cost. Infinite
    alpha prices only disruption. No primal solution or solver state is used.
    """
    hard, jobs = _problem(edges, weights, gamma, alpha, collateral)
    prices = tuple(map(Fraction, certificate.edge_prices))
    if len(prices) != len(hard) or any(y < 0 for y in prices):
        raise ValueError("invalid hard-edge prices")
    demand, extra = Counter(), Counter()
    for edge, price in zip(hard, prices):
        for r in edge:
            demand[r] += price
    for job, allocations in certificate.splits.items():
        if job not in jobs:
            raise ValueError("unknown shared account")
        edge, exposure = jobs[job]
        used = Fraction()
        for r, allocated in allocations.items():
            amount = Fraction(allocated)
            if r not in edge or amount < 0:
                raise ValueError("invalid shared-account split")
            extra[r] += amount
            used += amount
        if used > _job_budget(exposure, alpha):
            raise ValueError("shared-account budget exceeded")
    for r, load in demand.items():
        own = 0 if alpha == inf else Fraction(weights[r])
        if load > own + extra[r]:
            raise ValueError("vertex demand exceeds allocated budgets")
    return sum(prices, Fraction())


def _solve(edges, weights, gamma, alpha, collateral, hybrid, return_certificate):
    tic = perf_counter_ns()
    hard, jobs = _problem(edges, weights, gamma, alpha, collateral)
    incidence = defaultdict(list)
    for i, edge in enumerate(hard):
        for r in edge:
            incidence[r].append(i)
    accounts = {r: [i] for i, r in enumerate(incidence)}
    remaining = [Fraction(0 if alpha == inf else weights[r]) for r in incidence]
    account_jobs = {}
    incident_jobs = defaultdict(list)
    marginal = Counter()
    for j, (edge, exposure) in jobs.items():
        budget = _job_budget(exposure, alpha)
        account = len(remaining)
        if budget:
            if return_certificate:
                account_jobs[account] = j
            remaining.append(budget)
        for r in edge:
            incident_jobs[r].append(j)
            marginal[r] += exposure
            if budget:
                accounts[r].append(account)

    cursor = dict.fromkeys(incidence, 0)
    selected = {}
    touched = set()
    prices = [Fraction()] * len(hard)
    splits = defaultdict(Counter)

    def tie_key(r):
        if alpha == LEX:
            return weights[r], marginal[r], r
        if alpha == inf:
            return marginal[r], weights[r], r
        return weights[r] + alpha*marginal[r], weights[r], r

    for i, edge in enumerate(hard):
        if any(r in selected for r in edge):
            continue
        while True:
            payers = defaultdict(list)
            saturated = []
            for r in edge:
                index = cursor[r]
                while index < len(accounts[r]) and remaining[accounts[r][index]] == 0:
                    index += 1
                cursor[r] = index
                if index == len(accounts[r]):
                    saturated.append(r)
                else:
                    payers[accounts[r][index]].append(r)
            if saturated:
                chosen = min(saturated, key=tie_key)
                selected[chosen] = None
                for job in incident_jobs[chosen]:
                    if job not in touched:
                        touched.add(job)
                        members, exposure = jobs[job]
                        for r in members:
                            marginal[r] -= exposure
                break
            step = min(remaining[p] / len(rs) for p, rs in payers.items())
            prices[i] += step
            for account, rs in payers.items():
                remaining[account] -= step * len(rs)
                if account in account_jobs:
                    allocations = splits[account_jobs[account]]
                    for r in rs:
                        allocations[r] += step

    # Reverse deletion uses counts on incident hard edges, a single incidence scan.
    counts = [sum(r in selected for r in edge) for edge in hard]
    locks = set(selected)
    for r in reversed(selected):
        if all(counts[i] > 1 for i in incidence[r]):
            locks.remove(r)
            for i in incidence[r]:
                counts[i] -= 1
    locks = frozenset(locks)
    if hybrid:
        locks = min((locks, _greedy(hard, weights, jobs, alpha)),
                    key=lambda selected: _key(selected, weights, jobs, alpha))

    weight = fsum(weights[r] for r in locks)
    exposure = fsum(g for e, g in jobs.values() if not e.isdisjoint(locks))
    objective = weight if alpha == LEX else exposure if alpha == inf else weight + alpha * exposure
    lower = float(sum(prices, Fraction()))
    if return_certificate:
        certificate = DualCertificate(tuple(prices), dict(splits))
        return locks, objective, lower, (perf_counter_ns()-tic)/1000, certificate
    return locks, objective, lower, (perf_counter_ns()-tic)/1000


def solve_pd_split(edges, weights, gamma=None, alpha=LEX, *, collateral=None,
                   return_certificate=False):
    """Return (locks, objective, dual lower bound, microseconds), optionally followed by proof.

    For rank k, total hard/soft incidence I and B spent accounts the core takes
    O(I + kB) arithmetic operations. Account cursors move only forward. Hard
    edges follow input order. A selected vertex exhausted all its accounts,
    so each paid primal budget is covered by at most k copies of the dual
    increments. The k-approximation applies to the primary objective.
    A private omission vertex in a hard edge implements an additive prize.
    """
    return _solve(edges, weights, gamma, alpha, collateral, False, return_certificate)


def solve_fast_hybrid(edges, weights, gamma=None, alpha=LEX, *, collateral=None,
                      return_certificate=False):
    """Choose the better PD or marginal-greedy cover and retain the PD certificate."""
    return _solve(edges, weights, gamma, alpha, collateral, True, return_certificate)

