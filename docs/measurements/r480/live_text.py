"""The sentences about the repeated answers (``live_pairs/``), written from the counts.

Kept beside the data so that ``build_reply.py`` cannot print a result the draws do not show: every
number comes from ``count`` (``{(row, arm): (passed every criterion, answers)}``; arms ``off`` = old
version, ``on`` = both changes, ``annex`` = the Annex VIII change alone, which is what ships), and the
wording depends on the direction of the result.
"""
from __future__ import annotations

from math import comb

WORD = {0: "none", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 12: "twelve"}


def fisher(a: int, n: int, b: int, m: int) -> float:
    """Two-sided Fisher exact test for a of n against b of m."""
    total, hits = n + m, a + b
    weight = {k: comb(n, k) * comb(m, hits - k) for k in range(max(0, hits - m), min(n, hits) + 1)}
    return sum(w for w in weight.values() if w <= weight[a] * (1 + 1e-9)) / comb(total, hits)


def _58_always(count: dict) -> bool:
    return all(count[(58, arm)][0] == count[(58, arm)][1] for arm in ("off", "on"))


def obs20_evidence(count: dict) -> str:
    """Observation 20: the same question, the same version, several answers."""
    k, n = count[(58, "off")]
    if k == n:
        return (f"Our own system shows the first: row 58 failed a criterion in the run below, then passed every criterion in "
                f"{WORD.get(n, n)} more answers from the same version.")
    return (f"Our own system shows the first: asked row 58 {WORD.get(n, n)} more times with the same version, it passed every "
            f"criterion in {k}.")


def live_paragraphs(count: dict, pairs: dict, short: bool = False) -> str:
    (a, n), (b, m) = count[(65, "off")], count[(65, "annex")]
    p65 = fisher(a, n, b, m)
    k58 = count[(58, "off")][0] + count[(58, "on")][0]
    n58 = count[(58, "off")][1] + count[(58, "on")][1]
    if not _58_always(count) or not b > a:
        raise SystemExit("live_text: the wording assumes row 58 always passed and the annex arm improved row 65; rewrite it")
    if short:
        return (f"Since this run we have answered the first two failures again, alternating our old version with changed ones. "
                f"Row 58 (the scientific panel) passed every criterion in all {WORD.get(n58, n58)} answers, so its failure "
                f"above was most likely chance. Row 65 (the EU database) passed in {a} of {n} answers with the old version and in {b} of {m} "
                f"once a question about the database's contents is given the text of Annex VIII, a difference larger than chance "
                f"would explain.")
    lost = [x for x in pairs[(65, "on")] if not any(r.startswith("Article 71") for r in x["candidate_references"])]
    kept = sum(any(r.startswith("Article 71") for r in x["candidate_references"]) for x in pairs[(65, "annex")])
    c, o = count[(65, "on")]
    k36, n36 = count[(36, "on")]
    text = [
        "<li>After this run we tried two changes to what the model is given: quoting whole the provision that governs a "
        "question, and giving a question about the contents of the EU database the full text of Annex VIII with an "
        "instruction to state it. We answered the questions they reach again, alternating the old and the new version. "
        f"Row 58 passed every criterion in {k58} of {n58} answers, with or without the first change, so its failure in the "
        "table was most likely chance rather than missing text, and we did not keep that change. "
        f"Row 65 passed every criterion in {a} of {n} answers with the old version, {c} of {o} with both changes and {b} of {m} "
        f"with the Annex VIII change alone (Fisher exact test, {a} of {n} against {b} of {m}: p = {p65:.2g}); we kept that "
        f"change. Row 36, the only other benchmark question it reaches, passed in {k36} of {n36} answers with both changes, as without. "
    ]
    if lost:
        after = f"all {WORD.get(m, m)} answers drawn afterwards cite it" if kept == m else f"{kept} of the {m} answers drawn afterwards cite it"
        text.append(f"In {WORD[len(lost)]} of the answers drawn first, a rule that removes cross-referenced provisions also "
                    f"removed Article 71 from the references; we corrected it, and {after}. ")
    text.append("These answers are not in the table above.</li>")
    return "".join(text)
