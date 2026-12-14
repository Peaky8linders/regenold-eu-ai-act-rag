#!/usr/bin/env bash
# R477: the same 40 rows, third arm: the fixed code with the clarity rule reworded to hold the ceiling
# table, the risk-categories and biometric repairs), code defaults. Git Bash.
#
#   bash run_fixed2.sh <bench-dir> <phase>      phases: answers | judge | all
#
# The service must be running on port 8145 (launch_local_service.py, code defaults, see
# ../paper_2611_04546). Rows: 40 drawn with sorted(random.Random(20261214).sample(range(110), 40)).
# Easy mode, the released runner unchanged, judge claude-sonnet-5-5 over the wrapper, one
# judgement (as in R476). Hard mode is not run (operator decision: quota).
set -euo pipefail
BENCH="$1"; PHASE="$2"
. "$BENCH/benv.sh"
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$HERE/../paper_2611_04546/sample_run_2026-11-23"
JUDGE="wrapper:claude-sonnet-5-5"
ROWS="3 4 7 8 9 10 11 13 14 15 21 23 25 27 30 37 38 39 40 43 52 57 66 70 72 73 78 82 83 86 87 88 91 92 93 95 98 99 103 105"
export REGENOLD_BENCH_API_KEY="$(cat "$BENCH/local_api_key")"
health() { curl -s -m 150 -H "X-Regenold-Api-Key: $REGENOLD_BENCH_API_KEY" "http://127.0.0.1:8145/healthz/llm"; }

answers() {
  REGENOLD_BENCH_ENDPOINT="http://127.0.0.1:8145/api/v1/regenold/eu-ai-act/ask" \
  REGENOLD_BENCH_SIDECAR="$HERE/fixed2.sidecar.jsonl" \
    "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge deferred -- \
      --method regenold_adapter:answer --specific_rows $ROWS --no_judgements 1 \
      --output "$HERE/fixed2.deferred.json" 2>&1 | grep -v "LiteLLM:WARNING"
  health | "$BPY" -I -c "import json,sys; d=json.load(sys.stdin); print('transport:', d['detail'], d['stage2_transport']['stats'])"
}
judge() {
  "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge "$JUDGE" \
    --rejudge "$HERE/fixed2.deferred.json" -- --output "$HERE/fixed2.judged.json" 2>&1 | grep -vE "LiteLLM:WARNING|^rejudged row"
}
case "$PHASE" in
  answers) answers ;;
  judge) judge ;;
  all) answers; judge ;;
  *) echo "unknown phase: $PHASE" >&2; exit 64 ;;
esac
