"""R476 - a cut Stage-2 answer whose repair failed keeps its complete, grounded sentences.

The R402 salvage rung kept the complete-sentence prefix of a cut polish only when that
prefix was LONGER than the deterministic draft (and over 240 characters): written when
answers ran to 1,000 characters. With answers sized to the question a prefix is one or
two sentences and never passes, so the route shipped the draft: on 8 December a
152-word draft replaced a generated answer and passed 0 of 2 released criteria, and on
the R419 board drafts passed 4 of 12 criteria where the answers already given passed 12.

The prefix now also qualifies when it is a grounded statement in its own right: at
least twelve words and a provision named. ``REGENOLD_STAGE2_SALVAGE_GROUNDED`` (default
ON); ``=0`` restores the length comparison alone.
"""
from __future__ import annotations

import pytest

from app.engines._graph_rag_impl import _salvage_truncated_polish
from app.routes.regenold import _engine_cache_key

FLAG = "REGENOLD_STAGE2_SALVAGE_GROUNDED"
DRAFT = "Deployers of high-risk AI systems have several obligations under the Regulation. " * 12
CUT = (
    "No. Under Article 26(6) the duty to keep automatically generated logs applies only to "
    "deployers of high-risk AI systems, and checking payment confirmations is not a high-risk "
    "use. The model's systemic-risk classification concerns its provider and does not"
)
PREFIX = (
    "No. Under Article 26(6) the duty to keep automatically generated logs applies only to "
    "deployers of high-risk AI systems, and checking payment confirmations is not a high-risk "
    "use."
)


def test_a_short_grounded_prefix_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    assert len(PREFIX) < len(DRAFT)
    assert _salvage_truncated_polish(CUT, DRAFT) == PREFIX


def test_a_prefix_that_names_no_provision_is_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    cut = (
        "No. The duty to keep automatically generated logs applies only to deployers of "
        "high-risk systems, which this is not. The model's classification concerns its"
    )
    assert _salvage_truncated_polish(cut, DRAFT) is None


def test_a_bare_verdict_is_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    assert _salvage_truncated_polish("No. Under Article 26(6) the duty to keep", DRAFT) is None


def test_the_switch_restores_the_length_comparison(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(FLAG, "0")
    assert _salvage_truncated_polish(CUT, DRAFT) is None


def test_a_prefix_longer_than_the_draft_is_kept_either_way(monkeypatch: pytest.MonkeyPatch) -> None:
    long_cut = ("The provider must keep the documentation at the disposal of the authorities. " * 6) + "And then it"
    for value in ("0", "1"):
        monkeypatch.setenv(FLAG, value)
        assert _salvage_truncated_polish(long_cut, "A short stub.") is not None


def test_the_switch_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(FLAG, "0")
    off = _engine_cache_key("q", None)
    monkeypatch.setenv(FLAG, "1")
    assert _engine_cache_key("q", None) != off
