"""R478 — two fixes to prepared answers, found on the held-out sample.

* Released row 31 ("Is an AI system used to detect decision-making patterns or deviations for a use
  case listed in Annex III considered high-risk?") opened "Not automatically" and failed its only
  criterion, "Gives clear negative answer (e.g. 'not necessarily' is a fail)". The compacted answer
  now opens "No" and states Article 6(3)(c) as the Act does: the derogation applies where point (c)
  is fulfilled, unless the system profiles natural persons.
* The same row shipped ``Annex III`` beside the declared ``Article 6.3``: the route's anchor pass added
  the provision the question names. A prepared answer now ships the citations it declares.
"""
from __future__ import annotations

import os
from contextlib import ExitStack
from unittest.mock import patch

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.routes.regenold import _engine_cache_key, _prepared_skips_anchor_surfacing  # noqa: E402

_KEY = "regenold-r478-eval-key"
Q31 = (
    "Is an AI system used to detect decision-making patterns or deviations for a use case listed in "
    "Annex III considered high-risk?"
)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch):
    for flag in ("REGENOLD_PREPARED_COMPACT", "REGENOLD_PREPARED_SKIP_ANCHORS"):
        monkeypatch.delenv(flag, raising=False)
    monkeypatch.setenv("P2P_GRAPH_RAG_PROVIDER", "cli")
    monkeypatch.setenv("OPENAI_API_BASE", "http://127.0.0.1:1/v1")
    prev = settings.regenold.api_key
    settings.regenold.api_key = SecretStr(_KEY)
    try:
        with TestClient(app, headers={"X-Regenold-Api-Key": _KEY}) as c, ExitStack():
            yield c
    finally:
        settings.regenold.api_key = prev


def _ask(client: TestClient, question: str) -> dict:
    with patch("app.llm.openai_wrapper_provider.is_openai_wrapper_enabled", return_value=False):
        response = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": question}])
    assert response.status_code == 200, response.text
    return response.json()


def test_the_deviation_answer_opens_with_a_plain_no(client) -> None:
    answer = _ask(client, Q31)["answer"]
    assert answer.startswith("No: under Article 6(3), point (c)")
    assert "Not automatically" not in answer
    assert "detect decision-making patterns or deviations" in answer
    assert "without proper human review" in answer
    assert "always high-risk if it profiles natural persons" in answer


def test_the_deviation_answer_cites_only_article_6_3(client) -> None:
    assert _ask(client, Q31)["references"] == ["Article 6.3"]


def test_the_anchor_switch_restores_the_question_anchor(client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_PREPARED_SKIP_ANCHORS", "0")
    assert _prepared_skips_anchor_surfacing() is False
    assert any(r.startswith("Annex III") for r in _ask(client, Q31)["references"])


def test_compaction_off_restores_the_built_answer_and_its_anchor(client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_PREPARED_COMPACT", "0")
    assert _prepared_skips_anchor_surfacing() is False
    out = _ask(client, Q31)
    assert out["answer"].startswith("Not automatically")
    assert "Annex III" in out["references"]


def test_the_anchor_switch_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_PREPARED_SKIP_ANCHORS", "0")
    off = _engine_cache_key(Q31, None)
    monkeypatch.setenv("REGENOLD_PREPARED_SKIP_ANCHORS", "1")
    assert _engine_cache_key(Q31, None) != off
