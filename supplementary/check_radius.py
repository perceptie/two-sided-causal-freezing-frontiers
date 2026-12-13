#!/usr/bin/env python3
"""Recompute the Study 5 clip-crossing radii and both restricted comparators.

Run python3 -I -B -S supplementary/check_radius.py [--root REPOSITORY].
The audit writes CSV to stdout and a short verification summary to stderr.
The default enumeration reuses only the public instance, frontier and price constructors.
With --replay, the original campaign method is also run on all 168 proposals.
"""

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

sys.dont_write_bytecode = True
MAX_RESOURCES = 20
popcount = getattr(int, "bit_count", lambda x: bin(x).count("1"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def classify(edges, bits):
    """Classify all masks as 0 (infeasible), 1 (minimal) or 2 (nonminimal)."""
    rows = sorted({sum(bits[r] for r in set(edge)) for edge in edges}, key=popcount)
    covers = bytearray(1 << len(bits))
    for mask in range(len(covers)):
        if all(mask & row for row in rows):
            # Every one-element deletion has already been classified.
            reducible = any(covers[mask ^ b] for b in bits.values() if mask & b)
            covers[mask] = 2 if reducible else 1
    return covers


def solve(weak, strong, weights):
    """Use integer cost units and return thresholds in the original price units."""
    require(0 < len(weights) <= MAX_RESOURCES, "resource limit exceeded")
    require(all(w > 0 for w in weights.values()), "nonpositive price")
    names = sorted(weights)
    bits = {name: 1 << i for i, name in enumerate(names)}
    scale = math.lcm(*(w.denominator for w in weights.values()))
    prices = {bits[k]: int(scale * weights[k]) for k in names}
    costs = [0]
    for price in prices.values():
        costs.extend([c + price for c in costs])

    direct, equivalent = classify(weak, bits), classify(strong, bits)
    members = sorted((m for m, flag in enumerate(equivalent) if flag == 1),
                     key=costs.__getitem__)
    require(members and all(direct[q] for q in members), "invalid nested families")
    outsiders = [m for m, flag in enumerate(direct) if flag == 1 and not equivalent[m]]
    require(outsiders, "no weak outsider")

    def unpack(mask):
        return tuple(r for r in names if bits[r] & mask)

    def threshold(lease, clipped, incumbent):
        # For fixed L, Q, solve sum_{L-Q}(w-e)_+ = sum_{Q-L}(w+e).
        # Without clipping the zero is gap / distance. With clipping,
        # remove exhausted terms in price order until that zero is valid.
        value = Fraction(0)
        for q in members:
            gap = costs[lease] - costs[q]
            if gap <= 0:  # remaining competitors are at least as expensive
                break
            distance = popcount(lease ^ q)
            if gap * incumbent.denominator >= distance * incumbent.numerator:
                return incumbent  # clipping can only raise this lower bound
            if clipped:
                for price in sorted(p for b, p in prices.items() if b & lease & ~q):
                    if price * distance >= gap:
                        break
                    gap -= price
                    distance -= 1
            if gap * value.denominator > distance * value.numerator:
                value = Fraction(gap, distance)
        return value

    # At clipped prices a strong superset cannot be cheaper. Enlarging L
    # can only lower the strong-minus-outsider gap at every radius. Thus
    # a minimal outsider suffices for the exact clipped objective.
    exact = double = Fraction(costs[-1] + 1)
    witness = None
    for lease in sorted(outsiders, key=lambda m: (popcount(m), unpack(m))):
        root = threshold(lease, True, exact)
        if root < exact:
            exact, witness = root, unpack(lease)
        double = min(double, threshold(lease, False, double))

    # For signed ratios restricted to minimal Q this monotonicity is lost.
    # Visit every remaining weak outsider, including all nonminimal ones.
    inner = double
    count = len(outsiders)
    for lease, flag in enumerate(direct):
        if flag == 2 and not equivalent[lease]:
            count += 1
            inner = min(inner, threshold(lease, False, inner))
    return exact / scale, double / scale, inner / scale, witness, count


def audit(root):
    sys.path[:0] = [str(root / "code"), str(root / "campaign")]
    from fapr import run_experiments as exp
    from fapr.simulator import digest, role_groups
    from radius import PAIRS, operational

    data = root / "data"
    exp.ARCHIVE = json.loads((data / "source_candidates.json").read_text(encoding="utf-8"))["cases"]
    specs = {s["key"]: s for s in exp.jobs(4, exp.ARCHIVE)}
    expected = {(key, a, b, p) for key in specs for a, b in PAIRS
                for p in ("unit", "heterogeneous")}
    selected = defaultdict(list)
    with (data / "stability_certificates.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = tuple(row[k] for k in ("mission", "direct", "equivalent", "prices"))
            require(key in expected, f"unexpected or duplicate row {key}")
            expected.remove(key)
            weights = {r: Fraction(v) for r, v in json.loads(row["weights"]).items()}
            # Equal families have infinite radius and an empty witness field.
            witness = json.loads(row["witness"]) if row["exact_root"] != "inf" else None
            crossing = (row["exact_root"] != "inf" and bool(witness)
                        and Fraction(row["exact_root"]) > min(weights[r] for r in witness))
            require(str(crossing) == row["clip_crossing"], f"crossing flag mismatch {key}")
            if crossing:
                require(row["prices"] == "heterogeneous", f"unexpected unit crossing {key}")
                selected[row["mission"]].append((row, weights))
    require(not expected and len(specs) == 168, "incomplete Study 5 grid")
    require(sum(map(len, selected.values())) == 31, "unexpected crossing count")

    results = []
    for mission, cases in sorted(selected.items()):
        bundle = exp.fixed_input(specs[mission])
        problems = exp.problem_data(bundle, 3)
        roles = role_groups(bundle[0])
        for row, weights in cases:
            a, b = row["direct"], row["equivalent"]
            label = f"{mission} {a}/{b}"
            require(digest(bundle[0]) == row["instance_hash"] and
                    digest(bundle[-1]) == row["candidate_hash"], f"input hash mismatch {label}")
            require(weights == {r: operational(r, roles) for r in problems[a]["weights"]},
                    f"price mismatch {label}")
            exact, double, inner, witness, count = solve(
                problems[a]["edges"], problems[b]["edges"], weights)
            require(exact == Fraction(row["exact_root"]) == Fraction(row["full_family_ratio"]),
                    f"exact radius mismatch {label}")
            require(list(witness) == json.loads(row["witness"]) and
                    exact > min(weights[r] for r in witness), f"witness mismatch {label}")
            require(double == Fraction(row["minimal_only_ratio"]) and
                    exact - double == Fraction(row["naive_error"]), f"double mismatch {label}")
            require(0 <= inner <= double <= exact, f"threshold ordering failed {label}")
            results.append((mission, a, b, len(weights), count, exact, double, inner,
                            exact - double, exact - inner))
    return results


def replay_grid(root):
    """Run the original 168 x 3 x 2 grid and compare every field, including the witnesses."""
    sys.path[:0]=[str(root/"code"),str(root/"campaign")]
    from fapr import run_experiments as exp
    from radius import radius
    from common import source_cases
    exp.ARCHIVE=source_cases()
    def key(r):
        return r["mission"],r["direct"],r["equivalent"],r["prices"]
    with (root/"data"/"stability_certificates.csv").open(newline="") as stream:
        expected={key(r):r for r in csv.DictReader(stream)}
    require(len(expected)==1008, "incomplete price grid")
    for proposal in exp.jobs(4,exp.ARCHIVE):
        for r in radius(proposal):
            archived=expected.pop(key(r))
            require(r.keys()==archived.keys(),"field mismatch")
            for field,value in r.items():
                if isinstance(value,(dict,list)):
                    match = value==json.loads(archived[field])
                elif value is None:
                    match = archived[field]==""
                else:
                    match = str(value)==archived[field]
                require(match,f"replay mismatch {key(r)} {field}: {value} vs {archived[field]}")
    require(not expected,"unmatched prices")
    print("Original pricing code reproduced all 1,008 certificate records.",file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="public repository root (default: parent of supplementary/)")
    parser.add_argument("--replay", action="store_true", help="also rerun the entire price grid")
    args = parser.parse_args()
    if args.replay:
        replay_grid(args.root.resolve())
    rows = audit(args.root.resolve())
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("mission", "weak", "strong", "resources", "outsiders", "exact",
                     "double_min", "inner_min", "double_error", "inner_error"))
    writer.writerows(rows)
    print(f"{len(rows)} crossings, {len({r[0] for r in rows})} missions, "
          f"{sum(r[4] for r in rows)} outsiders", file=sys.stderr)
    # Published S8 claims are checked only after all radii have been computed.
    for label, index, claimed in (
        ("double", -2, (14, Fraction(19, 35), Fraction(8399, 2100))),
        ("inner", -1, (17, Fraction(19, 20), Fraction(1777, 280))),
    ):
        errors = [r[index] for r in rows if r[index] > 0]
        observed = len(errors), max(errors, default=0), sum(errors)
        print(f"{label}: {observed[0]}/{len(rows)}, max={observed[1]}, total={observed[2]}",
              file=sys.stderr)
        require(observed == claimed, f"{label} summary differs from S8")


if __name__ == "__main__":
    main()
