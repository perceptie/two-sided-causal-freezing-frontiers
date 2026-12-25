"""Conflict-closed installation units and evaluator replay on the frozen dispatcher."""
from collections import defaultdict
from math import fsum, isfinite

from .simulator import normalize_plan, observe, phase_clock, resources, simulate


def units(public, old, new, mode):
    """Partition changed tasks by task, atomic bundle, or allocation conflict.

    A cluster joins directly dependent changed rows and changed rows sharing
    a robot whose assignment changes anywhere in the proposal.
    """
    changed = [i for i in old if old[i] != new[i]]
    if mode == "task":
        return [frozenset({i}) for i in changed]
    if mode == "atomic":
        return [frozenset(changed)] if changed else []
    if mode != "cluster":
        raise ValueError("unknown installation mode")

    graph = {i: set() for i in changed}
    incident = defaultdict(list)
    touched = set()
    for i in changed:
        old_team, new_team = set(old[i]["team"]), set(new[i]["team"])
        touched.update(old_team ^ new_team)
        for robot in old_team | new_team:
            incident[robot].append(i)
        for parent in public["tasks"][i]["preds"]:
            if parent in graph:
                graph[i].add(parent)
                graph[parent].add(i)
    for robot in touched:
        first, *rest = incident[robot]
        graph[first].update(rest)
        for i in rest:
            graph[i].add(first)

    groups = []
    while graph:
        todo = [next(iter(graph))]
        group = set()
        while todo:
            i = todo.pop()
            if i in graph:
                todo.extend(graph.pop(i))
                group.add(i)
        groups.append(frozenset(group))
    return groups


def conflict_closed(public, old, new, safe, mode):
    """Withdraw risky edits in mixed clusters before selecting leases.

    Recomputing clusters after withdrawal only removes edges. Every remaining
    cluster that contains any safe edit consists entirely of safe edits.
    """
    groups = units(public, old, new, mode)
    if mode != "cluster":
        return new, 0
    withdraw = {i for group in groups if group & safe for i in group - safe}
    return {i: old[i] if i in withdraw else row for i, row in new.items()}, len(withdraw)


def survivors(groups, started):
    """Return the edits in units whose tasks are all unstarted at PREPARE."""
    return set().union(*(group for group in groups if group.isdisjoint(started)))


def transaction(a, state, proposal, leases, groups, safe, latency, rounds, delay=0.):
    """Replay partial PREPARE and COMMIT, returning a released state and receipt.

    The evaluator owns `a`. Selected old-plan leases protect the pre-PREPARE
    phase. Surviving participants on both plans are held through COMMIT.
    All boundaries include the dispatch at that time. `safe` labels the
    caller's certified core for receipt accounting.
    """
    start, old = state["time"], state["plan"]
    proposal = normalize_plan(a, proposal)
    groups = tuple(map(frozenset, groups))
    changed = {i for i in old if old[i] != proposal[i]}
    if (any(not g for g in groups) or sum(map(len, groups)) != len(changed)
            or set().union(*groups) != changed):
        raise ValueError("units must partition the changed tasks")
    if not isfinite(delay) or delay < 0 or len(rounds) > 4:
        raise ValueError("invalid delay or query schedule")
    leases = frozenset(leases) if changed else frozenset()
    clock = {key: t + delay for key, t in phase_clock(start, latency).items()}
    samples = defaultdict(list)
    for k, robots in enumerate(rounds, start=1):
        samples[start + k * latency].extend(robots)
    deadline = clock["prepare"] if changed else clock["decision"]
    held = frozenset()
    intervals, transcript = [], []

    def advance(t):
        nonlocal state
        intervals.append((t - state["time"]) * len(held))
        state = simulate(a, resume=state, until=t, locks=held)

    for t in sorted(set(samples) | {clock["protect"], deadline}):
        advance(t)
        transcript.extend(observe(a, state, r) for r in samples[t])
        if t == clock["protect"]:
            held = leases

    accepted = survivors(groups, state["started"])
    if accepted:
        held = set().union(*(resources(a, old, i) | resources(a, proposal, i) for i in accepted))
        advance(clock["commit"])
        installed = {i: proposal[i] if i in accepted else row for i, row in old.items()}
        state = simulate(a, resume=state, until=clock["commit"], plan=installed)
    elif changed:
        held = frozenset()
        advance(clock["ack"])
    return state, dict(edited=len(changed), accepted=len(accepted), core=len(safe & changed),
                       core_accepted=len(safe & accepted), lock_count=len(leases),
                       integral=fsum(intervals), partial=int(bool(accepted) and accepted != changed),
                       unit_failures=sum(not g <= accepted for g in groups), units=len(groups),
                       transcript=transcript, late=delay, failed=int(bool(changed) and not accepted),
                       any_reject=int(bool(changed-accepted)), actual_rejected=sorted(changed-accepted))

