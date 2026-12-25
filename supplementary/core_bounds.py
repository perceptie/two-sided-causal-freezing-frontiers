"""A conservative integer audit for the two B policy replays in S4.2.

This module is independent of the planner. It reads time-stamped reports,
assignments and public notices only. It does not read the service tape, inferred
starts or the execution after the decision. Reference unit: one million ticks.
"""

from collections import defaultdict
from graphlib import TopologicalSorter
from math import isqrt

U = 10**6


def below(x):
    n, d = x.as_integer_ratio()
    return max(0, n * U // d - 1)


def above(x):
    n, d = x.as_integer_ratio()
    return -(-n * U // d) + 1


def projection(jobs):
    val = 0
    for tail in {x[2] for x in jobs}:
        total = 0
        for release, service, q in sorted(jobs, reverse=True):
            if q >= tail:
                total += service
                val = max(val, release + total + tail)
    return val


def derive(v, obs, now, lat, epoch, prior, linked=False):
    tasks = v["tasks"]
    ids = range(len(tasks))
    assert all(t["id"] == i and type(t["d_min"]) is int for i, t in enumerate(tasks))
    assert not v.get("initial_robot_stations") and v["robot_speed"] == 1
    assert lat == 3
    a0, a1 = below(now) + 3 * U, above(now) + 3 * U
    origin = epoch
    assert type(origin) is int and 0 <= origin <= a0
    inf = 10**30
    row = [{"r" + str(i) for i in t["team"]} | {"s" + str(t["station"])} for t in tasks]
    points = v.get("station_coords", [])

    def location(j):
        s = tasks[j]["station"]
        return points[s] if not isinstance(points, dict) or s in points else points[str(s)]

    def lag(i, j):
        if not v["travel_enabled"]:
            return 0, 0
        dd = sum((int(a) - int(b)) ** 2 for a, b in zip(location(i), location(j)))
        assert all(int(k) == k for k in (*location(i), *location(j)))
        q = dd * U**2
        h = isqrt(q)
        return h, h + int(q != h * h)

    rival = [{i: lag(i, j) for i in ids if i != j and row[i] & row[j]} for j in ids]
    order = [(t["priority"], i) for i, t in enumerate(tasks)]
    dag = {j: set(t["preds"]) for j, t in enumerate(tasks)}
    start = [0] * len(tasks)
    finish = [0] * len(tasks)
    last = [inf] * len(tasks)
    done = [inf] * len(tasks)
    for i, x in prior.items():
        last[i] = x
    for s in obs:
        known = set()
        for key in ("completed", "active"):
            for r in s[key]:
                i = r["task"]
                assert s["robot"] in tasks[i]["team"]
                known.add(i)
                start[i] = max(start[i], below(r["start"]))
                last[i] = min(last[i], above(r["start"]))
                u = r["end"] if key == "completed" else s["sampled_at"]
                finish[i] = max(finish[i], below(u))
                if key == "completed":
                    done[i] = min(done[i], above(u))
        assert s.get("complete_history", s.get("history_complete", True))
        for i in ids:
            if s["robot"] in tasks[i]["team"] and i not in known:
                start[i] = max(start[i], below(s["sampled_at"]))
    changes = [[] for i in ids]
    for r in v.get("fault_announcements", ()):
        i = r["trigger_task"]
        t = r["time"]
        assert r["factor"] == 2.8
        last[i] = min(last[i], above(t) - tasks[i]["d_min"] * U)
        done[i] = min(done[i], above(t))
        finish[i] = max(finish[i], below(t))
        for j in ids:
            if set(r["robots"]) & set(tasks[j]["team"]):
                changes[j].append((i, above(t)))
    base = [t["d_min"] * U for t in tasks]
    length = base.copy()
    original_past = {}
    for j in TopologicalSorter(dag).static_order():
        original_past[j] = set(dag[j])
        for i in dag[j]:
            original_past[j].update(original_past[i])
    for step in range(len(tasks) ** 2 + 2):
        past = {}
        for j in TopologicalSorter(dag).static_order():
            anc = past[j] = set(dag[j])
            for i in dag[j]:
                anc.update(past[i])
                start[j] = max(start[j], finish[i] + rival[j].get(i, (0, 0))[0])
            workloads = defaultdict(list)
            for i in anc:
                piece = (start[i], length[i], rival[j].get(i, (0, 0))[0])
                for r in row[i]:
                    workloads[r].append(piece)
            for queue in workloads.values():
                start[j] = max(start[j], projection(queue))
            if any(i in anc or start[j] >= t for i, t in changes[j]):
                # Round the stored binary factor down. It is no greater than 14/5.
                n, d = (2.8).as_integer_ratio()
                length[j] = base[j] * n // d
            finish[j] = max(finish[j], start[j] + length[j])
            assert start[j] <= last[j] and finish[j] <= done[j], (
                j,
                start[j],
                last[j],
                finish[j],
                done[j],
            )
        # Without a service ceiling, only observations or notices give a finite
        # upper completion time. New upper starts do not enter this inner test.
        for j in ids:
            t = max([origin] + [done[i] for i in tasks[j]["preds"]])
            while t <= a0 and t < last[j]:
                rivals = [
                    done[k] + q[1]
                    for k, q in rival[j].items()
                    if j not in past[k]
                    and start[k] <= t
                    and not (start[k] == t and order[j] < order[k] and (t > origin or origin == 0))
                ]
                nxt = max([t] + rivals)
                if nxt == t:
                    last[j] = t
                    break
                t = nxt
        # Optional second check at a reported release h. The common time
        # is f_h itself, not two independent endpoints of its enclosure.
        # Restrict to zero travel, no opening gates and strict t > epoch.
        if linked and not v["travel_enabled"]:
            for h in ids:
                low, high = finish[h], done[h]
                if high > a0 or low <= origin:
                    continue
                for j in rival[h]:
                    if last[j] <= high or j in past[h]:
                        continue
                    if any(p != h and done[p] > low for p in tasks[j]["preds"]):
                        continue

                    def clear(k):
                        # h finishes at the candidate scan, later jobs that
                        # must follow h cannot have started strictly earlier.
                        return (
                            k == h
                            or j in past[k]
                            or done[k] <= low
                            or start[k] > high
                            or (order[j] < order[k] and (start[k] >= high or h in past[k]))
                        )

                    if all(clear(k) for k in rival[j]):
                        last[j] = high
        grew = False
        for j in ids:
            for i, (gap, _) in rival[j].items():
                if i not in dag[j] and ((gap > 0 and i in past[j]) or finish[j] + gap > last[i]):
                    dag[j].add(i)
                    grew = True
        if not grew:
            assert all(start[i] <= last[i] for i in ids)
            return start, a1, {i: last[i] for i in ids if last[i] <= a0}, original_past, row
    raise AssertionError("No closure")


def audit(v, obs, now, lat, core, lease, epoch, prior):
    start, a, last, anc, row = derive(v, obs, now, lat, epoch, prior)
    minima = {j for j in core if not (anc[j] & core)}
    assert all(row[j] & lease for j in minima)
    uncertified = {j for j in core if start[j] <= a}
    decision = dict(
        checked=len(core),
        minima=len(minima),
        unresolved=len(uncertified),
        open_minima=len(minima & uncertified),
        unresolved_ids=" ".join(map(str, sorted(uncertified))),
        slack=min((start[j] - a for j in core), default=None),
    )
    if uncertified:
        linked, _, _, _, _ = derive(v, obs, now, lat, epoch, prior, linked=True)
    else:
        linked = start
    decision["after_link"] = sum(linked[j] <= a for j in core)
    decision["linked_slack"] = min((linked[j] - a for j in core), default=None)
    # Only propagate the enclosures from the first pass.
    return last, decision
