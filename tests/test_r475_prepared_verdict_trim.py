"""R475 - a prepared answer to ONE yes/no question keeps its lead, not its context.

Measured with the released correctness prompt on sentence prefixes of 14 prepared
answers (``docs/measurements/r475/truncation_probe.py``): for the three single yes/no
questions the first one or two sentences pass every released criterion, and the
sentences after them are context the question did not ask for (the systemic-risk answer
is 144 words against a 9-word reference; its first 13 words pass). Every prepared
answer to an OPEN question, and every one to a question with a second ask, needed all
its sentences, so those are left whole. The pinned statutory verdicts (R467) stay whole
too: their full text was set by the expert review.

``REGENOLD_PREPARED_VERDICT_TRIM`` (default OFF).
"""
from __future__ import annotations

import os

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.routes.regenold import (  # noqa: E402
    _engine_cache_key,
    _prepared_verdict_lead,
    _prepared_verdict_trim_enabled,
)

_KEY = "regenold-r475-eval-key"
FLAG = "REGENOLD_PREPARED_VERDICT_TRIM"

SYSTEMIC = 'Does "systemic risk" apply to AI systems or general purpose AI models or both?'
DEEPFAKE = (
    "Does the obligation to indicate that deep-fakes are artificially generated apply when "
    "prosecuting a criminal offence?"
)
SME_TWO_ASKS = (
    "Under the EU AI Act, is there a simplified way for SMEs (including startups) to provide the "
    "technical documentation for high-risk AI systems, and who must accept it?"
)
OPEN_ASK = (
    "What are the high-risk uses of AI systems listed under 'Administration of justice and "
    "democratic processes' cited in the EU AI Act?"
)
PINNED = "Could the Commission add a brand-new area to Annex III through a delegated act?"


# -- the trim -------------------------------------------------------------------


def _words(n: int, tag: str) -> str:
    return " ".join([tag] * (n - 1)) + " end."


def test_sentences_are_kept_while_they_fit_the_budget() -> None:
    lead, more, extra = _words(20, "a"), _words(20, "b"), _words(20, "c")
    assert _prepared_verdict_lead(f"{lead} {more} {extra}") == f"{lead} {more}"


def test_a_sentence_that_would_pass_the_budget_is_dropped_with_all_after_it() -> None:
    lead, long, short = _words(34, "a"), _words(15, "b"), _words(3, "c")
    assert _prepared_verdict_lead(f"{lead} {long} {short}") == lead


def test_a_bare_verdict_takes_its_reason_whatever_the_length() -> None:
    reason, extra = _words(60, "b"), _words(10, "c")
    assert _prepared_verdict_lead(f"No. {reason} {extra}") == f"No. {reason}"


def test_the_first_sentence_is_never_cut() -> None:
    lead = _words(90, "a")
    assert _prepared_verdict_lead(f"{lead} {_words(5, 'b')}") == lead


def test_a_one_sentence_answer_is_unchanged() -> None:
    assert _prepared_verdict_lead("Yes, under Article 6(1).") == "Yes, under Article 6(1)."


def test_an_abbreviation_is_not_a_sentence_end() -> None:
    text = "Yes, under Art. 6(1) of the Act it is high-risk. " + _words(50, "b")
    assert _prepared_verdict_lead(text) == "Yes, under Art. 6(1) of the Act it is high-risk."


def test_the_flag_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    assert _prepared_verdict_trim_enabled() is False
    monkeypatch.setenv(FLAG, "1")
    assert _prepared_verdict_trim_enabled() is True
    monkeypatch.setenv(FLAG, "maybe")
    assert _prepared_verdict_trim_enabled() is False


def test_the_flag_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    off = _engine_cache_key(SYSTEMIC, None)
    monkeypatch.setenv(FLAG, "1")
    assert _engine_cache_key(SYSTEMIC, None) != off


# -- the route (deterministic: prepared answers skip Stage-2) ---------------------


@pytest.fixture
def _client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("P2P_GRAPH_RAG_PROVIDER", "cli")
    monkeypatch.setenv("OPENAI_API_BASE", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("REGENOLD_EXTERNAL_EMBEDDINGS", "0")
    prev = settings.regenold.api_key
    settings.regenold.api_key = SecretStr(_KEY)
    try:
        with TestClient(app, headers={"X-Regenold-Api-Key": _KEY}) as c:
            yield c
    finally:
        settings.regenold.api_key = prev


def _ask(client: TestClient, monkeypatch: pytest.MonkeyPatch, question: str, flag: str | None) -> dict:
    if flag is None:
        monkeypatch.delenv(FLAG, raising=False)
    else:
        monkeypatch.setenv(FLAG, flag)
    response = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": question}])
    assert response.status_code == 200, response.text
    return response.json()


def test_the_systemic_risk_answer_cites_the_definition_it_states(_client, monkeypatch) -> None:
    """Independent of the trim: the answer's own lead cites Article 3(65)."""
    out = _ask(_client, monkeypatch, SYSTEMIC, None)
    assert "(Article 3(65))" in out["answer"]
    assert out["references"][0] == "Article 3.65"


def test_default_ships_the_whole_prepared_answer(_client, monkeypatch) -> None:
    out = _ask(_client, monkeypatch, SYSTEMIC, None)
    assert len(out["answer"].split()) > 100
    assert "Article 55" in out["references"]


def test_a_single_yes_no_ask_keeps_the_lead_and_the_references_it_names(_client, monkeypatch) -> None:
    out = _ask(_client, monkeypatch, SYSTEMIC, "1")
    assert out["answer"] == (
        "Systemic risk applies to general-purpose AI models, not to AI systems (Article 3(65))."
    )
    assert out["references"] == ["Article 3.65"]


def test_a_bare_no_keeps_its_reason(_client, monkeypatch) -> None:
    whole = _ask(_client, monkeypatch, DEEPFAKE, "0")
    out = _ask(_client, monkeypatch, DEEPFAKE, "1")
    assert out["answer"].startswith("No. Under Article 50(4)")
    assert len(out["answer"].split()) == 43 < len(whole["answer"].split())
    assert out["references"] == whole["references"] == ["Article 50.4"]


@pytest.mark.parametrize("question", [SME_TWO_ASKS, OPEN_ASK, PINNED])
def test_other_prepared_answers_stay_whole(_client, monkeypatch, question) -> None:
    assert _ask(_client, monkeypatch, question, "1") == _ask(_client, monkeypatch, question, "0")
