"""Finite checks for the optional-row example in the proof of the width bound."""
import argparse
from fractions import Fraction
from itertools import combinations
from pathlib import Path
import sys


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    root=p.parse_args().root
    sys.path.insert(0,str(root/"code"))
    from fapr.pd_split import solve_pd_split,verify_dual_certificate
    for r in range(1,9):
        xs={"x"+str(i) for i in range(r)}
        for delta in (Fraction(1,2),Fraction(1,128),Fraction(1,4096)):
            w={**dict.fromkeys(xs,0),"y":0,"z":delta,"d":1}
            rows=[xs|{"d"},{"y","z"}]
            charges={("pair",x):({x,"y"},1) for x in sorted(xs)}
            charges.update({("private",x):({x},1) for x in sorted(xs)})
            if r==1:
                del w["z"]
                rows[1]={"y"}
                charges[("private","x0")]=({"x0"},delta)
            L,F,lb,_,cert=solve_pd_split(rows,w,alpha=1,collateral=charges,return_certificate=True)
            dual=verify_dual_certificate(rows,w,cert,alpha=1,collateral=charges)
            def price(Q):
                return sum(w[x] for x in Q)+sum(c for E,c in charges.values() if E.intersection(Q))
            opt=min(price(Q) for n in range(len(w)+1) for Q in combinations(w,n)
                    if all(row.intersection(Q) for row in rows))
            assert (L,F,lb,dual,opt)==({"d","y"},r+1,1,1,1+delta)
    print("24 augmented instances: primal, dual and exhaustive optimum verified.")


if __name__=="__main__":
    main()
