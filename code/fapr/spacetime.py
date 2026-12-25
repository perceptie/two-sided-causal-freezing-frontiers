"""Old-plan admission lower bounds using only certified observations in the current epoch."""
from collections import defaultdict
from .causal_bounds import graph, obs_started, public_bounds
from .simulator import degradation_factor, distance
from ._public_evidence import validate_evidence


def compute_spacetime_bounds(public, observations):
    """Return start/finish floors, including ordered occupancy and metric travel.

    An observed admission that precedes a certified start on a shared unary
    resource gives ST1 (finish before admission). A shared robot also has
    to traverse the station distance, even with intermediate visits (ST2).
    """
    observations = tuple(observations)
    now = public.get('decision_time', max((s['sampled_at'] for s in observations), default=0.))
    validate_evidence(public, observations, now)
    tasks = public['tasks']
    starts, finishes = public_bounds(public, observations)
    seen = obs_started(observations)
    # For an observed start, occupancy order follows from s_j >= start_k:
    # two distinct tasks cannot simultaneously hold the same unary resource.
    anchors = {}
    for snap in observations:
        for row in snap['active'] + snap['completed']:
            if row.get('start') is not None:
                anchors[row['task']] = row['start']
    order, _ = graph(public)
    by_resource = defaultdict(set)
    for k in anchors:
        for r in tasks[k]['team']:
            by_resource['r', r].add(k)
        by_resource['s', tasks[k]['station']].add(k)
    travel = public.get('travel_enabled', False)
    points = public.get('station_coords', {})
    def point(s):
        return points[str(s)] if isinstance(points, dict) and s not in points else points[s]
    notices = public.get('fault_announcements', ())
    for j in order:
        if j in seen:
            # The reported start is pinned, and reported finish/elapsed already
            # strengthens its floor. No order inference changes an observed start.
            continue
        t = tasks[j]
        start = max([starts[j]] + [finishes[p] for p in t['preds']])
        robot_anchors = set().union(*(by_resource['r', r] for r in t['team']))
        overlaps = robot_anchors | by_resource['s', t['station']]
        # Earlier starts activated by later iterations can only unlock anchors
        # later in this sorted list. This scan is the local least fixed point.
        for k in sorted(overlaps, key=lambda k: (anchors[k], k)):
            if anchors[k] > start:
                break
            tau = 0.
            if travel and k in robot_anchors:
                tau = distance(point(tasks[k]['station']), point(t['station'])) / public['robot_speed']
            start = max(start, finishes[k] + tau)
        starts[j] = start
        mult = degradation_factor(t['team'], start, notices) if notices else 1.
        finishes[j] = max(finishes[j], start + t.get('d_min', t['duration']) * mult)
    return starts, finishes
