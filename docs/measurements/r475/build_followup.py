"""Build the reproduction notes for regenold from data.

    <bench-venv-python> build_followup.py --benchmark <clone> --paper-html <arxiv html> [--skip-tests]

Every number in the document is recomputed here from the released workbook and code, and
every quotation is checked as a verbatim substring of its source (the paper, the released
repository, or Regulation (EU) 2024/1689 as adopted). A fact that no longer holds stops the
build. The document carries no internal names: ``INTERNALS`` lists strings that must not
appear in it.
"""
from __future__ import annotations

import argparse
import ast
import html
import json
import re
import subprocess
import sys
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DATE = "8 December 2026"
INTERNALS = ("REGENOLD_", "R423", "R473", "R474", "R475", "rg_0", "score_arm", "answer_need", "_engine_cache_key",
             "Stage-2", "wrapper", "TODO", "TBD")


def fail(message: str) -> None:
    raise SystemExit(f"BUILD STOPPED: {message}")


def check(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def norm(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = text.replace("–", "-").replace("—", "-").replace(" ", " ")
    return re.sub(r"\s+", " ", text).strip()


class _Text(HTMLParser):
    BLOCK = {"p", "div", "section", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "figcaption", "caption", "br", "table"}
    SKIP = {"script", "style", "head", "nav", "header", "footer", "button", "math"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")
        if tag in {"td", "th"}:
            self.out.append("\n| ")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def paper_text(path: Path) -> str:
    parser = _Text()
    parser.feed(path.read_text(encoding="utf-8"))
    return "".join(parser.out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--benchmark", required=True, type=Path)
    ap.add_argument("--paper-html", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=REPO / "docs" / "reports" / "Benchmark-Reproduction-Notes-2026-12-08.html")
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--artifact-out", type=Path, default=None, help="also write a copy prepared for publishing as a hosted page")
    args = ap.parse_args()

    sys.path.insert(0, str(args.benchmark / "src"))
    sys.path.insert(1, str(REPO))
    import contracts  # noqa: PLC0415
    import litellm  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415
    import run_benchmark as rb  # noqa: PLC0415
    from ref_scoring import REFERENCE_RE, compute_ref_scores  # noqa: PLC0415
    from summarize_results import overall_score, summarize  # noqa: PLC0415

    from app.data.provision_text import get_provision_text  # noqa: PLC0415

    commit = subprocess.run(["git", "-C", str(args.benchmark), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    check(commit == "033e98fdfb6befc0be442c2d26f9851882d9cd80", f"benchmark is at {commit}, not the reviewed commit")
    paper_raw = paper_text(args.paper_html)
    paper = norm(paper_raw)
    source = (args.benchmark / "src" / "run_benchmark.py").read_text(encoding="utf-8")
    readme = (args.benchmark / "README.md").read_text(encoding="utf-8")
    df = pd.read_excel(rb.INPUT_PATH).fillna("")
    check(len(df) == 110, "workbook does not have 110 rows")
    question = lambda i: str(df["Question"][i])  # noqa: E731
    answer = lambda i: str(df["Answer"][i])  # noqa: E731
    criteria = lambda i: rb.extract_numbered_correctness_criteria(str(df["Correctness criteria"][i]))  # noqa: E731
    refs = lambda i: [p.strip() for p in str(df["References (Article, Annex)"][i]).split(";") if p.strip()]  # noqa: E731

    def in_paper(text: str) -> str:
        check(norm(text) in paper, f"not verbatim in the paper: {text!r}")
        return text

    def in_act(ref: str, text: str) -> str:
        check(norm(text) in norm(get_provision_text(ref) or ""), f"not verbatim in {ref}: {text!r}")
        return text

    facts: dict[str, object] = {"benchmark_commit": commit}

    # ---- tests -------------------------------------------------------------------------
    if args.skip_tests:
        tests_passed = None
    else:
        run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=args.benchmark,
                             capture_output=True, text=True)
        match = re.search(r"(\d+) passed", run.stdout)
        check(run.returncode == 0 and match is not None, f"released tests did not pass: {run.stdout[-300:]}")
        tests_passed = int(match.group(1))
    facts["released_tests_passed"] = tests_passed

    # ---- 1. criteria parser ------------------------------------------------------------
    authored = lambda text: re.findall(r"(?:^|\s)\((\d+)\)", text)  # noqa: E731
    raw61 = str(df["Correctness criteria"][61])
    split61 = criteria(61)
    check(len(split61) == 4 and len(authored(raw61)) == 3, "row 61 no longer splits 3 authored criteria into 4")
    check(split61[2] == "If risk as per Art 79", "row 61 fragment changed")
    check("Art 79(1)" in raw61, "row 61 criterion text changed")
    total_released = sum(len(criteria(i)) for i in range(110))
    total_authored = sum(len(authored(str(t))) for t in df["Correctness criteria"])
    check((total_released, total_authored) == (288, 287), f"criteria totals are {total_released}/{total_authored}")
    medium = df.index[df["Difficulty"] == "Medium"]
    medium_released = sum(len(criteria(i)) for i in medium) / len(medium)
    medium_authored = sum(len(authored(str(df["Correctness criteria"][i]))) for i in medium) / len(medium)
    check((round(medium_released, 2), round(medium_authored, 2)) == (2.76, 2.74), "Table 4 Medium means changed")
    in_paper("2.76")
    check(r're.findall(r"\(\d+\)\s*(.*?)(?=\s*\(\d+\)\s*|$)"' in source, "parser expression changed")
    parser_tested = "extract_numbered_correctness_criteria" in "".join(
        p.read_text(encoding="utf-8") for p in (args.benchmark / "tests").glob("*.py"))
    check(not parser_tested, "the released tests now name the parser")
    check(not any(re.search(r"(?<=[A-Za-z0-9])\(\d+\)", str(df["Correctness criteria"][i])) for i in range(3)),
          "one of the first three rows now has a paragraph number inside a criterion")

    # ---- 2. row 14 key ----------------------------------------------------------------
    check(refs(14) == ["Article 50.1", "Article 50.4"], "row 14 key changed")
    q14 = "at the latest at the time of first interaction or exposure, in a clear and distinguishable manner (also conforming to accessibility requirements)"
    check(q14 in answer(14), "row 14 reference answer changed")
    act505 = in_act("Article 50.5", "The information referred to in paragraphs 1 to 4 shall be provided to the natural persons concerned in a clear and distinguishable manner at the latest at the time of the first interaction or exposure.")
    act505 += " " + in_act("Article 50.5", "The information shall conform to the applicable accessibility requirements.")
    act504 = in_act("Article 50.4", "Deployers of an AI system that generates or manipulates image, audio or video content constituting a deep fake, shall disclose that the content has been artificially generated or manipulated.")
    in_paper(question(14))
    key14 = [r.lower() for r in refs(14)]
    alone, with_505 = compute_ref_scores(["Article 50.1"], key14), compute_ref_scores(["Article 50.1", "Article 50.5"], key14)
    check(alone["loose_found_pct"] == 1.0 and alone["strict_found_pct"] == 0.5 and with_505["strict_found_pct"] == 0.5, "row 14 scoring changed")
    row14_alone, row14_with_505 = 100 * alone["strict_found_pct"], 100 / (1 + with_505["strict_extra_pct"])
    check("16/16" in paper, "Table 7 no longer shows 16/16")

    # ---- 3. legal version -------------------------------------------------------------
    regulation = Counter(str(v) for v in df["Regulation (with version or date)"])
    check(regulation["AI Act (2024/1689, 13 June 2024)"] == 108, "regulation column changed")
    check(rb.JUDGE_SYSTEM_CORRECTNESS.format(regulation_name="SENTINEL") == rb.JUDGE_SYSTEM_CORRECTNESS, "the judge prompt now uses the regulation value")
    for name, prompt in (("correctness judge", rb.JUDGE_SYSTEM_CORRECTNESS), ("tone judge", rb.JUDGE_SYSTEM_TONE), ("baseline", contracts.ANSWER_SYSTEM)):
        check("2026" not in prompt and "2024" not in prompt, f"the {name} prompt now carries a date")
    scope_quote = in_paper("interpreted against the state of affairs as of 1 May 2026")
    omnibus_quote = in_paper("which entered into force on July 27, 2026")
    in_paper("Regulation (EU) 2024/1689 of 13 June 2024")
    check("The evaluation scope is the EU AI Act as of May 1, 2026." in norm(readme), "the README no longer states the scope")

    # ---- 4. judge output is trusted ---------------------------------------------------
    def judge_returning(flags):
        def fake(model, system, messages, response_model, temperature=0.0, tools=None):
            if response_model is rb.JudgeToneResponse:
                return rb.JudgeToneResponse(consideration="x", appropriateness_passed=True, clarity_passed=True)
            return rb.JudgeCorrectnessResponse(criteria=[rb.CriterionJudgeResult(criterion=f"c{i}", consideration="x", passed=f) for i, f in enumerate(flags)])
        return fake

    def evaluate(flags):
        rb.llm_call_structured = judge_returning(flags)
        return rb.evaluate_row(answering_llm_call=lambda history: rb.AnswerResponse(answer="An answer.", references=["Article 6.1"]),
                               regulation="r", question="q", ground_truth_answer="ref answer",
                               correctness_criteria="(1) A (2) B", references="Article 6.1")
    try:
        evaluate([True])
        fail("a short judge list no longer stops the run")
    except IndexError:
        pass
    extra = summarize([{**evaluate([True, True, False]), "row_index": 0}])["metrics"]["Answer correctness (loose)"]["mean"]
    check(round(extra, 1) == 66.7, f"extra judge item now scores {extra}")

    # ---- 5. example questions ---------------------------------------------------------
    for row in (0, 88):
        in_paper(question(row))
    no_items = in_paper("No benchmark items were provided and contestants were not informed of one another.")
    beforehand = in_paper("without having access to the questions beforehand")
    third_example = in_paper("Are AI systems intended for emotion recognition from biometric data always prohibited?")
    extended = [i for i in range(110) if norm(third_example).lower() in norm(question(i)).lower()]
    check(extended == [73] and norm(question(73)) != norm(third_example), f"the third example maps to rows {extended}")

    # ---- 6. short reference answers ---------------------------------------------------
    words = [len(answer(i).split()) for i in range(110)]
    short = sum(1 for w in words if w <= 12)
    check(short == 11, f"{short} reference answers have 12 words or fewer")
    median_words = sorted(words)[54:56]
    check(median_words == [52, 53], f"median reference length changed: {median_words}")
    check(answer(92) == "Yes, high-risk." and answer(88) == "It is not prohibited.", "short reference answers changed")
    check(criteria(88)[1] == "Not high risk per Annex III (no such use case)", "row 88 criterion 2 changed")
    oracle = {e["row_index"]: e for e in json.loads((REPO / "docs/measurements/paper_2611_04546/sample_run_2026-11-23/oracle-easy.judged.json").read_text(encoding="utf-8"))}
    oracle88 = [j["criteria"][1]["passed"] for j in oracle[88]["judgements_correctness"]]
    check(oracle[88]["candidate_answer"] == answer(88) and oracle88 == [False, False, False], "the judged reference answer for row 88 changed")
    conciseness_at_60 = fmean(100 / max(1, 60 / w) for w in words)
    facts["answer_conciseness_if_every_answer_had_60_words"] = round(conciseness_at_60, 1)

    # ---- 7. criteria that fix a phrasing ----------------------------------------------
    check(criteria(78) == ["The provider must do both", "Both must be done immediately"] and refs(78) == ["Article 20.2"], "row 78 changed")
    act202 = in_act("Article 20.2", "immediately investigate the causes")
    act202b = in_act("Article 20.2", "any relevant corrective action taken")
    act202c = in_act("Article 20.2", "the non-compliance")
    act201 = in_act("Article 20.1", "immediately take the necessary corrective actions")
    act201a = in_act("Article 20.1", "which consider or have reason to consider")
    act201b = in_act("Article 20.1", "is not in conformity with this Regulation")
    act821a = in_act("Article 82.1", "complies with this Regulation")
    act821b = in_act("Article 82.1", "nevertheless presents a risk")
    act504a = in_act("Article 50.4", "Deployers of an AI system that generates or manipulates image, audio or video content constituting a deep fake")
    act504b = in_act("Article 50.4", "limited to disclosure of the existence of such generated or manipulated content")
    sample = REPO / "docs/measurements/paper_2611_04546/sample_run_2026-11-23"
    ours74 = [j["criteria"][1]["passed"] for name in ("easy.judged.json", "hard.judged.json")
              for entry in json.loads((sample / name).read_text(encoding="utf-8")) if entry["row_index"] == 74
              for j in entry["judgements_correctness"]]
    check(ours74 == [False] * 6, f"our row 74 judgements changed: {ours74}")
    check("corrective actions to bring" not in norm(get_provision_text("Article 20.2")), "Article 20(2) text changed")
    pharos78 = in_paper("Immediate corrective action is separately triggered only where the system is considered non-compliant.")
    check(criteria(74)[1] == "Still required: other form of disclosure that such content exist (must be unambiguous in the answer)", "row 74 criterion changed")
    preference = in_paper("may partly reflect the annotator's preference")

    # ---- 8. judge prompt wording ------------------------------------------------------
    aspect = in_paper("Provide a consideration/reasoning about each correctness aspect and, afterwards, mark each with pass/fail.")
    in_paper("# Correctness aspects:")
    check("about each correctness criterion and, afterwards, mark each with pass/fail." in rb.JUDGE_SYSTEM_CORRECTNESS, "code judge prompt changed")
    check("# Correctness criteria:" in source, "code judge message changed")
    check("pass/fail.- Evaluate" in rb.JUDGE_SYSTEM_CORRECTNESS, "the bullets are no longer joined")

    # ---- 9. text against tables -------------------------------------------------------
    cells = [line[1:].strip() for line in paper_raw.splitlines() if line.startswith("|")]
    start = next(i for i, c in enumerate(cells) if c == "Mode")
    body = cells[start + 10:start + 10 + 16 * 10]
    table3 = {}
    for k in range(16):
        mode, system, *values = body[k * 10:(k + 1) * 10]
        table3[(mode, system)] = [float(re.match(r"[\d.]+", v).group(0)) for v in values]
    check(len(table3) == 16 and ("Easy", "Antifragile AI") in table3, "Table 3 did not parse")
    easy = sorted(((overall_score(v), s) for (m, s), v in table3.items() if m == "Easy"), reverse=True)
    rank = [s for _, s in easy].index("Antifragile AI") + 1
    check(rank == 5, f"our easy-mode rank from Table 3 is {rank}")
    fourth = in_paper("Antifragile AI ranked fourth in easy mode")
    for text in ("out of 42 judgments (seven systems", "out of 48 (eight systems", "is 14 (seven systems evaluated in two modes)", "out of 16 configurations (eight systems, two modes)"):
        in_paper(text)
    comma = in_paper("References: a comma-separated list of Articles or Annexes")
    ref_cells = [str(v) for v in df["References (Article, Annex)"]]
    check(sum(";" in v for v in ref_cells) == 23 and not any("," in v for v in ref_cells), "reference separators changed")
    facts["easy_overall_from_table3"] = [(s, round(o, 2)) for o, s in easy]

    # ---- 10. reference scores between the individual report and the paper -------------
    tree = ast.parse((REPO / "evals" / "official" / "score_arm.py").read_text(encoding="utf-8"))
    report = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "OFFICIAL":
            for mode_key, mode_val in zip(node.value.keys, node.value.values, strict=True):
                us = next(v for k, v in zip(mode_val.keys, mode_val.values, strict=True) if k.value == "us")
                report[mode_key.value] = [e.value for e in us.args[0].args[1].elts]
    check(set(report) == {"easy", "hard"}, "the individual-report figures were not found")
    baselines = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "OFFICIAL":
            for mode_key, mode_val in zip(node.value.keys, node.value.values, strict=True):
                for k, v in zip(mode_val.keys, mode_val.values, strict=True):
                    if k.value in ("frontier_2026", "baseline_2025"):
                        baselines[(mode_key.value, k.value)] = [e.value for e in v.args[0].args[1].elts]
    names = {"frontier_2026": "gpt-5.5 + web search", "baseline_2025": "search-integrated LLM"}
    for (mode, key), values in baselines.items():
        published = table3[(mode.capitalize(), names[key])]
        check(all(abs(values[i] - published[i]) < 0.05 for i in (0, 1, 2, 6, 7)), f"{key} non-reference axes differ in {mode}")
        check(published[3] - values[3] > 2.5, f"{key} loose reference correctness did not rise in {mode}")
    check(len(baselines) == 4, "the baselines' report figures were not found")
    moved = {}
    for mode in ("easy", "hard"):
        ours = table3[(mode.capitalize(), "Antifragile AI")]
        same = [abs(report[mode][i] - ours[i]) < 0.05 for i in (0, 1, 2, 6, 7)]
        check(all(same), f"non-reference axes differ between report and paper in {mode} mode")
        moved[mode] = [(report[mode][i], ours[i]) for i in (3, 4, 5)]
        check(all(a != b for a, b in moved[mode]), f"reference axes no longer differ in {mode} mode")
    check(moved["easy"] == [(89.4, 92.4), (68.3, 70.8), (50.4, 50.9)] and moved["hard"] == [(89.5, 92.6), (70.7, 72.2), (49.8, 49.9)], f"moved axes: {moved}")

    # ---- 11. strict matching ----------------------------------------------------------
    all_refs = [r for i in range(110) for r in refs(i)]
    heads = sum(1 for r in all_refs if not REFERENCE_RE.match(r.lower()).group("sub"))
    check((len(all_refs), heads) == (128, 40), f"keys: {len(all_refs)} with {heads} heads")
    rule = in_paper("If an expected reference has only a top-level and the expected reference matches it, but includes a sublevel, then strict matching succeeds")
    check(refs(88) == ["Article 5", "Annex III"], "row 88 key changed")
    any_point = compute_ref_scores(["Annex III.5.d", "Article 5.1.d"], [r.lower() for r in refs(88)])
    check(any_point["strict_found_pct"] == 1.0 and any_point["strict_extra_pct"] == 0.0, "an unrelated sub-point no longer satisfies a head")
    check(compute_ref_scores(["Annex III", "Annex III.5"], ["annex iii"])["strict_extra_pct"] == 1.0, "head plus sub-point asymmetry changed")
    check(compute_ref_scores(["Article 6", "Article 6.1"], ["article 6.1"])["strict_extra_pct"] == 0.0, "sub-point plus head asymmetry changed")

    # ---- 12. reproducibility details --------------------------------------------------
    check("`data/2026-05-11-regenold_challenge_v01_01.xlsx`" in readme and rb.INPUT_PATH.parent.name == "ai_act", "README path changed")
    check("githubusercontent.com" in litellm.model_cost_map_url, "litellm no longer fetches its model map remotely")
    config_keys = set(re.findall(r'run_config\["(\w+)"\]|^\s+"(\w+)": ', source[source.index("run_config = {"):source.index("run(\n", source.index("run_config = {"))], flags=re.M))
    config_keys = {a or b for a, b in config_keys}
    check(not {"prompt_sha256", "code_version", "litellm_version"} & config_keys, "run_config now records versions")
    check("reasoning" not in source.replace("candidate_reasoning", "").replace("consideration/reasoning", "").replace("reasoning field", "").replace("reasoning steps", "").replace("reasoning=", "").replace("response.reasoning", "").replace("answer_response.reasoning", ""), "the runner now sets a reasoning effort")

    # ---- render -----------------------------------------------------------------------
    style_source = REPO / "docs" / "reports" / "Appendix-Expert-Review-2026-10-26.html"
    style = re.search(r"<style>(.*?)</style>", style_source.read_text(encoding="utf-8"), re.S).group(1)
    dot = "\\00B7 "  # CSS escape for a middle dot, kept literal: a regex template would read \0 as NUL
    footer = f'@bottom-left{{content:"Antifragile AI {dot} EU AI Act Q&A Benchmark {dot} reproduction notes {dot} {DATE}"'
    style, n = re.subn(r'@bottom-left\{content:"[^"]*"', lambda _match: footer, style)
    check(n == 1, "the page footer rule was not found in the house stylesheet")
    style += (
        "\n  table.obs th:nth-child(1){width:3%} table.obs th:nth-child(2){width:37%} table.obs th:nth-child(3){width:30%}"
        "\n  .panel.src{border:1px solid var(--accent-line);background:var(--accent-bg)} .panel.src .hd{color:var(--accent)}"
        "\n  code{font-family:ui-monospace,Consolas,monospace;font-size:.92em}"
        "\n  @media print{.case{break-before:auto;break-inside:auto;margin:.5rem 0;padding:.7rem .8rem}"
        " .panel,.pt,ul.steps li,tr{break-inside:avoid} h2{margin-top:1rem} ul.steps li{margin:.2rem 0}"
        " h2.sec-answers{break-before:page;margin-top:0}}\n"
    )
    e = html.escape

    def panel(kind: str, head: str, body: str) -> str:
        return f'<div class="panel {kind}"><div class="hd">{e(head)}</div><div class="answer">{body}</div></div>'

    def card(number: int, title: str, pill: tuple[str, str], body: str, reproduce: str) -> str:
        return (f'<div class="case"><div class="case-head"><h3>{number}. {e(title)}</h3>'
                f'<span class="pill {pill[0]}">{e(pill[1])}</span></div>{body}'
                f'<p class="note"><strong>Reproduce:</strong> {reproduce}</p></div>')

    score, edit, design = ("warn", "bears on scores"), ("ok", "editorial"), ("ok", "design remark")
    observations = [
        ("A criterion that contains a paragraph number is split in two", "Row 61 is judged on four criteria where three were written; the corpus total reads 288 for 287.", "Split only on markers at the start of the text or after a space."),
        ("Row 14 expects Article 50.4 where its reference answer follows Article 50(5)", "An answer citing Article 50.1 scores 50 on strict reference correctness for the row, and citing Article 50.5 as well is charged as an extra. Loose is unaffected.", "Replace Article 50.4 with Article 50.5 in the key, or drop Article 50.4."),
        ("The legal version reaches neither the system nor the judge", "An answer on the amended text is marked against criteria written on the earlier one; the released prompts do not say which text applies.", "State the scope date in the prompts and record it with the run."),
        ("The judge's reply is not checked against the list of criteria", "A shorter list stops the run; a longer one changes the denominator.", "Require exactly one result per criterion."),
        ("The three example questions given to contestants are scored items", "Rows 0 and 88 were given to contestants word for word, and row 73 in a shorter form.", "Say so in the paper, or report the challenge figures without the three rows."),
        ("Some reference answers are too short to anchor conciseness", f"{short} reference answers have 12 words or fewer; row 88's omits one of its own criteria.", "Review the shortest reference answers against their criteria."),
        ("Criteria on two rows admit one reading where the text of the Act supports a second", "Rows 74 and 78 can mark down an answer that states a condition found in the Act.", "Review the two criteria against Articles 20 and 50(4)."),
        ("The judge prompt in the code is not the one printed in Appendix A", "It is unclear which wording produced the published scores.", "Align the two, or say which was used."),
        ("The paper's text and its tables disagree in at least three places", "Our easy-mode rank, the denominators around Tables 6 and 7, and the reference separator.", "Correct the text."),
        ("Our reference scores differ between the individual report and Table 3", "Three reference metrics moved; the other five are identical.", "Note the revision, if there was one."),
        ("Strict reference matching accepts any sub-point under an expected head", f"{heads} of the {len(all_refs)} expected references are bare heads; a sub-point with no bearing on the question scores as correct.", "Name the limitation, or key the sub-point where the answer depends on it."),
        ("Three details that affect reproducibility", "A wrong path in the README, model metadata fetched at import, and no code or prompt version in the run record.", "Small fixes to the README and the run record."),
    ]
    kinds = [score] * 7 + [edit, edit, edit, design, design]
    rows_html = "".join(
        f'<tr><td class="num">{i}</td><td>{e(t)}</td><td>{e(effect)}</td><td>{e(fix)}</td></tr>'
        for i, (t, effect, fix) in enumerate(observations, 1))

    tests_sentence = "" if tests_passed is None else f" and the released tests pass ({tests_passed})"
    body = f"""
<header>
  <h1>EU AI Act Q&amp;A Benchmark: reproduction notes</h1>
  <p>We ran the released harness against our system on a seven-row sample in both modes, with a stand-in judge, and read the paper against the released code and data. The runner works as documented{tests_sentence}. The twelve observations below are offered for the benchmark's users and for a next edition. Each can be reproduced from the released repository and the paper, except observation 10, which uses our individual report. Observations 1 to 7 bear on the scores; 8 to 12 are editorial or about design.</p>
</header>
<h2>Observations</h2>
<div class="scroll"><table class="obs">
  <thead><tr><th class="num">#</th><th>Observation</th><th>Effect</th><th>Suggested change</th></tr></thead>
  <tbody>{rows_html}</tbody>
</table></div>
<p class="fine">Sources: the released repository at commit <code>{commit[:7]}</code>, the paper (arXiv:2611.04546v1) and Regulation (EU) 2024/1689 of 13 June 2024, "interpreted against the state of affairs as of 1 May 2026" as the paper puts it. Quotations are verbatim; rows are numbered from 0 as in the runner. The numbers were recomputed by the script that builds this note, which stops if one of them no longer holds.</p>

<h2 class="sec-answers">Observations that bear on the scores</h2>
""" + card(1, observations[0][0], kinds[0], f"""
<p>The runner extracts criteria by splitting on every parenthesised number. A criterion that cites a paragraph in that form is therefore cut at the citation.</p>
<div class="cols">
{panel("src", "Row 61, as written (3 criteria)", e(raw61))}
{panel("before", "Row 61, as sent to the judge (4 criteria)", "<br>".join(f"{i}. {e(c)}" for i, c in enumerate(split61, 1)))}
</div>
<p>The third criterion is counted twice and one half of it is a fragment. Across the workbook the runner counts {total_released} criteria where {total_authored} were written. The mean for Medium questions in Table 4 ({medium_released:.2f}) is this count; the written criteria give {medium_authored:.2f}. The released tests have no case for it: they run the parser only on the first three rows, none of which has a parenthesised number inside a criterion.</p>""",
        "call <code>extract_numbered_correctness_criteria</code> on row 61 of the workbook.") + card(2, observations[1][0], kinds[1], f"""
<p class="q">{e(question(14))}</p>
<div class="cols">
{panel("src", "Row 14, reference answer (expected: Article 50.1; Article 50.4)", e(answer(14)).replace(e(q14), f'<mark class="ev">{e(q14)}</mark>'))}
{panel("after", "Article 50(5)", e(act505))}
</div>
<p>The marked passage of the reference answer follows Article 50(5). Article 50(4), the expected reference, opens: "{e(act504)}" Table 7 lists this row first: at least one expected reference is missed in 16 of 16 system configurations. Under the released scorer an answer citing Article 50.1 alone scores {row14_alone:.0f} on strict reference correctness for the row, and one that also cites Article 50.5 still scores {row14_alone:.0f} and drops to {row14_with_505:.1f} on reference conciseness. A word-overlap screen of the 88 first-sublevel keys against their reference answers singles out this row. It is a screen, not a review of every key.</p>""",
        "compare the reference answer of row 14 with Article 50(4) and 50(5).") + card(3, observations[2][0], kinds[2], f"""
<p>The paper fixes the scope: the Regulation is "{e(scope_quote)}", and the AI Omnibus, "{e(omnibus_quote)}", is out of scope. The workbook carries a column for the regulation and its version (108 rows read "AI Act (2024/1689, 13 June 2024)"). The runner passes that value to the judge prompt, but the prompt has no placeholder for it, so it has no effect. None of the three prompts (correctness judge, tone judge, baseline) names a date, and the question is sent to the system on its own.</p>
<p>The README and the paper state the scope; the released prompts do not. A system evaluated with the released code today, the web-search baseline included, is not told which text to answer on. The effect is on the system side: the judge applies the criteria as written.</p>""",
        "render <code>JUDGE_SYSTEM_CORRECTNESS.format(regulation_name=...)</code>; the argument does not appear in the result.") + card(4, observations[3][0], kinds[3], f"""
<p>The runner reads the judge's verdicts by position. With two criteria sent:</p>
<ul class="steps">
<li>a reply with one verdict raises an <code>IndexError</code> and the run stops, because no row has error handling (completed rows stay saved and a rerun resumes);</li>
<li>a reply with three verdicts (two passed, one failed) is accepted, and loose correctness for the row reads {extra:.1f} where both written criteria passed.</li>
</ul>
<p>The summary script counts whatever the judge returned, so the denominator of answer correctness is set by the judge's reply and not by the workbook.</p>""",
        "call <code>evaluate_row</code> with a judge stub that returns one, then three, verdicts for two criteria.") + card(5, observations[4][0], kinds[4], f"""
<p>Section 4 states: "{e(no_items)}" The conclusion repeats that the challenge ran "{e(beforehand)}". Appendix D lists the three example questions shared with contestants. All three are in the scored workbook, two of them word for word:</p>
<ul class="steps"><li>Row 0: {e(question(0))}</li><li>Row 88: {e(question(88))}</li>
<li>Row 73 is the example "{e(third_example)}" with a lead-in clause and a second sentence added: {e(question(73))}</li></ul>
<p>The paper discloses the three examples; it does not say that they are scored items.</p>""",
        "search the workbook for the three questions of Appendix D.") + card(6, observations[5][0], kinds[5], f"""
<p>Answer conciseness compares each answer with the length of the reference answer. The reference answers have a median of 52.5 words, and {short} of them have 12 words or fewer. Two examples:</p>
<div class="cols">
{panel("src", "Row 92, reference answer (2 words)", e(answer(92)))}
{panel("src", "Row 88, reference answer (4 words)", e(answer(88)))}
</div>
<p>Row 88 has three criteria. The second is "{e(criteria(88)[1])}". The reference answer does not address it, so an answer that addresses the second criterion in a sentence of its own is longer than the reference and is marked down for it. We ran the workbook's own reference answers through the runner on seven rows: row 88's reference answer failed its second criterion in three of three judgements (judge: Claude Sonnet 5.5, standing in for GPT-5.4).</p>
<p>Row 88 also carries the workbook's only optional criterion ("Optional - ignore if not mentioned"), which both correctness metrics count like the others.</p>""",
        "count the words of the <code>Answer</code> column; pass the workbook's answers to the runner as the method.") + card(7, observations[6][0], kinds[6], f"""
<p>The paper notes that the two Annex III questions at the top of Table 6 "{e(preference)}". On two further rows an answer that states a condition found in the Act is marked down.</p>
<p><strong>Row 78.</strong> The criteria are "{e(criteria(78)[0])}" and "{e(criteria(78)[1])}"; the expected reference is Article 20.2 alone. Under Article 20(2), where the system presents a risk within the meaning of Article 79(1) and the provider becomes aware of it, the provider must "{e(act202)}" and inform the market surveillance authorities, including of "{e(act202b)}". The express duty to "{e(act201)}" is in Article 20(1), for providers "{e(act201a)}" that the system "{e(act201b)}". The two will often coincide, and Article 20(2) itself refers to "{e(act202c)}"; but Article 82(1) provides for a system that "{e(act821a)}" and "{e(act821b)}". An answer that ties immediate corrective action to non-conformity therefore has support in the text, and the criterion does not admit it. Table 6 quotes the best-scoring system failing this row with: "{e(pharos78)}" If "both" is intended, Article 20.1 would belong in the key.</p>
<p><strong>Row 74.</strong> The second criterion is "{e(criteria(74)[1])}". Article 50(4) places the disclosure duty on "{e(act504a)}"; for an evidently artistic work it is "{e(act504b)}". The question does not say that the audio is a deep fake, and neither the reference answer nor the criterion mentions the condition. An answer that makes the remaining duty conditional on it can be judged ambiguous: ours was, in six of six judgements by the stand-in judge, on an answer that also raised who counts as a deployer. The provider's machine-readable marking duty in Article 50(2) is separate and is not what the criterion tests.</p>""",
        "read rows 74 and 78 against Articles 20(1), 20(2) and 50(4).") + """
<h2>Paper, code and design</h2>
""" + card(8, observations[7][0], kinds[7], f"""
<p>Appendix A prints the correctness prompt with the word "aspect": "{e(aspect)}" The released code says "criterion" and "criteria" in the same sentences, and heads the list <code># Correctness criteria:</code> where the paper prints <code># Correctness aspects:</code>. In the code the four instructions are also joined without line breaks ("pass/fail.- Evaluate the substance"). The tone prompt and the baseline prompt match the paper.</p>""",
        "compare <code>JUDGE_SYSTEM_CORRECTNESS</code> with Appendix A.") + card(9, observations[8][0], kinds[8], f"""
<ul class="steps">
<li>Section 5 says "{e(fourth)}". The geometric mean of our Table 3 row places us fifth of eight systems in easy mode ({", ".join(f"{e(s)} {o:.1f}" for o, s in easy[:5])}), and third of the five contestants.</li>
<li>The text introducing Table 6 counts "out of 42 judgments (seven systems"; the table counts out of 48, for eight systems. The text introducing Table 7 gives 14 answers per question; the table counts out of 16.</li>
<li>Section 3.2 describes "{e(comma.split(": ", 1)[1])}". The workbook, Table 1 and the runner use semicolons.</li>
</ul>""",
        "apply the summary script's overall formula to the rows of Table 3.") + card(10, observations[9][0], kinds[9], f"""
<p>Our individual report of 25 August 2026 and Table 3 agree to one decimal on answer correctness (loose and strict), answer conciseness, tone and speed, in both modes. The three reference metrics differ:</p>
<div class="scroll"><table><thead><tr><th>Metric</th><th class="num">Easy, report</th><th class="num">Easy, Table 3</th><th class="num">Hard, report</th><th class="num">Hard, Table 3</th></tr></thead><tbody>
{"".join(f'<tr><td>{name}</td><td class="num">{moved["easy"][i][0]}</td><td class="num">{moved["easy"][i][1]}</td><td class="num">{moved["hard"][i][0]}</td><td class="num">{moved["hard"][i][1]}</td></tr>' for i, name in enumerate(("Reference correctness, loose", "Reference correctness, strict", "Reference conciseness")))}
</tbody></table></div>
<p>The two baselines shown in our report moved in the same way: their other five metrics are identical and loose reference correctness is about three points higher in Table 3. This is consistent with a change to the reference scoring or to the expected references between the report and the paper, which the paper does not mention.</p>""",
        "compare the individual report with our row of Table 3.") + card(11, observations[10][0], kinds[10], f"""
<p>The paper states the rule: "{e(rule)}". {heads} of the {len(all_refs)} expected references are bare Articles or Annexes, so for those keys strict and loose matching coincide. Row 88 expects <code>Article 5; Annex III</code>. An answer that cites <code>Annex III.5.d</code> (emergency calls, dispatch and emergency patient triage) and <code>Article 5.1.d</code> (predicting a person's risk of offending solely from profiling), neither of which concerns transcription, receives full strict credit and no penalty for extra references; our own system has cited both, alongside other references.</p>
<p>The treatment of extras is also asymmetric. Citing <code>Annex III</code> and <code>Annex III.5</code> when <code>Annex III</code> is expected halves reference conciseness for the row. Citing <code>Article 6</code> and <code>Article 6.1</code> when <code>Article 6.1</code> is expected costs nothing.</p>""",
        "call <code>compute_ref_scores</code> with the reference lists above.") + card(12, observations[11][0], kinds[11], """
<ul class="steps">
<li>The README gives the workbook's path as <code>data/2026-05-11-regenold_challenge_v01_01.xlsx</code>; the file is in <code>data/ai_act/</code>.</li>
<li>The model library is pinned, but at import it downloads its model metadata from the main branch of its repository unless <code>LITELLM_LOCAL_MODEL_COST_MAP</code> is set, so the pin does not fix that input.</li>
<li>The run record stores the judge model, the judge settings and the data hashes. It does not store the version of the code or of the prompts, and the runner sends no reasoning setting to the judge, so the provider's default applies unrecorded. A resumed file can mix rows produced by different versions.</li>
</ul>""",
        "read the README, <code>litellm.model_cost_map_url</code> and the <code>run_config</code> block of the runner.") + """
<h2>Limits of this note</h2>
<ul class="steps">
<li>This is not an audit of all 110 keys and criteria. Observations 2 and 7 come from targeted checks; other rows may deserve the same reading.</li>
<li>The readings of Articles 20 and 50 in observation 7 are ours.</li>
<li>Two statements rest on judged runs: the reference answer of row 88 in observation 6 and our answer to row 74 in observation 7. The judge was Claude Sonnet 5.5, not GPT-5.4, on seven rows; its prompt carried an added instruction to reply in JSON and the temperature setting was not applied. Observation 10 uses our individual report. The rest is deterministic.</li>
</ul>
<h2>Three questions</h2>
<ul class="steps">
<li>Which wording of the correctness prompt produced the published scores: Appendix A's or the released code's?</li>
<li>Were the reference scoring or the expected references revised between the individual reports and the paper? If so, could contestants receive their per-question reference results under the published version?</li>
<li>If the authors agree that row 14's key should read Article 50.1; Article 50.5, will the published reference scores be recomputed?</li>
</ul>
"""
    document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>EU AI Act Q&amp;A Benchmark: reproduction notes</title>
<style>{style}</style></head>
<body><div class="wrap">{body}
<p class="fine">Antifragile AI, {DATE}.</p>
</div></body></html>
"""
    for word in INTERNALS:
        check(word not in document, f"internal name in the document: {word}")
    args.out.write_text(document, encoding="utf-8")
    if args.artifact_out:
        search = ("Reproduction notes on a public question-answering benchmark for the EU AI Act: twelve numbered observations "
                  "about its released code, data and paper, each with evidence and a suggested change. A text document with one "
                  "summary table and short evidence cards, to read and share.")
        meta = f'</title>\n<meta name="claude:search" content="{search}">'
        hosted = document.replace("<!doctype html>", "<!DOCTYPE html>", 1).replace("</title>", meta, 1)
        args.artifact_out.parent.mkdir(parents=True, exist_ok=True)
        args.artifact_out.write_text(hosted, encoding="utf-8")
    facts.update({"criteria_released": total_released, "criteria_authored": total_authored, "short_reference_answers": short,
                  "keys": len(all_refs), "head_keys": heads, "our_easy_rank_table3": rank, "moved_reference_axes": moved})
    (HERE / "followup_facts.json").write_text(json.dumps(facts, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {args.out} ({len(document)} chars); facts in {HERE / 'followup_facts.json'}")


if __name__ == "__main__":
    main()
