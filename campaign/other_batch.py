"""Fresh independent fixed-frontier, deadline, stability and semantic jobs."""
import json
import sys
from pathlib import Path
from common import ROOT, dump, managed_map
from rolling_batch import gate
from benchmarks import hierarchy,solver,large,stress,REGIMES
from radius import radius
from cohorts import instance
from fapr import run_experiments as exp

def jobs(stage):
    if stage=='hierarchy':
        return list(exp.jobs(0,{}))
    if stage=='radius':
        return list(exp.jobs(4,json.loads(Path('source_candidates.json').read_text())['cases']))
    if stage in ('large','deadline','solver'):
        base=[dict(s,group='scale',mission=s['key'],latency=3) for s in exp.jobs(3,{}) if s['scale']!=96]
        if stage=='solver':
            extra=[dict(s,topology='industrial_workcell',key=f"industrial_workcell-{s['scale']}-{s['seed']}",
                        mission=f"industrial_workcell-{s['scale']}-{s['seed']}")
                   for s in base if s['topology']=='random_dag' and s['seed']<=4005]
            return base+extra
        return [s for s in base if s['scale'] in (64,128,200) and (stage=='large' or
                 (s['topology']=='spatial_warehouse')==bool((s['seed']+int(s['scale']==128))%2))]
    if stage=='stress':
        tops=exp.TOPOLOGIES
        return [dict(group=reg,regime=reg,topology=tops[(i+2*k)%len(tops)],scale=16,tasks=100,K=2+i%3,
                load='dense',latency=3,seed=3001+i,mission=f'{tops[(i+2*k)%len(tops)]}-16-{3001+i}-{reg}')
                for reg in REGIMES for i in range(10) for k in range(2)]
    raise ValueError(stage)

def run(item):
    stage,s=item
    fn={'solver':solver,'hierarchy':hierarchy,'stress':stress,'radius':radius,'large':large,'deadline':large}[stage]
    r=fn(s,True) if stage=='deadline' else fn(s)
    dump(ROOT/stage/(s.get('mission',s.get('key'))+'.json'),r)

if __name__=='__main__':
    gate()
    # Long and short jobs share one 64-process pool.
    items=[(stage,s) for stage in sys.argv[1:] for s in jobs(stage)]
    for _ in managed_map(run,items,64):
        pass
