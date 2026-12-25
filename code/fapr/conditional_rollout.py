"""Forecast of successful validation conditional on edited tasks remaining unstarted.

The public-only forecast adds a task-level admission veto to the same dispatch
loop through PREPARE. This is a conditional scenario, never used by execution.
Compile an isolated function object from the pinned dependency and refuse
unexpected source; no file or imported module is modified.
"""
import ast
import inspect
from fapr import simulator


def make_conditioned():
    tree=ast.parse(inspect.getsource(simulator.simulate))
    fn=tree.body[0]
    fn.args.kwonlyargs.append(ast.arg(arg='vetoed_tasks'))
    fn.args.kw_defaults.append(ast.Constant(None))
    matches=[x for x in ast.walk(fn) if isinstance(x,ast.If) and
             ast.unparse(x.test)=='not edges[i].isdisjoint(busy)']
    if len(matches)!=1: raise RuntimeError('unsupported frozen dispatcher')
    matches[0].test=ast.BoolOp(ast.Or(),[ast.parse('vetoed_tasks and i in vetoed_tasks',mode='eval').body,matches[0].test])
    guard = 'math.isinf(event) and (not held or math.isinf(target))'
    boundaries = [node for node in ast.walk(fn) if isinstance(node, ast.If)
                  and ast.unparse(node.test) == guard]
    if len(boundaries) != 1:
        raise RuntimeError('unsupported frozen deadlock guard')
    boundaries[0].test = ast.parse(
        'math.isinf(event) and ((not held and not vetoed_tasks) or math.isinf(target))',
        mode='eval').body
    namespace=dict(vars(simulator))
    exec(compile(ast.fix_missing_locations(tree),'<public conditional rollout>','exec'),namespace)
    return namespace['simulate']


conditional_simulate=make_conditioned()
