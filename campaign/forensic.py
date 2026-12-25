"""Rank complete B epochs by independently verifiable evidence, then replay one."""
import json
from rolling_batch import gate
from common import ROOT,dump
from episode import episode
from cohorts import missions,instance
from fapr.pinned_rollout import pinned_checkpoint,NoPrefix
from fapr.simulator import digest

from fapr.twosided import compute_twosided_bounds
from fapr.spacetime import compute_spacetime_bounds


def extract():
    gate()
    choices=[]
    for f in sorted((ROOT/'policies').glob('*.json')):
        for row in json.loads(f.read_text()):
            if row['group']!='B' or row['method']!='fapr_2s_layered':
                continue
            for i,tr in enumerate(row['transactions']):
                partial=bool(tr['partial'] and tr['core'] and tr['core']==tr['core_accepted'])
                doom=bool(tr['doom_proposals'])
                feedback=bool(tr['feedback_arcs'] and tr['unobs_Z'])
                if partial or doom or feedback:
                    choices.append((int(partial)+int(doom)+int(feedback),partial,doom,feedback,
                                    row['mission'],i,row['trace_hash'],tr['bundle_hash']))
    if not choices:
        raise ValueError('No qualifying mechanism event on the prespecified cohort')
    _,partial,doom,feedback,mission,i,trace,bundle=sorted(choices,key=lambda v:(-v[0],-v[1],-v[2],-v[3],v[4],v[5]))[0]
    s=next(s for s in missions() if s['group']=='B' and s['mission']==mission)
    a,ts=instance(s)
    row=episode(a,ts,s,'fapr_2s_layered',capture=True)
    tr=row['transactions'][i]
    assert row['trace_hash']==trace and tr['bundle_hash']==bundle
    fx=tr['forensic']
    aa=tr['bundle']+s['latency']
    e=compute_twosided_bounds(fx['public'],fx['observations'],aa)
    st=compute_spacetime_bounds(fx['public'],fx['observations'])[0]
    fx['lower_bounds_2s']=e['starts']
    fx['finish_bounds_2s']=e['finishes']
    fx['lower_bounds_st']=st
    fx['feedback_edges']=[dict(source=k,target=j,source_start_upper=e['start_upper'][k],
                               source_observed=k in e['obs_started'],st_target=st[j],two_sided_target=e['starts'][j])
                          for k,j in e['feedback_edges']]
    for label, upper in [('pinned',None),('z_aware',e['start_upper'])]:
        try:
            cp=pinned_checkpoint(fx['public'],fx['observations'],tr['bundle'],must_start_upper=upper)
            required={i for i,u in enumerate(e['start_upper']) if u<=tr['bundle']}
            fx[label]=dict(feasible=True,missing=sorted(required-cp['started'].keys()),started=cp['started'])
            if upper is not None:
                assert not fx[label]['missing'] and all(cp['started'][i]<=upper[i] for i in required)
        except NoPrefix as err:
            fx[label]=dict(feasible=False,reason=str(err))
    assert len(tr['candidate_screen'])==24
    assert row['trace_hash']==digest(row['events'])
    assert tr['bundle_hash']==digest([fx['public'],fx['observations'],tr['tid'],tr['bundle'],s['latency']])
    counter=fx['old_edge_counterfactuals'][0]
    assert counter['receipt']['trace_sha256']==digest(counter['actual_events'])
    digests=dict(instance=digest(a),episode_events=digest(row['events']),public_bundle=tr['bundle_hash'],
                 counterfactual_events=digest(counter['actual_events']))
    assert row['instance_hash']==digests['instance']
    if doom:
        assert fx['old_edge_counterfactuals'][0]['receipt']['status']=='ABORTED'
    if partial:
        assert set(tr['selected_core']).isdisjoint(tr['actual_rejected'])
    return dict(verified_sha256=digests,mission=mission,epoch_index=i,trigger=tr['tid'],method=row['method'],eligible_epochs=len(choices),
                evidence=dict(core_kept_on_partial=partial,old_edge_would_abort=doom,
                              unobserved_Z_and_feedback=feedback),
                selection='Maximize number of three criteria, then partial, DOOM, feedback, mission ID and epoch index.',
                complete_episode=row)


if __name__=='__main__':
    dump(ROOT/'study6_forensic_case.json',extract())
