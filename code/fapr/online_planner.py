"""Matched 24-neighbor public policies, with separate fast selection and final exact frontier."""
from collections import defaultdict
import math
from fapr import repair
from fapr.causal_bounds import obs_started, precedence_minimal_changed
from fapr.frontiers import LEX, frontier_problem, exposure, solve_fast, solve_exact
from fapr.simulator import base_plan, phase_clock, simulate, resources
from .conditional_rollout import conditional_simulate
from fapr.partial_commit import units, conflict_closed, survivors
from fapr.pinned_rollout import pinned_checkpoint, NoPrefix
from fapr.spacetime import compute_spacetime_bounds
from fapr.twosided import compute_twosided_bounds
from fapr.pd_split import solve_fast_hybrid


def risk_margin(changed,starts,forecast,a):
    return max((min(1.,max(0.,(a-starts[i]+1e-9)/
                max(1e-9,forecast['started'][i]-starts[i]))) for i in changed),default=0.)


def calibration(samples):
    # Isotonic posterior means in five prespecified margin bins. Two
    # pseudo-observations centered on the bin midpoint stabilize empty bins.
    bins=[[2.,2*(k+.5)/5,[k]] for k in range(5)]
    for x,y in samples:
        k=min(4,int(x*5)); bins[k][0]+=1;bins[k][1]+=y
    pools=[]
    for w,y,idx in bins:
        pools.append([w,y,idx])
        while len(pools)>1 and pools[-1][1]/pools[-1][0]<pools[-2][1]/pools[-2][0]:
            b=pools.pop(); h=pools[-1];h[0]+=b[0];h[1]+=b[1];h[2]+=b[2]
    result=[0.]*5
    for w,y,ids in pools:
        for i in ids: result[i]=y/w
    return result


def cover(public,old,proposal,obs,a,b,gamma,starts,safe,mode,guarded,exact,hybrid=False):
    changed={i for i in old if old[i]!=proposal[i]}
    pr=frontier_problem('da_direct',public,old,proposal,obs,a,b,gamma=gamma,starts=starts)
    alpha=LEX
    if mode != 'atomic':
        core=precedence_minimal_changed(public,changed & safe)
        pr['edges']=[resources(public,old,i) for i in sorted(core)]
        alpha=.1
        if guarded:
            # A private dummy buys omission of one risky minimal edge for
            # two unit lock prices. Non-dummy choices pay 0.1 x exposure.
            for i in sorted(precedence_minimal_changed(public,changed-safe)):
                proxy=f'omit{i}';pr['weights'][proxy]=2.
                pr['edges'].append(resources(public,old,i)|{proxy})
    if hybrid and not exact:
        locks=solve_fast_hybrid(**pr,alpha=alpha)[0]
    else:
        locks=(solve_exact if exact else solve_fast)(**pr,alpha=alpha).locks
    return frozenset(r for r in locks if not r.startswith('omit'))


def select(public,obs,tid,t,lat,method,focus_limit,kappa=0.,cal=None,store=None, *, capture=False):
    old=base_plan(public); clock=phase_clock(t,lat)
    a,b,c=clock['protect'],clock['prepare'],clock['commit']
    two='2s_' in method
    envelope=None
    if two:
        if public.get('duration_mode') == 'bounded':
            from .twosided import guarded_bounds
            envelope,excess,cycle=guarded_bounds(public,obs,a)
        else:
            envelope=compute_twosided_bounds(public,obs,a)
        starts=envelope['starts']
    else:
        starts,_=compute_spacetime_bounds(public,obs)
    safe={i for i in old if starts[i]>a} - obs_started(obs)
    diag=dict(pin_attempt=0,pin_success=0,pin_reason='',withdrawn=0,margin=0.,safe_pool=len(safe))
    if two and public.get('duration_mode')=='bounded':
        diag.update(observed_cap_excess_count=excess, raw_bounded_cycle=cycle, precheck_fallback=int(bool(excess)))
    nominal=repair._forecast_instance(public,obs)
    pinned=(two or 'pinned' in method) and 'nopinned' not in method
    if two:
        diag.update(unobs_Z=sorted(envelope['unobs_must_start']),feedback_arcs=envelope['feedback_arcs'],
                    feedback_edges=envelope['feedback_edges'],jps_lifts=envelope['jps_lifts'],
                    prior_start_upper={i:envelope['start_upper'][i] for i in envelope['must_start']},
                    doom_proposals=[],iterations=envelope['iterations'])
    # Isolate the checkpoint treatment in Pilot 3A/4. The frozen Safe planner
    # uses the original causal bounds, focus, scores, and exact backend.
    if method in ('pinned_safe','full_safe'):
        starts,_=repair.public_bounds(public,obs)
        safe={i for i in old if starts[i]>a}-obs_started(obs)
    if pinned:
        diag['pin_attempt']=1
        try:
            at=pinned_checkpoint(public,obs,t,nominal, must_start_upper=envelope['start_upper'] if method.endswith('_zcal') else None)
            # The frozen executor observes after within-timestamp dispatch.
            # Keep that snapshot fixed; new hypothetical starts are strictly later.
            at=dict(at,time=math.nextafter(t,math.inf))
            diag['pin_success']=1
        except NoPrefix as error:
            diag['pin_reason']=str(error)
            at=simulate(nominal,until=t)
        forecast=simulate(nominal,resume=at)
        at_a=simulate(nominal,resume=at,until=max(a,at['time']))
    else:
        forecast=simulate(nominal)
        at=simulate(nominal,until=t)
        at_a=simulate(nominal,until=a)
    score=lambda s:(s['makespan'],math.fsum(s['finished'].values()))
    eligible=set(old)-obs_started(obs)
    safe_only=method in ('pinned_safe','full_safe','fapr_2s_safe','fapr_2s_safe_nopinned',
                         'st_safe_fast_nopinned','st_pinned_safe_fast')
    safe_only = safe_only or method in ('fapr_2s_safe_zcal', 'fapr_2s_safe_recert')
    if safe_only: eligible &= safe
    eligible={i for i in eligible if forecast['started'][i]>t}
    focus=repair._focus(public,forecast,tid,eligible,focus_limit)
    gamma=exposure(public,forecast,a,b)
    mode='cluster' if 'cluster' in method else 'task' if 'task' in method or 'layered' in method else 'atomic'
    layered=mode!='atomic'; economic='ev' in method
    best=old; bestscore=score(forecast); winner_withdrawn=0
    def frontier(proposal,exact=False):
        return cover(public,old,proposal,obs,a,b,gamma,starts,safe,mode,'guard' in method,exact,
                     two or method=='pinned_layered_task' or '_fast' in method)
    # Sharing forecasts for different kappa is valid only for identical public
    # inputs, proposals and protection rules; each policy still runs its own episode.
    family=('layered' if layered else 'atomic',mode,'guard' in method,pinned,
            'safe' if method.endswith('safe') else 'risk')
    cache={} if store is None else store
    from fapr.simulator import digest
    epoch=digest([public,obs,tid,t,lat]) if store is not None else ''
    if capture:
        diag['candidate_screen'] = []
    if method.endswith('_recert'):
        diag['recert_lower'] = starts
    for proposal in repair._neighbors(public,old,focus,t,forecast,24):
        if two:
            raw={i for i in old if old[i]!=proposal[i]}
            doomed=envelope['doom_check'](raw)
            if capture:
                diag['candidate_screen'].append(dict(index=len(diag['candidate_screen']), changed=sorted(raw),
                                                     doomed=sorted(doomed), candidate_hash=digest(proposal)))
            if doomed:
                diag['doom_proposals'].append(dict(changed=sorted(raw),doomed=sorted(doomed),
                                                   edits={i:proposal[i] for i in sorted(raw)}))
                if mode=='atomic':
                    continue
                drop=set().union(*(g for g in units(public,old,proposal,mode) if g & doomed))
                proposal={i:(old[i] if i in drop else v) for i,v in proposal.items()}
        proposal,removed=conflict_closed(public,old,proposal,safe,mode)
        changed=frozenset(i for i in old if old[i]!=proposal[i])
        if not changed: continue
        key=epoch,family,economic,tuple((i,tuple(proposal[i]['team']),proposal[i]['priority']) for i in sorted(changed))
        if key not in cache:
            L=frontier(proposal)
            prep=simulate(nominal,resume=at_a,until=b,locks=L)
            groups=units(public,old,proposal,mode); live=survivors(groups,prep['started'])
            def continuation(state,accepted):
                if not accepted: return score(simulate(nominal,resume=state))
                P=set().union(*(resources(public,old,i)|resources(public,proposal,i) for i in accepted))
                st=simulate(nominal,resume=state,until=c,locks=P)
                plan={i:(proposal[i] if i in accepted else old[i]) for i in old}
                return score(simulate(nominal,resume=st,plan=plan))
            nominal_score=continuation(prep,live)
            x=risk_margin(changed,starts,forecast,a)
            risky=changed-safe
            if economic and risky:
                if live==changed:
                    success=nominal_score
                else:
                    # Counterfactual conditional on no changed admission. Suppress
                    # only those starts from the bundle time during the candidate forecast.
                    before=conditional_simulate(nominal,resume=at,until=a,vetoed_tasks=changed)
                    ok=conditional_simulate(nominal,resume=before,until=b,locks=L,vetoed_tasks=changed)
                    success=continuation(ok,changed)
                if layered:
                    if live!=changed:
                        failure=nominal_score
                    else:
                        worst=max((g for g in groups if g & risky),
                                  key=lambda g:(risk_margin(g,starts,forecast,a),min(g)))
                        failure=continuation(prep,changed-worst)
                else:
                    failure=continuation(prep,set())
            else:
                success=failure=nominal_score
            cache[key]=(nominal_score,success,failure,x,bool(risky))
        nominal_score,success,failure,x,risky=cache[key]
        if economic:
            prob=cal[min(4,int(x*5))] if risky else 0.
            if math.isinf(kappa) and prob>0: continue
            price=0. if prob==0 else prob*kappa
            score1=((1-prob)*success[0]+prob*failure[0]+price,
                    (1-prob)*success[1]+prob*failure[1])
        else:
            score1=nominal_score
        if score1<bestscore:
            best,bestscore,winner_withdrawn=proposal,score1,removed
    groups=units(public,old,best,mode); changed=set().union(*groups)
    diag['withdrawn']=winner_withdrawn;diag['margin']=risk_margin(changed,starts,forecast,a)
    if two or method=='pinned_layered_task':
        diag['selected_edits']={i:best[i] for i in sorted(changed)}
        diag['selected_core']=sorted(changed & safe)
        diag['changed_safe_only']=safe_only
    if method.startswith('cal_2s'):
        # Labels are generated only by the evaluator, after irrevocable choice.
        diag['cal_protocol']=mode
        diag['cal_risky']=bool(changed-safe)
    return best,frontier(best,True) if changed else frozenset(),groups,safe,diag


def recertify_core(public,old,proposal,leases,groups,safe,lower,nominal_activation,gamma,elapsed):
    """Validate protected minima against a sampled effective wall clock before dispatch."""
    changed = set().union(*groups)
    core = changed & safe
    rechecks = trimmed = 0
    while True:
        minima = precedence_minimal_changed(public,core)
        seconds = elapsed()
        activation = nominal_activation+gamma*seconds
        invalid = {i for i in minima if lower[i] <= activation}
        rechecks += len(minima)
        if not invalid:
            return proposal, leases, groups, core, dict(recert_rechecks=rechecks,recert_trimmed=trimmed,
                    recert_abstained=int(bool(changed) and not groups),recert_minima=sorted(minima),
                    recert_min_lower=min((lower[i] for i in minima),default=None),planning_seconds=seconds)
        dropped = set().union(*(g for g in groups if g & invalid))
        trimmed += len(dropped & core)
        groups = [g for g in groups if g.isdisjoint(dropped)]
        proposal = {i:old[i] if i in dropped else row for i,row in proposal.items()}
        core -= dropped
        # A successor may now be minimal and require a lease of its own.
        leases = (set(leases)|{min(resources(public,old,i)) for i in precedence_minimal_changed(public,core)}
                  if groups else set())
