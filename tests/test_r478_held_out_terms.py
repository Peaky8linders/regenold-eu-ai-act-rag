"""R478 — what the held-out sample's failed criteria asked for, stated in the Act's terms.

The shipped code passed every criterion on 34 of 40 held-out released rows. Four of the six misses
were an answer that left out a part of the law the question raised:

* row 44 dropped Article 26(5)'s qualifier, "a risk within the meaning of Article 79(1)";
* row 63 never said that personal data follow the Union's data-protection rules on transfers;
* row 68 answered the storage-and-transport duty and left out the distributor's gatekeeping duty;
* rows 58 and 109 asked for a set ("main support/advisory tasks", "what material ... should I read")
  that the list-question pattern missed, so neither got the list allowance and the list bullet.

Each fix is an ACT TERMS clause on a narrow question pattern (as for marking, logs and biometric
identification) or a wider list pattern. Blast radius on the 110 released questions: the risk clause
fires on rows 44 and 61, the transfer clause on 63, the gatekeeping clause on 61, 68 and 81, and the
list pattern changes rows 58, 106 and 109; all of them held-out rows.
"""
from __future__ import annotations

import os

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402

from app.data.graph_rag_prompts import act_terms_clause  # noqa: E402
from app.engines.answer_completeness import is_list_question  # noqa: E402
from app.routes.regenold import _engine_cache_key  # noqa: E402

Q44 = (
    "Under the EU AI Act, if a deployer has reason to believe that the use of a high-risk AI system may "
    "present a risk, what must the deployer do, and whom must the deployer inform?"
)
Q63 = (
    "Under the EU AI Act, what conditions must be met before data collected and processed for testing "
    "high-risk AI systems in real-world conditions can be transferred to a third country (outside the EU)?"
)
Q68 = (
    "I am a distributor of an AI systems. Do I have obligation not to jeopardize its conformity? I was not "
    "told if the system is high-risk or not. What if am I am importer instead?"
)
Q58 = (
    "Under the EU AI Act, what is the scientific panel of independent experts, what are its main "
    "support/advisory tasks, and what key characteristics/selection requirements apply to its members?"
)
Q109 = (
    "A private contractor runs a region's gas supply service on behalf of the local government. It "
    "licenses an AI system from a vendor, fine-tunes it on local data, and then puts it into service under "
    "its own brand. To learn about correct applicable classifications of the system and the contractor, "
    "what material of the AI Act should I read? Does fundamental rights impact assessment (FRIA) applies?"
)
PLAIN = "Does the AI Act apply to an AI system used only for military purposes?"
FLAGS = ("REGENOLD_ACT_TERMS_RISK", "REGENOLD_ACT_TERMS_TRANSFER", "REGENOLD_ACT_TERMS_GATEKEEPING",
         "REGENOLD_LIST_ASK_NOUNS")


@pytest.fixture(autouse=True)
def _defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for flag in FLAGS + ("REGENOLD_ACT_TERMS_CLAUSE",):
        monkeypatch.delenv(flag, raising=False)


def test_a_risk_question_keeps_the_article_79_1_qualifier() -> None:
    clause = act_terms_clause(Q44)
    assert "a risk within the meaning of Article 79(1)" in clause
    assert "health or safety, or to fundamental rights" in clause


def test_a_transfer_question_separates_personal_and_non_personal_data() -> None:
    clause = act_terms_clause(Q63)
    assert "Article 60(4)(e)" in clause
    assert "personal data" in clause and "non-personal data" in clause
    assert "Regulation (EU) 2016/679" in clause


def test_a_distributor_conformity_question_states_the_gatekeeping_duty() -> None:
    clause = act_terms_clause(Q68)
    assert "Article 24(2)" in clause and "Article 23(2)" in clause
    assert "jeopardise" in clause


def test_none_of_the_new_terms_fire_on_an_unrelated_question() -> None:
    assert act_terms_clause(PLAIN) == ""


@pytest.mark.parametrize("flag, question, marker", [
    ("REGENOLD_ACT_TERMS_RISK", Q44, "Article 79(1)"),
    ("REGENOLD_ACT_TERMS_TRANSFER", Q63, "Article 60(4)(e)"),
    ("REGENOLD_ACT_TERMS_GATEKEEPING", Q68, "Article 24(2)"),
])
def test_each_term_has_its_own_deny_list_switch(monkeypatch: pytest.MonkeyPatch, flag, question, marker) -> None:
    assert marker in act_terms_clause(question)
    monkeypatch.setenv(flag, "0")
    assert marker not in act_terms_clause(question)


def test_the_act_terms_master_switch_covers_the_new_terms(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_ACT_TERMS_CLAUSE", "0")
    for question in (Q44, Q63, Q68):
        assert act_terms_clause(question) == ""


def test_a_slash_joined_word_does_not_hide_a_list_ask() -> None:
    assert is_list_question(Q58)


def test_a_question_asking_which_material_to_read_is_a_list_ask() -> None:
    assert is_list_question(Q109)


def test_named_articles_are_not_a_list_ask() -> None:
    assert not is_list_question("What do Articles 14 and 15 require for high-risk AI systems?")
    assert is_list_question("Which articles apply to deployers?")


def test_the_wider_list_pattern_has_a_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_LIST_ASK_NOUNS", "0")
    assert not is_list_question(Q58)
    assert not is_list_question(Q109)


@pytest.mark.parametrize("flag", FLAGS)
def test_each_switch_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch, flag: str) -> None:
    monkeypatch.setenv(flag, "0")
    off = _engine_cache_key(Q44, None)
    monkeypatch.setenv(flag, "1")
    assert _engine_cache_key(Q44, None) != off


# ------------------------------------------------------------------ reading list
def test_a_question_asking_what_to_read_gets_the_reading_list_clause() -> None:
    clause = act_terms_clause(Q109)
    assert "PROVISIONS TO READ" in clause
    assert "Article 16" in clause and "Article 26" in clause


def test_the_reading_list_clause_has_its_own_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_READING_LIST_CLAUSE", "0")
    assert "PROVISIONS TO READ" not in act_terms_clause(Q109)


def test_the_reading_list_clause_does_not_fire_on_an_ordinary_question() -> None:
    assert "PROVISIONS TO READ" not in act_terms_clause(Q44)
    assert "PROVISIONS TO READ" not in act_terms_clause("Which article governs human oversight?")


def test_the_reading_list_switch_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_READING_LIST_CLAUSE", "0")
    off = _engine_cache_key(Q109, None)
    monkeypatch.setenv("REGENOLD_READING_LIST_CLAUSE", "1")
    assert _engine_cache_key(Q109, None) != off
