"""R477 — the prepared risk-categories answer, and the rephrasings that reach it.

Released row 21 ("What are all the risk categories in the EU AI Act?") failed its criterion
"If states 'limited risk', should clarify it's not a legal definition": the intercept said
"Limited-risk systems carry the Article 50 transparency duties" with no caveat. The Act as
adopted never uses "limited risk" or "minimal risk" as a category (the only "limited risks"
is recital 53, in another sense). Separately, verb-final rephrasings ("Which risk levels
does the AI Act define?") were not recognised and got an unrelated draft offline.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.engines._graph_rag_impl import _detect_risk_framework_inquiry

ROW_21 = "What are all the risk categories in the EU AI Act?"

REPHRASINGS = [
    "Which risk levels does the AI Act define?",
    "What risk categories exist under the AI Act?",
    "Which risk categories are defined in the EU AI Act?",
    "How many risk categories does the AI Act have?",
]

# These name no Act, so offline the scope gate declines them before the engine runs (live,
# the model-based scope gate decides); the detector itself must still recognise them.
BARE_REPHRASINGS = [
    "How many risk tiers are there?",
    "Which risk classes does the Regulation establish?",
]

NOT_TAXONOMY = [
    "Which risk category does my chatbot fall into?",
    "Which risk level applies to a CV screening tool?",
    "Does the EU AI Act classify AI systems used for irregular migration, and if so, under which risk category?",
    "What risk management system does Article 9 require?",
    "How many risk categories apply to a toy drone?",
]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("P2P_GRAPH_RAG_PROVIDER", "cli")
    monkeypatch.setenv("OPENAI_API_BASE", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("REGENOLD_EXTERNAL_EMBEDDINGS", "0")
    monkeypatch.setenv("P2P_REGENOLD_API_KEY", "r477-test-key")
    from app.main import app

    return TestClient(app, headers={"X-Regenold-Api-Key": "r477-test-key"})


def _ask(client, question: str) -> dict:
    response = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": question}])
    assert response.status_code == 200
    return response.json()


def test_row_21_names_every_category_and_says_limited_risk_is_shorthand(client):
    answer = _ask(client, ROW_21)["answer"]
    for category in ("unacceptable risk", "high risk", "transparency risk", "minimal or no risk", "systemic risk"):
        assert category in answer.lower(), category
    # One short sentence per category: the tone judge marked the one-sentence version unclear.
    assert answer.count(". ") >= 5, answer
    assert '"Limited risk" is common shorthand for the Article 50 category, not a term the Act defines.' in answer
    assert "applies only to general-purpose AI models" in answer
    # The legally wrong Chapter V span must never come back (R264/R268).
    assert "Articles 51 to 55" not in answer


@pytest.mark.parametrize("question", REPHRASINGS)
def test_rephrasings_reach_the_same_answer(client, question):
    assert _detect_risk_framework_inquiry(question)
    assert _ask(client, question)["answer"] == _ask(client, ROW_21)["answer"]


@pytest.mark.parametrize("question", BARE_REPHRASINGS)
def test_bare_rephrasings_are_recognised(question):
    assert _detect_risk_framework_inquiry(question)


@pytest.mark.parametrize("question", NOT_TAXONOMY)
def test_specific_system_and_risk_management_questions_do_not_match(question):
    assert not _detect_risk_framework_inquiry(question)


@pytest.mark.parametrize("question", REPHRASINGS + BARE_REPHRASINGS)
def test_the_rephrasings_follow_the_rephrasing_switch(monkeypatch, question):
    monkeypatch.setenv("REGENOLD_STATUTORY_REPHRASINGS", "0")
    assert not _detect_risk_framework_inquiry(question)
