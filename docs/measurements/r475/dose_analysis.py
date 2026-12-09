"""Per-question length floor from generated answers at four stated-length levels.

Levels, on the same generated rows: ``A`` (shipped targets, about 120 words), ``B``
(``released`` profile), and ``dose.<label>.jsonl`` files written by ``dose_response.py``
(the ``released`` targets times a scale). Every answer was judged with the released
correctness prompt (one judgement, ``claude-sonnet-5-5``).

For each row: the fewest words at which the answer passes as many criteria as the best
level does (its floor). Then, per question shape (``answer_need.ask_shape``), the floors
and what each level scored. No live calls.
"""
from __future__ import annotations

import json
import math
import statistics as st
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import length_ratio_data as L  # noqa: E402


def load() -> list[dict]:
    from app.engines.answer_need import ask_shape

    rows = L.load_rows()
    full: dict[tuple[int, str], dict] = {}
    for line in (HERE / "truncation_probe.jsonl").read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["n_sentences"] == rec["of"]:
            full[(rec["row"], rec.get("arm", "b"))] = rec
    doses: dict[str, dict[int, dict]] = {}
    for path in sorted(HERE.glob("dose.*.jsonl")):
        label = path.name.split(".")[1]
        doses[label] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if "passed" in rec:
                doses[label][rec["row"]] = rec
    out = []
    for i, rec in sorted(rows.items()):
        if rec["curated"]:
            continue
        levels = {}
        for arm in ("a", "b"):
            if (i, arm) in full:
                levels[arm.upper()] = {"words": full[(i, arm)]["words"], "passed": sum(full[(i, arm)]["passed"])}
        for label, by_row in doses.items():
            if i in by_row:
                levels[label] = {"words": by_row[i]["words"], "passed": sum(by_row[i]["passed"])}
        lead, asks = ask_shape(rec["question"])
        best = max(v["passed"] for v in levels.values())
        floor = min(v["words"] for v in levels.values() if v["passed"] == best)
        out.append({"row": i, "k": rec["k"], "ref_words": rec["ref_words"], "lead": lead,
                    "asks": min(3, asks), "levels": levels, "best": best, "floor": floor})
    return out


def axes(recs: list[dict], level: str) -> dict | None:
    rows = [r for r in recs if level in r["levels"]]
    if not rows:
        return None
    conc = st.mean(100 / max(1.0, r["levels"][level]["words"] / r["ref_words"]) for r in rows)
    loose = st.mean(100 * r["levels"][level]["passed"] / r["k"] for r in rows)
    strict = st.mean(100.0 * (r["levels"][level]["passed"] == r["k"]) for r in rows)
    return {"n": len(rows), "words": st.mean(r["levels"][level]["words"] for r in rows), "conc": conc,
            "loose": loose, "strict": strict, "geo3": math.exp(sum(math.log(max(x, 1e-9)) for x in (conc, loose, strict)) / 3)}


def main() -> None:
    recs = load()
    labels = sorted({k for r in recs for k in r["levels"]}, key=lambda s: (s not in "AB", s))
    # a level that was stopped early is shown per row but left out of the summaries
    complete = [lv for lv in labels if all(lv in r["levels"] for r in recs)]
    common = recs
    print(f"generated rows: {len(recs)}; levels: {labels}; complete levels: {complete}\n")
    print("row  shape        k  ref  " + "  ".join(f"{lv:>10s}" for lv in labels) + "   floor")
    for r in recs:
        cells = "  ".join(
            f"{r['levels'][lv]['words']:4d}w {r['levels'][lv]['passed']}/{r['k']}" if lv in r["levels"] else " " * 10
            for lv in labels)
        print(f"{r['row']:3d}  {r['lead']:7s} {r['asks']}  {r['k']:2d} {r['ref_words']:4d}  {cells}   {r['floor']:4d}")
    print("\nall generated rows, complete levels:")
    for lv in complete:
        a = axes(common, lv)
        print(f"  {lv:6s} n={a['n']:2d} words {a['words']:5.1f}  conciseness {a['conc']:5.1f}  criteria {a['loose']:5.1f}  "
              f"all-criteria {a['strict']:5.1f}  geomean {a['geo3']:5.1f}")
    print("\nby shape (floor = fewest words that pass as many criteria as the best level):")
    for key in sorted({(r["lead"], r["asks"]) for r in common}):
        group = [r for r in common if (r["lead"], r["asks"]) == key]
        floors = sorted(r["floor"] for r in group)
        print(f"  {key[0]:7s} {key[1]}  n={len(group):2d}  floors {floors}  references {sorted(r['ref_words'] for r in group)}")
        for lv in complete:
            a = axes(group, lv)
            print(f"      {lv:6s} words {a['words']:5.1f}  conciseness {a['conc']:5.1f}  criteria {a['loose']:5.1f}  all {a['strict']:5.1f}")
    print()
    print("words per criterion against a lost criterion (every level but A; lost = fewer than the row's best):")
    cells = [(v["words"] / r["k"], v["passed"] < r["best"])
             for r in recs for name, v in r["levels"].items() if name != "A"]
    for low, high in ((0, 8), (8, 12), (12, 16), (16, 24), (24, 10_000)):
        inside = [lost for wpc, lost in cells if low <= wpc < high]
        label = f"{low}-{high}" if high < 10_000 else f"{low}+"
        print(f"  {label:>6s} words per criterion: {len(inside):3d} answers, {sum(inside)} lost a criterion")
    json.dump(recs, open(HERE / "dose_rows.json", "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
