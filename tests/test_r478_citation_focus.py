"""R478 — two more citation-focus rules, each measured before it shipped.

D. **A reference the answer never names.** The reconcile pass keeps one reference the prose never
   names when none of the list is named (its floor), and a later pass then adds the provision the
   prose does name: released row 66 shipped ``Article 53.2`` (a keyword anchor for "GPAI") beside
   the ``Article 51.1.b`` its answer is about. Once a reference the prose names is on the list, a
   reference neither the prose nor the question names is dropped (refs the reconcile pass protects,
   such as an Article 3 definition, are kept; scenario questions are skipped, as reconcile skips them).
E. **The question lists what it asks about.** When the question names two or more provisions and
   every one of them is cited, other provisions are dropped (row 91 asked about Annexes I, II and III
   and the wire added ``Article 5.1.h``).

Replay over every recorded generated answer since 23 November with the released scorer
(``docs/measurements/r478/citation_rules_replay.py``, 232 answers on 58 rows): D changes 18 answers
on 6 rows, reference conciseness 80.5 -> 83.5, 18 better and 0 worse; E changes 3 answers on row 91;
loose and strict found unchanged on every answer for both. An annex-referrer rule (drop Article N
beside an annex "referred to in Article N") was measured and rejected: 15 answers lost a keyed
reference. So was a rule dropping Annex III beside Article 6(3): every released key citing
Article 6(3) cites it alone, but our answers also cite 6(3) on rows whose key expects Annex III
(49 and 88), and the rule lost an expected reference on both.
"""
from __future__ import annotations

import os

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402

from app.integrations.regenold.citation_focus import (  # noqa: E402
    focus_citations,
    question_list_enabled,
    unnamed_drop_enabled,
)
from app.routes.regenold import _engine_cache_key  # noqa: E402

Q66 = (
    'What are the conditions to classify general-purpose AI (GPAI) model as "GPAI model with systemic '
    'risk"? Do all need to be met at the same time?'
)
A66 = (
    "No, the conditions do not all need to be met at once. Under Article 51(1), a general-purpose AI "
    "model is classified as a general-purpose AI model with systemic risk if it meets any one of two "
    "alternative conditions. The first, under Article 51(1)(a), is that it has high impact capabilities. "
    "The second, under Article 51(1)(b), is a Commission decision."
)
Q91 = (
    "Do Annex I, Annex II, and Annex III all have to deal with high-risk AI classifications? If not, "
    "which doesn't/do not, and what is/are it/they about?"
)
A91 = (
    "No. Annex II lists the serious criminal offences for which law enforcement may use real-time remote "
    "biometric identification in public spaces under Article 5(1)(h). Only Annex I's harmonisation "
    "legislation and Annex III's use cases classify high-risk systems."
)


@pytest.fixture(autouse=True)
def _defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for flag in ("REGENOLD_CITATION_FOCUS", "REGENOLD_CITATION_FOCUS_UNNAMED", "REGENOLD_CITATION_FOCUS_QUESTION_LIST"):
        monkeypatch.delenv(flag, raising=False)


# --------------------------------------------------------------------------- D
def test_a_reference_the_answer_never_names_is_dropped_beside_one_it_names() -> None:
    assert focus_citations(["Article 53.2", "Article 51.1.b"], Q66, A66) == ["Article 51.1.b"]


def test_nothing_is_dropped_when_the_answer_names_none_of_the_list() -> None:
    answer = "A general-purpose AI model has systemic risk when it has high impact capabilities."
    assert focus_citations(["Article 53.2", "Article 51.1.b"], Q66, answer) == ["Article 53.2", "Article 51.1.b"]


def test_a_reference_the_question_names_is_kept() -> None:
    question = Q66 + " And what does Article 53 add?"
    assert focus_citations(["Article 53.2", "Article 51.1.b"], question, A66) == ["Article 53.2", "Article 51.1.b"]


def test_a_protected_reference_is_kept() -> None:
    assert focus_citations(
        ["Article 3.63", "Article 51.1.b"], Q66, A66, protected=frozenset({"Article 3.63"})
    ) == ["Article 3.63", "Article 51.1.b"]


def test_a_plural_article_mention_counts_as_named() -> None:
    answer = "Arts. 4 and 50 set the AI literacy and transparency duties that apply here."
    assert focus_citations(["Article 4", "Article 50.1"], "Which duties apply to a chatbot?", answer) == [
        "Article 4", "Article 50.1",
    ]


def test_an_annex_the_answer_names_is_kept() -> None:
    answer = "Article 11(1) requires technical documentation containing the elements set out in Annex IV."
    assert focus_citations(["Annex IV", "Article 11.1"], "What must the documentation contain?", answer) == [
        "Annex IV", "Article 11.1",
    ]


def test_a_scenario_question_is_left_alone() -> None:
    scenario = (
        "We are a deployer, offering a chatbot for customer service that also screens job applicants. "
        "What do we need to do?"
    )
    answer = "Under Article 26(1), the deployer must use the system in accordance with its instructions."
    refs = ["Article 50.1", "Article 26.1"]
    assert focus_citations(refs, scenario, answer) == refs


def test_the_unnamed_rule_has_its_own_deny_list_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    assert unnamed_drop_enabled() is True
    monkeypatch.setenv("REGENOLD_CITATION_FOCUS_UNNAMED", "0")
    assert unnamed_drop_enabled() is False
    assert focus_citations(["Article 53.2", "Article 51.1.b"], Q66, A66) == ["Article 53.2", "Article 51.1.b"]
    monkeypatch.setenv("REGENOLD_CITATION_FOCUS_UNNAMED", "")
    assert unnamed_drop_enabled() is True


# --------------------------------------------------------------------------- E
def test_the_provisions_the_question_lists_are_kept_and_the_others_dropped() -> None:
    refs = ["Annex II", "Article 5.1.h", "Annex III", "Annex I"]
    assert focus_citations(refs, Q91, A91) == ["Annex II", "Annex III", "Annex I"]


def test_the_question_list_rule_needs_every_listed_provision_on_the_wire() -> None:
    refs = ["Annex II", "Article 5.1.h", "Annex III"]
    assert focus_citations(refs, Q91, A91) == refs


def test_the_question_list_rule_needs_two_listed_provisions() -> None:
    question = "What does Annex II list?"
    refs = ["Annex II", "Article 5.1.h"]
    assert focus_citations(refs, question, A91) == refs


def test_the_question_list_rule_has_its_own_deny_list_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    assert question_list_enabled() is True
    monkeypatch.setenv("REGENOLD_CITATION_FOCUS_QUESTION_LIST", "0")
    assert question_list_enabled() is False
    refs = ["Annex II", "Article 5.1.h", "Annex III", "Annex I"]
    assert focus_citations(refs, Q91, A91) == refs


# ------------------------------------------------------------------ both
def test_the_master_switch_turns_both_rules_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_CITATION_FOCUS", "0")
    assert focus_citations(["Article 53.2", "Article 51.1.b"], Q66, A66) == ["Article 53.2", "Article 51.1.b"]
    refs = ["Annex II", "Article 5.1.h", "Annex III", "Annex I"]
    assert focus_citations(refs, Q91, A91) == refs


@pytest.mark.parametrize("flag", ["REGENOLD_CITATION_FOCUS_UNNAMED", "REGENOLD_CITATION_FOCUS_QUESTION_LIST"])
def test_each_switch_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch, flag: str) -> None:
    monkeypatch.setenv(flag, "0")
    off = _engine_cache_key(Q66, None)
    monkeypatch.setenv(flag, "1")
    assert _engine_cache_key(Q66, None) != off


# ------------------------------------------------------- rule B's negation guard
Q61 = (
    "What must a distributor do if it considers a high-risk AI system is not in conformity with the "
    "Act's requirements? Additionally, what extra steps are required if the system presents a risk "
    "within the meaning of Article 79(1)?"
)
A61 = (
    "Under Article 24(2), a distributor that considers a high-risk AI system non-compliant must not make "
    "it available until it is brought into conformity. Article 24(4) requires corrective action. If the "
    "system presents a risk under Article 79(1), the distributor must inform the provider or importer."
)


def test_a_negation_the_referring_text_shares_does_not_rule_it_out() -> None:
    """"not in conformity" is Article 24(2)'s own condition, so 24(2) still refers Article 79 away."""
    refs = ["Article 24.4", "Article 24.2", "Article 79.1"]
    assert focus_citations(refs, Q61, A61) == ["Article 24.4", "Article 24.2"]


def test_a_negation_that_rules_out_the_referring_subject_still_keeps_the_article() -> None:
    question = (
        "Do providers of GPAI systems, even if not with systemic risk, have an obligation to extensively "
        "shield their models from adversarial attacks?"
    )
    assert focus_citations(["Article 53", "Article 55.1"], question, "") == ["Article 53", "Article 55.1"]
