"""How often does a generated answer ship only references that neither its prose nor the question names?

    python unnamed_wire_scan.py OUT.json [EXTRA_ANSWERS.jsonl ...]

Walks every committed measurement file for (question, answer, references) records, keeps distinct
ones whose prose names at least one provision the Regulation has, and classifies the wire:
``unnamed`` when no reference is described by the prose or the question (the st_v4_019 shape).
Offline; no model call.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")
sys.path.insert(0, str(REPO))

ANSWER_KEYS = ("candidate_answer", "answer", "pred_answer")
REF_KEYS = ("candidate_references", "refs", "references", "pred_refs")


def walk(node, question=""):
    if isinstance(node, list):
        for item in node:
            yield from walk(item, question)
        return
    if not isinstance(node, dict):
        return
    question = next((node[k] for k in ("question", "live_question") if isinstance(node.get(k), str)), question)
    answer = next((node[k] for k in ANSWER_KEYS if isinstance(node.get(k), str) and node[k].strip()), None)
    refs = next((node[k] for k in REF_KEYS if isinstance(node.get(k), list)
                 and all(isinstance(r, str) for r in node[k])), None)
    if answer and refs:
        yield question, answer, tuple(refs)
    for value in node.values():
        if isinstance(value, (dict, list)):
            yield from walk(value, question)


def load(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".jsonl":
        for line in text.splitlines():
            try:
                yield json.loads(line)
            except ValueError:
                continue
        return
    try:
        yield json.loads(text)
    except ValueError:
        return


def main() -> None:
    from app.data.article_existence import ARTICLE_EXISTENCE
    from app.routes.regenold import (
        _PROSE_CITATION_RE,
        _prose_citation_bases,
        _reference_described_in_prose,
    )

    files = sorted(p for p in (REPO / "docs/measurements").rglob("*") if p.suffix in (".json", ".jsonl"))
    files += [Path(p) for p in sys.argv[2:]]
    seen: dict[tuple, str] = {}
    for path in files:
        for doc in load(path):
            for question, answer, refs in walk(doc):
                seen.setdefault((answer.strip(), refs), (question, str(path.name)))
    counts: Counter = Counter()
    rows = []
    for (answer, refs), (question, source) in seen.items():
        counts["records"] += 1
        raw = []
        for m in _PROSE_CITATION_RE.finditer(answer):
            head = f"Article {int(m.group(2))}" if m.group(2) else f"Annex {(m.group(3) or '').upper()}"
            key = head.replace("Article ", "Art. ") if head.startswith("Article") else head
            if key in ARTICLE_EXISTENCE and head not in raw:
                raw.append(head)
        if not raw:
            counts["prose names nothing"] += 1
            continue
        if any(_reference_described_in_prose(r, answer) for r in refs):
            counts["some reference named by the prose"] += 1
            continue
        if any(_reference_described_in_prose(r, question) for r in refs):
            counts["only the question names a reference"] += 1
            continue
        counts["unnamed"] += 1
        rows.append({"source": source, "question": question[-300:], "answer": answer, "refs": list(refs),
                     "prose_heads": raw, "unguarded_heads": _prose_citation_bases(answer)})
    Path(sys.argv[1]).write_text(json.dumps({"counts": counts, "rows": rows}, indent=1, ensure_ascii=False) + "\n",
                                 encoding="utf-8")
    print(dict(counts))
    for r in rows[:40]:
        print("-", r["source"], r["refs"], "prose", r["prose_heads"], "|", r["question"][-90:].replace("\n", " "), "|",
              r["answer"][:170].replace("\n", " "))


if __name__ == "__main__":
    main()
