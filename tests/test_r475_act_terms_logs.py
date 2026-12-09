"""R475 - ACT TERMS for "logs": the duty to keep logs belongs to high-risk AI systems.

Held-out check (``docs/measurements/r475/run_confirm.sh``), released rows 87 and 89, both
arms, both runs: asked whether logs must be kept for a use that is not high-risk, the
answer either said "Article 26(6) requires keeping its logs" without saying that the
duty follows the high-risk classification, or reached "no log-keeping duty" without
stating that the duty exists only for high-risk AI systems. The released criteria ask
for exactly that statement.
"""
from __future__ import annotations

import pytest

from app.data import graph_rag_prompts as P
from app.data.provision_text import get_provision_text

FLAG = "REGENOLD_ACT_TERMS_CLAUSE"
LOGS = (
    "As a deployer, do I need to keep logs if I use a powerful LLM for estimating whether "
    "customer payment confirmations are received via email?"
)
OFF_PURPOSE = (
    "We deployed a high-risk AI system in our company. We have a use in mind that is outside "
    "the intended use. Can we just go ahead with the new use and do we need to keep logs for it?"
)
MARKING_AND_LOGS = "Do I need to label the output and keep the logs?"


def test_the_clause_fires_on_a_logs_question(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    clause = P.act_terms_clause(LOGS)
    assert clause.startswith('\n\nACT TERMS: the question speaks of "logs".')
    assert "Article 26(6)" in clause and "Article 19" in clause and "Article 12" in clause
    assert "only to high-risk AI systems" in clause


def test_the_clause_covers_a_use_outside_the_intended_purpose(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    clause = P.act_terms_clause(OFF_PURPOSE)
    assert "Article 26(1)" in clause
    assert "classified on its own" in clause


@pytest.mark.parametrize(
    "question",
    [
        "What is the definition of a deployer?",
        "Is a catalogue of AI systems required?",  # "log" inside another word
        "Which technologies does the Act regulate?",
    ],
)
def test_the_clause_stays_silent_elsewhere(monkeypatch, question):
    monkeypatch.delenv(FLAG, raising=False)
    assert P.act_terms_clause(question) == ""


def test_only_the_live_turn_is_read(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    flat = (
        "Conversation so far:\nUser: Do I need to keep logs?\nAssistant: Yes.\n\n"
        "Latest question: What is the definition of a deployer?"
    )
    assert P.act_terms_clause(flat) == ""


def test_a_question_with_both_terms_gets_both_clauses(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    clause = P.act_terms_clause(MARKING_AND_LOGS)
    assert clause.count("ACT TERMS:") == 2
    assert "Article 50(2)" in clause and "Article 26(6)" in clause


def test_the_flag_turns_it_off(monkeypatch):
    monkeypatch.setenv(FLAG, "0")
    assert P.act_terms_clause(LOGS) == ""


@pytest.mark.parametrize(
    ("ref", "phrase"),
    [
        ("Article 26.6", "Deployers of high-risk AI systems shall keep the logs automatically generated"),
        ("Article 26.6", "at least six months"),
        ("Article 19.1", "Providers of high-risk AI systems shall keep the logs"),
        ("Article 12.1", "automatic recording of events (logs)"),
        ("Article 26.1", "in accordance with the instructions for use"),
    ],
)
def test_the_clause_is_grounded_in_the_statute(ref, phrase):
    assert phrase in (get_provision_text(ref) or "")


SUB_FLAG = "REGENOLD_ACT_TERMS_LOGS"


def test_the_logs_term_has_its_own_switch(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    monkeypatch.setenv(SUB_FLAG, "0")
    assert P.act_terms_clause(LOGS) == ""
    both = P.act_terms_clause(MARKING_AND_LOGS)
    assert both.count("ACT TERMS:") == 1 and "Article 50(2)" in both


def test_the_logs_switch_is_in_the_cache_key(monkeypatch):
    from app.routes.regenold import _engine_cache_key

    monkeypatch.setenv(SUB_FLAG, "0")
    off = _engine_cache_key(LOGS, None)
    monkeypatch.setenv(SUB_FLAG, "1")
    assert _engine_cache_key(LOGS, None) != off
