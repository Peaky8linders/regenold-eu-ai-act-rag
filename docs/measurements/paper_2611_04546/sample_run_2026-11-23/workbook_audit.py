"""Audit the released workbook against the released runner's own parsing rules.

Usage: python workbook_audit.py <benchmark-repo> <out.json>
Imports the runner's extract_numbered_correctness_criteria and ref_scoring unchanged.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

repo = Path(sys.argv[1])
out = Path(sys.argv[2])
sys.path.insert(0, str(repo / "src"))

import pandas as pd  # noqa: E402

# Import the runner's extractor without triggering its litellm import side effects twice.
import run_benchmark as rb  # noqa: E402
from ref_scoring import REFERENCE_RE, _normalize_reference, compute_ref_scores  # noqa: E402

wb = repo / "data" / "ai_act" / "2026-05-11-regenold_challenge_v01_01.xlsx"
df = pd.read_excel(wb).fillna("")
report = {"columns": list(df.columns), "rows": len(df)}

# --- regulation column
report["regulation_values"] = Counter(str(v) for v in df["Regulation (with version or date)"]).most_common()

# --- criteria: released regex vs leading-number structure
NUM = re.compile(r"\(\d+\)")
crit_rows = []
for idx, row in df.iterrows():
    text = str(row["Correctness criteria"])
    released = rb.extract_numbered_correctness_criteria(text)
    # "Authored" numbering = markers that start a line (or the string), the way the workbook enumerates.
    authored_markers = re.findall(r"(?:^|\n)\s*\((\d+)\)", text)
    inline = [m.group(0) for m in re.finditer(r"(?<=[A-Za-z0-9\]])\(\d+\)", text)]  # e.g. 'Article 6(3)'
    crit_rows.append({
        "row": int(idx),
        "released_count": len(released),
        "authored_count": len(authored_markers),
        "authored_numbers": authored_markers,
        "inline_paren_numbers": inline,
        "released": released,
        "raw": text,
    })
report["criteria_total_released"] = sum(r["released_count"] for r in crit_rows)
report["criteria_total_authored"] = sum(r["authored_count"] for r in crit_rows)
report["criteria_mismatch_rows"] = [r for r in crit_rows if r["released_count"] != r["authored_count"]]
report["criteria_zero_rows"] = [r["row"] for r in crit_rows if r["released_count"] == 0]
report["criteria_count_hist_released"] = Counter(r["released_count"] for r in crit_rows).most_common()
report["criteria_count_hist_authored"] = Counter(r["authored_count"] for r in crit_rows).most_common()
report["criteria_numbering_gaps"] = [
    {"row": r["row"], "numbers": r["authored_numbers"]}
    for r in crit_rows
    if r["authored_numbers"] and [int(n) for n in r["authored_numbers"]] != list(range(1, len(r["authored_numbers"]) + 1))
]

# --- references
ref_rows = []
for idx, row in df.iterrows():
    raw = str(row["References (Article, Annex)"])
    parts = [p.strip() for p in raw.split(";") if p.strip()]
    nonmatching = [p for p in parts if not REFERENCE_RE.match(p.strip().lower())]
    odd_base = [p for p in parts if REFERENCE_RE.match(p.strip().lower()) and re.search(r"[(),]", p)]
    heads = [_normalize_reference(p, keep_sublevel=False) for p in parts]
    stricts = [_normalize_reference(p, keep_sublevel=True) for p in parts]
    parent_and_child = sorted({h for h in heads if h in stricts and any(s.startswith(h + ".") for s in stricts)})
    # Self-score: citing exactly the expected list must score 100/100/100.
    self_scores = compute_ref_scores(parts, [p.lower() for p in parts]) if parts else None
    ref_rows.append({
        "row": int(idx), "raw": raw, "parts": parts, "nonmatching_regex": nonmatching,
        "regex_match_but_odd_chars": odd_base, "has_comma": "," in raw,
        "parent_and_child_expected": parent_and_child, "self_scores": self_scores,
    })
report["ref_rows_with_refs"] = sum(1 for r in ref_rows if r["parts"])
report["ref_rows_without_refs"] = [r["row"] for r in ref_rows if not r["parts"]]
report["ref_nonmatching"] = [r for r in ref_rows if r["nonmatching_regex"] or r["regex_match_but_odd_chars"] or r["has_comma"]]
report["ref_parent_and_child"] = [{"row": r["row"], "parts": r["parts"], "dup_heads": r["parent_and_child_expected"], "self_scores": r["self_scores"]} for r in ref_rows if r["parent_and_child_expected"]]
report["ref_self_score_not_perfect"] = [
    {"row": r["row"], "parts": r["parts"], "self_scores": r["self_scores"]}
    for r in ref_rows
    if r["self_scores"] and (r["self_scores"]["strict_found_pct"] != 1.0 or r["self_scores"]["strict_extra_pct"] != 0.0 or r["self_scores"]["loose_found_pct"] != 1.0)
]
ref_counts = [len(r["parts"]) for r in ref_rows if r["parts"]]
report["refs_per_row_mean"] = sum(ref_counts) / len(ref_counts)
report["refs_kind_counts"] = Counter(("sub" if REFERENCE_RE.match(p.lower()) and REFERENCE_RE.match(p.lower()).group("sub") else "head") for r in ref_rows for p in r["parts"]).most_common()

# --- reference answers
words = [len(str(a).split()) for a in df["Answer"]]
report["answer_empty_rows"] = [int(i) for i, a in enumerate(df["Answer"]) if not str(a).strip()]
report["answer_words"] = {"min": min(words), "max": max(words), "mean": sum(words) / len(words), "median": sorted(words)[len(words) // 2]}
report["answer_short_rows"] = [{"row": i, "words": w, "answer": str(df["Answer"][i])[:160]} for i, w in enumerate(words) if w <= 12]

# --- questions
qs = [str(q).strip() for q in df["Question"]]
report["duplicate_questions"] = [q for q, c in Counter(qs).items() if c > 1]
report["difficulty"] = Counter(str(v) for v in df.get("Difficulty", [])).most_common() if "Difficulty" in df.columns else None

out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
print("rows", report["rows"], "| columns", report["columns"])
print("regulation values:", report["regulation_values"])
print("criteria released/authored:", report["criteria_total_released"], "/", report["criteria_total_authored"],
      "| mismatch rows:", len(report["criteria_mismatch_rows"]), "| zero rows:", report["criteria_zero_rows"])
print("criteria hist released:", report["criteria_count_hist_released"], "| authored:", report["criteria_count_hist_authored"])
print("numbering gaps:", report["criteria_numbering_gaps"])
print("rows with refs:", report["ref_rows_with_refs"], "| without:", report["ref_rows_without_refs"])
print("non-canonical expected refs:", [(r["row"], r["raw"]) for r in report["ref_nonmatching"]])
print("parent+child expected:", [(r["row"], r["parts"], r["self_scores"]) for r in report["ref_parent_and_child"]])
print("self-score not perfect:", report["ref_self_score_not_perfect"])
print("refs/row:", round(report["refs_per_row_mean"], 3), report["refs_kind_counts"])
print("answers:", report["answer_words"], "| empty:", report["answer_empty_rows"], "| short:", [(r["row"], r["words"]) for r in report["answer_short_rows"]])
print("duplicate questions:", report["duplicate_questions"], "| difficulty:", report["difficulty"])
