"""Construct an observation-consistent, feasible resource calendar from public evidence only.

Intervals of sampled tasks are fixed. Required unseen ancestors run at their floor;
other jobs use nominal duration and may be imputed idle/pending. This is one
feasible prefix hypothesis, not recovery of the hidden deterministic history.
"""
from bisect import insort
from collections import defaultdict
import math
from ._public_evidence import validate_evidence
from .causal_bounds import graph
from .repair import _forecast_instance
from .simulator import base_plan, degradation_factor, distance


class NoPrefix(ValueError):
    """The calendar builder could not fit a prefix consistent with public evidence."""


def pinned_checkpoint(public, obs, now, nominal=None, must_start_upper=None):
    """Build a public prefix, fitting every certified admission through now."""
    obs = tuple(obs)
    upper = None if must_start_upper is None else tuple(must_start_upper)
    try:
        return _greedy_checkpoint(public, obs, now, nominal, upper)
    except NoPrefix:
        if upper is None:
            raise
    return _mandatory_checkpoint(public, obs, now, upper)


def _greedy_checkpoint(public, obs, now, nominal, must_start_upper):
    """Build a simulator checkpoint at `now` from public observations.

    Optional `nominal` supports the pilot call signature. It must equal the
    forecast independently reconstructed from these same public inputs.
    No external duration tape determines any admission or finish time.
    """
    obs = tuple(obs)
    validate_evidence(public, obs, now)
    if public.get('decision_time', now) != now:
        raise ValueError('checkpoint time differs from decision time')
    if nominal is not None and nominal != _forecast_instance(public, obs):
        raise ValueError('nominal forecast differs from public reconstruction')
    tasks = public['tasks']
    if must_start_upper is not None and (len(must_start_upper) != len(tasks)
            or any(math.isnan(x) or x < 0 for x in must_start_upper)):
        raise ValueError('invalid start-upper vector')
    old = base_plan(public)
    seen_start, done, active_until = {}, {}, {}
    missing = [-math.inf] * len(tasks)

    def pin(stamps, task, value):
        if task in stamps and stamps[task] != value:
            raise NoPrefix('contradictory observed timestamp')
        stamps[task] = value

    def complete_history(snapshot):
        return snapshot.get('complete_history', snapshot.get('history_complete', True))

    for snap in obs:
        local = set()
        for kind in ('completed', 'active'):
            for row in snap[kind]:
                i = row['task']
                local.add(i)
                if row.get('start') is not None:
                    pin(seen_start, i, row['start'])
                if kind == 'completed':
                    pin(done, i, row['end'])
                else:
                    if row.get('start') is None and 'elapsed' in row:
                        pin(seen_start, i, snap['sampled_at'] - row['elapsed'])
                    active_until[i] = max(active_until.get(i, 0), snap['sampled_at'])
        if complete_history(snap):
            for task in tasks:
                i = task['id']
                if snap['robot'] in task['team'] and i not in local:
                    missing[i] = max(missing[i], snap['sampled_at'])
    if active_until.keys() - seen_start.keys() - done.keys():
        raise NoPrefix('active start unavailable')

    notices = public.get('fault_announcements', ())
    for note in notices:
        pin(done, note['trigger_task'], note['time'])
    order, successors = graph(public)

    def floor(i, start):
        return tasks[i]['d_min'] * degradation_factor(tasks[i]['team'], start, notices)

    ends, starts = dict(done), dict(seen_start)
    for i in done.keys() - starts.keys():
        # An announcement or completed row can certify only the finish.
        starts[i] = done[i] - tasks[i]['d_min']
        if must_start_upper is not None:
            starts[i] = min(starts[i], must_start_upper[i])
        for _ in range(len(notices) + 1):
            starts[i] = min(starts[i], done[i] - floor(i, starts[i]))
    for i in starts.keys() - ends.keys():
        ends[i] = max(starts[i] + floor(i, starts[i]), math.nextafter(active_until[i], math.inf))

    calendars = defaultdict(list)
    coords = public.get('station_coords', {})

    def point(station):
        if isinstance(coords, dict) and station not in coords:
            return coords[str(station)]
        return coords[station]

    def travel(resource, source, target):
        if resource[0] == 's' or not public.get('travel_enabled'):
            return 0.
        return distance(point(source), point(target)) / public.get('robot_speed', 1.)

    def keys(i):
        return [('r', r) for r in old[i]['team']] + [('s', tasks[i]['station'])]

    def add(i):
        for resource in keys(i):
            insort(calendars[resource], (starts[i], ends[i], i))

    for i in starts:
        add(i)
    for resource, calendar in calendars.items():
        for (_, end, i), (start, _, j) in zip(calendar, calendar[1:]):
            if end + travel(resource, tasks[i]['station'], tasks[j]['station']) > start + 1e-9:
                raise NoPrefix('fixed-resource')

    # Install mandatory ancestors before optional jobs, earliest fixed descendant first.
    due = [math.inf] * len(tasks)
    upper = [math.inf] * len(tasks) if must_start_upper is None else list(must_start_upper)
    for i in reversed(order):
        due[i] = min([starts.get(i, math.inf)] + [min(due[j], upper[j] if upper[j] <= now else math.inf) for j in successors[i]])
    rank = {i: k for k, i in enumerate(order)}
    for i in sorted(order, key=lambda i: (min(due[i], upper[i] if upper[i] <= now else math.inf), rank[i])):
        if i in starts:
            continue
        required_start = upper[i] <= now
        mandatory = required_start or math.isfinite(due[i])
        preds = tasks[i]['preds']
        if any(j not in ends for j in preds):
            if mandatory:
                raise NoPrefix('ancestor')
            continue
        start = max([0., math.nextafter(missing[i], math.inf)] + [ends[j] for j in preds])
        deadline = due[i] if required_start else min(now, due[i])
        duration = tasks[i]['d_min'] if mandatory else tasks[i]['duration']
        station = tasks[i]['station']
        while start < deadline and (not required_start or start <= upper[i]):
            end = start + duration * degradation_factor(old[i]['team'], start, notices)
            if end > deadline + 1e-9:
                break
            later = start
            for resource in keys(i):
                for reserved_start, reserved_end, j in calendars[resource]:
                    other = tasks[j]['station']
                    if end + travel(resource, station, other) <= reserved_start:
                        break
                    arrival = reserved_end + travel(resource, other, station)
                    if arrival > start:
                        later = max(later, arrival)
                        break
            if later == start:
                starts[i], ends[i] = start, end
                add(i)
                break
            start = later
        if mandatory and i not in ends:
            raise NoPrefix('ancestor-window')

    for i, start in starts.items():
        if (start < 0 or (upper[i] <= now and start > upper[i]) or start <= missing[i] or ends[i] < start + floor(i, start) - 1e-8
                or any(ends.get(j, math.inf) > start + 1e-8 for j in tasks[i]['preds'])):
            raise NoPrefix('timing')
    for snap in obs:
        tau, robot = snap['sampled_at'], snap['robot']
        reported_done = {r['task'] for r in snap['completed']}
        reported_active = {r['task'] for r in snap['active']}
        local = {i for i in starts if robot in old[i]['team'] and starts[i] <= tau}
        ended = {i for i in local if ends[i] <= tau}
        active = local - ended
        if not reported_done <= ended or not reported_active <= active:
            raise NoPrefix('positive-observation')
        if complete_history(snap) and (ended != reported_done or active != reported_active):
            raise NoPrefix('complete-history')

    finished = {i: e for i, e in ends.items() if e <= now}
    running = {i: dict(start=starts[i], end=e) for i, e in ends.items() if e > now}
    return dict(time=now, plan=old, started=starts, finished=finished, running=running,
                execution_teams={i: old[i]['team'] for i in starts}, events=[],
                fault_announcements=list(notices))

def _mandatory_checkpoint(public, obs, now, upper):
    """Find a feasible mandatory prefix by branching only on overlapping visits.

    In a fixed resource order every constraint is monotone in the earlier
    timestamp (fault multipliers are persistent). The earliest feasible times
    therefore decide that branch. Each overlap requires one of two orders.
    Optional jobs can be omitted from a prefix hypothesis.
    """
    tasks, old = public['tasks'], base_plan(public)
    n = len(tasks)
    early = [0.] * n
    late = [min(now, u) for u in upper]
    earliest_end = [0.] * n
    last_end = [math.inf] * n
    required = {i for i,u in enumerate(upper) if u <= now}
    notices = public.get('fault_announcements', ())
    for note in notices:
        i = note['trigger_task']
        required.add(i)
        earliest_end[i] = max(earliest_end[i], note['time'])
        last_end[i] = min(last_end[i], note['time'])
    for snap in obs:
        tau = snap['sampled_at']
        local = set()
        for kind in ('completed', 'active'):
            for row in snap[kind]:
                i = row['task']
                required.add(i)
                local.add(i)
                start = row.get('start')
                if start is None and kind == 'active' and 'elapsed' in row:
                    start = tau-row['elapsed']
                if start is not None:
                    early[i] = max(early[i], start)
                    late[i] = min(late[i], start)
                if kind == 'completed':
                    earliest_end[i] = max(earliest_end[i], row['end'])
                    last_end[i] = min(last_end[i], row['end'])
                else:
                    late[i] = min(late[i], tau)
                    earliest_end[i] = max(earliest_end[i], math.nextafter(tau, math.inf))
        if snap.get('complete_history',snap.get('history_complete',True)):
            for i,task in enumerate(tasks):
                if snap['robot'] in task['team'] and i not in local:
                    early[i] = max(early[i], math.nextafter(tau,math.inf))
    order, _ = graph(public)
    for i in reversed(order):
        if i in required:
            required.update(tasks[i]['preds'])
    ids = sorted(required)
    parents = {i:{j:0. for j in tasks[i]['preds']} for i in ids}
    shared = defaultdict(list)
    for i in ids:
        for r in old[i]['team']:
            shared['r',r].append(i)
        shared['s',tasks[i]['station']].append(i)
    coords = public.get('station_coords',{})
    def point(i):
        sid=tasks[i]['station']
        return coords[str(sid)] if isinstance(coords,dict) and sid not in coords else coords[sid]
    pairs = {}
    for (kind,_), visits in shared.items():
        for k,i in enumerate(visits):
            for j in visits[k+1:]:
                lag = 0.
                if kind=='r' and public.get('travel_enabled'):
                    lag = distance(point(i),point(j))/public.get('robot_speed',1.)
                pairs[i,j] = max(lag,pairs.get((i,j),0.))

    def earliest(parents):
        successors=defaultdict(list)
        degree={i:len(ps) for i,ps in parents.items()}
        for i,ps in parents.items():
            for j in ps:
                successors[j].append(i)
        ready=[i for i in ids if not degree[i]]
        starts, ends = {}, {}
        while ready:
            i=ready.pop()
            lo=max((ends[j]+lag for j,lag in parents[i].items()),default=0.)
            start=max(early[i],lo)
            # Fixed observation stamps have exact membership at equal clocks;
            # permit only a few ULPs of path arithmetic at a measured endpoint.
            if start>late[i] and lo==start and early[i]<=late[i] and start-late[i]<=4*math.ulp(start):
                start=late[i]
            if start>late[i]:
                return None
            duration=tasks[i]['d_min']*degradation_factor(old[i]['team'],start,notices)
            end=max(earliest_end[i], start+duration)
            if end>last_end[i] and earliest_end[i]<=last_end[i] and end-last_end[i]<=4*math.ulp(end):
                end=last_end[i]
            if end>last_end[i]:
                return None
            starts[i],ends[i]=start,end
            for j in successors[i]:
                degree[j]-=1
                if not degree[j]:
                    ready.append(j)
        return (starts,ends) if len(ends)==len(ids) else None

    # Before branching, propagate deadlines backwards from sampled descendants.
    # Floors without degradation are conservative when bounding the latest start.
    for i in reversed(order):
        if i not in required:
            continue
        late[i]=min(late[i],math.nextafter(last_end[i],math.inf)-tasks[i]['d_min'])
        for j in parents[i]:
            # nextafter rounds a derived pruning bound outwards.
            cap=math.nextafter(late[i],math.inf)-tasks[j]['d_min']
            late[j]=min(late[j],cap)

    def milp_order(node_budget):
        # A MILP solution supplies only a search ordering. Reconstruct and
        # check the timestamps independently with the exact inclusive rules.
        from .frontiers import cbc_available
        if not cbc_available():
            return None
        import pulp as lp
        floors={i:tasks[i]['d_min'] for i in ids}
        cap=now+max((floors[i]*degradation_factor(old[i]['team'],now,notices) for i in ids),default=0.)+1.
        model=lp.LpProblem('mandatory_calendar',lp.LpMinimize)
        start={i:lp.LpVariable(f's{i}',early[i],late[i]) for i in ids}
        finish={i:lp.LpVariable(f'f{i}',earliest_end[i],min(cap,last_end[i])) for i in ids}
        for i in ids:
            model += finish[i]>=start[i]+floors[i]
            for k,note in enumerate(notices):
                if set(note['robots']).isdisjoint(old[i]['team']) or late[i]<note['time']:
                    continue
                d=floors[i]*note['factor']
                after=lp.LpVariable(f'd{i}_{k}',cat='Binary')
                model += start[i]<=note['time']+cap*after
                model += finish[i]>=start[i]+d*after
            for j in parents[i]:
                model += start[i]>=finish[j]
        direction={}
        for (i,j),lag in pairs.items():
            if i in parents[j]:
                model += start[j]>=finish[i]+lag
            elif j in parents[i]:
                model += start[i]>=finish[j]+lag
            else:
                b=lp.LpVariable(f'o{i}_{j}',cat='Binary')
                model += start[j]>=finish[i]+lag-(cap+lag)*(1-b)
                model += start[i]>=finish[j]+lag-(cap+lag)*b
                direction[i,j]=b
        model += 0
        # This optional hint competes with exact ordering search. Bound the
        # hint's tree, then continue the complete search if it has no solution.
        if model.solve(lp.PULP_CBC_CMD(msg=False,maxNodes=node_budget))!=lp.LpStatusOptimal:
            return None
        hint={i:dict(ps) for i,ps in parents.items()}
        for (i,j),lag in pairs.items():
            if j in parents[i] or ((i,j) in direction and direction[i,j].value()<.5):
                i,j=j,i
            hint[j][i]=lag
        return hint

    pending=[parents]
    visited=0
    while pending:
        visited+=1
        if visited in (64,2048) and len(ids)>12:
            hint=milp_order(64 if visited==64 else 32768)
            if hint is not None:
                pending.append(hint)
        order=pending.pop()
        times=earliest(order)
        if times is None:
            continue
        starts,ends=times
        forced=[]
        conflict=None
        for (i,j),lag in pairs.items():
            if i in order[j] and order[j][i]>=lag or j in order[i] and order[i][j]>=lag:
                continue
            if ends[i]+lag<=starts[j] or ends[j]+lag<=starts[i]:
                continue
            can_ij=ends[i]+lag<=math.nextafter(late[j],math.inf)
            can_ji=ends[j]+lag<=math.nextafter(late[i],math.inf)
            if not can_ij and not can_ji:
                break
            if not can_ij or not can_ji:
                a,b=(i,j) if can_ij else (j,i)
                forced.append((a,b,lag))
            elif conflict is None:
                conflict=(i,j,lag)
        else:
            if forced:
                branch={i:dict(ps) for i,ps in order.items()}
                for a,b,lag in forced:
                    branch[b][a]=lag
                pending.append(branch)
                continue
            if conflict:
                i,j,lag=conflict
                for a,b in sorted(((i,j),(j,i)),key=lambda e:(late[e[0]],tasks[e[0]]['priority'],e[0]),reverse=True):
                    branch=dict(order)
                    branch[b]=dict(order[b])
                    branch[b][a]=lag
                    pending.append(branch)
                continue
            return dict(time=now,plan=old,started=starts,
                        finished={i:t for i,t in ends.items() if t<=now},
                        running={i:dict(start=starts[i],end=t) for i,t in ends.items() if t>now},
                        execution_teams={i:old[i]['team'] for i in starts},events=[],
                        fault_announcements=list(notices))
    raise NoPrefix('mandatory public intervals cannot be ordered')
