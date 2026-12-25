"""Use the frozen instance constructors and their original seeds and schedules."""
from fapr import degradation_study as ds, run_experiments as exp
from fapr.instances import make_degradation_instance


def missions():
    for s in exp.jobs(1, {}):
        if s['latency'] == 3:
            yield dict(s, group='A', mission=f"{s['topology']}-{s['scale']}-{s['seed']}")
    for s in ds.specs():
        if s['latency'] == 3:
            yield dict(s, group='B', scale=s['nrobots'], tasks=s['ntasks'])


def instance(s):
    if s['group'] == 'A':
        return exp.mission_input(s, 1)
    if s['group'] == 'B':
        a = make_degradation_instance(s['seed'], s['scale'], s['tasks'], s['topology'], s['K'])
        return a, [f['trigger_task'] for f in a['degradation_events']]
    a = exp.build(s)
    return a, [a['trigger_task']]
