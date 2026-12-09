"""R475 - the paragraph the answer's opening sentence names is cited.

Replay over 144 distinct recorded answers with the RELEASED reference scorer
(``docs/measurements/r475/lead_leaf_replay.py``): when the answer's first sentence names
a paragraph whose article the wire cites only through ANOTHER paragraph ("... must not
make it available ... (Article 24(2)). If ... Article 24(4) requires ..." with
``Article 24.4`` on the wire), adding that paragraph moved strict reference correctness
86.1 -> 89.6 (6 answers better, 0 worse) for 0.4 of reference conciseness. Adding a
paragraph named anywhere in the answer gains 0.7 more and costs 6.0, so only the lead
sentence is read. The R431 append pass does not reach these: it also requires the
QUESTION to share the paragraph's wording, and a question rarely does.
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
from app.routes.regenold import (  # noqa: E402
    _engine_cache_key,
    _lead_prose_leaf_enabled,
    _lead_prose_leaves,
)

_KEY = "regenold-r475-eval-key"
FLAG = "REGENOLD_LEAD_PROSE_LEAF"

_Q = (
    "What must a distributor do if it considers a high-risk AI system is not in conformity with "
    "the Act's requirements? Additionally, what extra steps are required if the system presents "
    "a risk within the meaning of Article 79(1)?"
)
_ANSWER = (
    "A distributor that considers, or has reason to consider, a high-risk AI system not in "
    "conformity with the Section 2 requirements must not make it available on the market until "
    "it is brought into conformity (Article 24(2)). If the distributor has already made the "
    "system available, Article 24(4) requires it to bring the system into conformity, withdraw "
    "it or recall it. A system presents a risk within the meaning of Article 79(1) where it "
    "risks the health, safety or fundamental rights of persons."
)


def test_the_lead_paragraph_joins_its_article_on_the_wire() -> None:
    assert _lead_prose_leaves(_ANSWER, ["Article 24.4", "Article 79.1"]) == [
        "Article 24.4", "Article 24.2", "Article 79.1",
    ]


def test_a_paragraph_named_after_the_lead_is_not_added() -> None:
    answer = "The duty is in Article 24(4). Article 24(2) comes first in time."
    assert _lead_prose_leaves(answer, ["Article 24.4"]) == ["Article 24.4"]


def test_a_wire_paragraph_the_prose_never_names_is_left_to_the_substitution_pass() -> None:
    """Prose names Article 6(3) only and the wire carries ``Article 6.2``: that is the R425
    substitution's case (replace, same count), not an addition."""
    answer = "Where it considers a system high-risk under Article 6(3) it must document that."
    assert _lead_prose_leaves(answer, ["Article 6.2", "Article 26"]) == ["Article 6.2", "Article 26"]


def test_a_bare_head_is_left_to_the_bare_head_rule() -> None:
    assert _lead_prose_leaves(_ANSWER, ["Article 24", "Article 79.1"]) == ["Article 24", "Article 79.1"]


def test_no_head_is_added() -> None:
    assert _lead_prose_leaves(_ANSWER, ["Article 79.1"]) == ["Article 79.1"]


def test_a_paragraph_already_cited_deeper_is_not_added() -> None:
    answer = "Under Article 6(3)(a) the system is not high-risk where it performs a narrow procedural task."
    assert _lead_prose_leaves(answer, ["Article 6.3.a"]) == ["Article 6.3.a"]


def test_a_coordinate_the_regulation_lacks_is_never_added() -> None:
    answer = "Article 24(99) requires the distributor to act. Article 24(4) follows."
    assert _lead_prose_leaves(answer, ["Article 24.4"]) == ["Article 24.4"]


def test_one_paragraph_per_article() -> None:
    answer = "Article 24(1) and Article 24(2) bind the distributor before it acts. Article 24(4) follows."
    assert _lead_prose_leaves(answer, ["Article 24.4"]) == ["Article 24.4", "Article 24.1"]


def test_empty_inputs_are_returned_unchanged() -> None:
    assert _lead_prose_leaves("", ["Article 24.4"]) == ["Article 24.4"]
    assert _lead_prose_leaves(_ANSWER, []) == []


def test_the_flag_is_on_by_default_and_deny_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    assert _lead_prose_leaf_enabled() is True
    monkeypatch.setenv(FLAG, "0")
    assert _lead_prose_leaf_enabled() is False
    monkeypatch.setenv(FLAG, "")
    assert _lead_prose_leaf_enabled() is True


def test_the_flag_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(FLAG, "0")
    off = _engine_cache_key(_Q, None)
    monkeypatch.setenv(FLAG, "1")
    assert _engine_cache_key(_Q, None) != off


@pytest.fixture
def _client():
    prev = settings.regenold.api_key
    settings.regenold.api_key = SecretStr(_KEY)
    try:
        with TestClient(app, headers={"X-Regenold-Api-Key": _KEY}) as c:
            yield c
    finally:
        settings.regenold.api_key = prev


def _ask(client: TestClient, monkeypatch: pytest.MonkeyPatch, flag: str) -> dict:
    monkeypatch.setenv(FLAG, flag)
    monkeypatch.setenv("P2P_GRAPH_RAG_ENABLE_STAGE2", "1")
    monkeypatch.setenv("REGENOLD_STAGE2_MIN_CONFIDENCE", "0")
    monkeypatch.setenv("REGENOLD_VERBATIM_ANSWER", "0")
    monkeypatch.setenv("REGENOLD_QUERY_DENOISER", "0")
    monkeypatch.setenv("REGENOLD_EXTERNAL_EMBEDDINGS", "0")
    monkeypatch.delenv("P2P_GRAPH_RAG_PROVIDER", raising=False)
    with ExitStack() as stack:
        stack.enter_context(patch("app.llm.openai_wrapper_provider.is_openai_wrapper_enabled", return_value=True))
        stack.enter_context(patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag",
                                  side_effect=lambda *a, **kw: _ANSWER))
        response = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": _Q}])
    assert response.status_code == 200, response.text
    return response.json()


def test_the_live_route_cites_the_lead_paragraph(_client, monkeypatch) -> None:
    off = _ask(_client, monkeypatch, "0")
    on = _ask(_client, monkeypatch, "1")
    assert on["answer"] == off["answer"]
    assert "Article 24.2" not in off["references"]
    assert "Article 24.2" in on["references"]
    assert set(off["references"]) <= set(on["references"])
    assert len(on["references"]) == len(off["references"]) + 1


def test_the_prose_grounding_switch_off_disables_the_rule(_client, monkeypatch) -> None:
    """``REGENOLD_GROUND_WIRE_SUBPOINTS=0`` is the "do not ground the wire in the prose"
    arm (``tests/test_r425_wire_grain_grounding.py`` isolates the R425 pass with it).
    This rule grounds the wire in the prose, so it obeys that switch."""
    monkeypatch.setenv("REGENOLD_GROUND_WIRE_SUBPOINTS", "0")
    assert "Article 24.2" not in _ask(_client, monkeypatch, "1")["references"]
