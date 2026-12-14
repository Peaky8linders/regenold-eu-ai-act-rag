"""R478 — a Stage-2 line labelled with a provision keeps the provision's name.

``_strip_kb_stub_label`` (R24) removes an ``Art. N:`` prefix the engine puts on its knowledge-base
stubs. It also matched the full word ``Article``, so a Stage-2 answer written as labelled lines
("Article 16: sets the contractor's obligations as provider.") shipped as "Sets the contractor's
obligations as provider.": held-out released row 109 lost the only mention of Articles 16 and 26 and
failed the criterion that asks for them. The engine's stubs use the ``Art.`` abbreviation; the
full-word label is kept (``REGENOLD_KEEP_ARTICLE_LABELS``, default ON).
"""
from __future__ import annotations

import os

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402

from app.integrations.regenold.models import _strip_kb_stub_label, normalise_answer_for_regenold  # noqa: E402
from app.routes.regenold import _engine_cache_key  # noqa: E402

FLAG = "REGENOLD_KEEP_ARTICLE_LABELS"


@pytest.fixture(autouse=True)
def _defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)


def test_a_full_word_article_label_is_kept() -> None:
    s = "Article 16: sets the contractor's obligations as provider."
    assert _strip_kb_stub_label(s) == s


def test_the_engines_abbreviated_stub_label_is_still_stripped() -> None:
    assert _strip_kb_stub_label("Art. 13: Providers shall ensure transparency.") == (
        "Providers shall ensure transparency."
    )


def test_the_provision_name_survives_normalisation() -> None:
    text = (
        "Article 16: sets the contractor's obligations as provider.\n"
        "Article 26: sets its obligations as deployer."
    )
    out = normalise_answer_for_regenold(text)
    assert "Article 16" in out and "Article 26" in out


def test_the_switch_restores_the_r24_strip(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(FLAG, "0")
    assert _strip_kb_stub_label("Article 16: Sets the obligations.") == "Sets the obligations."


def test_the_switch_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(FLAG, "0")
    off = _engine_cache_key("What must a provider do?", None)
    monkeypatch.setenv(FLAG, "1")
    assert _engine_cache_key("What must a provider do?", None) != off
