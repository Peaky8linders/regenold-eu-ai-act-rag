"""Ask a running service specific released questions and judge the answers' correctness.

A targeted check, not a score: used to see whether one fix changes the rows it was
written for. The question, reference answer and criteria come from the released
workbook, the criteria through the released regex, and the judgement from the released
correctness prompt (wrapper transport, one judgement per call).

    source benv.sh
    $BPY ask_and_judge.py --benchmark $BREPO --port 8139 --label logs-default --rows 87 89

Appends one line per answer to targeted_checks.jsonl.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from truncation_probe import make_judge  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", required=True, type=Path)
    ap.add_argument("--port", required=True, type=int)
    ap.add_argument("--label", required=True)
    ap.add_argument("--api-key-file", required=True, type=Path)
    ap.add_argument("--rows", required=True, nargs="+", type=int)
    ap.add_argument("--judge-model", default="claude-sonnet-5-5")
    ap.add_argument("--judgements", type=int, default=1)
    args = ap.parse_args()

    judge = make_judge(args.benchmark, args.judge_model)
    import pandas as pd  # noqa: PLC0415
    import run_benchmark as rb  # noqa: PLC0415  (on sys.path after make_judge)

    workbook = pd.read_excel(rb.INPUT_PATH).fillna("")
    key = args.api_key_file.read_text(encoding="utf-8").strip()
    for i in args.rows:
        row = workbook.loc[i]
        question = str(row["Question"])
        criteria = rb.extract_numbered_correctness_criteria(str(row["Correctness criteria"]))
        body = json.dumps({"messages": [{"role": "user", "content": question}]}).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{args.port}/api/v1/regenold/eu-ai-act/ask", data=body,
            headers={"Content-Type": "application/json", "X-Regenold-Api-Key": key})
        started = time.perf_counter()
        with urllib.request.urlopen(req, timeout=300) as resp:
            reply = json.loads(resp.read().decode("utf-8"))
        elapsed = time.perf_counter() - started
        answer = reply.get("answer", "")
        verdicts = [judge(question, answer, criteria) for _ in range(args.judgements)]
        item = {"row": i, "label": args.label, "words": len(answer.split()),
                "reference_words": len(str(row["Answer"]).split()) if "Answer" in row else None,
                "passed": verdicts, "criteria": criteria, "answer": answer,
                "references": reply.get("references", []), "elapsed_s": round(elapsed, 1)}
        with (HERE / "targeted_checks.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
        print(f"row {i} [{args.label}] {item['words']} words, refs {item['references']}, "
              f"passed {[f'{sum(v)}/{len(v)}' for v in verdicts]}, {elapsed:.1f}s", flush=True)
        print("   ", answer[:600], flush=True)


if __name__ == "__main__":
    main()
