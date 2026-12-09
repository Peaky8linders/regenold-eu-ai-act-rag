"""R475 - two prepared answers failed a released criterion on a held-out sample.

``docs/measurements/r475/run_confirm.sh`` (24 released rows not used to derive the
length targets, judged with the released prompt) found two prepared answers failing one
criterion each, identically in both arms:

* the certificate answer listed the four things the certificate must INDICATE and left
  out the second sentence of Annex VII point 4.6, what the certificate and its annexes
  must CONTAIN (it had been written against a reconstructed key that asked for
  Article 44 instead);
* the artistic deep-fake answer states the Article 50(4) limit inside a long conditional
  sentence, and the judge could not find an unambiguous statement that some disclosure
  is still required.

Each repair was judged before it was written here: 5 of 5 criteria twice, and 2 of 2
three times.
"""
from __future__ import annotations

import os

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from app.config import settings  # noqa: E402
from app.data.provision_text import get_provision_text  # noqa: E402
from app.main import app  # noqa: E402

_KEY = "regenold-r475-eval-key"

CERTIFICATE = (
    "Under the EU AI Act, when a high-risk AI system is found to conform with the requirements, "
    "what information must the Union technical documentation assessment certificate contain?"
)
DEEPFAKE = (
    "I generated audio with AI for my artistic work (sole purpose). Do I need to provide some "
    "marking of its artificial nature? I feel that would compromise the enjoyment of the work."
)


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


def _answer(client: TestClient, question: str) -> str:
    response = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": question}])
    assert response.status_code == 200, response.text
    return response.json()["answer"]


def test_the_certificate_answer_states_what_the_certificate_must_contain(_client) -> None:
    answer = _answer(_client, CERTIFICATE)
    assert "to allow the conformity of the AI system to be evaluated" in answer
    assert "to allow for control of the AI system while in use" in answer
    # what it already stated stays
    for kept in ("name and address of the provider", "conclusions of the examination",
                 "conditions (if any) for its validity", "identification of the AI system",
                 "Article 44(1)", "Article 44(2)"):
        assert kept in answer, kept


@pytest.mark.parametrize(
    "phrase",
    ["to allow the conformity of the AI system to be evaluated",
     "to allow for control of the AI system while in use"],
)
def test_the_added_certificate_wording_is_the_statute(phrase: str) -> None:
    assert phrase in (get_provision_text("Annex VII.4") or "")


def test_the_artistic_deep_fake_answer_closes_on_both_halves_of_the_verdict(_client) -> None:
    answer = _answer(_client, DEEPFAKE)
    assert answer.startswith("Making AI-generated audio does not by itself put a marking duty")
    assert answer.endswith(
        "So for an evidently artistic work no marking that would hamper its enjoyment is "
        "required, but the existence of the deep-fake content must still be disclosed in an "
        "appropriate manner (Article 50(4))."
    )
