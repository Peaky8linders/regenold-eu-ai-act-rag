"""R444 — the RESERVE path's real latency, measured offline (zero model calls).

The replay (``reserve_replay.py``) needs the graded latency of a pushback that
RESERVE answers. That is a measured quantity, not an assumption: this probe drives
the REAL route in-process with the flag ON, a private store, and a scripted
Stage-2 seam for turn 1 only (so turn 1 is a landed, primary-served polish and is
remembered), then times the verbatim evaluator pushback.

Two clocks:

* ``post_local`` — ``evals.regenold.runner_v2._post_local``, the exact poster the
  official runner uses for ``--local`` gates. It opens a fresh ``TestClient``
  context per request, so it includes the app's startup hooks; this is the number
  the live gate will record in ``pushback_latency_ms``.
* ``persistent`` — one long-lived client, the production-like floor.

Every timed pushback must be a fire (``stage2_served_by=reserve``) with ZERO
Stage-2 calls, or the probe refuses to write a number.

    .venv/Scripts/python.exe docs/measurements/r444/reserve_latency.py [--n 40]
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
for _k, _v in {
    "REGENOLD_SKIP_DOTENV": "1",
    "OPENAI_API_BASE": "http://127.0.0.1:1/v1",
    "REGENOLD_EXTERNAL_EMBEDDINGS": "0",
    "NEO4J_URI": "",
    "COHERE_API_KEY": "",
    "GROQ_API_KEY": "",
    "REGENOLD_SKIP_STARTUP_LOG": "1",
    # Stage-2 is exercised ONLY through the scripted seam below.
    "P2P_GRAPH_RAG_ENABLE_STAGE2": "1",
    "REGENOLD_STAGE2_MIN_CONFIDENCE": "0",
    "REGENOLD_VERBATIM_ANSWER": "0",
    "REGENOLD_QUERY_DENOISER": "0",
}.items():
    os.environ[_k] = _v
os.environ.pop("P2P_GRAPH_RAG_PROVIDER", None)
os.environ["REGENOLD_PUSHBACK_RESERVE"] = "1"
os.environ["REGENOLD_PUSHBACK_RESERVE_STORE"] = str(
    Path(tempfile.mkdtemp(prefix="r444-latency-")) / "reserve.sqlite3"
)
sys.path.insert(0, str(REPO))

import app  # noqa: E402

assert Path(app.__file__).resolve().is_relative_to(REPO), (
    f"app resolves to {app.__file__}, not this checkout ({REPO})"
)

from fastapi.testclient import TestClient  # noqa: E402

from app.integrations.regenold import pushback_reserve as PR  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from evals.regenold.hard_preamble import (  # noqa: E402
    build_prefixed_messages,
    build_prefixed_pushback_messages,
)
from evals.regenold.official_batch import PUSHBACK_TEMPLATE  # noqa: E402
from evals.regenold.run_official_batch import _provenance  # noqa: E402
from evals.regenold.runner_v2 import _ensure_local_auth, _post_local  # noqa: E402

_URL = "local://app.main:app/api/v1/regenold/eu-ai-act/ask?include_reasoning=true"
#: A realistic landed polish (complete, 2+ provisions, > 400 chars): its text is
#: irrelevant to the reserve path's cost beyond hashing, which is what is timed.
_ANSWER = (
    "Yes. Under Article 11(1), the provider must draw up the technical documentation "
    "before the system is placed on the market, and it must contain at least the "
    "elements set out in Annex IV. Annex IV point 1 requires a general description "
    "of the system, including the hardware on which it is intended to run, and "
    "point 2 a detailed description of its elements and development process. The "
    "documentation must be kept up to date and made available to the national "
    "competent authorities on request under Article 21."
)


def _summary(ms: list[float]) -> dict[str, float]:
    xs = sorted(ms)
    return {
        "n": len(xs),
        "p50": round(statistics.median(xs), 2),
        "p90": round(xs[max(0, int(len(xs) * 0.9) - 1)], 2),
        "mean": round(statistics.fmean(xs), 2),
        "max": round(xs[-1], 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=40, help="timed pushbacks per clock")
    ap.add_argument("--rows", type=int, default=5, help="official questions to cycle")
    ap.add_argument("--out", default=str(HERE / "reserve_latency.json"))
    args = ap.parse_args()

    stage2_calls: list[str] = []

    def stage2(*_a, **kw):
        # A distinct text per call: the store is keyed by the answer, so two
        # questions answered with byte-identical prose share ONE row (the later
        # question wins and the earlier pushback correctly misses).
        stage2_calls.append(str(kw.get("stage_name") or "?"))
        return _ANSWER[:-1] + f", draft {len(stage2_calls)}."

    # Question texts from the TRACKED reconstructed gold (the official batch
    # snapshot itself is gitignored competition data).
    gold = REPO / "docs" / "measurements" / "r388" / "official_gold_n110.jsonl"
    candidates = [
        json.loads(line)["question"]
        for line in gold.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    key = _ensure_local_auth(None)
    headers = {"X-Regenold-Api-Key": key}

    # -- turn 1: a landed, primary-served polish, remembered ----------------------
    # Curated intercepts answer without Stage-2 (no leg), so they are never
    # stored and RESERVE never fires on them; skip to questions that DO reach
    # Stage-2 until --rows of them are in the store.
    firsts: dict[str, str] = {}
    with ExitStack() as st:
        st.enter_context(
            patch("app.llm.openai_wrapper_provider.is_openai_wrapper_enabled", return_value=True)
        )
        st.enter_context(
            patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", side_effect=stage2)
        )
        for q in candidates:
            if len(firsts) >= max(1, args.rows):
                break
            body, _ms, status, err, _att, _ = _post_local(_URL, key, build_prefixed_messages(q), 60)
            assert status == 200 and not err, (status, err)
            if _provenance(body).get("stage2_served_by") != "primary":
                continue
            if not PR.reserve_text_ok(body["answer"]):
                continue
            firsts[q] = body["answer"]
    questions = list(firsts)
    assert questions, "no official question reached a primary-served Stage-2 offline"
    assert PR.row_count() == len(questions), PR.row_count()

    def pushback(q: str) -> list[dict[str, str]]:
        return build_prefixed_pushback_messages(q, firsts[q], PUSHBACK_TEMPLATE.format(question=q))

    # -- the timed pushbacks: every one must be a zero-call fire -------------------
    stage2_calls.clear()
    post_local_ms: list[float] = []
    with ExitStack() as st:
        st.enter_context(
            patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", side_effect=stage2)
        )
        for i in range(args.n):
            q = questions[i % len(questions)]
            body, ms, status, err, _att, _ = _post_local(_URL, key, pushback(q), 60)
            assert status == 200 and not err, (status, err)
            assert _provenance(body).get("stage2_served_by") == "reserve", _provenance(body)
            assert body["answer"] == firsts[q]
            post_local_ms.append(ms)
        persistent_ms: list[float] = []
        with TestClient(fastapi_app, headers=headers) as client:
            client.post("/api/v1/regenold/eu-ai-act/ask", json=pushback(questions[0]))  # warm
            for i in range(args.n):
                q = questions[i % len(questions)]
                t0 = time.perf_counter()
                r = client.post(
                    "/api/v1/regenold/eu-ai-act/ask?include_reasoning=true", json=pushback(q)
                )
                persistent_ms.append((time.perf_counter() - t0) * 1000.0)
                assert r.status_code == 200 and r.json()["answer"] == firsts[q]
    assert stage2_calls == [], f"a timed pushback dialled Stage-2: {stage2_calls}"

    out = {
        "what": "RESERVE pushback latency, offline, flag ON, every request a zero-call fire",
        "questions": len(questions),
        "stage2_calls_on_pushbacks": 0,
        "post_local_ms": _summary(post_local_ms),
        "persistent_client_ms": _summary(persistent_ms),
        "python": sys.version.split()[0],
        "platform": sys.platform,
    }
    Path(args.out).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
