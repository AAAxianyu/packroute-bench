#!/bin/sh
# Run from an unpacked product with the three core runtime dependencies installed.
set -eu
cd "$(dirname "$0")/.."
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=src
python -m packroute_bench doctor
python -m packroute_bench check-release .
python -m packroute_bench verify evidence
python -m unittest discover -s tests -v
out=$(mktemp -d)
python -m packroute_bench demo evidence "$out"
printf '%s\n' "$out/report.html"
