"""R477 — cite the provision that answers the question, not the ones it leads to.

A generated answer's reference list is rebuilt from its prose, so every provision the
prose mentions tends to reach the wire: the classification route beside the Annex III use
case, the article a fine provision refers to, the obligations an "in addition to"
provision builds on, a sibling of the paragraph the question names. The released
benchmark key cites the operative provision only (1.31 references per keyed row), and
its reference-conciseness score charges every extra.

Three rules, each grounded in how the Act is drafted and checked against the released
key (see ``docs/measurements/r477/CHECKPOINT.md``):

A. **Classification route.** An Annex III point names the use case itself; Article 6(2)
   only says that Annex III systems are high-risk. With an Annex III reference on the
   wire, ``Article 6.2`` (and a bare ``Article 6``) is dropped unless the question names
   Article 6. In the released key Article 6 is cited beside Annex III on 3 of the 16 rows
   that cite Annex III. ``Article 6.1`` stays: Annex I only lists Union legislation, and
   the conditions are in Article 6(1) (cited together on 7 of 8 rows).
B. **Cross-reference of the operative provision.** When a cited paragraph's own text
   refers to another cited Article ("referred to in Article 5", "in addition to the
   obligations listed in Articles 53 and 54", "within the meaning of Article 79(1)"), the
   referring paragraph is the operative one and the referred Article is dropped, unless
   the question names that Article other than as a definition ("within the meaning of"),
   or the question rules out the referring paragraph's own subject ("not with systemic
   risk"). Article-to-Annex references are left alone: the key keeps the annex in some
   rows and both in others.
C. **Sibling of a named paragraph.** When the question names a paragraph ("as listed in
   Article 79(6)") and that paragraph is on the wire, other paragraphs of the same Article
   that the question does not name are dropped.

R478 adds two rules (``docs/measurements/r478/CHECKPOINT.md``):

D. **A reference the answer never names.** The reconcile pass keeps one reference the prose
   never names when it would otherwise empty the list, and a later pass then adds the
   provision the prose does name (row 66: ``Article 53.2``, a keyword anchor for "GPAI",
   beside the ``Article 51.1.b`` the answer is about). Once a reference the prose names is
   kept, a reference neither the prose nor the question names is dropped. References the
   reconcile pass protects are kept, and scenario questions are skipped, as reconcile skips
   them. Switch ``REGENOLD_CITATION_FOCUS_UNNAMED``.
E. **The question lists what it asks about.** When the question names two or more
   provisions and every one is cited, other provisions are dropped (row 91 asked about
   Annexes I, II and III; the wire added ``Article 5.1.h``). On all 110 released questions,
   each of the keyed rows that list two or more provisions expects only listed ones.
   Switch ``REGENOLD_CITATION_FOCUS_QUESTION_LIST``.

Never empties the list, never adds, never reorders. Fail-soft: any error returns the
input. Deny-list switch ``REGENOLD_CITATION_FOCUS`` (default ON) covers every rule.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable

_ON_DEFAULT = "1"

_HEAD_RE = re.compile(r"^(Article|Annex)\s+([0-9]+|[IVXLC]+)(?:\.(.*))?$")
_ARTICLE_MENTION_RE = re.compile(
    r"\bArticles?\s+(\d+)(?:\s*\(\d+\))*(?:\s*(?:,|and|or|to)\s*(\d+)(?:\s*\(\d+\))*)*",
)
_ARTICLE_NUMBER_RE = re.compile(r"\d+")
_QUESTION_ARTICLE_RE = re.compile(r"\bArt(?:icle|\.)?s?\s*(\d+)((?:\s*\(\s*\d+\s*\))*)", re.IGNORECASE)
_DEFINITIONAL_RE = re.compile(
    r"(?:within\s+the\s+meaning\s+of|as\s+defined\s+in|in\s+the\s+sense\s+of)\s+Art(?:icle|\.)?\s*$",
    re.IGNORECASE,
)
_NEGATOR_RE = re.compile(r"\b(?:not|without|no|non|never|neither|nor)\b", re.IGNORECASE)
_WORD_RE = re.compile(r"[a-z]{5,}")
_GENERIC = frozenset(
    "article articles annex paragraph point shall providers provider deployers deployer "
    "system systems regulation union referred accordance including where which their "
    "other those these under within model models general purpose obligations listed".split()
)


#: Rule E: a provision a question names ("Annex II", "Article 31"), head level.
_QUESTION_HEAD_RE = re.compile(r"\b(Article|Annex)\s+([0-9]+|[IVXLC]+)\b(?![IVXLC])")

_ANNEX_I_ROUTE_RE = re.compile(
    r"\bAnnex\s+I\b(?!\s*[IVX])|\bArticle\s+6\s*\(\s*1\s*\)|\bArticle\s+6\.1\b|safety\s+component",
    re.IGNORECASE,
)
#: Economic operators. Authorities are left out on purpose: a provider's duty that
#: refers to an authority's procedure (Article 20(2) -> 79) is still the provider's.
_ROLES = ("authorised representative", "provider", "deployer", "importer", "distributor", "manufacturer")


def _subject_role(text: str) -> str:
    """The operator a provision binds: the role named before its first "shall"."""
    head = (text or "").lower().split(" shall ", 1)[0]
    found = [(head.find(role), role) for role in _ROLES if role in head]
    return min(found)[1] if found else ""


def _mentions_role(question: str, role: str) -> bool:
    return re.search(rf"\b{role}s?\b", (question or "").lower()) is not None


def citation_focus_enabled() -> bool:
    """``REGENOLD_CITATION_FOCUS`` (default ON, deny-list)."""
    return os.getenv("REGENOLD_CITATION_FOCUS", _ON_DEFAULT).strip().lower() not in {
        "0", "off", "false", "no",
    }


def unnamed_drop_enabled() -> bool:
    """R478 rule D, ``REGENOLD_CITATION_FOCUS_UNNAMED`` (default ON, deny-list)."""
    return os.getenv("REGENOLD_CITATION_FOCUS_UNNAMED", _ON_DEFAULT).strip().lower() not in {
        "0", "off", "false", "no",
    }


def question_list_enabled() -> bool:
    """R478 rule E, ``REGENOLD_CITATION_FOCUS_QUESTION_LIST`` (default ON, deny-list)."""
    return os.getenv("REGENOLD_CITATION_FOCUS_QUESTION_LIST", _ON_DEFAULT).strip().lower() not in {
        "0", "off", "false", "no",
    }


def _parts(ref: str) -> tuple[str, str, str] | None:
    m = _HEAD_RE.match(ref.strip())
    if not m:
        return None
    return m.group(1), m.group(2), m.group(3) or ""


def _referred_articles(text: str) -> set[str]:
    """Article numbers a provision's text refers to (``Articles 53 and 54`` -> 53, 54)."""
    found: set[str] = set()
    for m in _ARTICLE_MENTION_RE.finditer(text or ""):
        span = text[m.start():m.end()]
        # Drop the parenthesised paragraph numbers before reading the article numbers.
        found.update(_ARTICLE_NUMBER_RE.findall(re.sub(r"\(\d+\)", "", span)))
    return found


def _question_articles(question: str) -> tuple[set[str], set[str], set[tuple[str, str]]]:
    """Articles the question names; those named only as a definition; paragraphs named."""
    named: set[str] = set()
    definitional: set[str] = set()
    paragraphs: set[tuple[str, str]] = set()
    for m in _QUESTION_ARTICLE_RE.finditer(question or ""):
        number = m.group(1)
        before = question[: m.start()] + "Article"
        if _DEFINITIONAL_RE.search(before[-60:]):
            definitional.add(number)
        else:
            named.add(number)
        para = re.findall(r"\d+", m.group(2) or "")
        if para:
            paragraphs.add((number, para[0]))
    return named, definitional - named, paragraphs


def _negated(text: str, words: set[str], window: int = 3) -> set[str]:
    """The ``words`` that ``text`` puts a negator within ``window`` words before."""
    # Hyphenated words are one token: "non-compliance" is a noun, not a negated word.
    tokens = re.findall(r"[a-z]+(?:-[a-z]+)*", (text or "").lower())
    return {
        token for i, token in enumerate(tokens)
        if token in words and any(_NEGATOR_RE.fullmatch(t) for t in tokens[max(0, i - window):i])
    }


def _rules_out(question: str, words: set[str], own_text: str = "") -> bool:
    """True when the question negates one of ``words`` that the referring text does not.

    R478 — a negation the referring provision's own text makes the same way is its own
    condition, not a ruling-out: released row 61 asked about a system "not in conformity",
    which is the condition Article 24(2) states ("is not in conformity with the
    requirements"), and the guard kept the Article 79 that 24(2) refers to. The Act's own
    phrasing is read with a five-word window: Article 24(4) says "not to be in conformity".
    """
    return bool(_negated(question, words) - _negated(own_text, words, window=5))


def _head(ref: str) -> str:
    p = _parts(ref)
    return f"{p[0]} {p[1]}" if p else ref


def _unnamed_drop(
    references: list[str],
    question: str,
    answer: str,
    protected: frozenset[str],
    described: Callable[[str, str], bool],
) -> list[str]:
    """Rule D: keep references the prose or the question names, once one the prose names is kept."""
    if not any(described(r, answer) for r in references):
        return references
    return [
        r for r in references
        if r in protected or described(r, answer) or described(r, question)
    ]


def _question_list(references: list[str], question: str) -> list[str]:
    """Rule E: the question lists two or more provisions and all are cited: drop the others."""
    asked = {f"{kind} {number}" for kind, number in _QUESTION_HEAD_RE.findall(question or "")}
    if len(asked) < 2:
        return references
    heads = {r: _head(r) for r in references}
    if not asked <= set(heads.values()):
        return references
    return [r for r in references if heads[r] in asked]


def focus_citations(
    references: list[str],
    question: str,
    answer: str = "",
    *,
    protected: frozenset[str] = frozenset(),
    described: Callable[[str, str], bool] | None = None,
    scenario: bool | None = None,
) -> list[str]:
    """Apply rules A to E to a generated answer's reference list.

    ``protected`` are references rule D must keep (the route passes the reconcile pass's
    protected set). ``described`` and ``scenario`` default to the route's own readings
    (``_reference_described_in_prose``, ``_looks_like_scenario_shape``) so rule D drops
    exactly what the reconcile pass would.
    """
    if len(references) < 2 or not citation_focus_enabled():
        return references
    try:
        from app.data.provision_text import get_provision_text  # noqa: PLC0415

        named, definitional, named_paragraphs = _question_articles(question)
        parsed = {ref: _parts(ref) for ref in references}
        drop: set[str] = set()

        # A. classification route beside an Annex III use case. Not when the answer also
        # takes the Annex I product route, where Article 6 states the conditions.
        if (
            any(p and p[0] == "Annex" and p[1] == "III" for p in parsed.values())
            and "6" not in named
            and not _ANNEX_I_ROUTE_RE.search(answer or "")
        ):
            for ref, p in parsed.items():
                if p and p[0] == "Article" and p[1] == "6" and (p[2] == "" or p[2].split(".")[0] == "2"):
                    drop.add(ref)

        if described is None:
            from app.routes import (
                regenold as _route,  # loaded by the caller; no cycle at import
            )

            described = _route._reference_described_in_prose

        # B. cross-references made by a cited paragraph's own text.
        texts = {
            ref: get_provision_text(ref) or ""
            for ref, p in parsed.items()
            if p and p[0] == "Article" and p[2]
        }
        for referrer, text in texts.items():
            r_head = parsed[referrer][1]
            mentioned = _referred_articles(text) - {r_head}
            if not mentioned:
                continue
            for ref, p in parsed.items():
                if ref in drop or ref == referrer or not p or p[0] != "Article" or p[1] == r_head:
                    continue
                if p[1] not in mentioned or p[1] in named:
                    continue
                # R480 — a referrer the answer never names cannot drop a provision it does name:
                # rule D then dropped the referrer too, and released row 65 lost Article 71.
                if described(ref, answer or "") and not described(referrer, answer or ""):
                    continue
                # Mutual reference: no operative side to prefer.
                other = texts.get(ref) or get_provision_text(ref) or ""
                if r_head in _referred_articles(other):
                    continue
                # The question rules out the referring paragraph's own subject
                # ("even if not with systemic risk" beside Article 55(1)).
                own = {w for w in _WORD_RE.findall(text.lower()) if w not in _GENERIC}
                if _rules_out(question, own, text):
                    continue
                # The referred provision binds another operator the question asks about
                # (a distributor's duty refers to the importer's: both are operative).
                ref_role, own_role = _subject_role(other), _subject_role(text)
                if ref_role and ref_role != own_role and _mentions_role(question, ref_role):
                    continue
                drop.add(ref)

        # C. siblings of a paragraph the question names.
        for number, para in named_paragraphs:
            if f"Article {number}.{para}" not in references and not any(
                r.startswith(f"Article {number}.{para}.") for r in references
            ):
                continue
            for ref, p in parsed.items():
                if p and p[0] == "Article" and p[1] == number and p[2]:
                    if p[2].split(".")[0] != para and (number, p[2].split(".")[0]) not in named_paragraphs:
                        drop.add(ref)

        kept = [r for r in references if r not in drop] or references

        # D. a reference the answer never names, beside one it names.
        if len(kept) >= 2 and unnamed_drop_enabled():
            if scenario is None:
                from app.routes import regenold as _route  # noqa: PLC0415

                scenario = bool(_route._looks_like_scenario_shape(question))
            if not scenario:
                kept = _unnamed_drop(kept, question, answer, protected, described) or kept

        # E. the question lists the provisions it asks about.
        if len(kept) >= 2 and question_list_enabled():
            kept = _question_list(kept, question) or kept

        return kept
    except Exception:  # noqa: BLE001 — never 500 the route on a precision pass
        return references
