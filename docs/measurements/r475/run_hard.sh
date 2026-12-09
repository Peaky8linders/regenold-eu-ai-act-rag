#!/usr/bin/env bash
# R475 hard-mode check: the shipped default against the `shape` profile plus the trim. Git Bash.
#
#   bash run_hard.sh <bench-dir> <phase> [label]   phases: answers | judge | analyse | all
#
# Both servers must be running (launch_local_service.py, see ../paper_2611_04546):
#   arm a  port 8139  (no flags: the shipped defaults)
#   arm s  port 8143  --set REGENOLD_NEED_TARGET_PROFILE=shape --set REGENOLD_PREPARED_VERDICT_TRIM=1
# Rows: 16 drawn with random.Random(476) from the 110 released rows. Hard mode as the
# released runner defines it (--simulate_history --simulate_pushback): the 18-message
# history, the question, then the pushback; the answer to the pushback is graded.
# Judge claude-sonnet-5-5 over the wrapper, one judgement.
set -euo pipefail
BENCH="$1"; PHASE="$2"; LABEL="${3:-hard}"
. "$BENCH/benv.sh"
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$HERE/../paper_2611_04546/sample_run_2026-11-23"
JUDGE="wrapper:claude-sonnet-5-5"
ROWS="30 35 45 52 56 59 63 75 76 87 90 93 96 106 107 108"
port() { [ "$1" = a ] && echo 8139 || echo 8143; }
export REGENOLD_BENCH_API_KEY="$(cat "$BENCH/local_api_key")"
health() { curl -s -m 120 -H "X-Regenold-Api-Key: $REGENOLD_BENCH_API_KEY" "http://127.0.0.1:$(port "$1")/healthz/llm"; }

answers() {
  local arm="$1"
  REGENOLD_BENCH_ENDPOINT="http://127.0.0.1:$(port "$arm")/api/v1/regenold/eu-ai-act/ask" \
  REGENOLD_BENCH_SIDECAR="$HERE/$LABEL.$arm.sidecar.jsonl" \
    "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge deferred -- \
      --method regenold_adapter:answer --specific_rows $ROWS --no_judgements 1 \
      --simulate_history --simulate_pushback \
      --output "$HERE/$LABEL.$arm.deferred.json" 2>&1 | grep -v "LiteLLM:WARNING"
  health "$arm" | "$BPY" -I -c "import json,sys; d=json.load(sys.stdin); print('arm $arm transport:', d['detail'], d['stage2_transport']['stats'])"
}
judge() {
  "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge "$JUDGE" \
    --rejudge "$HERE/$LABEL.$1.deferred.json" -- --output "$HERE/$LABEL.$1.judged.json" 2>&1 | grep -vE "LiteLLM:WARNING|^rejudged row"
}
analyse() {
  "$BPY" -I "$HERE/analyse_ab.py" "$BREPO" "$HERE/$LABEL.a.judged.json" "$HERE/$LABEL.s.judged.json" --out "$HERE/ab_result.$LABEL.json"
}
case "$PHASE" in
  answers) answers a; answers s ;;
  judge) judge a; judge s ;;
  analyse) analyse ;;
  all) answers a; answers s; judge a; judge s; analyse ;;
  *) echo "unknown phase: $PHASE" >&2; exit 64 ;;
esac
