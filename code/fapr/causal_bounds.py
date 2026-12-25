"""Public causal bounds for observations collected during one unchanged plan epoch."""
from __future__ import annotations

from collections import defaultdict, deque
from .simulator import public_instance, resources, degradation_factor


def graph(public):
    tasks = public["tasks"]
    succ = [[] for _ in tasks]
    degree = []
    for t in tasks:
        degree.append(len(t["preds"]))
        for p in t["preds"]:
            if not 0 <= p < len(tasks):
                raise ValueError("unknown predecessor")
            succ[p].append(t["id"])
    ready = deque(i for i,d in enumerate(degree) if not d)
    order = []
    while ready:
        i = ready.popleft()
        order.append(i)
        for j in succ[i]:
            degree[j] -= 1
            if not degree[j]:
                ready.append(j)
    if len(order) != len(tasks):
        raise ValueError("precedence graph must be acyclic")
    return order, succ


def obs_started(obs):
    return {row["task"] for snapshot in obs for kind in ("completed", "active") for row in snapshot[kind]}


def public_bounds(public, obs, *, include_resource_occupancy=False, earliest_reassignment=None):
    """Lemma 2.1 by default. Optional certified resource occupancy strengthens it.

    Complete snapshots infer missing timestamps only for their own tasks. Mark a
    partial snapshot with complete_history=False. A completed row without a start
    certifies completion and observed-started membership, but provides no h_j.
    """
    tasks = public["tasks"]
    announcements=public.get("fault_announcements",())
    h = [0.] * len(tasks)
    q = [0.] * len(tasks)
    histories = defaultdict(list)
    occupants = []
    seen = set()
    for snap in obs:
        robot,tau = snap["robot"],snap["sampled_at"]
        local = set()
        for kind in ("completed","active"):
            for row in snap[kind]:
                i = row["task"]
                if robot not in tasks[i]["team"]:
                    raise ValueError("observation does not belong to a task participant")
                local.add(i)
                seen.add(i)
                if row.get("start") is not None:
                    h[i] = max(h[i],row["start"])
                    if kind=="active":
                        occupants.append((i,row["start"]))
                q[i] = max(q[i],row["end"] if kind=="completed" else tau)
        if snap.get("complete_history",snap.get("history_complete",True)):
            histories[robot].append((tau,local))
    starts,finishes = [0.]*len(tasks),[0.]*len(tasks)
    order,_ = graph(public)
    for i in order:
        t = tasks[i]
        missing = max((tau for r in t["team"] for tau,local in histories[r] if i not in local),default=0.)
        start = max([0.,h[i],missing]+[finishes[p] for p in t["preds"]])
        if (include_resource_occupancy or earliest_reassignment is not None) and i not in seen:
            for k,observed_start in occupants:
                same_station = tasks[k]["station"]==t["station"]
                if observed_start<=missing and (same_station or set(t["team"]).intersection(tasks[k]["team"])):
                    floor = max(q[k],h[k]+tasks[k].get("d_min",tasks[k]["duration"]))
                    if earliest_reassignment is not None and not same_station:
                        floor = min(floor,earliest_reassignment)
                    start = max(start,floor)
        starts[i] = start
        # A failure observed today cannot lengthen a job admitted yesterday.
        # For a mission-crossing certificate an unfixed future team could be healthy.
        multiplier=(degradation_factor(t["team"],start,announcements)
                    if announcements and (earliest_reassignment is None or i in seen) else 1.)
        finishes[i] = max(q[i],start+t.get("d_min",t["duration"])*multiplier)
    return starts,finishes


def activation_safe_tasks(public, obs, t_prot):
    if any(snapshot["sampled_at"]>t_prot for snapshot in obs):
        raise ValueError("future observation at lease activation")
    starts, _ = public_bounds(public, obs)
    seen = obs_started(obs)
    return {i for i,s in enumerate(starts) if i not in seen and s > t_prot}


def _without_ancestor(public, target, ancestors):
    order, _ = graph(public)
    inherited = set()
    for i in order:
        if any(p in ancestors or p in inherited for p in public["tasks"][i]["preds"]):
            inherited.add(i)
    return set(target) - inherited


def precedence_minimal_changed(public, changed):
    changed = set(changed)
    return _without_ancestor(public, changed, changed)


def window_active_projected_tasks(public, old_plan, candidate, obs, t_prot, t_prepare, *, starts=None):
    if t_prepare<t_prot or any(s["sampled_at"]>t_prot for s in obs):
        raise ValueError("invalid window or future lease-selection observation")
    changed = {i for i in old_plan if old_plan[i] != candidate[i]}
    universe = frozenset().union(*(resources(public, old_plan, i) for i in changed))
    seen = obs_started(obs)
    if starts is None:
        if any(t["team"]!=old_plan[t["id"]]["team"] for t in public["tasks"]):
            public = public_instance(public,old_plan)
        starts, _ = public_bounds(public, obs)
    static = {i for i in old_plan if not resources(public, old_plan, i).isdisjoint(universe)}
    window = {i for i in static-seen if starts[i] <= t_prepare}
    causal = _without_ancestor(public, window, {i for i in window if starts[i] > t_prot})
    return dict(static=static, window=window, causal=causal, changed=changed, universe=universe)

