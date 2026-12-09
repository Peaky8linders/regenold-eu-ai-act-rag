"""Summarize judged result files with the RELEASED summarizer and with this repo's
``published_2026`` summarizer, compare them metric by metric, and list judged failures.

Run from the repo root with this repo's venv:
    REGENOLD_SKIP_DOTENV=1 python cross_check.py <benchmark-repo> <judged.json> [...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
bench = Path(sys.argv[1])
sys.path.insert(0, str(REPO))
sys.path.insert(1, str(bench / "src"))
import summarize_results as released  # noqa: E402

from evals.official.rubric import summarize_published_runs  # noqa: E402

for path in map(Path, sys.argv[2:]):
    entries = json.loads(path.read_text(encoding="utf-8"))
    ours_note = ""
    try:
        ours = summarize_published_runs(entries)
    except Exception as exc:  # noqa: BLE001
        ours, ours_note = None, f"{type(exc).__name__}: {exc}"
    rel = released.summarize(entries)
    cfg = entries[0]["run_config"]
    print(f"\n=== {path.name}: {rel['rows']} rows, {rel['judge_runs']} judge runs, judge={cfg['judge_model']}")
    worst = 0.0
    for label, metric in [*rel["metrics"].items(), ("Overall", rel["overall"])]:
        mine = None
        if ours is not None:
            mine = ours["overall"] if label == "Overall" else ours["metrics"].get(label)
        rng = f"[{metric['min']:.2f}, {metric['max']:.2f}]" if metric["mean"] is not None else ""
        delta = ""
        if mine and metric["mean"] is not None and mine["mean"] is not None:
            d = mine["mean"] - metric["mean"]
            worst = max(worst, abs(d))
            delta = f"ours {mine['mean']:6.2f} (d {d:+.4f})"
        value = f"{metric['mean']:6.2f}" if metric["mean"] is not None else "   n/a"
        print(f"  {label:32s} {value} {rng:18s} {delta}")
    print(f"  published_2026 vs released: max |delta| = {worst:.6f}" if ours else f"  published_2026 summarizer: {ours_note}")
    for e in sorted(entries, key=lambda e: e["row_index"]):
        fails = sorted({c["criterion"] for j in e["judgements_correctness"] for c in j["criteria"] if not c["passed"]})
        tone = [j["appropriateness_passed"] and j["clarity_passed"] for j in e["judgements_tone"]]
        runs = [sum(c["passed"] for c in j["criteria"]) for j in e["judgements_correctness"]]
        if fails or not all(tone) or e["judgement_discrepancies_correctness"]:
            print(f"  row {e['row_index']:3d} passed/run {runs} of {len(e['criteria'])} | tone {tone} | failed: {fails}")
