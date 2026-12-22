"""Exact paired A/B of ``REGENOLD_RESTORE_NAMED_ANCHORS`` on recorded live answers.

    python restore_replay.py SAMPLE.json ANSWERS.jsonl OUT.json [--graph]

Every recorded answer text (both live arms of ``live_ab.py``) goes back through the route as the
Stage-2 reply, once with the switch at 0 and once at 1. The text is identical, so any reference
that differs is the switch: no generation variance and no model call. Scored against the probe
gold with ``easyhard_ab._score_row``. ``--graph`` uses the live graph and reranker (see capture.py).
"""
from __future__ import annotations

import json
import os
import statistics as st
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import capture  # noqa: E402

SWITCH = "REGENOLD_RESTORE_NAMED_ANCHORS"


def main() -> None:
    sample = {r["key"]: r for r in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["rows"]}
    lines = Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
    answers = [r for r in map(json.loads, lines) if r["key"] in sample]
    out_path = Path(sys.argv[3]).resolve()
    capture.environment([], graph="--graph" in sys.argv)
    os.chdir(capture.REPO)
    sys.path.insert(0, str(capture.REPO))
    from fastapi.testclient import TestClient

    from app.main import app
    from app.rate_limit import limiter
    from app.routes import regenold as route
    from evals.harness.ab_judge import _sign_test_two_sided
    from evals.harness.easyhard_ab import _score_row
    from evals.harness.probe_set import ProbeRow

    limiter.enabled = False
    axes = ("ref_loose", "ref_strict", "ref_conc", "gold_dropped_head")
    pairs: dict[str, list[tuple[float, float]]] = {a: [] for a in axes}
    changed, live_match, n = [], 0, 0
    with TestClient(app, headers={"X-Regenold-Api-Key": capture.KEY}) as client:
        for rec in answers:
            s = sample[rec["key"]]
            probe = ProbeRow(id=rec["key"], source="probe", category="", is_multiturn=False,
                             messages=({"role": "user", "content": s["question"]},),
                             expected_refs=tuple(s["expected_refs"]), expected_keywords=())
            for arm in ("A", "B"):
                text = rec[arm]["answer"]
                wires = {}
                for value in ("0", "1"):
                    os.environ[SWITCH] = value
                    route._ENGINE_CACHE.clear()
                    with patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", return_value=text):
                        body = client.post("/api/v1/regenold/eu-ai-act/ask",
                                           json=[{"role": "user", "content": s["question"]}]).json()
                    wires[value] = body["references"]
                n += 1
                live_match += wires["0"] == rec[arm]["refs"]
                off, on = (_score_row(probe, text, wires[v]) for v in ("0", "1"))
                for axis in axes:
                    pairs[axis].append((off[axis], on[axis]))
                if wires["0"] != wires["1"]:
                    changed.append({"key": rec["key"], "arm": arm, "off": wires["0"], "on": wires["1"],
                                    "gold": s["expected_refs"], "answer": text})
            print(rec["key"], flush=True)
    report = {"texts": n, "off_equals_live_wire": live_match, "changed": changed}
    for axis in axes:
        up = sum(b > a for a, b in pairs[axis])
        down = sum(b < a for a, b in pairs[axis])
        report[axis] = {"off": round(st.mean(a for a, _ in pairs[axis]), 4),
                        "on": round(st.mean(b for _, b in pairs[axis]), 4),
                        "up": up, "down": down, "p_two_sided": _sign_test_two_sided(up, down)}
    out_path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
