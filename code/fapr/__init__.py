"""Frontier-aware plan repair for heterogeneous robot coalitions."""
from .instances import make_instance
from .simulator import simulate, observe, public_instance, replay, transaction, commit, run_rolling_episode
from .repair import METHODS, plan_repair
from .frontiers import solve_exact, solve_fast, frontier_problem, pareto_sweep
from .stability_radius import stability_radius
from .spacetime import compute_spacetime_bounds
from .twosided import compute_twosided_bounds, prune_doomed_units
from .pd_split import DualCertificate, solve_pd_split, solve_fast_hybrid, verify_dual_certificate
from .partial_commit import conflict_closed, survivors, units, transaction as partial_transaction
from .pinned_rollout import NoPrefix, pinned_checkpoint

__all__ = ["make_instance", "simulate", "observe", "public_instance", "replay", "transaction",
           "commit", "run_rolling_episode", "METHODS", "plan_repair", "solve_exact", "solve_fast",
           "frontier_problem", "pareto_sweep", "stability_radius", "compute_spacetime_bounds",
           "compute_twosided_bounds", "prune_doomed_units", "DualCertificate", "solve_pd_split",
           "solve_fast_hybrid", "verify_dual_certificate", "conflict_closed", "survivors", "units",
           "partial_transaction", "NoPrefix", "pinned_checkpoint"]

