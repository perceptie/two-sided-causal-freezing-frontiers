import csv
import hashlib
import itertools
import json
import math
import random
from collections import Counter,defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import median
from analysis import EXPECTED,read
from common import ROOT,dump
from exact_stats import signed_rank
from fapr.pd_split import DualCertificate,verify_dual_certificate
from fapr.simulator import digest
from report import load
from study2 import FACTORS,POLICIES,EV,KAPPAS

def stats_oracle():
    rng=random.Random(992)
    for n in range(1,11):
        for _ in range(9):
            xs=[rng.choice((-3,-2,-1,0,1,2,3)) for _ in range(n)]
            absval=[abs(v) for v in xs if v]
            ranks=[1+sum(y<x for y in absval)+Fraction(absval.count(x)-1,2) for x in absval]
            target=sum(r for r,x in zip(ranks,(v for v in xs if v)) if x>0)
            cutoff=min(target,sum(ranks)-target)
            k=sum(sum(r for b,r in zip(bits,ranks) if b)<=cutoff for bits in itertools.product((0,1),repeat=len(ranks)))
            assert signed_rank(xs)==min(Fraction(1),Fraction(2*k,2**len(ranks)))
    assert signed_rank([1]*100)==Fraction(1,2**99)

def verify():
    stats_oracle()
    prov=json.loads((ROOT/'provenance.json').read_text())
    assert prov['complete'] and prov['workers']==64
    for f,h in prov['sources'].items():
        assert hashlib.sha256(Path(f).read_bytes()).hexdigest()==h,f
    counts={k:sum(1 for _ in read(k)) for k in EXPECTED}
    assert counts==EXPECTED
    gate=json.loads((ROOT/'soundness_2s_pass.json').read_text())
    assert gate['passed'] and gate['shock_4x']['task_start_finish_pairs']==21000
    ledger={}
    central={}
    for stage in ('baseline','policies','cal','ev'):
        for r in read(stage):
            idx=r['group'],r['mission']
            identity=(r['instance_hash'],tuple(r['designated_triggers']),r['seed'])
            assert ledger.setdefault(idx,identity)==identity
            if stage=='policies' and r['method']=='fapr_2s_layered':
                central[r['mission']]=r
    assert len(ledger)==200
    by=defaultdict(dict)
    for r in read('solver'):
        key=(r['mission'],str(r['alpha']))
        by[key][r['method']]=r
        if r['method']=='pd_split_cert':
            pr,cert=r['frontier'],r['certificate']
            assert digest(dict(pr,collateral={int(j):v for j,v in pr['collateral'].items()}))==r['frontier_sha256']
            proof=DualCertificate(tuple(map(Fraction,cert['theta'])),{j:{k:Fraction(v) for k,v in a.items()} for j,a in cert['mu'].items()})
            lb=verify_dual_certificate(pr['edges'],pr['weights'],proof,collateral=pr['collateral'],alpha=r['alpha'])
            assert str(lb)==cert['verified_lb'] and float(lb)==r['dual_lb']
    assert len(by)==350
    for solvers in by.values():
        assert len(solvers)==7 and len({r['frontier_sha256'] for r in solvers.values()})==1
        assert solvers['pd_split_cert']['locks']==solvers['pd_split_scalar']['locks']
    for stage,missions in [('large',20),('deadline',10)]:
        rows=list(read(stage))
        for n in (64,128,200):
            scale=[r for r in rows if r['scale']==n]
            assert len({r['mission'] for r in scale})==missions and len({r['seed'] for r in scale})==10
        for r in rows:
            assert sum(r[k] for k in ('rollout_s','closure_s','calendar_s','frontier_s'))<=r['total_s']+1e-7
            if r['method'].endswith('_recert'):
                assert r['core_accepted']==r['core']
                for t in r['transactions']:
                    assert t['effective_activation']==t['bundle']+3+r['gamma']*t['planning']
                    assert t['recert_min_lower'] is None or t['recert_min_lower']>t['effective_activation']
    for stage in ('hierarchy','radius'):
        rows=list(read(stage)); hashes=defaultdict(set)
        for r in rows:
            hashes[r['mission']].add(r['candidate_hash'])
        assert all(len(s)==1 for s in hashes.values())
    h=list(read('hierarchy'))
    assert len({(r['mission'],r['latency']) for r in h if r['original_360']})==360
    units=[r for r in rows if r['prices']=='unit']
    unit_classes=Counter(r['category'] for r in units)
    assert unit_classes=={'boundary':42,'infinite':3,'positive_finite':26,'positive_premium':433},unit_classes
    assert not any(r['clip_crossing'] for r in units)
    assert all(r['exact_root']==r['full_family_ratio'] for r in rows)
    data=load('paired_statistics')
    keys=('study','group','stratum','method','reference','metric','level')
    pairs={tuple(r[k] for k in keys):r for r in data}
    assert len(data)==len(pairs)
    primary=load('primary_baseline_contrasts')
    for r in primary:
        p=pairs[tuple(r[k] for k in keys)]
        for k in ('n','nonzero','p_exact','ci95_low','ci95_high','mean_difference','holm_primary_p','holm_headline8_p'):
            assert r[k]==p[k],(k,r,p)
    fx=json.loads((ROOT/'study6_forensic_case.json').read_text())
    tr=fx['complete_episode']['transactions'][fx['epoch_index']]
    f=tr['forensic']
    assert central[fx['mission']]['trace_hash']==fx['verified_sha256']['episode_events']
    assert central[fx['mission']]['transactions'][fx['epoch_index']]['bundle_hash']==fx['verified_sha256']['public_bundle']
    assert digest(f['old_edge_counterfactuals'][0]['actual_events'])==fx['verified_sha256']['counterfactual_events']
    assert len(tr['candidate_screen'])==24 and f['z_aware']['feasible'] and not f['z_aware']['missing']
    rec=[r for r in read('deadline') if r['method'].endswith('_recert')]
    dump(ROOT/'verification.json',dict(counts=counts,verified_sources=len(prov['sources']),signed_rank_oracle_cases=91,
        identical_statistical_rows=len(primary),paired_rows=len(data),audited_dual_certificates=len(by),
        forensic_hashes=len(fx['verified_sha256']),matched_rolling_missions=len(ledger),
        core=sum(r['core'] for r in rec),core_accepted=sum(r['core_accepted'] for r in rec),
        clip_crossings={name:sum(r['clip_crossing'] for r in rows if r['prices']==name) for name in ('unit','heterogeneous')}))

if __name__=='__main__':
    verify()
