"""R480 - the long annex an article leaves its content to, and the questions that ask for it.

Article 71(2) and (3) say the EU database holds "the data listed in Sections A and B" and
"Section C of Annex VIII". A question about what the database contains is therefore answered
in Annex VIII, and the Stage-2 evidence held none of it (released row 65). R475 does this for
short annexes by pattern (``_expand_delegated_annexes``); widening that pattern to the long
ones puts the wrong annex in front of most questions that merely reach the article (1 of 4
insertions right on the released questions, 1 of 6 on the R474 pool), so the long ones are a
table, and a question has to ask for the content. Only Annex VIII is in it: no released or
pool question needed another, and an Annex XI entry fired wrongly on two of three probes.

Two measured facts shaped it (``docs/measurements/r480/CHECKPOINT.md``): the whole annex is
sent, because row 65 needs all three Sections, and it comes with an instruction to state the
content, because with the text alone 11 of 12 answers only named the Sections.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

#: Annex VIII is 3,886 characters.
WHOLE_ANNEX_MAX_CHARS = 4000


@dataclass(frozen=True)
class LongAnnex:
    """The articles that leave content to an annex, and what a question must name."""

    delegated_by: tuple[str, ...]
    subject: re.Pattern[str]


LONG_ANNEXES: dict[str, LongAnnex] = {
    "Annex VIII": LongAnnex(
        delegated_by=("Article 49", "Article 71"),
        subject=re.compile(
            r"\b(?:EU|Union)\s+(?:AI\s+)?(?:database|register|registry)\b|\bAnnex\s+VIII\b"
            r"|\bregister(?:ing)?\b|\bregistration\b",
            re.IGNORECASE,
        ),
    ),
}

#: "What information ...", "List the details ...", "What must it contain ...", "the contents of".
#: Verbs such as "cover", "include" and "find" are left out: "Which systems does the EU database
#: cover?" and "What if a deployer cannot find the system in it?" do not ask for the list.
_CONTENT_ASK_RE = re.compile(
    r"\b(?:what|which|list|specify|name|give|state|describe)\b[^.?!;:]{0,60}?"
    r"\b(?:information|(?<!personal\s)data(?!\s+(?:governance|protection))|details|elements|contents?"
    r"|items|fields|particulars|entries|documents)\b"
    r"|\bwhat\b[^.?!;:]{0,90}?\b(?:contain|submit|enter|hold|upload|fill\s+in|put\s+in|go\s+in|goes\s+in)"
    r"(?:s|ed|ted)?\b"
    r"|\b(?:its|their|the)\s+contents?\b|\bcontents?\s+of\b",
    re.IGNORECASE,
)

#: The personal data in the database is Article 71(5), not Annex VIII.
_PERSONAL_DATA_ASK_RE = re.compile(r"\b(?:what|which)\s+personal\s+data\b", re.IGNORECASE)


def long_annex_enabled() -> bool:
    """``REGENOLD_LONG_ANNEX_TEXT``: default ON, deny-list opt-out. Cache-keyed in the route."""
    return os.getenv("REGENOLD_LONG_ANNEX_TEXT", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def asks_for_annex_content(question: str, annex: str) -> bool:
    """True when the live question asks what ``annex`` (one of the table's) lists."""
    spec = LONG_ANNEXES.get(annex)
    live = question or ""
    if "Latest question:" in live:
        live = live.split("Latest question:", 1)[-1]
    if not spec or _PERSONAL_DATA_ASK_RE.search(live):
        return False
    return bool(spec.subject.search(live) and _CONTENT_ASK_RE.search(live))


def whole_annex_text(annex: str) -> str:
    """The annex's official text on one line, or ``""`` when it is over the cap."""
    from app.data.provision_text import get_provision_text  # noqa: PLC0415

    body = " ".join(str(get_provision_text(annex) or "").split())
    return body if 0 < len(body) <= WHOLE_ANNEX_MAX_CHARS else ""


def content_to_state_clause(annexes: list[str]) -> str:
    """The instruction that goes with a whole annex whose content was asked for."""
    if not annexes:
        return ""
    named = " and ".join(annexes)
    return (
        f"\n\nCONTENT TO STATE: the content this question asks for is set out in {named}. Say in "
        "plain words what that content is, grouping like items and leaving out none of the groups "
        f"the question asks about; writing only that {named} or one of its Sections sets it does "
        "not answer the question."
    )
