"""Execute the released runner/scorer/summarizer on synthetic inputs that isolate each defect.

No model is called: the runner's judge transport is replaced by fixed outputs.
Usage: python released_harness_probe.py <benchmark-repo> <out.json>
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

repo, out = Path(sys.argv[1]), Path(sys.argv[2])
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
sys.path.insert(0, str(repo / "src"))
import run_benchmark as rb  # noqa: E402
from ref_scoring import compute_ref_scores  # noqa: E402
from summarize_results import summarize  # noqa: E402

results: dict[str, object] = {}


def judge_returning(criteria_flags):
    def fake(model, system, messages, response_model, temperature=0.0, tools=None):
        if response_model is rb.JudgeToneResponse:
            return rb.JudgeToneResponse(consideration="x", appropriateness_passed=True, clarity_passed=True)
        return rb.JudgeCorrectnessResponse(criteria=[
            rb.CriterionJudgeResult(criterion=f"c{i}", consideration="x", passed=f) for i, f in enumerate(criteria_flags)
        ])
    return fake


def answerer(history):
    return rb.AnswerResponse(answer="An answer.", references=["Article 6.1"], reasoning=None)


def row(criteria_text, flags):
    rb.llm_call_structured = judge_returning(flags)
    return rb.evaluate_row(answering_llm_call=answerer, regulation="r", question="q", ground_truth_answer="ref answer",
                           correctness_criteria=criteria_text, references="Article 6.1")


# 1. Parser: a paragraph number inside a criterion splits it.
results["parser_split"] = rb.extract_numbered_correctness_criteria(
    "(1) Not make system available (2) If risk as per Art 79(1): inform the authorities")

# 2. Judge returns FEWER criteria than extracted -> the whole run aborts.
try:
    row("(1) A (2) B", [True])
    results["judge_short_list"] = "no error"
except Exception as exc:  # noqa: BLE001
    results["judge_short_list"] = f"{type(exc).__name__}: {exc}"

# 3. Judge returns MORE criteria than extracted -> extras enter the loose denominator.
extra = row("(1) A (2) B", [True, True, False])
results["judge_extra_items_loose"] = summarize([{**extra, "row_index": 0}])["metrics"]["Answer correctness (loose)"]["mean"]

# 4. The summarizer takes the correctness denominator from the JUDGE output, not from the
#    extracted criteria: a saved row whose judgement lists no criteria (the runner itself would
#    have crashed on it, see 2) silently leaves BOTH correctness denominators.
ok = row("(1) A", [True])
two = row("(1) A (2) B", [False, False])
two_empty = {**two, "judgements_correctness": [{"criteria": []}]}
counted = summarize([{**ok, "row_index": 0}, {**two, "row_index": 1}])["metrics"]["Answer correctness (strict)"]["mean"]
dropped = summarize([{**ok, "row_index": 0}, {**two_empty, "row_index": 1}])["metrics"]["Answer correctness (strict)"]["mean"]
results["summarizer_strict_with_failed_row"] = counted
results["summarizer_strict_when_failed_row_has_empty_judgement"] = dropped

# 5. Empty candidate answer gets perfect conciseness.
rb.llm_call_structured = judge_returning([False])
empty_answer = rb.evaluate_row(answering_llm_call=lambda history: rb.AnswerResponse(answer="", references=[]),
                               regulation="r", question="q", ground_truth_answer="a reference answer",
                               correctness_criteria="(1) A", references="Article 6.1")
results["empty_answer_conciseness_ratio"] = empty_answer["answer_conciseness_score"]

# 6. Reference scorer: precision added to an expected HEAD costs half the conciseness axis;
#    the same parent added to an expected LEAF costs nothing.
results["ref_expected_head_plus_leaf"] = compute_ref_scores(["Annex III", "Annex III.5"], ["annex iii"])
results["ref_expected_head_leaf_only"] = compute_ref_scores(["Annex III.5"], ["annex iii"])
results["ref_expected_leaf_plus_head"] = compute_ref_scores(["Article 6", "Article 6.1"], ["article 6.1"])
results["ref_trailing_period"] = compute_ref_scores(["Article 6."], ["article 6"])

# 7. Markdown inflates the whitespace word count used for conciseness.
plain = "Article 6 applies to the system."
markdown = "- **Article 6** applies to the system."
results["words_plain_vs_markdown"] = [len(plain.split()), len(markdown.split())]

out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
for key, value in results.items():
    print(f"{key}: {value}")
