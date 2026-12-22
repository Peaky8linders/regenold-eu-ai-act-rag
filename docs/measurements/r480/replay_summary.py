"""Summarise ``replay.jsonl``: per arm, how many answers state each graded fact.

Word patterns, not the judge: a screen that says whether the added text changes what the
answer states. The judged result is in the CHECKPOINT.
"""
from __future__ import annotations

import json
import re
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

FACTS = {
    "58": {
        "supports AI Office": r"(?:advis|support|assist)\w*[^.]{0,80}AI Office|AI Office[^.]{0,60}(?:advis|support)",
        "GPAI enforcement": r"general-purpose AI",
        "market surveillance": r"market surveillance",
        "independence": r"independen\w+ (?:from|of) ",
        "gender/geography": r"gender",
    },
    "65": {
        "not-high-risk entries": r"not (?:considered |to be )?(?:as )?high-risk|non-high-risk",
        "provider and system info": r"(?:name|contact|intended purpose|trade name)",
        "conformity info": r"certificate|declaration of conformity",
        "public-authority deployers": r"public[- ]authorit|public bod",
        "Commission controls": r"Commission[^.]{0,80}controller|controller[^.]{0,80}Commission",
    },
}


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("replay.jsonl")
    arms: dict[str, list[str]] = defaultdict(list)
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        arms[record["arm"]].append(record["answer"] or "")
    for arm, answers in arms.items():
        facts = FACTS[arm.split("_")[0]]
        hits = {name: sum(bool(re.search(rx, a, re.I | re.S)) for a in answers) for name, rx in facts.items()}
        full = sum(all(re.search(rx, a, re.I | re.S) for rx in facts.values()) for a in answers)
        print(f"{arm:18s} n={len(answers)} all facts {full}/{len(answers)}  words {st.mean(len(a.split()) for a in answers):.0f}  {hits}")


if __name__ == "__main__":
    main()
