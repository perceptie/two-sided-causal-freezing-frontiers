"""One clean run root, frozen sources, and a single 64-process simulation pool."""
import argparse
import datetime
import hashlib
from importlib.metadata import distribution
import itertools
import json
import multiprocessing
import os
from pathlib import Path
import platform
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
import numpy, scipy, pulp
from common import ROOT,SOURCE_CANDIDATES,dump
from cohorts import missions
from rolling_batch import gate
from study2 import run_group,fit_folds
from other_batch import jobs,run
from forensic import extract
from closure_bench import timings
from fapr.verify_theorems import verify_solvers
from twosided_semantics_audit import exact_audit,mid_audit,fixtures,w

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def source_digest():
    return {str(p):sha(p) for base in ('code','campaign') for p in sorted(Path(base).rglob('*'))
            if p.is_file() and (p.suffix in ('.py','.sh') or p.name=='legacy_reference.json.gz')}

def one(item):
    stage,s=item
    if stage in ('baseline','policies','cal','ev'):
        return run_group(item)
    if stage=='semantics':
        val={'exact':lambda:exact_audit(1024,w.SEED),'mid':lambda:mid_audit(512,w.SEED+30),'fixtures':fixtures}[s]()
        return dump(ROOT/('semantics_'+s+'.json'),val)
    if stage=='clipping':
        return dump(ROOT/'rational_lp_120.json',verify_solvers('br',120))
    return run(item)

def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def main(preflight=False):
    if not __debug__:
        raise SystemExit('Campaign checks require assertions. Unset PYTHONOPTIMIZE.')
    if ROOT.exists() or ROOT.is_symlink():
        raise FileExistsError('Use a fresh copy without a results/ directory.')
    if not preflight and sys.platform!='linux':
        raise SystemExit('The full 64-process campaign requires Linux. Use --preflight for local checks.')
    sources=source_digest()
    solver=pulp.PULP_CBC_CMD()
    if not solver.available():
        raise SystemExit('PuLP requires an executable bundled CBC solver.')
    cbc=Path(solver.path)
    cpuinfo=Path('/proc/cpuinfo')
    provenance=dict(started_utc=utc(),hostname=platform.node(),user=os.environ.get('USER'),
        platform=platform.platform(),cpu_count=os.cpu_count(),
        available_cpus=len(os.sched_getaffinity(0)) if hasattr(os,'sched_getaffinity') else None,
        cpu_model=next((v.split(':',1)[1].strip() for v in cpuinfo.read_text().splitlines()
                        if v.startswith('model name')),'unknown') if cpuinfo.is_file() else 'unknown',
        run_directory=str(Path.cwd()),workers=64,python=sys.version,python_sha256=sha(Path(sys.executable)),
        snapshot_sha256=hashlib.sha256(json.dumps(sources,sort_keys=True).encode()).hexdigest(),
        dependency_record_sha256={name:hashlib.sha256(distribution(name).read_text('RECORD').encode()).hexdigest()
                                  for name in ('numpy','scipy','pulp')},
        executable=sys.executable,numpy=numpy.__version__,scipy=scipy.__version__,pulp=pulp.__version__,
        cbc=str(cbc),cbc_sha256=sha(cbc),cbc_version=subprocess.check_output([cbc,'-version'],text=True).splitlines()[:3],
        env={k:os.environ[k] for k in ('PYTHONHASHSEED','OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS')},
        sources=sources,source_candidates_sha256=sha(SOURCE_CANDIDATES))
    all_missions=list(missions())
    stages={stage:jobs(stage) for stage in ('deadline','large','hierarchy','solver','radius','stress')}
    legacy=sum(s['kind']=='legacy' for s in stages['radius'])
    if legacy!=48:
        raise ValueError(f'Expected 48 archived candidates in {SOURCE_CANDIDATES}, found {legacy}')
    if preflight:
        print(f"Python {platform.python_version()}, NumPy {numpy.__version__}, SciPy {scipy.__version__}, "
              f"PuLP {pulp.__version__}, CBC {provenance['cbc_version']}")
        print(f"Prepared {len(all_missions)} missions and {len(stages['radius'])} radius jobs "
              f"({legacy} archived). Full execution requires Linux and uses 64 processes.")
        return
    ROOT.mkdir()
    dump(ROOT/'provenance.json',provenance)
    subprocess.run([sys.executable,'-B','campaign/gate_2s.py','--workers','64'],check=True)
    gate()
    stages.update(semantics=['exact','mid','fixtures'],clipping=[None],cal=all_missions,policies=all_missions,baseline=all_missions)
    # Interleave workload classes to keep long deadline and exact-semantics jobs busy.
    batches=[[(stage,s) for s in specs] for stage,specs in stages.items()]
    items=[x for group in itertools.zip_longest(*batches) for x in group if x is not None]
    with ProcessPoolExecutor(max_workers=64,mp_context=multiprocessing.get_context('fork')) as pool:
        pending={pool.submit(one,item):item for item in items}
        remaining_cal=len(all_missions)
        while pending:
            done,_=wait(pending,return_when=FIRST_COMPLETED)
            for f in done:
                item=pending.pop(f)
                try:
                    f.result()
                except Exception as err:
                    print('failed cell',item,repr(err),flush=True)
                    raise
                if item[0]=='cal':
                    remaining_cal-=1
                    if remaining_cal==0:
                        fit_folds()
                        for spec in all_missions:
                            job=('ev',spec)
                            pending[pool.submit(one,job)]=job
    dump(ROOT/'study6_forensic_case.json',extract())
    timings()
    assert sources==source_digest()
    assert provenance['source_candidates_sha256']==sha(SOURCE_CANDIDATES)
    provenance.update(finished_utc=utc(),complete=True)
    dump(ROOT/'provenance.json',provenance)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight',action='store_true',help='check inputs and dependencies without running experiments')
    main(parser.parse_args().preflight)
