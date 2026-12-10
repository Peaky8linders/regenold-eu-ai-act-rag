"""Where does the time of one answer go? (live: one request per question)

Runs the service in-process on code defaults plus credentials (the launcher's regime),
times every LLM call it makes (model, endpoint, system and user sizes, max_tokens,
seconds) and reports, per question, the total and the part that is not LLM time.

    python latency_profile.py RELEASED_ROWS.json ROW [ROW ...] [--set KEY=VALUE ...]
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(1, str(REPO / "docs/measurements/paper_2611_04546/sample_run_2026-11-23"))


def main() -> None:
    args = sys.argv[1:]
    flags = []
    while "--set" in args:
        i = args.index("--set")
        flags.append(args[i + 1])
        del args[i:i + 2]
    rows_path, rows = args[0], [int(x) for x in args[1:]]

    import launch_local_service as launcher  # noqa: PLC0415
    from dotenv import dotenv_values  # noqa: PLC0415

    values = dotenv_values(REPO / ".env")
    for key in launcher.CREDENTIALS:
        if values.get(key) and not os.environ.get(key):
            os.environ[key] = values[key]
    os.environ.update({"REGENOLD_SKIP_DOTENV": "1", "P2P_GRAPH_RAG_PROVIDER": "openai_wrapper",
                       "OPENAI_API_BASE": "http://127.0.0.1:8000/v1", "OPENAI_API_KEY": "dummy",
                       "NEO4J_AUTO_SEED": "0", "P2P_REGENOLD_API_KEY": "localprofile"})
    bundle = launcher._auto_ca_bundle()
    if bundle:
        for name in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "AWS_CA_BUNDLE"):
            os.environ[name] = bundle
    for item in flags:
        key, _, value = item.partition("=")
        os.environ[key] = value

    from fastapi.testclient import TestClient  # noqa: PLC0415

    from app.llm import openai_wrapper_provider as owp  # noqa: PLC0415
    from app.main import app  # noqa: PLC0415

    calls: list[dict] = []
    original = owp._OpenAIWrapperProvider.complete

    def timed(self, request, *a, **kw):
        started = time.perf_counter()
        result = original(self, request, *a, **kw)
        calls.append({
            "model": getattr(request, "model", None), "base": getattr(self, "base_url", "")[:40],
            "system_chars": len(getattr(request, "system", "") or ""),
            "user_chars": len(getattr(request, "user", "") or ""),
            "max_tokens": getattr(request, "max_tokens", None),
            "seconds": round(time.perf_counter() - started, 2),
            "out_chars": len(getattr(result, "text", "") or ""),
            "error": getattr(result, "error", None),
        })
        return result

    owp._OpenAIWrapperProvider.complete = timed
    key = {int(r["row"]): r for r in json.load(open(rows_path, encoding="utf-8"))}
    out = []
    with TestClient(app, headers={"X-Regenold-Api-Key": "localprofile"}) as client:
        for row in rows:
            calls.clear()
            started = time.perf_counter()
            reply = client.post("/api/v1/regenold/eu-ai-act/ask",
                                json=[{"role": "user", "content": key[row]["question"]}]).json()
            total = time.perf_counter() - started
            llm = sum(c["seconds"] for c in calls)
            rec = {"row": row, "total_s": round(total, 2), "llm_s": round(llm, 2),
                   "other_s": round(total - llm, 2), "answer_words": len(reply.get("answer", "").split()),
                   "calls": list(calls)}
            out.append(rec)
            print(f"row {row:3d} total {total:5.1f}s  llm {llm:5.1f}s  other {total - llm:4.1f}s  "
                  f"{rec['answer_words']} words")
            for c in calls:
                print(f"     {c['seconds']:5.1f}s  {c['model']}  system {c['system_chars']}  user {c['user_chars']}  "
                      f"max_tokens {c['max_tokens']}  out {c['out_chars']}  {c['base']}  {c['error'] or ''}")
    Path(__file__).with_name("latency_profile.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
