"""Paired comparison of two judged released-runner files (arm A, arm B), per PROTOCOL.md.

    python analyse_ab.py <benchmark-repo> <a.judged.json> <b.judged.json> [--out result.json]

Scores come from the released ``summarize_results``. Per row, B is compared with A on each
outcome; unequal rows feed a two-sided exact sign test. Exit codes: 0 analysed, 2 void.
"""
from __future__ import annotations

import argparse
import json
import sys
from math import comb
from pathlib import Path
from statistics import fmean


def sign_test(wins: int, losses: int) -> float:
    n, k = wins + losses, min(wins, losses)
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def row_outcomes(entry: dict) -> dict:
    judgements = entry["judgements_correctness"]
    passed = [fmean(1.0 if c["passed"] else 0.0 for c in j["criteria"]) for j in judgements if j["criteria"]]
    strict = [1.0 if all(c["passed"] for c in j["criteria"]) else 0.0 for j in judgements if j["criteria"]]
    out = {
        "answer_conciseness": 100 / max(1.0, entry["answer_conciseness_score"]),
        "criteria_passed": 100 * fmean(passed) if passed else None,
        "all_criteria_passed": 100 * fmean(strict) if strict else None,
        "speed": max(0.0, 100 - entry["latency_seconds"]),
        "answer_words": float(len(entry["candidate_answer"].split())),
        "references_cited": float(len(entry["candidate_references"])),
    }
    if entry.get("strict_found_pct") is not None:
        out["reference_head_found"] = 100 * entry["loose_found_pct"]
        out["reference_sublevel_found"] = 100 * entry["strict_found_pct"]
        out["reference_conciseness"] = 100 / (1 + entry["strict_extra_pct"])
    return out


HIGHER_IS_BETTER = {"answer_words": False, "references_cited": False}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("benchmark", type=Path)
    parser.add_argument("arm_a", type=Path)
    parser.add_argument("arm_b", type=Path)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    sys.path.insert(0, str(args.benchmark / "src"))
    from summarize_results import summarize  # noqa: PLC0415

    a = {e["row_index"]: e for e in json.loads(args.arm_a.read_text(encoding="utf-8"))}
    b = {e["row_index"]: e for e in json.loads(args.arm_b.read_text(encoding="utf-8"))}
    void = []
    if set(a) != set(b):
        void.append(f"row sets differ: only A {sorted(set(a) - set(b))}, only B {sorted(set(b) - set(a))}")
    judges = {e["run_config"]["judge_model"] for e in (*a.values(), *b.values())}
    if len(judges) != 1 or "deferred/none" in judges:
        void.append(f"judge not uniform or deferred: {sorted(judges)}")
    rows = sorted(set(a) & set(b))
    identical = [r for r in rows if a[r]["candidate_answer"] == b[r]["candidate_answer"]]
    if rows and len(identical) == len(rows):
        void.append("arms identical: every answer is byte-identical between the two files")

    result = {"rows": len(rows), "judge": sorted(judges), "identical_answers": identical, "void": void, "outcomes": {}}
    if not void:
        result["summary_a"] = summarize(list(a.values()))
        result["summary_b"] = summarize(list(b.values()))
        per_row = {r: (row_outcomes(a[r]), row_outcomes(b[r])) for r in rows}
        for name in ("answer_conciseness", "criteria_passed", "all_criteria_passed", "reference_head_found",
                     "reference_sublevel_found", "reference_conciseness", "speed", "answer_words", "references_cited"):
            pairs = [(r, oa[name], ob[name]) for r, (oa, ob) in per_row.items() if oa.get(name) is not None and ob.get(name) is not None]
            sign = 1 if HIGHER_IS_BETTER.get(name, True) else -1
            better = [r for r, x, y in pairs if sign * (y - x) > 1e-9]
            worse = [r for r, x, y in pairs if sign * (y - x) < -1e-9]
            result["outcomes"][name] = {
                "n": len(pairs), "mean_a": fmean(x for _, x, _ in pairs), "mean_b": fmean(y for _, _, y in pairs),
                "mean_difference": fmean(y - x for _, x, y in pairs), "b_better": len(better), "b_worse": len(worse),
                "equal": len(pairs) - len(better) - len(worse), "sign_test_p": sign_test(len(better), len(worse)),
                "rows_b_worse": worse,
            }
    if args.out:
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"{args.arm_a.name} vs {args.arm_b.name}: {len(rows)} paired rows, judge {sorted(judges)}")
    if void:
        for reason in void:
            print("VOID:", reason)
        return 2
    print(f"{'outcome':26s} {'A':>7s} {'B':>7s} {'B-A':>7s}  better/worse/equal   sign p   rows where B is worse")
    for name, o in result["outcomes"].items():
        print(f"{name:26s} {o['mean_a']:7.1f} {o['mean_b']:7.1f} {o['mean_difference']:+7.1f}  "
              f"{o['b_better']:3d}/{o['b_worse']:3d}/{o['equal']:3d}        {o['sign_test_p']:.4f}   {o['rows_b_worse'][:12]}")
    for arm, key in (("A", "summary_a"), ("B", "summary_b")):
        s = result[key]
        print(f"released overall, arm {arm}: {s['overall']['mean']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
