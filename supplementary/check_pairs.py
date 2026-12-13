"""Recompute Study 2 paired statistics from mission rows, without importing the simulation.

The default checks all 1,088 rows of the primary comparison file and every
seed-block row in the larger Study 2 table. Add --intervals to reconstruct
the recorded percentile intervals using NumPy and enumerate a separate
sensitivity check within role counts for the pinned, layered comparison.
"""
import argparse
import csv
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
from itertools import groupby
from math import isclose
from pathlib import Path
from statistics import mean, median

HERE = Path(__file__).resolve().parent
MAIN = "fapr_2s_layered"
REFERENCES = ("fapr_safe", "fapr_risk", "old_edge", "no_lease", "fapr_2s_safe", "oracle_ref")
HIGHER = ("core", "core_accepted")


def same(actual, recorded, key):
    if not isclose(actual, float(recorded), rel_tol=1e-12, abs_tol=1e-11):
        raise ValueError((key, actual, recorded))


@lru_cache(maxsize=4096)
def signed(xs):
    """Two-sided exact random-sign probability using ordinary subset counts."""
    zs = sorted((abs(x),x>0) for x in xs if x)
    observed = start = 0
    ranks = []
    for _,block in groupby(zs, key=lambda x:x[0]):
        signs = [s for _,s in block]
        rank2 = 2*start+len(signs)+1
        ranks.extend([rank2]*len(signs))
        observed += rank2 * sum(signs)
        start += len(signs)
    if not ranks:
        return Fraction(1)
    # Symmetry lets us accumulate only the smaller tail. Zero differences
    # carry no rank and contribute no independent sign.
    bound = min(observed,sum(ranks)-observed)
    counts = [1]+[0]*bound
    reach = 0
    for rank in ranks:
        reach = min(reach+rank,bound)
        for k in range(reach,rank-1,-1):
            counts[k] += counts[k-rank]
    return min(Fraction(1),Fraction(2*sum(counts),2**len(ranks)))


def numbers(data, intervals):
    cells = defaultdict(dict)
    with (data/"mission_rows.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            if r["stage"] in {"baseline","policies","ev"}:
                cell = cells[r["group"],r["policy"]]
                assert r["mission"] not in cell
                cell[r["mission"]] = r
    assert len(cells)==102 and all(len(c)==100 for c in cells.values())

    @lru_cache(maxsize=2)
    def sample(n):
        import numpy as np
        return np.random.default_rng(20261209).integers(n,size=(10000,n),dtype=np.uint16)

    @lru_cache(maxsize=4096)
    def ci(xs):
        import numpy as np
        bootstrap = np.asarray(xs)[sample(len(xs))].mean(axis=1)
        return np.quantile(bootstrap,[.025,.975])

    @lru_cache(maxsize=512)
    def pairs(g,left,right):
        a,b = cells[g,left],cells[g,right]
        assert a.keys()==b.keys()
        seq = [(a[m],b[m]) for m in sorted(a)]
        for x,y in seq:
            assert all(x[k]==y[k] for k in ("seed","instance_hash","topology","scale","designated_triggers"))
        return seq

    def role_sensitivity():
        """Hold fixed the role-count composition in the pinned, layered comparison."""
        from itertools import product
        import numpy as np
        blocks=defaultdict(list)
        roles={}
        for x,y in pairs("B", MAIN, "pinned_layered_task"):
            # Join the common instance to a baseline row, which stores the role count.
            meta=cells["B","old_edge"][x["mission"]]
            assert meta["instance_hash"]==x["instance_hash"] and meta["seed"]==x["seed"]
            seed=int(meta["seed"])
            assert roles.setdefault(seed,int(meta["K"]))==int(meta["K"])
            blocks[seed].append([float(x[k])-float(y[k]) for k in ("makespan","core_accepted")])
        assert len(blocks)==10 and all(len(v)==10 for v in blocks.values())
        samples=np.zeros((1,2))
        for k,width in ((2,4),(3,3),(4,3)):
            vals=np.array([np.mean(blocks[s],axis=0) for s in sorted(blocks) if roles[s]==k])
            assert len(vals)==width
            ids=np.array(list(product(range(width),repeat=width)))
            sums=vals[ids].sum(axis=1)
            samples=(samples[:,None,:]+sums[None,:,:]).reshape(-1,2)
        assert len(samples)==186624
        samples/=len(blocks)
        raw=np.array([a for b in blocks.values() for a in b])
        assert np.allclose(samples.mean(axis=0),raw.mean(axis=0),rtol=1e-11,atol=1e-11)
        print("Post hoc sensitivity, fixed role counts, ordered samples:",len(samples))
        for i,name in enumerate(("makespan","protected edits")):
            print(name,"pooled",ci(tuple(mean(a[i] for a in blocks[s]) for s in sorted(blocks))),
                  "fixed composition",np.quantile(samples[:,i],[.025,.975]))

    def verify(r):
        g,left,right,metric,level = key = tuple(r[k] for k in ("group","method","reference","metric","level"))
        raw = []
        groups = defaultdict(list)
        for x,y in pairs(g,left,right):
            diff = float(x[metric])-float(y[metric])
            raw.append(diff)
            groups[int(x["seed"])].append(diff)
        assert len(groups)==10 and all(len(v)==10 for v in groups.values())
        xs = tuple(mean(groups[s]) for s in sorted(groups)) if level=="seed_block" else tuple(raw)
        assert int(r["n"])==len(xs)
        for field,stat in (("mean_difference",mean(xs)),("median_difference",median(xs))):
            same(stat,r[field],(key,field))
        fewer, equal, more = sum(x<0 for x in xs),xs.count(0),sum(x>0 for x in xs)
        w,l = (more,fewer) if metric in HIGHER else (fewer,more)
        assert [int(r[k]) for k in ["wins","ties","losses","nonzero"]]==[w,equal,l,w+l],key
        p=signed(xs)
        assert p==Fraction(r["p_exact"]), (key,p,r["p_exact"])
        assert float(p)==float(r["wilcoxon_p"])
        if intervals:
            lo,hi=ci(xs)
            same(lo,r["ci95_low"],(key,"lo"))
            same(hi,r["ci95_high"],(key,"hi"))
        return p

    def holm(group,field):
        running=Fraction(0)
        for i,(p,r) in enumerate(sorted(group,key=lambda pair:pair[0])):
            running = min(1,max(running,(len(group)-i)*p))
            assert int(r[field+"_size"])==len(group) and float(running)==float(r[field])

    primary=[]
    six=defaultdict(list)
    with (data/"primary_baseline_contrasts.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            assert r["study"]=="2"
            item = verify(r),r
            primary.append(item)
            if (r["method"]==MAIN and r["reference"] in REFERENCES and
                r["metric"]=="makespan" and r["level"]=="seed_block"):
                six[r["group"]].append(item)
    assert len(primary)==1088 and set(six)=={"A","B"}
    holm(primary,"holm_all_p")
    for family in six.values():
        assert {r["reference"] for _,r in family}==set(REFERENCES) and len(family)==6
        holm(family,"holm_primary_p")
    print("Study 2: 1,088 primary-file rows, Holm within each set of six and across the file verified.")
    count=0
    with (data/"paired_statistics.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            if r["study"]=="2" and r["level"]=="seed_block":
                verify(r)
                count+=1
    assert count==2841
    print("Study 2: all 2,841 seed-block rows of paired_statistics.csv verified, including components.")
    print("Percentile intervals:", "recomputed" if intervals else "not requested (add --intervals)")
    if intervals:
        role_sensitivity()


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertion checks")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--intervals",action="store_true")
    p.add_argument("--data",type=Path,default=HERE if (HERE/"mission_rows.csv").exists() else HERE.parent/"data")
    args=p.parse_args()
    numbers(args.data,args.intervals)
