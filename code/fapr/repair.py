"""Repair policies. plan_repair accepts only the public plan and A4 snapshots."""
from __future__ import annotations

import math
from .causal_bounds import graph, obs_started, public_bounds
from .frontiers import LEX, exposure, frontier_problem, solve_exact, solve_fast
from .simulator import base_plan, digest, degradation_factor, distance, phase_clock, resources, role_groups, simulate

METHODS = ("no_repair","no_lease","rescue_pause","old_edge","static_eq","causal_eq","lex_direct",
           "prec_direct","da_direct","cbba_pr_freeze","fapr_safe","fapr_risk","oracle_ref")


def select_observers(public, trigger, budget):
    owner = public["tasks"][trigger]["team"][0]
    team = public["tasks"][trigger]["team"]
    peers = sorted((r for r in range(public["nrobots"]) if r!=owner),
                   key=lambda r:(r not in team,r))
    return [owner]+peers[:budget]


def _forecast_instance(public,obs):
    # Nominal imputation is source-separated. Completed reports supply exact
    # durations; an active report supplies only its elapsed-time lower bound.
    tape = [t["duration"] for t in public["tasks"]]
    notices = public.get('fault_announcements', ())
    def multiplier(i, start):
        return degradation_factor(public['tasks'][i]['team'], start, notices) if notices else 1.
    completed = {}
    for snap in obs:
        for row in snap["active"]:
            i = row["task"]
            start = row.get("start")
            if start is None and "elapsed" in row:
                start = snap["sampled_at"] - row["elapsed"]
            if start is not None:
                elapsed = row.get("elapsed", snap["sampled_at"] - start)
                tape[i] = max(tape[i], (elapsed+1e-6)/multiplier(i,start))
        for row in snap["completed"]:
            if row.get("start") is not None:
                i = row["task"]
                completed[i] = (row["end"]-row["start"])/multiplier(i,row["start"])
    for i,d in completed.items():
        tape[i] = d
    return dict(public,actual_durations=tape)


def _score(state):
    return state["makespan"],math.fsum(state["finished"].values())


def _focus(public, forecast, trigger, eligible, limit):
    """Interleave trigger descendants, congested-station queues and critical tasks."""
    from collections import Counter
    order,succ = graph(public)
    tasks = public["tasks"]
    reachable = {trigger}
    tail = {}
    for i in order:
        if i in reachable:
            reachable.update(succ[i])
    for i in reversed(order):
        tail[i] = tasks[i]["duration"]+max((tail[j] for j in succ[i]),default=0.)
    queue = Counter(tasks[i]["station"] for i in eligible)
    critical = lambda i:(-(forecast["started"][i]+tail[i]),-tail[i],i)
    pools = [sorted(eligible & reachable,key=critical),
             sorted(eligible,key=lambda i:(-queue[tasks[i]["station"]],critical(i))),
             sorted(eligible,key=critical)]
    factors = public.get("active_degradation", {})
    if factors:
        # A permanent fault creates a new queue on every affected skill class.
        # Favor expensive pending operations, with downstream ties resolved by the critical path.
        affected = [i for i in eligible if any(factors.get(r,1)>1 for r in tasks[i]["team"])]
        affected.sort(key=lambda i: (i not in reachable, -tasks[i]["duration"] * max(factors.get(r,1) for r in tasks[i]["team"]), critical(i)))
        selected = affected[:limit]
        return list(dict.fromkeys(selected+pools[0]+pools[1]+pools[2]))[:limit]
    result = []
    for j in range(min(limit,len(eligible))):
        for pool in pools:
            if j<len(pool) and pool[j] not in result:
                result.append(pool[j])
                if len(result)==limit:
                    return result
    return result


def _neighbors(public,old,focus,start,forecast,limit):
    """Build and interleave distinct local, sequential and congestion-avoiding proposals."""
    tasks,groups = public["tasks"],role_groups(public)
    if not focus:
        return
    n = public["nrobots"]
    free,load,location = [start]*n,[0.]*n,[None]*n
    last = [-math.inf]*n
    station_free,station_load = {},{}
    for i,row in old.items():
        s,f = forecast["started"][i],forecast["finished"][i]
        station = tasks[i]["station"]
        if s<=start<f:
            station_free[station]=f
        rem = max(0.,f-max(s,start))
        station_load[station]=station_load.get(station,0.)+rem
        for r in row["team"]:
            load[r] += rem
            if s<=start and f>last[r]:
                last[r],location[r],free[r] = f,station,max(start,f)
    order,_ = graph(public)
    rank={i:j for j,i in enumerate(order)}
    coords=public.get("station_coords",{})
    def point(s):
        return coords[str(s)] if isinstance(coords,dict) and s not in coords else coords[s]
    def arrival(r,station,avail,loc):
        travel=(distance(point(loc[r]),point(station))/public["robot_speed"]
                if public.get("travel_enabled") and loc[r] is not None else 0.)
        # An idle robot has been free to travel since its last finish.
        return max(start,avail[r]+travel)
    initial=[start if t==-math.inf else t for t in last]
    factors=public.get("active_degradation",{})
    notices=public.get("fault_announcements",())
    def chain(ids,avoid,keep_priority=False,offload=False):
        avail,loc=list(initial),list(location)
        queue=dict(station_free)
        ends={}
        edit={}
        for i in sorted(ids,key=rank.get):
            task=tasks[i]; station=task["station"]
            team=[]
            for k in task.get("required_roles",range(len(groups))):
                group=groups[k]
                # A separate avoidance proposal excludes the upper load quartile
                # where the role includes multiple viable alternative robots.
                choices=sorted(group,key=lambda r:(load[r],r))[:max(1,math.ceil(.75*len(group)))] if avoid else group
                if factors:
                    original=old[i]["team"][len(team)]
                    if offload and factors.get(original,1.)==1.:
                        choices=[original]
                    else:
                        healthy=min(factors.get(r,1.) for r in group)
                        choices=[r for r in group if factors.get(r,1.)==healthy]
                r=min(choices,key=lambda r:(arrival(r,station,avail,loc),load[r],r))
                team.append(r)
            ready=max([start,queue.get(station,start)]+[ends.get(p,forecast["finished"][p]) for p in task["preds"]]
                      +[arrival(r,station,avail,loc) for r in team])
            duration=forecast["finished"][i]-forecast["started"][i]
            if notices:
                duration *= degradation_factor(team,ready,notices) / degradation_factor(old[i]["team"],forecast["started"][i],notices)
            end=ready+duration if notices else ready+forecast["finished"][i]-forecast["started"][i]
            priority=old[i]["priority"] if keep_priority else -len(tasks)+rank[i]
            edit[i]=dict(team=team,priority=priority)
            queue[station]=ends[i]=end
            for r in team:
                avail[r],loc[r]=end,station
        return edit

    edits=[]
    emitted=set()
    def add(edit):
        key=tuple(sorted((i,tuple(row["team"]),row["priority"]) for i,row in edit.items() if row!=old[i]))
        if key and key not in emitted:
            emitted.add(key)
            edits.append(edit)
    if factors:
        affected=[i for i in focus if any(factors.get(r,1.)>1 for r in old[i]["team"])]
        for k in (1,2,4,6,8,12,16):
            if k<=len(affected) or (k==16 and affected):
                add(chain(affected[:k],False,True,True))
                add(chain(affected[:k],False,False,True))
    add(chain(focus[:1],False))
    # Even a tight evaluation budget sees a chain and a congestion-aware variant.
    add(chain(focus[:min(4,len(focus))],False))
    low_contention=sorted(focus,key=lambda i:(station_load[tasks[i]["station"]],sum(load[r] for r in old[i]["team"]),rank[i]))
    add(chain(low_contention[:min(4,len(focus))],True))
    add(chain(focus[:2],False))
    for k in range(2,len(focus)+1,2):
        add(chain(focus[:k],False))
        add(chain(low_contention[:k],True))
    for i in focus:
        add(chain([i],False))
        add({i:dict(old[i],priority=-len(tasks)+rank[i])})
        add(chain([i],True,True))
    for j in range(1,len(focus)):
        add(chain(focus[j-1:j+1],True,True))
    for edit in edits[:limit]:
        yield {**old,**edit}


def _auction(public,old,pool,forecast,start):
    """Synchronous partial bundle reset. Each role auctions its released slots.

    Bidders build local ranked bundles with marginal route insertion costs.
    A full-vector max-consensus broadcast settles each bidder's winning prefix.
    From its first outbid slot onward a bidder releases its tentative suffix.
    Unreleased task assignments are fixed.
    """
    groups = role_groups(public)
    proposed = {i:dict(team=list(row["team"]),priority=row["priority"]) for i,row in old.items()}
    messages = rounds = 0
    travel = public.get("travel_enabled",False)
    coords = public.get("station_coords",{})
    def point(s):
        return coords[str(s)] if isinstance(coords,dict) and s not in coords else coords[s]
    for k,group in enumerate(groups):
        slots = {}
        for i in pool:
            roles = public["tasks"][i].get("required_roles",range(len(groups)))
            if k in roles:
                slots[i] = list(roles).index(k)
        free = {r:start for r in group}
        location = {r:None for r in group}
        for i in sorted(old,key=forecast["finished"].get):
            if i in pool:
                continue
            for r in set(old[i]["team"]) & set(group):
                if forecast["started"][i]<=start:
                    free[r] = max(free[r],forecast["finished"][i])
                    location[r] = public["tasks"][i]["station"]
        while slots:
            winners,bundles = {},{}
            for r in group:
                clock,station,previous_bid = free[r],location[r],math.inf
                open_slots = set(slots)
                bundles[r] = []
                while open_slots:
                    offers = []
                    for i in open_slots:
                        t = public["tasks"][i]
                        travel_time = (distance(point(station),point(t["station"]))/public["robot_speed"]
                                       if travel and station is not None else 0.)
                        ready = max((forecast["finished"][p] for p in t["preds"]),default=start)
                        begin=max(clock+travel_time,ready)
                        team=list(proposed[i]["team"])
                        team[slots[i]]=r
                        factor=degradation_factor(team,begin,public.get("fault_announcements",()))
                        end = begin+t["duration"]*factor
                        value = min(previous_bid,forecast["finished"][i]-end)
                        offers.append((-value,end,i))
                    negative,end,i = min(offers)
                    previous_bid,clock,station = -negative,end,public["tasks"][i]["station"]
                    open_slots.remove(i)
                    bundles[r].append((i,end))
                    winners[i] = max(winners.get(i,(-math.inf,-math.inf)),(previous_bid,-r))
            messages += len(group)*max(0,len(group)-1)
            rounds += 1
            for r,bundle in bundles.items():
                for i,end in bundle:
                    if winners[i][1]!=-r:
                        break
                    proposed[i]["team"][slots.pop(i)] = r
                    free[r] = end
                    location[r] = public["tasks"][i]["station"]
    return proposed,dict(auction_messages=messages,auction_rounds=rounds)


def plan_repair(public, obs, trigger, start, latency, method="fapr_safe", *, backend="auto",
                alpha=LEX, weights=None, neighbor_limit=24, focus_limit=12, risk_penalty=2.):
    if method not in METHODS or method=="oracle_ref":
        raise ValueError("expected an online policy")
    if "actual_durations" in public:
        raise ValueError("policy input contains hidden duration tape")
    if latency<0 or neighbor_limit<1 or focus_limit<1 or risk_penalty<0:
        raise ValueError("invalid search limits or latency")
    if any(n["time"]>start for n in public.get("fault_announcements", ())):
        raise ValueError("future fault announcement at bundle time")
    if any(s["sampled_at"]>start for s in obs):
        raise ValueError("future observation at bundle time")
    old = base_plan(public)
    clock = phase_clock(start,latency)
    prot,prepare,commit = clock["protect"],clock["prepare"],clock["commit"]
    diag = dict(input_hash=digest([public,obs,trigger,start,latency]),candidates_evaluated=0)
    if method=="no_repair":
        return old,[],diag
    nominal = _forecast_instance(public,obs)
    forecast = simulate(nominal)
    at_prot = simulate(nominal,until=prot)
    starts, _ = public_bounds(public,obs)
    seen = obs_started(obs)
    eligible = {i for i in old if i not in seen}
    if method=="fapr_safe":
        eligible = {i for i in eligible if starts[i]>prot}
    # A public forecast screens edits its own rollout could never install.
    eligible = {i for i in eligible if forecast["started"][i]>start}
    focus = _focus(public,forecast,trigger,eligible,focus_limit)
    gamma = exposure(public,forecast,prot,prepare)
    def problem(kind,proposal):
        return frontier_problem(kind,public,old,proposal,obs,prot,prepare,gamma=gamma,weights=weights,starts=starts)
    def evaluate(proposal,joint):
        changes = [i for i in old if proposal[i]!=old[i]]
        if joint:
            locks = solve_fast(**problem("da_direct",proposal),alpha=alpha).locks
            prepared = simulate(nominal,until=prepare,resume=at_prot,locks=locks)
            if any(i in prepared["started"] for i in changes):
                # Predicted abort. The unlocked continuation still incurs the
                # pre-PREPARE reservations and retains the old plan.
                state = simulate(nominal,resume=prepared)
            else:
                P = set().union(*(resources(public,old,i)|resources(public,proposal,i) for i in changes))
                arrived = simulate(nominal,until=commit,resume=prepared,locks=P|locks)
                state = simulate(nominal,resume=arrived,plan=proposal)
        else:
            # Blind nominal edit search evaluates the new plan at bundle time,
            # without simulating message delays or a protection choice.
            if any(i in at_start["started"] for i in changes):
                return (math.inf,math.inf)
            state = simulate(nominal,resume=at_start,plan=proposal)
        score,total = _score(state)
        if method=="fapr_risk":
            # Linear ramp between public earliest start and forecast start.
            race = max((min(1.,max(0.,(prot-starts[i]+1e-9)/
                        max(1e-9,forecast["started"][i]-starts[i]))) for i in changes),default=0.)
            score += risk_penalty*race
        return score,total
    if method=="cbba_pr_freeze":
        shared = resources(public,old,trigger)
        adjacent = {i for i in eligible if resources(public,old,i)&shared or trigger in public["tasks"][i]["preds"]}
        order,succ = graph(public)
        reach = {trigger}
        for i in order:
            if i in reach:
                reach.update(succ[i])
        adjacent.update(i for i in eligible if any(public.get("active_degradation",{}).get(r,1)>1 for r in old[i]["team"]))
        pool = _focus(public,forecast,trigger,adjacent | (eligible & reach),focus_limit)
        best,auction = _auction(public,old,pool,forecast,start)
        diag.update(auction,auction_pool=len(pool))
    else:
        at_start = simulate(nominal,until=start)
        best,best_score = old,_score(forecast)
        joint = method in ("fapr_safe","fapr_risk")
        for proposal in _neighbors(public,old,focus,start,forecast,neighbor_limit):
            score = evaluate(proposal,joint)
            diag["candidates_evaluated"] += 1
            if score < best_score:
                best,best_score = proposal,score
    changed = [i for i in old if best[i]!=old[i]]
    if not changed or method=="no_lease":
        return best,[],diag
    if method=="old_edge":
        locks = set().union(*(resources(public,old,i) for i in changed))
    elif method=="rescue_pause":
        # All tasks potentially pending, including unobserved tasks. Observed
        # active tasks run to completion even if a shared resource is locked.
        locks = set().union(*(resources(public,old,i) for i in set(old)-seen))
    else:
        kind = {"lex_direct":"direct","cbba_pr_freeze":"causal_eq",
                "fapr_safe":"da_direct","fapr_risk":"da_direct"}.get(method,method)
        p = problem(kind,best)
        if method=="lex_direct":
            # Among minimum resource costs, first minimize cardinality and
            # then choose the lexicographically earliest resource tuple.
            from .frontiers import canonical_cover
            locks = canonical_cover(p["edges"],p["weights"],backend)
        else:
            result = solve_exact(**p,alpha=alpha,backend=backend)
            locks = result.locks
            diag["frontier"] = result.diagnostics
    return best,sorted(locks),diag


def oracle_plan(instance,state,neighbor_limit=24,trigger=None,focus_limit=12):
    """Full-information zero-latency feasible incumbent over a bounded neighborhood."""
    from .simulator import public_instance
    old = state["plan"]
    public = public_instance(instance,old,state=state)
    baseline = simulate(instance,resume=state)
    eligible = set(old)-set(state["started"])
    focus = _focus(public,baseline,instance["trigger_task"] if trigger is None else trigger,eligible,focus_limit)
    best,value = old,_score(baseline)
    for proposal in _neighbors(public,old,focus,state["time"],baseline,neighbor_limit):
        realized = simulate(instance,resume=state,plan=proposal)
        score = _score(realized)
        if score<value:
            best,value = proposal,score
    return best


def oracle_makespan_bound(instance,state):
    """A certified lower bound on attainable makespan, hence an upper bound on improvement."""
    tasks = instance["tasks"]
    order,_ = graph(instance)
    earliest = dict(state["finished"])
    earliest.update({i:v["end"] for i,v in state["running"].items()})
    remaining = {}
    role_load = {}
    groups = role_groups(instance)
    for i in order:
        if i not in earliest:
            t = tasks[i]
            d = instance["actual_durations"][i]
            earliest[i] = max([state["time"]]+[earliest[p] for p in t["preds"]])+d
        if i not in state["finished"]:
            d = state["running"][i]["end"]-state["time"] if i in state["running"] else instance["actual_durations"][i]
            station = tasks[i]["station"]
            remaining[station] = remaining.get(station,0.)+d
            for k in tasks[i].get("required_roles",range(len(groups))):
                role_load[k] = role_load.get(k,0.)+d
    return max(list(earliest.values())+[state["time"]+d for d in remaining.values()]
               +[state["time"]+d/len(groups[k]) for k,d in role_load.items()])

