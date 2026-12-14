"""RESERVE against the RELEASED key: turn-1 references vs pushback references, same draw.

    python reserve_released_check.py <benchmark-repo> <released_keys.json>

``released_keys.json`` is the workbook's rows as ``[{"row", "question", "key"}]`` (pandas is in the
benchmark's environment, not this one).

Uses reserve_replay's populations and its shipped fire decision (``why_not``). For every recorded
hard row where RESERVE would fire, the pushback turn's recorded references (what shipped) and the
turn-1 references (what RESERVE would re-serve) are scored with the released ``compute_ref_scores``
against the released key. Rows are matched to the workbook by question text. Paired within a draw.
"""
from __future__ import annotations

import json
import re
import sys
from math import comb
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2]))
import reserve_replay as rr  # noqa: E402


def sign(w: int, l: int) -> float:
    n, k = w + l, min(w, l)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def norm(q: str) -> str:
    return re.sub(r"\W+", " ", q).strip().lower()


def main() -> None:
    bench, rows = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    sys.path.insert(0, str(bench / "src"))
    from ref_scoring import compute_ref_scores  # noqa: PLC0415

    key_by_q = {norm(r["question"]): (r["row"], r["key"]) for r in rows}
    pairs, unmatched, fired = [], 0, 0
    for name, files in rr.POPS.items():
        for fname in files:
            path = rr.DEFAULT_RESULTS / fname
            if not path.exists():
                continue
            for row in rr.load_capture(path):
                if rr.why_not(row):
                    continue
                fired += 1
                hit = key_by_q.get(norm(str(row.get("question") or "")))
                if not hit:
                    unmatched += 1
                    continue
                idx, key = hit
                if not key:
                    continue
                base = [str(x) for x in (row.get("pred_refs") or row.get("references") or [])]
                res = [str(x) for x in (row.get("turn1_refs") or [])]
                def sc(refs):
                    s = compute_ref_scores(refs, key)
                    return (100 * s["loose_found_pct"], 100 * s["strict_found_pct"], 100 / (1 + s["strict_extra_pct"]))
                pairs.append({"pool": name, "row": idx, "b": sc(base), "r": sc(res)})
    out = {"fired_rows": fired, "unmatched_questions": unmatched, "keyed_pairs": len(pairs), "axes": {}}
    for i, axis in enumerate(("loose_found", "strict_found", "ref_conciseness")):
        w = sum(1 for p in pairs if p["r"][i] > p["b"][i] + 1e-9)
        l = sum(1 for p in pairs if p["r"][i] < p["b"][i] - 1e-9)
        out["axes"][axis] = {"pushback_as_shipped": round(fmean(p["b"][i] for p in pairs), 2),
                             "reserve": round(fmean(p["r"][i] for p in pairs), 2),
                             "reserve_better": w, "reserve_worse": l, "p": sign(w, l)}
    print(json.dumps(out, indent=1))
    (HERE / "reserve_released_check.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
