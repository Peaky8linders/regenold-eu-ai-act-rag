#!/usr/bin/env bash
# R479: the merged R478 code, answered and judged live through the Claude Max wrapper. Git Bash.
#
#   bash run_sample.sh <bench-dir> <arm> <phase> [rows...]      phases: answers | judge | all
#
# Default rows, 70 in all, none of the R477 sample:
#   fresh   the 30 rows neither R477 nor R478 drew (R478's fixes were not designed on them)
#   repeat  R478's 40 held-out rows (seed 20261215), answered again in full: R478 had re-answered
#           only 13 of them and replayed the rest, so this is the first complete draw
# prev = set(random.Random(20261214).sample(range(110), 40)); held = set(random.Random(20261215)
#   .sample([i for i in range(110) if i not in prev], 40)); fresh = the rest.
# The service must be running on port 8145 (launch_local_service.py, code defaults) and NOTHING else
# may load the machine: speed is measured. Easy mode, the released runner unchanged, judge
# claude-sonnet-5-5 over the wrapper, one judgement. Hard mode is not run (operator: quota).
set -euo pipefail
BENCH="$1"; ARM="$2"; PHASE="$3"; shift 3
. "$BENCH/benv.sh"
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$HERE/../paper_2611_04546/sample_run_2026-11-23"
JUDGE="wrapper:claude-sonnet-5-5"
FRESH="0 1 17 18 20 22 26 34 35 41 42 45 47 51 53 60 62 65 67 71 76 77 79 84 85 96 97 101 102 107"
REPEAT="2 5 6 12 16 19 24 28 29 31 32 33 36 44 46 48 49 50 54 55 56 58 59 61 63 64 68 69 74 75 80 81 89 90 94 100 104 106 108 109"
ROWS="${*:-$FRESH $REPEAT}"
PORT="${PORT:-8145}"
export REGENOLD_BENCH_API_KEY="$(cat "$BENCH/local_api_key")"
health() { curl -s -m 150 -H "X-Regenold-Api-Key: $REGENOLD_BENCH_API_KEY" "http://127.0.0.1:$PORT/healthz/llm"; }

answers() {
  REGENOLD_BENCH_ENDPOINT="http://127.0.0.1:$PORT/api/v1/regenold/eu-ai-act/ask" \
  REGENOLD_BENCH_SIDECAR="$HERE/$ARM.sidecar.jsonl" \
    "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge deferred -- \
      --method regenold_adapter:answer --specific_rows $ROWS --no_judgements 1 \
      --output "$HERE/$ARM.deferred.json" 2>&1 | grep -v "LiteLLM:WARNING"
  health | "$BPY" -I -c "import json,sys; d=json.load(sys.stdin); print('transport:', d['detail'], d['stage2_transport']['stats'])"
}
judge() {
  "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge "$JUDGE" \
    --rejudge "$HERE/$ARM.deferred.json" -- --output "$HERE/$ARM.judged.json" 2>&1 | grep -vE "LiteLLM:WARNING|^rejudged row"
}
case "$PHASE" in
  answers) answers ;;
  judge) judge ;;
  all) answers; judge ;;
  *) echo "unknown phase: $PHASE" >&2; exit 64 ;;
esac
