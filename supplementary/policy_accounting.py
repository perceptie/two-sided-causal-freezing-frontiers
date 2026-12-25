"""Post hoc descriptive accounting from the released mission table, standard library only."""
import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean


def read(root):
    with (root / "mission_rows.csv").open(encoding="utf-8", newline="") as stream:
        cells = defaultdict(dict)
        for r in csv.DictReader(stream):
            if r["stage"] in ("policies", "baseline"):
                cell = cells[r["group"], r["method"]]
                assert r["mission"] not in cell
                cell[r["mission"]] = r
    return cells


def matched(cells, group, first, second):
    a,b = cells[group, first],cells[group, second]
    assert len(a)==len(b)==100 and a.keys()==b.keys()
    for m in sorted(a):
        assert all(a[m][field]==b[m][field] for field in
                   ("instance_hash","seed","topology","scale","designated_triggers"))
        yield a[m], b[m]


def summary(cells, group, policy):
    records = list(cells[group,policy].values())
    assert len(records)==100
    def avg(field):
        return mean(float(r[field]) for r in records)
    def total(field):
        return sum(int(r[field]) for r in records) if all(r[field] for r in records) else ""
    # All Study 2 holds last 4*3+1. Empty proposals carry no lease.
    for r in records:
        handoff = float(r["integral"]) - 13*int(r["lock_count"])
        assert handoff >= 0 and abs(handoff - 6*round(handoff/6)) < 1e-8
    return dict(group=group, policy=policy, makespan=round(avg("makespan"),6),
                leases=round(avg("lock_count"),4), hold=round(13*avg("lock_count"),4),
                handoff=round(avg("integral")-13*avg("lock_count"),4),
                integral=round(avg("integral"),4),
                **{k:total(k) for k in ("attempts","failed","partial","core","core_accepted","edited","accepted")})


def audit(cells):
    focal, st = "fapr_2s_layered","pinned_layered_task"
    for g in ("A","B"):
        for ref in ("fapr_safe","fapr_2s_safe",st):
            pairs = list(matched(cells,g,focal,ref))
            d = [float(a["makespan"])-float(b["makespan"]) for a,b in pairs]
            print(g, focal, ref, round(mean(d),5), "wins/ties/losses",
                  sum(v<0 for v in d), d.count(0), sum(v>0 for v in d), file=sys.stderr)
        faster = [(a,b) for a,b in matched(cells,g,focal,"fapr_2s_safe")
                  if float(a["makespan"]) < float(b["makespan"])]
        more = sum(float(a["integral"]) > float(b["integral"]) for a,b in faster)
        print(g,"faster and more reserved / faster than 2S-Safe",more,len(faster),file=sys.stderr)
        if g == "B":
            assert (more,len(faster)) == (46,75)
        pairs = list(matched(cells,g,focal,st))
        same = [(a,b) for a,b in pairs if a["trace_hash"] and a["trace_hash"]==b["trace_hash"]]
        assert all(float(a["makespan"])==float(b["makespan"]) for a,b in same)
        print(g,"equal recorded trace hashes",len(same),
              "ST/2S core counts",sum(int(b["core"]) for _,b in same),
              sum(int(a["core"]) for a,_ in same),file=sys.stderr)
    return [summary(cells,*key) for key in sorted(cells)]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path,default=Path(__file__).resolve().parents[1]/"data")
    args=parser.parse_args()
    rows=audit(read(args.data))
    writer=csv.DictWriter(sys.stdout,fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__=="__main__":
    main()
