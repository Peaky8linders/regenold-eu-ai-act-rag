"""R475 - a definition question cites every definition it asks for and the answer gives.

Released row 47 asks for the definitions of (a) "conformity assessment body" and
(b) "conformity assessment". The answer states both, citing Article 3(21) and Article
3(20); the wire carried ``Article 3.21`` only, and the key expects both. R456 keeps an
Article 3 point only when the question uses the term it defines; this is the mirror: on
an explicit definition ask, a point whose term the question uses and whose paragraph the
answer names is cited. Replay over 144 recorded answers: only that row changes (strict
50 -> 100), reference conciseness unchanged.
"""
from __future__ import annotations

import os

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402

from app.routes.regenold import (  # noqa: E402
    _definition_ask_cite_enabled,
    _definition_ask_leaves,
    _engine_cache_key,
)

FLAG = "REGENOLD_DEFINITION_ASK_CITE"
_Q = (
    'Under Regulation (EU) 2024/1689, what is the definition of (a) a "conformity assessment '
    'body" and (b) "conformity assessment"?'
)
_ANSWER = (
    'Article 3(21) defines a "conformity assessment body" as a body that performs third-party '
    'conformity assessment activities, including testing, certification and inspection. Article '
    '3(20) defines "conformity assessment" as the process of demonstrating whether the '
    "requirements in Chapter III, Section 2 for a high-risk AI system have been met."
)


def test_both_asked_definitions_are_cited() -> None:
    assert _definition_ask_leaves(_ANSWER, ["Article 3.21"], (_Q,)) == ["Article 3.21", "Article 3.20"]


def test_only_on_a_definition_ask() -> None:
    question = "Must a conformity assessment body be independent of the provider?"
    assert _definition_ask_leaves(_ANSWER, ["Article 3.21"], (question,)) == ["Article 3.21"]


def test_only_a_term_the_question_uses() -> None:
    question = 'What is the definition of a "conformity assessment body"?'
    answer = _ANSWER + ' A "notified body" is defined in Article 3(22).'
    out = _definition_ask_leaves(answer, ["Article 3.21"], (question,))
    assert "Article 3.22" not in out


def test_article_3_must_already_be_on_the_wire() -> None:
    assert _definition_ask_leaves(_ANSWER, ["Article 43.1"], (_Q,)) == ["Article 43.1"]


def test_a_point_already_cited_is_not_repeated() -> None:
    refs = ["Article 3.21", "Article 3.20"]
    assert _definition_ask_leaves(_ANSWER, refs, (_Q,)) == refs


def test_the_flag_is_on_by_default_and_deny_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    assert _definition_ask_cite_enabled() is True
    monkeypatch.setenv(FLAG, "off")
    assert _definition_ask_cite_enabled() is False


def test_the_flag_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(FLAG, "0")
    off = _engine_cache_key(_Q, None)
    monkeypatch.setenv(FLAG, "1")
    assert _engine_cache_key(_Q, None) != off
