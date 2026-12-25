"""Tables anchored to the identical mission and instance hashes of the unified run."""
import csv
import hashlib
import json
import math
import statistics as st
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path
import numpy as np
from exact_stats import paired,holm
from common import ROOT,dump
from study2 import FACTORS
from fapr.repair import METHODS

SAFE,LAYER='fapr_2s_safe','fapr_2s_layered'
COMMON=('fapr_safe','fapr_risk','no_lease','old_edge')
BASES=('no_repair','old_edge','causal_eq','no_lease','fapr_safe','fapr_risk','oracle_ref')
PRIMARY={(LAYER,r) for r in (*COMMON,SAFE,'oracle_ref')}
HEADLINE={(m,r) for m in (SAFE,LAYER) for r in COMMON}
CORE=(SAFE,LAYER,'fapr_2s_layered_cluster')
METRICS={'1':('makespan','lock_count','integral','safe_pool','unobs_Z','trace_equal_old','doom_false_positives'),
         '2':('makespan','lock_count','integral','failed','any_reject','core','core_accepted','partial','planning_s'),
         '3':('makespan','lock_count','integral','failed','core_accepted','bound_violations','z_false_positives','doom_false_positives','raw_bounded_cycle','precheck_fallback'),
         '4A':('runtime_us','objective','opt_ratio','dual_ratio','disruption'),
         '4B':('makespan','total_s','closure_s','calendar_s','rollout_s','frontier_s','core_accepted','full_aborts'),
         '4C':('makespan','total_s','core','core_accepted','recert_rechecks','recert_trimmed','recert_abstained','full_aborts')}
STAGES={'hierarchy':'1','baseline':'2','policies':'2','ev':'2','stress':'3','solver':'4A','large':'4B','deadline':'4C'}
EXPECTED={'baseline':2600,'policies':2800,'cal':800,'ev':4800,'hierarchy':3600,'stress':360,'solver':2450,'large':240,'deadline':540,'radius':1008}

def read(stage):
    for path in sorted((ROOT/stage).glob('*.json')):
        yield from json.loads(path.read_text())

def csvwrite(name,rows):
    rows=list(rows)
    if not rows:
        raise ValueError(name)
    with (ROOT/(name+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        for r in rows:
            w.writerow({k:json.dumps(v,sort_keys=True,ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in r.items()})

def collect():
    cells=defaultdict(lambda:defaultdict(dict))
    flat=[]
    for stage,study in STAGES.items():
        for r in read(stage):
            name=r['method']
            if stage=='ev':
                name+=f"[{float(r['kappa']):g}]"
            if stage=='stress':
                name=r['envelope']+'/'+name
            group=r['group'] if study in ('1','2','3') else f"N={r['scale']}"
            stratum={'1':f"lat={r.get('latency')}",'4A':f"alpha={r.get('alpha')}",
                     '4C':f"gamma={r.get('gamma',0):g}"}.get(study,'all')
            table=cells[study,group,stratum][name]
            assert r['mission'] not in table
            tr=r.pop('transactions',[])
            if stage in ('policies','ev'):
                r.update(unobs_Z=sum(len(t.get('unobs_Z',[])) for t in tr),
                        doom_pruned=sum(len(t.get('doom_proposals',[])) for t in tr),
                        realized_z_fp=sum(len(t.get('z_false_positives',[])) for t in tr),
                        realized_doom_fp=sum(t.get('doom_false_positives',0) for t in tr))
            r.pop('frontier',None)
            r.pop('certificate',None)
            table[r['mission']]=r
            flat.append(dict(r,stage=stage,policy=name))
    csvwrite('mission_rows',flat)
    return cells

def primary_pairs(g,names):
    ev=[m for m in names if m.startswith('fapr_2s_ev_')] if g=='B' else []
    pairs={(m,r) for m in (*CORE,*ev) for r in BASES}|PRIMARY|HEADLINE
    if g=='B':
        pairs.update([(SAFE,'st_pinned_safe_fast'),(SAFE,'pinned_safe'),(SAFE,SAFE+'_nopinned'),
                    (SAFE+'_nopinned','fapr_safe'),(SAFE+'_nopinned','st_safe_fast_nopinned'),
                    (LAYER,LAYER+'_nopinned'),(LAYER,'pinned_layered_task'),(LAYER,'layer_task_core')])
    return pairs

def comparisons(study,g,methods):
    pairs=set()
    for m in methods:
        if study=='1':
            refs=('old_edge','dag_causal_eq','st_causal_eq')
        elif study=='2':
            refs=['fapr_safe']
            if m in CORE or m.endswith('_zcal'):
                refs.extend(METHODS)
            if 'ev_' in m:
                refs.extend([m.split('[')[0]+'[0]',LAYER if 'layered' in m or 'cluster' in m else SAFE])
            if m.endswith('_zcal'):
                refs.append(m[:-5])
        elif study=='3':
            refs=['dag/full_safe','st/st_safe']
            if m.startswith('bounded/'):
                refs.append('unbounded/'+m.split('/')[1])
        elif study=='4A':
            refs=('raw_cbc_lex','raw_cbc_primary','reduced_br','pd_split_scalar')
        else:
            refs=['full_safe','pinned_safe',SAFE]
            if m.endswith('_recert'):
                refs.append(m[:-7])
        pairs.update((m,r) for r in refs if r!=m and r in methods)
    if study=='2':
        pairs |= primary_pairs(g,methods)
        pairs.update((a,b) for x,a in FACTORS.items() for y,b in FACTORS.items() if x>y and sum(i!=j for i,j in zip(x,y))==1)
    return sorted(pairs)

def contrasts(item):
    tag,study,g,sub,m,ref,metric,ordered=item
    block=defaultdict(list)
    for seed,d in ordered:
        block[seed].append(d)
    output=[]
    for lev,xs in [('mission',tuple(d for _,d in ordered)),('seed_block',tuple(st.mean(v) for _,v in sorted(block.items())))]:
        r=dict(study=study,group=g,stratum=sub,method=m,reference=ref,metric=metric,level=lev,**paired(xs))
        higher=metric in ('safe_pool','unobs_Z','trace_equal_old','core','core_accepted','certified_Z')
        r.update(wins=r['greater' if higher else 'less'],ties=r['zero'],losses=r['less' if higher else 'greater'])
        output.append((tag,r))
    return output

def aggregate(cells):
    summaries=[]
    jobs=[]
    for (study,g,sub),methods in sorted(cells.items()):
        for m,cell in methods.items():
            hdr=dict(study=study,group=g,stratum=sub,method=m,n=len(cell),seed_blocks=len({r['seed'] for r in cell.values()}))
            for k in sorted(set().union(*(r.keys() for r in cell.values()))-{'seed','scale','gamma','kappa','latency','alpha','K','tasks'}):
                vals=[r[k] for r in cell.values() if type(r.get(k)) in (int,float) and math.isfinite(r[k])]
                if vals:
                    hdr.update({k+'_n':len(vals),k+'_sum':sum(vals),k+'_mean':st.mean(vals),k+'_median':st.median(vals),
                                k+'_p95':float(np.percentile(vals,95)),k+'_min':min(vals),k+'_max':max(vals)})
            summaries.append(hdr)
        pp=primary_pairs(g,methods) if study=='2' else set()
        for m,ref in comparisons(study,g,methods):
            a,b=methods[m],methods[ref]
            assert a.keys()==b.keys() and all(a[i]['instance_hash']==b[i]['instance_hash'] for i in a)
            for k in METRICS[study]:
                ordered=tuple((a[i]['seed'],a[i][k]-b[i][k]) for i in sorted(a) if a[i].get(k) is not None and b[i].get(k) is not None)
                if ordered:
                    tag=(m,ref) in pp and k in ('makespan','lock_count','integral','failed')
                    jobs.append((tag,study,g,sub,m,ref,k,ordered))
    with ProcessPoolExecutor(max_workers=64) as pool:
        out=[x for block in pool.map(contrasts,jobs,chunksize=12) for x in block]
    allrows=[r for tag,r in out]
    primary=[dict(r) for tag,r in out if tag]
    assert len(primary)==1088
    for rows in (primary,allrows):
        families=defaultdict(list)
        for r in rows:
            families[tuple(r[k] for k in ('study','group','stratum','metric','level'))].append(r)
        for family in families.values():
            holm(family,'holm_stratum_p')
            for pairs,column in ((PRIMARY,'holm_primary_p'),(HEADLINE,'holm_headline8_p')):
                sub=[r for r in family if (r['method'],r['reference']) in pairs and r['study']=='2']
                if sub and len(sub)==len(pairs):
                    holm(sub,column)
        holm(rows,'holm_all_p')
    csvwrite('study_summary',summaries)
    csvwrite('paired_statistics',allrows)
    csvwrite('primary_baseline_contrasts',primary)

def gap(cells):
    out=[]
    for group in ('A','B'):
        methods=cells['2',group,'all']
        for method,cell in sorted(methods.items()):
            vals=[];blocks=defaultdict(list)
            for i,m in cell.items():
                base=Fraction(str(methods['no_repair'][i]['makespan']))
                oracle=Fraction(str(methods['oracle_ref'][i]['makespan']))
                pair=(base-Fraction(str(m['makespan'])),base-oracle)
                vals.append(pair)
                blocks[m['seed']].append(pair)
            def ratio(v):
                denom=sum(d for _,d in v)
                return sum(n for n,_ in v)/denom if denom else None
            missions=[n/d for n,d in vals if d]
            seeds=[ratio(v) for v in blocks.values() if ratio(v) is not None]
            out.append(dict(group=group,method=method,aggregate=float(ratio(vals)),mission_mean=float(st.mean(missions)),
                        seed_block_mean=float(st.mean(seeds)),n=len(vals),n_mission_ratio=len(missions),n_blocks=len(seeds),
                        nonpositive_gaps=sum(d<=0 for _,d in vals)))
    csvwrite('oracle_gap_recovery',out)

def dedicated_tables():
    with (ROOT/'study_summary.csv').open() as f:
        summaries=list(csv.DictReader(f))
    solver=[]
    for r in summaries:
        if r['study']!='4A':
            continue
        solver.append(dict(scale=r['group'][2:],objective=r['stratum'][6:],solver=r['method'],
                n_time=r['runtime_us_n'],n_ratio=r.get('opt_ratio_n') or 0,n_dual_ratio=r.get('dual_ratio_n') or 0,
                median_us=r['runtime_us_median'],mean_us=r['runtime_us_mean'],p95_us=r['runtime_us_p95'],
                obj_over_opt=r.get('opt_ratio_mean'),obj_over_dual_lb=r.get('dual_ratio_mean'),
                min_hard_rows=r['hard_edges_min'],max_hard_rows=r['hard_edges_max'],max_rank=r['rank_max']))
    csvwrite('solver_benchmark',solver)
    cells=defaultdict(list)
    for r in read('hierarchy'):
        for cohort in ('all_600','original_360') if r['original_360'] else ('all_600',):
            cells[cohort,r['latency'],r['method']].append(r)
    csvwrite('fixed_candidate_hierarchy',[dict(cohort=cohort,latency=lat,method=m,n=len(rows),
             trace_equal_old=sum(r['trace_equal_old'] for r in rows),
             lock_count_mean=st.mean(r['lock_count'] for r in rows),integral_mean=st.mean(r['integral'] for r in rows),
             precheck_fallback=sum(r['precheck_fallback'] for r in rows),
             raw_bounded_cycle=sum(r['raw_bounded_cycle'] for r in rows)) for (cohort,lat,m),rows in sorted(cells.items())])
    for study,name in [('4B','large_scale_breakdown'),('4C','physical_deadline')]:
        csvwrite(name,[dict(scale=r['group'][2:],stratum=r['stratum'],method=r['method'],n=r['n'],seed_blocks=r['seed_blocks'],
              **{key:r.get(key) for key in ('closure_s_mean','rollout_s_mean','calendar_s_mean','frontier_s_mean','total_s_mean',
                         'makespan_mean','core_sum','core_accepted_sum','full_aborts_sum','recert_rechecks_sum','recert_trimmed_sum','recert_abstained_sum')},
              core_acceptance= float(r['core_accepted_sum'])/float(r['core_sum']) if float(r['core_sum']) else None)
              for r in summaries if r['study']==study])

if __name__=='__main__':
    counts={s:sum(1 for _ in read(s)) for s in EXPECTED}
    assert counts==EXPECTED,(counts,EXPECTED)
    cells=collect()
    aggregate(cells)
    gap(cells)
    dedicated_tables()
    csvwrite('stability_certificates',read('radius'))
    dump(ROOT/'campaign_counts.json',counts)
