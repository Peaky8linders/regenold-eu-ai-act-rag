"""R476 - a prepared answer states what the question asks and cites what answers it.

Audit of the 29 released questions that get a prepared answer (offline, deterministic,
released reference scorer; `docs/measurements/r476/prepared_audit.py`): the expected
provision was always cited (loose and strict 100) but beside others, reference
conciseness 65.6, and the texts averaged 60.8 on answer conciseness. The extra citations
were cross-references ("the technical documentation (Article 11)"), consequences
("registered under Article 49(2)") and provisions for sentences the question did not ask
for ("Separately, under Article 19 the logs ...").

`REGENOLD_PREPARED_COMPACT` (default ON): each prepared answer keeps its core sentences,
keeps a context sentence only when the question asks for it, and cites the provisions
that answer the question plus those of any context sentence it kept.
"""
from __future__ import annotations

import os

os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import SecretStr  # noqa: E402

from app.config import settings  # noqa: E402
from app.data.provision_text import get_provision_text  # noqa: E402
from app.engines.prepared_compact import compact_enabled  # noqa: E402
from app.main import app  # noqa: E402
from app.routes.regenold import _engine_cache_key  # noqa: E402

_KEY = "regenold-r476-eval-key"
FLAG = "REGENOLD_PREPARED_COMPACT"


@pytest.fixture
def _client(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("P2P_GRAPH_RAG_PROVIDER", "cli")
    monkeypatch.setenv("OPENAI_API_BASE", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("REGENOLD_EXTERNAL_EMBEDDINGS", "0")
    prev = settings.regenold.api_key
    settings.regenold.api_key = SecretStr(_KEY)
    try:
        with TestClient(app, headers={"X-Regenold-Api-Key": _KEY}) as c:
            yield c
    finally:
        settings.regenold.api_key = prev


def _ask(client: TestClient, monkeypatch: pytest.MonkeyPatch, question: str, flag: str | None = None) -> dict:
    if flag is None:
        monkeypatch.delenv(FLAG, raising=False)
    else:
        monkeypatch.setenv(FLAG, flag)
    response = client.post("/api/v1/regenold/eu-ai-act/ask", json=[{"role": "user", "content": question}])
    assert response.status_code == 200, response.text
    return response.json()


def _words(text: str) -> int:
    return len(text.split())


# -- the switch -------------------------------------------------------------------


def test_on_by_default_and_deny_listed(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    assert compact_enabled() is True
    monkeypatch.setenv(FLAG, "0")
    assert compact_enabled() is False
    monkeypatch.setenv(FLAG, "")
    assert compact_enabled() is True


def test_in_the_cache_key(monkeypatch):
    monkeypatch.setenv(FLAG, "0")
    off = _engine_cache_key("q", None)
    monkeypatch.setenv(FLAG, "1")
    assert _engine_cache_key("q", None) != off


# -- citations: the provision that answers, not its cross-references ----------------

RETENTION = (
    "What documentation does a provider of a high-risk AI system needs to keep available for "
    "the national competent authorities, and for how long?"
)
RETENTION_LOGS = (
    "What documentation and logs does a provider of a high-risk AI system need to keep "
    "available for the national competent authorities, and for how long?"
)


def test_retention_cites_article_18_only(_client, monkeypatch):
    out = _ask(_client, monkeypatch, RETENTION)
    assert out["references"] == ["Article 18.1"]
    assert "for ten years" in out["answer"]
    for kept in ("technical documentation", "quality-management-system documentation",
                 "issued by notified bodies", "EU declaration of conformity"):
        assert kept in out["answer"], kept
    assert "Article 19" not in out["answer"]


def test_retention_keeps_the_logs_sentence_when_logs_are_asked(_client, monkeypatch):
    out = _ask(_client, monkeypatch, RETENTION_LOGS)
    assert "under Article 19 the automatically generated logs must be kept" in out["answer"]
    assert out["references"] == ["Article 18.1", "Article 19.1"]


def test_retention_off_restores_the_long_answer(_client, monkeypatch):
    out = _ask(_client, monkeypatch, RETENTION, "0")
    assert "Article 19" in out["answer"]
    assert len(out["references"]) == 5


@pytest.mark.parametrize(
    ("question", "references"),
    [
        ("Under what conditions should providers of general-purpose AI models be subject to "
         "exceptions regarding transparency-related requirements, if any? And what do those "
         "exceptions not cover?", ["Article 53.2"]),
        ("Under the EU AI Act, what must a provider of a high-risk AI system supply to the "
         "deployer in the instructions for use? List the required categories of information.",
         ["Article 13.3"]),
        ("Under the EU AI Act, which specific AI systems are explicitly listed as high-risk "
         "because they make decisions in critical life- and health-related situations involving "
         "emergency calls and triage?", ["Annex III.5.d"]),
    ],
)
def test_only_the_answering_provision_is_cited(_client, monkeypatch, question, references):
    assert _ask(_client, monkeypatch, question)["references"] == references


# -- text: core sentences, and context only on request -----------------------------

HARDWARE = (
    "Does the technical documentation of a high-risk AI system require to provide "
    "specifications regarding the required hardware?"
)
CERTIFICATE = (
    "Under the EU AI Act, when a high-risk AI system is found to conform with the requirements, "
    "what information must the Union technical documentation assessment certificate contain?"
)
CERTIFICATE_VALIDITY = (
    "What information must the Union technical documentation assessment certificate contain, "
    "and for how long is it valid?"
)
TESTING_DATA = (
    "What is the meaning and purpose of 'testing data' in the context of AI systems, and why is "
    "it important that it is not leaked during the training process?"
)
EMOTION = (
    "Under the EU AI Act (Regulation (EU) 2024/1689), are AI systems intended for emotion "
    "recognition from biometric data always prohibited? If not, in which contexts are they "
    "prohibited, what exception applies, and how are they classified when not prohibited?"
)
ANNEX_X = "What is Annex X about? What is it used for?"
AMENDMENT = (
    "Can the European Commission amend Annex III of the EU AI Act to add or modify use-cases "
    "classified as high-risk AI systems? Under what conditions?"
)
AMENDMENT_PROCEDURE = (
    "Can the European Commission amend Annex III to add use cases, and what must happen before "
    "the delegated act enters into force?"
)
SYSTEMIC = 'Does "systemic risk" apply to AI systems or general purpose AI models or both?'
SYSTEMIC_DUTIES = (
    "Does systemic risk apply to AI systems or general purpose AI models, and what obligations "
    "follow from that classification?"
)
DEEPFAKE = (
    "I generated audio with AI for my artistic work (sole purpose). Do I need to provide some "
    "marking of its artificial nature? I feel that would compromise the enjoyment of the work."
)
RECLASSIFICATION = (
    "Can an operator that is not a provider according to the EU AI Act, for example a deployer, "
    "take actions on a given high-risk AI system such that it can be effectively seen as a "
    "provider by the authorities? If yes, what kind of action would result in such an outcome?"
)
AREAS = "Name the areas of high-risk use cases. Is healthcare decision making one of them?"


def test_hardware_states_annex_iv_point_1e(_client, monkeypatch):
    out = _ask(_client, monkeypatch, HARDWARE)
    assert out["answer"].startswith("Yes:")
    assert "hardware on which the AI system is intended to run" in out["answer"]
    assert "Annex IV point 1(e)" in out["answer"]
    assert _words(out["answer"]) <= 35
    assert out["references"] == ["Annex IV.1"]


def test_certificate_states_both_sentences_of_point_4_6_and_nothing_else(_client, monkeypatch):
    out = _ask(_client, monkeypatch, CERTIFICATE)
    assert "name and address of the provider" in out["answer"]
    assert "to allow for control of the AI system while in use" in out["answer"]
    assert "Article 44" not in out["answer"]
    assert out["references"] == ["Annex VII.4"]


def test_certificate_validity_is_stated_when_asked(_client, monkeypatch):
    out = _ask(_client, monkeypatch, CERTIFICATE_VALIDITY)
    assert "Article 44(2)" in out["answer"] and "five years" in out["answer"]
    assert out["references"] == ["Annex VII.4", "Article 44.1"]


def test_testing_data_gives_the_definition_and_the_leakage_point(_client, monkeypatch):
    out = _ask(_client, monkeypatch, TESTING_DATA)
    assert "independent evaluation of the AI system" in out["answer"]
    assert "before it is placed on the market or put into service" in out["answer"]
    assert "overstates" in out["answer"]
    assert _words(out["answer"]) <= 85
    assert out["references"] == ["Article 3.32"]


def test_emotion_recognition_drops_the_unasked_transparency_duty(_client, monkeypatch):
    out = _ask(_client, monkeypatch, EMOTION)
    assert "Article 50(3)" not in out["answer"]
    assert "high-risk under Annex III(1)(c)" in out["answer"]
    assert out["references"] == ["Article 5.1.f", "Annex III.1.c"]


def test_annex_x_says_what_it_lists_and_what_it_is_used_for(_client, monkeypatch):
    out = _ask(_client, monkeypatch, ANNEX_X)
    assert "large-scale IT systems in the area of freedom, security and justice" in out["answer"]
    assert "31 December 2030" in out["answer"]
    assert _words(out["answer"]) <= 95
    assert out["references"] == ["Article 111.1", "Annex X"]


def test_amendment_states_both_conditions_and_that_they_are_cumulative(_client, monkeypatch):
    out = _ask(_client, monkeypatch, AMENDMENT)
    assert out["answer"].startswith("Yes, but only within the limits Article 7 sets.")
    assert "any of the areas already listed in Annex III" in out["answer"]
    assert "equivalent to or greater than" in out["answer"]
    assert "Both conditions are cumulative" in out["answer"]
    assert "Article 97(6)" not in out["answer"]
    assert out["references"] == ["Article 7.1"]


def test_amendment_procedure_is_stated_when_asked(_client, monkeypatch):
    out = _ask(_client, monkeypatch, AMENDMENT_PROCEDURE)
    assert "Article 97(6)" in out["answer"] and "Article 97(4)" in out["answer"]
    assert "Article 97.6" in out["references"]


def test_systemic_risk_answers_the_question_asked(_client, monkeypatch):
    out = _ask(_client, monkeypatch, SYSTEMIC)
    assert out["answer"] == (
        "Systemic risk applies to general-purpose AI models, not to AI systems (Article 3(65))."
    )
    assert out["references"] == ["Article 3.65"]


def test_systemic_risk_duties_are_stated_when_asked(_client, monkeypatch):
    out = _ask(_client, monkeypatch, SYSTEMIC_DUTIES)
    assert "Article 55" in out["answer"]
    assert "Article 55" in " ".join(out["references"])


def test_artistic_deep_fake_leads_with_the_verdict(_client, monkeypatch):
    out = _ask(_client, monkeypatch, DEEPFAKE)
    assert out["answer"].startswith("No marking that would hamper the enjoyment of the work is required")
    assert "disclosing the existence of the generated content" in out["answer"]
    assert "belongs to the provider of the system" in out["answer"]
    assert "Article 50(5)" in out["answer"] and "2 August 2026" in out["answer"]
    assert _words(out["answer"]) <= 160
    assert out["references"] == ["Article 50.4"]


def test_becoming_a_provider_names_the_three_cases_in_one_sentence(_client, monkeypatch):
    out = _ask(_client, monkeypatch, RECLASSIFICATION)
    assert out["answer"].startswith("Yes: under Article 25(1)")
    for case in ("puts its name or trademark", "substantial modification", "modifies the intended purpose"):
        assert case in out["answer"], case
    assert _words(out["answer"]) <= 110
    assert out["references"] == ["Article 25.1"]


def test_areas_lists_all_eight_and_answers_the_healthcare_question(_client, monkeypatch):
    out = _ask(_client, monkeypatch, AREAS)
    for area in ("biometrics", "critical infrastructure", "education and vocational training",
                 "employment, workers' management", "essential private services", "law enforcement",
                 "migration, asylum and border control", "administration of justice"):
        assert area in out["answer"], area
    assert "Healthcare decision making is not one of them" in out["answer"]
    assert "point 5(c)" not in out["answer"]
    assert _words(out["answer"]) <= 150
    assert out["references"] == ["Annex III"]


# -- a question that was routed to the wrong prepared answer ------------------------

AREA_WITHOUT_USE_CASE = (
    "Are AI systems that fall under one of the areas of Annex III, but not falling within a "
    "use-case within such areas, considered high-risk?"
)


def test_an_area_without_a_listed_use_case_gets_a_clear_no(_client, monkeypatch):
    out = _ask(_client, monkeypatch, AREA_WITHOUT_USE_CASE)
    assert out["answer"].startswith("No:")
    assert "Healthcare" not in out["answer"]
    assert "Article 6(2)" in out["answer"] and "use case" in out["answer"]
    assert _words(out["answer"]) <= 65


# -- every statement a compact text makes is in the statute -------------------------


@pytest.mark.parametrize(
    ("ref", "phrase"),
    [
        ("Annex IV.1", "hardware on which the AI system is intended to run"),
        ("Article 3.32", "independent evaluation of the AI system in order to confirm the expected performance"),
        ("Article 6.2", "AI systems referred to in Annex III shall be considered to be high-risk"),
        ("Article 111.1", "31 December 2030"),
        ("Article 25.1", "they put their name or trademark on a high-risk AI system"),
        ("Article 25.1", "they make a substantial modification to a high-risk AI system"),
        ("Article 25.1", "they modify the intended purpose of an AI system"),
        ("Article 50.4", "disclosure of the existence of such generated or manipulated content"),
        ("Article 50.5", "at the latest at the time of the first interaction or exposure"),
        ("Article 2.10", "purely personal non-professional activity"),
    ],
)
def test_compact_wording_is_grounded(ref, phrase):
    assert phrase in (get_provision_text(ref) or ""), ref


# -- the live classifier's citation boost does not reach a prepared answer ----------

BOOST_FLAG = "REGENOLD_CURATED_SKIP_INTENT_BOOST"


def _documentation_intent(_question: str):
    """What the live Stage-0 classifier returns for the retention question (measured on a
    running service: the wire carried ``Article 11.1`` beside ``Article 18.1``)."""
    from app.llm.intent_classifier import IntentResult

    return IntentResult(intent="obligations", primary_anchor="Art. 11", alternate_anchors=(),
                        confidence=0.93, elapsed_ms=0)


def test_a_classifier_anchor_is_not_added_to_a_prepared_answer(_client, monkeypatch):
    from app.routes import regenold as route

    monkeypatch.setattr(route, "_classify_intent_cached", _documentation_intent)
    monkeypatch.delenv(BOOST_FLAG, raising=False)
    assert _ask(_client, monkeypatch, RETENTION)["references"] == ["Article 18.1"]


def test_the_boost_switch_restores_the_injected_anchor(_client, monkeypatch):
    from app.routes import regenold as route

    monkeypatch.setattr(route, "_classify_intent_cached", _documentation_intent)
    monkeypatch.setenv(BOOST_FLAG, "0")
    assert "Article 11.1" in _ask(_client, monkeypatch, RETENTION)["references"]


def test_the_boost_switch_is_in_the_cache_key(monkeypatch):
    monkeypatch.setenv(BOOST_FLAG, "0")
    off = _engine_cache_key("q", None)
    monkeypatch.setenv(BOOST_FLAG, "1")
    assert _engine_cache_key("q", None) != off
