"""R481 - an anchor the question-side suppressor dropped comes back when the answer names it.

``_suppress_noise_anchors`` (R95) reads the question only and drops a broad anchor (Articles 3, 5,
6, 51) the question gives no signal for. The prose passes add back what the landed answer names,
except a mention they read as contrasted away ("outside the Article 5 prohibited practices"). With
both, a spell-checker question shipped ``Article 101.1`` (fines on GPAI providers) as its only
reference beside an answer about Article 5 (live row paper_st_v4:st_v4_019, 21 December 2026).
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from app.routes import regenold as route

SWITCH = "REGENOLD_RESTORE_NAMED_ANCHORS"
QUESTION = (
    "A word processor uses AI to check spelling and grammar as the user types. "
    "Does the EU AI Act impose any specific obligations?"
)
RULED_OUT = (
    "No. A spelling and grammar checker is minimal risk, outside the Article 5 prohibited "
    "practices and not high-risk, so no mandatory obligations apply."
)


def _wire(monkeypatch: pytest.MonkeyPatch, answer: str, question: str = QUESTION) -> list[str]:
    from fastapi.testclient import TestClient

    from app.main import app
    from app.rate_limit import limiter

    monkeypatch.setenv("P2P_GRAPH_RAG_PROVIDER", "openai_wrapper")
    monkeypatch.setenv("OPENAI_API_BASE", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    monkeypatch.setenv("P2P_REGENOLD_API_KEY", "test-key")
    monkeypatch.setattr(limiter, "enabled", False)
    route._ENGINE_CACHE.clear()
    with patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", return_value=answer), \
            TestClient(app, headers={"X-Regenold-Api-Key": "test-key"}) as client:
        reply = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": question}])
    assert reply.status_code == 200
    return reply.json()["references"]


def _heads(refs: list[str]) -> set[str]:
    return {".".join(r.split(".")[:1]) for r in refs}


def test_the_live_failure_cites_the_article_the_answer_is_about(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    assert _heads(_wire(monkeypatch, RULED_OUT)) == {"Article 5"}


def test_the_switch_restores_the_old_wire(monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-vacuity: with the switch off the defect is back, so the test above measures the repair."""
    monkeypatch.setenv(SWITCH, "0")
    assert "Article 5" not in _heads(_wire(monkeypatch, RULED_OUT))


def test_a_suppressed_anchor_the_answer_names_is_added_when_nothing_else_is_named() -> None:
    out = route._restore_named_anchors(["Article 101"], ["Article 5"], RULED_OUT, QUESTION)
    assert out == ["Article 101", "Article 5"]


def test_nothing_is_added_when_the_answer_already_names_a_reference() -> None:
    """tp_v4_006's neighbour: a wire that already answers the prose is left alone."""
    prose = "Minimal risk. It is not listed in Annex III and is outside the Article 5 practices."
    assert route._restore_named_anchors(["Annex III"], ["Article 5"], prose, QUESTION) == ["Annex III"]


def test_nothing_is_added_when_the_question_names_a_reference() -> None:
    question = "Does Article 6 apply to a photo gallery?"
    assert route._restore_named_anchors(["Article 6"], ["Article 5"], RULED_OUT, question) == ["Article 6"]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Only AI literacy under Article 4 applies. The checker is minimal risk, outside the Article 5 "
         "prohibited practices.", {"Article 4"}),
        ("The checker is minimal risk, not among the Article 5 prohibitions, and the voluntary codes of "
         "Article 95 are open to it.", {"Article 95"}),
    ],
)
def test_nothing_is_restored_when_the_answer_names_a_provision_it_relies_on(
    monkeypatch: pytest.MonkeyPatch, answer: str, expected: set[str]
) -> None:
    """A later pass adds that provision; the ruled-out article beside it would only be an extra."""
    monkeypatch.delenv(SWITCH, raising=False)
    assert _heads(_wire(monkeypatch, answer)) == expected


def test_a_plural_mention_is_restored_too() -> None:
    prose = "Minimal risk, outside Articles 5 and 6, so no mandatory obligations apply."
    assert route._restore_named_anchors(["Article 101"], ["Article 5"], prose, QUESTION) == ["Article 101", "Article 5"]


def test_a_deterministic_answer_is_not_touched(monkeypatch: pytest.MonkeyPatch) -> None:
    """The pass repairs a landed Stage-2 answer; the draft's references are the engine's own."""
    monkeypatch.delenv(SWITCH, raising=False)
    with patch.object(route, "_restore_named_anchors", side_effect=AssertionError("must not run")):
        assert _wire(monkeypatch, "")


def test_a_scenario_question_is_not_touched(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    with patch.object(route, "_looks_like_scenario_shape", return_value=True), \
            patch.object(route, "_restore_named_anchors", side_effect=AssertionError("must not run")):
        assert _wire(monkeypatch, RULED_OUT)


def test_a_suppressed_anchor_the_answer_never_names_stays_out() -> None:
    """Live row paper_tricky_v4:tp_v4_006: ``Article 6`` is the gold there and must survive."""
    prose = "Minimal risk. Tagging photos is not an Annex III use case and triggers no Article 50 duty."
    assert route._restore_named_anchors(["Article 6"], ["Article 5"], prose, QUESTION) == ["Article 6"]


@pytest.mark.parametrize(
    "prose",
    [
        "Minimal risk under the AI Act; Article 5 GDPR still applies to personal data.",
        "Minimal risk; the principles in GDPR Article 5 still apply.",
        "Minimal risk; Article 5 of Regulation (EU) 2016/679 still applies.",
    ],
)
def test_an_article_of_another_instrument_is_never_restored(prose: str) -> None:
    assert route._restore_named_anchors(["Article 101"], ["Article 5"], prose, QUESTION) == ["Article 101"]


def test_one_reference_per_article_and_none_already_cited() -> None:
    out = route._restore_named_anchors(["Article 101"], ["Article 5", "Article 5.1.a"], RULED_OUT, QUESTION)
    assert out == ["Article 101", "Article 5"]


def test_an_empty_list_stays_empty() -> None:
    """A refusal or a no-match reply carries no references; the pass must not create one."""
    assert route._restore_named_anchors([], ["Article 5"], RULED_OUT, QUESTION) == []


@pytest.mark.parametrize("value", ["", "yes", "garbage", "1"])
def test_only_a_deny_list_value_turns_it_off(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(SWITCH, value)
    assert route._restore_named_anchors(["Article 101"], ["Article 5"], RULED_OUT, QUESTION)[-1] == "Article 5"


def test_the_switch_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SWITCH, "1")
    on = route._engine_cache_key("What must a provider do?", None)
    monkeypatch.setenv(SWITCH, "0")
    assert route._engine_cache_key("What must a provider do?", None) != on
