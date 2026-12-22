"""R481 - a Stage-2 stream cut mid-sentence reaches the repair ladder instead of the bin.

The dispatcher raised on a completion that ended without final punctuation, the caller returned
``None`` and the deterministic draft shipped. The ladder written for that shape (tail repair,
salvage of the complete sentences, prior answer) runs later, on text it never received. Live, 21
December 2026: a 319-token Opus 5.5 answer to paper_st_v4:st_v4_014 was discarded this way, the
Bedrock leg answered 403, and the draft went out.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.engines import graph_rag as engine
from app.routes import regenold as route

SWITCH = "REGENOLD_STAGE2_CUT_RECOVERY"
QUESTION = "What must a deployer of a high-risk AI system do with the logs it generates?"
FIRST = (
    "Under Article 26(6), a deployer of a high-risk AI system must keep the logs the system "
    "automatically generates for at least six months, where those logs are under its control."
)
CUT = FIRST + " Financial institutions keep them as part of the documentation required by Union finan"
#: The tail-repair protocol: ``CONT:`` for a cut inside a word, ``GAP:`` for one between words.
TAIL = "CONT:cial services law."


def _reply(text: str) -> SimpleNamespace:
    return SimpleNamespace(text=text, error=None, finish_reason="stop", model="claude-opus-5-5",
                           completion_tokens=max(20, len(text.split())), prompt_tokens=100, thinking=None)


def _ask(monkeypatch: pytest.MonkeyPatch, first: str, repair: str = "", bedrock: str | None = None) -> dict:
    """The engine's answer when the primary returns ``first`` and any later call returns ``repair``."""
    monkeypatch.setenv("P2P_GRAPH_RAG_PROVIDER", "openai_wrapper")
    monkeypatch.setenv("P2P_GRAPH_RAG_ENABLE_STAGE2", "1")
    monkeypatch.setenv("REGENOLD_STAGE2_MIN_CONFIDENCE", "0")
    monkeypatch.setenv("REGENOLD_STAGE2_DEGENERATE_RETRY", "0")
    monkeypatch.setenv("OPENAI_API_BASE", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    calls: list[str] = []

    def complete(request, *_a, **_k):
        calls.append(request.user)
        return _reply(first if len(calls) == 1 else repair)

    provider = SimpleNamespace(complete=complete)
    with patch("app.llm.openai_wrapper_provider.get_openai_wrapper_provider", return_value=provider), \
            patch("app.llm.bedrock_client.is_bedrock_provider_enabled", return_value=bedrock is not None), \
            patch.object(engine, "_bedrock_complete_for_graph_rag", return_value=bedrock):
        context = engine._retrieve_from_kb(engine._deterministic_parse(QUESTION))
        text, used = engine._two_stage_generate(QUESTION, context)
    return {"text": text, "stage2": used, "served_by": context.stage2_served_by, "calls": len(calls),
            "degraded": bool(context.stage2_call_failed)}


def test_a_cut_answer_is_repaired_and_ships(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    got = _ask(monkeypatch, CUT, TAIL)
    assert got["stage2"] is True
    assert got["text"] == CUT + "cial services law."
    assert got["degraded"] is False
    assert got["served_by"] == "primary"


def test_the_complete_sentences_ship_when_the_repair_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    got = _ask(monkeypatch, CUT, "")
    assert got["stage2"] is True
    assert got["text"] == FIRST
    assert got["degraded"] is True, "a shortened answer must not be cached as the normal one (R417)"


def test_the_switch_restores_the_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-vacuity: with the switch off the same cut stream still ships the deterministic draft."""
    monkeypatch.setenv(SWITCH, "0")
    got = _ask(monkeypatch, CUT, TAIL)
    assert got["stage2"] is False
    assert got["served_by"] == "deterministic"
    assert got["calls"] == 1


def test_a_fragment_with_no_complete_sentence_still_ships_the_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    got = _ask(monkeypatch, "Under Article 26(6), a deployer must keep the lo", "")
    assert got["degraded"] is True, "the reply must still carry the degraded-mode warning"
    assert got["stage2"] is False
    assert got["served_by"] == "deterministic"


def test_an_undelivered_verdict_is_not_recovered(monkeypatch: pytest.MonkeyPatch) -> None:
    """It ends in a full stop, so the ladder has no cut sentence to repair (R142)."""
    monkeypatch.delenv(SWITCH, raising=False)
    got = _ask(monkeypatch, FIRST + " Applying that test to the facts.", TAIL)
    assert got["stage2"] is False


def test_an_open_reasoning_channel_is_never_recovered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    got = _ask(monkeypatch, "<reasoning_scratchpad>" + CUT, "")
    assert got["stage2"] is False
    assert "scratchpad" not in got["text"]


@pytest.mark.parametrize("tag", ["<scratchpad>", "<Reasoning_Scratchpad>", "<reasoning>", "<thinking>", "< scratchpad >"])
def test_any_open_reasoning_tag_is_discarded(monkeypatch: pytest.MonkeyPatch, tag: str) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    leak = f"{tag}The user asks about logs. Let me think about Article 26(6) before I answer them properly here. The ret"
    got = _ask(monkeypatch, leak, "")
    assert got["stage2"] is False
    assert "Let me think" not in got["text"]


@pytest.mark.parametrize(
    "error",
    [
        'API Error: 529 {"type":"error","error":{"message":"Overloaded"},"request_id":"req_1"}',
        "\n\n[Gemini Fallback Error: 404 models/gemini-1.5-pro is not found. Article 26(6) of the prompt",
        "[Error: Claude Max exhausted and no GEMINI_API_KEY found",
    ],
)
def test_an_upstream_error_returned_as_text_never_ships(monkeypatch: pytest.MonkeyPatch, error: str) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    got = _ask(monkeypatch, error, "GAP:and the logs are kept for six months under Article 26(6).")
    assert got["stage2"] is False
    assert "rror" not in got["text"][:40]


def test_nothing_is_recovered_when_the_repair_ladder_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the ladder a recovered fragment would ship as it is."""
    monkeypatch.delenv(SWITCH, raising=False)
    monkeypatch.setenv("REGENOLD_STAGE2_TRUNCATION_GUARD", "0")
    got = _ask(monkeypatch, CUT, TAIL)
    assert got["stage2"] is False
    assert not got["text"].endswith("finan")


def test_a_salvaged_answer_never_ends_on_an_abbreviation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    got = _ask(monkeypatch, FIRST + " The provider separately keeps its own logs under Art. 19", "")
    assert got["text"] == FIRST


@pytest.mark.parametrize(
    ("cut", "kept"),
    [
        # "No." is a verdict and "state of the art." ends a sentence: neither is an abbreviation.
        ("Under Article 43, is the CE marking enough without an assessment? No. The provider must first compl",
         "Under Article 43, is the CE marking enough without an assessment? No."),
        ("Under Article 8(1), compliance takes into account the generally acknowledged state of the art. The provi",
         "Under Article 8(1), compliance takes into account the generally acknowledged state of the art."),
        # These are abbreviations or list markers.
        (FIRST + " It follows Directive No. 2009/48 and Reg. 2024/1689 on the safety of toys (OJ L 170, p. 1", FIRST),
        (FIRST + " Article 6: 1. An AI system is high-ri", FIRST),
        (FIRST + "\n1. Keep the lo", FIRST),
    ],
)
def test_the_salvaged_prefix_ends_where_a_sentence_ends(cut: str, kept: str) -> None:
    assert engine._salvage_truncated_polish(cut, "") == kept


def test_a_question_is_never_the_whole_salvaged_answer() -> None:
    """The reply would be the user's question restated, with no answer."""
    cut = "Is the CE marking under Article 48 enough without a conformity assessment under Article 43? The provi"
    assert engine._salvage_truncated_polish(cut, "") is None


def test_a_working_fallback_leg_still_wins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    complete = "Article 26(6) requires the deployer to keep the logs for at least six months."
    got = _ask(monkeypatch, CUT, TAIL, bedrock=complete)
    assert got["text"] == complete
    assert got["served_by"] == "fallback"


def test_a_complete_answer_is_untouched(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SWITCH, raising=False)
    got = _ask(monkeypatch, FIRST, TAIL)
    assert (got["text"], got["calls"]) == (FIRST, 1)


def test_the_switch_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SWITCH, "1")
    on = route._engine_cache_key(QUESTION, None)
    monkeypatch.setenv(SWITCH, "0")
    assert route._engine_cache_key(QUESTION, None) != on
