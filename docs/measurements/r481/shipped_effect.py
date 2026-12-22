"""What this branch changes by default, on the live answers drawn with today's prompt (arm A).

    python shipped_effect.py SAMPLE.json OUT.json ANSWERS.jsonl [ANSWERS.jsonl ...]

Each answer text goes through the route with the two reference switches off (``main``) and on (the
default). Same text, so every difference is the switches.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import capture  # noqa: E402
import repeat_report  # noqa: E402

SWITCHES = ("REGENOLD_RESTORE_NAMED_ANCHORS", "REGENOLD_GRAIN_RULED_OUT_HEAD")


def main() -> None:
    sample = {r["key"]: r for r in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["rows"]}
    out_path = Path(sys.argv[2]).resolve()
    texts = [(r["key"], r["A"]["answer"]) for p in sys.argv[3:] for r in repeat_report.load(Path(p))
             if r["key"] in sample and r["A"]["served"] == "primary"]
    capture.environment([])
    os.chdir(capture.REPO)
    sys.path.insert(0, str(capture.REPO))
    from evals.harness.easyhard_ab import _score_row
    from evals.harness.probe_set import ProbeRow

    wires = {}
    for value in ("0", "1"):
        os.environ.update(dict.fromkeys(SWITCHES, value))
        wires[value] = repeat_report.rewire([(sample[k]["question"], t) for k, t in texts])
    pairs, changed = [], []
    for (key, text), off, on in zip(texts, wires["0"], wires["1"], strict=True):
        s = sample[key]
        probe = ProbeRow(id=key, source="probe", category="", is_multiturn=False,
                         messages=({"role": "user", "content": s["question"]},),
                         expected_refs=tuple(s["expected_refs"]), expected_keywords=())
        pairs.append((_score_row(probe, text, off), _score_row(probe, text, on)))
        if off != on:
            changed.append({"key": key, "main": off, "branch": on, "gold": s["expected_refs"]})
    report = {"answers": len(texts), "scores": repeat_report.compare(pairs), "changed": changed}
    out_path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(report["answers"], report["scores"], len(changed))
    for c in changed:
        print("-", c["key"], c["main"], "->", c["branch"], "| gold", c["gold"])


if __name__ == "__main__":
    main()
