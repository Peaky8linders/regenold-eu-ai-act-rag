"""What the Stage-2 model is sent for a released question, without calling it.

    python capture_prompts.py RELEASED_ROWS.json ROWS OUT.json [--live] [--set KEY=VALUE ...]

``ROWS`` is a comma-separated list of 0-based released row numbers, or ``all``. The route
runs in-process and the Stage-2 call is intercepted, so no Claude quota is used; the
intercepted call returns a fixed sentence, so only the dispatched message is meaningful,
not the answer. ``--live`` loads the credentials the benchmark launcher loads (Neo4j,
Cohere, Groq) so retrieval, reranking and the classifier run as in a benchmark run;
without it every network call is refused and the capture is deterministic. Behaviour flags
come from code defaults plus ``--set``, never from ``.env``. Secrets are never printed.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
LAUNCHER = REPO / "docs/measurements/paper_2611_04546/sample_run_2026-11-23"
KEY = "local-capture-key"
CANNED = "Article 71(1) establishes the EU database and Article 71(6) makes the Commission its controller."
_NETWORK_KEYS = (
    "NEO4J_URI", "NEO4J_PASSWORD", "NEO4J_USERNAME", "GROQ_API_KEY", "COHERE_API_KEY",
    "GEMINI_API_KEY", "MISTRAL_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "P2P_GRAPH_RAG_API_KEY",
)


def _dotenv() -> Path:
    """The checkout's ``.env``; a git worktree has none, so the main checkout's there."""
    own = REPO / ".env"
    if own.exists():
        return own
    common = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return Path(common).parent / ".env"


def _environment(live: bool, flags: list[str]) -> None:
    os.environ.update({
        "REGENOLD_SKIP_DOTENV": "1", "NEO4J_AUTO_SEED": "0", "OPENAI_API_KEY": "dummy",
        "P2P_GRAPH_RAG_PROVIDER": "openai_wrapper", "P2P_REGENOLD_API_KEY": KEY,
        "OPENAI_API_BASE": "http://127.0.0.1:8000/v1" if live else "http://127.0.0.1:1/v1",
    })
    if live:
        sys.path.insert(0, str(LAUNCHER))
        from dotenv import dotenv_values
        from launch_local_service import CREDENTIALS, _auto_ca_bundle

        values = dotenv_values(_dotenv())
        for name in CREDENTIALS:
            if values.get(name):
                os.environ[name] = values[name]
        missing = [n for n in ("NEO4J_URI", "COHERE_API_KEY", "GROQ_API_KEY") if not os.environ.get(n)]
        if missing:
            raise SystemExit(f"--live needs {missing}: without them this is not the benchmark's retrieval")
        bundle = _auto_ca_bundle()
        if bundle:
            os.environ.pop("SSLKEYLOGFILE", None)
            for name in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "AWS_CA_BUNDLE"):
                os.environ[name] = bundle
    else:
        for name in _NETWORK_KEYS:
            os.environ[name] = ""
        os.environ["REGENOLD_EXTERNAL_EMBEDDINGS"] = "0"
        os.environ["REGENOLD_QUERY_DENOISER"] = "0"
        real = socket.socket.connect

        def refuse(self, address):
            if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
                raise ConnectionRefusedError("capture_prompts runs offline")
            return real(self, address)

        socket.socket.connect = refuse
    for item in flags:
        name, sep, value = item.partition("=")
        if not sep or not name.startswith(("REGENOLD_", "P2P_GRAPH_RAG_")):
            raise SystemExit(f"--set expects REGENOLD_*/P2P_GRAPH_RAG_* KEY=VALUE, got {item!r}")
        os.environ[name] = value


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("released", type=Path)
    parser.add_argument("rows")
    parser.add_argument("out", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--set", dest="flags", action="append", default=[])
    args = parser.parse_args()
    released = {int(r["row"]): r for r in json.loads(args.released.read_text(encoding="utf-8"))}
    rows = sorted(released) if args.rows == "all" else [int(x) for x in args.rows.split(",")]
    _environment(args.live, args.flags)
    sys.path.insert(0, str(REPO))
    os.chdir(REPO)

    from fastapi.testclient import TestClient

    from app.main import app
    from app.rate_limit import limiter

    limiter.enabled = False  # in-process client only
    out: dict = {}
    with TestClient(app, headers={"X-Regenold-Api-Key": KEY}) as client:
        for row in rows:
            calls: list[dict] = []

            def intercept(*_args, _calls=calls, **kwargs):
                _calls.append(kwargs)
                return CANNED

            with patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", side_effect=intercept):
                reply = client.post("/api/v1/regenold/eu-ai-act/ask",
                                    json=[{"role": "user", "content": released[row]["question"]}])
            message = str(calls[0].get("user", "")) if calls else ""
            call = {k: v for k, v in (calls[0] if calls else {}).items()
                    if isinstance(v, (str, int, float, bool, type(None)))}
            out[row] = {"status": reply.status_code, "stage2_calls": len(calls), "message": message,
                        "call": {k: v for k, v in call.items() if k != "user"}}
            print(row, reply.status_code, "stage2", len(calls), "chars", len(message), flush=True)
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
