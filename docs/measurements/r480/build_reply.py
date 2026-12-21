"""Build the reply to regenold and the updated reproduction notes (December 2026) from data.

    <bench-venv-python> -I build_reply.py --benchmark <clone> --paper-html <arxiv html> [--skip-tests]

Writes docs/reports/Reply-to-regenold-<DATE_ISO>.html (the letter) and
docs/reports/Benchmark-Reproduction-Notes-<DATE_ISO>.html (the evidence).

The 14 December builder (``../r477/build_report.py``) is rerun first. It re-asserts observations 1 to
19 and the table of our own misreadings against the released repository, the paper and the Act, and
its document is reused; this script adds observation 20 and replaces the results. Every figure is
recomputed here and every quotation is checked as a verbatim substring of its source; a fact that no
longer holds stops the build. Neither document names internals (``INTERNALS``).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import random
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from math import sqrt
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DATE, DATE_ISO = "21 December 2026", "2026-12-21"
INTERNALS = ("REGENOLD_", "R423", "R475", "R476", "R477", "R478", "R479", "R480", "rg_0", "score_arm", "_engine",
             "Stage-2", "Stage-0", "wrapper", "TODO", "TBD", "citation_focus", "Neo4j", "Cohere", "Groq", "Railway")
METRICS = ["Answer correctness (loose)", "Answer correctness (strict)", "Answer conciseness",
           "Reference correctness (loose)", "Reference correctness (strict)", "Reference conciseness",
           "Regulatory tone", "Response speed"]
WIDE, NARROW = (58, 65), (36, 48, 94)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"BUILD STOPPED: {message}")


def e(text: object) -> str:
    return html.escape(str(text), quote=False)


def flat(text: str) -> str:
    return " ".join(text.replace("’", "'").replace("–", "-").replace("−", "-").split())


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    p = k / n
    centre, half = (p + z * z / 2 / n) / (1 + z * z / n), z * sqrt(p * (1 - p) / n + z * z / 4 / n / n) / (1 + z * z / n)
    return 100 * (centre - half), 100 * (centre + half)


def passed_all(entry: dict) -> bool:
    return all(c["passed"] for j in entry["judgements_correctness"] for c in j["criteria"])


def failed_criteria(entry: dict) -> list[str]:
    return [c["criterion"] for j in entry["judgements_correctness"] for c in j["criteria"] if not c["passed"]]


def previous_notes(args: argparse.Namespace) -> str:
    """The 14 December notes, rebuilt: 19 observations and the misreadings, re-asserted."""
    facts = REPO / "docs/measurements/r477/report_facts.json"
    kept = facts.read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "notes.html"
        cmd = [sys.executable, "-I", str(REPO / "docs/measurements/r477/build_report.py"), "--benchmark", str(args.benchmark),
               "--paper-html", str(args.paper_html), "--after", "final.judged.json", "--out", str(out)]
        run = subprocess.run(cmd + (["--skip-tests"] if args.skip_tests else []), capture_output=True, text=True,
                             encoding="utf-8", env={**os.environ, "REGENOLD_SKIP_DOTENV": "1", "PYTHONIOENCODING": "utf-8"})
        facts.write_bytes(kept)  # the 14 December record stays as it was
        check(run.returncode == 0, f"the 14 December builder stopped: {run.stdout[-600:]} {run.stderr[-600:]}")
        return out.read_text(encoding="utf-8")


def swap(text: str, old: str, new: str) -> str:
    check(text.count(old) == 1, f"expected once, found {text.count(old)}: {old[:80]!r}")
    return text.replace(old, new)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", type=Path, required=True)
    ap.add_argument("--paper-html", type=Path, required=True)
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--out-dir", type=Path, default=REPO / "docs" / "reports")
    args = ap.parse_args()
    sys.path.insert(0, str(args.benchmark / "src"))
    from summarize_results import summarize

    notes = previous_notes(args)
    paper = flat(html.unescape(re.sub(r"<[^>]+>", " ", args.paper_html.read_text(encoding="utf-8"))))
    readme = flat((args.benchmark / "README.md").read_text(encoding="utf-8"))
    runner = (args.benchmark / "src/run_benchmark.py").read_text(encoding="utf-8")

    # ---- observation 20 ------------------------------------------------------------------
    for quote in ("Judge calls were repeated three times at a temperature of 0.1 to assess variation in scoring",
                  "range across the three judge runs"):
        check(quote in paper, f"paper quote not found: {quote}")
    check("Ranges show judge variation, not statistical confidence intervals" in readme, "README quote not found")
    for word in ("confidence interval", "bootstrap", "standard error", "sampling error"):
        check(word not in paper.lower(), f"the paper does mention {word!r}")
    easy_part = runner[runner.index("def evaluate_row("):runner.index("if simulate_pushback:")]
    check(easy_part.count("answering_llm_call(") == 1, "the runner no longer asks once per question")
    easy_strict = {"Pharos Labs": "89.1", "gpt-5.5 + rag": "89.4", "Ansvar AI": "90.3", "gpt-5.5 + web search": "89.1"}
    for system, value in easy_strict.items():
        row = re.search(rf"Easy\s+{re.escape(system)}\s+(.{{0,90}})", paper)
        check(bool(row) and value in row.group(1), f"Table 3 strict answer correctness of {system}: {row and row.group(1)}")
    check(round(100 * 98 / 110, 1) == 89.1, "98 of 110")
    low, high = wilson(98, 110)

    # ---- our run on 70 questions -----------------------------------------------------------
    run70 = json.loads((REPO / "docs/measurements/r479/live.judged.json").read_text(encoding="utf-8"))
    check(len(run70) == 70 and {x["run_config"]["judge_model"] for x in run70} == {"wrapper/claude-sonnet-5-5"}, "the 70-question run changed")
    earlier = {x["row_index"] for x in json.loads((REPO / "docs/measurements/r477/final.judged.json").read_text(encoding="utf-8"))}
    rows70 = {x["row_index"] for x in run70}
    check(len(earlier) == 40 and not earlier & rows70 and len(earlier | rows70) == 110, "the two samples no longer cover the workbook")
    s70 = summarize(run70)
    rng, draws = random.Random(1), defaultdict(list)
    for _ in range(4000):
        x = summarize([rng.choice(run70) for _ in run70])
        for name in METRICS:
            draws[name].append(x["metrics"][name]["mean"])
        draws["Overall"].append(x["overall"]["mean"])
    interval = {k: (sorted(v)[100], sorted(v)[3899]) for k, v in draws.items()}
    failing = {x["row_index"]: failed_criteria(x) for x in run70 if not passed_all(x)}
    check(sorted(failing) == [58, 65, 108], f"failing rows changed: {sorted(failing)}")
    all70 = len(run70) - len(failing)
    lo70, hi70 = wilson(all70, 70)
    prepared = {int(k): v for k, v in json.loads((REPO / "docs/measurements/r477/prepared_rows.json").read_text()).items()}
    n_prepared70, n_prepared = sum(bool(prepared[r]) for r in rows70), sum(map(bool, prepared.values()))
    latency = median(x["latency_seconds"] for x in run70)

    # ---- the later change: repeated answers on five questions ------------------------------
    pairs: dict[tuple[int, str], list[dict]] = defaultdict(list)
    for path in sorted((HERE / "live_pairs").glob("*.judged.json")):
        for x in json.loads(path.read_text(encoding="utf-8")):
            pairs[(x["row_index"], path.name.split(".")[0])].append(x)
    for row in WIDE + NARROW:
        check(len(pairs[(row, "off")]) == len(pairs[(row, "on")]) == (6 if row in WIDE else 3), f"row {row}: draws missing")
    check(len(pairs[(65, "annex")]) == 6, "row 65: the six answers with the Annex VIII change alone are missing")
    check({x["run_config"]["judge_model"] for v in pairs.values() for x in v} == {"wrapper/claude-sonnet-5-5"}, "another judge graded a draw")
    count = {k: (sum(passed_all(x) for x in v), len(v)) for k, v in pairs.items()}
    reach = json.loads((HERE / "blast_radius.json").read_text(encoding="utf-8"))["released"]
    check(reach["generated"] == 78 and sorted(map(int, reach["changed"]["annex"])) == [36, 65],
          f"the questions the Annex VIII change reaches are no longer rows 36 and 65: {reach['changed']['annex']}")
    from live_text import (  # the prose for these draws, kept beside its data
        live_paragraphs,
        obs20_evidence,
    )

    facts = {"summary_70": s70, "interval_95": {k: [round(a, 1), round(b, 1)] for k, (a, b) in interval.items()},
             "failing_70": failing, "all_criteria_70": [all70, 70, round(lo70, 1), round(hi70, 1)],
             "wilson_98_of_110": [round(low, 1), round(high, 1)], "median_latency_70": round(latency, 1),
             "draws": {f"{r}.{arm}": c for (r, arm), c in sorted(count.items())}}

    half = (interval["Overall"][1] - interval["Overall"][0]) / 2
    obs20_row = (
        '<tr><td class="num">20</td><td>Each system is scored on one answer per question, and the published ranges cover the judge only</td>'
        "<td>Gaps of one to three points between systems or modes may be chance.</td>"
        "<td>Publish the per-question results; draw each answer more than once, or add an interval over questions.</td></tr>")
    obs20 = f"""<div class="case"><div class="case-head"><h3>20. Each system is scored on one answer per question, and the published ranges cover the judge only</h3><span class="pill ok">design remark</span></div>
<p>The paper repeats the judge, not the system: "Judge calls were repeated three times at a temperature of 0.1 to assess variation in scoring", and its figures show the range "across the three judge runs". The runner scores one answer per question in each mode. Two other sources of variation are therefore outside the published ranges: the system can answer the same question differently next time, and 110 questions are a sample. The README says so ("Ranges show judge variation, not statistical confidence intervals"); the paper does not discuss either.</p>
<p>The size matters for reading Table 3. Four systems score between {min(easy_strict.values())} and {max(easy_strict.values())} on strict answer correctness in easy mode; a 95 % interval for 98 of 110 questions (89.1) runs from {low:.1f} to {high:.1f}. For our own run of 70 questions below, resampling the questions moves the overall score by about {half:.1f} points either way. {obs20_evidence(count)}</p>
<p>Systems answer the same questions, so a paired comparison would separate them better than these intervals suggest; it needs the per-question results, which are not distributed.</p>
<p class="note"><strong>Reproduce:</strong> count the calls to the method in <code>evaluate_row</code> in easy mode; resample the rows of any result file and pass each resample to <code>summarize</code>.</p></div>"""

    table = "".join(
        f'<tr><td>{e(n)}</td><td class="num">{s70["metrics"][n]["mean"]:.1f}</td><td class="num">{interval[n][0]:.1f} to {interval[n][1]:.1f}</td></tr>'
        for n in METRICS) + (
        f'<tr><td><strong>Overall</strong></td><td class="num"><strong>{s70["overall"]["mean"]:.1f}</strong></td>'
        f'<td class="num">{interval["Overall"][0]:.1f} to {interval["Overall"][1]:.1f}</td></tr>')
    table = (f'<div class="scroll"><table><thead><tr><th>Metric (released summary script)</th><th class="num">70 questions</th>'
             f'<th class="num">95 % interval over questions</th></tr></thead><tbody>{table}</tbody></table></div>')
    live = live_paragraphs(count, pairs)

    results = f"""<h2 class="sec-answers">Our results now</h2>
<p>On 19 December we ran the released runner in easy mode on the 70 questions that our notes of 14 December did not cover, one answer and one judgement per question, with our code of that day, running on our own machine. Only the judge was replaced: Claude Sonnet 5.5 instead of GPT-5.4, given the released prompts plus an instruction to answer in JSON, at its default temperature. Our answers are written by another Claude model, so the judge shares a provider with the system it grades. {n_prepared70} of the 70 questions are answered by prepared text (an answer we wrote in advance and return when the service recognises the question).</p>
{table}
<ul class="steps">
<li>{all70} of 70 answers pass every criterion ({100 * all70 / 70:.1f} %, 95 % interval {lo70:.0f} to {hi70:.0f}). The three that do not: row 58 left out the rule on gender and geographical balance of the scientific panel; row 65 named the sections of Annex VIII without saying what they contain; row 108 relied on the high-risk requirements without saying outright that the system is high-risk.</li>
<li>The table keeps every answer as first given. No failed answer was drawn again.</li>
{live}
<li>On the other 40 questions, in our notes of 14 December, no answer failed a criterion, with an overall of 93.4. That figure came after we had read the judgements of earlier runs on the same 40 questions and repaired the failures, so it is not comparable with this run.</li>
<li>Response speed (median {latency:.1f} s) was measured locally, without a public endpoint's network path. One search setting was off in this run and on in our live service; we have not measured what it changes.</li>
</ul>
<p><strong>What these results cannot show.</strong> The questions are public, and we have tuned on them since the release: {n_prepared} of the 110 have prepared answers, our length targets were set from the released criteria and reference answers, and all but four of these 70 questions had been judged on the released criteria in our earlier tests. The run uses a different judge, easy mode only and one judgement per answer. It is not comparable with the paper's results (our easy-mode overall there: 75.8, Figure 3), and we do not present it as such. A fair test would be new questions under the same protocol.</p>
"""
    check("75.8" in notes, "our published overall is no longer in the rebuilt notes")
    check("No benchmark items were provided" in paper and "correctness aspect" in paper, "paper quotes for the letter")
    check("criterion" in runner and "correctness aspect" not in runner, "the code's wording of the correctness prompt")
    check('help="Evaluate only specific row indices (0-based)"' in runner, "--specific_rows is no longer 0-based")
    import openpyxl  # noqa: PLC0415 — the benchmark's own environment
    book = openpyxl.load_workbook(next((args.benchmark / "data/ai_act").glob("*.xlsx")), read_only=True).active
    answers = [r[1] for r in list(book.iter_rows(values_only=True))[1:]]
    check(bool(re.search(r"it does not apply to\s*\n\s*\n\s*including", answers[109] or "")), "row 109 no longer breaks off")

    # ---- the notes -------------------------------------------------------------------------
    notes = re.sub(r"<h1>.*?</h1>\s*<p>.*?</p>", lambda _m: (
        "<h1>EU AI Act Q&amp;A Benchmark: reproduction notes</h1>\n  <p>These notes replace our earlier versions. They hold 20 observations on "
        "the released repository and the paper, each with a way to reproduce it; a table of the points where our own reading of the benchmark was "
        f"wrong before the release; and our current results. The repository (commit <code>033e98f</code>) and the paper (version 1) were unchanged when we checked on {DATE}. "
        "Observation 20 and the results are new since 14 December; the other 19 observations were checked again and stand.</p>"), notes, count=1, flags=re.S)
    notes = swap(notes, "</tr></tbody>\n</table></div>\n<p class=\"fine\">Sources:", f"</tr>{obs20_row}</tbody>\n</table></div>\n<p class=\"fine\">Sources:")
    notes = swap(notes, '<h2 class="sec-answers">New since 8 December</h2>', '<h2 class="sec-answers">Further observations</h2>')
    notes = swap(notes, '<h2 class="sec-answers">Where our reading of the benchmark was wrong</h2>',
                 f'{obs20}\n<h2 class="sec-answers">Where our reading of the benchmark was wrong</h2>')
    start, end = notes.index('<h2 class="sec-answers">Our results now</h2>'), notes.index("<h2>Corrections to the notes of 8 December</h2>")
    notes = notes[:start] + results + notes[end:]
    notes = swap(notes, "</ul>\n<h2>Limits of these notes</h2>",
                 "<li>Results: the 14 December table (40 questions, before and after our changes) is replaced by the run on the other 70.</li></ul>\n<h2>Limits of these notes</h2>")
    notes = notes.replace("reproduction notes, update", "reproduction notes").replace("14 December 2026", DATE)

    # ---- the letter --------------------------------------------------------------------------
    style = re.search(r"<style>(.*?)</style>", notes, re.S).group(1)
    style = style.replace("reproduction notes", "reply")
    letter_css = """
  .wrap{max-width:46rem} header p{margin:.35rem 0} h2{margin-top:1.5rem} li{margin:.3rem 0}
  table.pt td:nth-child(1){font-weight:600;width:27%} table.pt td:nth-child(3){width:9%;white-space:nowrap} table.pt td{vertical-align:top}
  @media print{h2{margin-top:.9rem!important} li{margin:.16rem 0}}
"""
    top = {n: s70["metrics"][n]["mean"] for n in METRICS}
    letter = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reply to regenold: EU AI Act Q&amp;A Benchmark</title>
<style>{style}{letter_css}</style></head>
<body><div class="wrap">
<header>
  <h1>Your EU AI Act Q&amp;A Benchmark: our findings and updated results</h1>
  <p>Antifragile AI to regenold GmbH, {DATE}</p>
</header>
<p>Dear regenold team,</p>
<p>Thank you for releasing the benchmark's code, data and paper. We ran your released tests (all 46 pass), checked the data and the paper against the code and the Act, and ran our current system through your runner. Apart from the two points on criteria below, the scoring code computes the eight metrics as the README defines them. We also found 20 points to raise. The main ones are below; the attached notes give the evidence for each, and a way to reproduce it. The numbers in brackets refer to those notes, and rows are counted from 0, as in <code>row_index</code> and <code>--specific_rows</code>.</p>

<h2>The repository</h2>
<div class="scroll"><table class="pt"><thead><tr><th>Where</th><th>What we found, and what we suggest</th><th>Note</th></tr></thead><tbody>
<tr><td>Expected references, rows 14, 68, 107</td><td>Row 14 expects Article 50(4) as well as 50(1), but its reference answer and criteria follow 50(1). Row 68 asks about distributors, then importers, but expects only Article 23 (importers); the distributor duties it asks about are in Article 24, so an answer citing Article 24(3) alone scores 0 on reference correctness. Row 107 does not accept Article 49(1), which supports its answer (registration concerns Annex III systems) as well as the expected Article 71(1) does. We suggest revising the three and recomputing the reference scores.</td><td>[2, 13, 14]</td></tr>
<tr><td>Criterion parser</td><td>It splits on every number in brackets, so "Art 79(1)" cuts a criterion of row 61 in two: 288 criteria are scored where 287 were written. Splitting only at the start of the text or after a space fixes it.</td><td>[1]</td></tr>
<tr><td>Judge reply</td><td>The number of verdicts is not checked. One verdict too few stops the run; one too many changes the score.</td><td>[4]</td></tr>
<tr><td>Legal version</td><td>The scope date (1 May 2026) is in the README and the paper, but in none of the prompts. Systems are not told which text applies, so one that answers on the amended Act is marked against criteria written on the earlier text.</td><td>[3]</td></tr>
<tr><td>Reference answers</td><td>Row 106 stops mid-sentence, row 109 breaks off after "it does not apply to", and row 44 reads "serious incident" into Article 79(1). Eleven have 12 words or fewer, which makes them a hard yardstick for conciseness.</td><td>[6, 15, 16]</td></tr>
<tr><td>Run record and README</td><td>The record lacks the code and prompt version, and if either of two exempted models is chosen as judge, it stores a temperature that was not sent. In one place the README gives the wrong folder for the workbook.</td><td>[12, 18]</td></tr>
</tbody></table></div>

<h2>The paper</h2>
<ul>
<li><strong>Example questions.</strong> Section 4 says "No benchmark items were provided", but the three examples in Appendix D are scored items: rows 0 and 88 word for word, and row 73 with a lead-in and a second sentence added. [5]</li>
<li><strong>Judge prompt.</strong> Appendix A prints a different wording from the released code ("aspect" where the code says "criterion"), so it is unclear which one produced the scores. [8]</li>
<li><strong>Text against tables.</strong> Section 5 ranks us fourth in easy mode; Figure 3, like the geometric mean of our Table 3 row, puts us fifth. The text before Tables 6 and 7 counts 42 and 14 judgements where the tables count 48 and 16. [9]</li>
<li><strong>Our reference scores.</strong> They differ between the report you sent us in August and Table 3 (for example 68.3 and 70.8 on strict reference correctness, easy mode), while our other five metrics are identical. The paper does not mention a revision. [10]</li>
<li><strong>Uncertainty.</strong> Each system gives one answer per question, and the published ranges cover the judge only. On 110 questions, gaps of one to three points may be chance: a 95 % interval for a strict score of 89.1 runs from {low:.0f} to {high:.0f}. Per-question results would allow a fairer comparison. [20]</li>
</ul>

<h2>What we had wrong</h2>
<p>Before the release we had reconstructed the scoring and the answer key, partly wrongly. We had read answer conciseness as a judgement of unasked content, when it is a word count against the reference answer. Our key was longer and more detailed than yours, and our hard-mode history shared none of your 18 messages. So the figures we computed between September and November were not benchmark figures, and one improvement to our citations that we reported to you does not count under your scorer. The notes list each point.</p>

<h2>Our results now</h2>
<p>On 19 December we ran your runner in easy mode on 70 of the 110 questions, with Claude Sonnet 5.5 as a stand-in judge (your prompts plus a request to answer in JSON, at its default temperature; our answers are also written by a Claude model) and one judgement per answer. Our service ran on our own machine, so response speed leaves out a public network path, and one search setting was off that is on in our live service.</p>
<div class="scroll"><table><thead><tr><th>Metric</th><th class="num">Score</th><th>Metric</th><th class="num">Score</th></tr></thead><tbody>
{"".join(f'<tr><td>{e(a)}</td><td class="num">{top[a]:.1f}</td><td>{e(b)}</td><td class="num">{top[b]:.1f}</td></tr>' for a, b in zip(METRICS[:4], METRICS[4:], strict=True))}
<tr><td><strong>Overall</strong></td><td class="num"><strong>{s70["overall"]["mean"]:.1f}</strong></td><td>95 % interval over questions</td><td class="num">{interval["Overall"][0]:.1f} to {interval["Overall"][1]:.1f}</td></tr>
</tbody></table></div>
<p>{all70} of the 70 answers pass every criterion. {live_paragraphs(count, pairs, short=True)}</p>
<p><strong>These figures are not comparable with the paper's results</strong> (our easy-mode overall there: 75.8, Figure 3). The judge is different, the questions are now public, and we have tuned on them: {n_prepared} of the 110 have answers we prepared in advance. At most they show how our current system does on questions it has been tuned on, under a stand-in judge, not how it would do on new questions.</p>

<h2>Questions for you</h2>
<ol>
<li>Which wording of the correctness prompt produced the published scores?</li>
<li>Were the reference scoring or the expected references revised between the August reports and the paper?</li>
<li>Will rows 14, 68 and 107 be revised, and the published reference scores recomputed?</li>
<li>Is another round planned, with new questions? We would like to take part.</li>
</ol>
<p>If it helps, we can open the repository points as issues on GitHub, or send a pull request for the parser and the verdict check.</p>
<p>Kind regards,<br>Antifragile AI</p>
<p class="fine">Attached: EU AI Act Q&amp;A Benchmark: reproduction notes ({DATE}).</p>
</div></body></html>
"""
    for name, document in (("notes", notes), ("letter", letter)):
        for word in INTERNALS:
            check(word not in document, f"internal name in the {name}: {word}")
    (args.out_dir / f"Benchmark-Reproduction-Notes-{DATE_ISO}.html").write_text(notes, encoding="utf-8")
    (args.out_dir / f"Reply-to-regenold-{DATE_ISO}.html").write_text(letter, encoding="utf-8")
    (HERE / "reply_facts.json").write_text(json.dumps(facts, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in facts.items() if k != "summary_70"}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    main()
