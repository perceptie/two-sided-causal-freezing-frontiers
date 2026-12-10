#!/usr/bin/env bash
set -euo pipefail
: "${CAMPAIGN_PYTHON:?set the verified Python interpreter}"
export TMPDIR="$PWD/tmp" PYTHONPATH="$PWD/campaign:$PWD/code:$PWD/../deps"
export PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
"$CAMPAIGN_PYTHON" -B campaign/execute_campaign.py
"$CAMPAIGN_PYTHON" -B -m unittest discover -s code/fapr/tests -v > results/unit_tests_verified.txt 2>&1
"$CAMPAIGN_PYTHON" -B campaign/analysis.py
"$CAMPAIGN_PYTHON" -B campaign/verify_results.py
"$CAMPAIGN_PYTHON" -B campaign/report.py
cp source_candidates.json unit_local.txt results/
tar -czf results/source_snapshot.tar.gz code campaign
"$CAMPAIGN_PYTHON" -B campaign/manifest.py results --write
