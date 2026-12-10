"""The prepared answers as two RUNNING services serve them (live helper calls included).

The offline audit cannot see passes driven by the live Stage-0 classifier (R447b). This
posts every released question that gets a prepared answer to two services and scores the
citations with the released scorer.

    python prepared_live.py RELEASED_ROWS.json BENCH_REPO API_KEY_FILE OLD_PORT NEW_PORT
"""
from __future__ import annotations

import ast
import json
import statistics as st
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(Path(sys.argv[2]) / "src"))
from ref_scoring import compute_ref_scores  # noqa: E402

rows = {int(r["row"]): r for r in json.load(open(sys.argv[1], encoding="utf-8"))}
key = Path(sys.argv[3]).read_text(encoding="utf-8").strip()
ports = {"old": int(sys.argv[4]), "new": int(sys.argv[5])}
prepared = [x["row"] for x in json.loads((HERE / "prepared_audit.after.json").read_text(encoding="utf-8"))]


def ask(port: int, question: str) -> dict:
    body = json.dumps({"messages": [{"role": "user", "content": question}]}).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/regenold/eu-ai-act/ask", data=body,
                                 headers={"Content-Type": "application/json", "X-Regenold-Api-Key": key})
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read().decode("utf-8"))


out = []
for row in prepared:
    rec = rows[row]
    expected = rec["refs"] if isinstance(rec["refs"], list) else ast.literal_eval(rec["refs"])
    expected = [e.strip().lower() for e in expected if e.strip()]
    item = {"row": row, "expected": expected, "reference_words": len(rec["answer"].split())}
    for arm, port in ports.items():
        reply = ask(port, rec["question"])
        words = len(reply["answer"].split())
        item[arm] = {"refs": reply["references"], "words": words,
                     "aconc": 100 / max(1.0, words / item["reference_words"])}
        if expected:
            score = compute_ref_scores(reply["references"], expected)
            item[arm].update(loose=100 * score["loose_found_pct"], strict=100 * score["strict_found_pct"],
                             rconc=100 / (1 + score["strict_extra_pct"]))
    out.append(item)
    print(f"row {row:3d} old {item['old']['refs']} -> new {item['new']['refs']} (expected {expected})")
(HERE / "prepared_live.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
scored = [x for x in out if x["expected"]]
for name in ("aconc",):
    print(f"answer conciseness, {len(out)} rows: {st.mean(x['old'][name] for x in out):.1f} -> {st.mean(x['new'][name] for x in out):.1f}")
for name, label in (("loose", "reference found (head)"), ("strict", "reference found (first sublevel)"), ("rconc", "reference conciseness")):
    print(f"{label}, {len(scored)} rows: {st.mean(x['old'][name] for x in scored):.1f} -> {st.mean(x['new'][name] for x in scored):.1f}")
