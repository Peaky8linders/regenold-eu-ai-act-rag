"""Which released rows the service answers with a prepared (curated) text, offline.

    python prepared_rows.py RELEASED_ROWS.json

Prepared answers skip the model, so the offline route decides them exactly as production does.
Writes ``prepared_rows.json`` beside this file: {row: verdict name or null} for all 110 rows.
The report builder cross-checks it against the run's latencies (a prepared answer returns in
well under two seconds).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.update(REGENOLD_SKIP_DOTENV="1", P2P_GRAPH_RAG_PROVIDER="cli", OPENAI_API_BASE="http://127.0.0.1:1/v1",
                  REGENOLD_EXTERNAL_EMBEDDINGS="0", NEO4J_AUTO_SEED="0")
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from app.engines._graph_rag_impl import _is_curated_authoritative_intercept  # noqa: E402


def main() -> None:
    rows = json.load(open(sys.argv[1], encoding="utf-8"))
    out = {int(r["row"]): bool(_is_curated_authoritative_intercept(r["question"])) for r in rows}
    Path(__file__).with_name("prepared_rows.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{sum(out.values())} of {len(out)} released rows get a prepared answer")


if __name__ == "__main__":
    main()
