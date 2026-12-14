"""Replay the citation-focus pass over every recorded generated answer, released scorer.

    <bench-venv-python> -I citation_focus_replay.py <benchmark-repo>

Reads every released-runner output under docs/measurements (r475, r476, r477 and the 23 November
sample run), keeps one entry per distinct (row, answer, references) among rows the service answers
with generated text (prepared answers keep their declared references and skip the pass), applies
``focus_citations`` to the recorded references with the row's question, and scores both lists against
the released key with the released ``compute_ref_scores``. The answer text is unchanged, so this is
an exact paired comparison on the three reference axes. Writes ``citation_focus_replay.json``.
"""
from __future__ import annotations

import json
import os
import sys
from math import comb
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")


def sign_test(wins: int, losses: int) -> float:
    n, k = wins + losses, min(wins, losses)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def main() -> None:
    bench = Path(sys.argv[1])
    sys.path.insert(0, str(bench / "src"))
    sys.path.insert(1, str(REPO))
    from ref_scoring import compute_ref_scores  # noqa: PLC0415

    from app.integrations.regenold.citation_focus import focus_citations  # noqa: PLC0415

    prepared = {int(k): v for k, v in json.loads((HERE / "prepared_rows.json").read_text()).items()}
    files = sorted(
        p for d in ("r475", "r476", "r477", "paper_2611_04546/sample_run_2026-11-23")
        for p in (REPO / "docs" / "measurements" / d).glob("*.json")
        if p.name.endswith((".deferred.json", ".judged.json"))
    )
    seen: dict[tuple, dict] = {}
    for path in files:
        try:
            entries = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(entries, list):
            continue
        for e in entries:
            if not isinstance(e, dict) or "candidate_references" not in e:
                continue
            key = [k.strip() for k in str(e.get("references") or "").split(";") if k.strip()]
            row = e["row_index"]
            if not key or prepared.get(row):
                continue
            ident = (row, e["candidate_answer"], tuple(e["candidate_references"]))
            seen.setdefault(ident, {"row": row, "question": e["question"], "key": key, "answer": e["candidate_answer"],
                                    "refs": list(e["candidate_references"]), "files": []})["files"].append(path.name)

    def score(refs, key):
        s = compute_ref_scores(refs, [k.lower() for k in key])
        return {"loose": 100 * s["loose_found_pct"], "strict": 100 * s["strict_found_pct"],
                "conciseness": 100 / (1 + s["strict_extra_pct"])}

    results = []
    for item in seen.values():
        after = focus_citations(item["refs"], item["question"], item["answer"])
        results.append({**item, "after": after, "before_score": score(item["refs"], item["key"]),
                        "after_score": score(after, item["key"])})
    out = {"answers": len(results), "rows": len({r["row"] for r in results}),
           "changed": sum(1 for r in results if r["after"] != r["refs"]), "axes": {}}
    for axis in ("loose", "strict", "conciseness"):
        better = [r for r in results if r["after_score"][axis] > r["before_score"][axis] + 1e-9]
        worse = [r for r in results if r["after_score"][axis] < r["before_score"][axis] - 1e-9]
        out["axes"][axis] = {
            "mean_before": fmean(r["before_score"][axis] for r in results),
            "mean_after": fmean(r["after_score"][axis] for r in results),
            "better": len(better), "worse": len(worse), "sign_test_p": sign_test(len(better), len(worse)),
            "worse_cases": [{"row": r["row"], "key": r["key"], "before": r["refs"], "after": r["after"]} for r in worse],
        }
    out["changes"] = [{"row": r["row"], "key": r["key"], "before": r["refs"], "after": r["after"],
                       "before_score": r["before_score"], "after_score": r["after_score"]}
                      for r in results if r["after"] != r["refs"]]
    (HERE / "citation_focus_replay.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{out['answers']} distinct generated answers on {out['rows']} rows, {out['changed']} changed")
    for axis, a in out["axes"].items():
        print(f"  {axis:12s} {a['mean_before']:6.2f} -> {a['mean_after']:6.2f}  better {a['better']:3d}  worse {a['worse']:3d}  p={a['sign_test_p']:.2g}")
        for w in a["worse_cases"]:
            print(f"      worse: row {w['row']} key {w['key']} {w['before']} -> {w['after']}")


if __name__ == "__main__":
    main()
