"""Public-envelope, certified-cover, partial-replay, and checkpoint regressions."""
import copy
import itertools
import math
import random
import unittest
from fractions import Fraction

from fapr import (
    DualCertificate, NoPrefix, compute_spacetime_bounds, compute_twosided_bounds,
    conflict_closed, make_instance, observe, partial_transaction, pinned_checkpoint,
    prune_doomed_units, public_instance, simulate, solve_exact, solve_fast_hybrid,
    solve_pd_split, survivors, transaction, units, verify_dual_certificate,
)
from fapr.causal_bounds import precedence_minimal_changed, public_bounds
from fapr.frontiers import LEX
from fapr.repair import _forecast_instance
from fapr.simulator import base_plan, phase_clock, resources
from fapr.tests.test_fapr import instance


def tiny():
    a = instance([[0], [0], [0]], [0, 1, 2], [3., 2., 1.])
    a.update(travel_enabled=True, robot_speed=1., station_coords=[[0, 0], [4, 0], [8, 0]])
    return a


class EnvelopeTests(unittest.TestCase):
    def test_spacetime_metric_and_local_closure(self):
        a = tiny()
        p = public_instance(a)
        obs = [observe(a, simulate(a, until=1), 0)]
        starts, _ = compute_spacetime_bounds(p, obs)
        self.assertEqual(starts[1], 7)
        self.assertGreater(starts[1], public_bounds(p, obs)[0][1])
        self.assertLessEqual(starts[2], simulate(a)["started"][2])

        a = instance([[0], [2], [0, 2], [1]], range(4), [5., 5., 1., 1.], [[], [], [], [2]])
        obs = [dict(robot=r, sampled_at=end, complete_history=False, active=[],
                    completed=[dict(task=i, start=start, end=end)])
               for r, i, start, end in [(0, 0, 0., 5.), (2, 1, 5., 10.)]]
        self.assertEqual(compute_spacetime_bounds(public_instance(a), obs)[0][2:], [10., 11.])

    def test_public_boundary(self):
        a = tiny()
        p = dict(public_instance(a), decision_time=1)
        snap = observe(a, simulate(a, until=1), 0)
        for bad_public, obs in [
            (a, []), (dict(p, degradation_events=[]), []),
            (dict(p, prior_start_upper={1: 2}), []),
            (dict(p, fault_announcements=[dict(time=2, trigger_task=0, robots=[0], factor=2)]), []),
            (p, [dict(snap, sampled_at=2)]), (p, [dict(snap, running={})]),
            (p, [dict(snap, active=[dict(snap["active"][0], end=3)])]),
            (p, [dict(snap, active=[], completed=[dict(task=0, start=0, end=2)])]),
        ]:
            for routine in (compute_spacetime_bounds, compute_twosided_bounds):
                with self.subTest(routine=routine.__name__), self.assertRaises(ValueError):
                    routine(bad_public, obs)
        for kwargs in ({"a": 0}, {"d_max_mode": "bounded"}, {"d_max_mode": "missing"},
                       {"history_mode": "missing"}):
            with self.assertRaises(ValueError):
                compute_twosided_bounds(p, [snap], **kwargs)

    def test_indexed_closure_matches_dense_reference(self):
        from fapr.tests.reference_twosided import compute_twosided_bounds as reference
        import struct
        for n in (8, 16, 32, 64):
            for top in ('random_dag', 'industrial_workcell', 'spatial_warehouse'):
                a = make_instance(1423+n, n, 2*n, topology=top, K=2, load='dense')
                now = a['trigger_time']
                state = simulate(a, until=now)
                obs = [observe(a, state, r) for r in a['tasks'][a['trigger_task']]['team']]
                p = dict(public_instance(a), decision_time=now, d_max_mult=4, fault_free_until=now+3)
                for cap in ('bounded', 'unbounded'):
                    for mode in ('full', 'trigger_only'):
                        args = p, obs, now+3, cap, mode
                        expect, got = reference(*args), compute_twosided_bounds(*args)
                        for key in ('starts', 'finishes', 'start_upper'):
                            pack = lambda row: struct.pack(f'{len(row)}d', *row)
                            self.assertEqual(pack(expect[key]), pack(got[key]), (n, top, cap, mode, key))
                        for key in ('must_start', 'feedback_edges', 'feedback_arcs'):
                            self.assertEqual(expect[key], got[key], (n, top, cap, mode, key))

    def test_hidden_tape_independence(self):
        a = tiny()
        state = simulate(a, until=1)
        obs = [observe(a, state, 0)]
        b = copy.deepcopy(a)
        b["actual_durations"][2] *= 4
        b["degradation_events"] = [dict(trigger_task=2, robots=[0], factor=4)]
        def envelope(world):
            result = compute_twosided_bounds(public_instance(world, state=state), obs, 4)
            return {k: v for k, v in result.items() if k != "doom_check"}
        self.assertEqual(envelope(a), envelope(b))

    def test_jps_and_coupled_feedback(self):
        a = instance([[0], [0], [1]], range(3), [4., 6., 1.], [[], [], [0, 1]])
        p = public_instance(a)
        simple = compute_twosided_bounds(p, [], 0, history_mode="trigger_only", use_jps=False)
        joined = compute_twosided_bounds(p, [], 0, history_mode="trigger_only")
        self.assertEqual(simple["starts"][2], 6)
        self.assertLessEqual(joined["starts"][2], 10)
        self.assertAlmostEqual(joined["starts"][2], 10, delta=8*math.ulp(10.))
        self.assertGreater(joined["jps_lifts"], 0)

        a = instance([[0], [1], [1]], range(3), [3., 2., 1.], [[], [0], [0]])
        p = dict(public_instance(a), decision_time=3)
        state = simulate(a, until=3)
        obs = [observe(a, state, 0)]
        e = compute_twosided_bounds(p, obs, 4)
        self.assertIn(1, e["unobs_must_start"])
        self.assertIn((1, 2), e["feedback_edges"])
        self.assertEqual(e["starts"][2], 5)
        self.assertEqual(e["doom_check"]({1, 2}), {1})
        old = base_plan(a)
        proposal = copy.deepcopy(old)
        proposal[1]["priority"] = proposal[2]["priority"] = -1.
        self.assertFalse(prune_doomed_units(units(p, old, proposal, "atomic"), e["must_start"]))
        self.assertEqual(prune_doomed_units(units(p, old, proposal, "task"), e["must_start"]),
                         [frozenset({2})])
        _, receipt = transaction(a, state, proposal, {"r1", "s1", "s2"}, 1)
        self.assertEqual(receipt["status"], "ABORTED")

    def test_fixed_point_against_inclusive_dispatch_and_shocks(self):
        positive = 0
        for seed, topology in [(1001, "spatial_warehouse"), (1002, "layered_merge")]:
            a = make_instance(seed, 8, 36, topology=topology, K=2, load="dense")
            nominal = [t["duration"] for t in a["tasks"]]
            for tape in (nominal, [4*d for d in nominal],
                         [4*d if i % 3 == 0 else d for i, d in enumerate(nominal)]):
                a["actual_durations"] = tape
                truth = simulate(a)
                for rank in (0, 12, 25):
                    now = sorted(truth["finished"].values())[rank]
                    activation = now + 3
                    state = simulate(a, until=now)
                    actual = simulate(a, resume=state, until=activation)["started"]
                    obs = [observe(a, state, r) for r in (1, 2)]
                    p = dict(public_instance(a), decision_time=now, fault_free_until=activation, d_max_mult=4)
                    for mode in ("unbounded", "bounded"):
                        full = compute_twosided_bounds(p, obs, activation, mode)
                        trigger = compute_twosided_bounds(p, obs, activation, mode, "trigger_only")
                        self.assertLessEqual(trigger["must_start"], full["must_start"])
                        for result in (full, trigger):
                            for i, lower in enumerate(result["starts"]):
                                self.assertLessEqual(lower, truth["started"][i]+1e-8)
                                self.assertLessEqual(result["finishes"][i], truth["finished"][i]+1e-8)
                                self.assertLessEqual(truth["started"][i], result["start_upper"][i]+1e-8)
                            self.assertLessEqual(result["must_start"], actual.keys())
                            changed = set(range(rank % 3, 36, 3))
                            self.assertLessEqual(result["doom_check"](changed), actual.keys() & changed)
                            positive += len(result["unobs_must_start"])
                        for i in range(36):
                            self.assertGreaterEqual(full["starts"][i]+1e-8, trigger["starts"][i])
                            self.assertGreaterEqual(full["finishes"][i]+1e-8, trigger["finishes"][i])
                            self.assertLessEqual(full["start_upper"][i], trigger["start_upper"][i]+1e-8)
        self.assertGreater(positive, 0)

    def test_history_certificate_and_release_boundary(self):
        a = tiny()
        p = dict(public_instance(a), decision_time=1, wc_epoch=1, prior_start_upper={0: 0})
        self.assertIn(0, compute_twosided_bounds(p, [], 1)["must_start"])
        self.assertNotIn(0, compute_twosided_bounds(p, [], 1, history_mode="trigger_only")["must_start"])


class RadiusFormulaTests(unittest.TestCase):
    def test_crossing_can_require_nonminimal_competitor(self):
        from fapr.stability_radius import compare_radius_formulas
        direct = [{0,2},{1,2}]
        equiv = direct + [{2}]
        root, full, naive, witness, _, category = compare_radius_formulas(direct,equiv,{0:1,1:20,2:4})
        self.assertEqual((root,full,naive),(Fraction(8),Fraction(8),Fraction(17,3)))
        self.assertEqual(witness, {0,1})
        self.assertEqual(category, 'positive_finite')


class PrimalDualTests(unittest.TestCase):
    def check(self, edges, weights, jobs, alpha):
        optimum = solve_exact(edges, weights, jobs, alpha, backend="br").objective
        rank = max(map(len, edges), default=1)
        for solver in (solve_pd_split, solve_fast_hybrid):
            locks, obj, lb, _, proof = solver(edges, weights, jobs, alpha, return_certificate=True)
            lower = verify_dual_certificate(edges, weights, proof, collateral=jobs, alpha=alpha)
            self.assertEqual(lb, float(lower))
            self.assertTrue(all(locks & e for e in edges))
            self.assertLessEqual(lb, optimum+1e-9)
            self.assertLessEqual(optimum, obj+1e-9)
            self.assertLessEqual(obj, rank*lb+1e-9)

    def test_rank_bound_across_sparse_and_shared_accounts(self):
        rng = random.Random(486)
        for _ in range(40):
            def edge():
                return set(rng.sample(range(8), rng.randint(1, 4)))
            edges = [edge() for _ in range(6)]
            jobs = {j: (edge(), rng.random()*5) for j in range(8)}
            weights = {r: rng.randint(0, 7)/3 for r in range(8)}
            for alpha in (LEX, 0, .1, 2, math.inf):
                self.check(edges, weights, jobs, alpha)

    def test_three_term_prizes_and_duplicate_rows(self):
        # Robot weight + union-valued disturbance + one independent omission prize.
        edges = [{"a", "b"}, {"b", "omit"}, {"a", "b"}]
        weights = {"a": 1, "b": 9, "omit": 2}
        jobs = {"j": ({"a", "b"}, 4)}
        locks, obj, *_ = solve_pd_split(edges, weights, jobs, .5)
        self.assertEqual((locks, obj), ({"a", "omit"}, 5))
        for alpha in (LEX, 0, .5, 2, math.inf):
            self.check(edges, weights, jobs, alpha)
        self.check([], {}, {}, LEX)

    def test_reject_forged_certificate_exactly(self):
        edges, weights, jobs = [{"a", "b"}], {"a": 0, "b": 0}, {"j": ({"a", "b"}, 1)}
        _, _, _, _, proof = solve_pd_split(edges, weights, jobs, 1, return_certificate=True)
        self.assertEqual(verify_dual_certificate(edges, weights, proof, jobs, 1), Fraction(1, 2))
        for bad in (DualCertificate((1,), {"j": {"a": 1, "b": 1}}),
                    DualCertificate((Fraction(1, 2),), {}),
                    DualCertificate((Fraction(1, 2),), {"j": {"z": 1}}),
                    DualCertificate((-1,), {}), DualCertificate((), {})):
            with self.assertRaises(ValueError):
                verify_dual_certificate(edges, weights, bad, jobs, 1)


class PartialCommitTests(unittest.TestCase):
    def test_conflict_closure_for_every_core_subset(self):
        a = instance([[0], [1], [0], [2], [3]], range(5), [2.]*5, [[], [], [], [1], []])
        p, old = public_instance(a), base_plan(a)
        new = copy.deepcopy(old)
        new[0]["team"] = [1]
        for row in new.values():
            row["priority"] -= 1
        self.assertEqual(set(units(p, old, new, "cluster")), {frozenset(range(4)), frozenset({4})})
        for k in range(6):
            for core in itertools.combinations(old, k):
                safe = set(core)
                filtered, count = conflict_closed(p, old, new, safe, "cluster")
                groups = units(p, old, filtered, "cluster")
                self.assertTrue(all(g <= safe or g.isdisjoint(safe) for g in groups))
                self.assertLessEqual(safe, set().union(*groups))
                self.assertEqual(count, sum(new[i] != filtered[i] for i in old))
                self.assertLessEqual(safe, survivors(groups, set(old)-safe))

    def test_certified_core_survives_dispatch_and_protocol(self):
        commits = partial = 0
        for seed in range(4):
            a = make_instance(seed+102, 8, 32, topology="industrial_workcell", K=2)
            state = simulate(a, until=1)
            p, old = public_instance(a), state["plan"]
            obs = [observe(a, state, 0)]
            act = phase_clock(state["time"], 1)["protect"]
            bounds = compute_twosided_bounds(p, obs, act)
            safe = {i for i, start in enumerate(bounds["starts"]) if start > act}
            proposal = {i: dict(row, priority=row["priority"]-1) for i, row in old.items()}
            self.assertTrue(safe)
            for mode in ("cluster", "task"):
                filtered, _ = conflict_closed(p, old, proposal, safe, mode)
                groups = units(p, old, filtered, mode)
                # One old resource on each minimal core edge suffices.
                leases = {min(resources(p, old, i)) for i in precedence_minimal_changed(p, safe)}
                end, receipt = partial_transaction(a, state, filtered, leases, groups, safe, 1, [[0]]*4)
                self.assertEqual(receipt["core_accepted"], receipt["core"])
                self.assertEqual(receipt["core"], len(safe))
                self.assertTrue(all(end["plan"][i] == proposal[i] for i in safe))
                self.assertEqual(end["locks"], [])
                self.assertEqual(len(receipt["transcript"]), 4)
                self.assertEqual(len(simulate(a, resume=end)["finished"]), len(old))
                commits += receipt["core_accepted"]
                partial += receipt["partial"]
        self.assertGreater(commits, 0)
        self.assertGreater(partial, 0)

    def test_partial_and_atomic_receipts_at_boundaries(self):
        a = tiny()
        p, old = public_instance(a), base_plan(a)
        new = copy.deepcopy(old)
        new[0]["team"] = [1]
        new[2]["priority"] = -8
        state = simulate(a, until=0)
        for mode, expected in (("task", 1), ("atomic", 0)):
            end, row = partial_transaction(a, state, new, {"s2"}, units(p, old, new, mode),
                                           {2}, 1, [[], [], [], []])
            self.assertEqual(row["accepted"], expected)
            self.assertEqual(row["core_accepted"], expected)
            self.assertEqual(row["failed"], 1-expected)
            self.assertEqual(row["partial"], expected)
            self.assertEqual(end["plan"][0], old[0])
            self.assertEqual(end["plan"][2], new[2] if expected else old[2])
            if mode == "atomic":
                legacy, receipt = transaction(a, state, new, {"s2"}, 1)
                self.assertEqual(end["time"], legacy["time"])
                self.assertEqual(row["integral"], receipt["RT_hold_all"])
        with self.assertRaises(ValueError):
            partial_transaction(a, state, new, set(), [{0}], set(), 1, [])


class PinnedTests(unittest.TestCase):
    def test_certified_start_at_checkpoint_and_completion_only(self):
        a = instance([[0], [1]], [0, 1], [2., 5.])
        p = public_instance(a)
        snap = dict(robot=0, sampled_at=2., completed=[dict(task=0, end=2.)], active=[])
        standard = pinned_checkpoint(p, [snap], 2., _forecast_instance(p, [snap]))
        self.assertNotIn(1, standard['started'])
        certified = pinned_checkpoint(p, [snap], 2., must_start_upper=[0., 2.])
        self.assertEqual(certified['started'], {0: 0., 1: 0.})
        self.assertIn(1, certified['running'])
        empty = dict(robot=1, sampled_at=2., completed=[], active=[])
        with self.assertRaises(NoPrefix):
            pinned_checkpoint(p, [snap, empty], 2., must_start_upper=[0., 2.])

    def test_completion_only_can_start_before_latest_floor_imputation(self):
        a = instance([[0],[1]], [0,1], [3.,1.])
        p = public_instance(a)
        snap = dict(robot=0,sampled_at=8.,active=[],completed=[dict(task=0,end=8.)])
        cp = pinned_checkpoint(p,[snap],8.,must_start_upper=[2.,math.inf])
        self.assertLessEqual(cp['started'][0],2.)
        self.assertEqual(cp['finished'][0],8.)

    def test_feasible_alternative_resource_order(self):
        a=instance([[0],[0],[1]], [0,1,2], [4.,1.,1.])
        p=public_instance(a)
        cp=pinned_checkpoint(p,[],5.,must_start_upper=[2.,2.,math.inf])
        self.assertEqual(cp['started'][1],0.)
        self.assertLessEqual(cp['started'][0],2.)

    def test_recertification_trims_exposed_minima_and_abstains(self):
        from fapr.online_planner import recertify_core
        a=instance([[0],[1]], [0,1], [1.,2.],[[],[0]])
        p,old=public_instance(a),base_plan(a)
        proposal={i:dict(v,priority=-1) for i,v in old.items()}
        args=p,old,proposal,{'r0'},[{0},{1}],{0,1},[4.,8.],3.,1.
        _,leases,groups,core,diag=recertify_core(*args,lambda:1.)
        self.assertEqual((groups,core,diag['recert_trimmed']),([{1}],{1},1))
        self.assertTrue(leases & resources(p,old,1))
        _,leases,groups,core,diag=recertify_core(*args,lambda:5.)
        self.assertEqual((groups,core,leases,diag['recert_abstained']),([],set(),set(),1))

    def test_privacy_and_forecast_reconstruction(self):
        a = tiny()
        p = public_instance(a)
        obs = [observe(a, simulate(a, until=8), 0)]
        for public in (a, dict(p, degradation_events=[]), dict(p, decision_time=7)):
            with self.assertRaises(ValueError):
                pinned_checkpoint(public, obs, 8)
        with self.assertRaises(ValueError):
            pinned_checkpoint(p, obs, 7)
        nominal = _forecast_instance(p, obs)
        expected = pinned_checkpoint(p, obs, 8)
        self.assertEqual(pinned_checkpoint(p, obs, 8, nominal), expected)
        poisoned = copy.deepcopy(nominal)
        poisoned["actual_durations"][2] *= 4
        with self.assertRaises(ValueError):
            pinned_checkpoint(p, obs, 8, poisoned)
        self.assertEqual(expected["running"][1]["start"], 7)
        self.assertGreater(expected["running"][1]["end"], 8)
        self.assertEqual(observe(a, expected, 0), obs[0])
        self.assertEqual(len(simulate(nominal, resume=expected)["finished"]), 3)

    def test_complete_and_partial_negative_evidence(self):
        a = instance([[0], [1]], [0, 1], [1., 1.])
        p = public_instance(a)
        blank = dict(robot=0, sampled_at=3., completed=[], active=[])
        complete = pinned_checkpoint(p, [blank], 3.)
        self.assertNotIn(0, complete["started"])
        self.assertIn(1, complete["finished"])
        partial = pinned_checkpoint(p, [dict(blank, complete_history=False)], 3.)
        self.assertIn(0, partial["finished"])

    def test_inconsistent_stamps_and_required_ancestors(self):
        a = instance([[0], [1]], [0, 1], [2., 1.], [[], [0]])
        p = public_instance(a)
        sample = dict(robot=1, sampled_at=4., active=[], completed=[dict(task=1, start=2., end=3.)])
        prefix = pinned_checkpoint(p, [sample], 4)
        self.assertEqual(prefix["finished"], {0: 2., 1: 3.})
        conflict = dict(sample, completed=[dict(task=1, start=2.5, end=3.5)])
        with self.assertRaises(NoPrefix):
            pinned_checkpoint(p, [sample, conflict], 4)
        missing = dict(robot=0, sampled_at=2., completed=[], active=[])
        with self.assertRaises(NoPrefix):
            pinned_checkpoint(p, [missing, sample], 4)

