#!/usr/bin/env bash
# Judge every live_pairs/*.deferred.json with the released runner's own evaluate_row. Git Bash.
#   bash run_judge.sh <bench-dir>      judge claude-sonnet-5-5 over the wrapper, one judgement
set -euo pipefail
. "$1/benv.sh"
HERE="$(cd "$(dirname "$0")" && pwd)"
for f in "$HERE"/live_pairs/*.deferred.json; do
  "$BPY" -I "$HERE/../paper_2611_04546/sample_run_2026-11-23/run_released_runner.py" --benchmark "$BREPO" \
    --judge wrapper:claude-sonnet-5-5 --rejudge "$f" -- --output "${f%.deferred.json}.judged.json" 2>&1 \
    | grep -vE "LiteLLM:WARNING|^rejudged row"
done
