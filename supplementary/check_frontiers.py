#!/usr/bin/env python3
"""Exact independent check of the 175 fixed covers under both objectives.

Only Python's standard library is needed. The routine imports no solver,
generator or simulator. Decimal renderings of stored floating-point inputs
are decoded as binary floats before conversion to exact fractions, as in
the experiment. A LEX dual bound applies to its primary cost only.
"""
from collections import Counter, defaultdict
from fractions import Fraction as Q
from functools import lru_cache
import argparse
import csv
import hashlib
import json
from math import isclose
from pathlib import Path

HERE = Path(__file__).resolve().parent
METHODS = {"raw_cbc_lex", "raw_cbc_primary", "reduced_milp", "reduced_br", "marginal_greedy",
           "pd_split_scalar", "pd_split_cert"}


def check_prices(edges, weight, jobs, alpha, certificate):
    prices = [Q(v) for v in certificate["theta"]]
    assert len(prices) == len(edges) and all(t >= 0 for t in prices)
    balances = dict(weight)
    for j, splits in certificate["mu"].items():
        support, value = jobs[j]
        remaining = alpha * value
        for r, amount in splits.items():
            v = Q(amount)
            assert v >= 0 and r in support
            balances[r] += v
            remaining -= v
        assert remaining >= 0, ("overallocated", j)
    for e, price in zip(edges, prices):
        for r in e:
            balances[r] -= price
    assert all(b >= 0 for b in balances.values())
    lb = sum(prices, Q(0))
    assert lb == Q(certificate["verified_lb"])
    return lb


def minimum(edges, weight, jobs, factor):
    """Choose one resource from a remaining row and remove every row it hits.

    A charge need only be remembered if a remaining row can still touch it.
    Adding a resource outside all rows cannot decrease either objective.
    """
    vertices = set().union(*edges)
    relevant = [(e, factor*v) for e, v in jobs.values() if e & vertices and v]
    # All binary-rational denominators are powers of two.
    scale = max([1]+[w.denominator for w in weight.values()]+[v.denominator for _,v in relevant])
    def integer(q):
        v = q * scale
        assert v.denominator == 1
        return int(v)
    base = {r:integer(weight[r]) for r in vertices}
    shared = [integer(v) for _,v in relevant]
    touches = {r:sum(1<<j for j,(e,_) in enumerate(relevant) if r in e) for r in vertices}
    hits = {r:sum(1<<i for i,e in enumerate(edges) if r in e) for r in vertices}
    rows = [tuple(sorted(e)) for e in edges]

    @lru_cache(None)
    def active(mask):
        value = 0
        for r in vertices:
            if hits[r] & mask:
                value |= touches[r]
        return value

    @lru_cache(None)
    def charge(bits):
        cost = 0
        while bits:
            low = bits & -bits
            cost += shared[low.bit_length()-1]
            bits ^= low
        return cost

    @lru_cache(None)
    def search(mask, paid):
        if not mask:
            return 0, 0
        row = min((e for i,e in enumerate(rows) if (1<<i) & mask),key=len)
        pairs = []
        for r in row:
            remaining = mask & ~hits[r]
            x,y = search(remaining, (paid | touches[r]) & active(remaining))
            pairs.append((x+base[r], y+charge(touches[r] & ~paid)))
        return min(pairs,key=(lambda p:p) if factor==1 else (lambda p:(sum(p),p[0])))

    a,b = search((1<<len(edges))-1,0)
    search.cache_clear()
    return Q(a,scale), Q(b,scale)


def audit(data):
    problems = json.loads((HERE / "frontier_certificates.json").read_text())
    reference = defaultdict(dict)
    with (data / "mission_rows.csv").open(encoding="utf-8",newline="") as stream:
        for row in csv.DictReader(stream):
            if row["stage"] != "solver":
                continue
            key = row["mission"], row["alpha"]
            assert row["method"] not in reference[key]
            reference[key][row["method"]] = row
    assert len(problems)==175 and set(reference)=={(m,o) for m in problems for o in ("lex","0.1")}
    greedy = Counter()
    ratios = []
    lex_ties = 0
    exact_return = Counter()
    for m,p in problems.items():
        f = p["frontier"]
        # The original hash used integer task identifiers for charge keys.
        normalized = dict(f,collateral={int(k):v for k,v in f["collateral"].items()})
        wire = json.dumps(normalized, sort_keys=True, separators=(",",":"),allow_nan=False).encode()
        assert hashlib.sha256(wire).hexdigest()==p["frontier_sha256"]
        edges = [set(e) for e in f["edges"]]
        weight = {r:Q(w) for r,w in f["weights"].items()}
        jobs = {j:(set(e),Q(v)) for j,(e,v) in f["collateral"].items()}
        assert all(e and e<=weight.keys() for e in edges)
        assert all(w>=0 for w in weight.values()) and all(v>=0 for e,v in jobs.values())
        rank = max(map(len,edges),default=1)

        def costs(lease):
            return (sum((weight[r] for r in lease),Q(0)),
                    sum((v for e,v in jobs.values() if e & lease),Q(0)))
        assert set(p["certificates"])=={"lex","0.1"}
        for mode,proof in p["certificates"].items():
            solver = reference[m,mode]
            assert set(solver)==METHODS
            alpha = Q(0) if mode=="lex" else Q(float(mode))
            lb = check_prices(edges,weight,jobs,alpha,proof)
            lock_cost, secondary = minimum(edges,weight,jobs,alpha or Q(1))
            opt = lock_cost if mode=="lex" else lock_cost+secondary
            actual = {}
            for name,r in solver.items():
                for k in ("candidate_hash","frontier_sha256","instance_hash"):
                    assert r[k]==p[k]
                assert int(r["rank"])==rank and len(edges)==int(r["hard_edges"])
                assert len(jobs)==int(r["soft_edges"])
                lease = set(json.loads(r["locks"]))
                assert lease<=weight.keys() and all(e & lease for e in edges)
                w,d = costs(lease)
                actual[name] = w + alpha*d
                assert actual[name]>=opt
                # Only the printed floating-point summaries use a tolerance.
                for k,v in (("dual_lb",lb),("opt",opt),("objective",actual[name]),("disruption",d)):
                    assert isclose(float(v),float(r[k]),rel_tol=1e-12,abs_tol=1e-12), (m,mode,name,k)
                if name in ("reduced_br","raw_cbc_lex","raw_cbc_primary","reduced_milp"):
                    exact_return[name] += actual[name]==opt
                if name=="reduced_br" and mode=="lex":
                    lex_ties += (w,d)==(opt,secondary)
            v = actual["pd_split_cert"]
            assert lb <= opt <= v <= rank*lb, (m,mode)
            if opt:
                ratios.append(v/opt)
            if mode!="lex":
                g = actual["marginal_greedy"]
                greedy[(g>v)-(g<v)] += 1
    assert len(ratios)==348 and lex_ties==175
    assert len(exact_return)==4 and all(n==350 for n in exact_return.values())
    assert (greedy[-1],greedy[0],greedy[1]) == (19,153,3)
    print("Exact independent checks: 175 frontier hashes, 350 dual certificates and optima, 2,450 covers.")
    print("Positive optima:",len(ratios),"maximum certificate cost / optimum:",float(max(ratios)))
    print("Weighted greedy lower, tied, higher than certified PD:", greedy[-1],greedy[0],greedy[1])
    print("LEX branch-and-reduce matches both optimum components:",lex_ties)
    print("Primary optimum matches at the original binary coefficients:",dict(exact_return))


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data",type=Path,default=HERE if (HERE/"mission_rows.csv").exists() else HERE.parent/"data")
    audit(parser.parse_args().data)
