"""Judge prepared answers before and after R476 against their released criteria.

Reads two audit files written by ``prepared_audit.py`` (before and after) and judges,
with the released correctness prompt over the wrapper, every answer whose text changed.
A "before" verdict already recorded in ``../r475/truncation_probe.jsonl`` for the same
text is reused. Appends to ``judge_prepared.jsonl``; resumable.

    source benv.sh
    $BPY judge_prepared.py --benchmark $BREPO BEFORE.json AFTER.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "r475"))
from truncation_probe import make_judge  # noqa: E402

OUT = HERE / "judge_prepared.jsonl"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", required=True, type=Path)
    ap.add_argument("before", type=Path)
    ap.add_argument("after", type=Path)
    ap.add_argument("--judgements", type=int, default=1)
    args = ap.parse_args()
    before = {x["row"]: x for x in json.loads(args.before.read_text(encoding="utf-8"))}
    after = {x["row"]: x for x in json.loads(args.after.read_text(encoding="utf-8"))}
    done = {}
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            done[(rec["row"], rec["sha"])] = rec
    known = {}
    probe = HERE.parent / "r475" / "truncation_probe.jsonl"
    for line in probe.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec["n_sentences"] == rec["of"]:
            known[(rec["row"], rec["words"])] = rec["passed"]
    judge = make_judge(args.benchmark, "claude-sonnet-5-5")
    for row in sorted(after):
        if before[row]["answer"] == after[row]["answer"]:
            continue
        for arm, rec in (("before", before[row]), ("after", after[row])):
            key = (row, sha(rec["answer"]))
            if key in done:
                item = done[key]
            else:
                reused = known.get((row, rec["words"])) if arm == "before" else None
                verdicts = [reused] if reused else [
                    judge(rec["question"], rec["answer"], rec["criteria"]) for _ in range(args.judgements)]
                item = {"row": row, "arm": arm, "sha": key[1], "verdict": rec["verdict"],
                        "words": rec["words"], "reference_words": rec["ref_words"],
                        "passed": verdicts, "source": "truncation_probe" if reused else "judge"}
                with OUT.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(item) + "\n")
                done[key] = item
            print(f"row {row:3d} {arm:6s} {item['words']:4d} words "
                  f"{[f'{sum(v)}/{len(v)}' for v in item['passed']]} ({item['source']})", flush=True)


if __name__ == "__main__":
    main()
