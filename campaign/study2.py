"""Matched rolling policies, factorial treatments, and seed-held-out EV fits."""
import json
import math
from statistics import mean
from common import ROOT, dump
from cohorts import instance, missions
from episode import episode
from fapr import repair, run_experiments as exp
from fapr.online_planner import calibration
from fapr.simulator import digest

FACTORS = {
    ('ST', False, False): 'st_safe_fast_nopinned',
    ('ST', True, False): 'st_pinned_safe_fast',
    ('ST', False, True): 'st_layer_task_fast_nopinned',
    ('ST', True, True): 'pinned_layered_task',
    ('2S', False, False): 'fapr_2s_safe_nopinned',
    ('2S', True, False): 'fapr_2s_safe',
    ('2S', False, True): 'fapr_2s_layered_nopinned',
    ('2S', True, True): 'fapr_2s_layered'}
POLICIES = tuple(dict.fromkeys(('st_safe','pinned_safe','layer_task_core','fapr_2s_layered_cluster',
                'fapr_2s_safe_zcal','fapr_2s_layered_zcal', *FACTORS.values())))
CAL = ('cal_fapr_risk','cal_no_lease','cal_2s_atomic','cal_2s_layered')
EV = ('ev_atomic','ev_cluster_guard','fapr_2s_ev_atomic','fapr_2s_ev_layered')
KAPPAS = (0.,5.,15.,40.,100.,math.inf)


def run_group(job):
    stage,s = job
    a, triggers = instance(s)
    rows = []
    inputs = digest(a)
    if stage == 'baseline':
        for method in repair.METHODS:
            r, result = exp.record_episode(a,triggers,method,3,focus_limit=16 if s['group']=='B' else 12)
            tx = [dict(tid=t['trigger'],bundle=t['trigger_time'],status=t['status'],locks=t['locks'],
                       changed=t.get('changed_tasks',[]),proposal_hash=digest(t['proposed_plan']))
                  for t in result['transactions']]
            rows.append(dict(s,**r,failed=r['aborts'],any_reject=r['aborts'],lock_count=r['locks'],
                             integral=r['RT_hold_all'],planning_s=r['planning_ms']/1000, transactions=tx))
    else:
        methods = POLICIES if stage=='policies' else CAL if stage=='cal' else EV
        for m in methods:
            if stage=='ev':
                fits=json.loads((ROOT/'calibration.json').read_text())
                code = ('two_' if '2s_' in m else 'st_') + ('cluster' if 'cluster' in m else 'task' if 'layered' in m else 'atomic')
                fold=fits[s['group']][str(s['seed'])][code]
                assert s['seed'] not in fold['training_seeds'] and len(fold['training_seeds'])==9
                cache={}
                for k in KAPPAS:
                    rows.append(episode(a,triggers,s,m,k,fold['bins'],memo=cache))
            else:
                rows.append(episode(a,triggers,s,m))
    for r in rows:
        r.update(instance_hash=inputs, designated_triggers=triggers)
    dump(ROOT/stage/(s['mission']+'.json'), rows)


def fit_folds():
    samples = []
    for path in sorted((ROOT/'cal').glob('*.json')):
        for row in json.loads(path.read_text()):
            for tr in row['transactions']:
                for mode,(x,y) in tr.get('cal_labels',{}).items():
                    samples.append(dict(group=row['group'],seed=row['seed'],mission=row['mission'],tid=tr['tid'],
                                        behavior=row['method'],bundle_hash=tr['bundle_hash'],margin=x,label=y,
                                        mode=('two_' if '2s_' in row['method'] else 'st_')+mode))
    dump(ROOT/'calibration_samples.json',samples)
    models={}
    for g in ('A','B'):
        seeds=sorted({s['seed'] for s in missions() if s['group']==g})
        models[g]={}
        for seed in seeds:
            models[g][seed]={}
            for mode in ('st_atomic','st_cluster','two_atomic','two_task'):
                local=[r for r in samples if r['group']==g and r['mode']==mode]
                train=[r for r in local if r['seed']!=seed]
                test=[r for r in local if r['seed']==seed]
                bins=calibration([(r['margin'],r['label']) for r in train])
                models[g][seed][mode]=dict(bins=bins,training_seeds=[k for k in seeds if k!=seed],
                        n_train=len(train), n_test=len(test),events=sum(r['label'] for r in train),
                        heldout_brier=mean((bins[min(4,int(r['margin']*5))]-r['label'])**2 for r in test) if test else None)
    dump(ROOT/'calibration.json',models)
