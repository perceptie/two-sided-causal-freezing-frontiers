"""Exact two-sided signed-rank permutation test and paired percentile intervals."""
from collections import Counter
from fractions import Fraction
from functools import lru_cache
from itertools import groupby
from math import gcd
from statistics import mean, median
import numpy as np

SEED = 20261209
RESAMPLES = 10_000


def signed_rank(differences):
    """Count every sign assignment; equal absolute differences share average ranks."""
    nonzero=sorted((abs(x),x>0) for x in differences if x!=0)
    if not nonzero:
        return Fraction(1)
    rank=1
    weights=[]
    observed=0
    for _,group in groupby(nonzero,key=lambda pair:pair[0]):
        signs=[positive for _,positive in group]
        twice=2*rank+len(signs)-1
        weights.extend([twice]*len(signs))
        observed+=twice*sum(signs)
        rank+=len(signs)
    divisor=gcd(*weights)
    weights=[v//divisor for v in weights]
    lower=min(observed//divisor,sum(weights)-observed//divisor)
    # Each DP coefficient occupies n+1 bits. Shift/add implements the recurrence
    # C_new[s] = C[s] + C[s-r] simultaneously, with no carry between states.
    width=len(weights)+1
    mask=(1 << ((lower+1)*width))-1
    counts=1
    for weight in weights:
        counts=(counts+(counts << (weight*width))) & mask
    # In radix b, evaluating at 1 is reduction modulo b-1. Every tail sum is < b-1.
    tail=counts % ((1<<width)-1)
    return min(Fraction(1),Fraction(2*tail,1<<len(weights)))


@lru_cache(maxsize=10)
def indices(n):
    return np.random.default_rng(SEED).integers(0,n,size=(RESAMPLES,n),dtype=np.uint16)


@lru_cache(maxsize=256)
def paired(xs):
    p=signed_rank(xs)
    if min(xs)==max(xs):
        lower=upper=xs[0]
    else:
        samples=np.asarray(xs)[indices(len(xs))].mean(axis=1)
        lower,upper=map(float,np.percentile(samples,[2.5,97.5]))
    return dict(n=len(xs),nonzero=sum(x!=0 for x in xs),zero=sum(x==0 for x in xs),
                mean_difference=mean(xs),median_difference=median(xs),ci95_low=lower,ci95_high=upper,
                wilcoxon_p=float(p),p_exact=str(p),less=sum(x<0 for x in xs),greater=sum(x>0 for x in xs))


def holm(rows,column):
    previous=Fraction(0)
    for i,r in enumerate(sorted(rows,key=lambda x:Fraction(x['p_exact']))):
        previous=max(previous,min(Fraction(1),(len(rows)-i)*Fraction(r['p_exact'])))
        r[column]=float(previous)
        r[column+'_size']=len(rows)
