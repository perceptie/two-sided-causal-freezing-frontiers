"""Reproduce the post hoc B checks in Section S4.2 from Online Resource 2.

Run python3 -I -B -S check_layered_margins.py > decisions.csv
The archived policy is used without time charges. Only the two pinned
layered policies are replayed. No run time is used as evidence.
"""

import argparse
import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core_bounds

if not __debug__:
    raise ValueError("Assertions must remain enabled")
policies = ("pinned_layered_task", "fapr_2s_layered")


def init(tree):
    sys.path[:0] = [str(tree / "code"), str(tree / "campaign")]


def run(item):
    s, name, row = item
    import episode
    from cohorts import instance
    from fapr.simulator import digest
    from fapr.spacetime import compute_spacetime_bounds
    from fapr.twosided import compute_twosided_bounds
    from fapr.causal_bounds import obs_started

    a, triggers = instance(s)
    assert a and digest(a) == row["instance_hash"]
    assert triggers == json.loads(row["designated_triggers"])
    margins = []
    prior = {}
    epoch = 0
    previous = {}
    select = episode.select

    def audit(v, obs, tid, now, lat, *args, **kwargs):
        nonlocal epoch, previous, prior
        for i in prior:
            assert previous[i] == (
                v["tasks"][i]["team"],
                v["tasks"][i]["station"],
                v["tasks"][i]["priority"],
            )
        previous = {i: (t["team"], t["station"], t["priority"]) for i, t in enumerate(v["tasks"])}
        ans = select(v, obs, tid, now, lat, *args, **kwargs)
        plan, lease, groups, safe, diag = ans
        edited = set(diag["selected_edits"])
        core = set(diag["selected_core"])
        if name == policies[0]:
            l = compute_spacetime_bounds(v, obs)[0]
        else:
            l = compute_twosided_bounds(v, obs, now + lat)["starts"]
        assert obs_started(obs).isdisjoint(edited)
        act = now + lat
        diff = {i: l[i] - act for i in edited}
        assert {i for i, d in diff.items() if d > 0} == core and core == safe & edited
        caps, checked = core_bounds.audit(v, obs, now, lat, core, lease, epoch, prior)
        if name == policies[1]:
            assert abs(epoch - core_bounds.above(v["wc_epoch"])) <= 2
        prior.update(caps)
        # All replayed transactions install something, as checked below.
        epoch = core_bounds.above(now) + (7 * lat + 1) * core_bounds.U
        margins.append(
            dict(
                **checked,
                mission=s["mission"],
                method=name,
                step=len(margins) + 1,
                trigger=tid,
                activation=act,
                core=len(core),
                edits=len(edited),
                tie=sum(d == 0 for d in diff.values()),
                near_pos=sum(0 < d <= 1e-8 for d in diff.values()),
                near_neg=sum(-1e-8 <= d < 0 for d in diff.values()),
                min_pos=min((d for d in diff.values() if d > 0), default=None),
                selected=digest(diag["selected_edits"]),
                core_ids=" ".join(map(str, sorted(core))),
            )
        )
        return ans

    with patch.object(episode, "select", audit):
        rep = episode.episode(a, triggers, s, name)
    assert rep["trace_hash"] == row["trace_hash"], (s["mission"], name, "trace")
    for k in (
        "makespan",
        "integral",
        "lock_count",
        "attempts",
        "accepted",
        "edited",
        "serviced",
        "core",
        "core_accepted",
        "partial",
        "failed",
        "pin_success",
        "pin_attempt",
    ):
        assert rep[k] == float(row[k]), (s["mission"], name, k, rep[k], row[k])
    assert all(t["accepted"] > 0 and t["core"] == t["core_accepted"] for t in rep["transactions"])
    return margins


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    data = here if (here / "mission_rows.csv").exists() else here.parent / "data"
    sys.path[:0] = [str(here), str(here.parent)]
    from verify_artifact import source_tree

    with (data / "mission_rows.csv").open(newline="") as f:
        rows = {
            (x["mission"], x["policy"]): x
            for x in csv.DictReader(f)
            if x["stage"] == "policies" and x["group"] == "B" and x["policy"] in policies
        }
    with source_tree() as (tree, _):
        init(tree)
        from cohorts import missions

        jobs = [(s, k, rows[s["mission"], k]) for s in missions() if s["group"] == "B" for k in policies]
        assert len(jobs) == len(rows) == 200
        with ProcessPoolExecutor(max_workers=args.workers, initializer=init, initargs=(tree,)) as pool:
            receipts = [t for x in pool.map(run, jobs) for t in x]
    writer = csv.DictWriter(sys.stdout, fieldnames=list(receipts[0]))
    writer.writeheader()
    writer.writerows(receipts)
    for k in policies:
        a = [m for m in receipts if m["method"] == k]
        assert len(a) == sum(int(r["serviced"]) for (i, p), r in rows.items() if p == k)
        stats = {j: sum(m[j] for m in a) for j in ["edits", "core", "tie", "near_pos", "near_neg"]}
        unique = {(m["mission"], i) for m in a for i in m["core_ids"].split()}
        smallest = min(m["min_pos"] for m in a if m["min_pos"] is not None)
        print(
            k,
            len(a),
            "decisions",
            stats,
            "smallest positive margin",
            smallest,
            "distinct protected mission/task pairs",
            len(unique),
            file=sys.stderr,
        )
        print(
            k,
            "integer audit: minimum slack in ticks before and after retaining common releases",
            *(min(m[j] for m in a if m[j] is not None) for j in ("slack", "linked_slack")),
            {
                j: sum(m[j] for m in a)
                for j in ("checked", "minima", "unresolved", "open_minima", "after_link")
            },
            file=sys.stderr,
        )
        for m in a:
            if m["unresolved"]:
                print(
                    "Unresolved on first pass",
                    m["mission"],
                    m["step"],
                    m["unresolved_ids"],
                    file=sys.stderr,
                )
        assert not any(m["after_link"] for m in a)
    print("The margin check does not certify intermediate arithmetic.", file=sys.stderr)


if __name__ == "__main__":
    main()
