"""Evaluate the A4 decision against the independent, undisclosed execution tape."""
import argparse
import csv
import json
import hashlib
from common import managed_map
from pathlib import Path
from cohorts import missions, instance
from fapr.repair import select_observers
from fapr.simulator import simulate, observe, public_instance, digest
from fapr.twosided import compute_twosided_bounds
from common import dump


def audit(item):
    spec, shock = item
    a, triggers = instance(spec)
    if shock:
        a['actual_durations'] = [4*t['duration'] for t in a['tasks']]
    truth = simulate(a)
    cache = []
    rows = []
    for tid in sorted(triggers, key=truth['finished'].get):
        at = truth['finished'][tid]
        s = simulate(a, until=at)
        p = dict(public_instance(a,s['plan'],state=s), decision_time=at)
        owners = select_observers(p,tid,2)
        obs = cache + [observe(a,s,owners[0])]
        activation = at+3
        e = compute_twosided_bounds(p,obs,activation)
        errors = [v for j,lo in enumerate(e['starts']) for v in
                  (lo-truth['started'][j], e['finishes'][j]-truth['finished'][j])]
        actual = {j for j,t in truth['started'].items() if t<=activation}
        ids = set(range(len(p['tasks'])))
        # Singleton candidates exhaust the membership test for any edit bundle.
        false_doom = [j for j in ids if e['doom_check']({j}) and j not in actual]
        rows.append(dict(mission=spec['mission'],group=spec['group'],seed=spec['seed'],shock=shock,
                         tape_hash=digest(a),trigger=tid,time=at,n=len(ids),lb_violations=sum(v>1e-8 for v in errors),
                         max_excess=max(0.,max(errors)),must_start_false_positives=len(e['must_start']-actual),
                         doom_false_positives=len(false_doom),unobs_Z=len(e['unobs_must_start']),
                         feedback_arcs=e['feedback_arcs'],jps_lifts=e['jps_lifts'],iterations=e['iterations']))
        nxt=min((truth['finished'][j] for j in triggers if truth['finished'][j]>at),default=float('inf'))
        cache=obs+[observe(a,simulate(a,until=at+3*k),r) for k,r in enumerate(owners[1:],1) if at+3*k<=nxt]
    return rows


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--workers',type=int,required=True)
    workers=parser.parse_args().workers
    normal=list(missions())
    stress=[s for s in normal if (s['seed']-1)%10 in (0,1)]
    assert len(normal)==200 and len(stress)==40
    root=Path('results');root.mkdir(exist_ok=True)
    rows=[r for block in managed_map(audit,[(s,False) for s in normal]+[(s,True) for s in stress],workers) for r in block]
    rows.sort(key=lambda r:(r['shock'],r['group'],r['mission'],r['time'],r['trigger']))
    with (root/'soundness_2s.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    receipt={}
    for name,shock,N in [('nominal',False,200),('shock_4x',True,40)]:
        sub=[r for r in rows if r['shock']==shock]
        receipt[name]=dict(missions=len({r['mission'] for r in sub}),observations=len(sub),
                           task_start_finish_pairs=sum(r['n'] for r in sub),
                           max_excess=max(r['max_excess'] for r in sub),
                           **{k:sum(r[k] for r in sub) for k in ('lb_violations','must_start_false_positives','doom_false_positives')})
        assert receipt[name]['missions']==N
    assert receipt['nominal']['observations']==700 and receipt['nominal']['task_start_finish_pairs']==105000
    passed=all(r[k]==0 for r in receipt.values() for k in ('lb_violations','must_start_false_positives','doom_false_positives'))
    receipt.update(passed=passed,workers=workers,duration_mode='unbounded',use_jps=True,
                   envelope_sha256=hashlib.sha256(Path(__import__('fapr.twosided', fromlist=['']).__file__).read_bytes()).hexdigest())
    dump(root/('soundness_2s_pass.json' if passed else 'soundness_2s_failed.json'),receipt)
    print(json.dumps(receipt),flush=True)
    if not passed: raise SystemExit(1)
