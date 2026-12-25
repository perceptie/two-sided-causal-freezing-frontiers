import math
import random
from time import perf_counter_ns
from fapr import run_experiments as exp
from fapr.simulator import digest, observe, phase_clock, public_instance, resources, simulate, transaction
from fapr.frontiers import LEX, _data, _greedy, _key, _milp, kernelize, solve_exact
from fapr.repair import select_observers
from fapr.twosided import compute_twosided_bounds
from fapr.pd_split import solve_pd_split, verify_dual_certificate
from fapr.spacetime import compute_spacetime_bounds
from fapr.causal_bounds import public_bounds, obs_started, window_active_projected_tasks
from fapr.twosided import guarded_bounds
from episode import episode
from cohorts import instance

SAFE='fapr_2s_safe'
LAYER='fapr_2s_layered'
REGIMES={'well':(.7,1.8),'upper':(.7,3.),'both':(.5,2.5)}

def solver(s):
    data=exp.fixed_input(s)
    pr=exp.problem_data(data,3)['da_direct']
    rows=[]
    desc=dict(edges=[sorted(e) for e in pr['edges']],weights=pr['weights'],
              collateral={j:(sorted(edge),v) for j,(edge,v) in pr['collateral'].items()})
    frontier_hash=digest(desc)
    for alpha in (LEX,.1):
        solvers=('raw_cbc_lex','raw_cbc_primary','reduced_milp','reduced_br','marginal_greedy','pd_split_scalar','pd_split_cert')
        start=(s['seed']+s['scale'])%len(solvers)
        block=[]
        for name in solvers[start:]+solvers[:start]:
            t=perf_counter_ns()
            proof = None
            if name == 'pd_split_cert':
                L,obj,lb,_,proof=solve_pd_split(**pr,alpha=alpha,return_certificate=True)
                exact_lb=verify_dual_certificate(pr['edges'],pr['weights'],proof,collateral=pr['collateral'],alpha=alpha)
                assert float(exact_lb)==lb
            elif name == 'pd_split_scalar':
                L,obj,lb,_=solve_pd_split(**pr,alpha=alpha)
            elif name=='marginal_greedy':
                hard,jobs_=_data(pr['edges'],pr['weights'],pr['collateral'],alpha)
                L=_greedy(hard,pr['weights'],jobs_,alpha)
                obj=_key(L,pr['weights'],jobs_,alpha)[0]
            elif name in ('raw_cbc_lex','raw_cbc_primary','reduced_milp'):
                hard,jobs_=_data(pr['edges'],pr['weights'],pr['collateral'],alpha)
                if name.startswith('raw_cbc'):
                    L=set()
                    blocks=[(hard,jobs_)] if hard else []
                else:
                    L,blocks,_=kernelize(hard,pr['weights'],jobs_,alpha)
                    L=set(L)
                for edges,soft in blocks:
                    out=_milp(edges,pr['weights'],soft,alpha,primary_only=name=='raw_cbc_primary')
                    if out is None:
                        raise RuntimeError(('CBC incumbent rejected',s['mission'],alpha,name))
                    L.update(out)
                obj=_key(L,pr['weights'],jobs_,alpha)[0]
            else:
                exact=solve_exact(**pr,alpha=alpha,backend='br')
                obj,L=exact.objective,exact.locks
            us=(perf_counter_ns()-t)/1000
            assert all(L&e for e in pr['edges'])
            block.append(dict(group='solver',mission=s['mission'],seed=s['seed'],scale=s['scale'],topology=s['topology'],
                              method=name,alpha=alpha,runtime_us=us,frontier_sha256=frontier_hash,
                              frontier=desc if name=='pd_split_cert' else None,
                              certificate=None if proof is None else dict(theta=list(map(str,proof.edge_prices)),
                                mu={j:{k:str(v) for k,v in vals.items()} for j,vals in proof.splits.items()},
                                verified_lb=str(exact_lb)), instance_hash=digest(data[0]),objective=obj,locks=sorted(L),
                              disruption=math.fsum(g for edge,g in pr['collateral'].values() if set(L)&edge),
                              hard_edges=len(pr['edges']),soft_edges=len(pr['collateral']),candidate_hash=digest(data[-1])))
        opt=next(r['objective'] for r in block if r['method']=='reduced_br')
        rank=max(map(len,pr['edges']),default=1)
        for r in block:
            if r['method'] in ('raw_cbc_lex','raw_cbc_primary','reduced_milp'): assert abs(r['objective']-opt)<1e-7
            assert lb<=opt+1e-9 and opt<=r['objective']+1e-7
            if r['method'] in ('pd_split_scalar','pd_split_cert'): assert r['objective']<=rank*lb+1e-9
            r.update(opt=opt,dual_lb=lb,rank=rank,opt_ratio=r['objective']/opt if opt else None,
                     dual_ratio=r['objective']/lb if lb else None)
        rows+=block
    return rows


def stress(s):
    lo,hi=REGIMES[s['regime']]
    a=exp.build(s,'two_sided')
    rnd=random.Random(s['seed']+7937)
    a['actual_durations']=[t['duration']*rnd.uniform(lo,hi) for t in a['tasks']]
    nominal=simulate(dict(a,actual_durations=[t['duration'] for t in a['tasks']]))
    order=sorted(nominal['finished'],key=lambda i:(nominal['finished'][i],i))
    triggers=[order[math.ceil(q*len(order))-1] for q in (.2,.45,.7)]
    truth=simulate(a)
    diag={m:dict(bound_violations=0,z_false_positives=0,doom_false_positives=0,
                 audited_pairs=0,inconsistent_snapshots=0,certified_Z=0,observed_cap_excess_count=0,precheck_fallback=0,raw_bounded_cycle=0) for m in ('dag','st','bounded','unbounded')}
    for tid in triggers:
        t=truth['finished'][tid]; st=simulate(a,until=t)
        p=dict(public_instance(a),decision_time=t,d_max_mult=1.8,fault_free_until=t+3)
        obs=[observe(a,st,select_observers(p,tid,2)[0])]
        for mode,record in diag.items():
            z=set()
            try:
                if mode in ('dag','st'):
                    lb,fb=(public_bounds if mode=='dag' else compute_spacetime_bounds)(p,obs)
                else:
                    if mode=='bounded':
                        e,excess,cycle=guarded_bounds(p,obs,t+3)
                        record['observed_cap_excess_count']+=excess
                        record['precheck_fallback']+=int(bool(excess))
                        record['raw_bounded_cycle']+=cycle
                    else:
                        e=compute_twosided_bounds(p,obs,t+3,mode)
                    lb,fb,z=e['starts'],e['finishes'],e['must_start']
            except ValueError as err:
                if 'acyclic' not in str(err) or s['regime']=='well': raise
                record['inconsistent_snapshots']+=1
                continue
            record['bound_violations']+=sum(x>truth['started'][i]+1e-8 for i,x in enumerate(lb))
            record['bound_violations']+=sum(x>truth['finished'][i]+1e-8 for i,x in enumerate(fb))
            fp=sum(truth['started'][i]>t+3 for i in z)
            record['certified_Z']+=len(z)
            record['z_false_positives']+=fp
            record['doom_false_positives']+=fp
            record['audited_pairs']+=len(lb)
    rows=[]
    for mode,method in [('dag','full_safe'),('st','st_safe')]+[(d,m) for d in ('unbounded','bounded') for m in (SAFE,LAYER)]:
        conf=dict(s,duration_mode=mode,allow_misspecification=s['regime']=='both' or mode=='bounded' and s['regime']=='upper')
        row=episode(a,triggers,conf,method)
        row.update(envelope=mode,**diag[mode],instance_hash=digest(a),
                   actual_below_floor=sum(x<t['d_min'] for x,t in zip(a['actual_durations'],a['tasks'])),
                   actual_above_cap=sum(x>1.8*t['duration'] for x,t in zip(a['actual_durations'],a['tasks'])))
        rows.append(row)
    return rows



def hierarchy(s):
    data=exp.fixed_input(s)
    ins,state,p,obs,forecast,candidate=data
    p=dict(p,decision_time=state['time'],d_max_mult=1.8)
    old=state['plan']
    changed={i for i in old if candidate[i]!=old[i]}
    peers=[i for i in range(ins['nrobots']) if i!=obs[0]['robot']][:(ins['nrobots']+1)//2]
    batch=max(1,(len(peers)+3)//4)
    rounds=[peers[j*batch:(j+1)*batch] for j in range(4)]
    seen=obs_started(obs)
    rows=[]
    for lat in exp.GRID:
        clock=phase_clock(state['time'],lat)
        a,b=clock['protect'],clock['prepare']
        p['fault_free_until']=a
        for name in ('old_edge','static_eq','dag_causal_eq','st_causal_eq','2s_unbounded_causal_eq','2s_bounded_causal_eq'):
            Z=set()
            excess=cycle=feedback=0
            if name in ('old_edge','static_eq','dag_causal_eq'):
                bounds=public_bounds(p,obs)[0]
            elif name=='st_causal_eq':
                bounds=compute_spacetime_bounds(p,obs)[0]
            else:
                if name=='2s_bounded_causal_eq':
                    e,excess,cycle=guarded_bounds(p,obs,a)
                else:
                    e=compute_twosided_bounds(p,obs,a)
                bounds,Z,feedback=e['starts'],e['must_start'],e['feedback_arcs']
            sets=window_active_projected_tasks(p,old,candidate,obs,a,b,starts=bounds)
            active=sets['static'] if name=='static_eq' else sets['causal']-Z
            edges=[resources(p,old,i)&sets['universe'] for i in sorted(active)]
            L=sets['universe'] if name=='old_edge' else solve_exact(edges,{r:1. for r in sets['universe']}).locks
            _,r=transaction(ins,state,candidate,L,lat,finish=True,query_rounds=rounds)
            if name=='old_edge':
                ref=r
            eq=r['trace_sha256']==ref['trace_sha256']
            doom=bool(changed & Z)
            abort=ref['status']=='ABORTED'
            if name!='2s_bounded_causal_eq':
                assert eq and not (doom and not abort)
            rows.append(dict(mission=s['key'],seed=s['seed'],group='fixed',topology=s['topology'],scale=s['scale'],
                         latency=lat,method=name,original_360=int(lat==3 or s['scale'] in (16,32)),
                         instance_hash=digest(ins),candidate_hash=digest(candidate),trace_hash=r['trace_sha256'],
                         trace_equal_old=int(eq),makespan=r['makespan'],lock_count=len(L),integral=r['RT_hold_all'],
                         safe_pool=sum(x>a and i not in seen for i,x in enumerate(bounds)),unobs_Z=len(Z-seen),
                         feedback_arcs=feedback,doom_detected=int(doom),actual_abort_on_old_edge=int(abort),
                         doom_false_positives=int(doom and not abort),observed_cap_excess_count=excess,
                         precheck_fallback=int(bool(excess)),raw_bounded_cycle=cycle))
    return rows


def large(s,deadline=False):
    a,triggers=instance(s)
    methods=['full_safe','pinned_safe',SAFE,LAYER]
    if deadline:
        methods += [SAFE+'_recert', LAYER+'_recert']
    offset=s['seed']%len(methods)
    rows=[]
    for m in methods[offset:]+methods[:offset]:
        for gamma in (0.,.5,1.) if deadline else (0.,):
            r=episode(a,triggers,s,m,gamma=gamma)
            r.update(instance_hash=digest(a), full_aborts=r['failed'],
                     protocol='recertified' if m.endswith('_recert') else 'delayed_fixed')
            rows.append(r)
    return rows
