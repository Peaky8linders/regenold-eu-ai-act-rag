#!/usr/bin/env bash
# R475 paired A/B, one phase per call (see PROTOCOL.md). Git Bash.
#
#   bash run_ab.sh <bench-dir> <phase>
#
# <bench-dir> is the directory built by ../paper_2611_04546/setup_bench_env.sh.
# Before any phase, both arm servers must be running:
#   arm A  port 8139  launch_local_service.py --port 8139 --api-key-file <bench-dir>/local_api_key
#   arm B  port 8140  launch_local_service.py --port 8140 --api-key-file <bench-dir>/local_api_key --set REGENOLD_NEED_TARGET_PROFILE=released
# Phases, in order, one wrapper job at a time:
#   check | screen | answers-easy | answers-hard | judge-easy | judge-hard | analyse
set -euo pipefail
BENCH="$1"; PHASE="$2"
. "$BENCH/benv.sh"
HERE="$(cd "$(dirname "$0")" && pwd)"
TOOLS="$HERE/../paper_2611_04546/sample_run_2026-11-23"
JUDGE="wrapper:claude-sonnet-5-5"
SCREEN="4 15 21 40 46 65 68 78 86 107"
EASY="1 3 7 8 10 11 16 19 22 24 26 27 29 33 42 43 47 50 54 56 57 61 66 67 70 72 73 75 76 79 80 82 83 92 93 94 96 97 99 102"
HARD="7 8 26 29 33 47 50 56 57 66 67 73 75 76 79 80 82 83 96 97"
port() { [ "$1" = a ] && echo 8139 || echo 8140; }
[ -f "$BENCH/local_api_key" ] && export REGENOLD_BENCH_API_KEY="$(cat "$BENCH/local_api_key")"
health() { curl -s -m 60 -H "X-Regenold-Api-Key: ${REGENOLD_BENCH_API_KEY:-}" "http://127.0.0.1:$(port "$1")/healthz/llm"; }

answers() {  # arm, label, rows, extra runner flags
  local arm="$1" label="$2" rows="$3"; shift 3
  REGENOLD_BENCH_ENDPOINT="http://127.0.0.1:$(port "$arm")/api/v1/regenold/eu-ai-act/ask" \
  REGENOLD_BENCH_SIDECAR="$HERE/$label.$arm.sidecar.jsonl" \
    "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge deferred -- \
      --method regenold_adapter:answer --specific_rows $rows --no_judgements 1 "$@" \
      --output "$HERE/$label.$arm.deferred.json" 2>&1 | grep -v "LiteLLM:WARNING"
  health "$arm" | "$BPY" -I -c "import json,sys; d=json.load(sys.stdin); print('arm $arm transport:', d['detail'], d['stage2_transport']['stats'])"
}

judge() {  # arm, label
  "$BPY" -I "$TOOLS/run_released_runner.py" --benchmark "$BREPO" --judge "$JUDGE" \
    --rejudge "$HERE/$2.$1.deferred.json" -- --output "$HERE/$2.$1.judged.json" 2>&1 | grep -vE "LiteLLM:WARNING|^rejudged row"
}

case "$PHASE" in
  check)
    for arm in a b; do health "$arm" | "$BPY" -I -c "import json,sys; d=json.load(sys.stdin); print('arm $arm:', d['llm_ok'], d['detail'][:80], d.get('model'))"; done ;;
  screen)
    for arm in a b; do answers "$arm" screen "$SCREEN"; done
    "$BPY" -I -c "
import json,sys
for arm in 'ab':
    rows = json.load(open(sys.argv[1] + f'/screen.{arm}.deferred.json', encoding='utf-8'))
    w = [len(r['candidate_answer'].split()) for r in rows]
    print(f'arm {arm}: {len(rows)} rows, answer words mean {sum(w)/len(w):.0f}, refs mean {sum(len(r[\"candidate_references\"]) for r in rows)/len(rows):.1f}')
" "$HERE" ;;
  answers-easy) answers a easy "$EASY"; answers b easy "$EASY" ;;
  answers-hard) answers a hard "$HARD" --simulate_history --simulate_pushback; answers b hard "$HARD" --simulate_history --simulate_pushback ;;
  judge-easy) judge a easy; judge b easy ;;
  judge-hard) judge a hard; judge b hard ;;
  analyse)
    for mode in easy hard; do
      [ -f "$HERE/$mode.a.judged.json" ] && "$BPY" -I "$HERE/analyse_ab.py" "$BREPO" "$HERE/$mode.a.judged.json" "$HERE/$mode.b.judged.json" --out "$HERE/ab_result.$mode.json" || true
    done ;;
  *) echo "unknown phase: $PHASE" >&2; exit 64 ;;
esac
