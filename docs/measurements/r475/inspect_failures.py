"""List what each arm got wrong on a judged pair of files, row by row.

    python inspect_failures.py <a.judged.json> <b.judged.json> [--full ROW ...]

For every row where either arm fails a criterion, misses an expected reference at the first
sublevel, or cites extras: the question, both arms' lengths against the reference, the failed
criteria with the judge's reason, and the references. ``--full`` prints both answers for rows.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def summary(entry: dict) -> dict:
    judgement = entry["judgements_correctness"][0]["criteria"]
    failed = [(text, verdict["consideration"]) for text, verdict in zip(entry["criteria"], judgement, strict=False) if not verdict["passed"]]
    return {
        "words": len(entry["candidate_answer"].split()), "ref_words": len(entry["ground_truth_answer"].split()),
        "failed": failed, "n_criteria": len(entry["criteria"]), "refs": entry["candidate_references"],
        "expected": entry["references"], "strict": entry.get("strict_found_pct"), "extra": entry.get("strict_extra_pct"),
        "latency": entry["latency_seconds"],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("arm_a", type=Path)
    parser.add_argument("arm_b", type=Path)
    parser.add_argument("--full", type=int, nargs="*", default=[])
    args = parser.parse_args()
    a = {e["row_index"]: e for e in json.loads(args.arm_a.read_text(encoding="utf-8"))}
    b = {e["row_index"]: e for e in json.loads(args.arm_b.read_text(encoding="utf-8"))}
    for row in sorted(set(a) & set(b)):
        sa, sb = summary(a[row]), summary(b[row])
        interesting = sa["failed"] or sb["failed"] or (sa["strict"] is not None and (sa["strict"] < 1 or sb["strict"] < 1 or sa["extra"] or sb["extra"]))
        if not interesting and row not in args.full:
            continue
        print(f"\n=== row {row} | reference {sa['ref_words']} words | expected refs: {sa['expected'] or '(none)'}")
        print(f"Q: {a[row]['question'][:260]}")
        for name, s in (("A", sa), ("B", sb)):
            print(f"  {name}: {s['words']:3d} words, {s['latency']:.0f}s, criteria failed {len(s['failed'])}/{s['n_criteria']}, "
                  f"refs {s['refs']} (strict found {s['strict']}, extra {s['extra']})")
            for text, reason in s["failed"]:
                print(f"     FAILED [{text}] :: {reason[:330]}")
        if row in args.full:
            print(f"  A ANSWER: {a[row]['candidate_answer']}")
            print(f"  B ANSWER: {b[row]['candidate_answer']}")
            print(f"  REFERENCE: {a[row]['ground_truth_answer']}")


if __name__ == "__main__":
    main()
