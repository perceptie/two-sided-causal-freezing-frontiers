# Which edits can still be installed? Two-sided freezing frontiers for multi-robot rescheduling

[Zixi Wang](https://orcid.org/0009-0005-0050-1598) and [Weimin Wu](https://orcid.org/0000-0002-1958-1920) · Zhejiang University

A carrier finishes a job at time 66. Its dispatcher would like to move two assignments. One was completed at 43 without a report. The other cannot start before 71. A request arriving at 69 is too late for the first and in time for the second. The distinction is the starting point for this study of rescheduling while a fleet continues working.

[Read Online Resource 1](supplementary/Online_Resource_1_ESM.pdf) for proofs, counterexamples and extended results. The simulated warehouse transaction is in [the event record](data/study6_forensic_case.json). The [dispatch diagram](figures/fig1_dispatch.pdf) and [two timing arguments](figures/fig2_inference.pdf) show how the public record differs from the realized events.

## Check the distribution

Run the verifier from a clean checkout before regenerating files. It needs only the Python standard library.

```sh
python3 -B verify_artifact.py
```

The verifier checks SHA-256 digests and runs 64 unit tests. It independently replays 20 stress instances, reconstructs 31 clip crossings from 21 missions, compares their exact fractions with [the crossing table](supplementary/radius_crossings.csv), and checks selected results against the supplied records. The 120 rational LP cases and four event digests are checked against saved reports. Repeating the entire simulation and measuring planning time require the separate Linux workflow below.

## Follow the evidence

| Question | Evidence | Interpretation |
|---|---|---|
| Can a smaller lease reproduce full freezing? | [Coverage](figures/fig4_evidence.pdf) · [Fixed proposals](data/fixed_candidate_hierarchy.csv) | The public bounds retained 4,300 of 4,459 valid instance–lease pairs in the small discrete model. Each tested trace-preserving rule reproduced the reference on 600 realized replays. |
| What happens to makespan? | [Paired effects](figures/fig5_effects.pdf) · [Mission records](data/mission_rows.csv) | In 100 persistent-degradation missions, layered repair installed 2,744 protected edits and 649 optional edits. The mean fell by 40.74 units relative to safe atomic repair. Eligibility and the lease objective also change. With pinning and layering fixed, changing inference alone saved 0.91 units, with a block interval spanning zero. |
| What if a rejection is expensive? | [Penalty sweep](figures/fig6_penalty.pdf) · [Calibration](data/calibration.json) | Each held-out seed is priced using the other nine seeds. A transaction contributes once if any group fails. |
| Which timing bound failed? | [Stress replay](supplementary/check_stress.py) | When both duration limits were wrong, 25 start errors and 54 finish errors overlapped on nine observations. The 79 errors refer to 10,400 scalar checks. |
| How far can prices move? | [Price thresholds](figures/fig3_price.pdf) · [All certificates](data/stability_certificates.csv) | Over the 31 crossings, restricting both families to minimal sets understated 14 radii. Restricting only the strong family understated 17. |
| What consumes planning time? | [Timing](figures/fig7_timing.pdf) · [Solver data](data/solver_benchmark.csv) · [Effective clocks](data/physical_deadline.csv) | A certificate took 2.32 ms at the median on the 200-robot lexicographic frontiers. Rollouts consumed 81.4% of the measured full-episode time for layered planning at that size. |

The dispatch model, frontier bounds, exact and approximate solvers, group validation and tests are in [code/fapr](code/fapr). The [campaign](campaign) directory contains the drivers, statistical analysis and output checks. The [data](data) directory includes 23 unchanged result tables, a redacted provenance record, a digest catalogue and a test transcript. The catalogue also covers intermediate checkpoints available from the authors. Historical provenance describes the original run. The distribution uses relative input paths and a portable launcher. The release manifest is [SHA256SUMS](SHA256SUMS).

## Rebuild individual results

```sh
python3 -I -B -S supplementary/check_stress.py
python3 -I -B -S supplementary/check_radius.py > crossings.csv
cmp crossings.csv supplementary/radius_crossings.csv
python3 -B supplementary/generate_esm_tables.py
```

The table generator writes `supplementary/esm_s3_s9_tables.tex`. Set `FAPR_OUT_TEX` for a different destination. Figures 3–7 use NumPy, Matplotlib, Pillow and Arial or a metrically compatible fallback.

```sh
python3 -B figures/scripts/plot_results.py
```

Figures 1 and 2 have editable [PowerPoint masters](figures/masters). The station view is the only rendered scene. The distribution includes its PNG. To rebuild that scene, run Blender 5.2 in background mode. For the diagrams, put the scripts directory of [CVPR-Figure](https://github.com/ChizkiyahuOhayon/CVPR-Figure/tree/8adb0d6b881ed0c8643657ccd1b2f43258d4a3d1) on `PYTHONPATH`, install PyMuPDF and make LibreOffice's `soffice` available on `PATH`.

```sh
blender -b -t 4 -P figures/scripts/station_scene.py
PYTHONPATH="$CVPR_FIGURE/scripts" python3 -B figures/scripts/diagrams.py
```

Set `CVPR_FIGURE` to the checkout directory of that dependency. Figure scripts replace the corresponding files under `figures/`. Use a working copy. Fonts, renderers and document timestamps can affect file digests.

## Run the computational campaign

Use a fresh Linux checkout without a `results/` directory. The reference environment used Python 3.12.3, NumPy 1.26.4, SciPy 1.13.1, PuLP 3.3.2 and CBC 2.10.3 with 64 single-threaded workers. The first command below selects the interpreter in the active environment. The preflight checks the input and dependencies and exercises the packaging steps. Only the last command launches the campaign.

```sh
export CAMPAIGN_PYTHON="$(command -v python3)"
bash campaign/run_campaign.sh --preflight
bash campaign/run_campaign.sh
```

The driver reads [the candidate inputs](data/source_candidates.json). It writes new results, a test log, source snapshot and manifest under `results/`. Local provenance includes machine and path information. Review it before sharing. All missions are synthetic. Observed wall-clock times depend on the host and solver build.

[MIT license](LICENSE)
