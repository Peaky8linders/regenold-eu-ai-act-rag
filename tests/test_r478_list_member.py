"""R478 — a list member keeps all its parts, and the bullet no longer asks for "short noun phrases".

R477 appended "Keep each member whole" to a bullet that also asked for "one compact sentence of short
noun phrases". Released row 43's answers kept shortening Annex IX point 3 ("a brief description of
the AI system, its intended purpose, and other information necessary for the identification of the
system") to "a brief system description and intended purpose": the judge failed it once in five
runs and passed it on leniency the other four. On a list ask the bullet now asks for every member
with all its parts and names the closing clauses that get cut; any other ask keeps the old bullet.
"""
from __future__ import annotations

import os

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402

from app.data import graph_rag_prompts as prompts  # noqa: E402

LIST_Q = (
    "Under the EU AI Act, what specific information must a provider/prospective provider submit (and "
    "keep up to date) regarding testing of a high-risk AI system in real-world conditions outside an AI "
    "regulatory sandbox?"
)
PLAIN_Q = "Does the AI Act apply to an AI system used only for military purposes?"


@pytest.fixture(autouse=True)
def _defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REGENOLD_CONCISE_CLARITY", raising=False)


def test_a_list_ask_asks_for_every_member_with_all_its_parts() -> None:
    user = prompts.build_evidence_answer_user(LIST_Q, "evidence")
    assert "each with all of its parts" in user
    assert "Keep each member whole, in the Act's words" in user
    assert '"and other ..."' in user
    assert "short noun phrases" not in user


def test_another_ask_keeps_the_compact_bullet() -> None:
    user = prompts.build_evidence_answer_user(PLAIN_Q, "evidence")
    assert "short noun phrases" in user
    assert "each with all of its parts" not in user
    assert "Keep each member whole" not in user


def test_the_clarity_switch_restores_the_compact_bullet_on_a_list_ask(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REGENOLD_CONCISE_CLARITY", "0")
    user = prompts.build_evidence_answer_user(LIST_Q, "evidence")
    assert "short noun phrases" in user
    assert "each with all of its parts" not in user
