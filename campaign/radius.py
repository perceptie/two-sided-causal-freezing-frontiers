import json
import math
from fractions import Fraction
from pathlib import Path
from fapr import run_experiments as exp
from fapr.simulator import digest,role_groups
from fapr.stability_radius import compare_radius_formulas,stability_radius

PAIRS=(('direct','static_eq'),('causal_direct','causal_eq'),('prec_direct','causal_eq_certified'))

def operational(resource, roles):
    """Station 0.4–0.6, standard 1.0–1.2, specialist 3.6–5.0 in fixed price units."""
    i=int(resource[1:])
    if resource.startswith('s'):
        return Fraction(4+i%3,10)
    group=next(k for k,members in enumerate(roles) if i in members)
    return Fraction(10+i%3 if group==0 else 36+(5*(group-1)+i%5)%15,10)

def radius(s):
    if s.get('kind')=='legacy' and exp.ARCHIVE is None:
        exp.ARCHIVE=json.loads(Path('source_candidates.json').read_text())['cases']
    data=exp.fixed_input(s)
    a,state,p,obs,forecast,c=data
    probs=exp.problem_data(data,3)
    rows=[]
    for direct,eq in PAIRS:
        d,e=probs[direct]['edges'],probs[eq]['edges']
        for name in ('unit','heterogeneous'):
            roles=role_groups(a)
            w={r:1 if name=='unit' else operational(r,roles) for r in probs[direct]['weights']}
            root,full,naive,L,premium,category=compare_radius_formulas(d,e,w)
            oracle=stability_radius(d,e,{r:int(v*10) for r,v in w.items()},backend='br')['radius']/10
            assert root==full and (math.isinf(root) and math.isinf(oracle) or abs(float(root)-oracle)<1e-10)
            crossing=bool(math.isfinite(root) and L and root>min(w[r] for r in L))
            error=0 if root==naive else root-naive
            rows.append(dict(mission=s['key'],candidate_hash=digest(c),instance_hash=digest(a),scale=a['nrobots'],
                 seed=a['seed'],direct=direct,equivalent=eq,prices=name,weights={r:str(v) for r,v in w.items()},
                 exact_root=str(root),full_family_ratio=str(full),minimal_only_ratio=str(naive),naive_error=str(error),
                 clip_crossing=crossing,witness=sorted(L) if L is not None else None,
                 premium=str(premium),category=category,full_family_error='0',oracle_radius=None if math.isinf(oracle) else oracle))
    return rows
