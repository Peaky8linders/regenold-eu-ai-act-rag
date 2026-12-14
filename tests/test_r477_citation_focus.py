"""R477 — citation focus: cite the operative provision, not its route or cross-references.

Every case is a recorded generated answer's wire against the released benchmark key
(``docs/measurements/r477/citation_focus_replay.py``: 182 distinct answers, 35 changed,
reference conciseness 71.7 -> 79.1, loose and strict found unchanged on every answer).
"""
from __future__ import annotations

import pytest

from app.integrations.regenold.citation_focus import focus_citations

DROPS = [
    # (row, question, wire before, wire after)
    (13, "Which AI systems used in education or vocational training should be classified as high-risk according to the EU AI Act?",
     ["Article 6.2", "Annex III.3"], ["Annex III.3"]),
    (92, "Is irregular migration a topic considered in the AI Act? If so, to what risk category does it belong?",
     ["Article 6.2", "Annex III.7.b"], ["Annex III.7.b"]),
    (15, "What are the administrative fines for non-compliance with the prohibition of the AI practices?",
     ["Article 99.3", "Article 5.1"], ["Article 99.3"]),
    (52, "Under the EU AI Act, what additional obligations apply to providers of a general-purpose AI model that is classified as a model with systemic risk?",
     ["Article 55.1", "Article 53"], ["Article 55.1"]),
    (78, "A provider becomes aware of a risk (within the meaning of Article 79(1)) for their high-risk AI system. Does the provider need to take immediate corrective action OR immediately investigate the causes OR both?",
     ["Article 20.2", "Article 79.2"], ["Article 20.2"]),
    (53, "Under the EU AI Act, what are the four grounds on which non-compliance with the Act may be alleged (as listed in Article 79(6))?",
     ["Article 79.6", "Article 79.5", "Article 5.1.h", "Article 50"], ["Article 79.6"]),
]

KEEPS = [
    # The question rules out the citing paragraph's subject: Article 53 is the operative one.
    (98, "Do providers of GPAI systems, even if not with systemic risk, have an obligation to extensively shield their models from adversarial attacks?",
     ["Article 53", "Article 55.1"], ""),
    # Two operators asked about: the distributor's duty refers to the importer's.
    (68, "I am a distributor of an AI systems. Do I have obligation not to jeopardize its conformity? What if am I am importer instead?",
     ["Article 24.1", "Article 23.4"], ""),
    # The answer takes the Annex I product route, where Article 6 states the conditions.
    (84, "Does the AI Act prohibit or classifies as high-risk the use of AI in drones? And what if it's just a toy drone?",
     ["Article 6.2", "Article 5", "Annex III.1.a"],
     "A toy drone is high-risk under Article 6(1) only if toy-safety law requires third-party conformity assessment."),
    # The question names Article 6(2).
    (95, 'What is an "area" and what is a "use case" for high-risk as per Article 6(2)? How many areas exist?',
     ["Article 6.2", "Annex III"], ""),
    # Article-to-Annex delegations are left alone (the key goes both ways).
    (93, "What information must providers of general-purpose AI models give to downstream providers?",
     ["Article 53.1.b", "Annex XII.2"], ""),
    (43, "What specific information must a provider submit regarding testing of a high-risk AI system in real-world conditions?",
     ["Article 60.4.c", "Annex IX.2"], ""),
]


@pytest.mark.parametrize("row, question, before, after", DROPS, ids=[f"row{c[0]}" for c in DROPS])
def test_route_and_cross_referenced_provisions_are_dropped(row, question, before, after):
    assert focus_citations(before, question) == after


@pytest.mark.parametrize("row, question, before, answer", KEEPS, ids=[f"row{c[0]}" for c in KEEPS])
def test_guards_keep_the_wire(row, question, before, answer):
    assert focus_citations(before, question, answer) == before


def test_article_6_1_stays_beside_annex_iii():
    refs = ["Article 6.1", "Annex I", "Annex III.5.d"]
    assert focus_citations(refs, "Is an AI triage tool in an emergency medical device high-risk?") == refs


def test_never_empties_adds_or_reorders():
    assert focus_citations(["Article 6.2"], "Which risk category?") == ["Article 6.2"]
    refs = ["Annex III.3", "Article 6.2", "Article 14.4"]
    out = focus_citations(refs, "Which education systems are high-risk?")
    assert out == ["Annex III.3", "Article 14.4"]


def test_the_switch_turns_the_pass_off(monkeypatch):
    monkeypatch.setenv("REGENOLD_CITATION_FOCUS", "0")
    assert focus_citations(["Article 6.2", "Annex III.3"], "Which education systems are high-risk?") == [
        "Article 6.2", "Annex III.3"]
