"""Offline audit of the prepared answers on the released rows: text length and citations.

    python prepared_audit.py RELEASED_ROWS.json BENCH_REPO [KEY=VALUE ...]

Deterministic (provider ``cli``): prepared answers skip Stage-2, so the offline route is
what production serves, except for passes driven by the live classifier (see
``prepared_live.py``). Writes ``prepared_audit.json`` beside this file. The committed
``prepared_audit.before.json`` and ``prepared_audit.after.json`` are two such runs: the
first on the code before R476, the second on the R476 defaults.
"""
from __future__ import annotations

import ast
import json
import os
import statistics as st
import sys
from pathlib import Path

os.environ.update(
    REGENOLD_SKIP_DOTENV="1", P2P_GRAPH_RAG_PROVIDER="cli", OPENAI_API_BASE="http://127.0.0.1:1/v1",
    REGENOLD_EXTERNAL_EMBEDDINGS="0", P2P_REGENOLD_API_KEY="localtest", NEO4J_AUTO_SEED="0",
)
for item in sys.argv[3:]:
    name, _, value = item.partition("=")
    os.environ[name] = value
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(1, str(Path(sys.argv[2]) / "src"))

from fastapi.testclient import TestClient  # noqa: E402
from ref_scoring import compute_ref_scores  # noqa: E402

from app.engines._graph_rag_impl import _is_curated_authoritative_intercept  # noqa: E402
from app.engines.answer_need import ask_shape  # noqa: E402
from app.main import app  # noqa: E402
from app.routes import regenold as route  # noqa: E402


def _listed(value) -> list:
    return value if isinstance(value, list) else ast.literal_eval(value)


def main() -> None:
    key = {int(r["row"]): r for r in json.load(open(sys.argv[1], encoding="utf-8"))}
    seen: dict = {}
    original = route._seeded_verdict_name

    def spy(rag_res):
        seen["verdict"] = original(rag_res)
        return seen["verdict"]

    route._seeded_verdict_name = spy
    client = TestClient(app, headers={"X-Regenold-Api-Key": "localtest"})
    out = []
    for row, rec in sorted(key.items()):
        question = rec["question"]
        if not _is_curated_authoritative_intercept(question):
            continue
        seen.clear()
        reply = client.post("/api/v1/regenold/eu-ai-act/ask",
                            json=[{"role": "user", "content": question}]).json()
        expected = [e.strip().lower() for e in _listed(rec["refs"]) if e.strip()]
        item = {
            "row": row, "verdict": seen.get("verdict"), "shape": ask_shape(question),
            "words": len(reply["answer"].split()), "ref_words": len(rec["answer"].split()),
            "k": len(_listed(rec["criteria"])), "refs": reply["references"],
            "expected": _listed(rec["refs"]), "answer": reply["answer"], "question": question,
            "criteria": _listed(rec["criteria"]), "reference": rec["answer"],
        }
        if expected:
            score = compute_ref_scores(reply["references"], expected)
            item.update(loose=100 * score["loose_found_pct"], strict=100 * score["strict_found_pct"],
                        rconc=100 / (1 + score["strict_extra_pct"]))
        item["aconc"] = 100 / max(1, item["words"] / item["ref_words"])
        out.append(item)
    Path(__file__).with_name("prepared_audit.json").write_text(
        json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")

    print(len(out), "prepared rows of", len(key))
    print("row verdict                          shape      words/ref aconc | refs -> expected | strict rconc")
    for x in out:
        print(f"{x['row']:3d} {str(x['verdict'])[:32]:32s} {x['shape'][0][:1]}{x['shape'][1]} "
              f"{x['words']:4d}/{x['ref_words']:<4d} {x['aconc']:5.0f} | {x['refs']} -> {x['expected']} | "
              f"{x.get('strict', '-')} {x.get('rconc', '-')}")
    scored = [x for x in out if "strict" in x]
    print(f"answer conciseness mean {st.mean(x['aconc'] for x in out):.1f}; scored refs n={len(scored)}: "
          f"loose {st.mean(x['loose'] for x in scored):.1f} strict {st.mean(x['strict'] for x in scored):.1f} "
          f"ref-conciseness {st.mean(x['rconc'] for x in scored):.1f}")


if __name__ == "__main__":
    main()
