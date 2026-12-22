"""Gold references of recorded answers, every text re-wired through today's reference passes.

    python repeat_report.py SAMPLE.json FIRST.jsonl OUT.json [REPEAT.jsonl]

The live arms were drawn on different commits, and a reference list depends only on the answer
text (CHECKPOINT section 4), so each recorded text goes back through the route offline as the
Stage-2 reply. The arms then differ only in what the model wrote. Pools the first run (A, B) with
the repeat (A, B, C) and reports each comparison per run and pooled: gold heads dropped, reference
loose / strict / conciseness, paired sign tests.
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

AXES = ("gold_dropped_head", "ref_loose", "ref_strict", "ref_conc")


def rewire(jobs: list[tuple[str, str]]) -> list[list[str]]:
    """The wire of each (question, answer text) under the environment as it stands."""
    from fastapi.testclient import TestClient

    from app.main import app
    from app.rate_limit import limiter
    from app.routes import regenold as route

    limiter.enabled = False
    out = []
    with TestClient(app, headers={"X-Regenold-Api-Key": capture.KEY}) as client:
        for question, text in jobs:
            route._ENGINE_CACHE.clear()
            with patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", return_value=text):
                out.append(client.post("/api/v1/regenold/eu-ai-act/ask",
                                       json=[{"role": "user", "content": question}]).json()["references"])
    return out


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def compare(pairs: list[tuple[dict, dict]]) -> dict:
    from evals.harness.ab_judge import _sign_test_two_sided

    out: dict = {"n": len(pairs)}
    for axis in AXES:
        up = sum(y[axis] > x[axis] for x, y in pairs)
        down = sum(y[axis] < x[axis] for x, y in pairs)
        total = sum if axis == "gold_dropped_head" else st.mean
        out[axis] = {"base": round(total([x[axis] for x, _ in pairs]), 4),
                     "new": round(total([y[axis] for _, y in pairs]), 4),
                     "rows_up": up, "rows_down": down, "p": round(_sign_test_two_sided(up, down), 4)}
    return out


def main() -> None:
    sample = {r["key"]: r for r in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["rows"]}
    runs = {"first": [r for r in load(Path(sys.argv[2])) if r["key"] in sample]}
    if len(sys.argv) > 4:
        runs["repeat"] = load(Path(sys.argv[4]))
    out_path = Path(sys.argv[3]).resolve()
    capture.environment([])
    os.chdir(capture.REPO)
    sys.path.insert(0, str(capture.REPO))
    from evals.harness.easyhard_ab import _score_row
    from evals.harness.probe_set import ProbeRow

    records = [(run, r) for run, rows in runs.items() for r in rows]
    arms = [(run, r, arm) for run, r in records for arm in "ABC" if arm in r and r[arm]["served"] == "primary"]
    wires = rewire([(sample[r["key"]]["question"], r[arm]["answer"]) for _, r, arm in arms])
    scored: dict[tuple, dict] = {}
    for (run, r, arm), refs in zip(arms, wires, strict=True):
        s = sample[r["key"]]
        probe = ProbeRow(id=r["key"], source="probe", category="", is_multiturn=False,
                         messages=({"role": "user", "content": s["question"]},),
                         expected_refs=tuple(s["expected_refs"]), expected_keywords=())
        scored[(run, r["key"], arm)] = {**_score_row(probe, r[arm]["answer"], refs), "refs": refs}
    lost = {r["key"] for r in runs["first"] if any(b["out"] < b["in"] for b in r["A"]["budgets"])}
    report: dict = {"texts": len(arms)}

    def pairs(run_names, base, new, keys=None):
        found = []
        for run in run_names:
            for r in runs.get(run, []):
                k = r["key"]
                if (run, k, base) in scored and (run, k, new) in scored and (keys is None or k in keys):
                    found.append((scored[(run, k, base)], scored[(run, k, new)]))
        return found

    report["first: both fixes vs old, all rows"] = compare(pairs(["first"], "A", "B"))
    report["first: both fixes vs old, rows that lost a block"] = compare(pairs(["first"], "A", "B", lost))
    report["first: coordinate line only (no block lost)"] = compare(
        pairs(["first"], "A", "B", {r["key"] for r in runs["first"]} - lost))
    if "repeat" in runs:
        report["repeat: both fixes vs old"] = compare(pairs(["repeat"], "A", "B"))
        report["repeat: coordinate line vs old"] = compare(pairs(["repeat"], "A", "C"))
        report["repeat: both fixes vs coordinate line"] = compare(pairs(["repeat"], "C", "B"))
        report["pooled: both fixes vs old"] = compare(pairs(["first", "repeat"], "A", "B"))
    report["gold drops that differ"] = [
        {"run": run, "key": r["key"], **{a: {"refs": scored[(run, r["key"], a)]["refs"],
                                             "dropped": scored[(run, r["key"], a)]["gold_dropped_head_refs"]}
                                         for a in "ABC" if (run, r["key"], a) in scored}}
        for run, r in records
        if len({tuple(sorted(scored[(run, r["key"], a)]["gold_dropped_head_refs"]))
                for a in "ABC" if (run, r["key"], a) in scored}) > 1
    ]
    out_path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, value in report.items():
        if isinstance(value, dict):
            print(f"{name}: n {value['n']} | " + " | ".join(
                f"{a} {value[a]['base']} -> {value[a]['new']} (+{value[a]['rows_up']}/-{value[a]['rows_down']}, p {value[a]['p']})"
                for a in AXES))
    for d in report["gold drops that differ"]:
        print(d["run"], d["key"], {a: (d[a]["refs"], d[a]["dropped"]) for a in "ABC" if a in d})


if __name__ == "__main__":
    main()
