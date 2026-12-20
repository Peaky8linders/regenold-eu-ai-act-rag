"""R480: citation focus rule B with the mutual-reference guard read at article level.

    <bench-venv-python> -I mutual_reference_replay.py <benchmark-repo>

Rule B drops an Article that a cited paragraph's own text refers to, unless the reference is
mutual. "Mutual" was read on the cited PARAGRAPH of the referred Article: Article 71(6) does not
mention Article 49, so ``Article 49.1`` beside ``Article 71.6`` dropped Article 71, the provision
the database question is about, although Article 71(1) refers to Article 49. Replays the module at
``BASE`` (before the change) against the one on disk, over every recorded generated answer
(population of ``citation_rules_replay.py`` plus r479). Answers recorded since R477 already went
through the old rule, so a reference it dropped there cannot show here.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import types
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BASE = "c21c951a"
os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")
sys.path.insert(0, str(REPO / "docs/measurements/r478"))
import citation_rules_replay as r478  # noqa: E402


def main() -> None:
    sys.path.insert(0, str(Path(sys.argv[1]) / "src"))
    sys.path.insert(1, str(REPO))
    from ref_scoring import compute_ref_scores

    from app.integrations.regenold import citation_focus as cf

    entries, _ = r478.population()
    seen = {(e["row"], e["answer"]) for e in entries}
    prepared = {int(k): v for k, v in json.loads((REPO / "docs/measurements/r477/prepared_rows.json").read_text()).items()}
    for e in json.loads((REPO / "docs/measurements/r479/live.judged.json").read_text(encoding="utf-8")):
        key = [k.strip() for k in str(e.get("references") or "").split(";") if k.strip()]
        if key and not prepared.get(e["row_index"]) and (e["row_index"], e["candidate_answer"]) not in seen:
            entries.append({"row": e["row_index"], "question": e["question"], "answer": e["candidate_answer"],
                            "refs": list(e["candidate_references"]), "key": key})

    source = subprocess.run(["git", "-C", str(REPO), "show", f"{BASE}:app/integrations/regenold/citation_focus.py"],
                            capture_output=True, check=True).stdout.decode("utf-8")
    old = types.ModuleType("citation_focus_before")
    exec(compile(source, "citation_focus_before", "exec"), old.__dict__)  # noqa: S102 — our own file

    def score(refs, key):
        s = compute_ref_scores(refs, key)
        return 100 * s["loose_found_pct"], 100 * s["strict_found_pct"], 100 / (1 + s["strict_extra_pct"])

    rows = []
    for e in entries:
        base = old.focus_citations(e["refs"], e["question"], e["answer"])
        new = cf.focus_citations(e["refs"], e["question"], e["answer"])
        rows.append((e["row"], base, new, e["key"], score(base, e["key"]), score(new, e["key"])))
    print("answers", len(rows), "changed", sum(r[1] != r[2] for r in rows))
    for i, axis in enumerate(("loose_found", "strict_found", "ref_conciseness")):
        better = sum(r[5][i] > r[4][i] + 1e-9 for r in rows)
        worse = sum(r[5][i] < r[4][i] - 1e-9 for r in rows)
        print(f"{axis:16} {fmean(r[4][i] for r in rows):.2f} -> {fmean(r[5][i] for r in rows):.2f} better {better} worse {worse}")
    for r in rows:
        if r[1] != r[2]:
            print(r[0], "key", r[3], "before", r[1], "after", r[2])
    question = "what is the EU database, what must it contain, and who is the controller?"
    for refs in (["Article 49.1", "Article 71.5", "Article 71.6"], ["Article 26.8", "Article 71.1", "Article 71.6"]):
        print("synthetic", refs, "before", old.focus_citations(refs, question, ""), "after", cf.focus_citations(refs, question, ""))


if __name__ == "__main__":
    main()
