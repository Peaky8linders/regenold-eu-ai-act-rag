"""Which stated length is best for each question shape? (arithmetic on the released key)

Inputs, both measured:
* answer conciseness is ``min(1, reference_words / answer_words)``, and generated answers
  land at 1.05x the stated target (``length_ratio_analysis.py``);
* an answer loses a required point when it has fewer than about WORDS_PER_POINT words per
  criterion (``dose_analysis.py``: every loss on the 36 generated rows was below 12).

For each shape this scans targets and scores every released row of that shape: its
conciseness at that target, minus the cost of a lost criterion when the target is under
the floor for that row's criteria count. The weights are the geometric mean's own
leverage at our operating point (overall 87; conciseness 77, criteria 97, all-criteria
95): 0.141, 0.112 and 0.114 points of overall per point of each axis.

    python target_table_fit.py RELEASED_ROWS.json
"""
from __future__ import annotations

import ast
import json
import os
import statistics as st
import sys
from pathlib import Path

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

OVERSHOOT = 1.05
W_CONC, W_LOOSE, W_STRICT = 0.141, 0.112, 0.114
SHAPES = [("verdict", 1), ("verdict", 2), ("verdict", 3), ("open", 1), ("open", 2), ("open", 3)]


def load(path: str) -> list[dict]:
    from app.engines import answer_need as an

    out = []
    for r in json.load(open(path, encoding="utf-8")):
        crit = r["criteria"] if isinstance(r["criteria"], list) else ast.literal_eval(r["criteria"])
        lead, asks = an.ask_shape(r["question"])
        out.append({"row": int(r["row"]), "R": len(r["answer"].split()), "k": len(crit),
                    "shape": (lead, min(3, asks)), "list": bool(an.answer_need(r["question"]).asks_list)})
    return out


def row_value(rec: dict, target: float, per_point: float) -> float:
    """Contribution to the overall score (x number of rows), up to a constant."""
    words = OVERSHOOT * target
    value = W_CONC * 100 / max(1.0, words / rec["R"])
    if words < per_point * rec["k"]:  # one criterion lost
        value -= W_LOOSE * 100 / rec["k"] + W_STRICT * 100
    return value


def best_target(rows: list[dict], per_point: float, bonus=lambda r: 0) -> tuple[int, float]:
    grid = range(12, 151, 2)
    scored = [(st.mean(row_value(r, t + bonus(r), per_point) for r in rows), -t, t) for t in grid]
    top = max(scored)
    return top[2], top[0]


def main() -> None:
    recs = load(sys.argv[1])
    for per_point in (10, 12, 14):
        print(f"\nfloor {per_point} words per criterion")
        for shape in SHAPES:
            rows = [r for r in recs if r["shape"] == shape]
            target, _ = best_target(rows, per_point)
            # leave-one-out: the target chosen without each row, scored on that row
            loo = [best_target([x for x in rows if x is not r], per_point)[0] for r in rows]
            conc = st.mean(100 / max(1.0, OVERSHOOT * target / r["R"]) for r in rows)
            short = sum(1 for r in rows if OVERSHOOT * target < per_point * r["k"])
            print(f"  {shape[0]:7s} {shape[1]}  n={len(rows):2d}  best target {target:3d}  "
                  f"(leave-one-out {min(loo)}-{max(loo)})  conciseness {conc:5.1f}  rows under floor {short}")
    print("\nlist asks within each shape (reference words, criteria):")
    for shape in SHAPES:
        rows = [r for r in recs if r["shape"] == shape]
        for flag in (False, True):
            g = [r for r in rows if r["list"] == flag]
            if g:
                print(f"  {shape[0]:7s} {shape[1]} list={int(flag)} n={len(g):2d} reference median {st.median(r['R'] for r in g):5.1f} "
                      f"criteria mean {st.mean(r['k'] for r in g):.2f}")


if __name__ == "__main__":
    main()
