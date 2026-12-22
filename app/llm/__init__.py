"""LLM provider helpers — provider resolution.

Extracted from CodexAI's ``app/llm/``. The bundle supports three LLM
paths: the deterministic-fallback (``cli``), the Anthropic SDK direct
path, and the local ``openai_wrapper`` (Claude Max via the
``claude-code-openai-wrapper`` facade).
"""
from __future__ import annotations

import logging
from typing import Literal

logger = logging.getLogger(__name__)

#: Removed providers (R482). A deploy still set to one keeps running on the default route:
#: ``app.main`` resolves the provider at import, so raising here would stop it from starting.
_REMOVED_PROVIDERS = frozenset({"gemini"})


def resolve_provider(
    env_value: str | None,
    *,
    default_when_auto: Literal["anthropic", "cli", "openai_wrapper"] = "openai_wrapper",
) -> str:
    """Resolve the LLM provider for a feature.

    Honours an explicit ``anthropic`` / ``cli`` / ``openai_wrapper``
    setting. On unset / empty / ``auto``, falls back to
    ``default_when_auto`` (``openai_wrapper`` by default).

    ``openai_wrapper`` routes through ``OPENAI_API_BASE`` (default
    ``https://wrapper.antifragile-ai.net/v1``) — used by the partner bundle to A/B
    Sonnet 4.6 via the local ``claude-code-openai-wrapper`` / cloudflare tunnel.
    """
    value = (env_value or "").strip().lower()
    if value in {"anthropic", "cli", "openai_wrapper", "groq", "bedrock"}:
        return value
    if value in _REMOVED_PROVIDERS:
        logger.warning("provider %r was removed (R482); using %s instead", value, default_when_auto)
        return default_when_auto
    if value in {"", "auto"}:
        return default_when_auto
    raise ValueError(f"Unsupported provider value: {value!r}")


__all__ = [
    "resolve_provider",
]
