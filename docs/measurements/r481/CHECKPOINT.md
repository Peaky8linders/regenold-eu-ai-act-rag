# R481 — the graph-context budget, the VALID COORDINATES line, and what a live run showed about both

21 and 22 December 2026. Branch `fix/r481-context-budget`, PR #527, with `main` at `1eae8362` (R480) merged in.
Two defects R480 recorded as open in its section 6.

**Result.** Both defects are reproduced and repaired, and **neither repair is on by default**, because the live A/B
did not support them:

* `REGENOLD_KG_BUDGET_TRIM` (graph blocks trimmed, not lost) made references worse: gold references dropped on 7 of
  113 pairs, recovered on none (p = 0.016), with correctness level (21 to 21).
* `REGENOLD_COORD_MAP_LISTED` (VALID COORDINATES names every listed provision) showed no effect (25 -> 27 heads
  dropped over 59 rows, 4 worse, 2 better, p = 0.69), nothing gained, and so did not meet the rule fixed beforehand.

What ships on by default is three repairs of defects the live run exposed (section 6). On the 143 live answers drawn
with today's prompt they change 9 reference lists: one gold reference recovered, none lost, no axis lower
(`shipped_effect.py`). The message sent to the model is byte-identical to `main` (95 of 95 probe questions, 52 of 52
pool questions).

## 1. Reproduction (offline, on the dispatched Stage-2 user message)

Instruments: `capture.py` (R480's `capture_prompts.py`, offline branch, plus a recorder on
`kg_context._budget_context_parts` that keeps the blocks it was given and the blocks it returned) and
`analyse.py` (reads the counts off the dispatched message: a block whose header is not in the message was
dropped). The Stage-2 call is intercepted, so nothing is generated.

| | released (110 asked, 78 reach Stage-2) | pool (seed 20261221, 200 drawn, 135 reach Stage-2) |
| :--- | ---: | ---: |
| messages with a graph block dropped | **65** | **83** |
| ... PROVISION STRUCTURE dropped | 65 | 83 |
| ... CROSS-REGULATORY MAPPINGS dropped | **9** | 6 |
| messages with a block delivered trimmed | **0** | 0 |
| first listed provision missing from VALID COORDINATES | **18** (14 with a paragraph range) | 16 (with a range) |
| messages missing any listed provision that has a range | 46 | 46 |
| listed provisions (with a range) missing from the line | 346 of 712 | 325 of 839 |

R480's counts (65, 9, 18) reproduce exactly, on `main` and on R480's tip (`447d4a3b`, `CAPTURE_REPO`).

**Budget, the cause.** `_fit_complete_lines` returns a trimmed block `.strip()`-ed, and the step that
restores the original order matches each output to its input with `p.startswith(candidate[:40])`. Every
block `render_kg_context` builds starts with "\n", so a trimmed block never matches and is lost; an untrimmed
one matches. On every over-budget request the block that had to be trimmed (PROVISION STRUCTURE, 16k to 30k
chars before the 16k budget) disappeared, and with it the budget it had been given: released row 35 sent
5,000 chars of graph text out of a 16,000 budget. The first over-budget block in a pool also took the whole
pool, so a small block after it got nothing (CROSS-REGULATORY MAPPINGS), and the reserved floor of 4,000
exceeded the total limit below 4,000 (at a 1,200 or 2,000 limit the old function returned 3,938 chars). The
reordering step came in with the R328 port (`a6598496`, 12 August 2026), the same port that left
`REGENOLD_PARENT_COLLAPSE` dead until R366.

**Coordinates, the cause.** `_valid_coordinate_line` took its heads from prose written "Article N" (first 10
in text order). The reference block lists every provision as `- [kb-...-Art. N]` and its summaries often do
not spell their own name out, so a listed provision got a range only when some summary happened to name it in
full. It is not only the first provision: on released row 57 five of the seven listed provisions were missing
while the line named Articles 9, 72 and 73, which the block does not list. Of R480's 18 first-provision
misses, 4 are provisions with no numbered paragraph (Annex II, Articles 16, 32, 85): the line states paragraph
ranges only, and stating "no numbered paragraph" would be a new instruction whose effect is unmeasured and
whose negative the coordinate table does not verify (655 coordinates against the graph's 658 Paragraph
nodes). They stay absent.

## 2. What changed (both in `_engine_cache_key`)

* `REGENOLD_KG_BUDGET_TRIM` (`kg_context._budget_context_parts_trimmed`; **default OFF since section 5**): a block is trimmed to a whole-line
  prefix and kept with its leading separator; a trailing sub-heading left with nothing under it is removed,
  and a block that cannot keep one item is dropped rather than sent as a bare header. Within a pool the budget
  is shared max-min fairly (smallest block first, each gets the lesser of its size and an equal share of what
  is left), so a small block is never starved and line-rounding slack flows on. The R326 reserved/other split
  is kept (reserved `max(4000, limit // 2)`, now capped at the limit; what either pool leaves goes to the
  other). Order is kept by index, not by prefix matching. Input that fits the limit is returned unchanged.
  OFF runs the pre-R481 function, unchanged (`_budget_context_parts_r323`). ON, the trace note reads
  `over_budget trimmed=N dropped=M`.
* `REGENOLD_COORD_MAP_LISTED` (`_graph_rag_impl._valid_coordinate_line`; **default OFF since section 5**): every provision the block lists as
  an item comes first, in block order and uncapped (at most 21 per message on the released set), followed by
  the prose heads the old line named (old cap of 10). The new line is a superset of the old one.
  `REGENOLD_COORD_MAP_PROMPT=0` still removes the line.

Tests: `tests/test_r481_context_budget.py` (written first; 21 of them failed on `main` for the intended
reasons, including both dispatched-message tests). One existing test's non-vacuity witness depended on the
defect: `test_r460_evidence_bundle_wired.py::test_coordinate_map_still_reads_the_unminified_block` checks that
the coordinate map, built from the minified block, WOULD differ on its question, and either fix makes it
identical there (the restored graph text and the item labels are untouched by minification). Its assertions
are unchanged; `tests/conftest.py` declares the pre-R481 regime for that one test, and
`test_the_coordinate_map_reads_the_engine_block` checks the same property under the new defaults with a
witness that does not depend on the question (mutation-checked: it fails when the call site reads the
minified copy).

## 3. Offline reach (paired by construction: same question, switches off and on)

`capture.py` in four arms (both switches off, budget only, coordinates only, both), `reach.py` over them. The
off arm reproduces `main` byte for byte (pool 200 of 200, released 110 of 110), so the switches' OFF state is
the shipped behaviour. Means are over the messages that change.

| | pool, 135 reach Stage-2 | released, 78 reach Stage-2 |
| :--- | ---: | ---: |
| budget only: messages changed | 83 | 65 |
| ... blocks restored (PROVISION STRUCTURE / CROSS-REGULATORY) | 83 / 6 | 65 / 9 |
| ... blocks dropped after / delivered trimmed after | 0 / 83 | 0 / 65 |
| ... user message growth, mean (max) | +9,565 chars (+12,849) | +9,818 (+14,360) |
| coordinates only: messages changed | 105 | 70 |
| ... listed provisions missing from the line, before -> after | 325 -> 0 of 839 | 346 -> 0 of 712 |
| ... first listed provision missing, before -> after | 16 -> 0 | 15 -> 0 |
| ... heads added to the line, mean | +3.1 | +4.9 |
| both: messages changed | 118 | 75 |

The pool's probe-corpus stratum (95 single-turn questions, all with expected references and keywords; the frame
of section 4): 91 reach Stage-2; the budget fix changes 69 (restores PROVISION STRUCTURE on 67 and
CROSS-REGULATORY MAPPINGS on 10), the coordinate fix 70 (listed provisions missing 389 -> 0 of 818), both 86.

The same stratum with the live graph and the Cohere reranker (`capture.py probe --graph`; Stage-2 intercepted, no LLM
call), which is what production sends. Semantic layers raise the budget to 26,000 chars, and more blocks are in play:

| probe stratum, graph live | budget only | coordinates only | both |
| :--- | ---: | ---: | ---: |
| messages changed (of 91 that reach Stage-2) | 64 | 73 | 86 |
| PROVISION STRUCTURE restored | 59 | - | 59 |
| RECITAL ANCHORS restored | 13 | - | 13 |
| QUESTION-FOCUSED SUB-PROVISIONS restored | 5 | - | 5 |
| CROSS-REGULATORY MAPPINGS restored | 5 | (3, noise) | 5 |
| user message growth, mean over changed messages | +14,118 chars | +22 | +10,600 |
| listed provisions missing from VALID COORDINATES | 393 -> 395 of 819 | 393 -> 0 | 393 -> 0 |
| first listed provision missing | 15 -> 8 | 15 -> 0 | 15 -> 0 |

So in production the old budget also dropped the two R326 reserved blocks (recital anchors, question-focused
sub-provisions), not only the large structure block. Graph retrieval is not deterministic run to run: the
external-embedding dense fill falls back from Cohere to SVD on a 429 (seen in this run, as R380 recorded), which is
why the coordinates-only arm, which cannot touch a graph block, shows three mapping blocks "restored". Read the
graph-live counts as within a few rows.

With the budget fix alone the old coordinate line gets slightly worse (listed missing 325 -> 336, 346 -> 363):
the restored structure text names more provisions in prose, and the old line takes the first ten prose heads in
text order. The two fixes belong together. The released counts are a reach check only; the measurement is the
pool sample in section 4.

The message grows by about 9.6k chars where the structure block comes back. That text was inside the 16k budget
all along and was lost by the reordering step, not cut by the budget. R476 measured Stage-2 time as nearly flat
in input size; the live A/B reports latency.

## 4. Live paired A/B

Design, written down before the first draw:

* **Frame and sample.** The pool's probe-corpus stratum (`capture.py probe`): the only pool questions with expected
  references, so invariant #5 can be scored against gold on every row. The 86 questions whose offline Stage-2
  message changes with both switches, all of them, in an order shuffled with seed 20261221
  (`sample_probe.json`). A row is answered and judged before the next, so any prefix is a seeded random sample.
* **Arms.** A: `REGENOLD_KG_BUDGET_TRIM=0 REGENOLD_COORD_MAP_LISTED=0`; B: code defaults. Everything else is code
  default (`REGENOLD_SKIP_DOTENV=1`; production's `REGENOLD_GRAPH_VECTOR_RECALL=1` is therefore off in both arms).
  In-process route, Stage-2 live over the local wrapper (`claude-opus-5-5`), with the Neo4j, Cohere and Groq
  credentials the benchmark launcher loads. Each row is asked once per arm, first position alternating, engine
  cache cleared before every ask. A row counts only when both arms were served by the primary leg.
* **References (invariant #5), no judge:** `easyhard_ab._score_row` per answer against the row's gold:
  `gold_dropped_head` (summed; hard rule #8 is that B drops none more), reference loose, strict and conciseness,
  keyword recall, each as a paired per-row sign test; reference counts and head sets added or removed.
* **Answers:** position-swapped pairwise correctness judge (`ab_judge._pairwise_verdict_outcome`,
  `claude-sonnet-5-5` over the wrapper, same job, after the row's two answers), two-sided sign test over decisive
  pairs; answer length paired.
* **Mechanism:** prose-named coordinates the Regulation does not have (`coordinate_exists`), prose-named
  coordinates, sub-paragraph references on the wire; graph chars delivered; latency.
* **Two corrections, neither decided by a result.** (1) The first launch ran under an interpreter without the
  `neo4j` driver, so the graph never connected ("NEO4J_URI is set but the graph client did not activate"); its two
  rows are set aside, unscored, and every live call runs under the project `.venv` (graph enabled, checked before
  the launch). (2) The frame above was built without the graph, where the budget limit is 16,000; with the graph
  live, semantic layers raise it to 26,000 and the blocks differ. `capture.py probe --graph` (live Neo4j and Cohere,
  Stage-2 intercepted, no LLM call) gives the production-condition frame: 91 of 95 reach Stage-2, 86 change, the old
  budget drops a block on 59. 85 of the 86 pre-drawn rows are in it, so the analysed sample is the seeded order
  restricted to those 85 (`sample_probe_live.json`). The one row outside it (`multiarticle_r268:ma_11`) sends a
  byte-identical message to both arms with the graph live; its verdict (baseline) is generation noise and is
  reported separately. The restriction is a message diff, made after 12 rows had been judged and independent of their verdicts; the rows already answered were a prefix of the restricted order, so none was redrawn.
* **Power.** The judge resolves only large effects at this size: with about half the pairs tied, 43 decisive pairs
  need 29 wins for p < 0.05. The reference measures are scored on every row and carry most of the power.

### 4.1 First run: correctness level, references worse

85 rows (drawn in two sessions, 21 December 16:50 to 17:37 and 23:31 to 22 December 00:52), 84 valid: on
`paper_st_v4:st_v4_014` arm A's primary answer was cut mid-sentence and the draft shipped (section 6.2). First
position 43 / 42. The wrapper hit the account's 5-hour limit once, at 17:38:05, on a row that had not been written
(row 29 was saved at 17:37:22); no recorded answer or verdict comes from its fallback. Data: `live/`, report
`live_report.json`.

| both fixes (B) against the old behaviour (A), n = 84 | A | B | B better / worse | p |
| :--- | ---: | ---: | ---: | ---: |
| correctness, pairwise judge | | | **21 / 21** (41 undecided, 1 invalid) | 1.0 |
| win share of B over decisive pairs, 95 % CI | | 50 % | 34 % to 66 % | |
| **gold heads dropped (82 rows with gold)** | **30** | **35** | **0 / 5** | 0.06 |
| reference loose | 0.837 | 0.803 | 0 / 5 | 0.06 |
| reference strict | 0.811 | 0.786 | 4 / 7 | 0.55 |
| reference conciseness | 0.679 | 0.693 | 4 / 3 | 1.0 |
| keyword recall | 0.690 | 0.685 | 12 / 12 | 1.0 |
| answer words, mean | 43.1 | 44.9 | 31 shorter / 43 longer | 0.20 |
| prose coordinates the Act does not have | 1 | 1 | 0 / 0 | 1.0 |
| graph text in the message, mean chars | 12,407 | 23,166 | | |
| latency, median | 27.5 s | 27.2 s | | |

**B drops five more gold heads than A, so it breaks the reference rule fixed in advance.** Every one of those rows
is a row where the old budget lost a block (59 of 84); on the 25 rows where only the coordinate line changed, no
gold head moved and no reference axis moved. Correctness on the 59 rows is 15 / 13, on the 25 it is 6 / 8.

Two of the rows are content the answer lost: `tr_v2_028` (incident reporting beside NIS2: Article 73(9) replaced by
the deployer's Article 26(5)) and `tr_v2_020` (credit scoring: Annex III point 5(b) no longer stated). The others are
reference passes reacting to a different wording; section 6 repairs two of those passes. Re-scored through the
repaired passes the first run reads 29 -> 33 heads dropped, 0 / 4.

What the budget fix restores is one block: PROVISION STRUCTURE, 27,700 chars before the budget and 14,500 after it,
on all 59 rows. The question-specific blocks were mostly delivered already (question-focused sub-provisions lost on
5 rows, recital anchors on 13, cross-regulatory mappings on 5). The old defect worked as a rule nobody wrote: leave
the long general outline out.

The coordinate line has little to prevent: each arm named one coordinate the Act does not have in 84 answers.

### 4.2 Repeat, written down before its first draw

The first run breaks the pre-registered reference rule (section 4.1), and every row that lost a gold head is one
where the old budget loses a block. A repeat on exactly those rows (59, chosen by arm A's budget record, not by an
outcome), on the merged code, answers only: A old behaviour, B both fixes, C the coordinate line only
(`REGENOLD_KG_BUDGET_TRIM=0`). First position rotates. Every recorded text is re-scored through the same
reference passes, so the arms differ only in what the model wrote.

* `REGENOLD_KG_BUDGET_TRIM` stays ON by default only if B drops no more gold heads than A over the two runs pooled.
* `REGENOLD_COORD_MAP_LISTED` stays ON by default only if C drops no more gold heads than A in the repeat.

Drawn 22 December, 09:56 to 11:07 and 11:13 onwards. The first part stopped itself at row 32: two other projects
had the machine at 100 % CPU, a one-word wrapper call took 27 to 34 s and answers ran into the 150 s limit. The three
rows it hit are set aside (`live/repeat_timed_out.jsonl`) and redrawn on every arm. By then B was 0 / 3 against A in
the repeat and 0 / 7 pooled, which 30 more rows could not turn into "no more than A", so the rest was drawn for A
and C only. Data: `live/repeat_answers.jsonl`; `repeat_report.py`, `repeat_report.json`.

| repeat, gold heads dropped | rows | base | new | rows worse / better | p |
| :--- | ---: | ---: | ---: | ---: | ---: |
| both fixes (B) against the old behaviour (A) | 29 | 16 | 19 | 3 / 0 | 0.25 |
| **both draws pooled, B against A** | **113** | **45** | **52** | **7 / 0** | **0.016** |
| coordinate line (C) against the old behaviour (A) | 59 | 25 | 27 | 4 / 2 | 0.69 |

Reference loose, pooled B against A: 0.802 -> 0.760 (0 better, 7 worse, p = 0.016); strict 0.781 -> 0.748 (5 / 12,
p = 0.14); conciseness 0.640 -> 0.660 (7 / 5). C against A: loose 0.771 -> 0.768, strict 0.754 -> 0.738 (4 / 7,
p = 0.55), conciseness 0.620 -> 0.619. All texts re-scored through the same final passes.

## 5. Decision

* **Trimming is OFF by default.** Two independent draws, 113 pairs: 7 rows lose a gold reference and none gains one
  (p = 0.016); reference loose 0.802 -> 0.760. `tr_v2_028` fails the same way in both draws: with the outline in the
  message the answer moves from the provider's Article 73(9) to the deployer's Article 26(5). Nothing measured got
  better. The old code loses the block by accident, and leaving it out is still the better behaviour. A budget that
  leaves the outline out on purpose and trims only the question-specific blocks (they were lost on 5 to 13 of the 91
  messages) is the version worth measuring next; it is not built.
* **The coordinate line is OFF by default.** The rule was "no more than A"; 27 is more than 25. The difference is
  noise by any test, and the first draw's 25 coordinate-only rows moved nothing, but there is nothing on the other
  side: each arm named one coordinate the Act does not have in 84 answers, so the line has almost no error to
  prevent. An opt-in for whoever wants the line to be complete.

Limits: probe-corpus questions, one turn each; no hard-mode row; gold is article-level, so the coordinate line's
effect on sub-point precision is not measured.

## 6. Defects the live run exposed, fixed here

Each is behind its own deny-list switch, default ON, in `_engine_cache_key`, with its tests written first. Each was
measured by putting the same recorded answer text through the route with the switch off and on, so generation
variance is zero.

1. **A wrong provision as the only reference** (`REGENOLD_RESTORE_NAMED_ANCHORS`,
   `tests/test_r481_restore_named_anchor.py`, `restore_replay.py`). "Outside the Article 5 prohibited practices"
   shipped `Article 101.1` (fines on GPAI providers): the question-side suppressor had dropped Article 5, and the
   prose pass skips a mention it reads as contrasted away. An anchor the suppressor dropped now returns when the
   landed answer names it and nothing on the wire is named by the answer or the question; never another law's
   article. 172 texts: 1 wire changed, 1 gold head recovered, 0 lost. A broader rule (replace any unnamed reference)
   was rejected: it would drop a correct `Article 6` on `tp_v4_006`. Over 3,459 distinct recorded answers the shape
   is rare (`unnamed_wire_scan.py`: 17, most of them quotes or drafts).
2. **A cut answer thrown away** (`REGENOLD_STAGE2_CUT_RECOVERY`, `tests/test_r481_cut_stream_recovery.py`). A
   primary completion ending mid-sentence was discarded before the ladder that repairs cut sentences (R413, R476),
   so with no working Bedrock key the draft shipped. The text now goes to that ladder when no other leg answered. An
   undelivered verdict or an open reasoning channel is still discarded. One occurrence in 170 live answers; not
   measured on answers, because the discarded text was never recorded.
3. **An invented point of a provision the answer rules out** (`REGENOLD_GRAIN_RULED_OUT_HEAD`,
   `tests/test_r481_ruled_out_head_grain.py`, `ruled_out_replay.py`). "Not a use case listed in Annex III" shipped
   `Annex III.6.d` (law enforcement) on a photo gallery; an inventory tool cited `Annex III.7` (migration). Such a
   head now stays whole. 312 texts: 16 wires changed, no axis lower. Released key: 0 of 9 such points are in it, the
   whole provision is in 6 of 9.

## 7. Review and suite

An independent review of the code (executed probes, 19 mutations) found four defects in the section 6 passes and
three minor ones, all fixed: the ruled-out rule read "not permitted under Article 5" as ruling Article 5 out; the
restore pass put a ruled-out Article 5 beside the provision the answer relies on; an answer that could not be
completed lost its warning and could be cached; an unusual reasoning tag or an upstream error text could have been
recovered as an answer. It also found the tests blind to nine deliberate breaks; 15 of 15 are caught now. At the
reviewed commit (`e4de9092`), with every switch off, 300 recorded questions matched `origin/main` on messages,
answers and references. One change since has no switch: a salvaged answer no longer ends on "Art.".

Full suite on the final code, with `main` merged in: 10,800 passed, 27 skipped, 0 failed.


The 27 failures of the first run on 21 December were the davidath corpus checked out with CRLF in this worktree
(AGENTS.md section 1b), not this change.

A second review (six reviewers, each finding reproduced by a separate verifier) then found the ruled-out rule still
too loose ("does not cure a practice prohibited under Article 5", "confirming the system is not high-risk under
Article 6", "Annex III, point 4(a)") and the abbreviation filter deleting the verdict "No.". The rule now accepts only
a clause that starts as a classification verdict does; both are pinned with the reviewers' sentences.

## 8. Seen on the way, not changed here

* `pool.py` collects question-like strings from the test files, so a seeded pool sample is reproducible only at the
  same commit (the section 3 sample: `c7b132a4`). Compare two commits on `capture.py probe`.
* **When the account's 5-hour limit is hit, Bedrock is the only fallback.** The wrapper's own fallback to Gemini
  never worked (a retired model, always 404, reported as a 500) and wrote its API key to the log; R482 removed it, and
  the wrapper now answers 429. The local Bedrock key is dead (403 on every model); production's has not been used
  since its last restart, so its state is unknown. Without Bedrock, answers are deterministic drafts until the limit
  resets.
* Production uses this same wrapper, so heavy jobs on this machine reach it too: my calls passed 150 s on 22 December,
  10:57 to 11:07, at 100 % CPU.
