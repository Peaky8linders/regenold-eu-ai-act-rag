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
            r"\b(?:EU|European|Union|public)\s+(?:AI\s+|public\s+)?(?:database|register|registry)\b"
            r"|\bdatabase\s+(?:of|for)\s+high-risk\b|\bAnnex\s+VIII\b"
            r"|\bregister(?:ing|s)?\b|\bregistration\b"
            r"|\bregistered\b(?!\s+(?:trade|office|place|address|name))",
            re.IGNORECASE,
        ),
    ),
}

_KIND = (
    r"(?:(?:specific|exact|precise|particular|required|mandatory|minimum|necessary|relevant|registration|other"
    r"|further|additional|same|types?|kinds?|sorts?|categor(?:y|ies)|items?|pieces?|sets?)\s+(?:of\s+)?){0,3}"
)
_CONTENT = r"(?:information|data(?!\s+(?:governance|protection))|details|elements|items|fields|particulars|entries|contents?)"

#: One ask for the list: "what categories of information", "List the details ...", "What must it
#: contain?", "What goes into ...", "the contents of". The noun has to belong to the question word:
#: "What happens if the information ..." and "Which systems does it cover?" do not ask for the list.
_CONTENT_ASK_RE = re.compile(
    rf"\b(?:what|which)\s+(?:(?:is|are)\s+the\s+)?{_KIND}{_CONTENT}\b"
    r"|\b(?:list|specify|name|give|state|describe|explain|set\s+out)\s+"
    rf"(?:(?:me|us|all|each|every|the|what|which)\s+){{0,3}}{_KIND}{_CONTENT}\b"
    r"|\bwhat\s+(?:else\s+|exactly\s+)?(?:does|do|must|should|shall|is|are|has|have|needs?|can|will)\b"
    r"(?:(?!\bif\b).){0,90}?\b(?:contain(?:s|ed)?|include(?:s|d)?|hold|held|submit(?:ted)?|enter(?:ed)?"
    r"|upload(?:ed)?|record(?:ed)?|stor(?:e|ed)|disclosed?|fill\s+in|put\s+in(?:to)?|go\s+in(?:to)?)\b"
    r"|\bwhat\s+goes\s+in(?:to)?\b"
    r"|\bcontents?\s+of\b|\b(?:its|their)\s+contents\b",
    re.IGNORECASE,
)

#: Where one ask ends and the next begins: a sentence, "and" before a question word or an
#: auxiliary, or a comma before a question word.
_ASK_BREAK_RE = re.compile(
    r"(?<=[.?!;:])\s+|\n+"
    r"|,?\s+and\s+(?=(?:also\s+)?(?:what|which|who|whom|whose|how|why|where|when|do|does|did|is|are|can|could"
    r"|must|should|shall|will|would|may|has|have)\b)"
    r"|,\s+(?=(?:what|which|who|whom|whose|how|why|where|when)\b)",
    re.IGNORECASE,
)
#: An ask that names no subject of its own points back to the database with one of these.
_POINTS_BACK_RE = re.compile(r"\b(?:it|they|there|submit(?:ted)?|enter(?:ed)?|upload(?:ed)?|register)\b", re.IGNORECASE)
#: Content that is set elsewhere: personal data in Article 71(5), and what people must be told.
_OTHER_CONTENT_RE = re.compile(
    r"\b(?:what|which)\s+personal\s+data\b|\b(?:customers?|workers?|employees?|consumers?|affected\s+persons?)\b",
    re.IGNORECASE,
)
#: Testing in real-world conditions is registered with the information in Annex IX, not VIII.
_REAL_WORLD_RE = re.compile(r"\breal[- ]world\b", re.IGNORECASE)


def long_annex_enabled() -> bool:
    """``REGENOLD_LONG_ANNEX_TEXT``: default ON, deny-list opt-out. Cache-keyed in the route."""
    return os.getenv("REGENOLD_LONG_ANNEX_TEXT", "1").strip().lower() not in (
        "0", "false", "no", "off",
    )


def live_ask(question: str) -> str:
    """The question to answer now, without the earlier turns the route puts before it."""
    text = question or ""
    for marker in ("Target inquiry to answer:", "Latest question:"):
        if marker in text:
            return text.rsplit(marker, 1)[-1].strip()
    return text


def asks_for_annex_content(question: str, annex: str) -> bool:
    """True when the live question asks what ``annex`` (one of the table's) lists.

    Read ask by ask. The ask for content must name the subject itself ("what information must be
    submitted to register"), or point back to a subject named before it ("what is the EU database,
    and what must it contain"). Reading the question as a whole took "What must the technical
    documentation contain and who has to register the system?" for a question about Annex VIII.
    """
    spec = LONG_ANNEXES.get(annex)
    live = live_ask(question)
    if not spec or _REAL_WORLD_RE.search(live):
        return False
    subject_named = False
    for ask in _ASK_BREAK_RE.split(live):
        names_it = bool(spec.subject.search(ask))
        if (
            _CONTENT_ASK_RE.search(ask)
            and not _OTHER_CONTENT_RE.search(ask)
            and (names_it or (subject_named and _POINTS_BACK_RE.search(ask)))
        ):
            return True
        subject_named = subject_named or names_it
    return False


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
