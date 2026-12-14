"""Build the updated reproduction notes for regenold (December 2026) from data.

    <bench-venv-python> -I build_report.py --benchmark <clone> --paper-html <arxiv html> [--skip-tests]

Part 1 reruns the 8 December builder (``../r475/build_followup.py``), which re-asserts all twelve
observations against the released repository, the paper and the Act, and reuses its cards. Parts 2
to 4 are new: seven observations found since, where our own reading of the benchmark was wrong, and
our current results. Every number is recomputed here and every quotation is checked as a verbatim
substring of its source; a fact that no longer holds stops the build. The document names no
internals (``INTERNALS``).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from math import comb
from pathlib import Path
from statistics import fmean, median

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DATE = "14 December 2026"
INTERNALS = ("REGENOLD_", "R423", "R467", "R473", "R474", "R475", "R476", "R477", "rg_0", "score_arm",
             "answer_need", "_engine_cache_key", "Stage-2", "wrapper", "TODO", "TBD", "citation_focus")
SAMPLE_ROWS = [3, 4, 7, 8, 9, 10, 11, 13, 14, 15, 21, 23, 25, 27, 30, 37, 38, 39, 40, 43, 52, 57, 66, 70,
               72, 73, 78, 82, 83, 86, 87, 88, 91, 92, 93, 95, 98, 99, 103, 105]


def fail(message: str) -> None:
    raise SystemExit(f"BUILD STOPPED: {message}")


def check(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def norm(text: str) -> str:
    return " ".join((text or "").replace("’", "'").replace("‘", "'").replace("“", '"')
                    .replace("”", '"').replace("–", "-").replace("−", "-").split())


def sign_test(wins: int, losses: int) -> float:
    n, k = wins + losses, min(wins, losses)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", type=Path, required=True)
    ap.add_argument("--paper-html", type=Path, required=True)
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--check-only", action="store_true", help="assert parts 1 to 3 and stop before the results")
    ap.add_argument("--after", default="fixed2.judged.json", help="the judged file of the shipped code")
    ap.add_argument("--out", type=Path, default=REPO / "docs" / "reports" / "Benchmark-Reproduction-Notes-2026-12-14.html")
    args = ap.parse_args()

    # ---- part 1: the twelve observations, re-asserted by the 8 December builder --------
    with tempfile.TemporaryDirectory() as tmp:
        prior_out = Path(tmp) / "notes.html"
        facts_path = REPO / "docs" / "measurements" / "r475" / "followup_facts.json"
        facts_before = facts_path.read_bytes()
        cmd = [sys.executable, "-I", str(REPO / "docs/measurements/r475/build_followup.py"), "--benchmark", str(args.benchmark),
               "--paper-html", str(args.paper_html), "--out", str(prior_out)] + (["--skip-tests"] if args.skip_tests else [])
        run = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "REGENOLD_SKIP_DOTENV": "1"})
        prior_facts = json.loads(facts_path.read_text(encoding="utf-8"))
        facts_path.write_bytes(facts_before)  # the 8 December record stays as it was
        check(run.returncode == 0, f"the 8 December builder stopped: {run.stdout[-400:]} {run.stderr[-400:]}")
        prior = prior_out.read_text(encoding="utf-8")
    style = re.search(r"<style>(.*?)</style>", prior, re.S).group(1)
    prior_rows = re.search(r'<table class="obs">.*?<tbody>(.*?)</tbody>', prior, re.S).group(1)
    prior_cards = prior[prior.index('<h2 class="sec-answers">'):prior.index("<h2>Limits of this note</h2>")]
    check(prior_rows.count("<tr>") == 12, "the 8 December table does not have 12 rows")
    tests_passed = prior_facts.get("released_tests_passed")

    sys.path.insert(0, str(args.benchmark / "src"))
    sys.path.insert(1, str(REPO))
    os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")
    import pandas as pd  # noqa: PLC0415
    import run_benchmark as rb  # noqa: PLC0415
    from ref_scoring import REFERENCE_RE, compute_ref_scores  # noqa: PLC0415
    from summarize_results import summarize  # noqa: PLC0415

    from app.data.provision_text import get_provision_text  # noqa: PLC0415

    source = (args.benchmark / "src" / "run_benchmark.py").read_text(encoding="utf-8")
    summarizer = (args.benchmark / "src" / "summarize_results.py").read_text(encoding="utf-8")
    readme = (args.benchmark / "README.md").read_text(encoding="utf-8")
    paper_raw = html.unescape(re.sub(r"<[^>]+>", " ", args.paper_html.read_text(encoding="utf-8")))
    paper = norm(paper_raw)
    df = pd.read_excel(rb.INPUT_PATH).fillna("")
    question = lambda i: str(df["Question"][i])  # noqa: E731
    answer = lambda i: str(df["Answer"][i])  # noqa: E731
    raw_criteria = lambda i: str(df["Correctness criteria"][i])  # noqa: E731
    criteria = lambda i: rb.extract_numbered_correctness_criteria(raw_criteria(i))  # noqa: E731
    refs = lambda i: [p.strip() for p in str(df["References (Article, Annex)"][i]).split(";") if p.strip()]  # noqa: E731
    score = lambda pred, key: compute_ref_scores(pred, [k.lower() for k in key])  # noqa: E731

    def in_paper(text: str) -> str:
        check(norm(text) in paper, f"not verbatim in the paper: {text!r}")
        return text

    def act(ref: str) -> str:
        return norm(get_provision_text(ref) or "")

    def in_act(ref: str, text: str) -> str:
        check(norm(text) in act(ref), f"not verbatim in {ref}: {text!r}")
        return text

    e = html.escape

    # ---- part 1b: corrections to observations 2, 7, 10 and 11 since 8 December --------
    import importlib.util  # noqa: PLC0415

    spec = importlib.util.spec_from_file_location("followup", REPO / "docs/measurements/r475/build_followup.py")
    followup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(followup)
    cells = [line[1:].strip() for line in followup.paper_text(args.paper_html).splitlines() if line.startswith("|")]
    start = next(i for i, c in enumerate(cells) if c == "Mode")
    body3 = cells[start + 10:start + 10 + 16 * 10]
    table3 = {}
    for k in range(16):
        mode_, system_, *values_ = body3[k * 10:(k + 1) * 10]
        table3[(mode_, system_)] = [float(re.match(r"[\d.]+", v).group(0)) for v in values_]
    from evals.official.score_arm import OFFICIAL  # noqa: PLC0415
    names3 = {"frontier_2026": "gpt-5.5 + web search", "baseline_2025": "search-integrated LLM"}
    strict_moves = {(mode_, key_): (OFFICIAL[mode_][key_]["ref_correctness_strict"], table3[(mode_.capitalize(), names3[key_])][4])
                    for mode_ in ("easy", "hard") for key_ in names3}
    ours_strict = {mode_: (OFFICIAL[mode_]["us"]["ref_correctness_strict"], table3[(mode_.capitalize(), "Antifragile AI")][4]) for mode_ in ("easy", "hard")}
    d = lambda pair: round(pair[1] - pair[0], 1)  # noqa: E731
    check(d(strict_moves[("easy", "frontier_2026")]) == 11.2 and d(strict_moves[("hard", "frontier_2026")]) == 8.2
          and d(strict_moves[("easy", "baseline_2025")]) == 1.6 and d(strict_moves[("hard", "baseline_2025")]) == 3.0
          and d(ours_strict["easy"]) == 2.5 and d(ours_strict["hard"]) == 1.5, f"strict moves changed: {strict_moves} {ours_strict}")
    gap_aug = round(OFFICIAL["easy"]["frontier_2026"]["ref_correctness_strict"] - OFFICIAL["easy"]["us"]["ref_correctness_strict"], 1)
    gap_t3 = round(table3[("Easy", "gpt-5.5 + web search")][4] - table3[("Easy", "Antifragile AI")][4], 1)
    check((gap_aug, gap_t3) == (10.2, 18.9), f"strict gap changed: {gap_aug} {gap_t3}")
    a504_exc = in_act("Article 50.4", "authorised by law to detect, prevent, investigate or prosecute criminal offence")
    a501_unless = in_act("Article 50.1", "unless those systems are available for the public to report a criminal offence")
    a821 = in_act("Article 82.1", "require the relevant operator to take all appropriate measures")
    a821b = in_act("Article 82.1", "without undue delay, within a period it may prescribe")
    a822 = in_act("Article 82.2", "within the timeline prescribed by the market surveillance authority")
    j476 = {x["row_index"]: x for x in json.loads((REPO / "docs/measurements/r476/default.new.judged.json").read_text(encoding="utf-8"))}
    o476_74 = {x["row_index"]: x for x in json.loads((REPO / "docs/measurements/r476/default.old.judged.json").read_text(encoding="utf-8"))}[74]
    check([c["passed"] for j in o476_74["judgements_correctness"] for c in j["criteria"]] == [True, True]
          and "must still be disclosed" in o476_74["candidate_answer"], "the 10 December old-arm row 74 answer changed")
    r74 = j476[74]
    check([c["passed"] for j in r74["judgements_correctness"] for c in j["criteria"]] == [True, True]
          and r74["candidate_answer"].startswith("No marking that would hamper the enjoyment of the work is required, but a disclosure still is"),
          "our current row 74 answer or its judgement changed")
    corrections = [
        (2, "Its heading said the reference answer follows Article 50(5); it follows Article 50(1), with one passage from 50(5). It also said a word-overlap screen singled out the row; the screen flagged three rows and reading them left this one."),
        (7, "Its row 74 evidence rested on our November answer, which failed the criterion for a fault of its own; our current answer passes. Article 82 is now quoted with the corrective-action duty it does impose."),
        (10, "It said the two baselines' reference scores moved in the same way as ours; their strict reference correctness moved by different amounts."),
        (11, "The description of Article 5(1)(d) now includes its personality-traits limb."),
    ]
    old_new = [
        ("Row 14 expects Article 50.4 where its reference answer follows Article 50(5)",
         "Row 14 expects Article 50.4; its reference answer and criteria follow Article 50(1), with one passage from Article 50(5)", 2),
        ("A word-overlap screen of the 88 first-sublevel keys against their reference answers singles out this row. It is a screen, not a review of every key.",
         f"Article 50(4) also has a law-enforcement exception (&quot;{e(a504_exc)}&quot;), but for deep fakes and published text; the exception in the reference answer and in the second criterion is Article 50(1)&#x27;s, the only one with the proviso &quot;{e(a501_unless)}&quot;. A word-overlap screen of the 88 first-sublevel expected references against their reference answers flagged three rows; on reading, only this one is a mismatch.", 1),
        ("Replace Article 50.4 with Article 50.5 in the key, or drop Article 50.4.",
         "Drop Article 50.4 (Article 50.1 covers both criteria); Article 50.5 could be accepted without counting as an extra.", 1),
        ("On two further rows an answer that states a condition found in the Act is marked down.",
         "On two further rows a criterion leaves out a condition the Act sets; on row 78 an answer that states it is marked down.", 1),
        ("Rows 74 and 78 can mark down an answer that states a condition found in the Act.",
         "Row 78 can mark down an answer that states a condition found in the Act; row 74&#x27;s criterion may need the deep-fake condition.", 1),
        ("An answer that makes the remaining duty conditional on it can be judged ambiguous: ours was, in six of six judgements by the stand-in judge, on an answer that also raised who counts as a deployer.",
         "We have no clean judged evidence for this row: our November answer failed the criterion in six of six judgements, but it never stated plainly that a disclosure is still required, and the judge cited that together with the deep-fake condition; two later answers that state the condition and say a disclosure is still required passed both criteria (10 December).", 1),
        ('"nevertheless presents a risk".',
         f"&quot;nevertheless presents a risk&quot;; for such a system the authority shall &quot;{e(a821)}&quot; so that the system no longer presents the risk &quot;{e(a821b)}&quot; (Article 82(1)), and corrective action follows &quot;{e(a822)}&quot; (Article 82(2)): a deadline the authority sets, not the &quot;immediately&quot; of Article 20(1).", 1),
        ("The two baselines shown in our report moved in the same way: their other five metrics are identical and loose reference correctness is about three points higher in Table 3.",
         f"In both baselines shown in our report the other five metrics are identical and loose reference correctness is about three points higher in Table 3. Strict reference correctness rose by {d(strict_moves[('easy', 'frontier_2026')])} (easy) and {d(strict_moves[('hard', 'frontier_2026')])} (hard) points for gpt-5.5 + web search and by {d(strict_moves[('easy', 'baseline_2025')])} and {d(strict_moves[('hard', 'baseline_2025')])} for the search-integrated LLM, against {d(ours_strict['easy'])} and {d(ours_strict['hard'])} for us.", 1),
        ("expected references are bare heads;", "expected references are whole Articles or Annexes;", 1),
        ("(predicting a person's risk of offending solely from profiling)",
         "(risk assessments predicting a person&#x27;s offending based solely on profiling or on personality traits)", 1),
    ]
    for old, new, count in old_new:
        found = (prior_rows + prior_cards).count(old)
        check(found == count or (count == 2 and found == 2), f"correction target found {found} times: {old[:60]}")
        prior_rows, prior_cards = prior_rows.replace(old, new), prior_cards.replace(old, new)

    # ---- part 2: seven new observations ------------------------------------------------
    # 13. Row 68 keys distributor duties to Article 23 (importers).
    check(refs(68) == ["Article 23"] and refs(81) == ["Article 24.3"] and refs(61) == ["Article 24.2", "Article 24.4"],
          "rows 68 / 81 / 61 keys changed")
    a68 = "Under Article 23, importers and distributors of high-risk AI systems have obligations to act as gatekeepers"
    check(answer(68).startswith(a68), "row 68 reference answer changed")
    article23 = " ".join(act(f"Article 23.{p}") for p in range(1, 8))
    check("distributor" not in article23.lower(), "Article 23 now mentions distributors")
    a243 = in_act("Article 24.3", "Distributors shall ensure that, while a high-risk AI system is under their responsibility, storage or transport conditions, where applicable, do not jeopardise the compliance of the system")
    s68_only24, s68_both = score(["Article 24.3"], refs(68)), score(["Article 24.3", "Article 23.4"], refs(68))
    check(s68_only24["loose_found_pct"] == 0 and s68_both["strict_found_pct"] == 1 and s68_both["strict_extra_pct"] == 1,
          "row 68 scoring changed")

    # 14. Row 107 accepts Article 71.1 for the registration duty, not Article 49.1.
    check(refs(107) == ["Article 43.3", "Article 71.1"] and refs(76) == ["Article 49.2"], "rows 107 / 76 keys changed")
    in_act("Article 49.1", "Before placing on the market or putting into service a high-risk AI system listed in Annex III")
    a491b = in_act("Article 49.1", "a high-risk AI system listed in Annex III")
    s107 = score(["Article 43.3", "Article 49.1"], refs(107))
    check((s107["strict_found_pct"], s107["loose_found_pct"], round(100 / (1 + s107["strict_extra_pct"]), 1)) == (0.5, 0.5, 66.7),
          "row 107 scoring changed")
    in_paper("15/16")

    # 15. Row 44's reference answer misstates Article 79(1).
    a44 = '"serious incident" within the meaning of Article 79(1)'
    check(norm(a44) in norm(answer(44)) and refs(44) == ["Article 26.5"], "row 44 reference answer or key changed")
    check("serious incident" not in act("Article 79.1").lower(), "Article 79(1) now mentions serious incidents")
    in_act("Article 26.5", "presenting a risk within the meaning of Article 79(1)")
    a265b = in_act("Article 26.5", "immediately inform first the provider, and then the importer or distributor and the relevant market surveillance authorities")
    a349 = in_act("Article 3.49", "serious incident")

    # 16. Rows 106 and 109: truncated or garbled reference answers.
    check(norm(answer(106)).endswith("Therefore, as the system assess the appropriate level of education"), "row 106 answer changed")
    check(re.search(r"does not apply to\s*\n\s*\n\s*including", answer(109)) is not None, "row 109 answer changed")
    check(re.findall(r"(?:^|\s)\((\d+)\)", raw_criteria(109)) == ["1", "3", "4", "5"], "row 109 criteria numbering changed")
    c109_5 = "FRIA does not apply to Annex III p.2 uses"
    check(criteria(109)[-1] == c109_5, "row 109 last criterion changed")
    a271 = in_act("Article 27.1", "high-risk AI systems intended to be used in the area listed in point 2 of Annex III")

    # 17. Paper, §5: the sentence before Table 7 and its sixth row.
    p5 = in_paper("systems often cited the correct top-level Article but omitted the relevant sublevel, as in the fifth through tenth rows")
    in_paper("Article 3.32")
    s_row6 = score(["Article 9.6", "Article 9.8", "Article 10.1", "Article 10.2", "Article 10.3"], ["Article 3.32"])
    check(s_row6["loose_found_pct"] == 0 and refs(10) == ["Article 3.32"], "Table 7 sixth-row example scoring changed")

    # 18. Exempted judge models: temperature silently dropped, run record says it was applied.
    exempt = 'temperature if model not in ["openai/gpt-5-search-api", "openai/gpt-5.5"] else None'
    check(norm(source).count(exempt) == 2 and '"judge_temperature": args.judge_temperature' in source, "temperature exemption changed")
    check(rb.JUDGE_MODEL == "openai/gpt-5.4", "the default judge changed")

    # 19. A method's first-call cost lands on a scored row in easy mode, on the unscored call in hard mode.
    rb.llm_call_structured = lambda model, system, messages, response_model, temperature=0.0, tools=None: (
        rb.JudgeToneResponse(consideration="x", appropriateness_passed=True, clarity_passed=True)
        if response_model is rb.JudgeToneResponse else
        rb.JudgeCorrectnessResponse(criteria=[rb.CriterionJudgeResult(criterion="c", consideration="x", passed=True)]))

    def cold_method():
        state = {"calls": 0}

        def method(history):
            state["calls"] += 1
            if state["calls"] == 1:
                time.sleep(0.4)
            return rb.AnswerResponse(answer="An answer.", references=["Article 6.1"])
        return method

    def latency(hard: bool) -> float:
        out = rb.evaluate_row(answering_llm_call=cold_method(), regulation="r", question="q", ground_truth_answer="ref",
                              correctness_criteria="(1) A", references="Article 6.1",
                              simulate_history=hard, simulate_pushback=hard)
        return out["latency_seconds"]

    easy_cold, hard_cold = latency(False), latency(True)
    check(easy_cold >= 0.35 and hard_cold < 0.1, f"cold-start timing changed: easy {easy_cold}, hard {hard_cold}")

    s107_as_49 = score(["Article 43.3", "Article 49.1"], ["Article 43.3", "Article 49.1"])
    s107_third = [score(x, ["Article 43.3", "Article 71.1", "Article 49.1"]) for x in (["Article 43.3", "Article 49.1"], ["Article 43.3", "Article 71.1"])]
    check(all(round(100 * t["strict_found_pct"], 1) == 66.7 and t["strict_extra_pct"] == 0 for t in s107_third), "row 107 third-reference scoring changed")
    check(s107_as_49["strict_found_pct"] == 1 and s107_as_49["strict_extra_pct"] == 0, "row 107 alternative scoring changed")
    a711 = in_act("Article 71.1", "high-risk AI systems referred to in Article 6(2)")
    check(norm(answer(107)) == "No extra conformity assessment is needed. Also, the EU database solely concerns Annex III use cases.",
          "row 107 reference answer changed")
    check("Machinery Regulation, listed in Annex I" in question(107), "row 107 question changed")
    a242 = in_act("Article 24.2", "it shall not make the high-risk AI system available on the market until the system has been brought into conformity")
    check(criteria(68)[2] == "Same applies if importer", "row 68 last criterion changed")
    a265_trigger = in_act("Article 26.5", "reason to consider that the use of the high-risk AI system in accordance with the instructions may result in that AI system presenting a risk within the meaning of Article 79(1)")
    tail106_start = norm(answer(106)).rfind("at all levels.")
    check(tail106_start > 0, "row 106 tail changed")
    tail106 = norm(answer(106))[tail106_start:]
    w106, w109 = len(answer(106).split()), len(answer(109).split())
    bound16 = (100 * 10 / (w106 + 10) + 100 * 5 / (w109 + 5)) / 110
    check((w106, w109) == (67, 101) and round(bound16, 2) == 0.16, f"row 106 / 109 bound changed: {w106} {w109} {bound16:.3f}")
    new_obs = [
        (13, "Row 68 expects Article 23 for a distributor's duties, which are in Article 24", "An answer citing Article 24.3 alone scores 0 on both reference correctness metrics; citing both articles costs half the row's reference conciseness.", "Expect both articles (for example 'Article 24; Article 23') and correct the reference answer's attribution."),
        (14, "Row 107 expects Article 71.1 for the registration question but not Article 49.1, which states the same limit", "An answer citing Article 43.3 and Article 49.1 scores 50 on both reference correctness metrics. Table 7 lists this row second (15 of 16 configurations miss at least one expected reference) and prints such an answer as its example.", "Accept Article 49.1 as an alternative; the released scorer cannot accept alternatives, so this needs a change to the scorer or the expected references."),
        (15, 'Row 44\'s reference answer reads a "serious incident" within the meaning of Article 79(1) into Article 26(5)', "The reference answer misstates the Act; scores can move only through its word count.", "Correct the reference answer."),
        (16, "Two reference answers are cut off or garbled", "Row 106 stops mid-sentence; row 109 has a missing object and never states its own last criterion. Only answer conciseness can move, by a few tenths of a point at most.", "Repair both reference answers."),
        (17, "The text before Table 7 attributes its sixth row to a missing sublevel", "The printed example cites no Article 3 at all, an omitted reference.", "Correct the sentence."),
        (18, "If either of two exempted model names is used as the judge, the temperature is not sent but the run record stores the requested value", "For these two models the provider's default applies while the record states another temperature. The default judge is unaffected.", "Record the temperature actually sent."),
        (19, "A method's first-call start-up cost is timed in easy mode and discarded in hard mode", "Easy-mode speed charges lazy initialisation to the first row of each process; in hard mode it falls in the first call, whose time is discarded.", "Make one untimed warm-up call before the first row in every mode."),
    ]
    score_kind, slight_kind, edit_kind = ("warn", "bears on scores"), ("warn", "bears on scores (slightly)"), ("ok", "editorial")
    new_kinds = [score_kind, score_kind, slight_kind, slight_kind, edit_kind, ("ok", "reproducibility"), slight_kind]
    rows_html = prior_rows + "".join(
        f'<tr><td class="num">{n}</td><td>{e(t)}</td><td>{e(effect)}</td><td>{e(fix)}</td></tr>' for n, t, effect, fix in new_obs)

    def panel(kind: str, head: str, body: str) -> str:
        return f'<div class="panel {kind}"><div class="hd">{e(head)}</div><div class="answer">{body}</div></div>'

    def card(number: int, title: str, pill: tuple[str, str], body: str, reproduce: str) -> str:
        return (f'<div class="case"><div class="case-head"><h3>{number}. {e(title)}</h3>'
                f'<span class="pill {pill[0]}">{e(pill[1])}</span></div>{body}'
                f'<p class="note"><strong>Reproduce:</strong> {reproduce}</p></div>')

    new_cards = (
        card(13, new_obs[0][1], new_kinds[0], f"""
<p class="q">{e(question(68))}</p>
<div class="cols">
{panel("src", "Row 68, reference answer (expected: Article 23)", e(answer(68)[:300]) + " ...")}
{panel("after", "Article 24(2) and 24(3)", e(a242) + " ... " + e(a243) + " ...")}
</div>
<p>Article 23 is headed "Obligations of importers" and covers the question's last part ("What if am I am importer instead?"), but it does not mention distributors. Their duties, which the first two criteria describe, are in Article 24; the workbook expects Article 24 for them on two other rows, row 81 (<code>Article 24.3</code>) and row 61 (<code>Article 24.2; Article 24.4</code>). Under the released scorer an answer that cites Article 24.3 alone scores 0 on loose and strict reference correctness for row 68; one that cites Article 24.3 and Article 23.4 is fully correct and scores 50 on reference conciseness, because Article 24.3 counts as an extra.</p>""",
             "call <code>compute_ref_scores</code> with the lists above against row 68's expected references.")
        + card(14, new_obs[1][1], new_kinds[1], f"""
<p>Row 107 concerns an industrial robot covered by the Machinery Regulation, an Annex I product, and asks among other things whether it must be registered in the EU database. Its expected references are <code>Article 43.3; Article 71.1</code>; the reference answer says no: "{e(norm(answer(107)))}" Article 71(1) supports that answer (the database contains information on "{e(a711)}"), and so does Article 49(1), which sets the registration duty and limits it to "{e(a491b)}" (point 2 excepted). An answer citing <code>Article 43.3; Article 49.1</code>, as Table 7's example does, scores {100 * s107['strict_found_pct']:.0f} on both reference correctness metrics and {100 / (1 + s107['strict_extra_pct']):.1f} on reference conciseness; it would score 100 on each if the expected references were <code>Article 43.3; Article 49.1</code>. Adding Article 49.1 as a third expected reference would instead give 66.7 on both reference correctness metrics to an answer citing Article 43.3 with either article.</p>""",
               "score <code>['Article 43.3', 'Article 49.1']</code> against row 107's expected references.")
        + card(15, new_obs[2][1], new_kinds[2], f"""
<p>Row 44 asks what a deployer must do when the use of a high-risk system may present a risk. Its reference answer says the deployer must assess whether the risk qualifies as a {e(a44)}. Article 79(1) does not mention serious incidents; "{e(a349)}" is defined in Article 3(49). Article 26(5) requires informing and suspension where the deployer has "{e(a265_trigger)}", and attaches a separate duty to "{e(a265b)}" when a serious incident is identified. The judge never sees the reference answer, and only its word count enters a score (answer conciseness), so correcting it changes scores only through its length; the first criterion also accepts "serious" as one of three thresholds.</p>""",
               "compare row 44's reference answer with Articles 26(5), 79(1) and 3(49).")
        + card(16, new_obs[3][1], new_kinds[3], f"""
<ul class="steps">
<li>Row 106's reference answer ends mid-sentence: "... {e(tail106)}".</li>
<li>Row 109's reads "... it does not apply to" followed by a blank line and "including the rule for private entities ...", so it never states its last criterion, "{e(c109_5)}", which Article 27(1) supports ("{e(a271)}"). Its criteria are also numbered (1), (3), (4), (5), as in Table 1; the runner renumbers them.</li>
</ul>
<p>The judge never sees the reference answer; only answer conciseness can move, through the reference's word count. Completions of 10 words (row 106) and 5 words (row 109) would move the 110-row mean by at most {bound16:.2f} points. This extends observation 6.</p>""",
               "read the <code>Answer</code> column of rows 106 and 109.")
        + card(17, new_obs[4][1], new_kinds[4], f"""
<p>Section 5 says "{e(p5)}". Five of those six rows fit. The exception is Table 7's sixth row, the "testing data" question, which expects <code>Article 3.32</code>; its printed example cites Articles 9 and 10 and no Article 3 at all, so it scores 0 on loose reference correctness: an omitted reference, the pattern the text gives for the first and second rows.</p>""",
               "score Table 7's sixth printed example against <code>Article 3.32</code>.")
        + card(18, new_obs[5][1], new_kinds[5], """
<p>The runner replaces the temperature with no value for the model names <code>openai/gpt-5-search-api</code> and <code>openai/gpt-5.5</code> on every call, judge calls included, so the provider's default applies if either is used as the judge. The run record still stores the requested <code>judge_temperature</code>, and the check that repeated judgements need a temperature above 0 still passes. The default judge (<code>openai/gpt-5.4</code>, the paper's) sends the value and is unaffected. This qualifies observation 12's statement that the run record stores the judge settings.</p>""",
               "set <code>JUDGE_MODEL=openai/gpt-5.5</code>, replace the HTTP client's send method with a stub that records each request body, and call <code>llm_call_structured</code>: the recorded request has no temperature field (with <code>openai/gpt-5.4</code> it has one).")
        + card(19, new_obs[6][1], new_kinds[6], f"""
<p>The runner times the first call of each row in easy mode; in hard mode it times the call after the pushback and discards the first call's time, as the README says ("The initial response and judging time are excluded from that latency"). A method that initialises lazily on its first call therefore pays for it on the first scored row of every process in easy mode, and not at all in hard mode. With a method that sleeps 0.4 s on its first call, <code>evaluate_row</code> records {easy_cold:.2f} s in easy mode and {hard_cold:.2f} s in hard mode. The released RAG baseline builds or loads its index on its first call. A cold start can cost the first row up to 100 speed points, at most 0.91 points on the 110-row mean, but it makes easy and hard speed not strictly comparable.</p>""",
               "call <code>evaluate_row</code> with a method that sleeps on its first call, in both modes.")
    )
    check("The initial response and judging time are excluded from that latency" in readme, "README timing sentence changed")

    # ---- part 3: where our reading of the benchmark was wrong --------------------------
    check("len(answer_response.answer.split()) / len(ground_truth_answer.split())" in norm(source).replace(" (", "("), "answer conciseness formula changed")
    check('ratios("answer_conciseness_score", lambda x: 100 / max(1, x))' in summarizer, "conciseness summary changed")
    check('ratios("strict_extra_pct", lambda x: 100 / (1 + x))' in summarizer, "reference conciseness summary changed")
    wrong_cite = score(["Article 6"], ["Article 5"])
    check(round(100 / (1 + wrong_cite["strict_extra_pct"])) == 50, "wrong-citation conciseness changed")
    all_refs = [r for i in range(110) for r in refs(i)]
    depth = [r.split(" ", 1)[1].count(".") for r in all_refs]
    check((depth.count(0), depth.count(1), sum(d > 1 for d in depth)) == (40, 88, 0), f"key depth changed: {depth.count(0)}, {depth.count(1)}")
    check(score(["Annex IV.1.e"], ["Annex IV.1"]) == score(["Annex IV.1"], ["Annex IV.1"]), "deeper citations now score differently")
    gold = [json.loads(line) for line in (REPO / "docs/measurements/r388/official_gold_n110.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    check(len(gold) == 110, "reconstructed key does not have 110 rows")
    by_q = {norm(question(i))[:60]: i for i in range(110)}
    same_sets = sum(1 for g in gold if (i := by_q.get(norm(g["question"])[:60])) is not None
                    and sorted(x.lower() for x in g["expected_refs"]) == sorted(x.lower() for x in refs(i)))
    gold_words = fmean(len(g["reference_answer"].split()) for g in gold)
    released_words = fmean(len(answer(i).split()) for i in range(110))
    gold_criteria = sum(len(g["criteria"]) for g in gold)
    check(gold_criteria == 376 and round(gold_words, 1) == 98.5 and round(released_words, 1) == 63.6, f"key comparison changed: {gold_criteria} {gold_words:.1f} {released_words:.1f}")
    from evals.regenold import hard_preamble as hp  # noqa: PLC0415
    ours = hp.preamble_messages("fixed")
    released_history = json.loads((args.benchmark / "data/ai_act/9-steps-convo-nojson.json").read_text(encoding="utf-8"))["messages"]
    shared = len({m["content"] for m in ours} & {m["content"] for m in released_history})
    check(len(ours) == len(released_history) == 18 and shared == 0, f"dialogue overlap changed: {shared}")
    july = json.loads((REPO / "evals/regenold/_official_batch_20260707.json").read_text(encoding="utf-8"))
    j_ac, j_rc = [], []
    for item in july:
        i = int(item["id"].split("_")[1]) - 1
        check(norm(item["question"])[:30] == norm(question(i))[:30] or item["id"] == "rg_089", f"July row {item['id']} does not map")
        words = len((item["jul07_answer"] or "").split())
        j_ac.append(100 / max(1, words / len(answer(i).split())))
        if refs(i):
            s = score(item["jul07_refs"] or [], refs(i))
            j_rc.append(100 / (1 + s["strict_extra_pct"]))
    july_ac, july_rc = fmean(j_ac), fmean(j_rc)
    check((round(july_ac, 1), round(july_rc, 1)) == (54.4, 48.2), f"July rescoring changed: {july_ac:.1f} {july_rc:.1f}")
    judge_user = source[source.index("# Question"):source.index("# Question") + 400]
    check("# Candidate answer" in judge_user and "# Correctness criteria" in judge_user, "the judge message changed")
    moved = prior_facts["moved_reference_axes"]

    refkey = [json.loads(line) for line in (REPO / "docs/measurements/r388/official_refkey_n110.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]

    def first_level(refs_):
        out_ = set()
        for r_ in refs_:
            m_ = REFERENCE_RE.match(r_.lower())
            sub_ = (m_.group("sub") or "").split(".")[0] if m_ and m_.group("sub") else ""
            out_.add(f"{m_.group(1)} {m_.group(2)}{'.' + sub_ if sub_ else ''}" if m_ else r_.lower())
        return out_

    scored_same = scored_same_l1 = 0
    for g in refkey:
        i_ = by_q.get(norm(g["question"])[:60])
        if i_ is None:
            continue
        ours_ = [] if g.get("unstable") else g["expected"]
        scored_same += sorted(x.lower() for x in ours_) == sorted(x.lower() for x in refs(i_))
        scored_same_l1 += first_level(ours_) == first_level(refs(i_))
    gold_deep = sum(1 for g in gold for r_ in g["expected_refs"] if r_.split(" ", 1)[1].count(".") > 1)
    scored_deep = sum(1 for g in refkey if not g.get("unstable") for r_ in g["expected"] if r_.split(" ", 1)[1].count(".") > 1)
    check((gold_deep, scored_deep) == (22, 18), f"reconstructed depth changed: {gold_deep} {scored_deep}")
    check((scored_same, scored_same_l1) == (52, 59), f"scored-key overlap changed: {scored_same} {scored_same_l1}")
    written = sum(len(re.findall(r"(?:^|\s)\((\d+)\)", raw_criteria(i_))) for i_ in range(110))
    parsed = sum(len(criteria(i_)) for i_ in range(110))
    check((written, parsed) == (287, 288), "criteria counts changed")
    one_ref = sum(1 for i_ in range(110) if len(set(r_.lower() for r_ in refs(i_))) == 1)
    two_ref = score(["Article 6", "Article 9"], ["Article 5", "Article 9"])
    check(one_ref == 75 and round(100 / (1 + two_ref["strict_extra_pct"]), 1) == 66.7, f"one-reference rows changed: {one_ref}")
    check(hp.DEFAULT_MODE == "fixed", "our harness default changed")

    misreadings = [
        ("Answer conciseness",
         "After the August report we read it as a judgement of unasked content, although the report defined it as verbosity relative to the reference answers; we then measured it as a character ratio against our own reconstructed reference answers.",
         "A word ratio against the workbook's reference answer: 100 / max(1, answer words / reference words).",
         "From late August we tried to shorten answers by leaving out unasked content. From 20 September our answer prompt stated a length target of about 120 words on every question group, calibrated on reconstructed reference answers about 1.5 times longer than the released ones (released median: 52.5 words)."),
        ("Reference conciseness",
         "Fitted from five examples printed in the August report's appendix as expected count over provided count, so that which provisions are cited would not matter.",
         "Extras counted after truncation to the first sublevel, scored 100 / (1 + extras / expected); a wrong citation is an extra, a less specific parent of an expected sub-point is not.",
         f"On a row with one expected reference ({one_ref} of the 98 rows with expected references), a wrong citation in place of the right one scores {100 / (1 + wrong_cite['strict_extra_pct']):.0f} under the released formula ({100 / (1 + two_ref['strict_extra_pct']):.1f} with two expected references) and 100 under ours."),
        ("Depth of the key",
         f"Our reconstructed key had {gold_deep} expected references below the first sublevel ({scored_deep} in the version we scored with), for example Annex IV.1.e, so we expected completing citations to that depth to gain strict credit. Our estimate from the examples printed in the August report's appendix, that about 71 % of expected references carry a sub-point, was close.",
         f"{depth.count(1)} of the {len(all_refs)} expected references are at the first sublevel ({100 * depth.count(1) / len(all_refs):.0f} %) and {depth.count(0)} are whole Articles or Annexes; none is deeper, and predictions are truncated to the first sublevel.",
         "One change we reported to you as a strict-reference gain (completing a citation such as Annex IV.1 to Annex IV.1.e) was measured against expected references the released key does not have; under the released scorer it cannot move strict reference correctness. A second (appending sub-points the answer names) moves it only where it adds a first-sublevel citation that is expected."),
        ("The answer key",
         "We scored with expected references, criteria and reference answers we reconstructed.",
         f"The expected references we scored with equal the released ones on {scored_same} of 110 rows ({scored_same_l1} once both are truncated to the first sublevel, as the released scorer does). The reconstruction had {gold_criteria} criteria against {written} ({parsed} as the runner parses them; observation 1), and reference answers of {gold_words:.1f} words on average against {released_words:.1f}.",
         "None of the figures we computed with this reconstruction from September to November is a benchmark figure, and our length targets were set on its longer reference answers."),
        ("Hard mode",
         "We wrote our own nine-exchange history from the description of its purpose (and before that used a rolling history of earlier questions).",
         f"The released history is 18 short messages; ours shares {shared} of its 18 messages with it. The pushback text, which we had recovered from the requests the evaluation sent us, matches.",
         "Every hard-mode measurement we made before the release used a history the scored run never had. Our harness still defaults to that history; the released one has been an option since 4 November."),
        ("Speed in hard mode",
         "We timed the first answer and the answer after the pushback together.",
         "Only the call after the pushback is timed; the README says the initial response is excluded.",
         "Our hard-mode speed figures before 11 September understated the axis, by at most 9 to 14 points on most runs and by more on one run whose timing also included a pause in our own harness. We corrected this from the August report's definition (\"mean per-response score\"); the release confirms it."),
        ("The July preview against the August report",
         "We split the fall in our answer conciseness between July and August into a change of metric and about 9 points of real verbosity.",
         f"Re-scored with the released code and expected references, our July answers (easy mode) give {july_ac:.1f} on answer conciseness (the preview printed 96.0) and {july_rc:.1f} on reference conciseness (79.3).",
         f"In easy mode our real verbosity change between the two runs was about 2.5 points ({july_ac:.1f} against 51.9); the rest was the metric."),
        ("The August report against Table 3",
         "We planned on the reference scores of the individual report of 25 August.",
         f"Table 3 differs on the three reference metrics for every system in our individual report (ours and the two web-search baselines; ours, easy: {moved['easy'][0][0]} to {moved['easy'][0][1]}, {moved['easy'][1][0]} to {moved['easy'][1][1]}, {moved['easy'][2][0]} to {moved['easy'][2][1]}); see observation 10.",
         f"In easy mode our gap to gpt-5.5 + web search on strict reference correctness is {gap_t3} points in Table 3, against the {gap_aug} we planned on, mainly because the baseline's figure is higher."),
        ("What the judge sees",
         "Our criteria-based judge was given the question, our reconstructed criteria, the answer and the text of the expected provisions, with stricter instructions than the released prompt.",
         "The released correctness judge sees the question, the candidate answer and the criteria, nothing else.",
         "Our judged numbers were not directly comparable with the benchmark's, even where the expected references were right."),
    ]

    if args.check_only:
        print(f"parts 1-3 hold: same key sets {same_sets}, July {july_ac:.1f}/{july_rc:.1f}, shared dialogue messages {shared}, "
              f"cold start easy {easy_cold:.2f} s / hard {hard_cold:.2f} s")
        return

    # ---- part 4: our results now ----------------------------------------------------------
    def load(name: str) -> list[dict]:
        path = HERE / name
        check(path.exists(), f"missing run file {name}")
        data = json.loads(path.read_text(encoding="utf-8"))
        check(sorted(x["row_index"] for x in data) == SAMPLE_ROWS, f"{name} does not hold the 40 sampled rows")
        check({x["run_config"]["judge_model"] for x in data} == {"wrapper/claude-sonnet-5-5"}, f"{name} judge is not uniform")
        return data

    before, after = load("current.judged.json"), load(args.after)
    s_before, s_after = summarize(before), summarize(after)

    def failures(data):
        out = []
        for x in data:
            crit = [c for j in x["judgements_correctness"] for c in j["criteria"]]
            tone = [t for t in x.get("judgements_tone") or [] if not (t["appropriateness_passed"] and t["clarity_passed"])]
            if any(not c["passed"] for c in crit) or tone or not x["candidate_answer"].strip():
                out.append(x["row_index"])
        return out

    fail_before, fail_after = failures(before), failures(after)
    by_b, by_a = {x["row_index"]: x for x in before}, {x["row_index"]: x for x in after}

    def outcome(x, name):
        if name == "conciseness":
            return 100 / max(1.0, x["answer_conciseness_score"])
        if name == "ref_conciseness":
            return None if x.get("strict_extra_pct") is None else 100 / (1 + x["strict_extra_pct"])
        if name == "criteria":
            crit = [c["passed"] for j in x["judgements_correctness"] for c in j["criteria"]]
            return 100 * fmean(crit) if crit else None
        if name == "words":
            return float(len(x["candidate_answer"].split()))
        if name == "refs":
            return float(len(x["candidate_references"]))
        raise KeyError(name)

    paired = {}
    for name, higher in (("criteria", True), ("conciseness", True), ("ref_conciseness", True), ("words", False), ("refs", False)):
        pairs = [(outcome(by_b[r], name), outcome(by_a[r], name)) for r in SAMPLE_ROWS]
        pairs = [(b, a) for b, a in pairs if b is not None and a is not None]
        sign = 1 if higher else -1
        better = sum(1 for b, a in pairs if sign * (a - b) > 1e-9)
        worse = sum(1 for b, a in pairs if sign * (a - b) < -1e-9)
        paired[name] = {"n": len(pairs), "before": fmean(b for b, _ in pairs), "after": fmean(a for _, a in pairs),
                        "better": better, "worse": worse, "p": sign_test(better, worse)}
    lat_b, lat_a = median(x["latency_seconds"] for x in before), median(x["latency_seconds"] for x in after)
    prepared = {int(k): v for k, v in json.loads((HERE / "prepared_rows.json").read_text()).items()}
    n_prepared = sum(prepared[r] for r in SAMPLE_ROWS)
    replay = json.loads((HERE / "citation_focus_replay.json").read_text(encoding="utf-8"))
    rc_axis = replay["axes"]["conciseness"]
    check(replay["axes"]["loose"]["worse"] == 0 and replay["axes"]["strict"]["worse"] == 0, "the citation replay now loses references")
    ab476 = json.loads((REPO / "docs/measurements/r476/ab_result.default.json").read_text(encoding="utf-8"))
    o476 = ab476["outcomes"]
    from summarize_results import overall_score  # noqa: PLC0415

    metric_names = ["Answer correctness (loose)", "Answer correctness (strict)", "Answer conciseness",
                    "Reference correctness (loose)", "Reference correctness (strict)", "Reference conciseness",
                    "Regulatory tone", "Response speed"]
    for name in metric_names:
        check(name in s_before["metrics"] and name in s_after["metrics"], f"summary lacks {name}")
    after_values = [s_after["metrics"][n_]["mean"] for n_ in metric_names]
    speed_held = overall_score(after_values[:7] + [s_before["metrics"]["Response speed"]["mean"]])
    check(abs(overall_score(after_values) - s_after["overall"]["mean"]) < 1e-6, "overall recomputation changed")
    loose_b, loose_a = s_before["metrics"]["Answer correctness (loose)"]["mean"], s_after["metrics"]["Answer correctness (loose)"]["mean"]
    # Composition of the after arm, from the run record of each row.
    origin = {x["row_index"]: x["run_config"].get("rejudged_from") for x in after}
    redrawn = sorted(r for r, f in origin.items() if f == "final_list.deferred.json")
    check(redrawn == sorted(json.loads((HERE / "list_rows.json").read_text())) and len(redrawn) == 8
          and sum(f == "fixed2.deferred.json" for f in origin.values()) == 32, f"after-arm composition changed: {redrawn}")
    # How each sampled question was answered.
    quoted = [r for r in SAMPLE_ROWS if not prepared[r] and by_a[r]["latency_seconds"] < 3]
    check(quoted == [37], f"rows answered without the model changed: {quoted}")
    n_model = len(SAMPLE_ROWS) - n_prepared - len(quoted)
    check((n_prepared, n_model) == (12, 27), f"answer routes changed: {n_prepared} {n_model}")
    # Row 43: the same omission judged differently across runs.
    runs43 = {}
    for name_ in ("current", "fixed", "fixed2", "final"):
        x43 = {x["row_index"]: x for x in json.loads((HERE / f"{name_}.judged.json").read_text(encoding="utf-8"))}[43]
        runs43[name_] = all(c["passed"] for j_ in x43["judgements_correctness"] for c in j_["criteria"])
        check("and other information necessary for the identification" not in x43["candidate_answer"], f"row 43 answer in {name_} changed")
    check(runs43 == {"current": True, "fixed": True, "fixed2": False, "final": True}, f"row 43 judgements changed: {runs43}")
    design_rows = {6, 13, 14, 15, 43, 49, 52, 53, 68, 78, 84, 87, 92, 93, 95, 98, 103, 109}
    outside = [c for c in replay["changes"] if c["row"] not in design_rows]
    check((len(outside), len({c["row"] for c in outside})) == (8, 5), "replay outside the design rows changed")
    check(replay["rows"] == 58 and replay["answers"] == 182, "replay coverage changed")
    table3_easy = prior_facts["easy_overall_from_table3"]
    ours_t3 = dict((s_, o_) for s_, o_ in table3_easy)["Antifragile AI"]
    result_rows = "".join(
        f'<tr><td>{e(name)}</td><td class="num">{s_before["metrics"][name]["mean"]:.1f}</td><td class="num">{s_after["metrics"][name]["mean"]:.1f}</td></tr>'
        for name in metric_names) + (
        f'<tr><td><strong>Overall</strong></td><td class="num"><strong>{s_before["overall"]["mean"]:.1f}</strong></td>'
        f'<td class="num"><strong>{s_after["overall"]["mean"]:.1f}</strong></td></tr>')

    # ---- render -------------------------------------------------------------------------
    dot = "\\00B7 "
    footer = f'@bottom-left{{content:"Antifragile AI {dot} EU AI Act Q&A Benchmark {dot} reproduction notes, update {dot} {DATE}"'
    style, n = re.subn(r'@bottom-left\{content:"[^"]*"', lambda _m: footer, style)
    check(n == 1, "the page footer rule was not found")
    style += "\n  table.mis td:nth-child(1){width:14%;font-weight:600} table.mis td{vertical-align:top}\n"
    mis_rows = "".join(f"<tr><td>{e(t)}</td><td>{e(a)}</td><td>{e(b)}</td><td>{e(c)}</td></tr>" for t, a, b, c in misreadings)
    corr_rows = "".join(f"<li>Observation {k}: {e(t)}</li>" for k, t in corrections)
    tests_sentence = "" if tests_passed is None else f", and the released tests still pass ({tests_passed})"
    p = paired
    body = f"""
<header>
  <h1>EU AI Act Q&amp;A Benchmark: reproduction notes, update</h1>
  <p>This update of our notes of 8 December has three parts. The twelve observations were checked again against the released repository at the same commit and all still hold{tests_sentence}; observations 2, 7, 10 and 11 are corrected in part (listed at the end), and observation 18 qualifies one statement in observation 12. Seven further observations follow, numbered 13 to 19. A second part lists where our own reading of the benchmark was wrong before the code and data were released, and what settled each point. The last part gives our current results on a seeded sample of the released questions, with what they can and cannot show.</p>
</header>
<h2>Observations</h2>
<div class="scroll"><table class="obs">
  <thead><tr><th class="num">#</th><th>Observation</th><th>Effect</th><th>Suggested change</th></tr></thead>
  <tbody>{rows_html}</tbody>
</table></div>
<p class="fine">Sources: the released repository at commit <code>033e98f</code>, the paper (arXiv:2611.04546v1) and Regulation (EU) 2024/1689 of 13 June 2024 as in force on 1 May 2026. Quotations are verbatim; rows are numbered from 0 as in the runner; "expected references" are the workbook's <em>References</em> column. The figures drawn from the released code, data and paper are recomputed, and the quotations checked against their sources, by the script that builds these notes; we can share it.</p>
{prior_cards}
<h2 class="sec-answers">New since 8 December</h2>
{new_cards}
<h2 class="sec-answers">Where our reading of the benchmark was wrong</h2>
<p>Before the release we worked from the challenge description, two individual reports (a July preview with no metric definitions and an August report with one-line definitions), and our own logs of the requests the evaluation sent us. Where these were silent we reconstructed, and on some lines below we also misread what the August report did state. Each line gives what we assumed, what the released code and paper show, and what it changed for us; where something we reported to you earlier rested on it, the line says so. Some lines may also show where the benchmark is easy to misread without the code.</p>
<div class="scroll"><table class="mis">
  <thead><tr><th>Topic</th><th>What we assumed</th><th>What the release shows</th><th>Consequence for us</th></tr></thead>
  <tbody>{mis_rows}</tbody>
</table></div>

<h2 class="sec-answers">Our results now</h2>
<p>We ran the released runner in easy mode on {len(SAMPLE_ROWS)} of the 110 questions, drawn with <code>sorted(random.Random(20261214).sample(range(110), 40))</code>, on the code before our changes (before) and on the final code (after; see below). Only the judge call was replaced: Claude Sonnet 5.5 instead of GPT-5.4, given the released prompts plus an instruction to answer in JSON, at its default temperature, one judgement per row (the paper uses three at 0.1). Our answers are written by another Claude model, so the judge shares a provider with the system it grades. Scores come from the released summary script. Of the {len(SAMPLE_ROWS)} questions, {n_prepared} are answered by prepared text (an answer we wrote in advance and return without calling the model when the service recognises the question), {len(quoted)} by quoting the Act's definition directly and {n_model} by the language model.</p>
<div class="scroll"><table>
  <thead><tr><th>Metric (released summary)</th><th class="num">Before</th><th class="num">After</th></tr></thead>
  <tbody>{result_rows}</tbody>
</table></div>
<ul class="steps">
<li>The after column is the final code. {32} of its 40 answers come from a run of the code before its last change; that change adds one sentence to the instructions for list questions and does not alter what is sent for those 32, so we kept their answers. The other {len(redrawn)} questions, the list questions, were answered and judged again on the final code. We ran these 40 questions on two intermediate versions before the final code and changed the code after reading each run's judgements.</li>
<li>Rows with a failed criterion, a failed tone judgement or an empty answer: {len(fail_before)} of {len(SAMPLE_ROWS)} before, {len(fail_after)} after, with one judgement per row. Row 43 gives the same partial list of Annex IX point 3 in every run; the judge failed it once and passed it three times, so the after count could equally be 1.</li>
<li>Paired by row: answer conciseness {p['conciseness']['before']:.1f} to {p['conciseness']['after']:.1f} ({p['conciseness']['better']} better, {p['conciseness']['worse']} worse, sign test p = {p['conciseness']['p']:.1g}); answer length {p['words']['before']:.0f} to {p['words']['after']:.0f} words (p = {p['words']['p']:.1g}); reference conciseness {p['ref_conciseness']['before']:.1f} to {p['ref_conciseness']['after']:.1f} on the {p['ref_conciseness']['n']} rows with expected references ({p['ref_conciseness']['better']} better, {p['ref_conciseness']['worse']} worse, p = {p['ref_conciseness']['p']:.2f}); answer correctness (loose) {loose_b:.1f} to {loose_a:.1f} ({p['criteria']['better']} rows better, {p['criteria']['worse']} worse, p = {p['criteria']['p']:.2f}). Apart from speed, which we do not attribute to the changes, only the conciseness and length differences are significant at this sample size.</li>
<li>Response speed, and therefore the overall, include a difference we do not attribute to the changes: the machine carried other work during the before run (median {lat_b:.1f} s against {lat_a:.1f} s). With speed held at its before value, the overall after is {speed_held:.1f}.</li>
<li>Citations: we now drop three kinds of extra citation (the classification rule cited beside an Annex III point, an Article that a cited paragraph only refers to, and a neighbouring paragraph of the one the question names). Applied to the {replay['answers']} distinct answers our model generated since 23 November, on {replay['rows']} questions with expected references, this raises reference conciseness from {rc_axis['mean_before']:.1f} to {rc_axis['mean_after']:.1f} ({rc_axis['better']} better, none worse) and removes no expected reference. The rules were designed on these answers, and exceptions were added until none of them lost an expected reference; on the questions not used to design them, {len(outside)} answers on {len({c['row'] for c in outside})} questions changed, all for the better.</li>
<li>An earlier paired check (16 seeded questions, 10 December, 6 of them also in this sample, 7 answered by prepared text) of shorter length targets, shortened prepared answers and a change to the fallback when an answer is cut off: answer conciseness {o476['answer_conciseness']['mean_a']:.1f} to {o476['answer_conciseness']['mean_b']:.1f} ({o476['answer_conciseness']['b_better']} better, none worse, p = {o476['answer_conciseness']['sign_test_p']:.1g}), overall {ab476['summary_a']['overall']['mean']:.1f} to {ab476['summary_b']['overall']['mean']:.1f}; only the conciseness and length differences are significant.</li>
</ul>
<p><strong>What these results cannot show.</strong> The questions are public and reached our service during the challenge in July. Since the release we have tuned on them: prepared answers exist for {sum(prepared.values())} of the 110, and our length targets were set from the released criteria and reference answers and from trial answers to released questions. The changes measured here were made after we read the judgements of runs on these same 40 questions: three of them repair exactly the three rows that failed before (21, 87, 99), and one targets row 43, which failed in an intermediate run. The difference therefore shows that those failures were repaired, not how the changes perform on questions we have not seen. The figures come from a different judge, 40 questions, easy mode only, and our own machine, with the service and its model proxy running locally (so the response times exclude a public endpoint's network path). They are not comparable with Table 3 (our published easy-mode overall: {ours_t3:.1f}), and we do not present them as such. A fair test would be new questions under the same protocol.</p>
<h2>Corrections to the notes of 8 December</h2>
<ul class="steps">{corr_rows}</ul>
<h2>Limits of these notes</h2>
<ul class="steps">
<li>This is not an audit of all 110 rows. Observations 2, 7, 13, 14, 15 and 16 come from targeted checks.</li>
<li>The legal readings in observations 2, 7, 11, 13, 14, 15 and 16 are ours.</li>
<li>Judged statements rest on a stand-in judge on a sample; the rest is deterministic.</li>
</ul>
<h2>Questions</h2>
<ul class="steps">
<li>Which wording of the correctness prompt produced the published scores: Appendix A's or the released code's?</li>
<li>Were the reference scoring or the expected references revised between the individual reports and the paper?</li>
<li>Will the expected references of rows 14, 68 and 107 be revised, and the published reference scores recomputed if so?</li>
<li>Is a further round planned with unseen questions under the published protocol?</li>
</ul>
"""
    document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EU AI Act Q&amp;A Benchmark: reproduction notes, update</title>
<style>{style}</style></head>
<body><div class="wrap">{body}
<p class="fine">Antifragile AI, {DATE}.</p>
</div></body></html>
"""
    for word in INTERNALS:
        check(word not in document, f"internal name in the document: {word}")
    args.out.write_text(document, encoding="utf-8")
    facts = {"same_key_sets": same_sets, "july_answer_conciseness": round(july_ac, 1), "july_reference_conciseness": round(july_rc, 1),
             "dialogue_shared_messages": shared, "cold_start_easy_s": round(easy_cold, 3), "cold_start_hard_s": round(hard_cold, 3),
             "summary_before": s_before, "summary_after": s_after, "failing_rows_before": fail_before, "failing_rows_after": fail_after,
             "paired": paired, "median_latency_before": lat_b, "median_latency_after": lat_a}
    (HERE / "report_facts.json").write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {args.out} ({len(document)} chars)")


if __name__ == "__main__":
    main()
