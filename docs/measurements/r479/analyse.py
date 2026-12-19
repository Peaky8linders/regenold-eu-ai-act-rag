"""R479 analysis: the fresh rows on their own, the repeat rows paired with R477's recorded run.

    python analyse.py            (needs live.judged.json and ../r478/base.judged.json)

Writes live.fresh.judged.json and live.repeat.judged.json (so ../r475/analyse_ab.py can pair the
second with ../r478/base.judged.json) and prints, per set, the released axes with a 95% interval
for the share of rows passing every criterion (Clopper-Pearson), every failed criterion, and the
generated-answer latency.
"""
from __future__ import annotations

import json
from math import comb
from pathlib import Path
from statistics import fmean, median

HERE = Path(__file__).resolve().parent
FRESH = [0, 1, 17, 18, 20, 22, 26, 34, 35, 41, 42, 45, 47, 51, 53, 60, 62, 65, 67, 71, 76, 77, 79, 84, 85, 96, 97,
         101, 102, 107]


def clopper(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """Exact binomial interval by bisection (no scipy here)."""
    def tail_ge(p: float) -> float:
        return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))

    def tail_le(p: float) -> float:
        return sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(0, k + 1))

    def solve(f, target: float, rising: bool) -> float:
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            if (f(mid) < target) == rising:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    low = 0.0 if k == 0 else solve(tail_ge, alpha / 2, True)
    high = 1.0 if k == n else solve(tail_le, alpha / 2, False)
    return 100 * low, 100 * high


def crit(e: dict) -> list[dict]:
    return [c for j in e["judgements_correctness"] for c in j["criteria"]]


def report(name: str, entries: list[dict], prepared: dict[int, object]) -> None:
    judged = [e for e in entries if crit(e)]
    full = [e for e in judged if all(c["passed"] for c in crit(e))]
    lo, hi = clopper(len(full), len(judged))
    keyed = [e for e in entries if e.get("strict_found_pct") is not None]
    tone = [all(t["appropriateness_passed"] and t["clarity_passed"] for t in e["judgements_tone"]) for e in entries]
    gen = [e["latency_seconds"] for e in entries if not prepared.get(e["row_index"])]
    print(f"== {name}: {len(entries)} rows")
    print(f"   all criteria passed {len(full)}/{len(judged)} = {100 * len(full) / len(judged):.1f}% (95% CI {lo:.0f}-{hi:.0f}%)"
          f" | criteria {100 * fmean(fmean(float(c['passed']) for c in crit(e)) for e in judged):.1f}"
          f" | tone {100 * fmean(tone):.1f}")
    print(f"   answer conciseness {fmean(100 / max(1.0, e['answer_conciseness_score']) for e in entries):.1f}"
          f" | references n={len(keyed)} loose {100 * fmean(e['loose_found_pct'] for e in keyed):.1f}"
          f" strict {100 * fmean(e['strict_found_pct'] for e in keyed):.1f}"
          f" conciseness {fmean(100 / (1 + e['strict_extra_pct']) for e in keyed):.1f}"
          f" | speed {fmean(max(0.0, 100 - e['latency_seconds']) for e in entries):.1f}"
          f" | generated median {median(gen):.1f}s")
    for e, ok in zip(entries, tone, strict=True):
        bad = [c for c in crit(e) if not c["passed"]]
        if bad or not ok:
            print(f"   row {e['row_index']:3d} " + "; ".join(f"FAIL {c['criterion'][:90]!r}" for c in bad)
                  + ("" if ok else " TONE"))


def main() -> None:
    prepared = {int(k): v for k, v in json.loads((HERE.parent / "r477/prepared_rows.json").read_text()).items()}
    live = {e["row_index"]: e for e in json.loads((HERE / "live.judged.json").read_text(encoding="utf-8"))}
    fresh = [live[r] for r in FRESH]
    repeat = [live[r] for r in sorted(set(live) - set(FRESH))]
    for name, part in (("fresh", fresh), ("repeat", repeat)):
        (HERE / f"live.{name}.judged.json").write_text(json.dumps(part, indent=1, ensure_ascii=False), encoding="utf-8")
    base = json.loads((HERE.parent / "r478/base.judged.json").read_text(encoding="utf-8"))
    report("repeat rows, R477 code (14 December)", sorted(base, key=lambda e: e["row_index"]), prepared)
    report("repeat rows, merged code (live, complete draw)", repeat, prepared)
    report("fresh rows, merged code (out of sample)", fresh, prepared)
    report("all 70 rows, merged code", fresh + repeat, prepared)


if __name__ == "__main__":
    main()
