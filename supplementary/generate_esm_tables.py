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

    # Independent bounds audit, the finite corpus and fixed proposals
    lines.append(r"""\section*{S3. Implementation checks and fixed revisions}
\addcontentsline{toc}{section}{S3. Implementation checks and fixed revisions}
\subsection*{S3.1 Comparing dense and indexed updates}
The dense algorithm scans all relevant pairs after an update. The indexed algorithm keeps the competitors for each resource and the successors affected by a change. On the timing instances, the two implementations returned identical start and completion floors, ceilings, sets of inferred starts and feedback arcs. For each size we used one warehouse instance (seed 4001) and alternated four calls per algorithm in a separate timing run. Table~\ref{tab:s_closure} compares medians for a single closure calculation.

For an additional audit we simulated the 200 missions in Section~S4 without revisions and sampled at each designated trigger completion. We repeated the first two seeds per regime (40 missions) with each base service duration set to four times nominal. The uncapped calculation returned no floor above the realized time by more than $10^{-8}$ in 105,000 and 21,000 task checks, respectively. At the 700 ordinary and 140 shock observations it also made no false assertion of a start or an inevitable atomic failure. This test uses the same simulator and double-precision arithmetic as the policies.

\begin{table}[htbp]\centering\small
\caption{Wall time for one closure in milliseconds. Speedup divides the two medians}\label{tab:s_closure}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}rrrr@{}}
\toprule Robots & Dense & Indexed & Speedup\\\midrule""")
    grouped = defaultdict(lambda: defaultdict(list))
    for row in json.loads((data_dir / "closure_benchmark.json").read_text()):
        grouped[int(row["scale"])][row["method"]].append(float(row["seconds"]))
    for n in sorted(grouped):
        dense, indexed = (1000*statistics.median(grouped[n][key]) for key in ("dense","indexed"))
        lines.append(f"{n} & {dense:.3f} & {indexed:.3f} & {dense/indexed:.3f}"+r"$\times$\\")
    lines.append(r"""\bottomrule\end{tabular*}\end{table}

\subsection*{S3.2 Enumerating two guarantees on one corpus}
We generated 1,024 five-task instances with seed 20261201, indexed by $i$ starting at zero. Each task requires one of three robots and one of three stations, with nominal duration one or two. Each earlier task independently becomes a predecessor with probability 0.25. Priorities initially equal task indices. We increased the priority numbers of $1+(i\bmod 2)$ sampled tasks by ten. In odd cases travel is enabled between the sites at 0, 1 and 2. We tested the abstract windows $a=i\bmod 3$ and $b=a+1+(i\bmod 4)$ without reports. These windows need not correspond to the message protocol used in rolling repair.

Tasks 0 and 1 each take either their nominal duration or two units longer. For every lease on old resources, we compared the events through $b$ with those under full freezing in each of the four cases. For the installation test we marked every edit as protected and asked whether any edited task had started by $b$ in any case. The same simulated prefixes serve both tests. Travel, edit count and validation length vary together, so the totals do not isolate a travel effect. The routine \texttt{compare\_guarantees.py} verifies the corpus digest, checks the maximal failures against all supersets and records the two minimum lease sizes. The installation minimum is undefined when an edited task can start by $a$.

For the 354 instances with certified minima we also minimized the number of resources in each sufficient cover, enumerating subsets with \texttt{check\_lease\_costs.py}. Screening reduced the minimum from one to zero in 72 cases, from two to one in 12 and from two to zero in three. The screened minimum fell below the exact trace minimum in 62 instances, equaled it in 280 and exceeded it in 12. A sufficient installation test may require a direct hit where a trace-preserving lease already protects an edit indirectly (Section~S2.3).

\subsection*{S3.3 Mid-execution evidence}
The separate history comparison uses seed 20261231 and 512 instances with 16--20 tasks and 6, 9 or 12 robots. We crossed travel with twofold impairment. If $m$ distinct completion times occur, the two observation indices are $\lfloor m/4\rfloor$ and $\lfloor3m/5\rfloor$ in increasing order starting at zero. We sampled partial reports and up to three changes, with delay from zero to three units. The service ceilings were $1.8d_i$ without impairment and $3.6d_i$ with impairment.

The short history starts at the trigger with unknown initial availability. In the full history the origin is zero and a first visit needs no travel. In both cases the audit rounds the distance for a travel ceiling up to a multiple of $1/1024$ before dividing by speed. Figure~5\textbf{b} uses a controlled replay of the same views, proposals and 554 full-freeze failures. Equation~(8) disables the priority tie at a positive origin. The original audit also allowed this tie at the trigger. In the short history, applying (8) changed the total minimum lease size and detections from 2,004 and 48 to 2,008 and 45 without ceilings, and from 1,997 and 57 to 2,002 and 53 with ceilings. The full-history pairs stayed at 1,885 and 206, and 1,744 and 324.

Online inference uses floating-point travel distances, accepts an announced fault time as evidence of completion of its trigger task and applies the known slowdown to the input duration ceiling. In the impaired cases this can give $7.2d_i$ before taking the minimum with a reported completion. The audit uses observation rows as completion anchors and the supplied $3.6d_i$ directly. With ceilings, the online rule detected 77 failures with the short history and 346 with the full history.

\subsection*{S3.4 Holding proposals fixed across delays}
We paired 8, 16, 32 and 64 robots with 50, 100, 200 and 400 tasks. Two loads, two to four roles and seeds 1001--1005 give 120 cells per delay, retaining equal design weights. At $\lambda=3$ there are 114 distinct combinations of proposal and full-freeze event record. The subset in Table~\ref{tab:s_fixed} keeps all sizes at $\lambda=3$ and only the 16- and 32-robot fleets at other delays. The archived digests compare completed event records. They can miss a start shifted from the scan at $b$ to a second scan at $b$ after release. In a separate replay, \texttt{check\_prefixes.py} captured the ordered event digest and started set immediately before validation. Both matched the full freeze for each of the six archived rules in all 600 cells, including the 27 rejections. The same held with the corrected service ceiling below. Here ST denotes the online rule and 2S denotes two-sided inference.

Occupancy integrates the number of reserved resources through validation and any handoff. In these delay-only instances, service can reach $2d_i$. The archived guarded rule assumes $1.8d_i$. At $\lambda=3$, visible excesses in 29 cells and cycles in eight overlap in six, so 31 reverted to uncapped inference. In the other 89, 17 of 1,135 finite start ceilings were too early across nine cells at tolerance $10^{-8}$. None produced a false assertion that a task had started by activation. The same errors recur at each delay.

We reran all five delays at $2d_i$ using the same proposals. The last row in each block reports this controlled replay for the balanced design. No fallback or premature ceiling occurred and all 600 event digests matched. At $\lambda=3$ only three cells changed lease size. The file \texttt{boundary\_checks.json} records this comparison and the replay in S3.3.

{\footnotesize\setlength{\tabcolsep}{2.5pt}\renewcommand{\arraystretch}{1.02}
\begin{longtable}{@{\extracolsep{\fill}}rlrrrrrrrr@{}}
\caption{Mean lease size $|L|$ and occupancy, with counts of excesses and cycles. The subset has 60 cells per delay except at $\lambda=3$, where both panels use all 120}\label{tab:s_fixed}\\
\toprule & & \multicolumn{4}{c}{600 design cells} & \multicolumn{4}{c}{360 overlapping cells}\\
\cmidrule(lr){3-6}\cmidrule(l){7-10}
$\lambda$ & Rule & $|L|$ & Occup. & Exc. & Cyc. & $|L|$ & Occup. & Exc. & Cyc.\\\midrule\endfirsthead
\caption[]{Reservations at five delays (continued)}\\
\toprule & & \multicolumn{4}{c}{600 design cells} & \multicolumn{4}{c}{360 overlapping cells}\\
\cmidrule(lr){3-6}\cmidrule(l){7-10}
$\lambda$ & Rule & $|L|$ & Occup. & Exc. & Cyc. & $|L|$ & Occup. & Exc. & Cyc.\\\midrule\endhead
\bottomrule\endfoot""")
    with (data_dir / "fixed_candidate_hierarchy.csv").open() as f:
        fixed = {(r["cohort"], int(r["latency"]), r["method"]):r for r in csv.DictReader(f)}
    methods = {"old_edge":"Old-Edge", "static_eq":"Static", "dag_causal_eq":"DAG",
               "st_causal_eq":"ST", "2s_unbounded_causal_eq":r"$2\mathrm{S}_\infty$",
               "2s_bounded_causal_eq":r"2S $1.8d$"}
    replay=json.loads((_HERE/"boundary_checks.json").read_text())["fixed"]["by_latency"]
    for latency in (0,1,2,3,5):
        if latency:
            lines.append(r"\midrule")
        for index, (key, name) in enumerate(methods.items()):
            vals = [str(latency) if not index else "",name]
            for cohort in ("all_600","original_360"):
                r = fixed[cohort,latency,key]
                assert r["trace_equal_old"] == r["n"]
                vals += [f"{float(r['lock_count_mean']):.3f}",f"{float(r['integral_mean']):.2f}",
                         r["precheck_fallback"],r["raw_bounded_cycle"]]
            lines.append(" & ".join(vals) + r"\\*")
        z=replay[str(latency)]["2.0"]
        assert z["cells"]==z["trace_equal"]==120 and not z["fallback"] and not z["early_upper"]
        lines.append(" & ".join(["",r"2S $2d$",f'{z["locks"]/120:.3f}',f'{z["occupancy"]/120:.2f}',
                                 str(z["visible_excess"]),str(z["cycle"]),"--","--","--","--"])+r"\\")
    lines.append(r"\end{longtable}}")

    # Policies, generator and paired inference
    lines.append(r"""\section*{S4. Closed-loop policies and paired comparisons}
\addcontentsline{toc}{section}{S4. Closed-loop policies and paired comparisons}
\subsection*{S4.1 Mission construction}
Each seed (2001--2010 in A, 6001--6010 in B) gives ten missions. We crossed warehouse, workcell, fork--join, layered merge and random acyclic networks with two fleet sizes, 16 robots for 100 tasks and 32 robots for 200 tasks. The number of roles cycles from two to four. Nominal service $d_i$ is uniform on the integers 4--12. With probability 0.35, a background delay adds a uniform integer between 1 and $d_i$. A task near the first quartile in nominal completion order takes at least $d_i+\max(2,\lfloor d_i/2\rfloor)$ units.

In A we imposed durations of at least $1.25d_i$ on tasks at the 15th, 35th, 55th and 75th percentiles. In B we added $\max(2,0.5d_i)$ near the 15th, 40th and 65th percentiles, favoring teams with high loads. At each of these completions, the small fleet loses speed on one team member and the large fleet on two, with preference for unaffected members. Tasks that subsequently use an affected robot take 2.8 times their base duration.

At $\lambda=3$, activation follows the cutoff by three units, validation follows activation by 13 and handoff takes six. At cutoff the first robot on the trigger team supplies a fresh report. The coordinator samples peers at $\trig+\lambda$ and $\trig+2\lambda$, after selection. Their replies enter a cache for later decisions. Any installation clears the cache. In B the two pinned layered policies in Table~\ref{tab:s_factor} installed at least one edit in each of their 297 transactions and therefore cleared it every time.

If no edit is proposed the clock advances to $\trig+4\lambda+1$. A full rejection releases the lease at $b$ and ends at $b+\lambda$. Triggers completed during a revision are skipped. After installation the history of admissible scans restarts at $c$. After full rejection with a nonempty lease it restarts at acknowledgment, $b+\lambda$. Otherwise its origin is unchanged. The next public record retains the 2S start ceilings certified by the last activation. These bounds concern a prefix that no later lease can change. As started tasks keep their assignments, induction over revisions preserves each certificate when the report cache is cleared. Online ST omits these ceilings and the additional completion anchor that 2S derives from a fault notice. Both rules use announced slowdowns in service floors and both pinned forecasts can use fault information.

\subsection*{S4.2 Comparing decisions}
Table~\ref{tab:s_factor} holds two design choices fixed at a time. The eight policies use the same search limit, compare two fast covers during scoring and solve the selected cover exactly. The exposure calculation uses $[a-10^{-9}, b+10^{-9}]$ as its middle interval in scoring and in the final lease objective. This tolerance does not enter the test for protection. The final column subtracts the atomic change from the layered change. Positive values mean that changing inference saves more time in the atomic design. These are descriptive differences of paired means, computed before rounding.

\begin{table}[htbp]\centering\small\setlength{\tabcolsep}{3pt}
\caption{Mean makespan on 100 missions per cell. Each $\Delta$ is 2S minus online ST. The last column gives $\Delta_{\mathrm{layered}}-\Delta_{\mathrm{atomic}}$}\label{tab:s_factor}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}llrrrrrrr@{}}
\toprule & & \multicolumn{3}{c}{Safe atomic} & \multicolumn{3}{c}{Task-level layered} &\\
\cmidrule(lr){3-5}\cmidrule(lr){6-8}
Regime & Forecast & ST & 2S & $\Delta$ & ST & 2S & $\Delta$ & Diff.\\\midrule""")
    with (data_dir / "study_summary.csv").open() as f:
        study = list(csv.DictReader(f))
    policies = {(r["group"],r["method"]):r for r in study if r["study"]=="2" and r["stratum"]=="all"}
    grid = {
        "Restart": ("st_safe_fast_nopinned", "fapr_2s_safe_nopinned", "st_layer_task_fast_nopinned","fapr_2s_layered_nopinned"),
        "Pinned": ("st_pinned_safe_fast", "fapr_2s_safe", "pinned_layered_task", "fapr_2s_layered")}
    for g in ("A","B"):
        for mode,keys in grid.items():
            a,b,c,d = [float(policies[g,k]["makespan_mean"]) for k in keys]
            lines.append(f"{g} & {mode} & {a:.2f} & {b:.2f} & "+fr"${b-a:+.2f}$ & {c:.2f} & {d:.2f} & ${d-c:+.2f}$ & ${(d-c)-(b-a):+.2f}$\\")
    lines.append(r"""\bottomrule\end{tabular*}\end{table}

Table~\ref{tab:s_regb} places these comparisons among the 27 policies evaluated without the fitted risk penalty in B. The eight combinations above use R for restart and P for pinning. A $Z$ marks the calendar with additional inferred starts. Baseline pinned uses the original precedence and report bounds with a pinned forecast. The two local ST variants use a cover heuristic with local exchanges during scoring. A dash means that the record lacks a separate count. The final column reports installed flagged edits over all edits flagged as safe. A flag alone cannot protect a mixed atomic group.

No-Lease, Old-Edge, Static trace, Causal trace and Rescue-Pause score an immediate nominal revision at cutoff. They then apply, respectively, no protection, the full freeze, a static cover, a cover after precedence screening or a pause on all resources of unreported tasks. On acceptance, Rescue-Pause retains those resources during handoff in addition to the participants. The direct rules cover changed rows, their precedence minima or the latter with interruption charges. Frozen Safe and FAPR-Risk simulate the delay, protection and handoff during search. The former limits eligibility by precedence and report bounds. The latter permits uncertainty and adds twice the risk margin. These benchmarks use atomic acceptance.

Oracle-Ref knows the current state and future service and fault rules. It may install its local revision at the trigger itself. Even zero delay in Eq.~(3) would leave one unit until validation. In B the reference handled 300 triggers and 2S-Layered handled 297. The latter finished earlier on 16 missions. Relative to no repair, it recovered $91.96\%$ of the mean makespan difference to Oracle-Ref, $(938.10-674.82)/(938.10-651.82)$ before rounding. The comparison combines information and protocol advantages.

The auction benchmark adapts partial replanning \citep{choi,buckman2019}. It uses a trigger-related task pool, runs bidding separately by role and protects the result with a causal cover. The reset pool and the protection step are specific to this adaptation. In the 100 missions in A, Old-Edge, Static trace and Causal trace had identical event records within each mission and mean occupancy of 591.47, 491.37 and 471.22. As in B, the event records include times and teams but omit leases and messages.

{\footnotesize\setlength{\tabcolsep}{2.9pt}\renewcommand{\arraystretch}{1.04}
\begin{longtable}{@{\extracolsep{\fill}}lrrrrr@{}}
\caption{Policies under persistent degradation. Makespan and resources reserved before validation ($\sum |L|$ across transactions) are mission means. Aborts and partial commits are totals. Flagged gives installed over designated}\label{tab:s_regb}\\
\toprule Policy & Mean $C_{\max}$ & $\sum |L|$ & Aborts & Partial & Flagged\\\midrule\endfirsthead
\caption[]{Policies in B (continued)}\\
\toprule Policy & Mean $C_{\max}$ & $\sum |L|$ & Aborts & Partial & Flagged\\\midrule\endhead
\bottomrule\endfoot""")
    display = dict(zip(grid["Restart"] + grid["Pinned"],
                       [f"{policy} ({forecast})" for forecast in ("R","P")
                        for policy in ("ST-Safe","2S-Safe","ST-Layered","2S-Layered")]))
    display.update({"causal_eq":"Causal trace", "cbba_pr_freeze":"Auction adaptation",
            "da_direct":"Disruption-aware", "fapr_2s_layered_cluster":"2S-Cluster",
            "fapr_2s_layered_zcal":"2S-Layered ($Z$)", "fapr_2s_safe_zcal":"2S-Safe ($Z$)",
            "fapr_risk":"FAPR-Risk","fapr_safe":"Frozen Safe","layer_task_core":"ST task (local)",
            "lex_direct":"Direct LEX","no_lease":"No-Lease","no_repair":"No repair",
            "old_edge":"Old-Edge","oracle_ref":"Oracle-Ref","pinned_safe":"Baseline pinned",
            "prec_direct":"Direct minima","rescue_pause":"Rescue-Pause","st_safe":"ST atomic (local)",
            "static_eq":"Static trace"})
    regb = sorted((r for (g,k),r in policies.items() if g=="B" and "[" not in k),key=lambda r:float(r["makespan_mean"]))
    assert len(regb)==len(display)==27
    for r in regb:
        m = display[r["method"]]
        vals = [m, f"{float(r['makespan_mean']):.2f}", f"{float(r['lock_count_mean']):.2f}"]
        vals.extend(str(int(float(r[key]))) if r.get(key) else "--" for key in ("failed_sum","partial_sum"))
        vals.append(f"{int(float(r['core_accepted_sum'])):,}/{int(float(r['core_sum'])):,}" if r.get("core_sum") else "--")
        lines.append(" & ".join(vals)+r"\\")
    lines.append(r"""\end{longtable}}

\emph{Which edits gained protection?} Of 100 B pairs under pinned layered repair, 94 tied on makespan and 93 also matched on event times, tasks and teams. In these 93, 2S protected 2,570 edits and online ST protected 2,506. This outcome-selected subset allows different proposals.

We also regenerated the 100 first reports and both choices per report. For the 97 identical proposals, protection rose from 1,034 edits under online ST to 1,063 with the full pair test and travel on forced orders, 1,066 with workloads, 1,080 with initial starts and 1,082 with full feedback. Here the initial scan supplies anchors for propagation. In Section~S3.2 it only removes rows. Thirty pairs gained protection. This ordered comparison does not apportion changes in makespan. The script \texttt{check\_first\_decisions.py} includes the three unmatched pairs.

Across all 100 missions, mean planning time was 2.439 seconds for 2S and 1.887 for ST, including 0.597 and 0.019 for bound computation. These are archived measurements. Relative to 2S-Safe, 2S-Layered took 0.254 more planning seconds per mission. The differences in mean occupancy and installations were 1.96 resource-time units $[-1.18,5.50]$ and 0.07 edits $[-0.17,0.33]$ per mission, using the block intervals below.

A replay of both policies matched all 200 event digests. Across 297 decisions per policy, the smallest positive difference $x_i-a$ among selected core edits was 0.50 for ST and 0.689 for 2S. The 20 and 23 edits at equality, respectively, lay outside the core. These gaps check the final comparison only (Section~S2.2). Counting each protected task once per mission gave 2,342 and 2,418, respectively. 

\emph{Independent check of advance protection.} For each selected core we checked that the lease hit every precedence minimum, 891 for online ST and 941 for 2S. We recomputed start floors with integer arithmetic, using the same checker for both policies. The checker uses public assignments, observations and fault notices, carrying forward its own start ceilings on unchanged assignments. This offline audit checks both sets of decisions. Online ST itself carries no ceilings. The policy's computed bounds and the unrevealed service times are excluded.

A tick is $10^{-6}$ mission units. We round each reported time out to the enclosing ticks, expand by one further tick on each side and truncate at zero. We bound travel by integer square roots of scaled squared distances and round the service multiplier down. We propagate pair orders and evaluate the workload formula in Eq.~(7) by enumerating release and tail thresholds. The dispatch test uses upper completion and travel bounds and lower rival start bounds. We compare each resulting floor with the upper endpoint of activation.

This first pass confirmed all 2,664 online ST designations and 2,743 of 2,744 for 2S. The remaining edit was task~92 in the first decision on the 16-robot random network with seed 6003. Propagation from the initial scan left its floor at 64. Full 2S raised it to 73. With zero travel, task~0 releases station~1 at its reported finish near 9. Task~2 is ready at that release. Every other rival that could be ready then also needs the occupied station and comes later in the scan. Keeping the release as one common event therefore places task~2 first, even with uncertainty in its timestamp. Task~67 uses the same station and waits for task~2 to finish. The chain $67,68,74,76$ then puts the start of task~83 no earlier than $48.999999$. It needs station~0 for at least four units, ruling out service before the reported visit of task~13 from 49 to 64. Tasks 83 and 91 require four and five units before task~92. Its floor of $72.999999$ exceeds activation near 67. The scripts \texttt{check\_layered\_margins.py} and \texttt{core\_bounds.py} retain both passes. This calculation tests the recorded choices, conditional on compatible public histories.

\subsection*{S4.3 Block comparisons}
Each row in Table~\ref{tab:s_contrasts} uses ten paired differences of seed means. NumPy's default generator (seed 20261209, unsigned 16-bit integers) drew 10,000 common samples of ten indices with replacement. We report the 2.5th and 97.5th percentiles. Each seed block has one role count, so its share can vary across resamples.

A supplementary stratified check fixed the composition at four blocks with two roles, three with three roles and three with four roles. For the pinned layered comparison in B, enumerating all $4^4\cdot 3^3\cdot 3^3=186{,}624$ ordered resamples within these strata gave 95\% percentile intervals of $[-1.70,-0.09]$ for makespan (2S minus ST) and $[0.53,1.10]$ for protected edits. With only three or four blocks per stratum and six missions differing in makespan, the upper endpoint for time is sensitive to the resampling design. The main analysis retains the pooled interval.

For signed ranks, we drop zeros, average tied ranks and enumerate signs under symmetry. Wins and losses compare block means. We use Holm correction for six tests per regime. Pooling all 1,088 comparisons in \texttt{primary\_baseline\_contrasts.csv} across methods, outcomes, regimes and aggregation levels instead gives adjusted $p=1$ against Frozen Safe in both regimes.

\begin{table}[htbp]\centering\footnotesize\setlength{\tabcolsep}{2.7pt}
\caption{Makespan of 2S-Layered minus each reference. Intervals are unadjusted. W/T/L counts wins, ties and losses across the ten seeds}\label{tab:s_contrasts}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}llrrrrr@{}}
\toprule Regime & Reference & Mean & 95\% interval & Exact $p$ & Holm-6 & W/T/L\\\midrule""")
    with (data_dir / "primary_baseline_contrasts.csv").open() as f:
        contrasts = list(csv.DictReader(f))
    assert len(contrasts)==1088
    for g in ("A","B"):
        if g=="B":
            lines.append(r"\midrule")
        for key in ("fapr_safe","old_edge","no_lease","fapr_risk","fapr_2s_safe","oracle_ref"):
            r, = [x for x in contrasts if x["group"]==g and x["method"]=="fapr_2s_layered" and
                  x["level"]=="seed_block" and x["metric"]=="makespan" and x["reference"]==key]
            assert int(r["holm_primary_p_size"])==6
            if key=="fapr_safe":
                assert float(r["holm_all_p"])==1
            name = display[key].replace(" (P)","")
            lines.append(f"{g} & {name} & ${float(r['mean_difference']):+.2f}$ & "
                         f"$[{float(r['ci95_low']):+.2f},{float(r['ci95_high']):+.2f}]$ & ${r['p_exact']}$ & "
                         f"{float(r['holm_primary_p']):.4f} & {r['wins']}/{r['ties']}/{r['losses']}"+r"\\")
    lines.append(r"""\bottomrule\end{tabular*}\end{table}
The optional replay checks instances, triggers, event digests, makespans and decision totals for 10,200 runs across 200 missions. These cover 13 baselines, 14 online policies (including Table~\ref{tab:s_factor}) and four risk policies at six prices. Replacing CBC~2.10.3 with branch-and-reduce broke 12 baseline ties differently. Only two changes affected execution and makespan, both for Direct minima.

Run \texttt{verify\_artifact.py}, \texttt{check\_pairs.py --intervals} and the checks in Sections~S3.4 and S4.2 from the extracted archive. For policy and clock replays, unpack the snapshot into \texttt{replay/}, populate \texttt{replay/data/} as in \texttt{README\_ESM2.md} and pass \texttt{--root replay}.

The two 2S policies that supplied calibration data also give an additional comparison. Both allow uncertain edits and score the nominal continuation with a pinned prefix. Atomic repair covers all proposed minima and drops a proposal on any certified conflict. Layered repair drops conflicting groups, prices core protection and matches all 200 trajectories of 2S-Layered. Using the same seed resampling, layered minus atomic makespan averaged $-0.45$ $[-1.84,0.91]$ in A and $-50.32$ $[-59.32,-42.88]$ in B. Pricing, screening and acceptance still vary together. The fitted policy mixes two forecasts even at $\kappa=0$.""")

    # Calibration and sensitivity to the service assumptions
    lines.append(r"""\section*{S5. Held-out calibration}
\addcontentsline{toc}{section}{S5. Held-out calibration}
\subsection*{S5.1 What the labels measure}
We label transactions containing uncertain edits by whether validation rejects at least one group. For ST we replay No-Lease and FAPR-Risk proposals. Atomic replay keeps each proposal and buys atomic cover. Cluster replay removes uncertain edits from mixed groups and penalizes uncovered uncertain minima. Pricing, grouping and inference all differ from the 2S task rule. For 2S we use observed outcomes under atomic or task validation. Each label concerns a selected proposal and becomes available only after selection. The 323 ST atomic labels in B span 225 observation contexts because policies can choose different proposals given the same observations.

For each regime and mode we held out all missions of one seed and fitted the other nine. We divided the margin in Section~5.3 into five equal bins, added two pseudo-observations at each midpoint and pooled adjacent bins until risk was nondecreasing. Each of the 1,084 labels enters testing once across the 80 fits.

\begin{table}[htbp]\centering\footnotesize\setlength{\tabcolsep}{2.4pt}
\caption{Risk on held-out seeds. Fractions give nonempty test folds out of ten. Brier scores compare fitted risk with the training event rate. Bins 1 and 5 average fitted risks over all training folds}\label{tab:s_loso}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}llrrrrrr@{}}
\toprule Reg. & Validation & Folds & $n$ & Fitted & Constant & Fold range & Bins 1 / 5\\\midrule""")
    cal = json.loads((data_dir / "calibration.json").read_text())
    samples=json.loads((data_dir/"calibration_samples.json").read_text())
    modes = {"st_atomic":"ST atomic","st_cluster":"ST cluster","two_atomic":"2S atomic","two_task":"2S task"}
    for g in ("A","B"):
        if g=="B":
            lines.append(r"\midrule")
        for mode, name in modes.items():
            fits = [cal[g][sd][mode] for sd in sorted(cal[g])]
            briers = [r["heldout_brier"] for r in fits if r["heldout_brier"] is not None]
            count = sum(r["n_test"] for r in fits)
            const=[]
            for seed,matrix in cal[g].items():
                f=matrix[mode]
                y=[r["label"] for r in samples if (r["mode"],r["seed"],r["group"])==(mode,int(seed),g)]
                assert len(y)==f["n_test"]
                if y:
                    const.append(statistics.mean((v-f["events"]/f["n_train"])**2 for v in y))
            lo,hi = (statistics.mean(r["bins"][k] for r in fits) for k in (0,-1))
            lines.append(f"{g} & {name} & {len(briers)}/10 & {count} & {statistics.mean(briers):.4f} & {statistics.mean(const):.4f} & "
                         f"$[{min(briers):.3f},{max(briers):.3f}]$ & {lo:.3f} / {hi:.3f}"+r"\\")
    lines.append(r"""\bottomrule\end{tabular*}\end{table}

Table~\ref{tab:s_loso} weights nonempty test folds equally. Seeds 6003 and 6006 have no B cluster transactions. Fitted risk improves the mean Brier score for both 2S task samples, while the constant wins for both ST cluster samples. The script \texttt{check\_controls.py} recomputes the 80 fits by weighted block averages and optionally replays all 800 behavior episodes to check the 1,084 labels.

\newpage
\subsection*{S5.2 Pricing rejected work}
The ST policies restart the forecast and use a cover heuristic with local exchanges. The 2S policies pin the prefix and compare greedy and primal--dual covers during scoring. The ST and 2S policies thus differ in forecasting and cover selection as well as inference. Fully certified proposals use the nominal forecast. For uncertain edits, even at $\kappa=0$ the score in Eq.~(19) mixes acceptance and rejection forecasts, unlike the default ranking. The held-out scores assess risk on transactions chosen by the behavior policies that supplied the labels. Calibration at each new price remains untested.

Figure~\ref{fig:penalty}\textbf{a} compares the two 2S policies under persistent degradation. A transaction counts once if any group is rejected. A mission with several such transactions counts once in the adjacent column. The means in Fig.~\ref{fig:penalty}\textbf{b} include all 100 missions at each price.

\begin{figure}[!htbp]
\centering
\includegraphics[width=\linewidth]{FigS1.pdf}
\caption{Rejection penalties in B. Open squares denote atomic repair, filled circles layered repair. \textbf{a} Transactions with rejections and missions affected. Attempt counts vary by policy and $\kappa$ (Table~\ref{tab:s_prices}). \textbf{b} Mean makespan over 100 missions. At $\kappa=\infty$ only zero modeled risk is admissible. Both policies have zero rejections but their means differ by 0.30.}\label{fig:penalty}
\end{figure}

Proposition~2 orders predicted risks for a fixed menu. In a rolling schedule, a choice can change the options available at the next decision. For atomic repair, the number of transactions with a rejection rose from 20 to 21 as $\kappa$ increased from zero to five. At $\kappa=\infty$ only actions with zero modeled risk were eligible. Neither policy incurred a rejection. Mean makespan reached 766.99 for layered repair and 766.69 for atomic repair. In contrast, 2S-Safe restricted the pool before choosing the tasks to revisit. The priced policies filter generated proposals. Their menus can differ even when the resulting transactions incur no rejection.

Table~\ref{tab:s_prices} gives both regimes and all four designs. The 2S task rows correspond to layered repair in Fig.~\ref{fig:penalty}. At $\kappa=100$ in B, 35 partial commits and one full abort account for the 36 transactions with a rejection. They occurred in 31 distinct missions.

\emph{Realized cost at a common price.} Suppose each transaction with any rejection costs $\kappa$ time units. For each policy add this charge to makespan, then average over the 100 B missions. At $\kappa=40$ the layered policy selected at that price cost $677.94+40(0.53)=699.14$, against 702.82 for default layering and 715.56 for 2S-Safe. At $\kappa=100$ the respective means were 727.86, 744.82 and 715.56. Safe atomic repair then cost 12.30 less than the policy selected at 100 and was cheaper in eight of ten seed blocks. These realized-cost comparisons omit a separate charge for reserved capacity.

{\footnotesize\setlength{\tabcolsep}{2.3pt}\renewcommand{\arraystretch}{1.07}
\begin{longtable}{@{\extracolsep{\fill}}lrrrrrrrrr@{}}
\caption{Price and validation design. $C_{\max}$ is the mean makespan. Over 100 missions $\sum |L|$ counts resources reserved before validation across transactions, $P$ partial commits and $F$ full aborts. A transaction with any rejection contributes to $P+F$}\label{tab:s_prices}\\
\toprule & & \multicolumn{4}{c}{A. Local delays} & \multicolumn{4}{c}{B. Persistent degradation}\\
\cmidrule(lr){3-6}\cmidrule(l){7-10}
Validation & $\kappa$ & $C_{\max}$ & $\sum |L|$ & $P$ & $F$ & $C_{\max}$ & $\sum |L|$ & $P$ & $F$\\\midrule\endfirsthead
\caption[]{Price and validation design (continued)}\\
\toprule & & \multicolumn{4}{c}{A. Local delays} & \multicolumn{4}{c}{B. Persistent degradation}\\
\cmidrule(lr){3-6}\cmidrule(l){7-10}
Validation & $\kappa$ & $C_{\max}$ & $\sum |L|$ & $P$ & $F$ & $C_{\max}$ & $\sum |L|$ & $P$ & $F$\\\midrule\endhead
\bottomrule\endfoot""")
    for i,(key,name) in enumerate(zip(("ev_atomic","ev_cluster_guard","fapr_2s_ev_atomic","fapr_2s_ev_layered"),modes.values())):
        if i:
            lines.append(r"\midrule")
        for price in ("0","5","15","40","100","inf"):
            values = [name if price=="0" else "",price if price!="inf" else r"$\infty$"]
            for g in ("A","B"):
                r = policies[g,f"{key}[{price}]"]
                assert float(r["any_reject_sum"])==float(r["failed_sum"])+float(r["partial_sum"])
                values += [f"{float(r['makespan_mean']):.2f}"]
                values += [str(int(float(r[field+"_sum"]))) for field in ("lock_count","partial","failed")]
            lines.append(" & ".join(values)+(r"\\*" if price!="inf" else r"\\"))
    lines.append(r"""\end{longtable}}

\section*{S6. Errors under misspecified service bounds}
\addcontentsline{toc}{section}{S6. Errors under misspecified service bounds}
We varied the actual service multiplier while keeping the public support at $[0.7,1.8]$. The draws were uniform over the declared interval, an interval with a higher maximum ($[0.7,3.0]$), or one with both limits changed ($[0.5,2.5]$). We used two networks per seed, 3001--3010, with three snapshots per mission.

Table~\ref{tab:s_stress} combines two measurements. The diagnostics compare a floor or an inferred start against the execution record on fixed observations. Rows using the same closure share these checks. The makespans come from separate rolling policies. If the order graph still contains a cycle after any fallback, the executor keeps the old plan without a lease. With both limits wrong, each version of 2S-Safe abstained at 23 of 60 decisions and each version of 2S-Layered at 22 of 59. Each affected 11 of 20 missions. The reported makespans include these decisions. The guarded calculation can detect a reported excess or a cycle and revert to uncapped inference. A hidden excess need not trigger this response. With both limits wrong, one guarded ceiling was 7.2 for an actual start near 23.12 (layered merge, seed 3004, trigger 15, task 5). A correct assertion of a start by activation can coexist with an error in its numerical ceiling. FP tests the former only.

\begin{table}[htbp]\centering\footnotesize\setlength{\tabcolsep}{2.2pt}
\caption{Service support and policy outcomes. Pairs count task observations. Errors count violations of start and finish lower bounds. Excess and cycle counts cover consistent returns only. FP counts false certifications of past starts}\label{tab:s_stress}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}llrrrrrr@{}}
\toprule Support & Policy & Pairs & Errors & Excess & Cycles & FP & Mean $C_{\max}$\\\midrule""")
    stress = {(r["group"],r["method"]):r for r in study if r["study"]=="3" and r["stratum"]=="all"}
    for g, title in (("well","Valid"),("upper","Upper"),("both","Both")):
        if g!="well":
            lines.append(r"\midrule")
        for i,(policy,name) in enumerate([("dag/full_safe","DAG safe"),("st/st_safe","ST safe"),
            ("unbounded/fapr_2s_safe","Uncapped safe"),("unbounded/fapr_2s_layered","Uncapped layered"),
            ("bounded/fapr_2s_safe","Guarded safe"),("bounded/fapr_2s_layered","Guarded layered")]):
            r = stress[g,policy]
            row = [title if not i else "",name]
            row += [f"{int(float(r[k+'_sum'])):,}" if r.get(k+"_sum") else "--"
                    for k in ("audited_pairs","bound_violations","precheck_fallback","raw_bounded_cycle","z_false_positives")]
            lines.append(" & ".join(row+[f"{float(r['makespan_mean']):.2f}"])+r"\\")
    lines.append(r"""\bottomrule\end{tabular*}\end{table}

With both limits wrong, eight of the 60 snapshots were inconsistent under 2S. All eight had raw cycles and seven showed visible excess. Of the 52 consistent returns, five had both flags, 40 only excess and seven neither. On the 5,200 remaining task observations, 25 starts and 54 completions violated their respective floors. Nine observations enter both counts. The companion script \texttt{check\_stress.py} distinguishes these 70 affected observations from the 79 failed scalar checks.""")

    # Seven solvers under two objectives, then paired activation clocks
    lines.append(r"""\section*{S7. Solver performance and the activation clock}
\addcontentsline{toc}{section}{S7. Solver performance and the activation clock}
\subsection*{S7.1 Fixed frontiers}
The timing runs used 64 single-threaded workers on Linux with Intel Xeon Platinum 8280L processors, Python 3.12.3, NumPy 1.26.4, SciPy 1.13.1, PuLP 3.3.2 and CBC 2.10.3. Robot counts of 4, 8, 16, 32, 64, 128 and 200 correspond to 20, 50, 100, 200, 400, 800 and 1,000 tasks. At each size, warehouse and random networks contribute ten frontiers each (seeds 4001--4010) and workcells five (4001--4005). Solver order rotates with seed and fleet size. These are fixed disruption-aware rows at $\lambda=3$. All precedence-minimal changes are mandatory. The basic precedence and report floors select exposure charges for unchanged work. No optional-row dummies are present. The implementation deletes redundant purchases in reverse order. The online planner can compare this cover with a greedy one during scoring.

Table~\ref{tab:s_solver} compares verified PD-Split with a rational lower bound (PD), the version returning only scalar values, marginal greedy, branch-and-reduce (B\&R), reduced MILP and two unreduced CBC calls. CBC-1 optimizes the primary cost alone. CBC-2 also resolves exposure ties for LEX. Both use a single objective in the weighted case, which multiplies interruption exposure by $0.1$ as in Section~5.2 of the article. On the 175 weighted problems, greedy cost less than verified PD on 19, tied on 153 and cost more on three. The common denominator in the final column of each panel is the verified PD bound on the corresponding instance. We average ratios over positive denominators, 24 at $N=128$ and 25 elsewhere. For LEX, cost ratios concern only the primary objective.

The file \texttt{frontier\_certificates.json} contains the ordered rows, job supports, prices and all 350 dual witnesses. A separate calculation branches on an uncovered row, removes the rows hit by the chosen resource and records which shared charges have been paid. This finite recursion gives both optima for each frontier without calling the original solvers. For the weighted objective we convert the coefficient and each exposure separately from binary floating point to exact fractions before multiplication. Thus the displayed $0.1$ stands for $3602879701896397/36028797018963968$. It verifies all dual inequalities and all 2,450 covers and reproduces each optimal primary cost. These checks do not repeat the timing runs.

{\tablebodyfont\setlength{\tabcolsep}{2.3pt}\renewcommand{\arraystretch}{1.09}
\begin{longtable}{@{\extracolsep{\fill}}rlrrrrrrrr@{}}
\caption{Median and 95th percentile wall times in ms. Ratios compare the returned cost with the optimum ($O$) and the common lower bound ($D$)}\label{tab:s_solver}\\
\toprule & & \multicolumn{4}{c}{LEX} & \multicolumn{4}{c}{Weighted (weight 0.1)}\\
\cmidrule(lr){3-6}\cmidrule(l){7-10}
$N$ & Solver & Med. & P95 & Cost/$O$ & Cost/$D$ & Med. & P95 & Cost/$O$ & Cost/$D$\\\midrule\endfirsthead
\caption[]{Solver times and costs (continued)}\\
\toprule & & \multicolumn{4}{c}{LEX} & \multicolumn{4}{c}{Weighted (weight 0.1)}\\
\cmidrule(lr){3-6}\cmidrule(l){7-10}
$N$ & Solver & Med. & P95 & Cost/$O$ & Cost/$D$ & Med. & P95 & Cost/$O$ & Cost/$D$\\\midrule\endhead
\bottomrule\endfoot""")
    solvers = {"pd_split_cert":"PD","pd_split_scalar":"Scalar","marginal_greedy":"Greedy",
               "reduced_br":r"B\&R","reduced_milp":"MILP","raw_cbc_primary":"CBC-1","raw_cbc_lex":"CBC-2"}
    with (data_dir / "solver_benchmark.csv").open() as f:
        solver = {(int(r["scale"]),r["objective"],r["solver"]):r for r in csv.DictReader(f)}
    assert len(solver)==98
    for scale in (4,8,16,32,64,128,200):
        if scale>4:
            lines.append(r"\midrule")
        for i, (key,name) in enumerate(solvers.items()):
            vals = [str(scale) if not i else "",name]
            for objective in ("lex","0.1"):
                r = solver[scale,objective,key]
                assert int(r["n_time"])==25 and int(r["n_ratio"])==int(r["n_dual_ratio"])==25-(scale==128)
                vals.extend(f"{float(r[k])/1000:.3f}" for k in ("median_us","p95_us"))
                vals.extend(f"{float(r[k]):.6f}" for k in ("obj_over_opt","obj_over_dual_lb"))
            lines.append(" & ".join(vals)+(r"\\*" if i+1<len(solvers) else r"\\"))
    lines.append(r"""\end{longtable}}

\subsection*{S7.2 Elapsed decisions}
Studies~4B and 4C use warehouse and random acyclic instances with 64, 128 or 200 robots, background delays, one trigger and a search width of 12. All 240 and 540 runs, respectively, serviced exactly one trigger. Study~4B times 20 missions at each size. Figure~7\textbf{b} of the main text measures computation across all decisions in a mission. Study~4C uses ten missions per size at three conversion rates. Each policy generates its own history and incurs its own elapsed time. The sampled rate converts planning seconds to extra mission time before activation. It does not change the communication delay.

Table~\ref{tab:s_deadline} puts runs with and without a renewed certificate side by side. Each denominator counts the edits that the policy designates for protection at dispatch. Every such edit was installed. There were 113 checks of core minima at zero rate and 241 at positive rates. A minimum can be checked more than once. On a trimmed transaction the detailed log's \texttt{selected\_edits} describes the proposal before trimming, while \texttt{edited} and \texttt{selected\_core} describe the retained proposal. Rechecking removed 20 core edits and led to five abstentions. No transaction that it submitted failed outright.

{\tablebodyfont\setlength{\tabcolsep}{2.6pt}\renewcommand{\arraystretch}{1.09}
\begin{longtable}{@{\extracolsep{\fill}}rrlrrrrrrr@{}}
\caption{Two-sided policies under a moving activation time. Each row uses ten missions. Core counts are installed over designated. Trim and skip count edits removed and transactions forgone}\label{tab:s_deadline}\\
\toprule & & &\multicolumn{2}{c}{Original} &\multicolumn{5}{c}{Rechecked}\\
\cmidrule(lr){4-5}\cmidrule(l){6-10}
$N$ & $\gamma_{\mathrm{rt}}$ & Policy & Core & $C_{\max}$ & Tests & Trim & Skip & Core & $C_{\max}$\\\midrule\endfirsthead
\caption[]{Moving activation time (continued)}\\
\toprule & & &\multicolumn{2}{c}{Original} &\multicolumn{5}{c}{Rechecked}\\
\cmidrule(lr){4-5}\cmidrule(l){6-10}
$N$ & $\gamma_{\mathrm{rt}}$ & Policy & Core & $C_{\max}$ & Tests & Trim & Skip & Core & $C_{\max}$\\\midrule\endhead
\bottomrule\endfoot""")
    with (data_dir / "physical_deadline.csv").open() as f:
        deadline = {(int(r["scale"]),float(r["stratum"].split("=")[-1]),r["method"]):r for r in csv.DictReader(f)}
    assert len(deadline)==54
    for n in (64,128,200):
        if n>64:
            lines.append(r"\midrule")
        for rate in (0,.5,1):
            for label in ("Safe","Layered"):
                key="fapr_2s_"+label.lower()
                row=[str(n) if not rate and label=="Safe" else "",str(rate) if label=="Safe" else "",label]
                for suffix in ("","_recert"):
                    r=deadline[n,rate,key+suffix]
                    assert int(r["n"])==10 and r["core_accepted_sum"]==r["core_sum"]
                    if suffix:
                        row += [str(int(float(r["recert_"+v+"_sum"]))) for v in ("rechecks","trimmed","abstained")]
                    row += [f"{int(float(r['core_accepted_sum']))}/{int(float(r['core_sum']))}",f"{float(r['makespan_mean']):.2f}"]
                lines.append(" & ".join(row)+(r"\\" if rate==1 and label=="Layered" else r"\\*"))
    lines.append(r"""\end{longtable}}

The file \texttt{physical\_deadline.csv} adds 18 cells for safe repair with baseline bounds, with and without pinning. The last elapsed-time sample fixes the planned activation, including one message delay. A physical implementation must allow for any additional lag.

\emph{Fixed-time replay.} For the two 2S policies, \texttt{clock\_receipts.json} gives the proposals at cutoff and the terminal records of the ten pruned transactions. The \texttt{--replay} option of \texttt{check\_clock.py} uses the terminal planning time as a fixed input. The individual readings from earlier passes were not recorded. It reconstructs the initial lease, removes invalid groups, covers any newly exposed minima and compares each replay with the execution digest. Of the five proposals that survived pruning, three retained a resource outside the reduced domain. Robot 121 remained reserved on random network 128--4001 at rate 1 and station 10 on warehouse 200--4007 at rates 0.5 and 1.

For layered repair at $N=200$ and rate 1, the two pruned pairs contributed $-32.85$ units to the sum of makespan differences and the other eight contributed $+174.19$. Replaying the pre-pruning proposal and lease at the rechecked activation time left makespan unchanged in four of the five surviving cases and raised it by 24.64 units in warehouse 200--4007 at rate 0.5 (conditioned on survival).""")

    # Heterogeneous pricing and case reconstruction
    lines.append(r"\section*{S8. Sensitivity to heterogeneous prices}")
    lines.append(r"\addcontentsline{toc}{section}{S8. Sensitivity to heterogeneous prices}")
    with (_HERE/"radius_crossings.csv").open() as f:
        crossing = list(csv.DictReader(f))
    assert len(crossing)==31
    assert sum(Fraction(z["inner_error"]) for z in crossing)==Fraction(1777,280)
    assert sum(Fraction(z["double_error"]) for z in crossing)==Fraction(8399,2100)
    lines.append(r"""Table~\ref{tab:s_radius} gives every case in which the recorded outsider reaches a zero price before its crossing. Pair I compares the changed and static rows. Pair II uses the changed rows in the precedence window and all rows in that window. Pair III compares minimal changed rows with their union with the window. For each row, $e$ is the exact radius and $e_{\mathrm{mm}}$ restricts both families in the signed formula to minimal sets. The value $e_{\mathrm{am}}$ restricts only the inner (strong) family. Errors are $e-e_{\mathrm{mm}}$ and $e-e_{\mathrm{am}}$. The sum of the 14 positive errors in the first column is $8399/2100$. The 17 in the second sum to $1777/280$.

The 168 design records comprise 120 generated proposals and 48 archived proposals, with 144 distinct instance digests and 167 distinct instance--proposal pairs. A common test settled 861 positive premiums, 45 optimal ties with an outsider and six equal families. The two radius calculations were run on the remaining 96 comparisons. The search across the 31 crossing cases, spanning 21 instance identifiers, covered 658,906 outsider leases. For the boundary tests we scale prices to integers by the least common multiple of their denominators. We compare piecewise linear roots with the signed ratios obtained by completing strong sets in order of increasing price (Section~S2.4).

The 120 auxiliary checks vary prices on a separate three-resource instance. For a specified outsider we minimize the radius of a price box containing nonnegative prices at which this outsider costs no more than any strong lease. A rational simplex solver evaluates the dual of this program independently of the crossing formula.

{\small\setlength{\tabcolsep}{2.6pt}\renewcommand{\arraystretch}{0.99}
\begin{longtable}{@{}lcrrrrr@{}}
\caption{All 31 crossings at role-dependent prices. The identifiers omit the common mission prefix. The script \texttt{check\_radius.py} reconstructs the comparisons}\label{tab:s_radius}\\
\toprule Mission & Pair & $e$ & $e_{\mathrm{mm}}$ & $e_{\mathrm{am}}$ & Error (mm) & Error (am)\\\midrule\endfirsthead
\caption[]{Crossings at role-dependent prices (continued)}\\
\toprule Mission & Pair & $e$ & $e_{\mathrm{mm}}$ & $e_{\mathrm{am}}$ & Error (mm) & Error (am)\\\midrule\endhead
\bottomrule\endfoot""")
    for r in sorted(crossing,key=lambda x: (-Fraction(x["inner_error"]),x["mission"],x["weak"])):
        pair = {"direct":"I","causal_direct":"II","prec_direct":"III"}[r["weak"]]
        name = esc(r["mission"].replace("generated-", "").replace("original-sequential-","orig-"))
        vals = [r[k] for k in ("exact","double_min","inner_min","double_error","inner_error")]
        lines.append(" & ".join([name,pair]+["$"+v+"$" for v in vals])+r" \\")
    lines.append(r"\end{longtable}}")

    trace = json.loads((data_dir / "study6_forensic_case.json").read_text())
    row = trace["complete_episode"]["transactions"][trace["epoch_index"]]
    assert row["selected_core"] == [20, 42, 75, 84, 86] and row["actual_rejected"] == [13]
    assert set(map(int, row["selected_edits"])) - set(row["selected_core"]) == {13, 31, 57, 61}
    log = row["forensic"]
    alt = log["old_edge_counterfactuals"][0]["receipt"]
    assert alt["initial_changed_started"]==[13,94] and alt["RT_hold_all"]==143 and not alt["committed"]
    assert row["integral"]==103 and row["effective_activation"]==69 and log["chosen_locks"]==["r7"]
    lines.append(r"""\section*{S9. A warehouse transaction under two validation rules}
\addcontentsline{toc}{section}{S9. A warehouse transaction under two validation rules}
We selected the example retrospectively from 297 transactions of 2S-Layered in B. We counted three features per transaction. The first was a partial commit installing a nonempty core in full. The second was a candidate containing a task known to have started. The third was a certified unreported start together with a new order inferred from a tighter start ceiling. We counted such an order as feedback only if neither ancestry nor the original anchors already implied it.

Of the 297 transactions, 153 showed none of the features, 128 showed one, 15 showed two, and one showed all three. The last was the first revision in the 16-robot warehouse mission with seed 6008. It serves to illustrate the inferences. The outcome frequencies in the article use the entire sample.

\subsection*{S9.1 Public evidence}
At time 66 the report from robot 0 includes completed tasks 0, 6, 48 and 54. The tasks in Table~\ref{tab:s_case} illustrate three ways to interpret omissions. An unreported task can be known to have started (94), known to be pending at activation (20), or unresolved (13). The online space--time calculation uses reported start anchors. The two-sided calculation also tests the opposite order for incompatibility and infers starts from resource availability. We derive these bounds before consulting the hidden execution record.

\begin{table}[htbp]
\centering\small
\caption{Timing evidence at activation $a=69$. Bounds are in mission units. An infinite ceiling denotes a start that the calculation could not establish}\label{tab:s_case}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}rrrrrl@{}}
\toprule Task & Station & Online ST floor & 2S floor & 2S ceiling & Role\\\midrule""")
    for task,role in ((94,"Inferred start"),(2,"Order feedback"),(6,"Reported visit"),(20,"Protected"),(13,"Optional")):
        upper=log["start_upper"].get(str(task))
        cap = ("%g"%upper) if upper is not None else r"$\infty$"
        lines.append(f"{task} & {log['public']['tasks'][task]['station']} & {log['lower_bounds_st'][task]:g} & "
                     f"{log['lower_bounds_2s'][task]:.2f} & {cap} & {role} "+r"\\")
    lines.append(r"""\bottomrule\end{tabular*}\end{table}

The first scan assigns disjoint resources to 0, 1 and 4. Each earlier root competing with 94 then lacks a resource. Task 0 holds station 3 for at least 7 units, delaying 2, 55 and 71. Task 1 holds station 1 for at least 8, delaying 52. Task 4 holds robots 12, 3 and 9 for at least 11, delaying 26, 38 and 78, respectively. The remaining rival, 97, follows 94. Task~94 therefore starts at station 2 at time zero, implying $s_2\ge10+\sqrt{52}$.

For task~20, that visit implies only $10+5=15$. Precedence gives $\max(7,11)+4+10+12=37$. Online ST uses three reported visits. Task~0 holds station~3 until 7, so 2 and 8 cannot finish before 14 and 18. Task~48 holds station~1 from 18 to 26, pushing the finish of 11 to at least 36. Task~54 holds station~2 from 29 to 42, so 12 cannot finish before $42+12=54$. Online ST stops at 54 because $56>54$. The full pair test rules out 20 before 6 since $54+7+5>56$. Travel after 6 then gives $s_{20}\ge71$.

Task~13 finished at 43. When only the durations of 3, 4 and 10 change from $(14,11,11)$ to $(16,22,8)$, task~13 is still waiting after dispatch at 69. The first trigger (task~6 at 66), announcement and all four reported visits are identical. This second history establishes ambiguity and has no sampling weight.

Ordinary pinning fitted the reported visits but omitted task~94 from the prefix and placed task~2 at 15, below $10+\sqrt{52}$. Fitting $Z_{\mathrm{trig}}$ included task~94 at zero and placed task~2 at its floor. Agreement with all selected anchors tests the forecast only. The admission tests use the bounds themselves.

\subsection*{S9.2 The choice of a reservation}
Ten of the 24 raw proposals include 94. Removing it from one ten-edit proposal uniquely produces the selected teams and priorities. Of the nine edits, four are optional. Robot~7 covers all four protected minima (20, 42, 75 and 84). The fifth protected task, 86, follows 84.

Among the $2^{13}=8{,}192$ subsets of the nine edits' old resources, 6,016 cover all four minima as required online. Only 20 and 84 have floors at or below 82. Covering these two admits 7,168 leases including three singletons (robot 1, robot 7 or station 4). The minimum cost is one under either rule at unit prices.

Although the online policies chose different proposals, the full one-sided pair test certifies all five protected edits of the fixed 2S proposal. For 20, 42, 75, 84 and 86 it gives floors of about 71, 111.21, 87.42, 78 and 89.20 from visits, travel and precedence alone. The script \texttt{check\_first\_decisions.py} checks both histories and this comparison.

Allowing 94 through the filter, with the same 24 proposals, bounds, forecast and scoring rule, selects eight edits with lease $\{r_7\}$. The executor rejects 13 and 94, installs six and reserves 115 resource-time units. The recorded policy installed eight at a cost of 103. The script \texttt{check\_decision\_examples.py} reproduces this first-decision comparison and the calculations in Section~S5.2.

\emph{Price of preserving the trace.} On the recorded service tape the full freeze permits just one new start in $(69,82]$, task 27 at 76. In five separate copies exempt tasks 63, 71, 56, 23 and 78, respectively. They start at 71, 71, 72, 74 and 78. In the same order their old resource sets intersect $U_B$ in
\[
 \{r_{13}\},\quad \{r_1,r_{12}\},\quad \{S_0\},\quad
 \{r_4,r_{15},S_4\},\quad \{r_{14},S_2\}.
\]
These disjoint rows force at least five resources by Theorem~1. For example, 63 and 71 can each use station~3 at 71 in its own copy. Station~3 is outside the lease domain. One compatible execution suffices for this lower bound.

For the installation upper bound we use only public information. Even rounding travel down to whole units and using nominal service floors, the pair test against reported visits gives 71, 110, 80 and 71 for tasks 20, 42, 75 and 84, respectively. All exceed 69. Hence one reservation on $r_7$ works in every compatible execution. The unit-price premium is at least four. The script \texttt{check\_lease\_costs.py} checks the prefixes with squared distances and excludes earlier arrivals between consecutive integer times.

\subsection*{S9.3 Execution record and validation}
The simulator records service on tasks 94 and 13 in $[0,10)$ and $[26,43)$, respectively. No task starts in $(66,69]$. Table~\ref{tab:s_tx} compares two acceptance rules for the same nine edits. The last column gives a separate six-edit proposal replayed with all old resources frozen.

\begin{table}[htbp]\small\centering
\caption{Validation at 82. The first two columns use the same nine edits and lease. The third concerns a different proposal. Costs count resource-time}\label{tab:s_tx}
\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lccc@{}}
\toprule & \multicolumn{2}{c}{Nine edits} & Six edits\\
\cmidrule(lr){2-3}\cmidrule(l){4-4}
Acceptance & By task & Atomic & Atomic\\\midrule
Task IDs & \multicolumn{2}{c}{13, 20, 31, 42, 57, 61, 75, 84, 86} & 13, 31, 42, 61, 86, 94\\
Already started & 13 & 13 & 13, 94\\
Leased resources & $r_7$ & $r_7$ & All 11\\
Cost through validation & 13 & 13 & 143\\
Handoff cost & 90 & 0 & 0\\
Installed edits & 8 of 9 & 0 of 9 & 0 of 6\\
\bottomrule\end{tabular*}\end{table}

Only task 13 had started among the nine. Atomic acceptance lost all nine changes. Separate acceptance saved eight and reserved 15 resources for six more time units. The six-edit replay received a negative acknowledgment at 85. Its different lease precludes isolating grouping. The file \texttt{study6\_forensic\_case.json} records the public evidence, episode and alternative request. The script \texttt{replay\_repair.py} rebuilds the episode from its seed and verifies all four digests.

\subsection*{S9.4 Construction of the figures}
The figures use Python and TikZ for reproducible data processing and vector drawing. Figure~1\textbf{a} combines archived Blender 5.2.2 LTS renders with a scaled vector construction. Figure~1\textbf{a} preserves distances and reverses the vertical axis. The dashed arc bounds travel from $S_2$ by time~69. The report in Fig.~1\textbf{b} was available at 66, whereas the service interval for task~13 in Fig.~1\textbf{c} comes from the retrospective log. Figures~2 and~4\textbf{a} use constructed examples. Figure~3 uses the warehouse instance. Figures~4\textbf{b}, 5--7 and Fig.~\ref{fig:penalty} use the archived results and the replays described above.""")

    out_tex.parent.mkdir(parents=True, exist_ok=True)
    out_tex.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Generated", out_tex, "bytes=", out_tex.stat().st_size)
    return out_tex



if __name__ == "__main__":
    build_esm_tables()
