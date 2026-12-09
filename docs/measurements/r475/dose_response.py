"""Generate answers at one stated-length level and judge their correctness.

One level of the R475 dose-response: the service is running with
``REGENOLD_NEED_TARGET_PROFILE=released`` and one ``REGENOLD_NEED_TARGET_SCALE``; this
posts each question once (single-turn, as easy mode does), records the answer, and
judges it with the released correctness prompt. Prepared answers do not respond to a
length target, so by default only the rows whose recorded answers differ between the
two A/B arms are sent.

    source benv.sh
    $BPY dose_response.py --benchmark $BREPO --label s070 --port 8141

Appends to dose.<label>.jsonl (resumable: a row already present is skipped).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import length_ratio_data as L  # noqa: E402
from truncation_probe import make_judge  # noqa: E402


def ask(port: int, key: str, question: str) -> dict:
    body = json.dumps({"messages": [{"role": "user", "content": question}]}).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/v1/regenold/eu-ai-act/ask", data=body,
        headers={"Content-Type": "application/json", "X-Regenold-Api-Key": key})
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", required=True, type=Path)
    ap.add_argument("--label", required=True)
    ap.add_argument("--port", required=True, type=int)
    ap.add_argument("--api-key-file", type=Path, default=None)
    ap.add_argument("--judge-model", default="claude-sonnet-5-5")
    ap.add_argument("--rows", default="", help="comma-separated; default: every generated row")
    ap.add_argument("--no-judge", action="store_true")
    args = ap.parse_args()

    key = args.api_key_file.read_text(encoding="utf-8").strip() if args.api_key_file else os.environ.get("REGENOLD_BENCH_API_KEY", "")
    rows = L.load_rows()
    wanted = [int(x) for x in args.rows.split(",") if x.strip()] or [i for i, r in sorted(rows.items()) if not r["curated"]]
    out = HERE / f"dose.{args.label}.jsonl"
    have = {json.loads(line)["row"] for line in out.read_text(encoding="utf-8").splitlines()} if out.exists() else set()
    judge = None if args.no_judge else make_judge(args.benchmark, args.judge_model)
    for i in wanted:
        if i in have:
            continue
        rec = rows[i]
        started = time.perf_counter()
        reply = ask(args.port, key, rec["question"])
        elapsed = time.perf_counter() - started
        answer = reply.get("answer", "")
        item = {"row": i, "label": args.label, "answer": answer, "words": L.words(answer),
                "references": reply.get("references", []), "elapsed_s": round(elapsed, 1),
                "ref_words": rec["ref_words"], "k": rec["k"]}
        if judge:
            item["passed"] = judge(rec["question"], answer, rec["criteria"])
        with out.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
        print(f"row {i:3d} {item['words']:4d} words (ref {rec['ref_words']}) {elapsed:5.1f}s "
              f"passed {sum(item.get('passed', []))}/{rec['k']}", flush=True)


if __name__ == "__main__":
    main()
