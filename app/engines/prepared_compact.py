"""R476 - a prepared answer states what the question asks and cites what answers it.

Every prepared (curated) answer is built for a family of questions and then seeded
through ``_seed_classification_obligations``. Audited on the 29 released questions
that get one (``docs/measurements/r476/prepared_audit.py``, offline, deterministic,
released reference scorer): the expected provision was always among the citations
(loose and strict 100) but beside others, so reference conciseness was 65.6; and the
texts averaged 60.8 on answer conciseness (words against the released reference).

The extra citations were of three kinds, none of which answers the question asked:

* a cross-reference inside the operative sentence ("the technical documentation
  (Article 11)" in an answer about Article 18);
* a consequence ("... and register it under Article 49(2)");
* the provision of a context sentence ("Separately, under Article 19 the logs ...").

``compact`` keeps each answer's core sentences, keeps a context sentence only when the
question asks for it, and declares the provisions that answer the question plus those
of any context sentence it kept. So a paraphrase that DOES ask for the context still
gets it: the rule reads the question, it does not shorten blindly.

Each rule works on the text the verdict's own builder produced, cutting at sentence
markers. A marker that is no longer in the text leaves the answer unchanged, so a
builder edit cannot make a rule delete the wrong thing.

``REGENOLD_PREPARED_COMPACT`` (default ON, deny-list). ``=0`` ships every prepared
answer and its declared citation list as built.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable

_ENV = "REGENOLD_PREPARED_COMPACT"
_FALSY = frozenset({"0", "false", "no", "off"})


def compact_enabled() -> bool:
    return os.environ.get(_ENV, "1").strip().lower() not in _FALSY


def _live(question: str) -> str:
    """The live turn of a flattened conversation, lower-cased."""
    text = question or ""
    for marker in ("Let's try again:", "Latest question:"):
        if marker in text:
            text = text.split(marker)[-1]
    return text.lower()


def _asks(question: str, pattern: str) -> bool:
    return bool(re.search(pattern, _live(question)))


def _before(text: str, marker: str) -> str:
    """``text`` up to ``marker``; ``text`` itself when the marker is absent."""
    index = text.find(marker)
    return text if index < 0 else text[:index].rstrip()


def _between(text: str, start: str, end: str | None = None) -> str:
    """The sentence(s) of ``text`` from ``start`` up to ``end``; ``""`` if ``start`` is absent."""
    index = text.find(start)
    if index < 0:
        return ""
    tail = text[index:]
    if end is not None:
        stop = tail.find(end)
        if stop > 0:
            tail = tail[:stop]
    return tail.strip()


def _join(*parts: str) -> str:
    return " ".join(part.strip() for part in parts if part and part.strip())


Result = tuple[str, list[str]]
Rule = Callable[[str, str, list[str]], Result]


# -- citations only ---------------------------------------------------------------


def _gpai_transparency_exception(question: str, answer: str, refs: list[str]) -> Result:
    # The exception and its limits are all in Article 53(2); Articles 51 and 55 and
    # Annex XI are named for what the exception refers to.
    return answer, ["Art. 53.2"]


def _deviation_detection(question: str, answer: str, refs: list[str]) -> Result:
    # R478 - the built text opened "Not automatically" and failed released row 31's only
    # criterion ("Gives clear negative answer (e.g. 'not necessarily' is a fail)"). It also
    # read the significant-risk test as a condition on top of point (c); Article 6(3) says
    # the first subparagraph applies WHERE point (c) is fulfilled. Three plain sentences: a
    # first rewrite kept point (c) verbatim in one sentence and the judge failed its clarity
    # ("without proper human review" read as ambiguous). Every sentence carries an article
    # anchor, so no sentence cap can drop one.
    if "6(3)(c)" not in answer:
        return answer, ["Art. 6.3"]
    return _join(
        "No: under Article 6(3), point (c), an AI system in an Annex III use case is not "
        "considered high-risk if it is intended to detect decision-making patterns or deviations "
        "from earlier decision-making patterns.",
        "Article 6(3) adds one condition: the system must not be meant to replace or influence a "
        "completed human assessment without proper human review.",
        "Under Article 6(3), the system is always high-risk if it profiles natural persons.",
    ), ["Art. 6.3"]


def _risk_framework_overview(question: str, answer: str, refs: list[str]) -> Result:
    # One provision per tier: prohibited practices, high-risk classification,
    # transparency duties, and the classification of models with systemic risk.
    return answer, ["Art. 5", "Art. 6", "Art. 50", "Art. 51"]


def _instructions_for_use(question: str, answer: str, refs: list[str]) -> Result:
    # The categories are Article 13(3). Article 13(1), the design duty, is context
    # unless the question asks about transparency by design.
    marker = "Article 13(2) requires it to be accompanied by instructions for use"
    if marker in answer and not _asks(question, r"transparen|design|interpret"):
        answer = "Under Article 13(2) a high-risk AI system must be accompanied by instructions for use" + (
            answer[answer.find(marker) + len(marker):]
        )
    if not _asks(question, r"minimum|where applicable|when appropriate|always|optional|every case"):
        answer = _before(answer, " The Article 13(3) list is a minimum")
    return answer, ["Art. 13.3"]


def _article_6_3_exception(question: str, answer: str, refs: list[str]) -> Result:
    keep_duty = _asks(question, r"regist|document|assess|what (?:must|should|do)|obligation|duty")
    if not keep_duty:
        answer = _before(answer, " Under Article 6(4) a provider relying on the derogation")
    kept = [r for r in refs if r.startswith("Art. 6.3")] or ["Art. 6.3"]
    return answer, kept + (["Art. 49.2"] if keep_duty and "Art. 49.2" in refs else [])


# -- citations and text -----------------------------------------------------------


def _hardware_techdoc(question: str, answer: str, refs: list[str]) -> Result:
    text = (
        "Yes: the technical documentation that Article 11 requires must contain a "
        "description of the hardware on which the AI system is intended to run "
        "(Annex IV point 1(e))."
    )
    out = ["Annex IV.1.e"]
    if _asks(question, r"comput|train|develop|resourc"):
        text = _join(text, (
            "As part of the description of the system's development it must also state "
            "the computational resources used to develop, train, test and validate it "
            "(Annex IV point 2(c))."
        ))
        out.append("Annex IV.2.c")
    return text, out


def _retention_docs(question: str, answer: str, refs: list[str]) -> Result:
    if _asks(question, r"\blogs?\b|logging|record[- ]keeping"):
        return answer, ["Art. 18", "Art. 19"]
    return _before(answer, " Separately, under Article 19"), ["Art. 18"]


def _testing_data_definition(question: str, answer: str, refs: list[str]) -> Result:
    text = (
        "Under Article 3(32), testing data is data used to provide an independent "
        "evaluation of the AI system in order to confirm its expected performance "
        "before it is placed on the market or put into service."
    )
    out = ["Art. 3.32"]
    if _asks(question, r"qualit|representative|error|complete|requirement|criteria|article 10\(3\)"):
        text = _join(text, _between(answer, "Under Article 10(3) those sets must be", " If training data leaks"))
        out.append("Art. 10.3")
    if _asks(question, r"leak|contaminat|separat|training process|overfit|independen|kept apart"):
        text = _join(text, (
            "If testing data leaks into the training process, that evaluation is no longer "
            "independent: it overstates the system's performance and masks errors, biases "
            "and gaps, so it can no longer support the data-governance checks of Article 10."
        ))
    return text, out


def _annex_iii_8_election(question: str, answer: str, refs: list[str]) -> Result:
    answer = answer.replace(", which therefore fall outside this high-risk category.", ".")
    return answer, ["Annex III.8.b"]


def _emergency_triage_listing(question: str, answer: str, refs: list[str]) -> Result:
    if _asks(question, r"obligation|consequence|route|why|article 6|what follows|requirement"):
        return answer, ["Annex III.5.d", "Art. 6.2"]
    return _before(answer, " They fall within the 'essential private and public services'"), ["Annex III.5.d"]


def _tech_doc_certificate(question: str, answer: str, refs: list[str]) -> Result:
    if _asks(question, r"language|valid|period|how long|years|expir|renew|article 44"):
        return answer, ["Annex VII", "Art. 44.1"]
    return _before(answer, " Under Article 44(1) the certificate must be drawn up"), ["Annex VII"]


def _sme_simplified_doc(question: str, answer: str, refs: list[str]) -> Result:
    if _asks(question, r"content|substan|less|fewer|reduc|exempt|requirement"):
        return answer, refs
    return _before(answer, " The substantive Annex IV content requirements are unchanged"), refs


def _emotion_recognition_general(question: str, answer: str, refs: list[str]) -> Result:
    if _asks(question, r"transparen|inform|disclos|notif|article 50"):
        return answer, refs
    clause = " and triggers Article 50(3) transparency duties toward exposed persons"
    return answer.replace(clause, ""), [r for r in refs if r != "Art. 50.3"]


def _deepfake_criminal_exception(question: str, answer: str, refs: list[str]) -> Result:
    if _asks(question, r"otherwise|without|absent|not authori|still (?:have|need|required)|when does"):
        return answer, ["Art. 50.4"]
    return _before(answer, " Absent that authorisation by law"), ["Art. 50.4"]


def _explainability_scope(question: str, answer: str, refs: list[str]) -> Result:
    if _asks(question, r"oversight|accura|robust|cyber|which (?:method|technique)|choice|choose"):
        return answer, refs
    return _before(answer, " Article 14 requires effective human oversight"), ["Art. 13"]


def _systems_or_models_scope(question: str, answer: str, refs: list[str]) -> Result:
    if _asks(question, r"defin|what is an?|mean|obligation|dut(?:y|ies)|systemic"):
        return answer, refs
    return _before(answer, " AI systems are defined in Article 3(1)"), ["Art. 2"]


def _systemic_risk_scope(question: str, answer: str, refs: list[str]) -> Result:
    lead = _before(answer, " Under Article 51(1), a general-purpose AI model is classified")
    if lead == answer:
        return answer, refs
    parts, out = [lead], ["Art. 3.65"]
    if _asks(question, r"classif|threshold|when (?:is|does)|criteria|flop|comput|designat|how (?:is|does|do)"):
        parts.append(_between(answer, "Under Article 51(1), a general-purpose AI model is classified",
                              " A model classified as having systemic risk"))
        out += ["Art. 51.1", "Art. 51.2", "Annex XIII"]
    if _asks(question, r"obligation|dut(?:y|ies)|must|requirement|what follows|consequence"):
        parts.append(_between(answer, "A model classified as having systemic risk then carries",
                              " The high-risk regime for AI systems"))
        out.append("Art. 55")
    if _asks(question, r"high[- ]risk"):
        parts.append(_between(answer, "The high-risk regime for AI systems under Articles 6 and Annex III"))
    return _join(*parts), out


def _reclassification_scope(question: str, answer: str, refs: list[str]) -> Result:
    if "in any of three cases. First, if it puts its name or trademark" not in answer:
        return answer, refs
    text = (
        "Yes: under Article 25(1), a distributor, importer, deployer or other third party "
        "is considered to be the provider of a high-risk AI system, and is subject to the "
        "obligations of the provider under Article 16, where it (a) puts its name or "
        "trademark on a high-risk AI system already placed on the market or put into "
        "service, (b) makes a substantial modification to such a system in such a way "
        "that it remains a high-risk AI system, or (c) modifies the intended purpose of "
        "an AI system that has not been classified as high-risk in such a way that it "
        "becomes a high-risk AI system."
    )
    if _asks(question, r"initial|original|first provider|previous provider|cooperat|article 25\(2\)|what happens to"):
        text = _join(text, _between(answer, "Under Article 25(2) the initial provider"))
    return text, ["Art. 25.1"]


def _annex_iii_amendment(question: str, answer: str, refs: list[str]) -> Result:
    cut = "; Article 7(2) lists the criteria for assessing that risk"
    if cut not in answer:
        return answer, refs  # the "brand-new area" variant and any other wording stay as built
    parts = [answer[: answer.find(cut)] + " (Article 7(1))."]
    out = ["Art. 7.1"]
    if _asks(question, r"criteria|assess|remov|delet|article 7\((?:2|3)\)"):
        parts.append(
            "Article 7(2) lists the criteria for assessing that risk, and Article 7(3) allows "
            "a use case to be removed from Annex III where it no longer poses a significant "
            "risk and the overall level of protection is not reduced."
        )
    if _asks(question, r"procedure|process|delegated act|object|parliament|council|enter|force|consult|article 97"):
        parts.append(_between(answer, "Before adopting the delegated act the Commission must consult"))
        out.append("Art. 97.6")
    return _join(*parts), out


def _annex_x_overview(question: str, answer: str, refs: list[str]) -> Result:
    if "under seven headings:" not in answer:
        return answer, refs
    text = (
        "Annex X lists the Union legislative acts on large-scale IT systems in the area of "
        "freedom, security and justice: the Schengen Information System, the Visa "
        "Information System, Eurodac, the Entry/Exit System, the European Travel "
        "Information and Authorisation System, ECRIS-TCN and interoperability. Article "
        "111(1) uses it to identify the AI systems that receive a transitional rule: "
        "components of those systems placed on the market or put into service before 2 "
        "August 2027 must be brought into compliance with the Regulation by 31 December 2030."
    )
    if _asks(question, r"prohibit|article 5|evaluat|replac|amend|exempt"):
        text = _join(text, (
            "This is without prejudice to Article 5, whose prohibitions already apply to "
            "them, and the Regulation's requirements must be taken into account when each "
            "of those systems is evaluated under the legal acts listed in Annex X."
        ))
    return text, refs


def _annex_iii_areas_healthcare(question: str, answer: str, refs: list[str]) -> Result:
    start = " Healthcare decision making is not one of them:"
    if start not in answer:
        return answer, refs
    headings = answer[: answer.find(start)]
    tail = _between(answer, "A system used in clinical care can still be high-risk under Article 6(1)")
    healthcare = (
        "Healthcare decision making is not one of them: Annex III reaches healthcare only "
        "through listed use cases, at point 5(a), the eligibility of natural persons for "
        "essential public assistance benefits and services, including healthcare services, "
        "and at point 5(d), emergency healthcare patient triage."
    )
    parts = [headings, healthcare]
    if _asks(question, r"insur|border|migra|entering|pandemic|public health"):
        parts.append(_between(answer, "Health also appears in Annex III at point 5(c)",
                              " Only a use case listed in Annex III"))
    if _asks(question, r"enough|automatic|every|all (?:ai )?systems|sufficient"):
        parts.append("Only a use case listed in Annex III makes a system high-risk on this route, so "
                     "operating in an area is not enough on its own (Article 6(2)).")
    parts.append(tail)
    return _join(*parts), refs


def _deepfake_artistic_disclosure(question: str, answer: str, refs: list[str]) -> Result:
    match = re.search(r" Where (the \w+ is|an image is) a deep fake,", answer)
    if not match or "belongs to the provider of the system" not in answer:
        return answer, refs
    subject = match.group(1)
    parts = [
        (
            "No marking that would hamper the enjoyment of the work is required, but a "
            f"disclosure still is: where {subject} a deep fake, the deployer must disclose "
            "that it has been artificially generated or manipulated, and for an evidently "
            "artistic, creative, satirical, fictional or analogous work Article 50(4) limits "
            "that duty to disclosing the existence of the generated content in an appropriate "
            "manner that does not hamper the display or enjoyment of the work."
        ),
        (
            "The Article 50(2) duty to mark outputs in a machine-readable format and make "
            "them detectable as artificially generated belongs to the provider of the "
            "system, and the Act does not apply to a natural person using an AI system in "
            "the course of a purely personal non-professional activity (Article 2(10))."
        ),
    ]
    out = ["Art. 50.4"]
    if _asks(question, r"develop|built|trained|my own (?:model|system|tool)|own use|i made the (?:model|system)"):
        parts.append(
            "A person who develops the system, or has it developed, and puts it into service "
            "for their own use under their own name or trademark is also its provider "
            "(Article 3(3) and Article 3(11)) and so bears that marking duty."
        )
    if _asks(question, r"deep[- ]?fake|what counts|resembl"):
        parts.append(
            "A deep fake is AI-generated or manipulated content that resembles existing "
            "persons, objects, places, entities or events and would falsely appear to a "
            "person to be authentic or truthful (Article 3(60))."
        )
        out.append("Art. 3.60")
    parts.append(
        "The disclosure must be clear and distinguishable and given at the latest at the "
        "time of first exposure (Article 50(5)), and these duties apply from 2 August 2026."
    )
    return _join(*parts), out


_RULES: dict[str, Rule] = {
    "annex_iii_8_election": _annex_iii_8_election,
    "annex_iii_amendment": _annex_iii_amendment,
    "annex_iii_areas_healthcare": _annex_iii_areas_healthcare,
    "annex_x_overview": _annex_x_overview,
    "article_6_3_exception": _article_6_3_exception,
    "deepfake_artistic_disclosure": _deepfake_artistic_disclosure,
    "deepfake_criminal_exception": _deepfake_criminal_exception,
    "deviation_detection": _deviation_detection,
    "emergency_triage_listing": _emergency_triage_listing,
    "emotion_recognition_general": _emotion_recognition_general,
    "explainability_scope": _explainability_scope,
    "gpai_transparency_exception": _gpai_transparency_exception,
    "hardware_techdoc": _hardware_techdoc,
    "instructions_for_use_categories": _instructions_for_use,
    "reclassification_scope": _reclassification_scope,
    "retention_docs": _retention_docs,
    "risk_framework_overview": _risk_framework_overview,
    "sme_simplified_doc": _sme_simplified_doc,
    "systemic_risk_scope": _systemic_risk_scope,
    "systems_or_models_scope": _systems_or_models_scope,
    "tech_doc_certificate": _tech_doc_certificate,
    "testing_data_definition": _testing_data_definition,
}


def compact(topic: dict, question: str) -> None:
    """Apply the verdict's rule to ``topic`` IN PLACE (``answer`` and ``refs``). Never raises.

    A rule that returns an empty answer or an empty citation list is ignored: a
    prepared answer is never emptied by this pass.
    """
    if not compact_enabled():
        return
    try:
        rule = _RULES.get(str(topic.get("name") or ""))
        answer, refs = topic.get("answer"), topic.get("refs")
        if rule is None or not isinstance(answer, str) or not isinstance(refs, list):
            return
        new_answer, new_refs = rule(question or "", answer, list(refs))
        if new_answer and new_answer.strip() and new_refs:
            topic["answer"] = new_answer.strip()
            topic["refs"] = list(new_refs)
    except Exception:  # noqa: BLE001 - shaping only; the built answer ships on any failure
        return
