"""Run rolling cohorts after the closure gate on this host."""
import json
import sys
from common import ROOT, managed_map
from cohorts import missions
from study2 import run_group, fit_folds
from pathlib import Path
import hashlib
import fapr.twosided

def gate():
    r=json.loads((ROOT/'soundness_2s_pass.json').read_text())
    assert r['passed'] and r['envelope_sha256']==hashlib.sha256(Path(fapr.twosided.__file__).read_bytes()).hexdigest()

if __name__=='__main__':
    gate()
    for stage in sys.argv[1:]:
        if stage=='ev':
            fit_folds()
        specs=list(missions())
        for _ in managed_map(run_group, [(stage,s) for s in specs],64):
            pass
        assert len(list((ROOT/stage).glob('*.json')))==len(specs)
        print(stage, len(specs), flush=True)
