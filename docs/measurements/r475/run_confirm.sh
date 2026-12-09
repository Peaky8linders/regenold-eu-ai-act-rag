#!/usr/bin/env bash
# R475 held-out check of the `shape` profile against the `released` profile. Git Bash.
#
#   bash run_confirm.sh <bench-dir> <phase> [label]   phases: answers | judge | analyse | all
#
# label (default "confirm") names the output files. "confirm" is the first run; "confirm2"
# repeats it on the same rows after the list allowance went from 12 to 30 words and two
# prepared answers were repaired.
#
# Both servers must be running (launch_local_service.py, see ../paper_2611_04546):
#   arm b  port 8140  --set REGENOLD_NEED_TARGET_PROFILE=released
#   arm s  port 8143  --set REGENOLD_NEED_TARGET_PROFILE=shape --set REGENOLD_PREPARED_VERDICT_TRIM=1
# Rows: 24 drawn with random.Random(475) from the 60 released rows that were NOT used to
# derive the targets (the 50 rows of the screen, easy and sample sets). Easy mode, the
# released runner unchanged, judge claude-sonnet-5-5 over the wrapper, one judgement.
set -euo pipefail
BENCH="$1"; PHASE="$2"; LABEL="${3:-confirm}"
. "$BENCH/benv.sh"
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$HERE/../paper_2611_04546/sample_run_2026-11-23"
JUDGE="wrapper:claude-sonnet-5-5"
ROWS="0 9 12 13 14 18 25 34 37 39 41 51 52 62 69 74 81 87 89 91 95 98 103 108"
port() { [ "$1" = b ] && echo 8140 || echo 8143; }
export REGENOLD_BENCH_API_KEY="$(cat "$BENCH/local_api_key")"
health() { curl -s -m 120 -H "X-Regenold-Api-Key: $REGENOLD_BENCH_API_KEY" "http://127.0.0.1:$(port "$1")/healthz/llm"; }

answers() {
  local arm="$1"
  REGENOLD_BENCH_ENDPOINT="http://127.0.0.1:$(port "$arm")/api/v1/regenold/eu-ai-act/ask" \
  REGENOLD_BENCH_SIDECAR="$HERE/$LABEL.$arm.sidecar.jsonl" \
    "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge deferred -- \
      --method regenold_adapter:answer --specific_rows $ROWS --no_judgements 1 \
      --output "$HERE/$LABEL.$arm.deferred.json" 2>&1 | grep -v "LiteLLM:WARNING"
  health "$arm" | "$BPY" -I -c "import json,sys; d=json.load(sys.stdin); print('arm $arm transport:', d['detail'], d['stage2_transport']['stats'])"
}
judge() {
  "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge "$JUDGE" \
    --rejudge "$HERE/$LABEL.$1.deferred.json" -- --output "$HERE/$LABEL.$1.judged.json" 2>&1 | grep -vE "LiteLLM:WARNING|^rejudged row"
}
analyse() {
  "$BPY" -I "$HERE/analyse_ab.py" "$BREPO" "$HERE/$LABEL.b.judged.json" "$HERE/$LABEL.s.judged.json" --out "$HERE/ab_result.$LABEL.json"
}
case "$PHASE" in
  answers) answers b; answers s ;;
  judge) judge b; judge s ;;
  analyse) analyse ;;
  all) answers b; answers s; judge b; judge s; analyse ;;
  *) echo "unknown phase: $PHASE" >&2; exit 64 ;;
esac
