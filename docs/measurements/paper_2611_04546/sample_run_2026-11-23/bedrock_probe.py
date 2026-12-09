"""Probe which Bedrock models this account can invoke, via the repo's own Bedrock client.

Loads only AWS_BEARER_TOKEN_BEDROCK and BEDROCK_REGION from the repo .env (values never printed).
"""
import os
import sys

REPO = r"D:\Claude Projects\regenold-eu-ai-act-rag"
sys.path.insert(0, REPO)

from dotenv import dotenv_values  # noqa: E402

vals = dotenv_values(os.path.join(REPO, ".env"))
for key in ("AWS_BEARER_TOKEN_BEDROCK", "BEDROCK_REGION"):
    if vals.get(key):
        os.environ[key] = vals[key]
print("region:", os.environ.get("BEDROCK_REGION"), "| token set:", bool(os.environ.get("AWS_BEARER_TOKEN_BEDROCK")))

from app.llm import bedrock_client as bc  # noqa: E402

# 1) Catalog: is any OpenAI GPT-5.x model listed in this Region?
try:
    models = bc.list_foundation_models()
    openai_models = sorted(
        m.get("modelId", "") for m in models if "openai" in (m.get("providerName", "") + m.get("modelId", "")).lower()
    )
    print("catalog models:", len(models), "| openai-provider ids:", openai_models)
except Exception as exc:  # noqa: BLE001
    print("catalog error:", type(exc).__name__, str(exc)[:200])

# 2) Invoke probes: one 8-token call per candidate, single model, no fallback chain.
candidates = sys.argv[1:] or [
    "eu.anthropic.claude-opus-5",
    "eu.anthropic.claude-sonnet-5",
    "eu.anthropic.claude-opus-4-8",
    "eu.anthropic.claude-opus-4-7",
    "eu.anthropic.claude-opus-4-6-v1",
    "eu.anthropic.claude-sonnet-4-6",
]
provider = bc.get_bedrock_provider()
for model in candidates:
    res = provider.complete(bc.BedrockRequest(user="Reply with the single word OK.", model=model, max_tokens=8, temperature=0.0, timeout_seconds=60))
    status = "OK" if (res.text and not res.error) else "ERR"
    print(f"{status:3s} {model:40s} text={res.text.strip()[:20]!r} err={(res.error or '')[:150]!r} ms={res.elapsed_ms}")
