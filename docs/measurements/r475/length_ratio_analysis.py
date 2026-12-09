"""What answer length is best, per question? (reads truncation_probe.jsonl; no live calls)

Answer conciseness on the released formula is ``min(1, reference_words / answer_words)``,
so it only ever rewards a shorter answer. The one thing that limits how short an answer
may be is the criteria: an answer has to be long enough to state every required point.
``truncation_probe.py`` measures that floor per row (W*: the words of the shortest
sentence prefix that passes every criterion the full answer passes). This script

1. reports W* against the reference length, the number of criteria and the question type;
2. scores candidate target rules: an answer written to a target of T words is taken to
   pass what the longest probed prefix of at most ``OVERSHOOT * T`` words passes.

The score is the geometric mean of the three answer axes a length target moves (answer
conciseness, criteria passed, all criteria passed); the other five released axes do not
depend on the target.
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

OVERSHOOT = 1.05  # measured: generated answers land at a median 1.05x the stated target


def load() -> list[dict]:
    rows = L.load_rows()
    probes: dict[int, list[dict]] = {}
    for line in (HERE / "truncation_probe.jsonl").read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec.get("arm", "b") != "b":
            continue
        probes.setdefault(rec["row"], []).append(rec)
    out = []
    for i, rec in sorted(rows.items()):
        steps = sorted(probes.get(i, []), key=lambda p: p["words"])
        if not steps:
            continue
        full = steps[-1]
        base = sum(full["passed"])
        sufficient = next(p for p in steps if all(g or not f for g, f in zip(p["passed"], full["passed"], strict=True)))
        rec.update(L.question_features(rec["question"]))
        rec.update(steps=steps, full_words=full["words"], full_passed=base,
                   w_star=sufficient["words"], n_star=sufficient["n_sentences"], n_full=full["of"])
        out.append(rec)
    return out


def kind(rec: dict) -> str:
    if rec["scenario"]:
        return "scenario"
    if rec["yes_no"]:
        return "yes_no"
    return "open_multi" if rec["qmarks"] >= 2 else "open"


def outcome(rec: dict, target: float) -> tuple[float, float, float]:
    """(conciseness, share of criteria passed, all passed) for an answer of ~target words."""
    words = max(1.0, OVERSHOOT * target)
    reachable = [p for p in rec["steps"] if p["words"] <= words]
    passed = max((sum(p["passed"]) for p in reachable), default=0)
    if words >= rec["full_words"]:
        passed = rec["full_passed"]
    conc = 100 / max(1.0, words / rec["ref_words"])
    return conc, 100 * passed / rec["k"], 100.0 * (passed == rec["k"])


def score(recs: list[dict], rule) -> dict:
    cols = list(zip(*(outcome(r, rule(r)) for r in recs), strict=True))
    conc, loose, strict = (st.mean(c) for c in cols)
    return {"conc": conc, "loose": loose, "strict": strict,
            "geo3": math.exp(sum(math.log(max(x, 1e-9)) for x in (conc, loose, strict)) / 3),
            "words": st.mean(OVERSHOOT * rule(r) for r in recs)}


def main() -> None:
    recs = load()
    gen = [r for r in recs if not r["curated"]]
    cur = [r for r in recs if r["curated"]]
    print(f"rows probed: {len(recs)} ({len(gen)} generated, {len(cur)} prepared)\n")
    print("row  P  k  ref  full  W*  n*/n  W*/ref  W*/k  kind        passed")
    for r in recs:
        print(f"{r['row']:3d}  {'P' if r['curated'] else '-'} {r['k']:2d} {r['ref_words']:4d} {r['full_words']:5d} "
              f"{r['w_star']:4d}  {r['n_star']}/{r['n_full']}  {r['w_star']/r['ref_words']:6.2f} "
              f"{r['w_star']/r['k']:5.1f}  {kind(r):10s}  {r['full_passed']}/{r['k']}")
    for name, group in (("generated", gen), ("prepared", cur)):
        if not group:
            continue
        ws = [r["w_star"] for r in group]
        print(f"\n{name}: W* median {st.median(ws):.0f}, mean {st.mean(ws):.0f}, max {max(ws)}; "
              f"full answer mean {st.mean(r['full_words'] for r in group):.0f}; "
              f"reference mean {st.mean(r['ref_words'] for r in group):.0f}")
        for kd in ("yes_no", "open", "open_multi", "scenario"):
            xs = sorted(r["w_star"] for r in group if kind(r) == kd)
            if xs:
                print(f"  {kd:10s} n={len(xs):2d}  W* {xs}")
        by_k: dict[int, list[int]] = {}
        for r in group:
            by_k.setdefault(r["k"], []).append(r["w_star"])
        print("  by criteria count:", {k: sorted(v) for k, v in sorted(by_k.items())})
    json.dump([{k: v for k, v in r.items() if k not in ("arms", "steps", "reference")} for r in recs],
              open(HERE / "length_ratio_rows.json", "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
