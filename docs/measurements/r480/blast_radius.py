"""Which Stage-2 messages R480 changes, offline: every question with each switch off and on.

    python blast_radius.py RELEASED_ROWS.json OUT.json [POOL_SAMPLE]

Released rows (all 110, a blast-radius count, not a score) and a seeded sample of the R474
non-official pool. Nothing is generated: the Stage-2 call is intercepted and returns a fixed
sentence. ``lead`` and ``annex`` are measured separately against both switches off.
"""
from __future__ import annotations

import json
import os
import random
import statistics as st
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture_prompts as capture  # noqa: E402

LEAD, ANNEX = "REGENOLD_LEAD_PROVISION_FULL", "REGENOLD_LONG_ANNEX_TEXT"
ARMS = {"off": ("0", "0"), "lead": ("1", "0"), "annex": ("0", "1"), "both": ("1", "1")}


def main() -> None:
    released_path, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    sample = int(sys.argv[3]) if len(sys.argv) > 3 else 400
    capture._environment(False, [])
    sys.path.insert(0, str(capture.REPO))
    sys.path.insert(0, str(capture.REPO / "docs/measurements/r474"))
    os.chdir(capture.REPO)
    import pool
    from fastapi.testclient import TestClient

    from app.main import app
    from app.rate_limit import limiter

    limiter.enabled = False
    released = json.loads(released_path.read_text(encoding="utf-8"))
    own = (capture.REPO / "tests/test_r480_evidence_gaps.py").read_text(encoding="utf-8")
    others = sorted(q for q in pool.build()[0] if q not in own)  # the pool reads tests/*.py
    random.Random(20261220).shuffle(others)
    sets = {
        "released": [(str(r["row"]), r["question"]) for r in released],
        "pool": [(f"p{i}", q) for i, q in enumerate(others[:sample])],
    }
    report: dict = {}
    with TestClient(app, headers={"X-Regenold-Api-Key": capture.KEY}) as client:
        for name, questions in sets.items():
            changed: dict[str, dict] = {arm: {} for arm in ARMS if arm != "off"}
            generated = 0
            for key, question in questions:
                messages = {}
                for arm, (lead, annex) in ARMS.items():
                    os.environ[LEAD], os.environ[ANNEX] = lead, annex
                    calls: list[dict] = []

                    def intercept(*_args, _calls=calls, **kwargs):
                        _calls.append(kwargs)
                        return capture.CANNED

                    with patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", side_effect=intercept):
                        client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": question}])
                    messages[arm] = str(calls[0].get("user", "")) if calls else ""
                    if not messages["off"]:
                        break  # a prepared answer: never reaches Stage-2
                if not messages["off"]:
                    continue
                generated += 1
                for arm in changed:
                    if messages[arm] != messages["off"]:
                        changed[arm][key] = {"question": question, "chars": len(messages[arm]) - len(messages["off"])}
            report[name] = {"asked": len(questions), "generated": generated, "changed": changed}
            for arm, rows in changed.items():
                grew = [r["chars"] for r in rows.values()]
                print(f"{name:8s} {arm:5s} changed {len(rows)} of {generated}"
                      f"  mean chars on a changed message {st.mean(grew) if grew else 0:+.0f}  {sorted(rows)}", flush=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for key, row in {**report["released"]["changed"]["both"], **report["pool"]["changed"]["both"]}.items():
        print(key, row["chars"], row["question"][:230])


if __name__ == "__main__":
    main()
