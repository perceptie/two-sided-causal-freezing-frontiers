# Two-Sided Causal Freezing Frontiers, Price Stability, and Layered Partial-Commit Repair for Asynchronous Multi-Robot Scheduling

Official companion code, computational data, verification suite, figure sources, and Electronic Supplementary Material for the manuscript:

> **Two-Sided Causal Freezing Frontiers, Price Stability, and Layered Partial-Commit Repair for Asynchronous Multi-Robot Scheduling**  
> **Zixi Wang** (`zixi.wang@zju.edu.cn`) and **Weimin Wu**\* (`wmwu@iipc.zju.edu.cn`)  
> *State Key Laboratory of Industrial Control Technology, Institute of Cyber-Systems and Control, College of Control Science and Engineering, Zhejiang University, Hangzhou 310027, China*

---

## Overview

In asynchronous multi-robot task execution, online plan repair runs concurrently with active workstations and mobile robots while telemetry is partial and delayed. This repository provides the complete solver implementation, discrete-event execution simulator, exact certificate verifiers, benchmark tables, and figure pipelines behind our unified framework:

1. **Exact Two-Sided Causal Closure (`code/fapr/twosided.py`, `code/fapr/spacetime.py`)**: Couples forward start/finish lower bounds with backward history-certified latest-start ceilings, mandatory unseen starts $Z(v)$, and `DOOM` impossibility screening in $O(n^2)$ incremental passes.
2. **Combinatorial Primal--Dual Hitting-Set Approximation (`code/fapr/pd_split.py`)**: Runs in fixed-rank linear time with exact rational $(\theta, \mu)$ dual certificates (`code/fapr/tests/rational_lp.py`), achieving a $28.96\times$ median speedup over two-stage CBC at $N=200$ with worst-case cell-mean optimality ratio $1.000978$.
3. **Layered Partial-Commit Repair & $Z$-Aware Pinned Rollouts (`code/fapr/partial_commit.py`, `code/fapr/pinned_rollout.py`)**: Separates disruption-critical core edits from optional edits under a two-stage validation protocol, reducing Regime B mean makespan by **$-87.85$** time units ($10/10$ seed blocks, exact $p = 1/512$, Holm-6 $p = 0.01172$) and recovering **$91.96\%$** of the full-information oracle gap with zero aborts across 100 missions.
4. **Exact Clipped Stability Radii under Heterogeneous Pricing (`code/fapr/stability_radius.py`)**: Exact full-family evaluation across all 1,008 benchmark frontiers (504 unit-price + 504 heterogeneous-price) and 120 standalone rational LP clipping instances, capturing all 14/31 heterogeneous clip-crossing frontiers where naive doubly-minimal formulas strictly underestimate the exact radius.

---

## One-Command Artifact Verification (Standard Library Only)

No external packages are required to verify integrity, run all 64 unit tests, and cross-check every published headline metric across Gate 0 and Studies 1--6:

```bash
python3 -B verify_artifact.py
```

Expected output (~8 seconds on a standard laptop):
- Verifies every file hash listed in `SHA256SUMS`.
- Executes all **64/64** unit tests (`code/fapr/tests/test_fapr.py` and `code/fapr/tests/test_twosided_and_layered.py`).
- Cross-checks Gate 0 (126,000 task checks, 0 violations / 0 false positives), Study 1 (600/600 & 360/360 exact trace matches), Study 2 (`-87.846`, `91.96%` oracle gap recovery, exact Wilcoxon $p = 1/512$, Holm-6 $p = 0.01171875$), Study 3 duration-support stress checks, Study 4A worst-case `OBJ/OPT = 1.000978`, Study 4C effective-clock re-certification (`354` rechecks, `20` trims, `5` abstentions, `571/571` core edits installed), Study 5 (`1,008/1,008` exact radii, `31` heterogeneous clip-crossings, `14` doubly-minimal failures, `120/120` rational LP trials), and Study 6 SHA-256 replay receipts.

---

## Repository Structure

```text
.
├── LICENSE                          # MIT License
├── README.md                        # Repository guide & verification instructions
├── SHA256SUMS                       # SHA-256 integrity manifest for all tracked files
├── verify_artifact.py               # Standalone stdlib-only verifier (hashes + 64 tests + metrics)
├── code/
│   └── fapr/                        # Core solver, simulator, two-sided closure, PD-Split, partial commit, tests
├── campaign/                        # Reproducible end-to-end computational campaign scripts
│   ├── execute_campaign.py          # Gate 0 and Studies 1--6 driver
│   ├── analysis.py                  # Exact Wilcoxon DP, 10,000-resample bootstrap CIs, Holm corrections
│   ├── verify_results.py            # Automated post-campaign verifier
│   ├── report.py                    # Markdown campaign summary generator
│   └── run_campaign.sh              # Shell entrypoint for full campaign reproduction
├── data/                            # 23 curated machine-readable CSV/JSON tables & provenance
│   ├── mission_rows.csv             # Mission-level results across all cohorts
│   ├── study_summary.csv            # Aggregated metrics across Studies 1--6
│   ├── primary_baseline_contrasts.csv  # 1,088 exact paired baseline contrasts
│   ├── paired_statistics.csv        # 13,548 complete paired contrasts
│   ├── oracle_gap_recovery.csv      # Oracle gap recovery across all policies
│   ├── fixed_candidate_hierarchy.csv   # 600-cell and original 360-cell cross-latency grids
│   ├── solver_benchmark.csv         # Seven-mode solver scaling (N = 4..200, LEX & alpha = 0.1)
│   ├── large_scale_breakdown.csv    # End-to-end wall-clock planning breakdown
│   ├── physical_deadline.csv        # 54-cell real-time effective-clock audit
│   ├── stability_certificates.csv   # 1,008 exact rational stability radius certificates
│   ├── rational_lp_120.json         # 120 standalone rational LP clipping checks
│   ├── calibration.json             # 80 out-of-sample 10-fold LOSO calibration fits
│   ├── calibration_samples.json     # 1,084 raw calibration samples
│   ├── study6_forensic_case.json    # Complete Study 6 replay with verified SHA-256 receipts
│   ├── provenance.json              # Redacted software/hardware provenance & source digests
│   ├── unit_tests_verified.txt      # Verified 64/64 unit test execution log
│   └── campaign_manifest_sha256.json   # Full 1,440-entry campaign integrity manifest
├── figures/
│   ├── fig1_scene_protocol.pdf      # Figure 1 (Blender 3D warehouse scene + protocol clock)
│   ├── fig2_architecture.pdf        # Figure 2 (Coupled two-sided architecture)
│   ├── fig3_semantics_coverage.{pdf,svg}
│   ├── fig4_policy_factorial.{pdf,svg}
│   ├── fig5_ev_mismatch.{pdf,svg}
│   ├── fig6_scaling_deadline.{pdf,svg}
│   ├── fig7_radius_replay.{pdf,svg}
│   ├── masters/                     # 3D render .png and native editable .pptx masters (regenerated via scripts/)
│   └── scripts/                     # Blender, PPTX, and Matplotlib figure generation scripts
└── supplementary/
    ├── Online_Resource_1_ESM.pdf    # Electronic Supplementary Material (Sections S1--S9, 22 pages)
    └── generate_esm_tables.py       # Regenerates ESM LaTeX tables (Sections S3--S9) from data/
```

---

## Regenerating Figures, ESM Tables, and Full Campaign

### Quantitative Figures (Figures 3--7)
Requires `matplotlib`, `numpy`, and `Pillow`:
```bash
FAPR_DATA_DIR=data FAPR_FIG_DIR=figures python3 figures/scripts/generate_figures.py
```

### Schematic & 3D Figures (Figures 1--2)
- Render the 3D warehouse scene (`figures/masters/fig1a_warehouse_3d.png` and `.blend`) with Blender:
  ```bash
  blender --background --python figures/scripts/render_fig1_blender.py
  ```
- Rebuild the native editable PPTX masters (`python-pptx`, `Pillow`, and LibreOffice for PDF export):
  ```bash
  FAPR_FIG_DIR=figures python3 figures/scripts/build_fig1_pptx.py
  FAPR_FIG_DIR=figures python3 figures/scripts/build_fig2_pptx.py
  ```

### Supplementary Material Tables (Sections S3--S9)
Runs with Python 3 standard library only:
```bash
FAPR_DATA_DIR=data FAPR_OUT_TEX=tmp/esm_s3_s9_tables.tex python3 supplementary/generate_esm_tables.py
```

### Full Computational Campaign Reproduction
Requires Python 3.12+, `numpy`, `scipy`, and `pulp` (with CBC 2.10.3+):
```bash
CAMPAIGN_PYTHON=$(which python3) bash campaign/run_campaign.sh
```

---

## Statements

- **License:** Released under the [MIT License](LICENSE).
- **Use of AI-Assisted Tools:** During preparation of this work, the authors used AI-assisted tools (Codex and Antigravity) to assist with software implementation, code debugging, and workflow/drafting support. All code, mathematical proofs, computational results, and text were reviewed, verified, and edited by the authors.
- **Citation:**
  ```bibtex
  @article{WangWu2026TwoSidedFrontiers,
    author  = {Wang, Zixi and Wu, Weimin},
    title   = {Two-Sided Causal Freezing Frontiers, Price Stability, and Layered Partial-Commit Repair for Asynchronous Multi-Robot Scheduling},
    journal = {Operational Research},
    year    = {2026},
    note    = {Submitted manuscript; code and data available at https://github.com/perceptie/two-sided-causal-freezing-frontiers}
  }
  ```
