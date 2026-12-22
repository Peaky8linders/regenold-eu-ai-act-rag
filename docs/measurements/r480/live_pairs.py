"""R480 live check: the questions whose message changes, answered with the switches off and on.

    python live_pairs.py answers [DRAWS]      answers through the running wrapper (no judge)
    python live_pairs.py annex [DRAWS]        row 65 with only the annex switch on (added 21 December)
    python live_pairs.py summary              after run_judge.sh

Off the five rows below the Stage-2 message is byte-identical (``blast_radius.json``), so only they
are drawn. Both arms run in one process (same code, retrieval, classifier state) with the engine's
answer cache cleared before every call; arms alternate and swap order on every draw. Rows 58 and 65
get every draw, the others the first three. One call at a time. Each (arm, draw) is written in the
released runner's deferred format so its own ``evaluate_row`` judges it. Resumable.

Decision rule, written before the first answer was drawn:
* a switch stays ON only if its target row passes every criterion more often with it on (annex:
  row 65; lead: row 58), and rows 36, 48 and 94 fail no more criteria with it on than off;
* a target row that is level or worse turns its switch OFF; a loss on 36, 48 or 94 is read answer by
  answer before anything ships;
* n is 6 pairs on two rows chosen for failing, so this decides a default, not a score.

Result (21 December): row 58 passed every criterion 6 of 6 with both switches off and 6 of 6 with both
on, so the lead switch goes OFF under the rule above. Row 65 went 0 of 6 to 5 of 6 with BOTH on; the
``annex`` arm (lead off, annex on, six more draws of row 65) says whether the annex switch alone holds it.
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import capture_prompts as capture  # noqa: E402

ARMS = {"off": ("0", "0"), "on": ("1", "1"), "annex": ("0", "1")}  # (lead, annex)
EVERY_DRAW, FIRST_THREE = (58, 65), (36, 48, 94)
OUT = HERE / "live_pairs"


def answers(draws: int, arms: tuple[str, ...] = ("off", "on"), only: tuple[int, ...] = ()) -> None:
    template = {e["row_index"]: e for e in json.loads(
        (HERE.parent / "r479/live.deferred.json").read_text(encoding="utf-8"))}
    capture._environment(True, [])
    sys.path.insert(0, str(capture.REPO))
    os.chdir(capture.REPO)
    from fastapi.testclient import TestClient

    from app.llm import stage2_policy
    from app.main import app
    from app.rate_limit import limiter
    from app.routes import regenold as route

    limiter.enabled = False
    OUT.mkdir(exist_ok=True)
    with TestClient(app, headers={"X-Regenold-Api-Key": capture.KEY}) as client:
        for draw in range(1, draws + 1):
            rows = only or EVERY_DRAW + (FIRST_THREE if draw <= 3 else ())
            for row in rows:
                for arm in (list(arms) if draw % 2 else list(arms)[::-1]):
                    path = OUT / f"{arm}.{draw}.deferred.json"
                    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
                    if any(e["row_index"] == row for e in saved):
                        continue
                    os.environ["REGENOLD_LEAD_PROVISION_FULL"], os.environ["REGENOLD_LONG_ANNEX_TEXT"] = ARMS[arm]
                    route._ENGINE_CACHE.clear()
                    before = stage2_policy.transport_stats()
                    started = time.perf_counter()
                    reply = client.post("/api/v1/regenold/eu-ai-act/ask",
                                        json=[{"role": "user", "content": template[row]["question"]}])
                    seconds = time.perf_counter() - started
                    after = stage2_policy.transport_stats()
                    reply.raise_for_status()
                    if after["primary_ok"] != before["primary_ok"] + 1:
                        raise SystemExit(f"row {row} {arm} {draw}: not served by the primary leg ({after}); nothing saved")
                    body = reply.json()
                    entry = {**template[row], "candidate_answer": body["answer"],
                             "candidate_references": body["references"], "latency_seconds": seconds,
                             "response_speed_score": max(0.0, 100 - seconds)}
                    path.write_text(json.dumps(saved + [entry], indent=1, ensure_ascii=False), encoding="utf-8")
                    print(f"draw {draw} row {row} {arm:3s} {seconds:5.1f}s {len(body['answer'].split()):3d} words {body['references']}", flush=True)


def summary() -> None:
    by: dict[tuple[int, str], list[dict]] = defaultdict(list)
    for path in sorted(OUT.glob("*.judged.json")):
        for e in json.loads(path.read_text(encoding="utf-8")):
            by[(e["row_index"], path.name.split(".")[0])].append(e)
    for row in sorted({r for r, _ in by}):
        for arm in ARMS:
            es = by[(row, arm)]
            if not es:
                continue
            crits = [[c["passed"] for j in e["judgements_correctness"] for c in j["criteria"]] for e in es]
            tone = sum(all(t["appropriateness_passed"] and t["clarity_passed"] for t in e["judgements_tone"]) for e in es)
            print(f"row {row} {arm:3s} n={len(es)}  all criteria {sum(all(c) for c in crits)}/{len(es)}"
                  f"  criteria {sum(map(sum, crits))}/{sum(map(len, crits))}  tone {tone}/{len(es)}"
                  f"  answer conciseness {fmean(100 / max(1.0, e['answer_conciseness_score']) for e in es):.1f}"
                  f"  ref found {100 * fmean(e['strict_found_pct'] for e in es):.0f}"
                  f"  ref conciseness {100 * fmean(1 / (1 + e['strict_extra_pct']) for e in es):.1f}")
            for e in es:
                for j in e["judgements_correctness"]:
                    for c in j["criteria"]:
                        if not c["passed"]:
                            print(f"      FAIL {c['criterion'][:80]!r}: {c['consideration'][:150]}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["summary"]:
        summary()
    elif sys.argv[1:2] == ["annex"]:
        answers(int(sys.argv[2]) if len(sys.argv) > 2 else 6, arms=("annex",), only=(65,))
    else:
        answers(int(sys.argv[2]) if len(sys.argv) > 2 else 6)
