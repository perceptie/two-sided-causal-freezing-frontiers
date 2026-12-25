# Selective resource freezing for multi-robot rescheduling under partial observation

[Zixi Wang](https://orcid.org/0009-0005-0050-1598) and [Weimin Wu](https://orcid.org/0000-0002-1958-1920)  
The State Key Laboratory of Industrial Control Technology, Institute of Cyber-Systems and Control, Zhejiang University, Hangzhou 310027, China

A coordinator may have to reserve a robot or a station while its request to reassign work travels through a fleet. Each reservation protects some transfers and can delay unrelated work. This study asks how much to reserve when the coordinator has incomplete reports of task starts.

Two guarantees lead to different decisions. A lease can reproduce all starts and finishes that would occur under a freeze of the old resources through validation. Alternatively, it can ensure that a designated set of changes takes effect. The [warehouse example](figures/Fig1.pdf) shows the evidence available to the coordinator. A [three-task schedule](figures/Fig2.pdf) shows why an extra reservation can defeat the second guarantee, and the [timing diagram](figures/Fig3.pdf) distinguishes an inferred visit from a reported one.

[Online Resource 1](supplementary/Online_Resource_1_ESM.pdf) contains the model comparisons, proofs, counterexamples and extended results (including [Figure S1](figures/FigS1.pdf) on rejection penalties). This repository provides the simulation code, archived data, verification scripts and figure sources for the synthetic missions. The implementation and test suite are in [code/fapr](code/fapr), the experiment drivers and statistical routines in [campaign](campaign).

[![First warehouse revision: scaled station layout, start bounds and lease timeline](figures/warehouse_revision.png)](figures/Fig1.pdf)

## Verify the release

From a clean checkout, run the following command with Python 3.12. Only the standard library is required.

```sh
python3 -B verify_artifact.py
```

This checks the [file digests](SHA256SUMS), runs 64 unit tests, recomputes the auxiliary rational LPs and replays the warehouse case. It also verifies the service-bound diagnostics, the 31 price crossings, the basic primal–dual construction, the paired tests, policy totals and the complete five-task enumeration. Other checks use the archived results. Verification leaves the inputs unchanged.

### Evidence by decision

| Decision | Evidence | Reading the result |
|---|---|---|
| Require trace equality or guarantee selected transfers | [Guarantee families](supplementary/guarantees.csv) · [Trace certificates](figures/Fig5.pdf) | In an exact enumeration of 1,024 instances, 402 admitted both guarantees. Installation alone offered more choices in 207 and saved at least one resource at unit prices in 109. The denominator of 4,459 for trace coverage includes traces that end in rejection. |
| Use incomplete histories | [Epoch and ceiling comparisons](supplementary/boundary_checks.json) · [Replay](supplementary/check_boundaries.py) | The paper’s short-history calculation uses the conservative tie test at a positive origin. With ceilings it detects 53 of 554 failures, compared with 324 using full history. The archived short-history variant permits the initial tie and detects 57. The separate fixed-proposal replay removes 17 early ceilings by using a valid bound of twice nominal while preserving all 600 event sequences. |
| Rely on a quoted resource price | [Clipping](figures/Fig4.pdf) · [Certificates](data/stability_certificates.csv) · [Exact comparisons](supplementary/radius_crossings.csv) | When a price reaches zero before the threshold, restricting the signed formula to minimal sets may underestimate the radius. This happened in 14 of 31 crossings when both families were restricted and in 17 when only the strong family was restricted. |
| Admit optional transfers | [Paired effects](figures/Fig6.pdf) · [Policy totals](supplementary/policy_accounting.csv) · [Mission records](data/mission_rows.csv) | In 100 missions with persistent degradation, 2S-Layered installed 2,744 protected and 649 optional edits. Its mean makespan was 40.74 units below 2S-Safe while reserving 20.09 more resource-time units per mission. With layering and forecasting fixed, the mean change from online ST to 2S was −0.91, with a 95% seed-block interval of [−2.16, 0.03]. |
| Set a penalty for rejection | [Price sweep (Fig. S1)](figures/FigS1.pdf) · [Calibration](data/calibration.json) | Each fit holds out one seed. A transaction contributes once if any group is rejected. The policies generate different histories at different prices; at $\kappa = 100$ in regime B, safe atomic repair achieved a lower combined makespan-and-penalty cost than priced layered repair. |
| Rely on service bounds | [Diagnostic replay](supplementary/check_stress.py) | With both duration limits wrong, 25 start and 54 finish violations overlapped on nine observations. This gives 70 affected task observations and 79 failed scalar checks. |
| Renew a guarantee after planning | [Timing](figures/Fig7.pdf) · [Frontiers](data/solver_benchmark.csv) · [Activation](data/physical_deadline.csv) | At 200 robots the median certified solve took 2.32 ms under the lexicographic objective. Rollouts used 81.4% of mean planning time per mission. Both the original and rechecked policies installed every edit they designated for protection. |

### Inspect a solver certificate

[The fixed problems and certificates](supplementary/frontier_certificates.json) include the ordered mandatory rows, job supports, nominal prices, row prices and resource allocations of the shared budgets. The [independent checker](supplementary/check_frontiers.py) uses exact arithmetic for the original binary coefficients. It recomputes the optima by branching on a remaining row while remembering the charges already paid. It checks the certificates, hashes and the feasibility and costs of all 2,450 solver results. The lexicographic dual bounds the primary cost only.

```sh
python3 -I -B -S supplementary/check_frontiers.py
```

### Follow-up calculations on the archived missions

These standard-library checks verify the fixed-window lease cost comparisons (S3.2 and S9), the conservative integer audit of all 594 regime-B pinned layered decisions ([core_bounds.py](supplementary/core_bounds.py), S4.2), the rounding counterexample and common-price contrasts (S2, S4, S5, S9), the pre-validation event prefix identity across all 600 fixed-proposal cells (S3.4) and the first-decision attribution in regime B (S4.2 and S9).

```sh
python3 -I -B -S supplementary/check_lease_costs.py
python3 -I -B -S supplementary/check_layered_margins.py --workers 3 > decisions.csv
python3 -I -B -S supplementary/check_decision_examples.py
python3 -I -B -S supplementary/check_prefixes.py --workers 3
python3 -I -B -S supplementary/check_first_decisions.py > first.csv
```

### Reconstruct selected results

Run these commands independently. They write derived outputs in the current directory. Use a working copy to keep the published checksums intact.

```sh
python3 -I -B -S supplementary/compare_guarantees.py --csv enumeration.csv
cmp enumeration.csv supplementary/guarantees.csv
python3 -I -B -S supplementary/policy_accounting.py > accounting.csv
cmp accounting.csv supplementary/policy_accounting.csv
python3 -I -B -S supplementary/check_radius.py --replay > crossings.csv
cmp crossings.csv supplementary/radius_crossings.csv
python3 -I -B -S supplementary/replay_repair.py --scope selection --workers 4
python3 -I -B -S supplementary/replay_repair.py --scope policies --workers 4
python3 -I -B -S supplementary/replay_repair.py --scope prices --workers 4
python3 -I -B supplementary/replay_repair.py --scope baselines --workers 4
FAPR_OUT_TEX=tables.tex python3 -B supplementary/generate_esm_tables.py
```

The first script expects a new output path. The full price replay uses the original calculation for 1,008 certificates and a separate enumeration for the crossings. The selection replay checks all 297 transactions used to identify the [illustrative case](data/study6_forensic_case.json). The policy replay compares 2,800 mission–policy executions under 14 online policies with their archived event digests, makespans, reservations and decisions. The price and baseline scopes cover the other 4,800 and 2,600 rows respectively. The campaign used PuLP 3.3.2 with CBC 2.10.3 for the baseline replay. An alternative exact solver can select a different lease at the same objective value and thereby change the execution. The pricing and online-policy checks use only the standard library.

For a separate sensitivity check replace `--scope baselines` with `--scope ties`. This also solves the baselines by branch-and-reduce, compares the exact costs at the first choice of different resources and reports changes in events and makespan. The two backends first chose different optimal leases in 12 of the 2,600 runs. Only two event sequences changed, both under the direct rule using precedence minima.

The [clock records](supplementary/clock_receipts.json) preserve 60 selected proposals from the timing runs and the ten instances of pruning. To reconstruct the leases and check execution at the original measured times, run the following command. It checks the event digests for 180 pairs, then compares pruning and retention of the original lease and proposal at the same delay in the five transactions that continued. This holds selection and timing fixed.

```sh
python3 -I -B -S supplementary/check_clock.py --replay
```

With NumPy installed, the following command recreates the percentile intervals. It verifies all 1,088 rows of [the primary comparison file](data/primary_baseline_contrasts.csv) and the 2,841 Study 2 seed-block rows of [the larger table](data/paired_statistics.csv). These collections overlap. It also enumerates 186,624 ordered resamples within role counts as a supplementary sensitivity check for pinned layered repair in regime B. The pooled analysis used in Figure 6 allows the role counts to vary.

```sh
python3 -B supplementary/check_pairs.py --intervals
```

The [calibration controls](supplementary/calibration_controls.csv) contain a timing-free export of 800 behaviour episodes. The first command checks these episodes and the 1,084 labels and recomputes all 80 training fits. It also compares the two behaviour policies under two-sided inference and the three baseline policies with identical realised traces. The layered behaviour duplicates an evaluation policy. The boundary check loads the campaign's original audit model and requires NumPy and SciPy.

```sh
python3 -I -B supplementary/check_controls.py --intervals --replay --workers 4
python3 -I -B -S supplementary/check_stress.py --snapshots stress.csv
python3 -I -B supplementary/check_boundaries.py > boundaries.json
cmp boundaries.json supplementary/boundary_checks.json
```

The stress check writes one row for each of 60 snapshots, including the eight in which both methods encountered inconsistent evidence. Figure 5b and Table S4 distinguish the controlled replays from the original files. The short and full histories differ in both time origin and initial availability information. Guarding an underestimated duration cap against visible excesses and cycles can still miss hidden breaches. The timing comparisons and the service model for rolling repair remain separate.

## Rebuild the figures

All eight published vector figures (`Fig1.pdf`–`Fig7.pdf` and `FigS1.pdf`) are built with Python 3.12+ and TeX Live (`pdflatex`, TikZ, PGFPlots and Latin Modern) from [figures/sources](figures/sources). Figure 1a combines pre-rendered Blender 5.2.2 LTS Cycles equipment cutouts (`S1.pdf`, `S2.pdf`, `S4.pdf`, `unit.pdf`) with a scaled TikZ construction; the saved `.blend` scenes, camera/lighting JSON metadata and Blender scripts are included in [figures/sources/fig1/blender](figures/sources/fig1/blender). Rebuilding the published PDFs does not require Blender.

To verify every plotting input against `data/` and `supplementary/` (requires NumPy) and rebuild all eight PDFs into a new directory:

```sh
python3 -B figures/sources/audit_numbers.py
python3 -B figures/sources/build_figures.py --out /tmp/orij-figures
```

Pass `--skip-audit` to rebuild without NumPy, or `--fig 1 6 S1` to rebuild a subset.

## Run the computational experiment

The [data directory](data) contains 23 unchanged campaign data files, a redacted provenance record, test output and the original campaign manifest without the private provenance entry. That manifest describes the original run, including intermediate files outside this distribution. The separate repository checksum file covers this release.

Use a fresh Linux checkout without a `results/` directory. The reference environment used Python 3.12.3, NumPy 1.26.4, SciPy 1.13.1 and PuLP 3.3.2 with CBC 2.10.3. The full run uses 64 single-threaded workers. Preflight checks dependencies, the candidate inputs, the tests and the snapshot layout.

```sh
export CAMPAIGN_PYTHON="$(command -v python3)"
bash campaign/run_campaign.sh --preflight
bash campaign/run_campaign.sh
```

The driver reads [candidate inputs](data/source_candidates.json) and writes new results under `results/`. The original launch paths have been made portable. Local provenance includes machine and path information. Review it before sharing. Hardware and system load affect measured times and can affect decisions that use elapsed time.

[MIT license](LICENSE)
