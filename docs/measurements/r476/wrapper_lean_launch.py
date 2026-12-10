"""Paired latency check of the wrapper's lean launch (WRAPPER_LEAN_LAUNCH), outside the service.

    "<wrapper>/.venv/Scripts/python.exe" wrapper_lean_launch.py WRAPPER_DIR [PAIRS] [MODEL]

Drives the wrapper's own ``ClaudeCodeCLI.run_completion`` (so the options are built
exactly as the service builds them: tools disabled, one turn, the fast-mode
override, the system prompt forwarded) with the flag off and on, alternating per
pair so drift hits both arms. Records wall time, the CLI's own ``duration_ms`` and
``duration_api_ms``, and the input tokens the model saw (user-level hooks and the
user CLAUDE.md enter the context, so a token difference shows what the lean launch
no longer injects). Does not touch the running service on port 8000.
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics as st
import sys
import time
from pathlib import Path

WRAPPER = Path(sys.argv[1]).resolve()
PAIRS = int(sys.argv[2]) if len(sys.argv) > 2 else 6
MODEL = sys.argv[3] if len(sys.argv) > 3 else "claude-opus-5-5"
os.chdir(WRAPPER)
sys.path.insert(0, str(WRAPPER))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(WRAPPER / ".env")
os.environ.setdefault("NODE_USE_SYSTEM_CA", "1")
os.environ.setdefault("NODE_EXTRA_CA_CERTS", r"C:\ProgramData\Avast Software\Avast\wscert.pem")

from src.claude_cli import ClaudeCodeCLI  # noqa: E402
from src.constants import CLAUDE_TOOLS  # noqa: E402

SYSTEM = "You are a precise EU AI Act assistant. Answer in one word."
PROMPT = "Reply with the single word: ok"


async def one(cli: ClaudeCodeCLI, lean: bool) -> dict:
    os.environ["WRAPPER_LEAN_LAUNCH"] = "1" if lean else "0"
    t0 = time.perf_counter()
    msgs = [m async for m in cli.run_completion(
        PROMPT, system_prompt=SYSTEM, model=MODEL, max_turns=1,
        disallowed_tools=CLAUDE_TOOLS, stream=False)]
    wall = time.perf_counter() - t0
    result = next((m for m in msgs if m.get("subtype") == "success"), {})
    usage = result.get("usage") or {}
    return {
        "lean": lean, "wall_s": round(wall, 2),
        "duration_ms": result.get("duration_ms"), "duration_api_ms": result.get("duration_api_ms"),
        "input_tokens": sum(int(usage.get(k) or 0) for k in
                            ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")),
        "text": (cli.parse_claude_message(msgs) or "")[:40], "error": any(m.get("is_error") for m in msgs),
    }


async def main() -> None:
    cli = ClaudeCodeCLI()
    rows = []
    for i in range(PAIRS):
        order = (False, True) if i % 2 == 0 else (True, False)
        for lean in order:
            row = await one(cli, lean)
            rows.append(row)
            print(json.dumps(row), flush=True)
    out = {"model": MODEL, "pairs": PAIRS, "rows": rows, "summary": {}}
    for lean in (False, True):
        arm = [r for r in rows if r["lean"] == lean and not r["error"]]
        key = "lean" if lean else "current"
        out["summary"][key] = {
            "n": len(arm),
            "wall_s_median": st.median(r["wall_s"] for r in arm),
            "duration_ms_median": st.median(r["duration_ms"] or 0 for r in arm),
            "api_ms_median": st.median(r["duration_api_ms"] or 0 for r in arm),
            "input_tokens_median": st.median(r["input_tokens"] for r in arm),
        }
    faster = sum(1 for i in range(0, len(rows), 2)
                 if (lambda a, b: a["wall_s"] < b["wall_s"])(
                     *sorted(rows[i:i + 2], key=lambda r: not r["lean"])))
    out["summary"]["pairs_lean_faster"] = faster
    Path(__file__).with_name("wrapper_lean_launch.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out["summary"], indent=1))


if __name__ == "__main__":
    asyncio.run(main())
