"""Public two-sided envelope for the frozen dispatcher.

The A4 caller supplies decision_time separately from activation and records the
last release of a lease or installation as wc_epoch. Since admitted jobs cannot
change team, their resource order and all precedence arcs survive epoch changes.
The first robot visit is free in FAPR. For explicit initial stations, a first
arrival competes with every possible intermediate visit.
"""
import heapq
import math
from collections import defaultdict
from functools import lru_cache

from .causal_bounds import graph, obs_started, public_bounds
from .simulator import degradation_factor, distance
from ._public_evidence import validate_evidence


def prune_doomed_units(groups, must_start):
    """Keep only units disjoint from WC-Z, before solving for any leases.

    Use a single unit for an atomic proposal. If any edited row is already
    admitted at activation, even locking every old resource comes too late.
    """
    return [g for g in groups if must_start.isdisjoint(g)]


def energy(jobs):
    # Preemptive single-resource relaxation with release times and exit lags.
    released = sorted(jobs, reverse=True)
    ready = []
    now = result = 0.
    while released or ready:
        if not ready:
            now = max(now, released[-1][0])
        while released and released[-1][0] <= now:
            _, duration, tail = released.pop()
            heapq.heappush(ready, (-tail, duration))
        neg_tail, duration = heapq.heappop(ready)
        gap = released[-1][0] - now if released else math.inf
        if duration <= gap:
            now += duration
            result = max(result, now - neg_tail)
        else:
            now = released[-1][0]
            heapq.heappush(ready, (neg_tail, duration - gap))
    return result


def compute_twosided_bounds(public, obs, a=None, d_max_mode='unbounded',
                            history_mode='full', use_jps=True):
    """Close old-plan lower and upper bounds through lease activation `a`.

    `starts` and `finishes` are lower bounds. A finite `start_upper`
    certifies admission by that timestamp. `must_start` (WC-Z) contains
    admissions through the inclusive activation dispatch. Intersecting it
    with proposed edits (DOOM) rules out an atomic installation before
    selecting any lease. Bounded mode requires a valid public duration cap.
    """
    obs = tuple(obs)
    now = public.get('decision_time', max((v['sampled_at'] for v in obs), default=0.))
    validate_evidence(public, obs, now)
    a = now if a is None else a
    if not (0 <= now <= a < math.inf):
        raise ValueError('future observation or invalid activation')
    if history_mode not in ('trigger_only', 'full') or d_max_mode not in ('bounded', 'unbounded'):
        raise ValueError('unknown envelope mode')
    notices = public.get('fault_announcements', ())
    epoch = now if history_mode == 'trigger_only' else public.get('wc_epoch', 0.)
    tasks = public['tasks']
    n = len(tasks)
    lower, finish = public_bounds(public, obs)
    seen = obs_started(obs)
    obs_s, obs_f = [math.inf]*n, [math.inf]*n
    for snap in obs:
        for kind in ('active', 'completed'):
            for row in snap[kind]:
                i = row['task']
                default = snap['sampled_at'] if kind == 'active' else row['end']-tasks[i]['d_min']
                start = row.get('start')
                obs_s[i] = min(obs_s[i], default if start is None else start)
                if kind == 'completed':
                    obs_f[i] = min(obs_f[i], row['end'])
    if history_mode == 'full':
        for i,upper in public.get('prior_start_upper', {}).items():
            obs_s[int(i)] = min(obs_s[int(i)], upper)
    for note in notices:
        i = note['trigger_task']
        obs_f[i] = min(obs_f[i], note['time'])
        obs_s[i] = min(obs_s[i], note['time']-tasks[i]['d_min'])
        finish[i] = max(finish[i], note['time'])

    ids = range(n)
    station = [t['station'] for t in tasks]
    team = [tuple(t['team']) for t in tasks]
    uses = [(*team[j], ('s', station[j])) for j in ids]
    index = defaultdict(set)
    for j in ids:
        for r in uses[j]:
            index[r].add(j)
    competing = [sorted(set().union(*(index[r] for r in uses[j]))-{j}) for j in ids]
    coord = public.get('station_coords', {})
    def point(s):
        return coord[str(s)] if isinstance(coord, dict) and s not in coord else coord[s]

    @lru_cache(None)
    def travel(i, j):
        if not public.get('travel_enabled', False) or i == j:
            return 0.
        return distance(point(i), point(j)) / public.get('robot_speed', 1.)

    lag = [{k: travel(station[k], station[j]) for k in competing[j]} for j in ids]
    priority = [(t['priority'], j) for j,t in enumerate(tasks)]
    duration = [t.get('d_min', t['duration']) for t in tasks]
    cap = [math.inf]*n
    if d_max_mode == 'bounded':
        for j,t in enumerate(tasks):
            if 'd_max' in t:
                cap[j] = t['d_max']
            elif 'd_max_mult' in public:
                cap[j] = public['d_max_mult'] * t['duration']
            else:
                raise ValueError('bounded mode needs explicit d_max or d_max_mult')
            if cap[j] < duration[j] or math.isnan(cap[j]):
                raise ValueError('invalid duration upper bound')
    factors = [degradation_factor(team[j], now, notices) for j in ids]
    parents = [{p:0. for p in t['preds']} for t in tasks]
    initial = public.get('initial_robot_stations', {})
    first = [{r: (math.inf if history_mode == 'trigger_only' else
                  travel(initial.get(r, initial.get(str(r), station[j])), station[j]))
              for r in team[j]} for j in ids]
    feedback = set()
    lifted = set()
    iterations = 0

    _, original_succ = graph(public)
    past = [0]*n
    service = [0.]*n
    dirty = set(ids)
    cached_energy = lru_cache(maxsize=8192)(energy)

    def propagate():
        """Propagate lower bounds along certified precedence/resource arcs (Φ)."""
        order, successors = graph({'tasks':[{'id':j, 'preds':ps} for j,ps in enumerate(parents)]})
        changed = set()
        for j in order:
            if j not in dirty:
                continue
            # Any modified ancestor can affect JPS even when the intermediate
            # node's own lower bound stays unchanged.
            dirty.update(successors[j])
            previous = past[j], lower[j], finish[j]
            s = lower[j]
            for i,tau in parents[j].items():
                past[j] |= past[i] | (1 << i)
                s = max(s, finish[i] + tau)
            if use_jps and past[j]:
                queues = defaultdict(list)
                bits = past[j]
                while bits:
                    bit = bits & -bits
                    i = bit.bit_length()-1
                    bits ^= bit
                    row = (lower[i], service[i], lag[j].get(i, 0.))
                    for r in uses[i]:
                        queues[r].append(row)
                before = s
                for queue in queues.values():
                    if len(queue) == 1:
                        release, d, tail = queue[0]
                        s = max(s, release+d+tail)
                    elif max(v[0]+v[2] for v in queue)+sum(v[1] for v in queue)+max(v[2] for v in queue) > s:
                        # Round only a computed energy relaxation downwards.
                        value = cached_energy(tuple(queue))
                        s = max(s, value - 4*len(queue)*math.ulp(value))
                if s > before + 1e-9:
                    lifted.add(j)
            lower[j] = s
            service[j] = duration[j] * (degradation_factor(team[j], s, notices) if notices else 1.)
            finish[j] = max(finish[j], s + service[j])
            if previous != (past[j], lower[j], finish[j]):
                changed.add(j)
        dirty.clear()
        return changed

    B = obs_s.copy()

    def finish_upper(i):
        if B[i] <= now or public.get('fault_free_until', -1) >= a:
            return min(obs_f[i], B[i]+cap[i]*factors[i])
        return obs_f[i]

    Q = [finish_upper(i) for i in ids]

    def upper(pending):
        # Jacobi waves preserve the reference's inclusive dispatch and tie rules.
        changed = set()
        while pending:
            updates = {}
            for j in pending:
                if B[j] <= epoch or (lower[j] > a and all(Q[p] > a for p in tasks[j]['preds'])
                                      and tasks[j]['preds']):
                    continue
                t = max([epoch]+[Q[p] for p in tasks[j]['preds']])
                for r, arrival in first[j].items():
                    if arrival:
                        previous = min((Q[k] for k in index[r] if k != j), default=math.inf)
                        t = max(t, min(arrival, previous))
                while t < B[j] and t <= a:
                    req = t
                    for k in competing[j]:
                        rank_tie = lower[k] == t and priority[k] > priority[j] and (epoch == 0 or t > epoch)
                        if (past[k] >> j) & 1 or lower[k] > t or rank_tie:
                            continue
                        req = max(req, Q[k]+lag[j][k])
                        if req > a:
                            break
                    if req == t:
                        updates[j] = t
                        break
                    t = req
            pending = set()
            for k, stamp in updates.items():
                B[k] = stamp
                changed.add(k)
                q = finish_upper(k)
                if q != Q[k]:
                    Q[k] = q
                    pending.update(competing[k])
                    pending.update(original_succ[k])
        return changed

    for coupled in (False, True):
        first_wave = True
        while True:
            iterations += 1
            changed = propagate()
            if first_wave:
                targets = set(ids)
            else:
                targets = changed.copy()
            if coupled:
                pending = set(ids) if first_wave else {j for k in changed for j in competing[k]}
                for k in upper(pending):
                    targets.update(competing[k])
            first_wave = False
            for j in sorted(targets):
                for k,tau in lag[j].items():
                    if parents[j].get(k, -1) >= tau:
                        continue
                    inherited = (past[j] >> k) & 1
                    if inherited or finish[j]+tau > B[k]+1e-10:
                        # A zero-lag transitive arc is already enforced by its path.
                        if inherited and not tau:
                            continue
                        parents[j][k] = tau
                        dirty.add(j)
                        if coupled and not inherited and finish[j]+tau <= obs_s[k]+1e-10:
                            feedback.add((k,j))
            if not dirty:
                break
            if iterations > n*n+3:
                raise AssertionError('ST2 closure did not converge')
    Z = {i for i in ids if B[i] <= a}
    return dict(starts=lower, finishes=finish, start_upper=B, must_start=Z,
                obs_started=seen, unobs_must_start=Z-seen,
                doom_check=lambda changed: set(changed) & Z, feedback_arcs=len(feedback),
                feedback_edges=sorted(feedback), jps_lifts=len(lifted), iterations=iterations)


def cap_excess(public, obs):
    notices = public.get('fault_announcements', ())
    count = 0
    for snap in obs:
        for kind in ('active','completed'):
            for row in snap[kind]:
                start = row.get('start')
                if start is None:
                    continue
                end = row['end'] if kind == 'completed' else snap['sampled_at']
                task = public['tasks'][row['task']]
                cap = task.get('d_max', task['duration']*public.get('d_max_mult',1.8))
                count += end-start > cap*degradation_factor(task['team'],start,notices)+1e-8
    return count


def guarded_bounds(public, obs, activation):
    excess = cap_excess(public, obs)
    cycle = 0
    try:
        raw = compute_twosided_bounds(public, obs, activation, 'bounded')
    except ValueError as err:
        if 'acyclic' not in str(err):
            raise
        cycle = 1
    if cycle or excess:
        raw = compute_twosided_bounds(public, obs, activation)
    return raw, excess, cycle
