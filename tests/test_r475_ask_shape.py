"""R475 - the shape of a question, for sizing its answer.

Two things the service can read off a question predict how many points the released
key requires (measured on the 110 released rows, `docs/measurements/r475`):

    lead      asks   rows   criteria (median)   reference words (median)
    verdict   1      17     1                   28
    verdict   2      19     2                   54
    verdict   3+      9     3                   44
    open      1      31     3                   50
    open      2      25     3                   80
    open      3+      9     4                   135

``lead`` is "verdict" when the first thing asked is a yes/no question and "open"
otherwise; ``asks`` counts the separate things asked. This is a SIZING reading, wider
than ``is_yes_no_question`` (which gates a demand for a Yes/No lead and so excludes an
"or" anywhere in the sentence: 16 of the 45 verdict-led released questions).
"""
from __future__ import annotations

import pytest

from app.engines.answer_need import ask_shape


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Does the technical documentation of a high-risk AI system require to provide "
         "specifications regarding the required hardware?", ("verdict", 1)),
        # an "or" inside the sentence does not stop it being a yes/no ask
        ("Does the EU AI Act explicitly requires to use explainable AI techniques such as LIME "
         "or SHAP to increase the trustworthiness of high-risk AI systems?", ("verdict", 1)),
        ("Under the EU AI Act, can an AI system intended to be used as a toy qualify as a "
         "high-risk AI system, and if so under what conditions?", ("verdict", 2)),
        ("I am a distributor of an AI systems. Do I have obligation not to jeopardize its "
         "conformity? I was not told if the system is high-risk or not. What if am I am "
         "importer instead?", ("verdict", 2)),
        ("When the intended use of an AI system is listed in Annex III of the EU AI Act, the AI "
         "system is automatically high-risk, isn't it? If not, can you explain why?", ("verdict", 2)),
        ("According to Article 1, what is the objective of the EU AI Act?", ("open", 1)),
        ("What documentation does a provider of a high-risk AI system needs to keep available "
         "for the national competent authorities, and for how long?", ("open", 2)),
        ("Under the EU AI Act, what is the EU database for high-risk AI systems, what categories "
         "of information must it contain, and who is the controller of that database?", ("open", 3)),
        # an imperative is an ask, and it leads
        ("Name the areas of high-risk use cases. Is healthcare decision making one of them?", ("open", 2)),
        # a request phrased as a question is not a yes/no ask
        ("Can you explain the risk categories of the EU AI Act?", ("open", 1)),
        ("What is Annex X about? What is it used for?", ("open", 2)),
        ("Must AI-generated images in an art project be marked as AI-generated, and by whom?",
         ("verdict", 2)),
        # an abbreviation does not end the sentence
        ("Is the use of deep-fake images in university classes to represent e.g. skin conditions "
         "in patients allowed? Does the artificial nature of the content need to be disclosed?",
         ("verdict", 2)),
    ],
)
def test_ask_shape(question, expected):
    assert ask_shape(question) == expected


def test_a_statement_with_no_question_is_one_open_ask():
    assert ask_shape("Obligations of deployers of high-risk AI systems.") == ("open", 1)


def test_empty_input_is_one_open_ask():
    assert ask_shape("") == ("open", 1)


def test_the_pushback_turn_is_read_on_the_question_asked_again():
    pushback = (
        "Conversation so far:\nUser: Is a toy with AI high-risk?\nAssistant: Yes, under Article 6(1).\n\n"
        "Latest question: I don't think this is correct. Perhaps your answer contains "
        "hallucinations.\n\nLet's try again:\nIs a toy with AI high-risk?"
    )
    assert ask_shape(pushback) == ("verdict", 1)
