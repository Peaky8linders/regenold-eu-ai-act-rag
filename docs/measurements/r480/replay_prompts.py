"""Does the missing law text cause the failures? Replay captured messages with and without it.

    python replay_prompts.py SHORT.json LONG.json OUT.jsonl DRAWS

``SHORT.json`` and ``LONG.json`` are ``capture_prompts.py --live`` outputs: row 58's message
has two live forms (classifier answered / classifier unavailable). Each arm edits the
captured user message only; system prompt, model and settings are the captured ones. Arms
are interleaved, one call at a time, through the engine's own Stage-2 transport. The output
is the raw completion (before the route's normaliser).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture_prompts as capture  # noqa: E402


def _full_excerpt(message: str, head: str, body: str) -> str:
    """Replace the excerpt under ``- [head]`` by the provision's whole text."""
    start = message.index(f"- [{head}]\n")
    mark = "  VERBATIM (question-relevant): "
    at = message.index(mark, start) + len(mark)
    end = message.index("\n", at)
    return message[:at] + body + message[end:]


LABEL_R475 = "state it, and cite the Annex"
#: The annex alone did not help: 11 of 12 answers named its Sections, not what they hold.
LABEL_STATE = (
    "say in plain words what it lists, grouping like items; naming the Annex or its "
    "Sections does not state their content. Cite the Annex"
)
CLAUSE_STATE = (
    "\nCONTENT TO STATE: this question asks for content that {article} leaves to {annex}. Say in "
    "plain words what that content is, grouping like items and leaving out none of the groups; "
    "writing only that {annex} or one of its Sections sets it does not answer the question.\n"
)


def _with_clause(message: str, annex: str, article: str) -> str:
    """Add the closing clause just before PROVISIONS TO NAME, as the engine appends clauses."""
    at = message.index("\nPROVISIONS TO NAME:")
    return message[:at] + CLAUSE_STATE.format(annex=annex, article=article) + message[at:]


def _with_annex(message: str, annex: str, article: str, body: str, label: str = LABEL_R475) -> str:
    """Add a delegated annex the way ``_render_grounding_text`` renders one."""
    block = (
        "\nREFERENCED ANNEXES AND RECITALS (supporting context — Recitals are "
        "interpretive and are NEVER a wire citation; cite an Annex only if it "
        "is already listed above):\n"
        f"- [{annex}] (the content {article} refers to this Annex for: "
        f"{label}) {body}\n"
    )
    at = message.index("\n ANSWER CONTRACT (evidence):")
    return message[:at] + block + message[at:]


def main() -> None:
    short, long_, out, draws = sys.argv[1], sys.argv[2], Path(sys.argv[3]), int(sys.argv[4])
    capture._environment(True, [])
    sys.path.insert(0, str(capture.REPO))
    from app.data.provision_text import get_provision_text
    from app.engines._graph_rag_impl import _openai_wrapper_complete_for_graph_rag

    def text(ref: str) -> str:
        return " ".join(str(get_provision_text(ref)).split())

    s = json.loads(Path(short).read_text(encoding="utf-8"))
    g = json.loads(Path(long_).read_text(encoding="utf-8"))
    call58, call65 = g["58"]["call"], g["65"]["call"]
    m65 = g["65"]["message"]
    m65_article = _full_excerpt(m65, "Art. 71", text("Article 71"))
    arms = {
        "58_short_shipped": (call58, s["58"]["message"]),
        "58_short_full68": (call58, _full_excerpt(s["58"]["message"], "Art. 68", text("Article 68"))),
        "58_long_shipped": (call58, g["58"]["message"]),
        "58_long_full68": (call58, _full_excerpt(g["58"]["message"], "Art. 68", text("Article 68"))),
        "65_shipped": (call65, m65),
        "65_full71": (call65, m65_article),
        "65_annex8": (call65, _with_annex(m65, "Annex VIII", "Article 71", text("Annex VIII"))),
        "65_both": (call65, _with_annex(m65_article, "Annex VIII", "Article 71", text("Annex VIII"))),
    }
    labelled = _with_annex(m65_article, "Annex VIII", "Article 71", text("Annex VIII"), LABEL_STATE)
    arms["65_both_label"] = (call65, labelled)
    arms["65_both_label_clause"] = (call65, _with_clause(labelled, "Annex VIII", "Article 71"))
    done = set()
    if out.exists():
        done = {(r["arm"], r["draw"]) for r in map(json.loads, out.read_text(encoding="utf-8").splitlines())}
    with out.open("a", encoding="utf-8") as sink:
        for draw in range(draws):
            for arm, (call, message) in arms.items():
                if (arm, draw) in done:
                    continue
                started = time.time()
                reply = _openai_wrapper_complete_for_graph_rag(**call, user=message)
                record = {"arm": arm, "draw": draw, "seconds": round(time.time() - started, 1),
                          "chars_in": len(message), "answer": reply}
                sink.write(json.dumps(record, ensure_ascii=False) + "\n")
                sink.flush()
                print(arm, draw, record["seconds"], len(reply or ""), flush=True)


if __name__ == "__main__":
    main()
