"""Render the campaign report directly from full-precision result tables."""
from collections import Counter
import csv
from fractions import Fraction
import json
import statistics as st
from common import ROOT
from study2 import FACTORS


def load(name):
    with (ROOT / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def val(x):
    if isinstance(x, float):
        return format(x, ".8g")
    if x == "" or x is None:
        return "---"
    return str(x)


def num(x):
    if x == "" or x is None:
        return None
    return float(x)


def table(labels, data):
    return (
        ["| " + " | ".join(labels) + " |", "|" + "|".join(["---"] * len(labels)) + "|"]
        + ["| " + " | ".join(val(x) for x in r) + " |" for r in data]
        + [""]
    )


def summ(title, labels, rows, keys):
    return ["## " + title, ""] + table(
        labels,
        ([num(r.get(k)) if k.endswith(("_mean", "_p95", "_median")) else r.get(k) for k in keys] for r in rows),
    )


def write_report():
    ss = load("study_summary")
    selection = lambda study: sorted(
        (r for r in ss if r["study"] == study), key=lambda r: (r["group"], r["stratum"], r["method"])
    )
    obj = lambda n: json.loads((ROOT / (n + ".json")).read_text())
    prov = obj("provenance")
    gate = obj("soundness_2s_pass")
    lines = [
        "# Unified Computational Campaign Report",
        "",
        "All candidates, policies, and paired statistics were regenerated from frozen mission instances and seeds "
        "using 64 independent processes with single-threaded numerical libraries (OMP/BLAS/MKL/NUMEXPR=1). "
        "Software versions and digests are recorded in provenance.json.",
        "",
        "## Gate 0 and Indexed Closure Equivalence",
        "",
    ]
    lines += table(
        ["Cohort", "Missions", "Triggers", "Task checks", "LB viol.", "Z FP", "DOOM FP"],
        (
            [name]
            + [
                gate[name][k]
                for k in (
                    "missions",
                    "observations",
                    "task_start_finish_pairs",
                    "lb_violations",
                    "must_start_false_positives",
                    "doom_false_positives",
                )
            ]
            for name in ("nominal", "shock_4x")
        ),
    )
    rows = obj("closure_benchmark")
    tt = []
    for n in sorted({r["scale"] for r in rows}):
        med = [st.median(r["seconds"] for r in rows if r["scale"] == n and r["method"] == m) for m in ("dense", "indexed")]
        tt.append([n, *med, med[0] / med[1]])
    lines += [
        "Dense reference closure and indexed incremental closure were alternated four times per fleet size with "
        "bit-for-bit equality checks on start/finish bounds, ceilings, Z(v), and feedback arcs.",
        "",
    ]
    lines += table(["Fleet N", "Dense (s)", "Indexed (s)", "Speedup"], tt)
    lines += ["## Study 1: Exact Semantics", ""]
    ex = obj("semantics_exact")
    mid = obj("semantics_mid")
    lines += [
        f"Exact five-task suite: {ex['instances']} instances across four duration bands; mid-mission suite: "
        f"{mid['instances']} instances (2 snapshots each).",
        "",
    ]
    lines += table(
        ["Closure", "Rows", "Valid leases", "Gap instances"],
        ([m, *[ex["counts"][m].get(k, 0) for k in ("rows", "leases", "gap")]] for m in ("DAG", "ST", "JPS", "JPS+root", "WC_inf", "WC_cap", "Exact")),
    )
    lines += table(
        ["Production closure", "Exact worlds", "Exact Z", "Mid snapshots", "Mid Z", "Mid safe", "DOOM"],
        (
            [m, ex["counts"][m]["worlds"], ex["counts"][m]["Z"], *[mid["counts"][m][k] for k in ("snapshots", "Z", "safe", "doom")]]
            for m in sorted(k for k in mid["counts"] if k.startswith("production_"))
        ),
    )
    lines += summ(
        "Study 1: Fixed-Candidate Cross-Latency Grid",
        ["Latency", "Method", "Missions", "Mean locks", "Mean integral", "Trace=Old", "DOOM", "Fallback", "Raw cyc."],
        selection("1"),
        ["stratum", "method", "n", "lock_count_mean", "integral_mean", "trace_equal_old_sum", "doom_detected_sum", "precheck_fallback_sum", "raw_bounded_cycle_sum"],
    )
    subset = [r for r in load("fixed_candidate_hierarchy") if r["cohort"] == "original_360"]
    lines += ["### Original 360-Cell Subset", ""]
    lines += table(
        ["Latency", "Method", "Missions", "Trace=Old", "Mean locks", "Mean integral", "Fallback", "Raw cyc."],
        ([r[k] for k in ("latency", "method", "n", "trace_equal_old", "lock_count_mean", "integral_mean", "precheck_fallback", "raw_bounded_cycle")] for r in subset),
    )
    lines += summ(
        "Study 2: Closed-Loop Policies and EV",
        ["Regime", "Policy", "Missions", "Mean M", "Mean locks", "Aborts", "Partial", "Core", "Core acc.", "Pin ok", "Pin att."],
        selection("2"),
        ["group", "method", "n", "makespan_mean", "lock_count_mean", "failed_sum", "partial_sum", "core_sum", "core_accepted_sum", "pin_success_sum", "pin_attempt_sum"],
    )
    lines += ["### Matched 2x2x2 Factorial", ""]
    study2 = {(r["group"], r["method"]): r for r in selection("2")}
    lines += table(
        ["Closure", "Pinned", "Layered", "Policy", "Regime A M", "Regime B M"],
        ([x[0], int(x[1]), int(x[2]), m, *[float(study2[g, m]["makespan_mean"]) for g in ("A", "B")]] for x, m in FACTORS.items()),
    )
    lines += summ(
        "Study 3: Duration-Support Mismatch",
        ["Support", "Closure/Policy", "Missions", "Checks", "LB viol.", "Z FP", "DOOM FP", "Fallback", "Raw cyc.", "Mean M"],
        selection("3"),
        ["group", "method", "n", "audited_pairs_sum", "bound_violations_sum", "z_false_positives_sum", "doom_false_positives_sum", "precheck_fallback_sum", "raw_bounded_cycle_sum", "makespan_mean"],
    )
    lines += summ(
        "Study 4A: Seven-Mode Frontier Scaling",
        ["N", "Objective", "Solver", "n", "Med us", "Mean us", "P95 us", "OBJ/OPT", "OBJ/LB", "n(OPT)", "n(LB)", "Min hard", "Max hard", "Max rank"],
        selection("4A"),
        ["group", "stratum", "method", "runtime_us_n", "runtime_us_median", "runtime_us_mean", "runtime_us_p95", "opt_ratio_mean", "dual_ratio_mean", "opt_ratio_n", "dual_ratio_n", "hard_edges_min", "hard_edges_max", "rank_max"],
    )
    lines += summ(
        "Study 4B: Full-Mission Planning Wall-Clock Breakdown",
        ["N", "Method", "Missions", "Closure s", "Calendar s", "Rollout s", "Frontier s", "Total s", "Mean M"],
        selection("4B"),
        ["group", "method", "n", "closure_s_mean", "calendar_s_mean", "rollout_s_mean", "frontier_s_mean", "total_s_mean", "makespan_mean"],
    )
    lines += summ(
        "Study 4C: Effective-Clock Re-Certification",
        ["N", "gamma_rt", "Policy", "Missions", "Rechecks", "Trimmed", "Abstained", "Core acc.", "Core", "Aborts", "Mean M"],
        selection("4C"),
        ["group", "stratum", "method", "n", "recert_rechecks_sum", "recert_trimmed_sum", "recert_abstained_sum", "core_accepted_sum", "core_sum", "full_aborts_sum", "makespan_mean"],
    )
    lines += ["## Study 5: Clipped Stability Radii", ""]
    radius = load("stability_certificates")
    rr = []
    for name in ("unit", "heterogeneous"):
        pack = [r for r in radius if r["prices"] == name]
        by = Counter(r["category"] for r in pack)
        clipped = [r for r in pack if r["clip_crossing"] == "True"]
        err = [Fraction(r["naive_error"]) for r in clipped if Fraction(r["naive_error"])]
        rr.append([name, len(pack), sum(r["exact_root"] == r["full_family_ratio"] for r in pack), *[by[k] for k in ("positive_premium", "boundary", "positive_finite", "infinite")], len(clipped), len(err), max(err, default=0), sum(err)])
    lines += table(["Prices", "Certs", "Exact", "Pos prem.", "Boundary", "Pos fin.", "Inf", "Cross", "Naive fail", "Max err", "Sum err"], rr)
    fx = obj("study6_forensic_case")
    row = fx["complete_episode"]
    tr = row["transactions"][fx["epoch_index"]]
    f = tr["forensic"]
    lines += [
        "## Study 6: End-to-End Transaction Replay",
        "",
        f"Mission {fx['mission']}, trigger task {tr['tid']}, epoch {fx['epoch_index']}. "
        f"Screened {len(tr['candidate_screen'])} candidates ({sum(bool(x['doomed']) for x in tr['candidate_screen'])} DOOM). "
        f"Counterfactual Old-Edge receipt: {f['old_edge_counterfactuals'][0]['receipt']['status']}.",
        "",
    ]
    lines += table(["Artifact", "SHA-256"], fx["verified_sha256"].items())
    primary = [r for r in load("primary_baseline_contrasts") if r["metric"] == "makespan" and r["level"] == "seed_block" and r["holm_primary_p"]]
    lines += ["## Paired Inference and Oracle Gap Recovery", ""]
    lines += table(
        ["Regime", "Method", "Reference", "Blocks", "Mean diff", "CI low", "CI high", "Exact p", "Holm-6", "Holm-all"],
        ([r[k] for k in ("group", "method", "reference", "n", "mean_difference", "ci95_low", "ci95_high", "p_exact", "holm_primary_p", "holm_all_p")] for r in primary),
    )
    gap = load("oracle_gap_recovery")
    lines += table(
        ["Regime", "Policy", "Aggregate", "Mission mean", "Block mean", "Valid n"],
        ([r[k] for k in ("group", "method", "aggregate", "mission_mean", "seed_block_mean", "n_mission_ratio")] for r in gap if r["method"] in ("fapr_safe", "fapr_2s_safe", "fapr_2s_layered", "fapr_2s_layered_zcal")),
    )
    (ROOT / "CAMPAIGN_REPORT.md").write_text("\n".join(lines))


if __name__ == "__main__":
    write_report()
