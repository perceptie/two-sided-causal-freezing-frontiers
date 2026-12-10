"""One clean run root, frozen sources, and a single 64-process simulation pool."""
import datetime
import hashlib
from importlib.metadata import distribution
import itertools
import json
import multiprocessing
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
import numpy, scipy, pulp
from common import ROOT,dump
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

def main():
    if ROOT.exists():
        raise FileExistsError('start in a clean run directory')
    ROOT.mkdir()
    sources=source_digest()
    cbc=Path(pulp.PULP_CBC_CMD().path)
    provenance=dict(started_utc=utc(),hostname=platform.node(),user=os.environ.get('USER'),
        platform=platform.platform(),cpu_count=os.cpu_count(),available_cpus=len(os.sched_getaffinity(0)),
        cpu_model=next((v.split(':',1)[1].strip() for v in Path('/proc/cpuinfo').read_text().splitlines()
                        if v.startswith('model name')),'unknown'),
        run_directory=str(Path.cwd()),workers=64,python=sys.version,python_sha256=sha(Path(sys.executable)),
        snapshot_sha256=hashlib.sha256(json.dumps(sources,sort_keys=True).encode()).hexdigest(),
        dependency_record_sha256={name:hashlib.sha256(distribution(name).read_text('RECORD').encode()).hexdigest()
                                  for name in ('numpy','scipy','pulp')},
        executable=sys.executable,numpy=numpy.__version__,scipy=scipy.__version__,pulp=pulp.__version__,
        cbc=str(cbc),cbc_sha256=sha(cbc),cbc_version=subprocess.check_output([cbc,'-version'],text=True).splitlines()[:3],
        env={k:os.environ[k] for k in ('PYTHONHASHSEED','OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS')},
        sources=sources,source_candidates_sha256=sha(Path('source_candidates.json')))
    dump(ROOT/'provenance.json',provenance)
    subprocess.run([sys.executable,'-B','campaign/gate_2s.py','--workers','64'],check=True)
    gate()
    all_missions=list(missions())
    stages={stage:jobs(stage) for stage in ('deadline','large','hierarchy','solver','radius','stress')}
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
    provenance.update(finished_utc=utc(),complete=True)
    dump(ROOT/'provenance.json',provenance)

if __name__=='__main__':
    main()
