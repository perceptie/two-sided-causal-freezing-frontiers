"""Regenerate Electronic Supplementary Material LaTeX tables (Sections S3--S9) from data/."""
import csv
import json
import os
import statistics
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_HERE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("FAPR_DATA_DIR", _HERE if (_HERE / "study_summary.csv").exists() else _ROOT / "data"))
OUT_TEX = Path(os.environ.get("FAPR_OUT_TEX", _HERE / "esm_s3_s9_tables.tex"))

def esc(s: str) -> str:
    return str(s).replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")


def build_esm_tables(data_dir: Path = DATA_DIR, out_tex: Path = OUT_TEX) -> Path:
    lines = []

    # S3: Gate 0, Indexed Closure, Exact Semantics, Mid-Mission, Fixed 600-Cell
    lines.append(r"\medskip")
    lines.append(r"\section*{S3. Gate 0 Soundness, Indexed Closure, and Study 1 Extended Grids}")
    lines.append(r"\addcontentsline{toc}{section}{S3. Gate 0 Soundness, Indexed Closure, and Study 1 Extended Grids}")

    cb = json.load(open(data_dir / "closure_benchmark.json"))
    grouped = defaultdict(lambda: defaultdict(list))
    for row in cb:
        grouped[int(row["scale"])][row["method"]].append(float(row["seconds"]))

    lines.append(r"\subsection*{S3.1 Gate 0 Soundness and Indexed Closure Equivalence}")
    lines.append(
        r"Gate~0 audited 200 nominal missions (700 triggers, 105,000 task checks) and 40 $4\times$ shock missions "
        r"(140 triggers, 21,000 task checks) in unbounded $2\mathrm{S}_\infty$ mode against the shared IEEE-754 "
        r"double-precision simulator, yielding 0 lower-bound violations (at $10^{-8}$ tolerance), 0 $Z(v)$ false "
        r"positives, and 0 \textsc{DOOM} false positives across all 126,000 audited checks. Table~\ref{tab:s_closure} "
        r"compares dense reference closure against our indexed incremental closure across 4 alternating repetitions "
        r"per fleet size (bit-for-bit identical start/finish lower bounds, ceilings, $Z(v)$, and feedback arcs)."
    )
    lines.append(
        r"\begin{table}[htbp]\centering\scriptsize\caption{Single-call median runtime ($\mathrm{ms}$) of dense "
        r"reference vs.\ indexed exact two-sided closure (4 alternating calls per scale).}\label{tab:s_closure}"
        r"\begin{tabularx}{\linewidth}{@{}Xrrr@{}}\toprule Fleet $N$ & Dense ref.\ ($\mathrm{ms}$) & Indexed exact "
        r"($\mathrm{ms}$) & Speedup \\\midrule"
    )
    for n in sorted(grouped.keys()):
        d_med = statistics.median(grouped[n]["dense"]) * 1000.0
        i_med = statistics.median(grouped[n]["indexed"]) * 1000.0
        sp = d_med / i_med
        lines.append(f"$N={n}$ & {d_med:.3f} & {i_med:.3f} & {sp:.3f}$\\times$ \\\\")
    lines.append(r"\bottomrule\end{tabularx}\end{table}")

    # Study 1 Fixed 600-cell & Original 360-cell summary (lat=0,1,2,3,5)
    lines.append(r"\subsection*{S3.2 Study 1 Fixed-Candidate Cross-Latency Matrices (All-600 and Original-360)}")
    lines.append(
        r"Table~\ref{tab:s_fixed} reports mean lease counts, mean lock-time integrals, exact realized-trace match "
        r"with \texttt{Old-Edge}, visible-cap precheck fallbacks, and raw bounded contradiction cycles across both "
        r"the full 600-cell matrix ($n=120$ missions per latency $\lambda\in\{0,1,2,3,5\}$) and the preserved "
        r"original 360-cell cohort ($n=60$ at $\lambda\in\{0,1,2,5\}$, $n=120$ at $\lambda=3$). All 600/600 (and "
        r"360/360) guarded realizations match \texttt{Old-Edge}'s realized execution trace. "
        r"Integral sums elapsed time times the number of distinct resources held in each phase. "
        r"On success the guard and held leases are counted by union until installation. Aborts release at validation. "
        r"Visible cap excess and a raw cycle may overlap. Either triggers an uncapped calculation."
    )
    with open(data_dir / "fixed_candidate_hierarchy.csv") as f:
        frows = list(csv.DictReader(f))

    lines.append(r"{\scriptsize\setlength{\tabcolsep}{2.4pt}\renewcommand{\arraystretch}{0.92}\begin{longtable}{@{}lp{35mm}rrrrr@{}}")
    lines.append(
        r"\caption{Fixed-candidate cross-latency matrix for the full 600-cell cohort ($n=120$ per latency) and the "
        r"original 360-cell subset ($n=60$ for $\lambda\neq 3$, $n=120$ for $\lambda=3$).}\label{tab:s_fixed}\\"
    )
    lines.append(r"\toprule $\lambda$ & Method & Mean locks & Integral & Trace eq. & Fallback & Raw cyc. \\\midrule\endfirsthead")
    lines.append(r"\caption[]{Fixed-candidate cross-latency matrix (continued).}\\")
    lines.append(r"\toprule $\lambda$ & Method & Mean locks & Integral & Trace eq. & Fallback & Raw cyc. \\\midrule\endhead")
    lines.append(r"\bottomrule\endfoot")
    for cohort_key, cohort_lbl in [
        ("all_600", "Panel A: Full 600-cell matrix ($n=120$ per latency)"),
        ("original_360", "Panel B: Original 360-cell subset ($n=60$ for $\\lambda\\in\\{0,1,2,5\\}$; $n=120$ for $\\lambda=3$)"),
    ]:
        lines.append(f"\\multicolumn{{7}}{{@{{}}l}}{{\\textbf{{{cohort_lbl}}}}} \\\\\\midrule")
        sub = [r for r in frows if r["cohort"] == cohort_key]
        sub.sort(key=lambda r: (int(r["latency"]), r["method"]))
        for r in sub:
            lat = int(r["latency"])
            m = esc(r["method"])
            n_val = int(r["n"])
            te = int(r["trace_equal_old"])
            ml = float(r["lock_count_mean"])
            mi = float(r["integral_mean"])
            fb = int(r["precheck_fallback"])
            rc = int(r["raw_bounded_cycle"])
            lines.append(f"{lat} & \\texttt{{{m}}} & {ml:.3f} & {mi:.2f} & {te}/{n_val} & {fb} & {rc} \\\\")
        if cohort_key == "all_600":
            lines.append(r"\midrule")
    lines.append(r"\end{longtable}}")

    # S4: Study 2 Exhaustive Regime B Policy Table + Primary Contrasts
    lines.append(r"\clearpage")
    lines.append(r"\section*{S4. Study 2 Complete Closed-Loop Policies and Primary Contrasts}")
    lines.append(r"\addcontentsline{toc}{section}{S4. Study 2 Complete Closed-Loop Policies and Primary Contrasts}")

    s2_rows = []
    with open(data_dir / "study_summary.csv") as f:
        for r in csv.DictReader(f):
            if r["study"] == "2" and r["stratum"] == "all":
                s2_rows.append(r)

    reg_b_rows = sorted([x for x in s2_rows if x["group"] == "B"], key=lambda x: float(x["makespan_mean"]))
    lines.append(
        f"Table~\\ref{{tab:s_regb}} lists all {len(reg_b_rows)} Regime~B closed-loop policies evaluated over 100 "
        f"missions (10 seed blocks), sorted by mean makespan; Table~\\ref{{tab:s_contrasts}} reports the exact "
        f"seed-block paired contrasts for \\texttt{{fapr\\_2s\\_layered}} against all six primary references across "
        f"Regimes~A and~B (all 1,088 paired contrasts across both aggregation levels are stored in Online Resource~2, "
        f"\\texttt{{primary\\_baseline\\_contrasts.csv}})."
    )

    lines.append(r"\subsection*{S4.1 Regime B Complete Closed-Loop Policy Summary (100 Missions)}")
    lines.append(
        r"Mean locks counts pre-validation leases per mission. The last column gives installed edits "
        r"among those labelled safe by the planner. In risky atomic policies a flagged edit can be lost "
        r"when another member fails. Theorem~8 protects only whole groups satisfying its hypotheses."
    )
    lines.append(
        r"\par\smallskip{\footnotesize\raggedright Figure~5b pairs the following rows of Table~\ref{tab:s_regb} "
        r"in display order (one-sided, two-sided).\par "
        r"\texttt{st\_safe\_fast\_nopinned} and \texttt{fapr\_2s\_safe\_nopinned}\par "
        r"\texttt{st\_layer\_task\_fast\_nopinned} and \texttt{fapr\_2s\_layered\_nopinned}\par "
        r"\texttt{st\_pinned\_safe\_fast} and \texttt{fapr\_2s\_safe}\par "
        r"\texttt{pinned\_layered\_task} and \texttt{fapr\_2s\_layered}\par}"
    )
    lines.append(r"{\scriptsize\setlength{\tabcolsep}{3.0pt}\begin{longtable}{@{}p{48mm}rrrrr@{}}")
    lines.append(f"\\caption{{All {len(reg_b_rows)} Regime~B closed-loop policies (100 missions, 10 seed blocks).}}\\label{{tab:s_regb}}\\\\")
    lines.append(r"\toprule Policy & Mean $M$ & Mean locks & Aborts & Partial & Flagged acc./tot. \\\midrule\endfirsthead")
    lines.append(r"\caption[]{Regime~B closed-loop policies (continued).}\\")
    lines.append(r"\toprule Policy & Mean $M$ & Mean locks & Aborts & Partial & Flagged acc./tot. \\\midrule\endhead")
    lines.append(r"\bottomrule\endfoot")
    for r in reg_b_rows:
        m = esc(r["method"])
        mm = float(r["makespan_mean"])
        ml = float(r["lock_count_mean"])
        ab = int(float(r["failed_sum"])) if r.get("failed_sum") else 0
        pa = str(int(float(r["partial_sum"]))) if r.get("partial_sum") not in ("", None) else "---"
        cs = r.get("core_sum", "")
        ca = r.get("core_accepted_sum", "")
        core_str = f"{int(float(ca))}/{int(float(cs))}" if cs not in ("", None) else "---"
        lines.append(f"\\texttt{{{m}}} & {mm:.2f} & {ml:.2f} & {ab} & {pa} & {core_str} \\\\")
    lines.append(r"\end{longtable}}")

    lines.append(r"\subsection*{S4.2 Primary Paired Contrasts (\texttt{2S-Layered} vs.\ Six Headline References)}")
    lines.append(
        r"\begin{table}[htbp]\centering\scriptsize\setlength{\tabcolsep}{2.2pt}\caption{Seed-block ($n=10$) exact "
        r"Wilcoxon DP contrasts for \texttt{fapr\_2s\_layered} minus reference (10,000-resample 95\% CIs).}"
        r"\label{tab:s_contrasts}\begin{tabularx}{\linewidth}{@{}l>{\raggedright\arraybackslash}Xrrrrr@{}}"
        r"\toprule Grp & Reference & Mean $\Delta M$ & Block 95\% CI & Exact $p$ & Holm-6 & W/T/L \\\midrule"
    )
    with open(data_dir / "primary_baseline_contrasts.csv") as f:
        for r in csv.DictReader(f):
            if (
                r["method"] == "fapr_2s_layered"
                and r["metric"] == "makespan"
                and r["level"] == "seed_block"
                and r["reference"] in ("fapr_safe", "old_edge", "no_lease", "fapr_risk", "fapr_2s_safe", "oracle_ref")
            ):
                lines.append(
                    f"{r['group']} & \\texttt{{{esc(r['reference'])}}} & {float(r['mean_difference']):+.2f} & "
                    f"$[{float(r['ci95_low']):+.2f}, {float(r['ci95_high']):+.2f}]$ & ${r['p_exact']}$ & "
                    f"{float(r['holm_primary_p']):.5f} & {r['wins']}/{r['ties']}/{r['losses']} \\\\"
                )
    lines.append(r"\bottomrule\end{tabularx}\end{table}")

    # S5-S6: Out-of-Sample LOSO Calibration & Study 3 Stress Grid
    lines.append(r"\clearpage")
    lines.append(r"\section*{S5. Held-out calibration}")
    lines.append(r"\addcontentsline{toc}{section}{S5. Held-out calibration}")

    cal = json.load(open(data_dir / "calibration.json"))

    lines.append(
        r"Table~\ref{tab:s_loso} summarizes all 80 leave-one-seed-out (LOSO) risk-binning fits (2 regimes $\times$ "
        r"10 held-out seed folds $\times$ 4 calibration modes; 1,084 total raw calibration samples stored in Online "
        r"Resource~2, \texttt{calibration\_samples.json}). In Regime~B \texttt{st\_cluster}, two held-out seed blocks "
        r"(\texttt{6003}, \texttt{6006}) had zero cluster-mode test transactions, so held-out Brier statistics "
        r"aggregate the 8 nonempty test folds."
    )
    lines.append(
        r"\begin{table}[htbp]\centering\scriptsize\setlength{\tabcolsep}{2.2pt}\caption{Out-of-sample 10-fold LOSO "
        r"calibration summary across Regimes~A and~B (5-bin monotone risk models).}\label{tab:s_loso}"
        r"\begin{tabularx}{\linewidth}{@{}l>{\raggedright\arraybackslash}Xrrrrr@{}}\toprule Grp & Mode & Eval.\ folds "
        r"& Test $n$ & Mean Brier & Brier range & Bin 1 / Bin 5 \\\midrule"
    )
    for grp in ("A", "B"):
        seeds = sorted(cal[grp].keys())
        for mode in ("st_atomic", "st_cluster", "two_atomic", "two_task"):
            briers = []
            tot_test = 0
            b1s, b5s = [], []
            for sd in seeds:
                rec = cal[grp][sd][mode]
                tot_test += int(rec["n_test"])
                if rec["heldout_brier"] is not None:
                    briers.append(float(rec["heldout_brier"]))
                b1s.append(float(rec["bins"][0]))
                b5s.append(float(rec["bins"][-1]))
            b_mean = statistics.mean(briers)
            b_lo, b_hi = min(briers), max(briers)
            lines.append(
                f"{grp} & \\texttt{{{esc(mode)}}} & {len(briers)}/10 & {tot_test} & "
                f"{b_mean:.4f} & $[{b_lo:.3f},{b_hi:.3f}]$ & {statistics.mean(b1s):.3f} / {statistics.mean(b5s):.3f} \\\\"
            )
    lines.append(r"\bottomrule\end{tabularx}\end{table}")

    lines.append(r"\clearpage")
    lines.append(r"\section*{S6. Errors under misspecified service bounds}")
    lines.append(r"\addcontentsline{toc}{section}{S6. Errors under misspecified service bounds}")
    lines.append(
        r"Table~\ref{tab:s_stress} records all 18 cells of Study~3 (3 realized duration-multiplier regimes $\times$ "
        r"6 closure/policy modes; 20 missions per cell under fixed public bounds $[0.7,1.8]$). Under \texttt{both} "
        r"misspecification ($[0.5,2.5]$), 8 of 60 snapshots under 2S encountered inconsistent observed starts and "
        r"were excluded from lower-bound pair auditing, leaving 52/60 snapshots (5,200 task--snapshot pairs). Each pair supplies two scalar checks. "
        r"The 79 violations comprise 25 start and 54 finish errors with nine overlaps. "
        r"These diagnostic replays are shared across policies using the same closure. "
        r"Errors count scalar tests. Excess and raw cycles count overlapping events among successful returns only. "
        r"In the last regime all five raw cycles among 52 successful returns also had visible excess. "
        r"The eight excluded snapshots had eight cycles and seven excesses."
    )
    lines.append(
        r"\begin{table}[htbp]\centering\scriptsize\setlength{\tabcolsep}{2.2pt}\caption{Complete Study~3 "
        r"duration-support mismatch audit across all 18 cells (20 missions per cell; public bounds $[0.7,1.8]$).}"
        r"\label{tab:s_stress}\begin{tabularx}{\linewidth}{@{}l>{\raggedright\arraybackslash}Xrrrrrr@{}}"
        r"\toprule Support & Closure / Policy & Pairs & Errors & Excess & Raw cyc. & $Z$ FP & Mean $M$ \\\midrule"
    )
    with open(data_dir / "study_summary.csv") as f:
        s3_rows = [r for r in csv.DictReader(f) if r["study"] == "3" and r["stratum"] == "all"]
    for r in sorted(s3_rows, key=lambda x: (x["group"], x["method"])):
        def ni(k):
            return int(float(r[k])) if r.get(k) not in ("", None) else 0

        lines.append(
            f"{esc(r['group'])} & \\texttt{{{esc(r['method'])}}} & {ni('audited_pairs_sum')} & "
            f"{ni('bound_violations_sum')} & {ni('precheck_fallback_sum')} & {ni('raw_bounded_cycle_sum')} & "
            f"{ni('z_false_positives_sum')} & {float(r['makespan_mean']):.2f} \\\\"
        )
    lines.append(r"\bottomrule\end{tabularx}\end{table}")

    # S7: Study 4A All Scales & Both Objectives + Study 4C Paired 2S Grid
    lines.append(r"\clearpage")
    lines.append(r"\section*{S7. Seven solvers at four fleet sizes and the clock audit}")
    lines.append(r"\addcontentsline{toc}{section}{S7. Seven solvers at four fleet sizes and the clock audit}")
    lines.append(
        r"Table~\ref{tab:s_solver} reports the seven-mode fixed-frontier benchmark for $N\in\{16,64,128,200\}$ across "
        r"both lexicographic (LEX) and weighted ($\alpha=0.1$) objectives (the complete $N=4$--$200$ table appears in "
        r"Online Resource~2, \texttt{solver\_benchmark.csv}). Table~\ref{tab:s_deadline} reports all 36 paired "
        r"two-sided (\texttt{2S}) cells of Study~4C ($N\in\{64,128,200\}$, $\gamma_{\mathrm{rt}}\in\{0,0.5,1.0\}$, "
        r"original and rechecked versions). The 54-row \texttt{physical\_deadline.csv} in "
        r"Online Resource~2 also retains the 18 \texttt{full\_safe}/\texttt{pinned\_safe} comparator cells. Across "
        r"the 18 re-certified cells, live re-certification executes 354 minimal-element rechecks (241 at "
        r"$\gamma_{\mathrm{rt}}>0$, 113 checks at $\gamma_{\mathrm{rt}}=0$), trims 20 expired core edits, "
        r"abstains 5 times, and installs 571/571 (100\%) surviving core edits with 0 full aborts (delayed comparators: "
        r"591/591 core edits, 0 full aborts). The rechecked policy keeps the original lease domain and adds resources for surviving minima after trimming."
    )

    lines.append(r"{\scriptsize\setlength{\tabcolsep}{2.5pt}\begin{longtable}{@{}rlp{33mm}rrrr@{}}")
    lines.append(
        r"\caption{Study~4A seven-mode solver scaling for $N\in\{16,64,128,200\}$ under LEX and $\alpha=0.1$ "
        r"(25 frontiers per size). Mean ratios exclude zero denominators, leaving 24 at $N=128$ "
        r"and 25 elsewhere. All solvers use the same verified \textsc{PD-Split} lower bound on each frontier.}\label{tab:s_solver}\\"
    )
    lines.append(r"\toprule $N$ & Obj. & Solver & Med.\ (\si{\micro\second}) & P95 (\si{\micro\second}) & OBJ/OPT & OBJ/LB \\\midrule\endfirsthead")
    lines.append(r"\caption[]{Study~4A seven-mode solver scaling (continued).}\\")
    lines.append(r"\toprule $N$ & Obj. & Solver & Med.\ (\si{\micro\second}) & P95 (\si{\micro\second}) & OBJ/OPT & OBJ/LB \\\midrule\endhead")
    lines.append(r"\bottomrule\endfoot")
    with open(data_dir / "solver_benchmark.csv") as f:
        sb_rows = list(csv.DictReader(f))
    for r in sorted(sb_rows, key=lambda x: (int(x["scale"]), x["objective"], x["solver"])):
        if int(r["scale"]) in (16, 64, 128, 200):
            lines.append(
                f"{r['scale']} & {esc(r['objective'])} & \\texttt{{{esc(r['solver'])}}} & "
                f"{float(r['median_us']):.1f} & {float(r['p95_us']):.1f} & "
                f"{float(r['obj_over_opt']):.6f} & {float(r['obj_over_dual_lb']):.6f} \\\\"
            )
    lines.append(r"\end{longtable}}")

    lines.append(r"\clearpage")
    lines.append(r"{\scriptsize\setlength{\tabcolsep}{2.2pt}\begin{longtable}{@{}rrp{37mm}rrrrr@{}}")
    lines.append(
        r"\caption{Study~4C paired two-sided (\texttt{2S}) real-time effective-clock audit across $N\in\{64,128,200\}$ "
        r"and $\gamma_{\mathrm{rt}}\in\{0,0.5,1.0\}$ (36 cells, 10 missions/cell; 18 re-certified cells total 354 "
        r"rechecks, 20 trims, 5 abstentions, 571/571 surviving core installed; 18 delayed cells total 591/591 core "
        r"installed; 0 full aborts).}\label{tab:s_deadline}\\"
    )
    lines.append(r"\toprule $N$ & $\gamma_{\mathrm{rt}}$ & Policy & Rech. & Trim & Abst. & Core & Mean $M$ \\\midrule\endfirsthead")
    lines.append(r"\caption[]{Study~4C real-time effective-clock audit (continued).}\\")
    lines.append(r"\toprule $N$ & $\gamma_{\mathrm{rt}}$ & Policy & Rech. & Trim & Abst. & Core & Mean $M$ \\\midrule\endhead")
    lines.append(r"\bottomrule\endfoot")
    with open(data_dir / "physical_deadline.csv") as f:
        pd_rows = list(csv.DictReader(f))
    for r in sorted(pd_rows, key=lambda x: (int(x["scale"]), float(x["stratum"].split("=")[1]), x["method"])):
        if "2s_" in r["method"]:
            g = r["stratum"].split("=")[1]
            lines.append(
                f"{r['scale']} & {g} & \\texttt{{{esc(r['method'])}}} & "
                f"{int(float(r['recert_rechecks_sum']))} & {int(float(r['recert_trimmed_sum']))} & "
                f"{int(float(r['recert_abstained_sum']))} & "
                f"{int(float(r['core_accepted_sum']))}/{int(float(r['core_sum']))} & "
                f"{float(r['makespan_mean']):.2f} \\\\"
            )
    lines.append(r"\end{longtable}}")

    # S8-S9: Study 5 All 14 Heterogeneous Naive-Failure Certificates & Study 6 Receipts
    lines.append(r"\clearpage")
    lines.append(r"\section*{S8. When restricting the lease families changes the radius}")
    lines.append(r"\addcontentsline{toc}{section}{S8. When restricting the lease families changes the radius}")
    lines.append(
        r"{\small Table~\ref{tab:s_radius} lists the 14 cases (out of 31 heterogeneous "
        r"clip-crossings across 504 heterogeneous frontiers) where the doubly-minimal comparator "
        r"$\varepsilon_{\mathrm{min\text{-}min}}$ (restricting both weak outsiders and inner strong sets in "
        r"Equation~(12) to inclusion-minimal covers) strictly underestimates the exact clipped stability radius "
        r"$\varepsilon^\star_{\mathrm{full}}$ (total error $8399/2100$, max error $19/35$). Restricting only the "
        r"inner strong set while enumerating all weak outsiders yields 17/31 failures (max error $19/20$, "
        r"total error $1777/280$). The 17 include all 14 above. The script \texttt{check\_radius.py} recomputes both comparisons for all 31 crossings. All 504 unit-price certificates, all 504 heterogeneous-price certificates, and all "
        r"120 standalone rational LP clipping trials match independent exact root verification with zero discrepancy.\par}"
    )
    lines.append(
        r"\begin{table}[htbp]\centering\scriptsize\setlength{\tabcolsep}{2.0pt}\renewcommand{\arraystretch}{0.96}"
        r"\caption{All 14 benchmark frontiers where heterogeneous pricing crosses clipping and the doubly-minimal "
        r"comparator $\varepsilon_{\mathrm{min\text{-}min}}$ strictly underestimates $\varepsilon^\star_{\mathrm{full}}$ "
        r"(exact rational fractions).}\label{tab:s_radius}\begin{tabularx}{\linewidth}{@{}>{\raggedright\arraybackslash}Xlrrr@{}}"
        r"\toprule Mission & Pair & Exact $\varepsilon^\star_{\mathrm{full}}$ & Naive $\varepsilon_{\mathrm{min\text{-}min}}$ & Error \\\midrule"
    )
    with open(data_dir / "stability_certificates.csv") as f:
        sc_rows = [r for r in csv.DictReader(f) if r["prices"] == "heterogeneous" and r["naive_error"] not in ("0", "")]
    sc_rows.sort(key=lambda r: Fraction(r["naive_error"]), reverse=True)
    for r in sc_rows:
        pair = esc(
            f"{r['direct']}/{r['equivalent']}"
            .replace("causal_direct/causal_eq", "c_dir/c_eq")
            .replace("direct/static_eq", "dir/stat_eq")
            .replace("prec_dir/stat_eq_certified", "prec/c_eq_cert")
            .replace("prec_direct/causal_eq_certified", "prec/c_eq_cert")
        )
        m_short = esc(r["mission"].replace("generated-", "gen-").replace("original-sequential-", "orig-"))
        lines.append(
            f"\\texttt{{{m_short}}} & \\texttt{{{pair}}} & "
            f"${r['exact_root']}$ & ${r['minimal_only_ratio']}$ & $+{r['naive_error']}$ \\\\"
        )
    lines.append(r"\bottomrule\end{tabularx}\end{table}")

    trace = json.loads((data_dir / "study6_forensic_case.json").read_text())
    row = trace["complete_episode"]["transactions"][trace["epoch_index"]]
    assert row["selected_core"] == [20, 42, 75, 84, 86] and row["actual_rejected"] == [13]
    assert set(map(int, row["selected_edits"])) - set(row["selected_core"]) == {13, 31, 57, 61}
    lines.append(r"\section*{S9. Reconstructing the first warehouse transaction}")
    lines.append(r"\addcontentsline{toc}{section}{S9. Reconstructing the first warehouse transaction}")
    lines.append(
        r"{\footnotesize In \texttt{spatial\_warehouse-16-6008}, task 94 ran from 0 to 10. "
        r"Tasks 0, 1 and 4 start at zero. Among roots ahead of 94 that contend for its resources, "
        r"2, 55 and 71 need station 3, held by 0 for at least 7 units. Task 52 needs station 1, held by 1 "
        r"for at least 8. Tasks 26, 38 and 78 need robots 12, 3 and 9 respectively, held by 4 for at least 11. "
        r"The remaining root competitor 97 follows 94. Thus $s_{94}=0$ and $s_2\ge10+\sqrt{52}$. "
        r"The direct bound from 94 to 20 is only 15. Instead, task 6 was reported on $r_7$ from 56 to 66. "
        r"Doing 20 first would require $54+7+5\le56$. Hence $s_{20}\ge66+5=71$. "
        r"Task 13 ran from 26 to 43 without a report. No task started in $(66,69]$.\par "
        r"The lease on $r_7$ cost 13 resource-time units through validation at 82. "
        r"The guard covered 15 resources for six more units, bringing the total to $13+15\times6=103$. "
        r"At 88 the executor installed tasks 20, 42, 75, 84 and 86 in the core, plus 31, 57 and 61. "
        r"Only 13 failed. The separate six-edit proposal $\{13,31,42,61,86,94\}$ under full freezing held "
        r"11 leases for 143 units and aborted. These proposals differ. The four event and input digests "
        r"are stored in \texttt{study6\_forensic\_case.json} in Online Resource~2.}"
    )

    out_tex.parent.mkdir(parents=True, exist_ok=True)
    out_tex.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Generated", out_tex, "bytes=", out_tex.stat().st_size)
    return out_tex



if __name__ == "__main__":
    build_esm_tables()
