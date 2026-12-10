#!/usr/bin/env bash
# R476 paired check: the behaviour production served before R476 against the new code
# defaults. Git Bash.
#
#   bash run_default_ab.sh <bench-dir> <phase>      phases: answers | judge | analyse | all
#
# Both servers must be running (launch_local_service.py, see ../paper_2611_04546):
#   arm old  port 8146  --set REGENOLD_NEED_TARGET_PROFILE=r423 --set REGENOLD_PREPARED_COMPACT=0
#                       --set REGENOLD_STAGE2_SALVAGE_GROUNDED=0
#   arm new  port 8145  (no flags: the code defaults)
# Rows: 16 drawn with random.Random(477) from the 110 released rows. Easy mode, the
# released runner unchanged, judge claude-sonnet-5-5 over the wrapper, one judgement.
set -euo pipefail
BENCH="$1"; PHASE="$2"
. "$BENCH/benv.sh"
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$HERE/../paper_2611_04546/sample_run_2026-11-23"
ANALYSE="$HERE/../r475/analyse_ab.py"
JUDGE="wrapper:claude-sonnet-5-5"
ROWS="3 6 21 22 23 38 49 53 56 71 73 74 78 80 84 90"
port() { [ "$1" = old ] && echo 8146 || echo 8145; }
export REGENOLD_BENCH_API_KEY="$(cat "$BENCH/local_api_key")"
health() { curl -s -m 150 -H "X-Regenold-Api-Key: $REGENOLD_BENCH_API_KEY" "http://127.0.0.1:$(port "$1")/healthz/llm"; }

answers() {
  local arm="$1"
  REGENOLD_BENCH_ENDPOINT="http://127.0.0.1:$(port "$arm")/api/v1/regenold/eu-ai-act/ask" \
  REGENOLD_BENCH_SIDECAR="$HERE/default.$arm.sidecar.jsonl" \
    "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge deferred -- \
      --method regenold_adapter:answer --specific_rows $ROWS --no_judgements 1 \
      --output "$HERE/default.$arm.deferred.json" 2>&1 | grep -v "LiteLLM:WARNING"
  health "$arm" | "$BPY" -I -c "import json,sys; d=json.load(sys.stdin); print('arm $arm transport:', d['detail'], d['stage2_transport']['stats'])"
}
judge() {
  "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge "$JUDGE" \
    --rejudge "$HERE/default.$1.deferred.json" -- --output "$HERE/default.$1.judged.json" 2>&1 | grep -vE "LiteLLM:WARNING|^rejudged row"
}
analyse() {
  "$BPY" -I "$ANALYSE" "$BREPO" "$HERE/default.old.judged.json" "$HERE/default.new.judged.json" --out "$HERE/ab_result.default.json"
}
case "$PHASE" in
  answers) answers old; answers new ;;
  judge) judge old; judge new ;;
  analyse) analyse ;;
  all) answers old; answers new; judge old; judge new; analyse ;;
  *) echo "unknown phase: $PHASE" >&2; exit 64 ;;
esac
