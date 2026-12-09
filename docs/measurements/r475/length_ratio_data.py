"""Shared loader for the R475 length-ratio analysis (no live calls).

Joins the recorded answers of both arms (docs/measurements/r475/*.deferred.json,
*.judged.json, *.sidecar.jsonl) with the released workbook rows, and adds the
question features the service can read at inference time.
"""
from __future__ import annotations

import ast
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))
os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

RUNS = ("easy", "sample", "screen")


def words(text: str) -> int:
    """The released scorer's word count: whitespace split."""
    return len(str(text).split())


def _criteria(raw) -> list[str]:
    if isinstance(raw, list):
        return raw
    try:
        return list(ast.literal_eval(raw))
    except Exception:
        return [raw]


def load_rows() -> dict[int, dict]:
    """row_index -> merged record. Later files win, so judged data overlays."""
    out: dict[int, dict] = {}
    for run in RUNS:
        for arm in ("a", "b"):
            base = HERE / f"{run}.{arm}"
            judged = Path(f"{base}.judged.json")
            deferred = Path(f"{base}.deferred.json")
            src = judged if judged.exists() else deferred
            if not src.exists():
                continue
            rows = json.loads(src.read_text(encoding="utf-8"))
            side = Path(f"{base}.sidecar.jsonl")
            elapsed = {}
            if side.exists():
                for line in side.read_text(encoding="utf-8").splitlines():
                    rec = json.loads(line)
                    elapsed[rec["last_user"].strip()] = rec.get("elapsed_s")
            for r in rows:
                i = int(r["row_index"])
                rec = out.setdefault(
                    i,
                    {
                        "row": i,
                        "question": r["question"],
                        "reference": r["ground_truth_answer"],
                        "criteria": _criteria(r["criteria"]),
                        "arms": {},
                    },
                )
                arm_rec = {
                    "answer": r["candidate_answer"],
                    "words": words(r["candidate_answer"]),
                    "refs": r["candidate_references"],
                    "elapsed": elapsed.get(r["question"].strip()),
                    "run": run,
                }
                if judged.exists() and src is judged:
                    j = r["judgements_correctness"]
                    j = ast.literal_eval(j) if isinstance(j, str) else j
                    arm_rec["passed"] = [bool(c["passed"]) for c in j[0]["criteria"]]
                # a judged record wins over an unjudged one for the same arm
                prev = rec["arms"].get(arm)
                if prev is None or "passed" in arm_rec or "passed" not in prev:
                    rec["arms"][arm] = arm_rec
    for rec in out.values():
        rec["ref_words"] = words(rec["reference"])
        rec["k"] = len(rec["criteria"])
        a, b = rec["arms"].get("a"), rec["arms"].get("b")
        rec["curated"] = bool(a and b and a["answer"] == b["answer"])
    return out


def question_features(question: str) -> dict:
    from app.engines import answer_need as an

    need = an.answer_need(question)
    ask = question.strip()
    return {
        "yes_no": bool(need.is_yes_no),
        "items": int(need.items),
        "anchored": bool(getattr(need, "anchored", False)),
        "qmarks": ask.count("?"),
        "scenario": bool(an.is_scenario_question(question)),
        "q_words": words(ask),
    }


if __name__ == "__main__":
    rows = load_rows()
    print(len(rows), "rows;", sum(r["curated"] for r in rows.values()), "curated")
