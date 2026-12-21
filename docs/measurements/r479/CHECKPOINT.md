# R479 — the merged R478 code on 70 released rows, live through the wrapper

19 December 2026. Operator request: "finalise and re-run a significant sample using the wrapper".
Code: `410a6213` (R478) plus the `/healthz/graph` reranker block (`f6b6d2be`, no request-path change).

## Setup

* **Rows** (`run_sample.sh`), none of the R477 sample: *fresh*, the 30 rows neither R477 nor R478 drew;
  *repeat*, R478's 40 held-out rows, answered again in full. R478 re-answered only 13 of those and
  replayed the other 27, so this is their first complete draw on the merged code.
* Local service on code defaults plus credentials, released runner unchanged, easy mode, judge
  `claude-sonnet-5-5` over the wrapper, one generation and one judgement per row. Nothing else ran on
  the machine while answers were timed. Hard mode not run (operator: quota).
* Transport: 51 of 51 Stage-2 calls on the primary leg, 0 fallbacks. Neo4j connected. Reranker: 78
  calls, 60 changed the order, 0 failed, 10 refused by the per-request budget.
* The R475 benchmark environment had lost part of its Python to a temp-folder clean-up; it was rebuilt
  with `setup_bench_env.sh` (pinned commit `033e98f`, released tests 46 passed).

## Results (`analyse.py`, `ab_result.repeat.json`)

| | all criteria passed | criteria | answer conc. | ref. loose / strict | ref. conc. | tone | speed | overall |
| :-- | :-- | --: | --: | --: | --: | --: | --: | --: |
| all 70 rows | **67 / 70** (95.7%, 95% CI 88-99%) | 99.0 | 83.0 | 98.4 / 98.4 | 85.9 | 100 | 82.6 | 92.53 |
| fresh 30 | 29 / 30 (96.7%, CI 83-100%) | 99.3 | 81.2 | 97.4 / 97.4 | 87.1 | 100 | 84.4 | 92.60 |
| repeat 40 | 38 / 40 (95.0%, CI 83-99%) | 98.7 | 84.4 | 99.1 / 99.1 | 85.1 | 100 | 81.3 | 92.48 |
| repeat 40 on R477 code (14 December) | 34 / 40 (85.0%, CI 70-94%) | 92.8 | 84.4 | 98.2 / 98.2 | 82.0 | 97.5 | 86.6 | 90.45 |

Overall is the released summarizer's figure, which pools criteria over rows (98.4 / 98.7 / 98.1 / 93.5);
the criteria column is the per-row mean.

Paired on the 40 repeat rows, R477 code against this draw: rows passing every criterion 5 better, 1
worse (sign test p = 0.22); reference conciseness 5 / 1 (p = 0.22); speed 13 / 27 (p = 0.04, slower).

* **R478's "40 of 40" did not hold in a complete draw.** That figure combined 13 rerun rows with 27
  replayed ones; a full draw gives 38 of 40, and against R477 the gain is not significant on its own.
* **The fresh 30 are not a fully unseen sample.** R478's fixes were not designed on them, but 14 had a
  full released-runner judgement in R475, R476 or the 23 November run, and 12 more were judged on the
  released criteria in R475/R476 probes, some of which set the length targets. Only rows 35, 60, 77 and
  85 were new to the released criteria; all four pass. After this run no released row is unseen, so
  later tuning cannot be checked out of sample on this benchmark.

## The three failures (nothing changed in this round)

Three read-only checkers recomputed the numbers and tried to refute the diagnoses. Message evidence is
from offline captures (no Cohere, Neo4j or Stage-0 classifier), so the live messages were not seen.

| row | failed criterion | finding |
| :-- | :-- | :-- |
| 58 | "Fair gender/geographical representation" | **CORRECTED in R480: not (only) missing text.** Live, this sentence is in the dispatched message; the statement that follows describes the offline capture. Original note: the verbatim Article 68 excerpt in the prompt drops paragraphs 2 and 3 (members, tasks), the two the question asks about. The answer fills the gap from memory and loses a different detail each time (R478: market surveillance support, then 5 of 5; now gender balance). `REGENOLD_GROUNDING_REF_CHARS` can deliver the full text without a code change. |
| 65 | "Includes conformity/compliance info" | **Evidence defect**: the prompt names Annex VIII but holds none of its items, so the answer cites the Sections without their content. Three gates in `_expand_delegated_annexes` block it (the pattern wants "in Annex", Article 71 says "listed in Sections A and B of Annex VIII"; the 1,500-character cap; three shared subject words), so raising the cap alone does nothing. An R475 probe had already failed this row. |
| 108 | "AI system is high-risk" | Variation plus a phrasing gap: 4 of 6 recorded draws pass, and only those that use the words "high-risk". |

Side findings: the KB summaries of Article 71 ("high-risk AI systems and GPAI models") and Annex VIII
("CE marking", "supervisory authority") say things the Act does not.

## Latency

Generated answers took a median 22.4 s against 16.6 s on 14 December (27 of 32 slower, p = 0.0001);
all 8 prepared answers were faster. So the slowdown is in the model call, not in this service: a bare
one-word Opus 5.5 call to the wrapper now takes 13.3 s (5 calls, 13.1 to 13.7) against a median 10.9 s
on 10 December. The rest of the difference is not explained.

## This run does not fully represent production

Production's trace on 18 December recorded `vector_recall source=neo4j added=2`, which needs
`REGENOLD_GRAPH_VECTOR_RECALL=1`; the code default and this run have it OFF. Offline, with an in-memory
copy of the two Neo4j indexes, the flag changes the parsed provisions on 42 of these 70 questions and
the prompt on 35 to 38 of the 51 generated rows; with the answer text held fixed the shipped references
change on 1 or 2. Its effect on live answers and scores is **unmeasured**. Either measure it
(`launch_local_service.py --set REGENOLD_GRAPH_VECTOR_RECALL=1`, paired) or unset it on Railway.

