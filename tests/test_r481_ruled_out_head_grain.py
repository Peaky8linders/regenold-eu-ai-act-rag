"""R481 - a provision the answer only rules out is cited whole, not at an invented point.

The grain deepener (R386) picks the point of a bare head that best matches the question and the
answer. For a head the answer rules out there is no right point: "not a use case listed in Annex
III" shipped ``Annex III.6.d`` (law enforcement) on a photo gallery (live row tp_v4_006, 21 December
2026), and "would not itself fall under Annex I or Annex III" shipped ``Annex III.7.b`` (asylum).
Over the 279 recorded answers to released questions, 0 of 10 such points are in the key.
"""
from __future__ import annotations

import pytest

from app.routes import regenold as route

SWITCH = "REGENOLD_GRAIN_RULED_OUT_HEAD"
PHOTO_Q = (
    "A photo-gallery app uses AI to automatically tag and group your own private photos by content. "
    "No output is shared. Limited-risk (transparency) or minimal-risk under the EU AI Act?"
)
PHOTO_A = (
    "Minimal risk. Tagging and grouping photos by content is not a use case listed in Annex III, so it "
    "is not high-risk under Article 6(2). No Article 50 transparency duty applies, because the app does "
    "not generate synthetic content, produce deepfakes, or perform emotion recognition or biometric "
    "categorisation."
)


@pytest.fixture(autouse=True)
def _default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SWITCH, raising=False)


def test_the_live_failure_cites_the_annex_whole() -> None:
    assert route._deepen_ref_grain(["Annex III"], PHOTO_Q, PHOTO_A) == ["Annex III"]


def test_the_switch_restores_the_invented_point(monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-vacuity: the deepener does pick a point here when the rule is off."""
    monkeypatch.setenv(SWITCH, "0")
    assert route._deepen_ref_grain(["Annex III"], PHOTO_Q, PHOTO_A) == ["Annex III.6.d"]


@pytest.mark.parametrize(
    ("prose", "head"),
    [
        ("Minimal risk, outside the Article 5 prohibited practices.", "Article 5"),
        ("The duty applies even if the new use would not itself fall under Annex I or Annex III.", "Annex III"),
        ("The new use falls under neither Annex I nor Annex III.", "Annex I"),
        ("University teaching is none of the eight prohibited practices in Article 5.", "Article 5"),
        ("Article 50 does not apply to it.", "Article 50"),
        ("An inventory tool matches no Annex III use case.", "Annex III"),
        ("It is minimal risk, not high-risk under Article 6.", "Article 6"),
        ("It is not among the practices prohibited under Article 5.", "Article 5"),
        ("Spell checking does not trigger Article 50.", "Article 50"),
        ("The tool is neither prohibited under Article 5 nor listed in Annex III.", "Article 5"),
        ("It is a minimal-risk system that is not covered by Annex III.", "Annex III"),
        ("No Article 50 transparency duty applies.", "Article 50"),
        ("It is not a prohibited practice under Article 5.", "Article 5"),
    ],
)
def test_a_ruled_out_mention_is_recognised(prose: str, head: str) -> None:
    assert route._head_only_ruled_out(head, prose)


@pytest.mark.parametrize(
    ("prose", "head"),
    [
        ("Yes. Annex III lists recruitment, so the system is high-risk.", "Annex III"),
        # Ruled out once, relied on once.
        ("It is not prohibited by Article 5. Article 5 still bans the manipulative variant.", "Article 5"),
        # The negation belongs to another clause.
        ("The system is not prohibited, but Article 26 binds the deployer.", "Article 26"),
        ("It is not high-risk because Article 6 takes the narrow procedural task out.", "Article 6"),
        ("The provider reports without undue delay under Article 73.", "Article 73"),
        ("Providers must meet not only Article 9 but every requirement.", "Article 9"),
        # Another law's article is not a mention of ours.
        ("No duty arises under Article 5 GDPR.", "Article 5"),
        ("Nothing is said about it here.", "Annex III"),
        # The rule is stated in the negative: the answer relies on the provision.
        ("Untargeted scraping of facial images is not permitted under Article 5.", "Article 5"),
        ("Predicting crime based solely on profiling is not allowed under Article 5.", "Article 5"),
        ("A system that exploits elderly people is not lawful under Article 5.", "Article 5"),
        ("Such categorisation may not be placed on the market under Article 5.", "Article 5"),
        ("Deployers may not publish a deep fake without the disclosure required by Article 50.", "Article 50"),
        ("Users must be told they are not talking to a human under Article 50.", "Article 50"),
        ("The provider keeps it for no less than ten years under Article 18.", "Article 18"),
        ("The report is due no later than 15 days after awareness under Article 73.", "Article 73"),
        ("A small provider is not exempt from Article 11.", "Article 11"),
        ("Its duties are not limited to Article 26.", "Article 26"),
        ("The data set does not comply with Article 10.", "Article 10"),
        ("A provider established outside the Union appoints a representative under Article 22.", "Article 22"),
        ("The duty binds whether or not the system is high-risk under Article 6.", "Article 6"),
        ("A system that is not high-risk may still trigger Article 50.", "Article 50"),
        ("The system is not covered by the exemption in Article 2.", "Article 2"),
        ("The buyer is not a provider within the meaning of Article 3.", "Article 3"),
        ("Deployers must not engage in the practices listed in Article 5.", "Article 5"),
        ("No provider may use the practices prohibited by Article 5.", "Article 5"),
        # Second review: the negation governs something else, or is itself negated.
        ("Outside law enforcement it is high-risk under Article 6 with Annex III.", "Annex III"),
        ("It sits outside the high-risk tier and is subject to the Article 50 duties.", "Article 50"),
        ("Employee consent does not cure a practice prohibited under Article 5.", "Article 5"),
        ("Keeping a human in the loop does not take the tool outside Annex III.", "Annex III"),
        ("A chatbot vendor outside the Union falls under Article 2.", "Article 2"),
        ("There is no doubt that the practice falls under Article 5.", "Article 5"),
        ("No system listed in Annex III may be placed on the market without an assessment.", "Annex III"),
        ("Registration does not remove the practice from those prohibited by Article 5.", "Article 5"),
        ("It does not matter that the use case is listed in Annex III.", "Annex III"),
        ("The provider documents that the system is not high-risk under Article 6.", "Article 6"),
        ("Keep a classification assessment confirming the system is not high-risk under Article 6.", "Article 6"),
        # A point written after a comma is a point the answer names.
        ("It is not listed in Annex III, point 4(a).", "Annex III"),
        ("It is not prohibited by Article 5, paragraph 1.", "Article 5"),
        # Relied on in the plural, ruled out in the singular.
        ("Articles 9 and 10 bind the provider. The use falls outside Article 9 for the deployer.", "Article 9"),
        # The negation is about something listed in the provision, not the provision.
        ("The exception in Article 5 does not apply.", "Article 5"),
    ],
)
def test_a_provision_the_answer_relies_on_is_not_ruled_out(prose: str, head: str) -> None:
    assert not route._head_only_ruled_out(head, prose)


def test_a_point_the_answer_names_still_reaches_the_wire() -> None:
    """The rule stops a guess; it never blocks a point the prose states itself."""
    prose = "The tool is not listed in Annex III point 4(a), because it ranks no job applicants."
    assert not route._head_only_ruled_out("Annex III", prose)


def test_a_relied_on_head_is_still_deepened() -> None:
    question = "Is an AI system that screens job applications for recruitment high-risk?"
    prose = "Yes. Annex III lists AI systems used for recruitment, including to filter job applications."
    out = route._deepen_ref_grain(["Annex III"], question, prose)
    assert out and out[0].startswith("Annex III.4")


@pytest.mark.parametrize("value", ["", "yes", "garbage"])
def test_only_a_deny_list_value_turns_it_off(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(SWITCH, value)
    assert route._deepen_ref_grain(["Annex III"], PHOTO_Q, PHOTO_A) == ["Annex III"]


def test_the_switch_is_in_the_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SWITCH, "1")
    on = route._engine_cache_key(PHOTO_Q, None)
    monkeypatch.setenv(SWITCH, "0")
    assert route._engine_cache_key(PHOTO_Q, None) != on
