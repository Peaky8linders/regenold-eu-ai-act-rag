# R480 — the evidence gaps behind released rows 58 and 65; the reply to regenold

19 to 21 December 2026. Branch `fix/r480-evidence-gaps`.

## 1. Diagnosis (live captures, `capture_prompts.py --live`)

* **R479's row 58 diagnosis was wrong in part.** It came from offline captures. Live, the "fair gender
  and geographical representation" sentence IS in the dispatched message, in both forms the message
  takes: about 17,500 chars when the Stage-0 classifier answers (Article 68 in full through the graph
  block) and about 58,000 when it does not (only the tail of sub-point 68(2)(c); 68(3)(b) to (d) missing).
* **Row 65 is confirmed live.** Nothing from Annex VIII is sent, and the Article 71 excerpt holds
  paragraphs 1, 2 and 5: not 3 (deployers) and not 6 (the Commission is the controller).
* **Shared cause:** `select_relevant_paragraphs` ranks by raw shared words and packs whole paragraphs
  into 1,200 chars, so what fits beats what is asked.
* **The classifier's Groq key allows 100 requests a day** (`openai/gpt-oss-120b`). Past that,
  `classify_intent` falls back to a wrapper call with a 3.5 s timeout that three of three calls exceeded.
  Both arms of a comparison must run under the same classifier state.
* **The replay** (`replay_prompts.py`, `replay_summary.py`, word patterns, not the judge) pointed at
  Article 68 in full for row 58 and at Annex VIII plus an instruction to state its content for row 65.

## 2. What changed (both switches in `_engine_cache_key`)

* `REGENOLD_LEAD_PROVISION_FULL` (**default OFF**, allow-list, after section 4): the first retrieved provision is quoted whole (at most 3,200 chars)
  when the question is open and asks two or more things (`ask_shape`; an opening "And" is not a second
  ask; a pushback reads the re-asked question after "Target inquiry to answer:").
* `REGENOLD_LONG_ANNEX_TEXT` (**default ON**, deny-list; `app/engines/annex_content.py`): a question that asks what the EU database
  or registration contains gets the whole of Annex VIII (3,886 chars), a label saying that naming its
  Sections does not state their content, and a closing CONTENT TO STATE clause. Read ask by ask: the
  ask for content must name the database or registration, or point back to it from a later ask
  ("What is the EU database, and what does it include?"). Not for personal data (Article 71(5)), what
  customers or workers must be told, or testing in real-world conditions (Annex IX). The instruction is
  given only when the annex text is shown (among the first four annex rows, law text on).
* Citation focus rule B (`citation_focus.py`): a referring provision the answer never names cannot drop
  a provision the answer names. Articles 49(1) and 26(8) refer to Article 71, so rule B dropped
  `Article 71.6` and rule D then dropped them as unnamed: 2 of the 6 new answers to row 65 shipped
  `Annex VIII` alone. Replay over 279 recorded generated answers
  (`named_referrer_replay.py <clone> recorded`): 2 changed, both row 34 (`Article 79.2` kept beside
  `Article 80.2`), reference conciseness 83.75 -> 83.39, found unchanged. Accepted (operator, 20 December).

Withdrawn: an article-level mutual-reference guard in rule B (2 of 279 recorded answers worse, none better;
an earlier "0 of 328 changed" replay ran where the route could not be imported, so it never exercised
the rule).

## 3. Reach and review

* **Reach** (`blast_radius.py`, `blast_radius.json`, final code, each switch alone): released, of 78
  generated messages, lead 48, 58, 65, 94 and annex 36, 65; pool, of 265, lead p117, p351, p386 and annex
  p351. As shipped (annex only): rows 36 and 65, and p351.
* **The five released messages were byte-identical** before and after the review fixes, so the live
  answers below stay valid.
* **Independent review** (both switches off: byte-identical on 106 requests). Found and fixed: the
  multi-part merge (`_merge_graph_context`) dropped the annex found for one part; the annex rule matched
  a content word and the database in different asks ("What must the technical documentation contain and
  who has to register ..."); the instruction could go out without the text; a pushback "Are you sure?"
  was read instead of the re-asked question. 74 tests in `tests/test_r480_evidence_gaps.py`.
* **Fresh wordings** (`annex_wordings.py`, labels written before the first run, rule not changed
  afterwards): 17 of 20 read right. Misses: "What does a registration in the EU database consist of?"
  (should fire), "Must the EU declaration of conformity be registered, and what does it contain?" and
  "What information does a notified body enter in its register of certificates?" (should not).

## 4. Live comparison (`live_pairs.py`, `run_judge.sh`)

Old and new version alternating per question; rows 58 and 65 six times each, rows 36, 48 and 94 three
times; judged with the released runner's `evaluate_row`, `wrapper:claude-sonnet-5-5`, one judgement.
Decision rule written before the draws: a switch stays on only if its target row passes every criterion
more often with it on, and rows 36, 48 and 94 fail no more criteria.

Passed every criterion (`live_pairs.py summary`):

| row | old (both off) | both on | annex only (shipped) |
| :--- | ---: | ---: | ---: |
| 58 | 6 / 6 | 6 / 6 | — |
| 65 | 0 / 6 | 5 / 6 | 5 / 6 |
| 36 | 3 / 3 | 3 / 3 | — |
| 48 | 3 / 3 | 3 / 3 | — |
| 94 | 3 / 3 (tone 2 / 3) | 3 / 3 (tone 3 / 3) | — |

* **Lead switch: OFF.** Its target, row 58, passed 6 of 6 either way, so under the rule it does not ship
  (`_lead_provision_full_enabled` is now allow-list, default off). The row 58 failure in R479 was most
  likely draw-to-draw variation: 12 of 12 later answers passed. It also cost reference conciseness on row
  48 (100 -> 83.3, a second paragraph of Article 95 cited).
* **Annex switch: ON.** Row 65 0 of 6 -> 5 of 6 with the annex alone (Fisher exact p = 0.015), the same as
  with both. The two remaining misses are one criterion each (Annex III scope wording; deployer info). The
  `annex` arm was drawn after the rule-B fix: Article 71 cited in 6 of 6 (reference found 100 against 67
  in the earlier `on` arm); it cites `Annex III` beside Annex VIII in 3 of 6 (reference conciseness 41.7).
* The `annex` arm was added after the first result (21 December), to separate the two switches on row 65;
  it is recorded as such in `live_pairs.py`.

⚠ **The judge service hit the account's 5-hour limit** mid-grading (20 December, 18:39) and its own
fallback tries Gemini. Every saved grade was checked: `model_served` is `claude-sonnet-5-5` on all of
them; the failed calls saved nothing.

Full suite with the gitignored official data present, before the lead switch went off: **10,662 passed,
27 skipped, 0 failed**. After it, on the final code: **10,663 passed, 27 skipped, 0 failed**.

## 5. The reply to regenold

`build_reply.py` writes `docs/reports/Reply-to-regenold-2026-12-21.html` (the letter, two pages) and
`docs/reports/Benchmark-Reproduction-Notes-2026-12-21.html` (20 observations, our misreadings, results;
the PDFs, printed with headless Edge `--print-to-pdf --no-pdf-header-footer`, are gitignored).
It reruns `../r477/build_report.py`, which re-asserts observations 1 to 19 against the released repository
(`033e98f`, unchanged on 21 December) and the paper (arXiv 2611.04546 v1, unchanged), adds observation 20
(each system is scored on one answer per question; the published ranges cover the judge only), and stops
on any quotation that is not verbatim or figure that does not recompute. `live_text.py` writes the
sentences about section 4 from the counts. An independent fact-check of the letter found no wrong number
and 16 wording points; all were applied (notably: the 75.8 overall and our fifth place are in Figure 3,
not Table 3; row 68 scores 0 on reference correctness only; "we repaired the faults" overstated what the
run shows). Figure 3's 75.83 was read from the PDF text, which the builder does not take as input.
Nothing was sent to regenold.

## 6. Open

* The graph-context budget (`_budget_context_parts` / `_fit_complete_lines`) drops whole blocks on 65 of
  78 released messages, including CROSS-REGULATORY MAPPINGS on 9; needs its own paired measurement.
* VALID COORDINATES omits the first provision on 18 of 78 messages.
* `REGENOLD_GRAPH_VECTOR_RECALL` is on in production and off in every local run; unmeasured.
* R475's short delegated annexes are probably lost on multi-part questions the same way Annex VIII was.
* The Groq classifier's 100 requests a day.
