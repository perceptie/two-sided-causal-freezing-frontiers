"""Seeded benchmark families. Task IDs index both task arrays and duration tapes."""
from __future__ import annotations

import copy
import math
import random
from .simulator import simulate, distance

TOPOLOGIES = ("random_dag", "industrial_workcell", "fork_join", "layered_merge", "spatial_warehouse")


def make_instance(seed, nrobots=8, ntasks=32, load="dense", uncertainty=True, *, topology="random_dag",
                  K=2, role_groups=None, travel_enabled=None, robot_speed=1.0, miss_fraction=0.0, degradation_events=None):
    if topology not in TOPOLOGIES or load not in ("dense", "sparse") or ntasks < 4:
        raise ValueError("invalid topology, load or task count")
    if K not in (2, 3, 4) or nrobots < K or not 0 <= miss_fraction <= 1:
        raise ValueError("invalid role count, robot count or miss fraction")
    if not math.isfinite(robot_speed) or robot_speed <= 0:
        raise ValueError("robot_speed must be finite and positive")
    if uncertainty is True:
        uncertainty = "delay_only"
    if uncertainty is False:
        uncertainty = "nominal"
    if uncertainty not in ("delay_only", "two_sided", "nominal"):
        raise ValueError("unknown duration uncertainty")
    if role_groups is None:
        role_groups = [list(range(k*nrobots//K, (k+1)*nrobots//K)) for k in range(K)]
    if len(role_groups) != K:
        raise ValueError("role_groups must have K classes")
    rng = random.Random(seed)
    width = max(2, nrobots // K)
    stations = max(2, width//2 if load == "dense" else width)
    if topology == "spatial_warehouse":
        stations = max(4, width)
    travel = topology == "spatial_warehouse" if travel_enabled is None else travel_enabled
    grid = math.ceil(math.sqrt(stations))
    coords = [(3*(s%grid), 4*(s//grid)) for s in range(stations)]
    tasks = []
    for i in range(ntasks):
        preds = []
        if topology in ("random_dag", "spatial_warehouse"):
            half = len(role_groups[0])
            if i >= half and rng.random() < (0.8 if load == "dense" else 0.45):
                earlier = range(max(0, i-2*half), i)
                count = 2 if load == "dense" and rng.random() < .35 else 1
                preds = sorted(rng.sample(earlier, min(len(earlier), count)))
        elif topology == "industrial_workcell":
            if i >= width:
                preds.append(i-width)
            if i >= 2*width and i % width == 0:
                preds.append(i-width+1)
        elif topology == "fork_join":
            branch = i % (width+2)
            if branch == width+1:
                preds = list(range(i-width, i))
            elif i:
                preds = [i-branch if branch else i-1]
        elif i >= width:
            prev = (i//width-1)*width
            preds = sorted(rng.sample(range(prev, prev+width), min(width, 3)))
        duration = rng.randint(4, 12)
        station = rng.randrange(stations)
        if topology == "industrial_workcell":
            station = 0 if i//width % 3 == 2 else (i % width) % stations
        elif topology == "fork_join" and i % (width+2) in (0, width+1):
            station = 0
        elif topology == "layered_merge":
            station = i//width % stations if i % 4 else station
        legacy = topology == "random_dag" and K == 2
        roles = list(range(K)) if legacy else sorted(rng.sample(range(K), rng.randint(1, K)))
        tasks.append(dict(id=i, priority=float(i), duration=duration, station=station,
                          required_roles=roles, preds=preds,
                          d_min=.7*duration if uncertainty == "two_sided" else duration))
    # Minimize joint finish, then max/sum cumulative robot work, then IDs.
    # At the optimal start threshold the remaining selection separates by role.
    available = [0.] * nrobots
    work = [0.] * nrobots
    previous_station = [None] * nrobots
    station_free = [0.] * stations
    finish = {}
    for t in tasks:
        station = t["station"]
        groups = [role_groups[k] for k in t["required_roles"]]
        arrivals = {r: available[r] + (distance(coords[previous_station[r]], coords[station])/robot_speed
                    if travel and previous_station[r] is not None else 0) for group in groups for r in group}
        start = max([station_free[station]] + [finish[p] for p in t["preds"]]
                    + [min(arrivals[r] for r in group) for group in groups])
        team = [min((r for r in group if arrivals[r] <= start), key=lambda r: (work[r],r)) for group in groups]
        t["team"] = team
        end = start+t["duration"]
        station_free[station] = finish[t["id"]] = end
        for r in team:
            previous_station[r] = station
            available[r] = end
            work[r] += t["duration"]
    actual = [t["duration"] for t in tasks]
    instance = dict(seed=seed, nrobots=nrobots, role_groups=role_groups, tasks=tasks, actual_durations=actual,
                    topology=topology, load=load, uncertainty=uncertainty, station_coords=coords,
                    travel_enabled=bool(travel), robot_speed=robot_speed, miss_fraction=miss_fraction)
    nominal = simulate(instance)
    order = sorted(finish, key=lambda i: (nominal["finished"][i], i))
    trigger = order[max(0, ntasks//4-1)]
    if uncertainty == "delay_only":
        for i,t in enumerate(tasks):
            if rng.random() < .35:
                actual[i] += rng.randint(1, t["duration"])
        actual[trigger] = max(actual[trigger], tasks[trigger]["duration"] + max(2, tasks[trigger]["duration"]//2))
    elif uncertainty == "two_sided":
        for i,t in enumerate(tasks):
            actual[i] = rng.uniform(t["d_min"], 1.8*t["duration"])
        actual[trigger] = max(actual[trigger], 1.3*tasks[trigger]["duration"])
    for i in rng.sample(range(ntasks), round(miss_fraction*ntasks)):
        actual[i] = tasks[i]["d_min"] * rng.uniform(.93, .99)
    if degradation_events is not None:
        instance["degradation_events"] = copy.deepcopy(degradation_events)
    realization = simulate(instance)
    instance.update(trigger_task=trigger, trigger_time=realization["finished"][trigger])
    return instance


def _family(name):
    def generate(seed, nrobots=8, ntasks=32, **options):
        return make_instance(seed, nrobots, ntasks, topology=name, **options)
    generate.__name__ = name
    return generate


random_dag, industrial_workcell, fork_join, layered_merge, spatial_warehouse = map(_family, TOPOLOGIES)


def make_degradation_instance(seed, nrobots, ntasks, topology, K):
    """Three operation-triggered permanent faults, selected on the nominal schedule only."""
    a=make_instance(seed,nrobots,ntasks,topology=topology,K=K)
    ts=a["tasks"]
    nominal=simulate(dict(a,actual_durations=[t["duration"] for t in ts]))
    order=sorted(range(ntasks),key=lambda i:(nominal["finished"][i],i))
    count=1 if nrobots<32 else 2
    targeted=set()
    specs=[]
    for q in (.15,.40,.65):
        center=math.ceil(q*ntasks)-1
        width=max(3,math.ceil(.05*ntasks))
        def options(span):
            candidates=[]
            for rank in range(max(0,center-span),min(ntasks,center+span+1)):
                i=order[rank]
                if any(spec["trigger_task"]==i for spec in specs):
                    continue
                crew=set(ts[i]["team"])-targeted
                if len(crew)<count:
                    continue
                when=nominal["finished"][i]
                load={r:sum(t["duration"] for t in ts if r in t["team"] and nominal["started"][t["id"]]>=when) for r in crew}
                robots=sorted(crew,key=lambda r:(-load[r],r))[:count]
                candidates.append((-sum(load[r] for r in robots),abs(rank-center),rank,i,robots))
            return candidates
        choices=options(width) or options(ntasks)
        if not choices:
            raise ValueError("insufficient distinct trigger participants")
        _,_,rank,i,robots=min(choices)
        targeted.update(robots)
        specs.append(dict(trigger_task=i,robots=robots,factor=2.8,binding="executing_slots",nominal_rank=rank+1))
        a["actual_durations"][i]+=max(2.,.5*ts[i]["duration"])
    a["degradation_events"]=specs
    a["trigger_task"]=specs[0]["trigger_task"]
    a["trigger_time"]=simulate(a)["finished"][a["trigger_task"]]
    return a

