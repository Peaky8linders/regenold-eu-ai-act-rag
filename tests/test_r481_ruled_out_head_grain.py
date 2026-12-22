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
