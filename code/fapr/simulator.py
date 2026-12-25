"""Deterministic evaluator. Policies receive only public_instance and observe records."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import time
from collections import defaultdict


class DeadlockError(RuntimeError):
    pass


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def distance(a,b):
    """2-D Euclidean norm with fixed IEEE operations across Python versions."""
    x,y = abs(a[0]-b[0]),abs(a[1]-b[1])
    if not all(math.isfinite(v) for v in (x,y)):
        raise ValueError("station coordinates must have finite differences")
    scale = max(x,y)
    if not scale:
        return 0.
    ratio = min(x,y)/scale
    return scale*math.sqrt(1.+ratio*ratio)


def role_groups(instance):
    n = instance["nrobots"]
    if type(n) is not int or n<2:
        raise ValueError("nrobots must be an integer of at least two")
    groups = instance.get("role_groups")
    if groups is None:
        if n % 2:
            raise ValueError("legacy instances require even nrobots")
        groups = [range(n // 2), range(n // 2, n)]
    flat = [r for group in groups for r in group]
    if (not 2 <= len(groups) <= 4 or any(not g for g in groups)
            or sorted(flat) != list(range(n)) or any(type(r) is not int for r in flat)):
        raise ValueError("role_groups must partition the robots into 2 to 4 nonempty roles")
    return groups


def base_plan(instance):
    return {t["id"]: {"team": list(t["team"]), "priority": float(t["priority"])}
            for t in instance["tasks"]}


def _indexed(instance):
    rows = instance["tasks"]
    if all(type(t["id"]) is int and i==t["id"] for i,t in enumerate(rows)):
        return instance
    if any(type(t["id"]) is not int for t in rows):
        raise ValueError("task IDs must be integers")
    ordered = sorted(rows,key=lambda row:row["id"])
    if any(i!=row["id"] for i,row in enumerate(ordered)):
        raise ValueError("task IDs must be unique and contiguous")
    return dict(instance,tasks=ordered)


def degradation_factor(team, at, announcements):
    """Persistent maximum known at admission. An already running job keeps its duration."""
    return max((notice["factor"] for notice in announcements
                if notice["time"]<=at and any(r in team for r in notice["robots"])),default=1.)


def public_instance(instance, plan=None, *, state=None):
    """Allowlist public fields. Trigger completion is delivered by the evaluator."""
    instance = _indexed(instance)
    fields = ("nrobots", "role_groups", "station_coords", "robot_speed", "travel_enabled")
    public = {k: copy.deepcopy(instance[k]) for k in fields if k in instance}
    notices = ()
    if state is not None:
        notices = [n for n in state.get("fault_announcements", ()) if n["time"] <= state["time"]]
    elif "actual_durations" not in instance:
        notices = instance.get("fault_announcements", ())
    if notices:
        public["fault_announcements"] = copy.deepcopy(notices)
        public["active_degradation"] = {r: max(n["factor"] for n in notices if r in n["robots"])
                                        for r in sorted({r for n in notices for r in n["robots"]})}
    public["tasks"] = []
    for row in instance["tasks"]:
        t = {k: copy.deepcopy(row[k]) for k in
             ("id", "preds", "team", "priority", "station", "required_roles", "d_min", "duration")
             if k in row}
        t.setdefault("d_min", t["duration"])
        if plan is not None:
            t.update(copy.deepcopy(plan[t["id"]]))
        public["tasks"].append(t)
    return public


def resources(public, plan, tid):
    return frozenset([f"s{public['tasks'][tid]['station']}"] + [f"r{r}" for r in plan[tid]["team"]])


def normalize_plan(instance, plan):
    rows = instance["tasks"]
    groups = role_groups(instance)
    if not isinstance(plan,dict) or any(type(i) not in (int,str) for i in plan):
        raise ValueError("a plan must be keyed by task ID")
    normalized = {int(i): v for i, v in plan.items()}
    if len(normalized)!=len(plan):
        raise ValueError("duplicate normalized task ID")
    plan = normalized
    if set(plan) != set(range(len(rows))):
        raise ValueError("incomplete plan")
    out = {}
    for i, t in enumerate(rows):
        if i != t["id"]:
            raise ValueError("tasks must be indexed by contiguous task ID")
        roles = t.get("required_roles", range(len(groups)))
        team = plan[i]["team"]
        if (not roles or len(set(roles)) != len(roles) or len(roles) != len(team)
                or any(type(k) is not int or not 0 <= k < len(groups)
                       or type(r) is not int or r not in groups[k] for k, r in zip(roles, team))):
            raise ValueError("team does not meet required_roles")
        priority = float(plan[i]["priority"])
        if not math.isfinite(priority) or set(plan[i]) != {"team", "priority"}:
            raise ValueError("invalid plan row")
        out[i] = {"team": list(team), "priority": priority}
    return out


def simulate(instance, until=None, plan=None, resume=None, locks=(), *, stop_on=None):
    """Inclusive boundaries: finish in ID order, then admit in priority/ID order.

    stop_on returns after dispatch at the first future completion among these IDs.
    Initial robot locations are unspecified, so the first visit has zero travel.
    Idle robots can reach each alternative next station from their last completion.
    """
    instance = _indexed(instance)
    tasks = instance["tasks"]
    actual = instance["actual_durations"]
    if len(tasks) != len(actual) or any(not math.isfinite(d) or d <= 0 for d in actual):
        raise ValueError("invalid actual durations")
    if any(not 0 < t.get("d_min", t["duration"]) <= t["duration"]
           or not math.isfinite(t["duration"]) for t in tasks):
        raise ValueError("invalid public duration or lower bound")
    if resume is None:
        active_plan = normalize_plan(instance, base_plan(instance) if plan is None else plan)
        state = dict(time=0.0, started={}, finished={}, running={}, execution_teams={}, events=[])
    else:
        prior = {int(i): v for i, v in resume["plan"].items()}
        active_plan = normalize_plan(instance, prior if plan is None else plan)
        state = {k: {int(i): v for i, v in resume[k].items()} for k in
                 ("started", "finished", "running", "execution_teams")}
        state.update(time=resume["time"], events=list(resume["events"]))
        if any(active_plan[i] != prior[i] for i in state["started"]):
            raise ValueError("cannot revise a task that has already started")
    target = math.inf if until is None else float(until)
    if (until is not None and not math.isfinite(target)) or target < state["time"]:
        raise ValueError("invalid simulation boundary")
    # The evaluator owns the hidden trigger-indexed fault tape. A public
    # forecast instead replays only announcements already received at bundle time.
    faults=defaultdict(list)
    for spec in instance.get("degradation_events",()):
        tid=spec["trigger_task"]
        team=tasks[tid]["team"] if type(tid) is int and 0<=tid<len(tasks) else []
        targets=spec["robots"]
        if (spec.get("binding","physical") not in ("physical","executing_slots") or not targets or len(set(targets))!=len(targets) or not set(targets)<=set(team)
                or not math.isfinite(spec["factor"]) or spec["factor"]<1):
            raise ValueError("invalid degradation event: nominal trigger participant and factor >=1 required")
        faults[tid].append(spec)
    disclosed=instance.get("fault_announcements",())
    history=list(resume.get("fault_announcements",())) if resume else []
    # Announcements already delivered (including the input state's boundary).
    seen_disclosures={digest(n) for n in history} if disclosed else set()
    future=sorted((n for n in disclosed if digest(n) not in seen_disclosures),key=lambda n:n["time"])
    factors={r:max(n["factor"] for n in history if r in n["robots"]) for r in {r for n in history for r in n["robots"]}}
    def announce(notice):
        history.append(dict(notice))
        for r in notice["robots"]:
            factors[r]=max(factors.get(r,1.),notice["factor"])
    state["plan"] = active_plan
    held = frozenset(locks)
    edges = [resources(instance, active_plan, i) for i in range(len(tasks))]
    known_resources = {f"r{i}" for i in range(instance["nrobots"])} | {f"s{t['station']}" for t in tasks}
    if not held <= known_resources:
        raise ValueError("unknown lock resource")
    state["locks"] = sorted(held)
    travel = instance.get("travel_enabled", False)
    coords = instance.get("station_coords", {})
    speed = instance.get("robot_speed", 1)
    if travel and (not math.isfinite(speed) or speed <= 0):
        raise ValueError("robot_speed must be finite and positive")
    def point(station):
        if isinstance(coords, dict) and station not in coords:
            return coords[str(station)]
        return coords[station]

    last = {}
    finished = state["finished"]
    if travel:
        for i in sorted(finished, key=finished.get):
            for r in state["execution_teams"][i]:
                last[r] = (finished[i], tasks[i]["station"])
    successors = defaultdict(list)
    ready = set()
    for t in tasks:
        i = t["id"]
        if i not in state["started"]:
            for p in t["preds"]:
                successors[p].append(i)
            if all(p in finished for p in t["preds"]):
                ready.add(i)
    stop = frozenset(stop_on or ())
    while True:
        now = state["time"]
        running = state["running"]
        completed = sorted(i for i, v in running.items() if v["end"] <= now)
        for i in completed:
            if running.pop(i)["end"] != now:
                raise ValueError("resume skipped a completion")
            finished[i] = now
            team = state["execution_teams"][i]
            state["events"].append(dict(kind="finish", task=i, time=now, team=list(team)))
            if travel:
                last.update({r: (now, tasks[i]["station"]) for r in team})
        while future and future[0]["time"]<=now:
            announce(future.pop(0))
        for i in completed:
            for spec in faults.get(i,()):
                original=tasks[i]["team"]
                executed=state["execution_teams"][i]
                if spec.get("binding","physical")=="executing_slots":
                    preferred=[executed[original.index(r)] for r in spec["robots"]]
                    # The operation damages its actual participants. Prefer its
                    # declared slots, then other fresh members of the same crew.
                    order=list(dict.fromkeys(preferred+executed))
                    robots=([r for r in order if r not in factors]+[r for r in order if r in factors])[:len(preferred)]
                else:
                    robots=list(spec["robots"])
                announce(dict(trigger_task=i,time=now,robots=robots,factor=spec["factor"]))
        for i in completed:
            ready.update(j for j in successors[i] if all(p in finished for p in tasks[j]["preds"]))
        busy = set(held)
        for i in running:
            busy.update(edges[i])
        arrival = math.inf
        for i in sorted(ready, key=lambda j: (active_plan[j]["priority"], j)):
            if not edges[i].isdisjoint(busy):
                continue
            team = active_plan[i]["team"]
            if travel:
                station = tasks[i]["station"]
                earliest = max((last[r][0] + distance(point(last[r][1]), point(station)) / speed
                                for r in team if r in last), default=0)
                if earliest > now:
                    arrival = min(arrival, earliest)
                    continue
            ready.remove(i)
            state["started"][i] = now
            multiplier=max((factors.get(r,1.) for r in team),default=1.) if factors else 1.
            running[i] = dict(start=now, end=now + actual[i]*multiplier)
            state["execution_teams"][i] = list(team)
            state["events"].append(dict(kind="start", task=i, time=now, team=list(team)))
            busy.update(edges[i])
        complete = len(finished) == len(tasks)
        if complete or now == target or stop.intersection(completed):
            if complete and until is not None and not stop.intersection(completed):
                state["time"] = target
            state.update(complete=complete, makespan=max(finished.values(), default=0.0) if complete else None)
            if faults or disclosed:
                state.update(fault_announcements=history,active_degradation=factors)
            return state
        event = min(arrival, future[0]["time"] if future else math.inf, min((v["end"] for v in running.values()), default=math.inf))
        if math.isinf(event) and (not held or math.isinf(target)):
            raise DeadlockError("unfinished work cannot advance")
        state["time"] = min(target, event)


def observe(instance, state, robot):
    if type(robot) is not int or not 0 <= robot < instance["nrobots"]:
        raise ValueError("invalid observing robot")
    completed, active = [], []
    for i, team in sorted(state["execution_teams"].items()):
        if robot in team:
            row = dict(task=i, start=state["started"][i])
            if i in state["finished"]:
                completed.append(dict(row, end=state["finished"][i]))
            else:
                active.append(dict(row, elapsed=state["time"] - row["start"]))
    return dict(robot=robot, sampled_at=state["time"], completed=completed, active=active)


def phase_clock(trigger,latency):
    if not math.isfinite(latency) or latency<0:
        raise ValueError("invalid latency")
    decision = trigger+4*latency+1
    return dict(protect=trigger+latency,decision=decision,prepare=decision+latency,
                ack=decision+2*latency,commit=decision+3*latency)


def transaction(instance, state, candidate, locks, latency, *, query_count=0, finish=False,
                query_rounds=None):
    """Execute a fixed bundle from trigger state. Return released state and receipt.

    query_rounds, if supplied, records robot IDs sampled in the four public rounds.
    Selected leases outside P (the global-pause baseline) are also held until release.
    """
    if not math.isfinite(latency) or latency < 0:
        raise ValueError("invalid latency")
    instance = _indexed(instance)
    old = state["plan"]
    candidate = normalize_plan(instance, candidate)
    changed = sorted(i for i in old if old[i] != candidate[i])
    trigger = state["time"]
    held = set(locks) if changed else set()
    participants = set().union(*(resources(instance, old, i) | resources(instance, candidate, i)
                                 for i in changed))
    clock = phase_clock(trigger,latency)
    dec,prot = clock["decision"],clock["protect"]
    activation = prot if held else trigger
    initial = set(state["started"])
    state = simulate(instance, until=activation, resume=state)
    activated = set(state["started"])
    intervals, phases, transcript = [], [], []

    def advance(state, t, h):
        intervals.append(dict(start=state["time"], end=t, locks=sorted(h)))
        return simulate(instance, until=t, resume=state, locks=h)

    for k in range(4):
        state = advance(state, trigger + (k + 1) * latency, held)
        if query_rounds is not None:
            transcript.extend(observe(instance, state, r) for r in query_rounds[k])
    state = advance(state, dec, held)
    at_deadline = set(state["started"])
    deadline_hash = digest(state["events"])
    unfinished = len(old) - len(state["finished"])
    if changed:
        state = advance(state, dec + latency, held)
    prepared = set(state["started"])
    invalid = sorted(set(changed) & prepared)
    end = state["time"]
    if changed:
        phases.append(("PREPARE", end))
        if invalid:
            status = "ABORTED"
            state = advance(state, dec + 2 * latency, ())
            phases.append(("NEGATIVE_ACK", state["time"]))
        else:
            status = "COMMITTED"
            state = advance(state, dec + 2 * latency, held | participants)
            phases.append(("ACK", state["time"]))
            state = advance(state, dec + 3 * latency, held | participants)
            end = state["time"]
            phases.append(("COMMIT", end))
    else:
        status = "NO_CHANGE"
        # Frozen replay records an idle PREPARE preview even for empty bundles.
        intervals.append(dict(start=dec, end=dec + latency, locks=[]))
    state = simulate(instance, resume=state, until=None if finish else state["time"],
                     plan=candidate if status == "COMMITTED" else old)
    selected = sum(len(held.intersection(x["locks"])) * (x["end"]-x["start"]) for x in intervals)
    union = sum(len(x["locks"]) * (x["end"]-x["start"]) for x in intervals)
    query_messages = 2 * (query_count + len(transcript))
    protocol_messages = len(participants) * len(phases)
    phase_times = dict(start=dec,prepare=dec+latency if changed else None,
                       ack=dec+2*latency if changed else None,
                       commit=dec+3*latency if status=="COMMITTED" else None)
    receipt = dict(status=status, committed=status == "COMMITTED", changed_tasks=changed,
                   participants=sorted(participants), invalidated_tasks=invalid, locks=sorted(held),
                   locked_resources=len(held), lease_activation=activation, lease_release=end,
                   t_prot=prot, t_dec=dec, t_prepare=dec+latency, lock_intervals=intervals,
                   RT_acct=len(held)*(end-activation), RT_hold_selected=selected, RT_hold_union=union,
                   RT_hold_L=selected, RT_hold_all=union, phases=phases, phase_times=phase_times,
                   query_messages=query_messages, lease_messages=2*len(held),
                   protocol_messages=protocol_messages, messages=query_messages+2*len(held)+protocol_messages,
                   transcript=transcript, initial_changed_started=sorted(set(changed)&initial),
                   activation_changed_started=sorted(set(changed)&(activated-initial)),
                   window_changed_started=sorted(set(changed)&(at_deadline-activated)),
                   prepare_changed_started=sorted(set(changed)&(prepared-at_deadline)),
                   deadline_events_sha256=deadline_hash, unfinished_at_deadline=unfinished,
                   trace_sha256=digest(state["events"]), makespan=state["makespan"],
                   full_trace_sha256=digest([state["events"],intervals,phases,transcript]),
                   sum_completion_times=math.fsum(state["finished"].values()))
    return state, receipt


def commit(instance, state, proposed_plan, latency, bandwidth=0):
    """Legacy engine.commit interface, starting at the decision deadline."""
    if bandwidth != 0:
        raise NotImplementedError("only parallel participant messages are implemented")
    if not math.isfinite(latency) or latency < 0:
        raise ValueError("invalid latency")
    instance = _indexed(instance)
    candidate = normalize_plan(instance,proposed_plan)
    old = state["plan"]
    changed = sorted(i for i in old if old[i]!=candidate[i])
    P = sorted(set().union(*(resources(instance,old,i)|resources(instance,candidate,i) for i in changed)))
    start = state["time"]
    times = dict(start=start,prepare=None,ack=None,commit=None)
    receipt = dict(changed_tasks=changed,participants=P,messages=0,phase_times=times,
                   phases=[],abort_reason=None,status="NO_CHANGE",committed=False)
    if not changed:
        return simulate(instance,resume=state),receipt
    def phase(name,field,index,locks,previous):
        target = start+index*latency
        out = simulate(instance,until=target,resume=previous,locks=locks)
        times[field] = target
        receipt["messages"] += len(P)
        receipt["phases"].append(dict(name=name,time=target,messages=len(P)))
        return out
    prepared = phase("PREPARE","prepare",1,[],state)
    invalid = sorted(set(changed)&set(prepared["started"]))
    if invalid:
        released = phase("NEGATIVE_ACK","ack",2,[],prepared)
        receipt.update(status="ABORTED",abort_reason="changed_task_already_started",invalidated_tasks=invalid)
        return simulate(instance,resume=released),receipt
    ack = phase("ACK","ack",2,P,prepared)
    arrived = phase("COMMIT","commit",3,P,ack)
    receipt.update(status="COMMITTED",committed=True)
    return simulate(instance,resume=arrived,plan=candidate),receipt


def replay(instance, candidate, locks, latency, schedule="local_batches"):
    state = simulate(instance, until=instance["trigger_time"])
    owner = state["plan"][instance["trigger_task"]]["team"][0]
    peers = [r for r in range(instance["nrobots"]) if r != owner]
    if schedule not in ("local_batches","full_broadcast"):
        raise ValueError("unknown legacy query schedule")
    budget = len(peers) if schedule=="full_broadcast" else min(len(peers),(instance["nrobots"]+1)//2)
    batch = max(1,budget if schedule=="full_broadcast" else (budget+3)//4)
    rounds = [peers[:budget][k*batch:(k+1)*batch] for k in range(4)]
    final, row = transaction(instance, state, candidate, locks, latency, query_rounds=rounds,finish=True)
    return dict(row, events=final["events"])


def run_rolling_episode(instance, method="fapr_safe", triggers=None, latency=1.0, query_budget=2,
                        **options):
    """Observe the next trigger completion online; skip completions during a transaction.

    The trigger owner can use its local snapshot and earlier query replies from
    the current plan epoch. New peer replies arrive in four rounds after bundle
    selection. A successful plan change starts a fresh observation epoch.
    """
    from .repair import METHODS, plan_repair, select_observers
    instance = _indexed(instance)
    if method not in METHODS or type(query_budget) is not int or query_budget < 0:
        raise ValueError("unknown policy or invalid query budget")
    if triggers is None:
        triggers = [f["trigger_task"] for f in instance.get("degradation_events", ())] or [instance["trigger_task"]]
    pending = set(triggers)
    if any(type(i) is not int or not 0 <= i < len(instance["tasks"]) for i in pending):
        raise ValueError("invalid trigger ID")
    state = simulate(instance, until=0)
    receipts, skipped, cached = [], [], []
    while pending:
        elapsed = pending.intersection(state["finished"])
        skipped.extend(sorted(elapsed,key=lambda i:(state["finished"][i],i)))
        pending.difference_update(elapsed)
        if not pending:
            break
        state = simulate(instance, resume=state, stop_on=pending)
        trigger = min(pending.intersection(state["finished"]))
        pending.remove(trigger)
        start = state["time"]
        public = public_instance(instance, state["plan"],state=state)
        observers = select_observers(public, trigger, query_budget)
        obs = cached + [observe(instance, state, observers[0])]
        peers = observers[1:]
        size = max(1,(len(peers)+3)//4)
        rounds = [peers[k*size:(k+1)*size] for k in range(4)]
        diag = {}
        plan_started = time.perf_counter()
        if method == "oracle_ref":
            from .repair import oracle_plan, oracle_makespan_bound
            diag["makespan_lower_bound"] = oracle_makespan_bound(instance,state)
            diag["improvement_upper_bound"] = simulate(instance,resume=state)["makespan"]-diag["makespan_lower_bound"]
            proposed = oracle_plan(instance,state,trigger=trigger,neighbor_limit=options.get("neighbor_limit",24),
                                   focus_limit=options.get("focus_limit",12))
            diag["planning_seconds"] = time.perf_counter()-plan_started
            locks = []
            state = simulate(instance, until=start, resume=state, plan=proposed)
            status = "COMMITTED" if any(proposed[i] != base_plan(public)[i] for i in proposed) else "NO_CHANGE"
            row = dict(status=status, locks=[], phases=[], messages=0, lease_messages=0,
                       protocol_messages=0, query_messages=0, RT_acct=0, RT_hold_L=0, RT_hold_all=0,
                       lock_intervals=[])
        else:
            proposed, locks, diag = plan_repair(public, obs, trigger, start, latency, method, **options)
            diag["planning_seconds"] = time.perf_counter()-plan_started
            state, row = transaction(instance, state, proposed, locks, latency, query_rounds=rounds)
            cached = [] if row["committed"] else obs+row["transcript"]
            row["auction_messages"] = diag.get("auction_messages",0)
            row["messages"] += row["auction_messages"]
        if public.get("active_degradation"):
            row.update(active_degradation=public["active_degradation"],fault_announcements=public["fault_announcements"])
        receipts.append(dict(row, trigger=trigger, trigger_time=start, t_bundle=start,
                             observations=obs, proposed_plan=proposed, policy=diag))
    final = simulate(instance, resume=state)
    full = [final["events"], [(r["trigger"],r["phases"],r["lock_intervals"],r.get("transcript",[]),
                               r["locks"],r["messages"]) for r in receipts]]
    if final.get("fault_announcements"):
        full.append(final["fault_announcements"])
    return dict(state=final, transactions=receipts, skipped_triggers=skipped, makespan=final["makespan"],
                sum_completion_times=math.fsum(final["finished"].values()), trace_sha256=digest(final["events"]),
                full_trace_sha256=digest(full))

