"""R475 - an annex a retrieved article delegates its content to reaches the evidence.

Released row 43 asks what information must be submitted and kept up to date for testing
in real-world conditions. Article 60(4)(c) answers "the information specified in Annex
IX", and the five items are in Annex IX. The evidence carried Article 60 and not the
annex, so every recorded answer (61 to 134 words, four stated lengths) pointed at "the
Annex IX registration information" and failed 3 of the 5 criteria.

``_expand_referenced_annexes_and_recitals`` looked for annex mentions in the KB SUMMARY of
each retrieved provision and added the annex's SUMMARY. It now also reads the retrieved
articles' verbatim text for a delegation ("specified in Annex IX") and, when the annex is
short and the question shares its subject, adds the annex's verbatim text.
"""
from __future__ import annotations

import os
from unittest.mock import patch

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from app.config import settings  # noqa: E402
from app.engines._graph_rag_impl import _delegated_annexes, _question_shares_subject  # noqa: E402
from app.main import app  # noqa: E402
from app.routes.regenold import _engine_cache_key  # noqa: E402

_KEY = "regenold-r475-eval-key"
FLAG = "REGENOLD_DELEGATED_ANNEX_TEXT"

REAL_WORLD_TESTING = (
    "Under the EU AI Act, what specific information must a provider/prospective provider "
    "submit (and keep up to date) regarding testing of a high-risk AI system in real-world "
    "conditions outside an AI regulatory sandbox?"
)
ANNEX_IX_ITEM = "A summary of the main characteristics of the plan for testing in real world conditions"


def test_a_delegation_names_its_annex() -> None:
    text = (
        "registered the testing in real world conditions with a Union-wide unique single "
        "identification number and with the information specified in Annex IX; the provider"
    )
    assert _delegated_annexes(text) == ["Annex IX"]


def test_a_pointer_into_an_annex_is_not_a_delegation() -> None:
    assert _delegated_annexes("high-risk AI systems referred to in point 2 of Annex III") == []


def test_each_annex_is_listed_once_in_order() -> None:
    text = "the elements set out in Annex XI and the information set out in Annex XII, as set out in Annex XI"
    assert _delegated_annexes(text) == ["Annex XI", "Annex XII"]


def test_a_delegation_carries_the_noun_it_delegates() -> None:
    from app.engines._graph_rag_impl import _delegations

    text = "number and with the information specified in Annex IX; on the basis of the criteria set out in Annex XIII"
    assert _delegations(text) == [("Annex IX", "information"), ("Annex XIII", "criteria")]


def test_the_question_must_ask_for_what_is_delegated() -> None:
    from app.engines._graph_rag_impl import _question_asks_for

    assert _question_asks_for(REAL_WORLD_TESTING, "information")
    serious_incident = (
        "If a provider identifies a serious incident during testing in real-world conditions "
        "of a high-risk AI system, what must it do?"
    )
    assert not _question_asks_for(serious_incident, "information")
    assert _question_asks_for("Which criterion decides systemic risk?", "criteria")


def test_the_question_must_share_the_annex_subject() -> None:
    annex_ix = (
        "The following information shall be provided and thereafter kept up to date with regard "
        "to testing in real world conditions to be registered in accordance with Article 60"
    )
    assert _question_shares_subject(REAL_WORLD_TESTING, annex_ix)
    assert not _question_shares_subject("Is emotion recognition at work prohibited?", annex_ix)


@pytest.fixture
def _client():
    prev = settings.regenold.api_key
    settings.regenold.api_key = SecretStr(_KEY)
    try:
        with TestClient(app, headers={"X-Regenold-Api-Key": _KEY}) as c:
            yield c
    finally:
        settings.regenold.api_key = prev


def _dispatched_user_message(client: TestClient, monkeypatch: pytest.MonkeyPatch, flag: str | None) -> str:
    if flag is None:
        monkeypatch.delenv(FLAG, raising=False)
    else:
        monkeypatch.setenv(FLAG, flag)
    monkeypatch.setenv("P2P_GRAPH_RAG_ENABLE_STAGE2", "1")
    monkeypatch.setenv("REGENOLD_STAGE2_MIN_CONFIDENCE", "0")
    monkeypatch.setenv("REGENOLD_QUERY_DENOISER", "0")
    monkeypatch.setenv("REGENOLD_EXTERNAL_EMBEDDINGS", "0")
    monkeypatch.delenv("P2P_GRAPH_RAG_PROVIDER", raising=False)
    seen: dict = {}

    def fake(*args, **kwargs):
        seen.update(kwargs)
        return "Article 60(4)(c) requires registration with the information specified in Annex IX."

    with patch("app.llm.openai_wrapper_provider.is_openai_wrapper_enabled", return_value=True), \
            patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", side_effect=fake):
        response = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": REAL_WORLD_TESTING}])
    assert response.status_code == 200, response.text
    return str(seen.get("user", ""))


def test_the_annex_text_reaches_the_dispatched_evidence(_client, monkeypatch) -> None:
    message = _dispatched_user_message(_client, monkeypatch, None)
    assert ANNEX_IX_ITEM in message
    assert "Information on the suspension or termination of the testing in real world conditions" in message


def test_the_switch_restores_the_evidence_without_it(_client, monkeypatch) -> None:
    assert ANNEX_IX_ITEM not in _dispatched_user_message(_client, monkeypatch, "0")


def test_the_switch_is_in_the_cache_key(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "0")
    off = _engine_cache_key(REAL_WORLD_TESTING, None)
    monkeypatch.setenv(FLAG, "1")
    assert _engine_cache_key(REAL_WORLD_TESTING, None) != off
