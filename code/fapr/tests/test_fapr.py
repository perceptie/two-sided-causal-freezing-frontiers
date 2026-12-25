"""Unit, boundary, metamorphic, and archive regression tests (stdlib unittest)."""
from __future__ import annotations

import copy
import hashlib
import math
from fractions import Fraction
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from fapr import *
from fapr.causal_bounds import (public_bounds, activation_safe_tasks, precedence_minimal_changed,
                                window_active_projected_tasks, obs_started)
from fapr.frontiers import canonical_cover, kernelize, cbc_available, exposure, PARETO_ALPHAS
from fapr.instances import TOPOLOGIES
from fapr.repair import oracle_makespan_bound
from fapr.simulator import base_plan, digest, DeadlockError
from fapr.verify_theorems import verify_legacy, verify_solvers, verify_execution, reference, generated


def instance(teams,stations,durations,preds=None,actual=None):
    preds = preds or [[] for _ in teams]
    tasks = [dict(id=i,team=team,required_roles=[r//2 for r in team],station=stations[i],
                  duration=durations[i],d_min=durations[i],priority=float(i),preds=preds[i])
             for i,team in enumerate(teams)]
    return dict(nrobots=4,role_groups=[[0,1],[2,3]],tasks=tasks,actual_durations=actual or list(durations),
                trigger_task=0,trigger_time=float(durations[0]))


class DegradationTests(unittest.TestCase):
    def test_fault_boundary_and_dynamic_offload(self):
        from fapr.repair import _forecast_instance
        from fapr.simulator import degradation_factor
        a=instance([[0],[0],[0],[1]],[0,1,2,3],[2,4,5,10],[[],[0],[1],[]])
        a["degradation_events"]=[dict(trigger_task=0,robots=[0],factor=2.8)]
        before=simulate(a,until=1.)
        self.assertNotIn("active_degradation", public_instance(a,state=before))
        state=simulate(a,stop_on=[0])
        pub=public_instance(a,state=state)
        self.assertEqual(pub["active_degradation"],{0:2.8})
        self.assertNotIn("active_degradation",public_instance(pub,state=before))
        self.assertEqual(state["started"][1],2.)
        self.assertEqual(state["running"][1]["end"],2+4*2.8)
        old=simulate(a)
        plan=base_plan(a)
        plan[2]["team"]=[1]
        changed=simulate(a,resume=state,plan=plan)
        self.assertAlmostEqual(changed["finished"][2]-changed["started"][2],5.)
        obs=[observe(a,state,0)]
        tape=_forecast_instance(pub,obs)
        self.assertEqual(simulate(tape)["makespan"],old["makespan"])
        self.assertEqual(simulate(tape,resume=state,plan=plan)["makespan"],changed["makespan"])
        self.assertEqual(degradation_factor([0],1.,pub["fault_announcements"]),1.)

    def test_future_disclosure_and_hidden_base_invariance(self):
        from fapr.instances import make_degradation_instance
        from fapr.repair import plan_repair
        a=make_degradation_instance(6001,16,100,"industrial_workcell",3)
        ids=[x["trigger_task"] for x in a["degradation_events"]]
        s=simulate(a,stop_on=ids); tid=s["fault_announcements"][0]["trigger_task"]
        b=copy.deepcopy(a)
        for fault in b["degradation_events"]:
            if fault["trigger_task"]!=tid:
                fault["factor"]=7.
        for i in set(range(100))-set(s["started"]):
            b["actual_durations"][i]+=17
        other=simulate(b,stop_on=ids)
        calls=[]
        for inst,state in [(a,s),(b,other)]:
            public=public_instance(inst,state["plan"],state=state)
            self.assertNotIn("degradation_events",public)
            self.assertNotIn("actual_durations",public)
            self.assertEqual(len(public["fault_announcements"]),1)
            obs=[observe(inst,state,inst["tasks"][tid]["team"][0])]
            proposals={}
            for method in METHODS:
                if method=="oracle_ref":
                    continue
                plan,locks,diag=plan_repair(public,obs,tid,state["time"],3,method,backend="br",focus_limit=16,neighbor_limit=6)
                proposals[method]=(plan,locks,diag["input_hash"])
            calls.append((public,obs,proposals))
        self.assertEqual(*calls)
        invalid=dict(public,fault_announcements=[dict(public["fault_announcements"][0],time=state["time"]+1)])
        with self.assertRaisesRegex(ValueError,"future fault"):
            plan_repair(invalid,obs,tid,state["time"],3,"no_lease")

    def test_causal_bounds_and_commit_theorems_with_faults(self):
        from fapr.instances import make_degradation_instance
        from fapr.repair import plan_repair
        from fapr.frontiers import frontier_problem,solve_exact
        from fapr.simulator import phase_clock,transaction
        for j,topology in enumerate(TOPOLOGIES):
            a=make_degradation_instance(6001+j,16,100,topology,2+j%3)
            triggers=[r["trigger_task"] for r in a["degradation_events"]]
            truth=simulate(a)
            self.assertEqual(len(truth["fault_announcements"]),3)
            for tid in triggers:
                s=simulate(a,until=truth["finished"][tid])
                public=public_instance(a,s["plan"],state=s)
                obs=[observe(a,s,r) for r in a["tasks"][tid]["team"]]
                starts,ends=public_bounds(public,obs)
                for i in range(len(starts)):
                    self.assertLessEqual(starts[i],truth["started"][i]+1e-8)
                    self.assertLessEqual(ends[i],truth["finished"][i]+1e-8)
                plan,_,_=plan_repair(public,obs,tid,s["time"],3,"no_lease",backend="br",neighbor_limit=4)
                clock=phase_clock(s["time"],3)
                statuses=[]
                for method in ("direct","prec_direct"):
                    p=frontier_problem(method,public,s["plan"],plan,obs,clock["protect"],clock["prepare"])
                    locks=solve_exact(**p,backend="br").locks
                    statuses.append(transaction(a,s,plan,locks,3)[1]["status"])
                self.assertEqual(*statuses)
            traces=[]
            for m in ("old_edge","causal_eq","fapr_safe"):
                result=run_rolling_episode(a,m,triggers,latency=3,backend="br",neighbor_limit=6)
                if m=="fapr_safe":
                    self.assertTrue(all(t["status"] in ("COMMITTED","NO_CHANGE") for t in result["transactions"]))
                else:
                    traces.append((result["trace_sha256"],result["makespan"],[t["status"] for t in result["transactions"]]))
            self.assertEqual(*traces)

    def test_preexisting_admission_keeps_original_duration(self):
        a=instance([[0],[1],[0]],[0,1,2],[2,12,3],[[],[],[0]])
        a["degradation_events"]=[dict(trigger_task=0,robots=[0],factor=3.)]
        s=simulate(a,until=3.)
        public=public_instance(a,state=s)
        obs=[observe(a,s,r) for r in (0,1)]
        _,f=public_bounds(public,obs)
        self.assertEqual(f,[2.,12.,11.])
        self.assertEqual(simulate(a,resume=s),simulate(a))
        # Under fixed equipment identity a prior team change can leave the
        # faulted robot busy on another operation when the notice arrives.
        b=instance([[0],[0],[0]],[0,1,2],[2,12,3],[[],[],[0]])
        b["degradation_events"]=a["degradation_events"]
        plan=base_plan(b); plan[0]["team"]=[1]
        state=simulate(b,plan=plan,until=3.)
        self.assertEqual(state["running"][1]["end"],12.)
        pub=public_instance(b,plan,state=state)
        _,ends=public_bounds(pub,[observe(b,state,r) for r in (0,1)])
        self.assertEqual(ends[1],12.)
        self.assertEqual(simulate(b,resume=state)["finished"][2],21.)


class ExecutionTests(unittest.TestCase):
    def test_exact_travel_arrival_is_an_event(self):
        a=instance([[0],[0],[1]],[0,1,2],[2,3,20])
        a.update(station_coords=[(0,0),(3,4),(0,4)],travel_enabled=True,robot_speed=2)
        s=simulate(a)
        self.assertEqual(s["started"][1],4.5)
        for t in (2.,3.,4.5,6.,8.):
            self.assertEqual(simulate(a,resume=simulate(a,until=t)),s)

    def test_travel_when_every_robot_idle(self):
        a=instance([[0],[0]],[0,1],[2,3],preds=[[],[0]])
        a.update(station_coords={0:(0,0),1:(6,8)},travel_enabled=True,robot_speed=2)
        self.assertEqual(simulate(a)["started"][1],7.)
        locked=simulate(a,until=12,locks=["s1"])
        self.assertEqual(simulate(a,resume=locked)["started"][1],12.)

    def test_arrival_dispatch_precedes_lease(self):
        a=instance([[0],[0],[0]],[0,1,2],[1,1,2])
        initial=simulate(a,until=1)
        old=base_plan(a)
        candidate={**old,2:dict(old[2],priority=-1.)}
        _,row=transaction(a,initial,candidate,["r0"],1,finish=True)
        self.assertEqual(row["status"],"ABORTED")
        self.assertEqual(row["activation_changed_started"],[2])
        self.assertEqual(row["lease_release"],row["t_prepare"])
        self.assertEqual(row["lock_intervals"][-1]["locks"],[])
        self.assertEqual(row["phases"][-1][0],"NEGATIVE_ACK")

    def test_success_lock_union_and_global_pause(self):
        a=instance([[0],[0],[0]],[0,1,2],[1,20,2])
        initial=simulate(a,until=1)
        old=base_plan(a)
        c={**old,2:dict(team=[1],priority=-1.)}
        final,row=transaction(a,initial,c,["r0","s1"],1,finish=True)
        self.assertEqual(row["status"],"COMMITTED")
        self.assertEqual(row["phases"][-1],("COMMIT",9.))
        self.assertEqual(row["RT_hold_all"],2*5+4*2)
        self.assertEqual(row["RT_acct"],row["RT_hold_L"])
        self.assertEqual(final["plan"],c)
        self.assertEqual(row["messages"],4+3*3)

    def test_zero_latency_and_empty_plan(self):
        a=generated(0); state=simulate(a,until=a["trigger_time"])
        final,row=transaction(a,state,state["plan"],[],0,finish=True)
        self.assertEqual(final,simulate(a))
        self.assertEqual(row["RT_hold_all"],0)
        self.assertEqual(row["status"],"NO_CHANGE")

    def test_commit_compatibility_contract(self):
        a=instance([[0],[0],[0]],[0,1,2],[1,20,2])
        state=simulate(a,until=1)
        old=state["plan"]
        for i,status,phases in ((0,"ABORTED",2),(2,"COMMITTED",3)):
            c={**old,i:dict(old[i],priority=-10.)}
            final,r=commit(a,state,c,1)
            self.assertEqual(r["status"],status)
            self.assertEqual(len(r["phases"]),phases)
            self.assertEqual(final["plan"],c if status=="COMMITTED" else old)
        self.assertEqual(commit(a,state,old,0)[1]["status"],"NO_CHANGE")

    def test_resume_is_pure_and_preserves_started_rows(self):
        a=generated(3); s=simulate(a,until=5); initial=copy.deepcopy(s)
        simulate(a,resume=s)
        self.assertEqual(s,initial)
        i=next(iter(s["started"])); c=dict(s["plan"]); c[i]=dict(c[i],priority=555)
        with self.assertRaises(ValueError): simulate(a,resume=s,plan=c)

    def test_legacy_task_rows_may_be_out_of_order(self):
        a=generated(0)
        shuffled=dict(a,tasks=list(reversed(a["tasks"])))
        self.assertEqual(simulate(a),simulate(shuffled))
        self.assertEqual(public_instance(a),public_instance(shuffled))
        c=base_plan(a)
        c["0"]=c[0]
        with self.assertRaises(ValueError): simulate(a,plan=c)

    def test_invalid_roles_deadlock_and_speed(self):
        a=instance([[0],[1]],[0,1],[2,2])
        a["tasks"][0]["team"]=[2]
        with self.assertRaises(ValueError): simulate(a)
        a=instance([[0],[1]],[0,1],[2,2],[[1],[0]])
        with self.assertRaises(DeadlockError): simulate(a)
        a.update(travel_enabled=True,robot_speed=0)
        with self.assertRaises(ValueError): simulate(a)

    def test_role_partition_generator_and_duration_models(self):
        for K in (2,3,4):
            for top in TOPOLOGIES:
                a=make_instance(79,3*K,21,K=K,topology=top,uncertainty="two_sided")
                self.assertEqual(a,make_instance(79,3*K,21,K=K,topology=top,uncertainty="two_sided"))
                for t,d in zip(a["tasks"],a["actual_durations"]):
                    self.assertLessEqual(t["d_min"],d)
                    self.assertLessEqual(d,1.8*t["duration"])
                    self.assertTrue(all(r in a["role_groups"][k] for r,k in zip(t["team"],t["required_roles"])))
        a=make_instance(82,12,40,miss_fraction=.2)
        self.assertEqual(sum(d<t["d_min"] for t,d in zip(a["tasks"],a["actual_durations"])),8)

    def test_misspecified_minimum_can_break_activation_certificate(self):
        a=instance([[1],[0],[0]],[2,0,1],[1,3,2],preds=[[],[],[1]],actual=[1,2,2])
        s=simulate(a,until=1)
        p=public_instance(a)
        self.assertIn(2,activation_safe_tasks(p,[observe(a,s,0)],2.))
        c={**s["plan"],2:dict(s["plan"][2],priority=-1.)}
        _,r=transaction(a,s,c,["r0"],1.)
        self.assertEqual((r["status"],r["activation_changed_started"]),("ABORTED",[2]))

    def test_rolling_skips_occluded_trigger_and_releases(self):
        a=instance([[0],[1],[0],[1],[0]],[0,1,2,3,4],[1,2,15,20,1],preds=[[],[],[0],[1],[2]])
        result=run_rolling_episode(a,"no_repair",[0,1,4],latency=1)
        self.assertEqual(result["skipped_triggers"],[1])
        self.assertEqual([r["trigger"] for r in result["transactions"]],[0,4])
        self.assertEqual(result["trace_sha256"],digest(simulate(a)["events"]))
        reordered=run_rolling_episode(a,"no_repair",[4,1,0],latency=1)
        self.assertEqual(reordered["full_trace_sha256"],result["full_trace_sha256"])


class PublicPolicyTests(unittest.TestCase):
    def test_observe_exact_schema(self):
        a=instance([[0],[0],[1]],[0,1,2],[2,8,20]); s=simulate(a,until=4)
        self.assertEqual(observe(a,s,0),dict(robot=0,sampled_at=4.,completed=[dict(task=0,start=0.,end=2.)],
                         active=[dict(task=1,start=2.,elapsed=2.)]))
        with self.assertRaises(ValueError): observe(a,s,5)

    def test_missing_active_station_and_dag_bounds(self):
        a=instance([[0],[1],[1],[1]],[0,0,2,3],[8,4,3,2],preds=[[],[],[1],[2]])
        s=simulate(a,until=3); p=public_instance(a)
        obs=[observe(a,s,r) for r in (0,1)]
        starts,ends=public_bounds(p,obs)
        self.assertEqual(starts,[0.,3.,7.,10.])
        self.assertEqual(ends,[8.,7.,10.,12.])
        self.assertEqual(public_bounds(p,obs,include_resource_occupancy=True)[0],[0.,8.,12.,15.])
        self.assertEqual(activation_safe_tasks(p,obs,8.),{3})
        self.assertEqual(precedence_minimal_changed(p,[1,3]),{1})

    def test_station_observation_alone_does_not_imply_missing(self):
        a=instance([[1],[0]],[0,0],[2,10]); s=simulate(a,until=5)
        self.assertLessEqual(public_bounds(public_instance(a),[observe(a,s,0)])[0][0],0.)

    def test_cross_epoch_bound_clips_only_mutable_robot_constraint(self):
        a=instance([[0],[0],[1],[1]],[0,1,0,2],[12,2,3,2],preds=[[],[],[],[1]])
        s=simulate(a,until=2); p=public_instance(a); obs=[observe(a,s,r) for r in (0,1)]
        self.assertEqual(public_bounds(p,obs,include_resource_occupancy=True)[0],[0.,12.,12.,14.])
        self.assertEqual(public_bounds(p,obs,earliest_reassignment=5.)[0],[0.,5.,12.,7.])

    def test_causal_projection_strict_endpoints(self):
        a=instance([[0],[0],[0],[0]],[0,1,2,3],[4,2,2,2],preds=[[],[0],[1],[2]])
        p=public_instance(a); old=base_plan(a); c={**old,3:dict(old[3],priority=-1.)}
        sets=window_active_projected_tasks(p,old,c,[],3.,8.)
        self.assertEqual(sets["window"],{0,1,2,3})
        self.assertEqual(sets["causal"],{0,1})

    def test_partial_history_and_absent_start_stamp(self):
        a=instance([[0],[0]],[0,1],[2,3])
        snap=dict(robot=0,sampled_at=8.,complete_history=False,
                  completed=[dict(task=0,end=6.)],active=[])
        s,f=public_bounds(public_instance(a),[snap])
        self.assertEqual((s,f),([0.,0.],[6.,3.]))
        self.assertEqual(obs_started([snap]),{0})
        self.assertEqual(public_bounds(public_instance(a),[dict(snap,complete_history=True)])[0][1],8.)

    def test_hidden_tape_policy_invariance(self):
        checks=0
        nonempty=set()
        for seed in range(8):
            a=generated(seed); s=simulate(a,until=a["trigger_time"])
            b=copy.deepcopy(a)
            for i in set(range(len(a["tasks"])))-set(s["started"]):
                b["actual_durations"][i]+=19+i
            for i in s["running"]:
                b["actual_durations"][i]+=17
            t=simulate(b,until=s["time"])
            p,q=public_instance(a),public_instance(b)
            self.assertEqual(p,q)
            obs=[observe(a,s,r) for r in range(3)]
            other=[observe(b,t,r) for r in range(3)]
            self.assertEqual(obs,other)
            for method in METHODS:
                if method=="oracle_ref": continue
                args=a["trigger_task"],s["time"],1.,method
                x,l,d=plan_repair(p,obs,*args,neighbor_limit=4)
                y,m,f=plan_repair(q,other,*args,neighbor_limit=4)
                self.assertEqual((x,l,d["input_hash"]),(y,m,f["input_hash"]))
                if l:
                    nonempty.add(method)
                checks+=1
        self.assertTrue({"fapr_safe","fapr_risk","old_edge"}<=nonempty)
        self.assertEqual(checks,96)

    def test_policies_share_budget_and_blind_bundle(self):
        a=generated(6); results={m:run_rolling_episode(a,m,query_budget=3,neighbor_limit=5) for m in METHODS}
        blind=("no_lease","rescue_pause","old_edge","static_eq","causal_eq","lex_direct","prec_direct","da_direct")
        first=results[blind[0]]["transactions"][0]
        for m in blind:
            row=results[m]["transactions"][0]
            self.assertEqual(row["proposed_plan"],first["proposed_plan"])
        for m in set(METHODS)-{"oracle_ref"}:
            row=results[m]["transactions"][0]
            self.assertEqual(row["query_messages"],6)
            self.assertEqual(row["observations"],first["observations"])
        auction=results["cbba_pr_freeze"]["transactions"][0]
        self.assertGreater(auction["policy"]["auction_rounds"],0)
        self.assertGreater(auction["auction_messages"],0)
        oracle=results["oracle_ref"]
        self.assertLessEqual(oracle["transactions"][0]["policy"]["makespan_lower_bound"],oracle["makespan"]+1e-9)
        self.assertLessEqual(oracle["makespan"],simulate(a)["makespan"]+1e-9)

    def test_public_projection_allowlist(self):
        a=generated(1); a["hidden_oracle_hint"]=123
        p=public_instance(a)
        self.assertNotIn("hidden_oracle_hint",p)
        self.assertNotIn("trigger_time",p)
        with self.assertRaises(ValueError): plan_repair(a,[],1,2,1)


class OptimizationTests(unittest.TestCase):
    def test_lex_milp_tolerance_cannot_buy_lower_exposure(self):
        edges = [{"x", "y"}]
        weights = {"x": 1.0, "y": 1.00000005}
        jobs = {0: ({"x"}, 1.0)}
        for backend in ["br", "auto"] + (["milp"] if cbc_available() else []):
            with self.subTest(backend=backend):
                result = solve_exact(edges, weights, jobs, backend=backend)
                self.assertEqual(result.locks, {"x"})
                self.assertEqual((result.cost, result.disruption), (1, 1))
                if result.diagnostics["backend"] == "milp":
                    self.assertEqual(result.diagnostics["br_fallbacks"], 1)

    def test_exact_rational_subset_sums_across_objective_orders(self):
        # The costlier one-lock cover and cheaper two-lock cover round to the same float.
        tiny = Fraction(1, 10**40)
        edges = [{"a", "x"}, {"b", "x"}]
        weights = {"a": Fraction(3, 5), "b": Fraction(2, 5), "x": 1 + tiny}
        jobs = {0: ({"a"}, 1)}
        for backend in ["br"] + (["milp"] if cbc_available() else []):
            with self.subTest(backend=backend):
                self.assertEqual(solve_exact(edges, weights, jobs, backend=backend).locks, {"a", "b"})
                self.assertEqual(canonical_cover(edges, weights, backend), {"a", "b"})
                charges = {0: ({"x"}, 1 + tiny), 1: ({"a"}, 1)}
                self.assertEqual(solve_exact(edges, dict.fromkeys(weights, 1), charges,
                                             alpha=math.inf, backend=backend).locks, {"a", "b"})
                self.assertEqual(solve_exact(edges, weights, jobs, alpha=tiny/2,
                                             backend=backend).locks, {"a", "b"})

    def test_milp_rechecks_stage_two_incumbent(self):
        from unittest.mock import patch
        from fapr import frontiers

        edges, weights, jobs = [{"x", "y"}], {"x": 1, "y": 2}, {0: ({"x"}, 1)}
        if cbc_available():
            # Exercise the stage boundary with a feasible but primary-suboptimal CBC reply.
            def change_second_incumbent(model):
                variables = model.variablesDict()
                if any(v.name == "y0" for v in model.objective):
                    variables["x0"].varValue, variables["x1"].varValue = 0, 1
                else:
                    variables["x0"].varValue, variables["x1"].varValue = 1, 0

            with patch.object(frontiers, "_cbc", side_effect=change_second_incumbent):
                self.assertIsNone(frontiers._milp(edges, weights, jobs, "lex"))
        # Also exercise fallback dispatch in a stdlib-only environment.
        with patch.object(frontiers, "cbc_available", return_value=True), \
             patch.object(frontiers, "_milp", return_value=None):
            solution = solve_exact(edges, weights, jobs, backend="milp")
        self.assertEqual(solution.locks, {"x"})
        self.assertEqual(solution.diagnostics["br_fallbacks"], 1)

    def test_collateral_counted_once_across_components(self):
        edges=[{"a","b"},{"c","d"}]; w=dict.fromkeys("abcd",1.)
        jobs={0:({"a","c"},3.),1:({"b"},2.),2:({"d"},2.)}
        for backend in {"auto","br"}:
            s=solve_exact(edges,w,jobs,backend=backend)
            self.assertEqual((s.locks,s.disruption),(frozenset("ac"),3.))
        fixed,blocks,diag=kernelize(edges,w,jobs)
        self.assertEqual(diag["components"],1)
        self.assertFalse(fixed)

    def test_dominance_respects_disruption_and_forced_charges(self):
        edges=[{"x"},{"a","b"},{"a","b","x"}]; w={"a":1,"b":2,"x":1}
        s=solve_exact(edges,w,{0:({"a"},20),1:({"b","x"},5)},alpha=.5)
        self.assertEqual(s.locks,{"b","x"})
        self.assertEqual(s.disruption,5)
        self.assertEqual(s.diagnostics["input_vertices"],3)

    def test_lex_priority_handles_fractional_weights(self):
        edges=[{"a","b"}]; w={"a":1.001,"b":1.002}; jobs={1:({"a"},1e4)}
        curve=pareto_sweep(edges,w,jobs)
        self.assertEqual(tuple(curve),PARETO_ALPHAS)
        self.assertEqual(solve_exact(edges,w,jobs,alpha="lex").locks,{"a"})
        self.assertEqual(solve_exact(edges,w,jobs,alpha=0).locks,{"a"})
        self.assertEqual(curve[math.inf].locks,{"b"})
        self.assertEqual(curve[20].locks,{"b"})
        self.assertEqual(canonical_cover([{"a","b"},{"b","c"}],dict(a=1,b=2,c=1)),{"b"})

    def test_radius_boundary_and_mixed_ties(self):
        for w,rho,rad in [({"x":2,"y":2},False,0.),({"x":2,"y":3},True,.5),({"x":1,"y":8},True,3.5)]:
            args=[{"x","y"}],[{"x"}],w
            r=stability_radius(*args)
            self.assertEqual((r["rho_one"],r["radius"]),(rho,rad))
        r=stability_radius([{"x"}],[{"x"}],{"x":1})
        self.assertEqual(r["radius"],math.inf)
        self.assertIsNone(r["witness"])
        self.assertEqual(stability_radius([],[],{})["radius"],math.inf)

    def test_radius_general_size_without_subset_enumeration(self):
        # Additional forced coordinates do not alter the two competing covers.
        fixed=[{i} for i in range(2,22)]
        d=[{0,1}]+fixed; e=d+[{0}]
        w=dict.fromkeys(range(22),12.); w[1]=15.
        self.assertEqual(stability_radius(d,e,w)["radius"],1.5)
        with self.assertRaises(ValueError): stability_radius(d,e,w,algorithm="enumerate")

    def test_stability_requires_matching_families(self):
        with self.assertRaisesRegex(ValueError,"nested"):
            stability_radius([{"a"}],[{"a","b"}],dict(a=1,b=1))
        d=[{"a","c"},{"b","c"}]; e=d+[{"c"}]; w=dict(a=1,b=10,c=2)
        for algorithm in ("oracle","piecewise","enumerate"):
            r=stability_radius(d,e,w,algorithm=algorithm)
            self.assertEqual(r["radius"],4.)
            self.assertTrue(r["beyond_min_weight"])

    def test_distinct_causal_certificate_families(self):
        from fapr.stability_radius import candidate_stability
        a=instance([[1],[0]],[0,1],[20,3],preds=[[],[0]])
        public=public_instance(a); old=base_plan(a); c={**old,1:dict(old[1],priority=-8.)}
        args=public,old,c,[],1.,6.
        w={"r0":1,"s1":1}
        for kind,cost in (("direct",1),("causal_eq",0),("causal_direct",0),("causal_eq_certified",1)):
            self.assertEqual(solve_exact(**frontier_problem(kind,*args,weights=w)).cost,cost)
        for family in ("causal_eq","causal_eq_certified","static_eq"):
            self.assertEqual(candidate_stability(*args,w,family=family)["radius"],math.inf)

    def test_cdfp_coefficients_and_pareto_monotonicity(self):
        edges=[{"a","b"},{"c","d"}]; weights=dict(a=0,b=2,c=0,d=2)
        jobs={0:({"a","c"},3)}
        s=solve_exact(edges,weights,jobs,alpha=1)
        self.assertEqual((s.cost,s.disruption,s.objective),(0.,3.,3.))
        path=[solve_exact(edges,weights,jobs,alpha=a) for a in (0,.1,.5,1,2,5,math.inf)]
        self.assertEqual([v.cost for v in path],sorted(v.cost for v in path))
        self.assertEqual([v.disruption for v in path],sorted((v.disruption for v in path),reverse=True))
        self.assertEqual(path[-1].locks,{"b","d"})
        self.assertEqual(solve_exact(edges,weights,jobs,alpha=0).locks,solve_exact(edges,weights).locks)

    def test_disjoint_components_and_empty_infeasible_edge(self):
        fixed,blocks,d=kernelize([{"x","y"},{"a","b"}],dict.fromkeys("xyab",1))
        self.assertEqual(len(fixed),2)
        self.assertEqual(solve_exact([],{}).locks,frozenset())
        with self.assertRaises(ValueError): solve_fast([set()],{})

    def test_backend_and_solver_crosschecks(self):
        v=verify_solvers("auto",n=8)
        self.assertEqual(v["radius_max_absolute_difference"],0.)
        self.assertEqual(v["abstract_boundary_inputs"],41)
        self.assertEqual(solve_exact([{"a"}],{"a":1}).diagnostics["backend"],"milp" if cbc_available() else "br")


class NeighborhoodTests(unittest.TestCase):
    def test_chain_availability_and_bounded_neighborhood(self):
        from fapr.repair import _neighbors
        a=instance([[0],[1]]+[[0]]*12,[0,1]+[1]*12,[2,2]+[3]*12)
        a.update(travel_enabled=True,robot_speed=1.,station_coords=[(0,0),(30,0)])
        p=public_instance(a); old=base_plan(p); f=simulate(a)
        candidates=list(_neighbors(p,old,list(range(2,14)),2.,f,24))
        self.assertEqual(candidates[0][2]["team"],[1])
        sizes={sum(c[i]!=old[i] for i in old) for c in candidates}
        self.assertTrue({1,2,4,6,8,10,12}<=sizes)
        self.assertLessEqual(len(candidates),24)

    def test_start_window_exposure(self):
        a=instance([[0],[0],[0]],[0,0,0],[2,2,2],preds=[[],[0],[1]])
        g=exposure(public_instance(a),simulate(a),2.,3.)
        self.assertAlmostEqual(g[0],.05*6)
        self.assertAlmostEqual(g[1],4.)
        self.assertAlmostEqual(g[2],.25*2/2)


class RegressionTests(unittest.TestCase):
    def test_frozen_and_recorded_rows(self):
        r=verify_legacy()
        self.assertEqual((r["generators"],r["engine_states"],r["frozen_rows"],r["recorded_rows"]),(24,72,1728,1536))

    def test_archived_reference_source_hashes(self):
        root=Path(__file__).resolve().parents[3]
        ref=reference()
        # Verify immutable source bytes whenever the original archive is mounted.
        for name,digest_ in ref["source_sha256"].items():
            if (root/name).is_file():
                self.assertEqual(hashlib.sha256((root/name).read_bytes()).hexdigest(),digest_)
        self.assertEqual(ref["source_sha256"]["code/joint_repair/engine.py"],
                         "317b3a4b4966f3a0528eed5ed025b8c6bb7969d486320c5f7d3876dfc49238e9")

    def test_random_rolling_and_fixed_candidate_properties(self):
        r=verify_execution("auto",n=24)
        self.assertEqual(r["valid_epoch_violations"],0)
        self.assertGreater(r["safe_committed"],0)
        self.assertGreater(r["multi_trigger_episodes"],0)


if __name__=="__main__":
    unittest.main()

