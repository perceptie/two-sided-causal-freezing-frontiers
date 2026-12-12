#!/usr/bin/env bash
set -euo pipefail
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != --preflight ) ]]; then
    echo "Usage: CAMPAIGN_PYTHON=/path/to/python bash campaign/run_campaign.sh [--preflight]" >&2
    exit 2
fi
: "${CAMPAIGN_PYTHON:?set the verified Python interpreter}"
python=$(command -v "$CAMPAIGN_PYTHON") || { echo "Cannot find $CAMPAIGN_PYTHON" >&2; exit 1; }
[[ "$python" = /* ]] || python="$PWD/$python"
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
# CBC splits temporary file arguments on spaces, including spaces in checkout paths.
scratch=$(mktemp -d /tmp/fapr.XXXXXXXX)
trap 'rm -rf -- "$scratch"' EXIT
export TMPDIR="$scratch" TMP="$scratch" PYTHONPATH="$PWD/campaign:$PWD/code"
export PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
"$python" -B campaign/execute_campaign.py "$@"
out=results
if (( $# )); then
    out="$scratch/preview"
    mkdir "$out"
fi
cp data/source_candidates.json "$out/"
if ! "$python" -B -m unittest discover -s code/fapr/tests -v > "$out/unit_tests_verified.txt" 2>&1; then
    cat "$out/unit_tests_verified.txt" >&2
    exit 1
fi
tail -n 4 "$out/unit_tests_verified.txt"
if (( $# == 0 )); then
    "$python" -B campaign/analysis.py
    "$python" -B campaign/verify_results.py
    "$python" -B campaign/report.py
fi
# A fresh extraction must keep the same input layout as the public checkout.
COPYFILE_DISABLE=1 tar -czf "$out/source_snapshot.tar.gz" code campaign data/source_candidates.json
"$python" -B campaign/manifest.py "$out" --write
if (( $# )); then
    tar -xOf "$out/source_snapshot.tar.gz" data/source_candidates.json | cmp - "$out/source_candidates.json"
    echo "Preflight passed. No campaign jobs were run and results/ was not created."
fi
