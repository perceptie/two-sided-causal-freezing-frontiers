from statistics import median
from time import perf_counter
from common import ROOT,dump
from fapr.tests.reference_twosided import compute_twosided_bounds as dense
from fapr.twosided import compute_twosided_bounds as indexed
from fapr import run_experiments as exp
from fapr.simulator import observe, public_instance, simulate


def timings():
    rows=[]
    for n in (8,16,32,64,128,200):
        spec=next(s for s in exp.jobs(3,{}) if s['scale']==n and s['topology']=='spatial_warehouse')
        a=exp.build(spec)
        t=a['trigger_time']
        st=simulate(a,until=t)
        obs=[observe(a,st,a['tasks'][a['trigger_task']]['team'][0])]
        p=dict(public_instance(a),decision_time=t)
        out={}
        for rep in range(4):
            modes=[('dense',dense),('indexed',indexed)]
            for name,fn in modes if rep%2==0 else reversed(modes):
                tic=perf_counter()
                e=fn(p,obs,t+3)
                out[name]=e
                rows.append(dict(scale=n,tasks=len(a['tasks']),seed=spec['seed'],rep=rep,method=name,seconds=perf_counter()-tic))
            for key in ('starts','finishes','feedback_edges','must_start','start_upper'):
                assert out['dense'][key]==out['indexed'][key]
    dump(ROOT/'closure_benchmark.json',rows)

if __name__=='__main__':
    timings()
