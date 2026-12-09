# Released regenold benchmark (arXiv:2611.04546): code review and sample run

Date: 23 November 2026. Benchmark: [`regenold-GmbH/eu-ai-act-benchmark-2026`](https://github.com/regenold-GmbH/eu-ai-act-benchmark-2026/tree/033e98fdfb6befc0be442c2d26f9851882d9cd80) at `033e98f` (2026-11-04; its only commits are "release" and "updated arxiv info"). Paper: [v1](https://arxiv.org/html/2611.04546v1), 3 November 2026, no later version. Local service: this checkout, `main` at `a119f637`, which was three commits behind production (`7c0e2247`) on that day; see the addendum of 8 December 2026 at the end.

**Verdict.** The released harness runs end to end against this service, judge included (Claude Sonnet 5.5 standing in for GPT-5.4), and its own test suite passes (46/46). It has one parser defect that corrupts a criterion, it trusts the judge's output shape, and it never tells either the answering system or the judge which legal version is in scope. The paper diverges from its code and data in five places that can be checked. The larger consequence is for this repo: local "official" scoring still uses a reconstructed key that matches the released one on 47 of 110 reference sets, so no local official-board delta since R388 is a benchmark number.

This builds on `2026-11-04-benchmark-deep-dive.md` and its three audits. Findings already recorded there are cited, not repeated, unless new evidence changes them.

## What was run

- **Environment.** `uv sync --frozen --extra rag` (CPython 3.13.9, litellm 1.83.0, pandas 3.0.2). Released tests: 46 passed.
- **Service.** This checkout on code defaults plus credentials: `launch_local_service.py` reads only credential keys from `.env`, sets `REGENOLD_SKIP_DOTENV=1` so the 30 `REGENOLD_*` flags in `.env` stay out (the R330 regime, closest to Railway), dials the local Claude Max wrapper directly (`claude-opus-5-5`) and pins `NEO4J_AUTO_SEED=0`. Transport counters after the run: 19 primary attempts, 19 ok, 0 fallback.
- **Runner.** The released `run_benchmark.main()`, unchanged, driven by `run_released_runner.py`, which replaces only the judge transport. `regenold_adapter.py` implements the runner's `answer(history)` contract by POSTing the history to our wire endpoint.
- **Sample.** `random.Random(20261123)` drew rows 20, 64, 74, 84 and 98; rows 61 and 88 were added for findings 1 and 6. Easy and hard mode, `--no_judgements 3 --judge_temperature 0.1` as the README recommends. 21 service calls.
- **Judge: Claude Sonnet 5.5 through the local wrapper, a substitute for GPT-5.4.** The paper's judge is not available on this account (the repo's `OPENAI_API_KEY` is a 5-character placeholder). The Bedrock client was tried first, but the `.env` Bedrock key is expired: the catalog call and all six Claude models probed return `Authentication failed: Please make sure your API Key is valid.` (`api_key_invalid_403`). Answers were collected first with `--judge deferred`, which records every judge request verbatim, then judged with `--rejudge` through the released `evaluate_row` (a dry run reproduced every deterministic field byte for byte). Measured wrapper behaviour for `claude-sonnet-5-5` sets three deviations, all recorded in each row's `run_config`:
  - the system prompt is delivered, so it stays in the system slot;
  - `response_format` is ignored (prose comes back), so a JSON-only instruction with the runner's schema is appended to the system prompt; the user message is the runner's, unchanged;
  - `temperature` is not forwarded, and Sonnet 5.5 rejects non-default sampling, so the three repeats ran at default sampling instead of 0.1.

  126 judge calls, 0 retries or parse failures, all served by `claude-sonnet-5-5`.

Two problems on this machine, not in the benchmark: Avast HTTPS scanning re-signs TLS, which Python's `certifi` rejects, and Avast's `SSLKEYLOGFILE` value crashes uv's Python 3.13 silently on `import litellm`. The workaround (a CA bundle with the Avast root, `SSLKEYLOGFILE` unset) keeps verification on.

### Sample results

Released `summarize_results.py`; judged axes are means over three repeats with [min, max]. Seven rows, two of them chosen deliberately, with a substitute judge: a smoke test, not a measurement, and not comparable to the paper's Table 3. The oracle row answers with the workbook's own reference answers and references.

| Run | Ans. corr. L | Ans. corr. S | Ans. conc. | Ref. corr. L | Ref. corr. S | Ref. conc. | Tone | Speed | Overall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 90.2 [88.2–94.1] | 76.2 [71.4–85.7] | 39.9 | 96.4 | 85.7 | 51.2 | 95.2 [85.7–100] | 77.1 | 73.5 [73.1–74.0] |
| Hard | 94.1 | 85.7 | 40.1 | 96.4 | 85.7 | 54.1 | 100.0 | 82.3 | 76.6 |
| Oracle (easy) | 94.1 | 85.7 | 100.0 | 100.0 | 100.0 | 100.0 | 71.4 [57.1–85.7] | 100.0 | 93.3 [90.8–95.5] |

Median latency: easy 22.8 s, hard 18.4 s. Our `published_2026` summarizer (`evals/official/rubric.py:summarize_published_runs`) reproduces the released summarizer exactly on all three files (largest difference 0.000000 on every metric and the overall).

## Findings in the released benchmark

### 1. The criteria parser splits a criterion at any parenthesised number

`src/run_benchmark.py:103` splits on every `\(\d+\)`. Row 61's third criterion, "If risk as per Art 79(1): immediately inform provider or importer and competent authorities", reaches the judge as two items, "3. If risk as per Art 79" and "4. immediately inform provider or importer and competent authorities" (recorded in `easy.deferred.json.judge_requests.jsonl`). One authored criterion counts twice in loose correctness, strict correctness needs a fragment to pass, and the corpus total becomes 288 instead of 287. The paper inherits it: Table 4's Medium mean of 2.76 criteria is 160/58, and the authored count gives 159/58 = 2.74. Only row 61 is affected today, but any future criterion that writes "Article 6(1)" will be too. No released test covers the parser.

Fix: split only on markers at the start of the string or after whitespace, `(?:^|\s)\((\d+)\)\s*`, and add a test.

### 2. The judge's output shape decides the denominator

Verified with fixed judge outputs (`released_harness_probe.json`):

- **Fewer items than criteria.** `run_benchmark.py:278` raises `IndexError` and the whole run stops. No row has error handling, and the `"error"` count at `:463` is never set.
- **More items.** The summarizer counts whatever the judge returned (`summarize_results.py:43`): two criteria judged as three items give loose correctness 66.7 instead of 100.
- **Empty list in a saved row.** The row leaves both correctness denominators: strict 50 becomes 100. The runner itself would have crashed first, so this reaches only files assembled or merged outside it.

The 2026-11-04 review found the extra-item and uneven-repeat variants; the crash and the empty-list exclusion are new here. Fix: require exactly one result per extracted criterion, matched by index, and retry or mark the row invalid otherwise.

### 3. Neither the answering system nor the judge is told the legal version

The workbook has a `Regulation (with version or date)` column: 108 rows read "AI Act (2024/1689, 13 June 2024)", row 23 holds an EC FAQ URL, and row 31 is blank. The runner passes the value to `JUDGE_SYSTEM_CORRECTNESS.format(regulation_name=...)`, but that string is an f-string with no placeholder, so `.format` does nothing (the rendered prompt was captured). The answering history carries only the question, and `ANSWER_SYSTEM` says "EU AI Act" with no date. The paper scopes the benchmark to 1 May 2026 and excludes the AI Omnibus, "which entered into force on July 27, 2026" (§3.1). A system run on the released code today, the web-search baseline included, is never told to answer as of 1 May 2026, and the judge gets no date either.

Fix: state the scope date in the question contract and in the judge prompt, and record it in `run_config`.

### 4. The released judge prompt is not the one printed in the paper

Appendix A prints "each correctness aspect", "unless stated otherwise in the aspect", "NEVER question the correctness aspects themselves" and the header `# Correctness aspects:`. The code says criterion/criteria and `# Correctness criteria:` (`run_benchmark.py:125-133`, `:258`). It also joins its bullets without line breaks ("...mark each with pass/fail.- Evaluate the substance..."). The paper does not say which wording produced the published scores. The tone and baseline prompts match the paper.

Capturing the official path's request against a local stand-in for the OpenAI API (`judge_wire_capture.py`) shows `temperature: 0.1`, strict JSON-schema output and no `reasoning` setting. GPT-5.4 therefore runs at OpenAI's default reasoning effort, and `run_config` does not record it.

### 5. The three published example questions are scored items

§4 says "No benchmark items were provided". Appendix D lists the three example questions shared with contestants, and two of them are verbatim workbook rows: row 0 (technical documentation and hardware specifications) and row 88 (doctor–patient transcription). The third example, on emotion recognition, is row 73 with a second sentence added (corrected 8 December 2026: this review first said it was not in the set; a substring check found it). Every contestant could see 3 of the 110 scored items in advance, two of them word for word.

### 6. Some reference answers are too short to serve as a conciseness yardstick

Answer conciseness is `100 / max(1, w / w*)` against the reference answer. Eleven reference answers have 12 words or fewer: row 92's is "Yes, high-risk." (2 words), row 88's "It is not prohibited." (4 words). Row 88's reference answer omits its own mandatory criterion 2, "Not high risk per Annex III (no such use case)", so an answer that satisfies the criteria cannot also score well on conciseness; ours scored 4.6. Row 88 also carries the workbook's only "Optional - ignore if not mentioned" criterion, which both correctness denominators count as mandatory.

The judged oracle run (`oracle_adapter.py`: the workbook's own answers and references as the method) confirms it. Row 88's reference answer fails criterion 2 in all three repeats; the judge noted that it "says nothing about Annex III or high-risk status". The same terse reference answers also fail the benchmark's own tone axis on clarity: row 84 in 3 of 3 repeats ("or at least not in a direct manner" is vague), row 98 in 2 of 3 ("No, there are no such obligations." has no antecedent) and row 88 in 1 of 3. On these 7 rows the yardstick answers score 85.7 on strict correctness and 71.4 on tone. This is a substitute judge on 7 rows; a full oracle pass with GPT-5.4 would show how widespread it is.

### 7. Strict reference correctness cannot see a wrong sub-point under an expected head

By design (§3.3), any sub-point satisfies an expected bare head, and 40 of the 128 expected references are bare heads. In the sample, row 88 (expected `Article 5; Annex III`) earned full strict credit for `Annex III.5.d` (emergency-call triage) and `Article 5.1.d` (predictive policing) in easy mode, and for `Annex III.5.c` (health-insurance pricing) in hard mode. All three are wrong for a transcription question. The paper lists actual citation support as unmeasured; this is a concrete case.

A related asymmetry: adding a sub-point next to an expected head halves reference conciseness (`Annex III` plus `Annex III.5` scores 50), while adding a head next to an expected sub-point is free.

### 8. The paper's text and its tables disagree in three places

- §5 says "Antifragile AI ranked fourth in easy mode". Recomputing the geometric mean from Table 3 places it 5th of 8 systems (75.83, behind Pharos 91.66, Ansvar 86.62, gpt-5.5 + rag 84.24 and gpt-5.5 + web search 82.62), or 3rd of 5 contestants. The hard-minus-easy deltas the text quotes do reproduce: −0.15, −0.35, +5.05 and +1.04, against +5.06 and +1.05 after rounding.
- §3.2 calls the references "a comma-separated list". The workbook, Table 1 and the code all use semicolons.
- Table 3's reference axes for Antifragile differ from our copy of the private August report (easy RefL 89.4→92.4, RefS 68.3→70.8, RefConc 50.4→50.9; hard 89.5→92.6, 70.7→72.2, 49.8→49.9), while the other five axes match to 0.1. The reference scorer was revised after contestants received their reports, and the paper does not say so. Our overall moves from 75.1 to 75.8 (easy) and from 73.4 to 73.9 (hard).

### 9. Smaller items

- The README points to `data/2026-05-11-regenold_challenge_v01_01.xlsx`; the file is in `data/ai_act/`.
- litellm is pinned at 1.83.0, but it downloads its model map from GitHub `main` at import unless `LITELLM_LOCAL_MODEL_COST_MAP=True`. The pin does not freeze that.
- `run_config` records no code, prompt or litellm version, so a corrected parser or prompt would mix silently with old rows in a resumed file.
- An empty answer scores 100 on answer conciseness, and markdown markers count as words.
- A trailing period ("Article 6.") voids a citation entirely.

### Checked and correct

- The hard-mode history (18 messages) and the pushback printed in Appendix B match the code and the JSON fixture exactly.
- The §3.3 formulas match `ref_scoring.py` and `summarize_results.py`.
- All 128 expected references parse and score 100 on all three reference axes against themselves; no row lists a parent with its own child; the workbook contains no replacement characters.
- No row has more than five criteria, as the paper states.

## Findings for this repository

### A. Local "official" scores use the wrong key

`evals/official/score_arm.py:36` and four retrieval sweeps (`ontology_coverage.py`, `emit_sweep.py`, `field_weight_sweep.py`, `unit_grain.py`) load the reconstructed `docs/measurements/r388/official_gold_n110.jsonl`. Compared with the released workbook:

| | Reconstructed (r388) | Released |
| --- | ---: | ---: |
| Expected-reference sets identical | 47 / 110 rows | |
| Reconstructed key scored against the released key (released scorer) | RefL 78.1, RefS 77.6, RefConc 93.2 | 100 |
| References deeper than the first sublevel | 22 | 0 (40 heads, 88 first-sublevel) |
| Criteria | 376 (same count on 31 rows) | 288 |
| Mean reference-answer length | 98.5 words | 63.6 words |

The default rubric profile is still `r391_report`. Official-board numbers since R388 were therefore scored with a different key and different formulas, including R423's overall gain and the Ref Strict gains claimed for R429 and R431. Longer reference answers also inflate local answer conciseness. Because the released key stops at the first sublevel and the released scorer truncates predictions to it, the level-2 grain rewrites of R425, R429 and R431 cannot move the official score unless they also change the first sublevel.

Fix: score with the released annotations and `src/ref_scoring.py`/`summarize_results.py`, or with the `published_2026` profile fed the released workbook; keep `r391_report` and the r388 key for historical comparison only. The formulas are already right: `summarize_published_runs` reproduces the released summarizer exactly on the three judged files of this run. Only the key is wrong.

### B. The default hard-mode stimulus is still reconstructed

`evals/regenold/hard_preamble.py:112` sets `DEFAULT_MODE = MODE_FIXED`, the reconstructed dialogue. The `published` profile matches the release exactly (history and pushback captured from the released runner and compared), but it is opt-in.

### C. What the sample shows about our answers

Single rows, so these are leads for follow-up rather than measurements:

- The curated route for row 74 (Q74) answers in 255 words against a 58-word reference and cites 5 references against 1 expected: answer conciseness 22.7, reference conciseness 20. It also fails its key criterion, "Still required: other form of disclosure that such content exist (must be unambiguous in the answer)", in all six judgements across easy and hard. The answer opens with "Making AI-generated audio does not by itself put a marking duty on the person who made it", invokes the personal non-professional exemption, and makes the remaining disclosure duty conditional on the audio being a deep fake; the judge reads that as not unambiguous. This is the Q74 defect the August report flagged, still present on the curated route.
- Row 64 cites `Article 5.6` (annual reporting on real-time biometric identification) for a question about fine tiers, apparently a grain-deepener mis-pick. The released scorer counts it as one extra.
- In hard mode, row 84 moved from the expected `Article 6.1` to `Article 6.2` after the pushback and dropped `Annex III`.

## Reproducing the judged run

Paths relative to `docs/measurements/paper_2611_04546/sample_run_2026-11-23/`. The driver and adapters run with the benchmark's venv; `cross_check.py` runs with this repo's venv.

```bash
python run_released_runner.py --benchmark <clone> --judge wrapper:claude-sonnet-5-5 --rejudge easy.deferred.json -- --output easy.judged.json
python run_released_runner.py --benchmark <clone> --judge wrapper:claude-sonnet-5-5 --rejudge hard.deferred.json -- --output hard.judged.json
python run_released_runner.py --benchmark <clone> --judge wrapper:claude-sonnet-5-5 -- --method oracle_adapter:answer --specific_rows 20 61 64 74 84 88 98 --no_judgements 3 --judge_temperature 0.1 --output oracle-easy.judged.json
REGENOLD_SKIP_DOTENV=1 python cross_check.py <clone> easy.judged.json hard.judged.json oracle-easy.judged.json
```

`--judge bedrock:<model>` routes the same calls through this repo's Bedrock client instead, with the temperature applied and a forced Converse tool for the schema, once the `.env` key is re-minted (`bedrock_probe.py` lists the invocable models). Never summarize a `*.deferred.json` file: its judged axes are placeholders (`run_config.judge_model` reads `deferred/none`).

## Artefacts

`docs/measurements/paper_2611_04546/sample_run_2026-11-23/`: `launch_local_service.py`, `regenold_adapter.py`, `oracle_adapter.py`, `run_released_runner.py`, `cross_check.py`, `deterministic_axes.py`, `released_harness_probe.{py,json}`, `workbook_audit.py`, `judge_wire_capture.py`, `bedrock_probe.py`; the answer runs `{easy,hard}.deferred.json` with their judge-request logs and adapter sidecars (raw service responses with wall times); the judged files `{easy,hard,oracle-easy}.judged.json` with per-call judge logs.

## Addendum, 8 December 2026

**The sample ran on a stale checkout.** Local `main` was at `a119f637`; `origin/main` and production were at `7c0e2247` (R474's audit of the R473 work, then the partner-key change). The released harness, the workbook and the paper are unaffected. The sample figures describe `a119f637`, not production. Findings A and B were re-checked on `7c0e2247` and still hold: `evals/official/score_arm.py:36` loads the r388 key and `hard_preamble.DEFAULT_MODE` is `fixed`. R474 records that `published_2026` is deliberately left unwired until `score_arm`, its sidecar and `paired_ab` thread it together, so finding A's fix is that threading plus the released key.

R474 also left one question open: offline, the released dialogue makes the references collapse to a near-constant list. In this run the released dialogue reached live Stage-2 on seven rows and the reference axes matched easy mode (96.4 loose, 85.7 strict in both). Seven rows on the stale commit do not settle it, but they do not show the collapse.

**More findings in the released benchmark and paper.**

- **Row 14's key names the wrong paragraph.** The question asks what the Act requires of AI systems that interact directly with natural persons. The expected references are `Article 50.1; Article 50.4`. The reference answer says persons must be informed "at the latest at the time of first interaction or exposure, in a clear and distinguishable manner (also conforming to accessibility requirements)", which is Article 50(5): "The information referred to in paragraphs 1 to 4 shall be provided to the natural persons concerned in a clear and distinguishable manner at the latest at the time of the first interaction or exposure." Article 50(4) is the deep-fake duty of deployers. The paper's Table 7 lists this row first: 16 of 16 configurations miss an expected reference. A lexical check of every first-sublevel key against its reference answer flags this row alone; its two other flags were false alarms checked by hand.
- **The text around Tables 6 and 7 uses different denominators from the tables.** The text says "out of 42 judgments (seven systems...)" and "14 (seven systems evaluated in two modes)"; the captions and cells use 48 and 16 (eight systems).
- **The conclusion repeats the claim that contestants had no access to the questions** ("without having access to the questions beforehand"), which Appendix D contradicts for rows 0, 73 and 88 (finding 5, as corrected).
- **Some criteria reward a fixed phrasing over a defensible reading.** The paper says so itself for the two Annex III rows ("may partly reflect the annotator's preference"). Row 78 is a further case: the key requires "both, immediately" and cites `Article 20.2`, while Article 20(2) requires the provider to "immediately investigate the causes" and inform the authorities, and the duty to "immediately take the necessary corrective actions" sits in Article 20(1) for a system the provider considers non-conforming. Table 6 shows the top system failing this row with an answer that follows that split.

**Our length targets were calibrated on the wrong reference answers.** Running our own length estimator over the 110 released questions:

| Group | n | Released reference, median words | Stated in our Stage-2 contract |
| --- | ---: | ---: | ---: |
| Yes/no questions | 31 | 34 | 120 |
| Open questions, one question mark | 61 | 55 | 120 |
| Open questions, several | 18 | 95 | 120 |
| Scenario questions | 12 | 36.5 | 120, ceiling 180 |

The two rows that made R423.1 raise the no-signal floor to 650 characters (`rg_010`, `rg_106`) each have one released criterion and reference answers of 15 and 33 words. If replies land at 1.3 times the stated target, the shipped targets project to 39.8 on the released answer-conciseness formula; the seven-row sample measured 39.9.

`REGENOLD_NEED_TARGET_PROFILE=released` (R475, default unchanged) states each group's own median. It projects to about 68 at the same overshoot. That is a projection: the paired A/B in `docs/measurements/r475/PROTOCOL.md` has not run, because the wrapper's CLI sign-in expired again and the local Bedrock key is still dead.
