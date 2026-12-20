"""R480 - the law text a question asks about reaches the Stage-2 evidence.

Two released rows failed a criterion because the text that answers them was cut:

* row 58 (the scientific panel): Article 68 is 3,073 characters and the excerpt budget is
  1,200, so paragraphs 2 (members) and 3 (tasks) were dropped. The first provision is now
  quoted whole when the question is open, asks two or more things, and the provision is at
  most 3,200 characters (``REGENOLD_LEAD_PROVISION_FULL``).
* row 65 (the EU database): Article 71 leaves the database's content to Annex VIII and no
  text of Annex VIII was sent. A question that asks for that content now gets the whole
  annex and an instruction to state it (``REGENOLD_LONG_ANNEX_TEXT``). The annex alone was
  not enough: 11 of 12 replayed answers named its Sections and not what they hold
  (``docs/measurements/r480/replay.jsonl``).
"""
from __future__ import annotations

import os
from unittest.mock import patch

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from app.config import settings  # noqa: E402
from app.data.provision_text import get_provision_text  # noqa: E402
from app.engines import annex_content  # noqa: E402
from app.main import app  # noqa: E402
from app.routes.regenold import _engine_cache_key  # noqa: E402

_KEY = "regenold-r480-eval-key"
LEAD = "REGENOLD_LEAD_PROVISION_FULL"
ANNEX = "REGENOLD_LONG_ANNEX_TEXT"

PANEL = (
    "Under the EU AI Act, what is the scientific panel of independent experts, what are its main "
    "support/advisory tasks, and what key characteristics/selection requirements apply to its members?"
)
DATABASE = (
    "Under the EU AI Act, what is the EU database for high-risk AI systems, what categories of "
    "information must it contain, and who is the controller of that database?"
)
REAL_WORLD_TESTING = (
    "Under the EU AI Act, what specific information must a provider/prospective provider "
    "submit (and keep up to date) regarding testing of a high-risk AI system in real-world "
    "conditions outside an AI regulatory sandbox?"
)
CONTROLLER = "The Commission shall be the controller of the EU database"
CLAUSE = "CONTENT TO STATE:"


@pytest.fixture
def _client():
    prev = settings.regenold.api_key
    settings.regenold.api_key = SecretStr(_KEY)
    try:
        with TestClient(app, headers={"X-Regenold-Api-Key": _KEY}) as c:
            yield c
    finally:
        settings.regenold.api_key = prev


@pytest.fixture
def dispatched(_client, monkeypatch):
    """The Stage-2 user message for a question, with the named switches set."""

    def run(question: str, **flags: str) -> str:
        for name in (LEAD, ANNEX):
            monkeypatch.delenv(name, raising=False)
        for name, value in flags.items():
            monkeypatch.setenv(name, value)
        monkeypatch.setenv("P2P_GRAPH_RAG_ENABLE_STAGE2", "1")
        monkeypatch.setenv("REGENOLD_STAGE2_MIN_CONFIDENCE", "0")
        monkeypatch.setenv("REGENOLD_QUERY_DENOISER", "0")
        monkeypatch.setenv("REGENOLD_EXTERNAL_EMBEDDINGS", "0")
        monkeypatch.delenv("P2P_GRAPH_RAG_PROVIDER", raising=False)
        seen: dict = {}

        def fake(*args, **kwargs):
            seen.update(kwargs)
            return "Article 71 sets up the EU database, and the Commission is its controller."

        with patch("app.llm.openai_wrapper_provider.is_openai_wrapper_enabled", return_value=True), \
                patch("app.engines.graph_rag._openai_wrapper_complete_for_graph_rag", side_effect=fake):
            response = _client.post(
                "/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": question}]
            )
        assert response.status_code == 200, response.text
        assert seen.get("user"), "the question never reached Stage-2"
        return str(seen["user"])

    return run


def _verbatim(message: str, ref: str) -> str:
    """The excerpt quoted for ``ref`` in the VERBATIM PROVISION TEXT block."""
    block = message.split("VERBATIM PROVISION TEXT", 1)[1]
    entry = block.split(f"- [{ref}]", 1)[1]
    return entry.split("\n- [", 1)[0].split("ANSWER CONTRACT", 1)[0]


# -- the first provision in full ------------------------------------------------------


def test_the_panel_question_gets_article_68_in_full(dispatched) -> None:
    body = " ".join(str(get_provision_text("Article 68")).split())
    assert body in _verbatim(dispatched(PANEL), "Art. 68")


def test_the_database_question_gets_the_controller_paragraph(dispatched) -> None:
    assert CONTROLLER in _verbatim(dispatched(DATABASE), "Art. 71")


def test_the_lead_switch_restores_the_excerpt(dispatched) -> None:
    off = dispatched(DATABASE, **{LEAD: "0"})
    assert CONTROLLER not in _verbatim(off, "Art. 71")


def test_only_the_first_provision_is_quoted_in_full(dispatched) -> None:
    on, off = dispatched(PANEL), dispatched(PANEL, **{LEAD: "0"})
    assert _verbatim(on, "Art. 67") == _verbatim(off, "Art. 67")
    grown = len(" ".join(str(get_provision_text("Article 68")).split()))
    assert 0 < len(on) - len(off) < grown


@pytest.mark.parametrize("question", [
    # one thing asked
    "What is the role of the scientific panel of independent experts under the EU AI Act?",
    # led by a yes/no question
    "Does the EU database have to be publicly accessible, and who is its controller?",
    # the first provision (Article 17, 4,000+ characters) is over the cap
    "Which elements must the quality management system of Article 17 cover, and who must put it in place?",
])
def test_other_questions_keep_the_excerpt(dispatched, question) -> None:
    assert dispatched(question) == dispatched(question, **{LEAD: "0"})


@pytest.mark.parametrize(("question", "whole"), [
    # "And" that opens a question joins it to the previous turn; it is not a second ask
    ("And what does that article require of deployers?", False),
    ("Conversation so far:\nUser: What is Article 28?\n\nLatest question:\nAnd what does it require?", False),
    ("What is the EU database? And who is its controller?", True),
    ("What is the EU database and who is its controller?", True),
])
def test_an_opening_and_is_not_a_second_ask(question, whole) -> None:
    from app.engines import _graph_rag_impl as impl

    assert impl._quote_lead_in_full(question) is whole


# -- the long annex -------------------------------------------------------------------


def test_the_database_question_gets_annex_viii_whole(dispatched) -> None:
    message = dispatched(DATABASE)
    assert " ".join(str(get_provision_text("Annex VIII")).split()) in message


def test_the_instruction_to_state_it_comes_before_provisions_to_name(dispatched) -> None:
    message = dispatched(DATABASE)
    assert message.count(CLAUSE) == 1
    assert "Annex VIII" in message.split(CLAUSE, 1)[1][:400]
    assert message.index(CLAUSE) < message.index("PROVISIONS TO NAME:")


def test_the_annex_switch_restores_the_message_without_it(dispatched) -> None:
    message = dispatched(DATABASE, **{ANNEX: "0"})
    assert "A scanned copy of the certificate" not in message
    assert CLAUSE not in message


def test_a_retrieved_annex_is_quoted_whole_when_its_content_is_asked(dispatched) -> None:
    """The excerpt of a retrieved Annex VIII never reached Section B items 6, 7 or Section C."""
    question = "Which information belongs in Annex VIII Section B?"
    item = "A short summary of the grounds on which the AI system is considered to be not-high-risk"
    assert item in dispatched(question)
    assert item not in dispatched(question, **{ANNEX: "0"})


@pytest.mark.parametrize("question", [
    REAL_WORLD_TESTING,  # released row 43: the short Annex IX path is unchanged
    "Do we have to register a high-risk AI system that we only use inside our own company?",
    "Is our recruitment tool, which ranks job applicants, a high-risk AI system?",
])
def test_other_questions_are_unchanged(dispatched, question) -> None:
    assert dispatched(question) == dispatched(question, **{ANNEX: "0"})


@pytest.mark.parametrize("question", [
    DATABASE,
    "What information do providers have to submit when they register in the EU database?",
    "List the details a public authority enters in the EU database as a deployer.",
    "What must the EU database contain?",
    "What are the contents of the EU database?",
    "Which information belongs in Annex VIII Section B?",
])
def test_questions_that_ask_for_the_annexs_content(question) -> None:
    assert annex_content.asks_for_annex_content(question, "Annex VIII")


@pytest.mark.parametrize("question", [
    "Who is the controller of the EU database?",
    "Does the EU database contain personal data, and whose?",
    "Does the EU database have to contain a copy of the declaration of conformity?",
    "Which high-risk AI systems does the EU database cover?",
    "What can a deployer do if it cannot find a high-risk AI system in the EU database?",
    "When must a provider register a high-risk AI system?",
    "What must the technical documentation of a high-risk AI system contain?",
    "What information must deployers give to workers?",
])
def test_questions_that_do_not(question) -> None:
    assert not annex_content.asks_for_annex_content(question, "Annex VIII")


def test_an_annex_outside_the_table_is_never_asked_for() -> None:
    assert not annex_content.asks_for_annex_content(DATABASE, "Annex III")


def test_only_the_live_question_is_read() -> None:
    asks = annex_content.asks_for_annex_content
    flat = f"Conversation so far:\nuser: {DATABASE}\nLatest question: Who enforces the Act?"
    assert not asks(flat, "Annex VIII")
    assert asks(f"Conversation so far:\nuser: Hi\nLatest question: {DATABASE}", "Annex VIII")


def test_the_table_matches_the_law_text() -> None:
    for annex, spec in annex_content.LONG_ANNEXES.items():
        assert annex_content.whole_annex_text(annex), annex
        for article in spec.delegated_by:
            assert annex in " ".join(str(get_provision_text(article)).split()), (annex, article)


@pytest.mark.parametrize("question", [
    "What personal data does the EU database contain?",
    "Which personal data does the EU database for high-risk AI systems hold?",
])
def test_personal_data_in_the_database_is_article_71_5_not_the_annex(question) -> None:
    from app.engines.annex_content import asks_for_annex_content

    assert not asks_for_annex_content(question, "Annex VIII")


def test_an_annex_retrieved_too_low_to_be_quoted_is_still_added(monkeypatch) -> None:
    """Only the first eight provisions are quoted; a ninth-placed annex was neither quoted nor added."""
    from types import SimpleNamespace

    from app.engines import _graph_rag_impl as impl

    refs = ["Art. 71", *[f"Art. {n}" for n in range(8, 15)], "Annex VIII"]
    monkeypatch.setattr(impl, "_context_article_refs", lambda _context: refs)
    context = SimpleNamespace(question=DATABASE, referenced_annexes_and_recitals=[])
    impl._expand_long_annexes(context)
    assert [e["ref"] for e in context.referenced_annexes_and_recitals] == ["Annex VIII"]
    assert impl._asked_annexes(context) == ["Annex VIII"]


@pytest.mark.parametrize("flag", [LEAD, ANNEX])
def test_the_switches_are_in_the_cache_key(monkeypatch, flag) -> None:
    monkeypatch.setenv(flag, "0")
    off = _engine_cache_key(DATABASE, None)
    monkeypatch.setenv(flag, "1")
    assert _engine_cache_key(DATABASE, None) != off


@pytest.mark.parametrize("blank", ["", "yes", "on", "1"])
def test_a_blank_or_unexpected_value_keeps_the_switches_on(monkeypatch, blank) -> None:
    from app.engines._graph_rag_impl import _lead_provision_full_enabled

    monkeypatch.setenv(ANNEX, blank)
    monkeypatch.setenv(LEAD, blank)
    assert annex_content.long_annex_enabled()
    assert _lead_provision_full_enabled()
