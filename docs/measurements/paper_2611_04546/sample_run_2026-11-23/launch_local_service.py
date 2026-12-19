"""Start this repo's API for a released-benchmark run (arXiv:2611.04546).

The service runs on CODE DEFAULTS plus credentials. Railway does not match that exactly: its trace on
18 December 2026 shows REGENOLD_GRAPH_VECTOR_RECALL=1 (R479), which this launcher leaves at its OFF
default unless you pass ``--set REGENOLD_GRAPH_VECTOR_RECALL=1``:

* only the credential keys below are read from the repo ``.env``; its ``REGENOLD_*``
  behaviour flags are not, and ``REGENOLD_SKIP_DOTENV=1`` stops ``app.config`` loading them;
* Stage-2 dials the local Claude Max wrapper directly (``127.0.0.1`` is an allowed primary
  host in ``app/llm/stage2_policy.py``); the ``.env`` tunnel URL carries a stale Access token;
* ``NEO4J_AUTO_SEED=0``: a dev process never seeds the live Aura graph;
* the Q&A route is partner-key-only (since ``7c0e2247``): ``--api-key-file`` names a file holding
  a LOCAL test key, which becomes ``P2P_REGENOLD_API_KEY``; the adapter sends the same value.

``--set KEY=VALUE`` (repeatable) defines an experiment arm: the flags are exported before the
app is imported and echoed at start, so the log names the arm. ``--ca-bundle auto`` (default)
builds a bundle of certifi plus the Avast root when this machine's antivirus re-signs TLS;
verification stays on. Secrets are never printed.

Usage: python launch_local_service.py --port 8139 [--set REGENOLD_X=1 ...]
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
CREDENTIALS = (
    "NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD",
    "COHERE_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "MISTRAL_API_KEY",
    "AWS_BEARER_TOKEN_BEDROCK", "BEDROCK_REGION",
)
AVAST_ROOT = Path(r"C:\ProgramData\Avast Software\Avast\wscert.pem")


def _auto_ca_bundle() -> str:
    if not AVAST_ROOT.exists():
        return ""
    import certifi

    bundle = Path(tempfile.gettempdir()) / "regenold-bench-ca-bundle.pem"
    bundle.write_text(Path(certifi.where()).read_text(encoding="utf-8") + "\n" + AVAST_ROOT.read_text(encoding="utf-8"),
                      encoding="utf-8")
    return str(bundle)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8139)
    parser.add_argument("--wrapper", default="http://127.0.0.1:8000/v1")
    parser.add_argument("--ca-bundle", default="auto")
    parser.add_argument("--api-key-file", type=Path, default=None)
    parser.add_argument("--set", dest="flags", action="append", default=[], metavar="KEY=VALUE")
    args = parser.parse_args()

    from dotenv import dotenv_values

    values = dotenv_values(REPO / ".env")
    loaded = []
    for key in CREDENTIALS:
        if values.get(key) and not os.environ.get(key):
            os.environ[key] = values[key]
            loaded.append(key)
    os.environ.update({
        "REGENOLD_SKIP_DOTENV": "1",
        "P2P_GRAPH_RAG_PROVIDER": "openai_wrapper",
        "OPENAI_API_BASE": args.wrapper,
        "OPENAI_API_KEY": "dummy",
        "NEO4J_AUTO_SEED": "0",
    })
    os.environ.pop("P2P_REGENOLD_API_KEY", None)
    if args.api_key_file:
        os.environ["P2P_REGENOLD_API_KEY"] = args.api_key_file.read_text(encoding="utf-8").strip()
    arm = {}
    for item in args.flags:
        key, sep, value = item.partition("=")
        if not sep or not key.startswith(("REGENOLD_", "P2P_GRAPH_RAG_")):
            parser.error(f"--set expects REGENOLD_*/P2P_GRAPH_RAG_* KEY=VALUE, got {item!r}")
        os.environ[key] = arm[key] = value
    ca_bundle = _auto_ca_bundle() if args.ca_bundle == "auto" else args.ca_bundle
    if ca_bundle:
        os.environ.pop("SSLKEYLOGFILE", None)
        for key in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "AWS_CA_BUNDLE"):
            os.environ[key] = ca_bundle
    print(f"launch: port={args.port} wrapper={args.wrapper} credentials={loaded} arm_flags={arm}", flush=True)

    os.chdir(REPO)
    sys.path.insert(0, str(REPO))
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=args.port, log_level="info")


if __name__ == "__main__":
    main()
