"""``--method regenold_adapter:answer`` for the released benchmark runner.

Implements the runner's contract ``answer(history) -> AnswerResponse`` by POSTing the history,
unchanged, to this repo's wire endpoint and mapping ``{answer, references, reasoning}`` back.
``contracts`` resolves from the benchmark's own ``src`` directory.

Env:
  REGENOLD_BENCH_ENDPOINT  default http://127.0.0.1:8139/api/v1/regenold/eu-ai-act/ask
  REGENOLD_BENCH_API_KEY   optional X-Regenold-Api-Key
  REGENOLD_BENCH_SIDECAR   optional JSONL path: one raw response per call, with wall time
"""
from __future__ import annotations

import json
import os
import time
import urllib.request

from contracts import AnswerResponse

ENDPOINT = os.environ.get(
    "REGENOLD_BENCH_ENDPOINT", "http://127.0.0.1:8139/api/v1/regenold/eu-ai-act/ask"
)


def answer(history: list[dict[str, str]]) -> AnswerResponse:
    request = urllib.request.Request(
        ENDPOINT,
        data=json.dumps({"messages": history}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    if os.environ.get("REGENOLD_BENCH_API_KEY"):
        request.add_header("X-Regenold-Api-Key", os.environ["REGENOLD_BENCH_API_KEY"])
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=float(os.environ.get("REGENOLD_BENCH_TIMEOUT", "240"))) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    elapsed = time.perf_counter() - started
    sidecar = os.environ.get("REGENOLD_BENCH_SIDECAR")
    if sidecar:
        with open(sidecar, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({
                "messages_sent": len(history),
                "last_user": history[-1]["content"][:200],
                "elapsed_s": round(elapsed, 3),
                "response": payload,
            }, ensure_ascii=False) + "\n")
    return AnswerResponse(
        answer=payload["answer"],
        references=list(payload.get("references") or []),
        reasoning=payload.get("reasoning"),
    )
