"""Post hoc enumeration on the frozen five-task corpus. No new random cases.

Run with python3 -I -B -S supplementary/compare_guarantees.py [--root PATH].
The small clocks are arbitrary hold windows, as in the original exact audit.
"""
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from itertools import product
from pathlib import Path
from random import Random


def cases(w, n, seed):
    # Match the original interleaved generator exactly, including unrelated draws.
    rng, scratch = Random(seed), Counter()
    for i in range(n):
        w.execution_probes(i, rng, scratch, seed)
        specs = [(rng.randrange(3), rng.randrange(3), 1 + rng.randrange(2),
                  [p for p in range(j) if rng.random() < .25]) for j in range(5)]
        yield [i, specs, rng.sample(range(5), 1+i%2), bool(i%2), i%3, i%3+1+i%4]
        w.flowshop_gates(rng, scratch)
        w.optimization_probes(rng, scratch)
        w.economics(rng, scratch)
        w.voi_example(rng, scratch)


def evaluate(w, bounds, index, specs, edited, travel, a, b):
    ins = w.toy(specs, coords=[(0, 0), (1, 0), (2, 0)] if travel else None)
    pub = w.public_instance(ins)
    old = w.base_plan(pub)
    rows = [w.resources(pub, old, i) for i in range(5)]
    universe = frozenset().union(*(rows[i] for i in edited))
    leases = set(w.subsets(universe))
    trace, install = leases.copy(), leases.copy()
    pending = True
    for delta in product((0, 2), repeat=2):
        ins["actual_durations"] = [s[2] + (delta[j] if j < 2 else 0) for j,s in enumerate(specs)]
        pre = w.simulate(ins, until=a)
        pending &= all(j not in pre["started"] for j in edited)
        ref = w.simulate(ins, resume=pre, until=b, locks=universe)["events"]
        for L in leases:
            trial = w.simulate(ins, resume=pre, until=b, locks=L)
            if trial["events"] != ref:
                trace.discard(L)
            if any(j in trial["started"] for j in edited):
                install.discard(L)
    stable = {L for L in install if all(Q in install for Q in leases if L <= Q)}
    failures = leases-install
    cuts = [universe-F for F in failures if not any(F < G for G in failures)]
    assert stable == {L for L in leases if w.hit(L, cuts)}
    assert bool(install) == pending and (not pending or trace <= stable)
    anc = [set() for _ in specs]
    for j, s in enumerate(specs):
        for p in s[3]:
            anc[j].update(anc[p] | {p})
    roots = [j for j in edited if not anc[j].intersection(edited)]
    eligible = bounds(pub, [], a)["starts"]
    certified = all(eligible[j] > a for j in roots)
    sufficient = {L for L in leases if certified and all(rows[j] & L for j in roots)}
    screened = {L for L in leases if certified and all(rows[j] & L for j in roots if eligible[j] <= b)}
    assert sufficient <= screened <= stable
    mt = min(map(len, trace))
    mi = min(map(len, install)) if pending else None
    # Unit costs on real resources, with undefined premiums outside the common domain.
    return dict(instance=index, edits=len(edited), activation=a, validation=b,
                leases=len(leases), pending=int(pending), certified=int(certified),
                trace=len(trace), install=len(install), stable=len(stable),
                core=len(sufficient), screened=len(screened),
                cheaper=int(pending and mi < mt),
                trace_min=mt, install_min=mi, premium=mt-mi if pending else None,
                nonmonotone=int(install != stable), extra=int(pending and trace != install))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--csv", type=Path, help="Create a new per-instance CSV")
    args = parser.parse_args()
    root = args.root.resolve()
    sys.path[:0] = [str(root/"code"), str(root/"campaign")]
    import theory_probe_audit as w
    from fapr.twosided import compute_twosided_bounds
    meta = json.loads((root/"data"/"semantics_exact.json").read_text())
    rows, digest = [], hashlib.sha256()
    for spec in cases(w, meta["instances"], meta["seed"]):
        digest.update((json.dumps(spec)+"\n").encode())
        rows.append(evaluate(w, compute_twosided_bounds, *spec))
    assert digest.hexdigest() == meta["corpus_sha256"], "wrong corpus"
    assert sum(row["trace"] for row in rows) == meta["counts"]["Exact"]["leases"]
    print("corpus", digest.hexdigest())
    for label in ("all", "pending", "certified"):
        sub = [r for r in rows if label == "all" or r[label]]
        print(label, len(sub), {k:sum(r[k] for r in sub) for k in list(rows[0])[4:]
                               if all(r[k] is not None for r in sub)})
    print("premium", sorted(Counter(r["premium"] for r in rows if r["pending"]).items()))
    if args.csv:
        with args.csv.open("x", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
