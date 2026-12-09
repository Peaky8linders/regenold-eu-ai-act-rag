"""R475 - a bare head on the wire becomes the paragraph the answer's own prose names.

Measured on 82 recorded live answers with the RELEASED benchmark scorer
(``docs/measurements/r475/prose_grain_replay.py``): 10 answers shipped a bare Article
whose paragraph the prose names ("Article 1(1) states ..." with ``Article 1`` on the wire).
The released key is 88 first-sublevel references out of 128, and a bare head scores 0 on
strict matching against a sublevel key. Replacing such a head with the FIRST paragraph the
prose names moved strict reference correctness 86.0 -> 91.5 with reference conciseness and
loose correctness unchanged and no answer worse. Wider variants (every named paragraph,
topping up parents that already carry a leaf) cost more conciseness than they gained.
"""
from __future__ import annotations

import os
from contextlib import ExitStack
from typing import Any
from unittest.mock import patch

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402
from app.rate_limit import limiter  # noqa: E402
from app.routes.regenold import (  # noqa: E402
    _bare_head_prose_leaf_enabled,
    _bare_head_to_prose_leaf,
    _engine_cache_key,
)

_KEY = "regenold-r475-eval-key"
FLAG = "REGENOLD_BARE_HEAD_PROSE_LEAF"

_Q = "According to Article 1, what is the objective of the EU AI Act?"
_ANSWER = (
    "Article 1(1) states that the purpose of the EU AI Act is to improve the functioning of "
    "the internal market and promote the uptake of human-centric and trustworthy artificial "
    "intelligence, while ensuring a high level of protection of health, safety and "
    "fundamental rights."
)
_TWO_PARAGRAPHS = (
    "A non-EU provider must, under Article 22(1), appoint by written mandate an authorised "
    "representative. Under Article 22(3), the representative keeps the documentation."
)


# -- the pass -----------------------------------------------------------------


def test_a_bare_head_becomes_the_paragraph_the_prose_names() -> None:
    assert _bare_head_to_prose_leaf(_ANSWER, ["Article 1"]) == ["Article 1.1"]


def test_only_the_first_named_paragraph_is_taken() -> None:
    assert _bare_head_to_prose_leaf(_TWO_PARAGRAPHS, ["Article 22"]) == ["Article 22.1"]


def test_a_parent_that_already_carries_a_leaf_is_left_alone() -> None:
    answer = "Under Article 24(2) it must not make the system available; Article 24(4) adds a duty to inform."
    assert _bare_head_to_prose_leaf(answer, ["Article 24.4"]) == ["Article 24.4"]
    assert _bare_head_to_prose_leaf(answer, ["Article 24", "Article 24.4"]) == ["Article 24", "Article 24.4"]


def test_a_head_the_prose_does_not_sub_point_is_left_alone() -> None:
    assert _bare_head_to_prose_leaf("Article 99 sets the fines.", ["Article 99"]) == ["Article 99"]


def test_a_coordinate_the_regulation_lacks_is_never_minted() -> None:
    assert _bare_head_to_prose_leaf("Article 1(9) says so.", ["Article 1"]) == ["Article 1"]


def test_order_count_and_other_references_are_untouched() -> None:
    refs = ["Article 9", "Article 22", "Annex IV"]
    assert _bare_head_to_prose_leaf(_TWO_PARAGRAPHS, refs) == ["Article 9", "Article 22.1", "Annex IV"]


def test_an_annex_head_takes_its_named_point() -> None:
    assert _bare_head_to_prose_leaf("Annex III point 5 covers access to essential services.", ["Annex III"]) == ["Annex III.5"]


@pytest.mark.parametrize(("answer", "refs"), [("", ["Article 1"]), (_ANSWER, []), (None, ["Article 1"])])
def test_a_missing_input_is_a_strict_no_op(answer, refs) -> None:
    assert _bare_head_to_prose_leaf(answer, refs) == refs


# -- the gate -----------------------------------------------------------------


def test_the_gate_is_default_on_and_deny_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    assert _bare_head_prose_leaf_enabled()
    monkeypatch.setenv(FLAG, "0")
    assert not _bare_head_prose_leaf_enabled()
    monkeypatch.setenv(FLAG, "maybe")
    assert _bare_head_prose_leaf_enabled()


def test_the_flag_is_in_the_engine_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    on = _engine_cache_key(_Q, None)
    monkeypatch.setenv(FLAG, "0")
    assert _engine_cache_key(_Q, None) != on


# -- the live route -----------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_rate_limit() -> None:
    try:
        limiter.reset()
    except Exception:  # noqa: BLE001
        pass


@pytest.fixture
def _client():
    prev = settings.regenold.api_key
    settings.regenold.api_key = SecretStr(_KEY)
    try:
        with TestClient(app, headers={"X-Regenold-Api-Key": _KEY}) as c:
            yield c
    finally:
        settings.regenold.api_key = prev


def _ask(client: TestClient, monkeypatch: pytest.MonkeyPatch, *, flag: str, landed: bool = True) -> dict[str, Any]:
    """One real route request with a scripted LANDED Stage-2 (the R138 / R425 pattern)."""
    monkeypatch.setenv(FLAG, flag)
    monkeypatch.setenv("P2P_GRAPH_RAG_ENABLE_STAGE2", "1")
    monkeypatch.setenv("REGENOLD_STAGE2_MIN_CONFIDENCE", "0")
    monkeypatch.setenv("REGENOLD_VERBATIM_ANSWER", "0")
    monkeypatch.setenv("REGENOLD_QUERY_DENOISER", "0")
    monkeypatch.delenv("P2P_GRAPH_RAG_PROVIDER", raising=False)
    with ExitStack() as stack:
        if landed:
            stack.enter_context(patch("app.llm.openai_wrapper_provider.is_openai_wrapper_enabled", return_value=True))
            stack.enter_context(patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag",
                                      side_effect=lambda *a, **kw: _ANSWER))
        response = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": _Q}])
    assert response.status_code == 200, response.text
    return response.json()


def test_the_live_route_ships_the_named_paragraph(_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    off = _ask(_client, monkeypatch, flag="0")
    on = _ask(_client, monkeypatch, flag="1")
    assert "Article 1" in off["references"], f"fixture assumption broke: the old wire is {off['references']}"
    assert "Article 1.1" in on["references"] and "Article 1" not in on["references"], on["references"]
    assert on["answer"] == off["answer"], "the pass edits the reference list only"
    assert len(on["references"]) == len(off["references"]), "the reference count must not change"


def test_the_deterministic_path_is_untouched(_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    off = _ask(_client, monkeypatch, flag="0", landed=False)
    on = _ask(_client, monkeypatch, flag="1", landed=False)
    assert on["references"] == off["references"] and on["answer"] == off["answer"]


def test_the_master_grain_switch_off_keeps_the_bare_head(_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """``REGENOLD_REF_GRAIN_DEEPEN=0`` means "ship heads as heads". This pass deepens a head,
    so it obeys that switch; ``tests/test_r133_prose_subpoints.py`` relies on it to isolate
    the R276-D1 granularity arbiter."""
    monkeypatch.setenv("REGENOLD_REF_GRAIN_DEEPEN", "0")
    refs = _ask(_client, monkeypatch, flag="1")["references"]
    assert "Article 1" in refs and "Article 1.1" not in refs, refs
