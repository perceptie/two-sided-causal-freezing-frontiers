"""Compare figure inputs against the repository data and supplementary records.
Requires NumPy for the seed-block bootstrap. Run from the repository root with:
    python3 -B figures/sources/audit_numbers.py
No writes or network calls.
"""
from collections import Counter, defaultdict
import argparse, csv, io, json, math
from fractions import Fraction as F
from itertools import combinations
from pathlib import Path
from statistics import mean
import numpy as np

if not __debug__:
    raise RuntimeError("Use Python without -O, since the checks require assertions")
here=Path(__file__).resolve().parent
repo=here.parents[1]
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--inputs',type=Path,default=here/'data')
ap.add_argument('--repo',type=Path,default=repo)
args=ap.parse_args()
def inputs(name):
    return json.loads((args.inputs/(name+'.json')).read_bytes())
def read(name):
    for sub in ('data', 'supplementary', ''):
        p = args.repo / sub / name if sub else args.repo / name
        if p.exists():
            return p.read_bytes()
    raise FileNotFoundError(name)
def evidence(name):
    return json.loads(read(name+'.json'))
def rows(name):
    return csv.DictReader(io.StringIO(read(name+'.csv').decode('utf-8')))
def close(a,b):
    assert math.isclose(a,b,rel_tol=1e-12,abs_tol=1e-12), (a,b)

case=inputs('case')
rec=evidence('study6_forensic_case')
ep=rec['complete_episode']
tx=ep['transactions'][rec['epoch_index']]
f=tx['forensic']
public=f['public']
tasks={t['id']:t for t in public['tasks']}
coords=public['station_coords']
assert case['stations']==coords and case['seed']==ep['seed']
assert f['chosen_locks']==['r7'] and tx['selected_core']==case['protected']
assert tx['units']==case['units']==9 and tx['accepted']==case['accepted']==8
assert tx['actual_rejected']==case['rejected']==[13]
for n,replacement in [(13,5),(20,8)]:
    before=set(tasks[n]['team'])
    after=set(tx['selected_edits'][str(n)]['team'])
    assert before-after=={7} and after-before=={replacement}
assert len(f['observations'])==1
obs=f['observations'][0]
assert obs['robot']==0 and obs['sampled_at']==tx['bundle']==66
assert [[t['task'],t['start'],t['end']] for t in obs['completed']]==case['report_R0']
starts={}
for e in f['actual_prefix_events']:
    if 7 in e['team']:
        starts.setdefault(e['task'],{})[e['kind']]=e['time']
assert [[k,s['start'],s['finish']] for k,s in sorted(starts.items(),key=lambda kv:kv[1]['start'])]==case['retrospective_R7']
assert [13,26,43] in case['retrospective_R7'] and 13 not in [r[0] for r in case['report_R0']]
assert public['robot_speed']==1 and tasks[6]['station']==2 and tasks[13]['station']==1
travel=math.dist(coords[2],coords[4])/public['robot_speed']
assert travel==case['travel']==5
assert math.dist(coords[1],coords[2])==3 and math.dist(coords[1],coords[4])==4
t=tx['bundle']; a=tx['effective_activation']; latency=a-t
b=t+5*latency+1
c=t+7*latency+1
assert latency==3 and [t,a,b,c]==case['times']==[66,69,82,88]
assert (b-a)+15*(c-b)==tx['integral']==103
print('Fig 1: scaled 3-4-5 triangle, report vs. log, two team changes, veto (69,82], guard to 88 and 8/9 accepted.')

# Single world. A vetoed start can be reconsidered only after validation or on a free resource.
def pending(lease):
    busy=set()
    lost=set()
    events=[]
    for when,k,require in [(2,'Z','rt'),(3,'X','rs'),(20,'Y','qt')]:
        if when>6:
            break
        if set(require)&busy:
            continue
        if set(require)&lease:
            events.append((k,'veto'))
        else:
            busy.update(require)
            lost.add(k)
            events.append((k,'run'))
    return sorted({'X','Y'}-lost),events
U=set('qrst')
assert pending(set())==(['X','Y'],[('Z','run')])
assert pending({'t'})==(['Y'],[('Z','veto'),('X','run')])
assert pending(U)==(['X','Y'],[('Z','veto'),('X','veto')])
fail={frozenset(L) for n in range(5) for L in combinations(U,n) if len(pending(set(L))[0])<2}
assert fail=={frozenset('t'),frozenset('qt')}
print('Fig 2: enumerated 16 leases. Failures {t} and {q,t}. The three rows keep 2, 1 and 2 edits pending.')

for k,station,d,st,tw,ceil in inputs('floor'):
    assert tasks[k]['station']==station and tasks[k]['d_min']==d and 7 in tasks[k]['team']
    close(f['lower_bounds_st'][k],st)
    close(f['lower_bounds_2s'][k],tw)
    assert f['start_upper'].get(str(k))==ceil
assert f['start_upper']['94']==0
close(f['lower_bounds_2s'][2],tasks[94]['d_min']+math.dist(coords[2],coords[3]))
l=case['start_floor20']; m=case['service20']
assert l==f['lower_bounds_st'][20]==54 and m==tasks[20]['d_min']==7
_,start,end=next(t for t in case['report_R0'] if t[0]==6)
assert l+m+travel==66>start==56
assert end+travel==case['lower20']==f['lower_bounds_2s'][20]==71
print('Fig 3: four floor records. Initial scan 7 -> 10+sqrt(52). Pair test 54 -> 71. Earliest reverse arrival 66 > 56.')

# Compute the signed envelope across all strong competitors for the constructed example.
w={1:1,2:10,3:1}; L={1,2}
strong=[{3},{1,3},{2,3},{1,2,3}]
def gap(Q,x):
    return sum(w[i] for i in Q)-sum(w[i] for i in L)+x*len(L^Q)
for x in map(F,['0','1','10/3','9/2','5']):
    assert gap({3},x)==3*x-10
    assert min(gap(Q,x) for Q in strong)==min(3*x-10,2*x-9)
assert gap({3},F(10,3))==gap({1,3},F(9,2))==0
errors=[]
for r in rows('radius_crossings'):
    pair=[F(r['exact'])-F(r[k]) for k in ('inner_min','double_min')]
    assert pair==[F(r[k]) for k in ('inner_error','double_error')]
    errors.append(pair)
assert len(errors)==31 and errors==[list(map(F,r)) for r in inputs('errors')]
assert all(i>=j>=0 for i,j in errors)
for col,number,largest in zip(zip(*errors),[17,14],[F(19,20),F(19,35)]):
    assert sum(v>0 for v in col)==number and max(col)==largest
    counts=Counter(col)
    for u in counts:
        assert sum(v>u for v in col)==len(col)-sum(n for v,n in counts.items() if v<=u)
print('Fig 4: roots 10/3 and 9/2. 31 exact fraction pairs, strictly positive errors 17 and 14, maxima 19/20 and 19/35.')

h=inputs('history')
exact=evidence('semantics_exact')
mid=evidence('boundary_checks')['mid']
original=evidence('semantics_mid')
assert mid['view_sha256']==original['view_sha256']
assert h['snapshots']==mid['counts']['audit']['snapshots']==mid['instances']*mid['snapshots_per_instance']==1024
assert h['aborts']==mid['counts']['audit']['actual_aborts']==554 and exact['instances']==1024
den=exact['counts']['Exact']['leases']
assert den==4459
pairs=[];inst=[]
for method,yes,missing_instances in h['certificates']:
    m=exact['counts'][method]
    assert (yes,missing_instances)==(m['leases'],m['gap'])
    if method!='Exact':
        pairs.append(den-yes)
        inst.append(missing_instances)
for method,locks,detected in h['replay']:
    m=mid['counts'][method]
    assert (locks,detected)==(m['min_locks'],m['doomed'])
print('Fig 5: missing pairs',pairs,'affected instances',inst,'short/full replay',h['replay'])

# Keep groups distinct. No rounded means are used as input.
pol=defaultdict(dict)
risk=defaultdict(dict)
solve=defaultdict(list)
planning=defaultdict(list)
for r in rows('mission_rows'):
    key=int(r['seed']),r['topology'],int(r['scale'])
    kind=r['stage']; method=r['method']
    if kind in {'baseline','policies'}:
        g=pol[r['group'],method]
        assert key not in g
        g[key]=float(r['makespan'])
    elif kind=='ev' and r['group']=='B' and method in {'fapr_2s_ev_layered','fapr_2s_ev_atomic'}:
        g=risk[method.removeprefix('fapr_2s_ev_'),float(r['kappa'])]
        assert key not in g
        g[key]=(int(r['any_reject']),int(r['attempts']),float(r['makespan']),int(r['failed']))
    elif kind=='solver' and r['alpha']=='lex':
        solve[method,int(r['scale'])].append((r['frontier_sha256'],float(r['runtime_us'])))
    elif kind=='large' and method=='fapr_2s_layered':
        planning[int(r['scale'])].append(tuple(float(r[k]) for k in ['rollout_s','closure_s','frontier_s','calendar_s','total_s']))
stats={(r['group'],r['method'],r['reference']):r for r in rows('paired_statistics')
        if r['study']=='2' and r['metric']=='makespan' and r['level']=='seed_block' and r['stratum']=='all'}
sample=np.random.default_rng(20261209).integers(10,size=(10000,10),dtype=np.uint16)
data=inputs('paired')
ref=['fapr_safe','old_edge','no_lease','fapr_risk','fapr_2s_safe','oracle_ref']
assert [(r['g'],r['p'],r['q']) for r in data['references']]==[(g,'fapr_2s_layered',k) for g in ('A','B') for k in ref]
assert [(r['p'],r['q']) for r in data['matched']]==[
    ('fapr_2s_safe_nopinned','st_safe_fast_nopinned'),('fapr_2s_layered_nopinned','st_layer_task_fast_nopinned'),
    ('fapr_2s_safe','st_pinned_safe_fast'),('fapr_2s_layered','pinned_layered_task')]
for section in ('references','matched'):
    for c in data[section]:
        g,left,right=c['g'],c['p'],c['q']
        if section=='matched':assert g=='B'
        p,q=pol[g,left],pol[g,right]
        assert p.keys()==q.keys() and len(p)==100
        actual=[[*k,p[k],q[k]] for k in sorted(p)]
        assert c['paired']==actual
        seeds=sorted({k[0] for k in p})
        assert len(seeds)==10 and all(sum(k[0]==s for k in p)==10 for s in seeds)
        blocks=[mean(p[k]-q[k] for k in p if k[0]==s) for s in seeds]
        upper_lower=np.quantile(np.asarray(blocks)[sample].mean(axis=1),[.025,.975])
        values=[mean(blocks),*upper_lower]
        if section=='references':
            assert all(x!=0 for x in blocks)
            wins=sum(x<0 for x in blocks)
        forward=(g,left,right) in stats
        rec=stats[g,left,right] if forward else stats[g,right,left]
        saved=[float(rec[k]) for k in ('mean_difference','ci95_low','ci95_high')]
        if not forward:
            saved=[-saved[0],-saved[2],-saved[1]]
            print('  Stored contrast is reversed. Negate the mean and interchange negated endpoints.')
        for num,e,archived in zip(values,c['interval'],saved):
            close(num,e)
            close(num,archived)
        print('Fig 6',g,left,'minus',right,*(f'{v:+.2f}' for v in values), 'wins='+str(wins) if section=='references' else '')
assert len(data['references'])+len(data['matched'])==16

settings=inputs('penalty')
assert [(a,b) for a,b,_ in settings]==[(p,k)for p in ['atomic','layered']for k in [0,5,15,40,100,'inf']]
for method,k,vals in settings:
    data=risk[method,float(k)]
    assert len(data)==100 and vals==[[*j,*data[j][:3]]for j in sorted(data)]
    counts=[sum(z[0] for z in data.values()),sum(z[0]>0 for z in data.values()),sum(z[1]for z in data.values())]
    assert all(0<=z[0]<=z[1]for z in data.values())
    m=mean(z[2]for z in data.values())
    if method=='layered' and k==100:
        assert sum(z[3]for z in data.values())==1 and counts[0]==36
    print('Fig S1',method,k,'transactions / missions / attempts',*counts,'makespan',f'{m:.2f}')

duration=inputs('time')
benchmark={(r['solver'],int(r['scale'])):r for r in rows('solver_benchmark')if r['objective']=='lex'}
assert len(solve)==len(benchmark)==len(duration['frontier_us'])==49
assert {(m,n)for m,n,*_ in duration['frontier_us']}==set(solve)
hashes={}
for method,n,count,med,p95 in duration['frontier_us']:
    cell=solve[method,n]
    check=benchmark[method,n]
    assert count==len(cell)==25==int(check['n_time'])
    codes=sorted(rec[0] for rec in cell)
    assert hashes.setdefault(n,codes)==codes
    for quantile,reported,key in [(.5,med,'median_us'),(.95,p95,'p95_us')]:
        actual=float(np.quantile([r[1]for r in cell],quantile))
        close(actual,reported)
        close(actual,float(check[key]))
    if n==200:print('Fig 7a',method,n,'median / p95 ms',round(med/1000,3),round(p95/1000,3))
summary={int(r['scale']):r for r in rows('large_scale_breakdown')if r['method']=='fapr_2s_layered' and r['stratum']=='all'}
assert [r[0] for r in duration['mission_s']]==[64,128,200]
for n,count,*times in duration['mission_s']:
    assert len(planning[n])==count==20==int(summary[n]['n'])
    actual=[mean(values) for values in zip(*planning[n])]
    for raw,bar,key in zip(actual,times,['rollout','closure','frontier','calendar','total']):
        close(raw,bar)
        close(raw,float(summary[n][key+'_s_mean']))
    assert times[-1]>sum(times[:-1])
    print('Fig 7b',n,'rollout / total seconds',round(times[0],2),round(times[-1],2),'rollout share',round(100*times[0]/times[-1],1))
print('All eight checks passed. Archived timings are summarised, not remeasured.')
