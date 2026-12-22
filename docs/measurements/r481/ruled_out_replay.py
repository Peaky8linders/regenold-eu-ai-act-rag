"""Exact paired A/B of ``REGENOLD_GRAIN_RULED_OUT_HEAD`` on recorded answers.

    python ruled_out_replay.py SAMPLE.json OUT.json ANSWERS.jsonl [ANSWERS.jsonl ...]

1. Probe questions: every recorded answer text goes through the route with the switch at 0 and at
   1 (same text, no model call), scored against the probe gold (head level: it can only show that
   nothing is lost).
2. Released questions: the points today's rule calls ruled out, among the references recorded for
   the 279 generated answers of ``docs/measurements/r478/citation_rules_replay.py``, against the
   released key (which has first-level points). Those answers are a check, not a tuning set.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "r478")]
import capture  # noqa: E402
import repeat_report  # noqa: E402

SWITCH = "REGENOLD_GRAIN_RULED_OUT_HEAD"


def main() -> None:
    sample = {r["key"]: r for r in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["rows"]}
    out_path = Path(sys.argv[2]).resolve()
    records = [r for p in sys.argv[3:] for r in repeat_report.load(Path(p)) if r["key"] in sample]
    capture.environment([])
    os.chdir(capture.REPO)
    sys.path.insert(0, str(capture.REPO))
    import citation_rules_replay

    from app.routes.regenold import _head_only_ruled_out
    from evals.harness.easyhard_ab import _score_row
    from evals.harness.probe_set import ProbeRow

    texts = sorted({(r["key"], r[a]["answer"]) for r in records for a in "ABC" if a in r and r[a]["served"] == "primary"})
    wires = {}
    for value in ("0", "1"):
        os.environ[SWITCH] = value
        wires[value] = repeat_report.rewire([(sample[k]["question"], text) for k, text in texts])
    os.environ.pop(SWITCH)
    pairs, changed = [], []
    for (key, text), off, on in zip(texts, wires["0"], wires["1"], strict=True):
        s = sample[key]
        probe = ProbeRow(id=key, source="probe", category="", is_multiturn=False,
                         messages=({"role": "user", "content": s["question"]},),
                         expected_refs=tuple(s["expected_refs"]), expected_keywords=())
        pairs.append((_score_row(probe, text, off), _score_row(probe, text, on)))
        if off != on:
            changed.append({"key": key, "off": off, "on": on, "gold": s["expected_refs"], "answer": text})
    population, keys = citation_rules_replay.population()
    verdicts: Counter = Counter()
    for e in population:
        key = {".".join(k.split(".")[:2]) for k in keys[e["row"]]}
        for ref in e["refs"]:
            if "." in ref and _head_only_ruled_out(ref.split(".")[0], e["answer"]):
                point = ".".join(ref.split(".")[:2])
                verdicts["point in the key" if point in key else
                         "whole provision in the key" if ref.split(".")[0] in key else "not in the key"] += 1
    report = {"texts": len(texts), "probe": repeat_report.compare(pairs), "changed": changed,
              "released_answers": len(population), "released_ruled_out_points": dict(verdicts)}
    out_path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print({k: v for k, v in report.items() if k != "changed"})
    for c in changed:
        print("-", c["key"], c["off"], "->", c["on"], "gold", c["gold"], "|", c["answer"][:170].replace("\n", " "))


if __name__ == "__main__":
    main()
