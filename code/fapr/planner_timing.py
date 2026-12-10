"""Exclusive planner component timings within one independent mission worker."""
from contextlib import ExitStack, contextmanager
from time import perf_counter
from unittest.mock import patch


class PlannerTimes:
    def __init__(self):
        self.values = dict.fromkeys(('closure_s', 'calendar_s', 'rollout_s', 'frontier_s'), 0.)

    def wrap(self, key, fn):
        def measured(*args, **kwargs):
            start = perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                self.values[key] += perf_counter() - start
        return measured

    @contextmanager
    def instrument(self, planner, repair):
        # Distinct top-level call sites. A wrapped cover calls the original
        # solver APIs, so its internal frontier work is counted exactly once.
        groups = [(planner, 'closure_s', ('compute_twosided_bounds','compute_spacetime_bounds')),
                  (repair, 'closure_s', ('public_bounds',)),
                  (planner, 'calendar_s', ('pinned_checkpoint',)),
                  (planner, 'rollout_s', ('simulate','conditional_simulate')),
                  (repair, 'rollout_s', ('simulate',)),
                  (planner, 'frontier_s', ('cover','exposure')),
                  (repair, 'frontier_s', ('frontier_problem','solve_fast','solve_exact','exposure'))]
        with ExitStack() as stack:
            for module, key, names in groups:
                for name in names:
                    stack.enter_context(patch.object(module, name, self.wrap(key, getattr(module,name))))
            yield
