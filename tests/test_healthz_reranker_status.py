"""``/healthz/graph`` reports whether the Cohere reranker is on, without exposing its key.

Nothing reported the reranker's state: it records no trace note, its counters were only
readable in-process, and it switches itself off silently when ``COHERE_API_KEY`` is missing.
So whether production reranks could not be read from any endpoint (14 and 18 December 2026).
The partner-only graph probe now carries a ``reranker`` block: enabled, the gate, whether a
key is present (never the key), the model, and the worker's call counters since start.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.engines import cohere_rerank as cr

_SECRET = "test-cohere-key-do-not-echo-1234567890"


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in ("REGENOLD_COHERE_RERANK", "REGENOLD_COHERE_RERANK_MODEL", "COHERE_API_KEY"):
        monkeypatch.delenv(k, raising=False)


def test_on_by_default_when_a_key_is_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COHERE_API_KEY", _SECRET)
    status = cr.reranker_status()
    assert status["enabled"] is True
    assert status["gate"] == "on"
    assert status["key_present"] is True
    assert status["model"] == "rerank-v4.0-pro"
    assert set(status["stats"]) == set(cr.rerank_stats())


def test_off_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    status = cr.reranker_status()
    assert status["enabled"] is False
    assert status["gate"] == "on"
    assert status["key_present"] is False


def test_off_when_the_gate_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COHERE_API_KEY", _SECRET)
    monkeypatch.setenv("REGENOLD_COHERE_RERANK", "0")
    status = cr.reranker_status()
    assert status["enabled"] is False
    assert status["gate"] == "off"
    assert status["key_present"] is True


def test_the_model_override_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_COHERE_RERANK_MODEL", "rerank-v3.5")
    assert cr.reranker_status()["model"] == "rerank-v3.5"


def test_the_key_never_appears(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COHERE_API_KEY", _SECRET)
    assert _SECRET not in repr(cr.reranker_status())


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    for k in ("NEO4J_URI", "NEO4J_USER", "NEO4J_USERNAME", "NEO4J_PASSWORD", "NEO4J_DATABASE",
              "NEO4J_ENABLED", "P2P_GRAPH_RAG_PROVIDER", "P2P_GRAPH_RAG_API_KEY", "OPENAI_API_BASE",
              "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("REGENOLD_SKIP_STARTUP_LOG", "1")
    from app.graph import client as _gc_module

    _gc_module._reset_singleton_for_tests()
    from app.main import app

    yield TestClient(app)
    _gc_module._reset_singleton_for_tests()


def test_the_graph_probe_carries_the_reranker_block(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COHERE_API_KEY", _SECRET)
    r = client.get("/healthz/graph")
    assert r.status_code == 200
    body = r.json()
    assert body["reranker"]["enabled"] is True
    assert body["reranker"]["key_present"] is True
    assert _SECRET not in r.text
