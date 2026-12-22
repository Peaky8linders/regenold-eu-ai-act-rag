"""What the Stage-2 model is sent, offline, with the graph-context budget recorded.

    python capture.py released RELEASED_ROWS.json OUT.json [--rows 0,1,...] [--set KEY=VALUE ...]
    python capture.py pool SEED N OUT.json [--set KEY=VALUE ...]
    python capture.py probe OUT.json [--set KEY=VALUE ...]

Runs the route in-process with every network call refused (Neo4j, Cohere, Groq off; the
graph blocks come from the local fallbacks). The Stage-2 call is intercepted and returns a
fixed sentence, so only the dispatched message is meaningful, never the answer. Each call of
``kg_context._budget_context_parts`` is recorded: the blocks it was given, the blocks it
returned, and the budget. Behaviour flags come from code defaults plus ``--set``, never from
``.env``. Adapted from R480's ``capture_prompts.py`` (offline branch only).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import socket
import sys
from pathlib import Path
from unittest.mock import patch

#: ``CAPTURE_REPO`` runs another checkout's code (R480's tip, to reproduce its counts).
REPO = Path(os.environ.get("CAPTURE_REPO") or Path(__file__).resolve().parents[3]).resolve()
KEY = "local-capture-key"
CANNED = "Article 71(1) establishes the EU database and Article 71(6) makes the Commission its controller."
_NETWORK_KEYS = (
    "NEO4J_URI", "NEO4J_PASSWORD", "NEO4J_USERNAME", "GROQ_API_KEY", "COHERE_API_KEY",
    "GEMINI_API_KEY", "MISTRAL_API_KEY", "AWS_BEARER_TOKEN_BEDROCK", "P2P_GRAPH_RAG_API_KEY",
)
POOL_SEED = 20261221


GRAPH_KEYS = ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD", "COHERE_API_KEY")
MAIN_ENV = Path("D:/Claude Projects/regenold-eu-ai-act-rag/.env")


def graph_environment() -> None:
    """``--graph``: the live graph and the Cohere reranker, as production has them; still no LLM call.

    Loads only the Neo4j and Cohere credentials (``MAIN_ENV``), lifts the offline socket refusal and
    keeps ``OPENAI_API_BASE`` dead, so Stage-0 and Stage-2 never leave the machine. Needs an
    interpreter with the ``neo4j`` driver (the project ``.venv``).
    """
    from dotenv import dotenv_values

    values = dotenv_values(MAIN_ENV)
    for name in GRAPH_KEYS:
        os.environ[name] = values.get(name) or ""
    os.environ.pop("REGENOLD_EXTERNAL_EMBEDDINGS", None)
    sys.path.insert(0, str(REPO / "docs/measurements/paper_2611_04546/sample_run_2026-11-23"))
    from launch_local_service import _auto_ca_bundle  # noqa: PLC0415

    bundle = _auto_ca_bundle()
    if bundle:
        os.environ.pop("SSLKEYLOGFILE", None)
        for name in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE"):
            os.environ[name] = bundle


def environment(flags: list[str], graph: bool = False) -> None:
    os.environ.update({
        "REGENOLD_SKIP_DOTENV": "1", "NEO4J_AUTO_SEED": "0", "OPENAI_API_KEY": "dummy",
        "P2P_GRAPH_RAG_PROVIDER": "openai_wrapper", "P2P_REGENOLD_API_KEY": KEY,
        "OPENAI_API_BASE": "http://127.0.0.1:1/v1",
        "REGENOLD_EXTERNAL_EMBEDDINGS": "0", "REGENOLD_QUERY_DENOISER": "0",
    })
    for name in _NETWORK_KEYS:
        os.environ[name] = ""
    real = socket.socket.connect

    def refuse(self, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1"):
            raise ConnectionRefusedError("capture runs offline")
        return real(self, address)

    if graph:
        graph_environment()
    else:
        socket.socket.connect = refuse
    for item in flags:
        name, sep, value = item.partition("=")
        if not sep or not name.startswith(("REGENOLD_", "P2P_GRAPH_RAG_")):
            raise SystemExit(f"--set expects REGENOLD_*/P2P_GRAPH_RAG_* KEY=VALUE, got {item!r}")
        os.environ[name] = value


def pool_sample(seed: int, n: int) -> list[tuple[str, str]]:
    """A seeded sample of the R474 non-official pool (the official 110 is excluded there)."""
    sys.path.insert(0, str(REPO))
    sys.path.insert(0, str(REPO / "docs/measurements/r474"))
    import pool  # noqa: PLC0415

    questions = sorted(pool.build()[0])
    random.Random(seed).shuffle(questions)
    return [(f"p{i}", q) for i, q in enumerate(questions[:n])]


def probe_stratum() -> list[tuple[str, str]]:
    """The pool's probe-corpus stratum: its 95 single-turn questions, keyed by probe id (they carry gold)."""
    sys.path.insert(0, str(REPO))
    from evals.harness.probe_set import load_probe_set  # noqa: PLC0415

    return [(r.id, r.messages[-1]["content"].strip()) for r in load_probe_set(multiturn=False)]


def capture(questions: list[tuple[str, str]]) -> dict:
    sys.path.insert(0, str(REPO))
    os.chdir(REPO)
    from fastapi.testclient import TestClient

    import app.engines.kg_context as kg
    from app.main import app
    from app.rate_limit import limiter

    limiter.enabled = False  # in-process client only
    real_budget = kg._budget_context_parts
    out: dict = {}
    with TestClient(app, headers={"X-Regenold-Api-Key": KEY}) as client:
        for key, question in questions:
            calls: list[dict] = []
            budgets: list[dict] = []

            def intercept(*_args, _calls=calls, **kwargs):
                _calls.append(kwargs)
                return CANNED

            def record(parts, total_limit, _budgets=budgets):
                kept, trimmed = real_budget(parts, total_limit)
                _budgets.append({"limit": total_limit, "in": list(parts), "out": list(kept), "trimmed": trimmed})
                return kept, trimmed

            with patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", side_effect=intercept), \
                    patch.object(kg, "_budget_context_parts", side_effect=record):
                reply = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": question}])
            message = str(calls[0].get("user", "")) if calls else ""
            out[key] = {"question": question, "status": reply.status_code, "stage2_calls": len(calls),
                        "message": message, "budgets": budgets}
            print(key, reply.status_code, "stage2", len(calls), "chars", len(message),
                  "budget calls", len(budgets), flush=True)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    rel = sub.add_parser("released")
    rel.add_argument("released", type=Path)
    rel.add_argument("out", type=Path)
    rel.add_argument("--rows", default="all")
    rel.add_argument("--set", dest="flags", action="append", default=[])
    rel.add_argument("--graph", action="store_true")
    poo = sub.add_parser("pool")
    poo.add_argument("seed", type=int)
    poo.add_argument("n", type=int)
    poo.add_argument("out", type=Path)
    poo.add_argument("--set", dest="flags", action="append", default=[])
    poo.add_argument("--graph", action="store_true")
    pro = sub.add_parser("probe")
    pro.add_argument("out", type=Path)
    pro.add_argument("--set", dest="flags", action="append", default=[])
    pro.add_argument("--graph", action="store_true")
    args = parser.parse_args()
    out_path = args.out.resolve()
    if args.mode == "released":
        rows = json.loads(args.released.resolve().read_text(encoding="utf-8"))
        wanted = None if args.rows == "all" else {int(x) for x in args.rows.split(",")}
        questions = [(str(r["row"]), r["question"]) for r in rows if wanted is None or int(r["row"]) in wanted]
    environment(args.flags, graph=args.graph)
    if args.mode == "pool":
        questions = pool_sample(args.seed, args.n)
    if args.mode == "probe":
        questions = probe_stratum()
    result = capture(questions)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
