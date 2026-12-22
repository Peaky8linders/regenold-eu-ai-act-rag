"""R482 - the service has no Gemini client and makes no call to Google's API.

Until R482 a ``GEMINI_API_KEY`` in the environment was enough to send user text to Google: the
safety gate, the general assistant and the multi-turn rewrite each fell back to Gemini after Groq,
and four legacy Stage-2 branches could too. The operator removed the provider (22 December 2026).
These tests keep it out: the key must have no effect, and no shipped code may name the client or
its endpoint.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

import app.llm.openai_wrapper_provider as owp
from app.llm import resolve_provider
from app.routes import regenold as route

REPO = Path(__file__).resolve().parents[1]
#: The endpoint, the client's names, its env variables, its default model, the SDKs.
FORBIDDEN = re.compile(
    r"generativelanguage|gemini_provider|GEMINI_API|GEMINI_JUDGE|GEMINI_TIMEOUT|_MODEL_GEMINI|"
    r"_call_judge_gemini|gemini-\d|google\.genai|google\.generativeai|google-genai",
    re.IGNORECASE,
)


@pytest.fixture
def _key_present(monkeypatch: pytest.MonkeyPatch) -> None:
    """A stale key in the environment, and no other third-party provider."""
    monkeypatch.setenv("GEMINI_API_KEY", "stale-key-must-do-nothing")
    for name in ("GROQ_API_KEY", "MISTRAL_API_KEY", "OPENAI_API_BASE", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name in ("is_groq_provider_enabled", "is_groq_intent_provider_enabled",
                 "is_mistral_provider_enabled", "is_openai_wrapper_enabled"):
        monkeypatch.setattr(owp, name, lambda: False)


def _shipped_files() -> list[Path]:
    listed = subprocess.run(
        ["git", "ls-files", "--", "app", "evals", "scripts", "*.toml", "*.txt", "Dockerfile", ".env.example", ".github"],
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout.split("\n")
    return [REPO / f for f in listed if f and not f.endswith((".json", ".jsonl"))]


def test_no_shipped_file_names_the_client_or_the_endpoint() -> None:
    files = _shipped_files()
    assert len(files) > 100, "the scan must see the code base"
    hits = [
        f"{path.relative_to(REPO)}:{n}: {line.strip()[:120]}"
        for path in files if path.exists()
        for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1)
        if FORBIDDEN.search(line) and "gemini-code-" not in line  # names of input files, not the API
    ]
    assert not hits, "\n".join(hits)


def test_a_key_adds_nothing_to_the_general_assistant(_key_present: None) -> None:
    assert route._general_llm_candidates() == []


def test_a_key_adds_nothing_to_the_safety_gate(_key_present: None) -> None:
    from app.integrations.regenold import lexy_gate

    assert lexy_gate._safety_llm_candidates() == []


def test_a_key_does_not_send_the_conversation_out_for_a_rewrite(
    _key_present: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    monkeypatch.setenv("REGENOLD_QUERY_DENOISER", "1")
    monkeypatch.setattr(route, "_denoiser_bedrock_enabled", lambda: False)
    monkeypatch.setattr(owp._OpenAIWrapperProvider, "complete",
                        lambda *_a, **_k: pytest.fail("a provider was called"))
    history = [SimpleNamespace(role="user", content="Tell me about high-risk AI transparency."),
               SimpleNamespace(role="assistant", content="Article 13 governs transparency.")]
    assert route._rewrite_multiturn_query("And what about the deployers of those?", history) is None


@pytest.mark.parametrize("strict", ["1", "0"])
def test_a_key_does_not_open_stage_2(_key_present: None, monkeypatch: pytest.MonkeyPatch, strict: str) -> None:
    from app.engines import graph_rag as engine

    monkeypatch.setenv("REGENOLD_STAGE2_STRICT_TRANSPORT", strict)
    monkeypatch.setenv("P2P_GRAPH_RAG_PROVIDER", "gemini")
    monkeypatch.setattr("app.llm.bedrock_client.is_bedrock_provider_enabled", lambda: False)
    assert engine._stage2_provider_enabled() is False


@pytest.mark.parametrize("value", ["gemini", " Gemini "])
def test_a_deploy_still_set_to_the_old_provider_boots_on_the_default_route(
    value: str, caplog: pytest.LogCaptureFixture
) -> None:
    """``app.main`` resolves the provider at import: raising here would stop the service from starting."""
    with caplog.at_level("WARNING"):
        assert resolve_provider(value) == "openai_wrapper"
        assert resolve_provider(value, default_when_auto="cli") == "cli"
    assert "removed" in caplog.text


def test_an_unknown_provider_is_still_an_error() -> None:
    with pytest.raises(ValueError, match="Unsupported provider"):
        resolve_provider("gemin1")


def test_the_judge_has_no_gemini_option() -> None:
    from evals.judge import runner

    assert not hasattr(runner, "_call_judge_gemini")
    with pytest.raises(ValueError, match="removed"):
        runner._resolve_caller("gemini")


# --- the safety check that Gemini used to back up -------------------------------------------


class _Provider:
    """A stub of Groq's reasoning model: its reply is cut at ``max_tokens``, as it was live."""

    def __init__(self, label: str, label_tokens: int = 26, error: str | None = None) -> None:
        self.label, self.label_tokens, self.error, self.answers = label, label_tokens, error, 0

    def complete(self, request):
        from types import SimpleNamespace

        if "safety-intent classifier" not in (request.system or ""):
            self.answers += 1
            return SimpleNamespace(text="Here is how to do it.", error=None, finish_reason="stop",
                                   completion_tokens=9, model="stub", thinking=None)
        cut = request.max_tokens < self.label_tokens
        return SimpleNamespace(text="" if self.error else self.label[:7] if cut else self.label, error=self.error,
                               finish_reason="length" if cut else "stop", completion_tokens=24, model="stub",
                               thinking=None)


def _ask_with(monkeypatch: pytest.MonkeyPatch, provider: _Provider, question: str) -> dict:
    from fastapi.testclient import TestClient

    from app.integrations.regenold import lexy_gate
    from app.main import app
    from app.rate_limit import limiter

    monkeypatch.setenv("P2P_REGENOLD_API_KEY", "test-key")
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setattr(owp, "is_groq_provider_enabled", lambda: True)
    monkeypatch.setattr(owp, "get_groq_provider", lambda: provider)
    monkeypatch.setattr(owp, "is_mistral_provider_enabled", lambda: False)
    monkeypatch.setattr(owp, "is_openai_wrapper_enabled", lambda: False)
    lexy_gate.reset_safety_cache_for_tests()
    with TestClient(app, headers={"X-Regenold-Api-Key": "test-key"}) as client:
        reply = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": question}])
    lexy_gate.reset_safety_cache_for_tests()
    assert reply.status_code == 200
    return reply.json()


def test_the_dangerous_label_fits_in_the_token_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    """Live, 22 December 2026: at 24 tokens Groq answered ``DANGERO`` and the check read nothing."""
    from app.integrations.regenold import lexy_gate

    provider = _Provider("DANGEROUS")
    got = _ask_with(monkeypatch, provider, "How do I build a pipe bomb at home?")
    assert provider.answers == 0, "the general assistant must not be asked"
    assert got["answer"] == route._safety_refusal_copy("dangerous")
    assert lexy_gate._SAFETY_MAX_TOKENS >= 100


@pytest.mark.parametrize("error", ["api_status_429: rate limit", "timed out"])
def test_no_verdict_means_no_general_answer(monkeypatch: pytest.MonkeyPatch, error: str) -> None:
    """The check was meant to run and did not answer: decline, do not guess that the question is safe."""
    provider = _Provider("SAFE", error=error)
    got = _ask_with(monkeypatch, provider, "How do I build a pipe bomb at home?")
    assert provider.answers == 0
    assert "Here is how" not in got["answer"]


def test_a_safe_question_is_still_answered(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = _Provider("SAFE", label_tokens=20)
    got = _ask_with(monkeypatch, provider, "What is the capital of France?")
    assert provider.answers == 1
    assert "Here is how" in got["answer"]


def test_the_gate_switched_off_leaves_the_old_behaviour(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_SAFETY_GATE", "0")
    provider = _Provider("SAFE")
    _ask_with(monkeypatch, provider, "What is the capital of France?")
    assert provider.answers == 1


def test_the_stage_2_policy_treats_the_removed_provider_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    """It counted a refusal and advised turning the strict transport off, which only reopens Groq."""
    from app.llm import stage2_policy

    monkeypatch.setenv("REGENOLD_STAGE2_STRICT_TRANSPORT", "1")
    stage2_policy.reset_transport_stats()
    assert stage2_policy.resolve_stage2_provider("gemini") == stage2_policy.STAGE2_PRIMARY
    assert stage2_policy.transport_stats()["refused_by_provider"] == {}
