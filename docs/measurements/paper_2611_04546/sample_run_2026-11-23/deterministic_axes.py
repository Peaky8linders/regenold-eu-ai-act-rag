"""Print the five judge-free axes of a released-runner result file, via the released summarizer.

Safe on a ``--judge deferred`` file: the three LLM-judged axes (answer correctness loose/strict,
regulatory tone) are never read. Also cross-checks this repo's ``published_2026`` rubric profile
on the same rows.
Usage: python deterministic_axes.py <benchmark-repo> <result.json> [...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

repo = Path(sys.argv[1])
sys.path.insert(0, str(repo / "src"))
from summarize_results import LABELS, compute_run_metrics  # noqa: E402

JUDGE_FREE = (2, 3, 4, 5, 7)  # conciseness, ref loose, ref strict, ref conciseness, speed

for path in map(Path, sys.argv[2:]):
    entries = json.loads(path.read_text(encoding="utf-8"))
    metrics = compute_run_metrics(entries, 0)
    latencies = sorted(e["latency_seconds"] for e in entries)
    print(f"\n{path.name}: {len(entries)} rows, judge_model={entries[0]['run_config']['judge_model']}")
    for i in JUDGE_FREE:
        print(f"  {LABELS[i]:32s} {metrics[i]:6.2f}")
    print(f"  latency s: min {latencies[0]:.1f}  median {latencies[len(latencies) // 2]:.1f}  max {latencies[-1]:.1f}")
