"""Online rolling replay. Private audit rollouts only run after irrevocable policy decisions."""
import math
import time
from fapr import online_planner
from fapr.causal_bounds import precedence_minimal_changed
from fapr.planner_timing import PlannerTimes
from unittest.mock import patch
from fapr import repair
from fapr.causal_bounds import public_bounds, obs_started
from fapr.simulator import simulate, observe, public_instance, digest, base_plan, phase_clock
from fapr.frontiers import exposure
from fapr.partial_commit import transaction, units, conflict_closed
from fapr.online_planner import select, risk_margin, cover
from fapr.spacetime import compute_spacetime_bounds


def episode(a,ids,s,method,kappa=0.,cal=None,gamma=0.,memo=None,capture=False):
    state=simulate(a,until=0); todo=set(ids); cache=[]; tx=[]; elapsed_plan=0.
    lat=s.get('latency',3); cap=16 if s['group']=='B' else 12
    last_release=0.
    prior_upper={}
    while todo:
        todo-=state['finished'].keys()
        if not todo: break
        state=simulate(a,resume=state,stop_on=todo)
        tid=min(todo.intersection(state['finished']));todo.remove(tid); now=state['time']
        public=public_instance(a,state['plan'],state=state);old=base_plan(public)
        if '2s_' in method:
            public.update(decision_time=now,wc_epoch=last_release,prior_start_upper=dict(prior_upper))
            if s.get('duration_mode')=='bounded':
                public.update(duration_mode='bounded',d_max_mult=1.8,fault_free_until=now+lat)
        owners=repair.select_observers(public,tid,2);obs=cache+[observe(a,state,owners[0])]
        rounds=[[r] for r in owners[1:]]+[[]]*(4-len(owners[1:]))
        # Keep safety audits and performance instrumentation outside timed decisions.
        bounds,finish=compute_spacetime_bounds(public,obs); orig=public_bounds(public,obs)[0]
        seen=obs_started(obs);safe={i for i in old if i not in seen and bounds[i]>now+lat}
        added=sum(i in safe and orig[i]<=now+lat for i in old)
        times = PlannerTimes()
        tic=time.perf_counter()
        with times.instrument(online_planner, repair):
            if method in ('st_causal_eq','st_safe','full_safe','cal_no_lease','cal_fapr_risk','frozen_causal'):
                code={'st_causal_eq':'causal_eq','st_safe':'fapr_safe','full_safe':'fapr_safe',
                      'cal_no_lease':'no_lease','cal_fapr_risk':'fapr_risk','frozen_causal':'causal_eq'}[method]
                with patch.object(repair,'public_bounds',times.wrap('closure_s',compute_spacetime_bounds if method.startswith('st_') else public_bounds)):
                    proposal,L,_=repair.plan_repair(public,obs,tid,now,lat,code,focus_limit=cap)
                groups=units(public,old,proposal,'atomic');safe_plan=safe
                diag=dict(pin_attempt=0,pin_success=0,pin_reason='',withdrawn=0,margin=0.)
            else:
                try:
                    proposal,L,groups,safe_plan,diag=select(public,obs,tid,now,lat,method,cap,kappa,cal,memo,capture=capture)
                except ValueError as err:
                    if not s.get('allow_misspecification') or 'acyclic' not in str(err):
                        raise
                    # Inconsistent public order proofs under a misspecified model:
                    # abstain at this epoch and preserve the failure in the raw row.
                    proposal,L,groups,safe_plan=old,frozenset(),[],set()
                    diag=dict(pin_attempt=0,pin_success=0,pin_reason='',withdrawn=0,margin=0.,
                              prior_start_upper={},doom_proposals=[],inconsistency=str(err))
        seconds=time.perf_counter()-tic
        diag.update(recert_rechecks=0, recert_trimmed=0, recert_abstained=0)
        if method.endswith('_recert'):
            lower = diag.pop('recert_lower')
            proposal,L,groups,safe_plan,checks=online_planner.recertify_core(
                public,old,proposal,L,groups,safe_plan,lower,now+lat,gamma,
                lambda: time.perf_counter()-tic)
            seconds=checks.pop('planning_seconds')
            diag.update(checks)
            core=safe_plan
            diag['selected_core'] = sorted(core)
        diag['effective_activation'] = now+lat+gamma*seconds
        diag.update(times.values, total_s=seconds)
        elapsed_plan+=seconds
        if method in ('cal_no_lease','cal_fapr_risk'):
            forecast=simulate(repair._forecast_instance(public,obs))
            diag['margin']=risk_margin(set().union(*groups),bounds,forecast,now+lat)
            # Label the very same candidate under the target protocol's leases
            # on its training tape, independently of the behavior policy outcome.
            clock=phase_clock(now,lat);aa,bb=clock['protect'],clock['prepare']
            gamma_ex=exposure(public,forecast,aa,bb)
            labels={}
            for mode in ('atomic','cluster'):
                sub,_=conflict_closed(public,old,proposal,safe,mode)
                us=units(public,old,sub,mode); changed=set().union(*us)
                if not changed or not changed-safe:continue
                ll=cover(public,old,sub,obs,aa,bb,gamma_ex,bounds,safe,mode,mode=='cluster',True)
                pre=simulate(a,resume=state,until=aa)
                val=simulate(a,resume=pre,until=bb,locks=ll)
                labels[mode]=(risk_margin(changed,bounds,forecast,aa),int(bool(changed & val['started'].keys())))
            diag['cal_labels']=labels
        # Test all lower bounds against the no-further-repair continuation of the
        # actual installed plan. This truth is never passed into select().
        if method in ('st_causal_eq','st_safe'):
            truth=simulate(a,resume=state)
            bad=sum(x>truth['started'][i]+1e-8 or finish[i]>truth['finished'][i]+1e-8 for i,x in enumerate(bounds))
            if bad and not s.get('allow_misspecification'): raise AssertionError(('unsound',s,tid,bad))
            diag['realized_lb_violations']=bad
        if '2s_' in method:
            aa=phase_clock(now,lat)['protect']
            past=simulate(a,resume=state,until=aa)
            caps=diag.pop('prior_start_upper')
            diag['z_false_positives']=sorted(i for i in caps if i not in past['started'])
            diag['doom_false_positives']=sum(not set(p['doomed'])<=past['started'].keys() for p in diag['doom_proposals'])
            prior_upper.update(caps)
            if not s.get('allow_misspecification') and (diag['z_false_positives'] or diag['doom_false_positives']):
                raise AssertionError(('closed-loop Z',s,tid,diag['z_false_positives']))
            if capture:
                from fapr.simulator import transaction as old_transaction,resources
                counterfactuals=[]
                for pr in diag['doom_proposals'][:1]:
                    prop={**old,**pr['edits']}
                    lease=set().union(*(resources(public,old,i) for i in pr['changed']))
                    old_end,counter=old_transaction(a,state,prop,lease,lat,finish=True)
                    counterfactuals.append(dict(proposal=pr,old_edge=sorted(lease),receipt=counter,
                                                actual_events=old_end['events']))
                diag['forensic']=dict(public=public,observations=obs,start_upper=caps,
                                      activated_starts=past['started'],chosen_locks=sorted(L),
                                      old_edge_counterfactuals=counterfactuals,
                                      actual_prefix_events=state['events'])
        state,row=transaction(a,state,proposal,L,groups,safe_plan,lat,rounds,gamma*seconds)
        if method.endswith('_recert') and row['core'] != row['core_accepted']:
            raise AssertionError(('recertified core rejected', s, tid, row))
        if row['accepted'] or L:
            last_release=state['time']
        if method.startswith('cal_2s') and diag['cal_risky']:
            diag['cal_labels']={diag['cal_protocol']:(diag['margin'],row['any_reject'])}
        cache=[] if row['accepted'] else obs+row['transcript']
        row.pop('transcript')
        tx.append(dict(row,**diag,tid=tid,bundle=now,planning=seconds,safe_pool_st=len(safe),added=added,
                       added_edited=sum(i in safe and orig[i]<=now+lat for g in groups for i in g),
                       audited_tasks=len(old) if method in ('st_causal_eq','st_safe') else 0,
                       # This hash is public and lets cross-kappa trajectories be matched.
                       bundle_hash=digest([public,obs,tid,now,lat])))
    final=simulate(a,resume=state)
    sums={key:sum(r[key] for r in tx) for key in ('core','core_accepted','accepted','edited','lock_count',
          'partial','failed','unit_failures','units','any_reject','integral','pin_attempt','pin_success','added',
          'added_edited','audited_tasks','safe_pool_st','withdrawn','recert_rechecks','recert_trimmed','recert_abstained',
          'closure_s','calendar_s','rollout_s','frontier_s','total_s')}
    return dict(group=s['group'],mission=s['mission'],seed=s['seed'],scale=s['scale'],topology=s['topology'],
                method=method,kappa='inf' if math.isinf(kappa) else kappa,gamma=gamma,makespan=final['makespan'],
                trace_hash=digest(final['events']),attempts=sum(r['edited']>0 for r in tx),
                serviced=len(tx),planning_s=elapsed_plan,**sums,transactions=tx,
                **({'events':final['events'],'instance_hash':digest(a)} if capture else {}))
