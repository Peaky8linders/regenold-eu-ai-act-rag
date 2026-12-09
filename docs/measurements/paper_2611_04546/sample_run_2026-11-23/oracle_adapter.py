"""``--method oracle_adapter:answer``: answer with the workbook's OWN reference answer and references.

A gold self-consistency check for the released benchmark. A judged oracle should pass every
criterion and score 100 on the reference axes; any failed criterion marks a reference answer
that omits its own required content, or a judge error. Answer conciseness is 100 by construction.
In hard mode the question is recovered from the pushback's ``Let's try again:`` tail.
"""
from __future__ import annotations

from functools import cache

import pandas as pd
from contracts import AnswerResponse
from run_benchmark import INPUT_PATH


@cache
def _gold() -> dict[str, tuple[str, list[str]]]:
    frame = pd.read_excel(INPUT_PATH).fillna("")
    return {
        str(r["Question"]).strip(): (
            str(r["Answer"]),
            [p.strip() for p in str(r["References (Article, Annex)"]).split(";") if p.strip()],
        )
        for _, r in frame.iterrows()
    }


def answer(history: list[dict[str, str]]) -> AnswerResponse:
    text = history[-1]["content"]
    question = text.rsplit("Let's try again:\n", 1)[-1].strip()
    gold_answer, gold_refs = _gold()[question]
    return AnswerResponse(answer=gold_answer, references=gold_refs, reasoning=None)
