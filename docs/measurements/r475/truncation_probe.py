"""How short can an answer be and still pass every released criterion it passes in full?

For each recorded row (arm B, the shorter arm; prepared answers are identical in both
arms) this judges sentence prefixes of the answer, shortest first, with the RELEASED
correctness prompt, and stops at the first prefix that passes every criterion the
full answer passes. No answer is generated: the only live calls are judge calls.

    source benv.sh
    $BPY truncation_probe.py --benchmark $BREPO --judge-model claude-sonnet-5-5

Results are appended to truncation_probe.jsonl (one line per judged text, keyed on
row and the text's hash), so a stopped run resumes without re-judging.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import length_ratio_data as L  # noqa: E402

OUT = HERE / "truncation_probe.jsonl"
_ABBREV = re.compile(r"(?:\b(?:Art|Arts|para|paras|cf|e\.g|i\.e|etc|vs|No(?=\.\s*\d)|Reg|Dir)\.)$", re.I)


def sentences(text: str) -> list[str]:
    parts, buf = [], ""
    for piece in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'(\[])", text.strip()):
        buf = f"{buf} {piece}".strip() if buf else piece
        if _ABBREV.search(buf):
            continue
        parts.append(buf)
        buf = ""
    if buf:
        parts.append(buf)
    return parts


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def make_judge(benchmark: Path, judge_model: str):
    """The released correctness judge prompt, sent through the local wrapper."""
    os.environ["JUDGE_MODEL"] = f"wrapper/{judge_model}"
    sys.path.insert(0, str(benchmark / "src"))
    import run_benchmark as rb  # noqa: PLC0415

    schema = json.dumps(rb.JudgeCorrectnessResponse.model_json_schema())
    base = os.environ.get("REGENOLD_JUDGE_WRAPPER_BASE", "http://127.0.0.1:8000/v1").rstrip("/")

    def judge(question: str, answer: str, criteria: list[str]) -> list[bool]:
        criteria_str = "\n".join(f"{i+1}. {a}" for i, a in enumerate(criteria))
        user = (f"# Question:\n{question}\n\n# Candidate answer:\n{answer}\n\n"
                f"# Correctness criteria:\n{criteria_str}\n\n")
        system = rb.JUDGE_SYSTEM_CORRECTNESS.format(regulation_name="EU AI Act")
        system += ("\n\nOUTPUT FORMAT: respond with ONLY one JSON object, no prose and no code "
                   f"fences, that validates against this JSON schema:\n{schema}")
        body = json.dumps({"model": judge_model, "max_tokens": 4096, "messages": [
            {"role": "system", "content": system}, {"role": "user", "content": user}]}).encode("utf-8")
        last = None
        for _ in range(3):
            try:
                req = urllib.request.Request(f"{base}/chat/completions", data=body, headers={
                    "Content-Type": "application/json", "Authorization": "Bearer dummy"})
                with urllib.request.urlopen(req, timeout=300) as resp:
                    text = json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"] or ""
                cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip())
                parsed = rb.JudgeCorrectnessResponse.model_validate_json(
                    cleaned[cleaned.find("{"):cleaned.rfind("}") + 1])
                if len(parsed.criteria) != len(criteria):
                    raise ValueError(f"{len(parsed.criteria)} verdicts for {len(criteria)} criteria")
                return [bool(c.passed) for c in parsed.criteria]
            except Exception as exc:  # noqa: BLE001
                last = f"{type(exc).__name__}: {str(exc)[:160]}"
                time.sleep(2)
        raise RuntimeError(f"judge failed after 3 attempts: {last}")

    return judge


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", required=True, type=Path)
    ap.add_argument("--judge-model", default="claude-sonnet-5-5")
    ap.add_argument("--arm", default="b")
    ap.add_argument("--rows", default="", help="comma-separated row indices; default all recorded")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--full-only", action="store_true", help="judge only the full answer")
    args = ap.parse_args()

    judge = make_judge(args.benchmark, args.judge_model)

    done: dict[tuple[int, str], dict] = {}
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            done[(rec["row"], rec["sha"])] = rec

    rows = L.load_rows()
    wanted = {int(x) for x in args.rows.split(",") if x.strip()} or set(rows)
    calls = 0
    for i in sorted(wanted):
        rec = rows[i]
        arm = rec["arms"].get(args.arm) or rec["arms"]["a"]
        sents = sentences(arm["answer"])
        # the workbook criteria, parsed by the released regex, are what the runs recorded
        criteria = rec["criteria"]

        def verdict(n: int, _rec=rec, _arm=arm, _sents=sents, _criteria=criteria) -> list[bool]:
            nonlocal calls
            text = _arm["answer"] if n == len(_sents) else " ".join(_sents[:n])
            key = (_rec["row"], _sha(text))
            if key in done:
                return done[key]["passed"]
            if n == len(_sents) and "passed" in _arm:
                passed, source = _arm["passed"], "recorded"
            elif args.dry_run:
                calls += 1
                return [True] * len(_criteria)
            else:
                started = time.perf_counter()
                passed, source = judge(_rec["question"], text, _criteria), "probe"
                calls += 1
                print(f"  row {_rec['row']:3d} {n}/{len(_sents)} sentences {L.words(text):4d} words "
                      f"-> {sum(passed)}/{len(passed)} ({time.perf_counter() - started:.0f}s)", flush=True)
            out = {"row": _rec["row"], "sha": key[1], "n_sentences": n, "of": len(_sents),
                   "words": L.words(text), "passed": passed, "source": source,
                   "curated": _rec["curated"], "arm": args.arm}
            done[key] = out
            if not args.dry_run:
                with OUT.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(out) + "\n")
            return passed

        full = verdict(len(sents))
        if args.full_only:
            continue
        for n in range(1, len(sents)):
            got = verdict(n)
            if all(g or not f for g, f in zip(got, full, strict=True)):
                break
    print(f"judge calls made: {calls}")


if __name__ == "__main__":
    main()
