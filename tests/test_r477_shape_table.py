"""R477 — the tightened word table of the ``shape`` profile (the default).

The R475 table landed generated answers at a median 1.06x their target and 26 words per
criterion, against a floor of about 12; the long answers carried material no criterion
asks for. The R477 table states about 14 words per expected criterion per question shape
and keeps the whole-list allowance. ``REGENOLD_SHAPE_TABLE=r475`` restores the old table.
"""
from __future__ import annotations

import pytest

from app.engines import answer_need as an

YES_NO = (
    "Does the technical documentation of a high-risk AI system require to provide "
    "specifications regarding the required hardware?"
)
YES_NO_FOLLOW_UP = "Is a CV-screening tool high-risk? Which provision says so?"
OPEN_ONE = "Which article of the EU AI Act governs human oversight measures?"
OPEN_TWO = "What is an AI regulatory sandbox? Who sets it up?"
OPEN_THREE = "What is a deployer? What must it do? When do its duties apply?"
LIST = "Which AI systems used in education are classified as high-risk?"
WHOLE_LIST = "List all the elements the quality management system must include under Article 17."


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    for name in ("REGENOLD_NEED_TARGET_PROFILE", "REGENOLD_SHAPE_TABLE", "REGENOLD_NEED_TARGET_SCALE"):
        monkeypatch.delenv(name, raising=False)


def test_the_default_table_is_r477():
    assert an.shape_table() == "r477"
    assert an.answer_need(YES_NO, "").target_words == 24
    assert an.answer_need(OPEN_ONE, "").target_words == 46


@pytest.mark.parametrize("lead, asks, asks_list, whole, words", [
    ("verdict", 1, False, False, 24),
    ("verdict", 2, False, False, 36),
    ("verdict", 4, False, False, 36),
    ("open", 1, False, False, 46),
    ("open", 2, False, False, 52),
    ("open", 3, False, False, 64),
    ("open", 6, False, False, 64),
    ("open", 1, True, False, 70),
    ("open", 1, True, True, 106),
])
def test_r477_table(lead, asks, asks_list, whole, words):
    assert an._shape_target_words(lead, asks, asks_list, whole) == words


def test_the_whole_list_allowance_is_kept():
    need = an.answer_need(WHOLE_LIST, "")
    assert need.target_words >= 100


def test_r475_switches_back(monkeypatch):
    monkeypatch.setenv("REGENOLD_SHAPE_TABLE", "r475")
    assert an.answer_need(YES_NO, "").target_words == 30
    assert an.answer_need(OPEN_ONE, "").target_words == 58


def test_an_unknown_table_keeps_the_default(monkeypatch):
    monkeypatch.setenv("REGENOLD_SHAPE_TABLE", "r476")
    assert an.shape_table() == "r477"


def test_the_ceiling_follows_the_table():
    from app.data import graph_rag_prompts as prompts

    message = prompts.build_evidence_answer_user(YES_NO, "evidence")
    assert "At most 24 words" in message


def test_the_tables_have_different_cache_keys(monkeypatch):
    from app.routes.regenold import _engine_cache_key

    default = _engine_cache_key(OPEN_ONE, None)
    monkeypatch.setenv("REGENOLD_SHAPE_TABLE", "r475")
    assert _engine_cache_key(OPEN_ONE, None) != default


@pytest.mark.parametrize("question, asks", [
    ("We have a use in mind outside the intended use. Can we just go ahead with the new use and do we need to keep logs for it?", 2),
    ("Is it high-risk and must we register it?", 2),
    ("Does the provider need to investigate, and must it inform the authority?", 2),
    ("Is a system high-risk and do not forget the logs?", 1),
    ("Is biometric verification prohibited and high-risk?", 1),
])
def test_a_yes_no_ask_joined_by_and_counts_twice(question, asks):
    assert an.ask_shape(question) == ("verdict", asks)


def test_joined_asks_are_counted_only_under_the_r477_table(monkeypatch):
    monkeypatch.setenv("REGENOLD_SHAPE_TABLE", "r475")
    assert an.ask_shape("Is it high-risk and must we register it?") == ("verdict", 1)


def test_the_clarity_rule_closes_the_length_limit(monkeypatch):
    from app.data import graph_rag_prompts as prompts

    message = prompts.build_evidence_answer_user(YES_NO, "evidence")
    assert "* Stay within the word and sentence ceiling above, and keep it plain" in message
    monkeypatch.setenv("REGENOLD_CONCISE_CLARITY", "0")
    assert "Stay within the word and sentence ceiling" not in prompts.build_evidence_answer_user(YES_NO, "evidence")


def test_a_list_member_is_kept_whole(monkeypatch):
    from app.data import graph_rag_prompts as prompts

    q = ("Under the EU AI Act, what specific information must a provider submit regarding testing "
         "of a high-risk AI system in real-world conditions outside an AI regulatory sandbox?")
    assert "Keep each member whole, in the Act's words" in prompts.build_evidence_answer_user(q, "evidence")
    monkeypatch.setenv("REGENOLD_CONCISE_CLARITY", "0")
    assert "Keep each member whole" not in prompts.build_evidence_answer_user(q, "evidence")
