# R475 checkpoint: released benchmark as the instrument

8 December 2026. Branch `feat/released-benchmark-followup`, cut from `origin/main` at
`7c0e2247` (what production runs). Nothing is committed.

## State

| Item | State | Evidence |
| --- | --- | --- |
| `REGENOLD_NEED_TARGET_PROFILE` (default `r423`) | Built, unit-tested, default unchanged | `tests/test_r475_released_target_profile.py`: 12 passed. Full suite: 10,257 passed, 5 skipped, 0 failed. `test_r355_cache_key_complete.py` passes with the flag registered |
| The lever reaches the dispatched Stage-2 user message | Verified on the builder's output | `test_stage2_user_message_carries_the_profile_target`: "about 34 words (221 characters)" and "At most 34 words in at most 2 sentences" under `released`; neither "120 words" nor "180 words" remains |
| Effect on the released benchmark | Screened on 20 rows, not gated | See "Results" at the end |
| Paired A/B | Protocol written before any run; cut to a 20-row diagnostic sample at the operator's request | `PROTOCOL.md`, `run_ab.sh`, `analyse_ab.py`. Dry run: identical arms are refused as void; sign test 5-0 = 0.0625, 6-0 = 0.03125 |
| Follow-up note for regenold | Built from data; fact-checked by two independent reviewers and rebuilt with their corrections (5 pages) | `build_followup.py`, `docs/reports/Benchmark-Reproduction-Notes-2026-12-08.html`, `followup_facts.json` |
| 23 November review | Corrected | Stale-checkout disclosure and an addendum; finding 5 corrected (all three example questions are scored rows) |

## Why the live run was delayed

The Claude CLI behind the local wrapper is signed out (`OAuth session expired and could not be
refreshed`; `claude auth status` reads `loggedIn: false`), so `/v1/chat/completions` returns
`No response from Claude Code`. The local Bedrock key still returns `api_key_invalid_403`.
With both legs down the service would answer from deterministic Stage-1 drafts and there is no
judge. Production's primary leg uses the same wrapper, so it is down too. The sign-in flow was
started in a terminal tab (`claude auth login --claudeai`) and completed by the operator; the
run followed (see "Results").

## Calibration

The estimator in `app/engines/answer_need.py`, run over the 110 released questions:

| Group | n | Released reference, median words | Stated today |
| --- | ---: | ---: | ---: |
| Yes/no | 31 | 34 | 120 |
| Open, one question mark | 61 | 55 | 120 |
| Open, several | 18 | 95 | 120 |
| Scenario | 12 | 36.5 | 120, ceiling 180 |

`items` does not predict reference length (items = 1: median 50; items = 12: median 67).
Yes/no against open does (34 against 60), and for open asks so does the number of question
marks (55 against 95). A seeded half split gives yes/no medians of 33 and 38 and open medians
of 69.5 and 47: the yes/no figure is stable, the open one less so.

## Projection

Mean of `100 / max(1, k * stated / reference_words)` over the 110 rows, where `k` is how far
replies overshoot the stated ceiling (R448 measured 1.2 to 1.8):

| Overshoot `k` | Shipped targets | `released` targets |
| ---: | ---: | ---: |
| 1.0 | 49.2 | 77.2 |
| 1.3 | 39.8 | 68.3 |
| 1.6 | 32.8 | 60.5 |

The 23 November live sample (7 rows, shipped targets) measured 39.9 in easy mode and 40.1 in
hard mode, which is the `k = 1.3` row. The published figure for our August entry is 51.9. This
is arithmetic on the reference lengths. It says nothing about whether the model obeys the
shorter ceiling or keeps every criterion; the A/B answers that.

## What the earlier sample does and does not show

It ran on local `main` at `a119f637`, three commits behind production. It still answers one
question R474 left open: the released dialogue reached live Stage-2 on seven rows without the
reference collapse seen offline (reference axes equal to easy mode). Seven rows on a stale
commit; not a measurement.

## Next

1. Decide whether prepared answers should follow the length targets (item 1 of the results).
2. A gate-sized run, hard mode included, before `released` becomes the default.
3. Thread the released key through `score_arm`, its sidecar and `paired_ab` (R474 left
   `published_2026` unwired on purpose until that is done in one piece).

## Results, 8 December 2026 (after the CLI sign-in was renewed)

The operator asked for a representative sample, judged, to find and fix issues, in place of
the 40-row gate. `PROTOCOL.md` records the change. Sample: 20 seeded rows of the 31 arm A had
answered, easy mode, both arms through the released runner, judge `claude-sonnet-5-5` over the
wrapper, one judgement per answer. Files `sample.{a,b}.*`, `ab_result.sample.json`.

| Outcome | Shipped | `released` | Better / worse / equal | Sign test |
| --- | ---: | ---: | --- | ---: |
| Answer conciseness | 61.3 | 77.1 | 12 / 0 / 8 | 0.0005 |
| Criteria passed | 95.8 | 97.0 | 1 / 0 / 19 | 1.0 |
| All criteria passed | 90.0 | 95.0 | 1 / 0 / 19 | 1.0 |
| Reference found, head | 94.4 | 94.4 | 0 / 0 / 18 | 1.0 |
| Reference found, first sublevel | 77.8 | 77.8 | 0 / 0 / 18 | 1.0 |
| Reference conciseness | 75.6 | 76.6 | 1 / 0 / 17 | 1.0 |
| Speed | 88.9 | 85.8 | 3 / 17 / 0 | 0.0026 |
| Released overall | 84.2 | 87.2 | | |

Both arms were served by the primary leg throughout (no fallback, no refusal). Twenty rows
cannot meet the decision rule, so the default is unchanged.

What the rows showed:

1. **Generated answers moved; prepared answers did not.** On the 13 generated rows answer
   conciseness went 58.4 -> 82.8 (114 -> 63 words). The 7 rows answered by a prepared
   (curated) verdict are identical in both arms at 66.5, with 2.4 references each; two of them
   run 144 and 213 words against 9-word references. This is now the largest length cost.
2. **A bare head shipped beside a paragraph named in the prose** (rows 27, 50). Fixed: see
   below.
3. **Speed.** Arm B's generated rows took 21.1 s against 16.4 s. Arm B ran ten minutes after
   arm A; a later pass of six arm-B rows on a restarted server took 15 to 20 s. Unresolved:
   probably time of day, not shown.
4. **Row 43 fails three of five criteria in both arms.** The question asks what must be
   submitted for real-world testing; both answers point to "the Annex IX registration
   information" without listing it. Not fixed.
5. **One answer was replaced by the deterministic draft** (screen set, arm B). Server log: the
   truncation guard judged the final sentence incomplete, the repair call returned a
   1-token reply, the degenerate-completion retry repeated it, the Bedrock leg failed on the
   dead key (five models, `api_key_invalid_403`), and the guard shipped the Stage-1 draft. It
   did not recur in 6 further requests. Not fixed: no reproduction yet.
6. **Row 61 cites `Article 79.1`** because the question names it, and misses `Article 24.2`,
   which the answer states. Row 47 defines both terms and cites one of the two definitions.
   Not fixed; topping up a parent that already carries a leaf lost more reference conciseness
   than it gained in the replay below.

## `REGENOLD_BARE_HEAD_PROSE_LEAF` (default ON)

`prose_grain_replay.py`: 82 recorded live answers with expected references (the 23 November
and 8 December files), the released scorer, the same answer and wire through each policy.

| Policy | Strict | Reference conciseness |
| --- | ---: | ---: |
| Shipped wire | 86.0 | 68.3 |
| Bare head -> first paragraph the prose names | 91.5 | 68.3 |
| Bare head -> first two | 91.5 | 66.8 |
| Every paragraph the prose names | 95.7 | 59.1 |
| First paragraph, and parents with a leaf topped up to two | 95.7 | 61.1 |

The first row is free: 10 of 82 lists change, loose correctness and the head set are
unchanged, no answer scores lower. It is 1:1 inside one parent, so hard rule #8 is +0 by
construction. `_bare_head_to_prose_leaf` runs after the R425/R429/R431 pass, on a landed
Stage-2 only. Tests: `tests/test_r475_bare_head_prose_leaf.py` (14, including the real route
with a scripted answer). Live re-check on a restarted server: row 27 `['Article 1']` ->
`['Article 1.1']`, row 50 `['Article 22']` -> `['Article 22.1']`, strict 0 -> 100 on both, no
extra reference; rows 47, 54 and 61 unchanged.

## Length by question shape, 8-9 December 2026

Question: what answer length is best for a given question, given the points its key
requires. Scripts: `truncation_probe.py`, `dose_response.py`, `dose_analysis.py`,
`length_ratio_analysis.py`, `target_table_fit.py`, `run_confirm.sh`. Judge throughout:
`claude-sonnet-5-5` over the wrapper, one judgement, the released prompts.

### What was measured

1. **Answers follow the stated target.** 36 generated answers under the `released`
   profile land at a median 1.05x the stated word target. Conciseness is
   `min(1, reference_words / answer_words)`, which only rewards a shorter answer, so the
   criteria are the only thing that bounds the target from below.
2. **Slack inside the answers** (`truncation_probe.jsonl`, 50 recorded answers judged at
   sentence prefixes): generated answers average 65 words and their shortest passing
   prefix 48; prepared answers 107 and 80.
3. **The floor is about 12 words per criterion** (`dose_analysis.py`: the same 36
   questions under the `released` targets, at 0.7x of them, and 9 of them at 0.45x):

       words per criterion   answers   lost a criterion
       under 8                   2          2
       8 to 12                  10          4
       12 to 16                 12          1
       16 to 24                 21          1
       24 and over              36          1

   At 0.7x: conciseness 68.3 -> 75.8, criteria passed 94.1 -> 94.9, all criteria 88.9 =
   88.9 (36 rows; 30 of 30 Stage-2 calls on the primary transport). The 0.45x level was
   stopped at 9 rows.
4. **The question's shape tracks the number of criteria** (`answer_need.ask_shape`, on
   the 110 released rows): one yes/no question n=18, median 1 criterion, reference
   median 27 words; yes/no with one follow-up n=19, 2, 54; yes/no with more n=10, 3, 47;
   one open ask n=30, 3, 51; two n=25, 3, 80; three or more n=8, 4.5, 141.5. A list or
   conditions ask adds a median 32.5 reference words and 0.5 criteria within its shape.
   The number of provisions an ask names adds nothing (r = +0.08 with reference length,
   +0.11 with criteria, after shape).

### What was built

- `REGENOLD_NEED_TARGET_PROFILE=shape` (default stays `r423`): 30 words for one yes/no
  question, 44 for a yes/no with one follow-up, 58 for anything else, 30 more for a list
  ask. `target_table_fit.py` gives 24-36, 36-46 and 36-58 as the leave-one-out ranges at
  12 words per criterion. Projected on the 110 released reference lengths: conciseness
  76.4 (`released` 75.7, `r423` 47.6), with 3 rows under 12 words per criterion
  (`released` 22).
- The list allowance was 12 words in the first held-out run and is 30 now: the
  quality-management-system question (Article 17(1), thirteen elements, five criteria)
  passed 3 of 5 criteria at 70 words, 4 at 90 and 5 at 119 (`long_arm_rows.jsonl`).
- `REGENOLD_NEED_TARGET_SCALE`: a multiplier on the `released` and `shape` targets, used
  for the dose levels.
- `REGENOLD_PREPARED_VERDICT_TRIM` (default OFF): a prepared answer to ONE yes/no question
  keeps its leading sentences within 45 words, and the references the kept text names.
  Pinned statutory verdicts are exempt. It changes six released rows (1, 4, 5, 22, 30,
  31); rows 1, 4 and 22 were judged at the trimmed length and pass every criterion. Every
  prepared answer to an open question or to a question with a second ask needed all its
  sentences in the probe, so those stay whole.
- Default behaviour, three repairs to prepared answers:
  - `systemic_risk_scope` declares `Art. 3.65` first. Its lead cites Article 3(65), the
    released key expects `Article 3.65`, and the wire carried `Article 51.1, Article 55,
    Annex XIII`.
  - `tech_doc_certificate` states the second sentence of Annex VII point 4.6 (what the
    certificate and its annexes must contain). Judged 5 of 5 twice; it was 4 of 5.
  - `deepfake_artistic_disclosure` ends on a one-sentence verdict. Judged 2 of 2 three
    times; it was 1 of 2. Its opening is unchanged.

### Held-out check

24 rows drawn with `random.Random(475)` from the 60 released rows not used above. Easy
mode, the released runner. Arm b = `released`; arm s = `shape` plus the trim. Two runs:
`confirm` (list allowance 12, before the two answer repairs) and `confirm2` (final code).
Every Stage-2 call in all four arms was served by the primary transport (16 of 16 each).

    outcome                      confirm  b -> s        confirm2  b -> s
    answer conciseness           68.4 -> 71.1           68.1 -> 71.7   (6 better, 4 worse, 14 equal; p = 0.75)
    criteria passed              89.9 -> 91.6           93.1 -> 95.0   (2 better, 0 worse)
    all criteria passed          75.0 -> 79.2           83.3 -> 87.5   (1 better, 0 worse)
    reference head found         95.7 = 95.7            95.7 = 95.7
    reference first sublevel     89.1 = 89.1            89.1 = 89.1
    reference conciseness        66.1 -> 65.7           62.2 -> 65.0   (3 better, 0 worse)
    tone                         24 of 24 in every arm
    released overall             82.10 -> 83.40         83.79 -> 85.56

No difference is significant on 24 rows; both runs point the same way on every answer
axis. The gain from `confirm` to `confirm2` inside each arm (criteria 89.9 -> 93.1 for
arm b) is the two answer repairs. Latency in `confirm` is not comparable between arms
(the test suite ran during arm b); in `confirm2` speed is 88.3 against 87.6.

### Open

- Rows 91 and 98 (three-part yes/no questions with 26- and 6-word references) get the
  58-word target and score lower on conciseness than under `released` (54 -> 28 and
  17 -> 10 in `confirm`). The fit accepts that to cover the questions of this shape with
  four or five criteria; ten released rows have this shape.
- Row 51 still fails one criterion at the 88-word list target (5 of 5 needs about 120).
- Row 87: both arms say logs must be kept; the key says they are not needed if the new
  use is not high-risk, and that the use may need re-classification. Row 89: both arms
  leave "logs are an obligation only for high-risk systems" implied. Not addressed.
- Row 74 (the pinned artistic deep-fake answer) is 287 words against a 58-word
  reference, and row 0 (one 63-word sentence against 23 words) cannot be trimmed.
- Hard mode was not run. The profile and the trim are opt-in; neither has met
  `PROTOCOL.md`.

Full suite on the final code: 10309 passed, 23 skipped, 11 warnings (system Python).

## Open items, second pass (9 December 2026, after PR 514 was merged)

PR 514 merged as `f271a910`; production `/healthz` reported commit `f271a91083d0`.
Targeted checks are in `targeted_checks.jsonl` (`ask_and_judge.py`: one released question,
one running service, the released correctness prompt), replays in `lead_leaf_replay.py`.

| Open item | Cause | Fix | Result |
|---|---|---|---|
| Rows 87, 89 (logs) | The answer never said the log duty belongs to high-risk systems | `REGENOLD_ACT_TERMS_LOGS` (default ON): a "logs" term in the ACT TERMS clause | 1/3 and 2/3 -> 3/3 and 3/3, under the default profile and under `shape` |
| Row 43 (Annex IX) | Annex IX text was not in the evidence; Article 60(4)(c) only points to it | `REGENOLD_DELEGATED_ANNEX_TEXT` (default ON) | 2/5 -> 5/5 twice, both profiles; 1 of 110 released questions affected |
| Row 51 (13-element list) | 88 words is not enough for a whole-list ask | `shape`: +60 words when the ask demands the whole list | 4/5 -> 5/5 twice at 125 words |
| Three-part yes/no target | Fitted at 58 to cover 5-criteria rows | `shape`: 44 | 9 questions: same criteria at 44 as at 58 (96.3 %, 8 of 9 in full), conciseness 50.4 -> 64.5 |
| Rows 61, 47 (one of two paragraphs cited) | R431's append needs the question to share the paragraph's wording | `REGENOLD_LEAD_PROSE_LEAF`, `REGENOLD_DEFINITION_ASK_CITE` (default ON) | 144 recorded answers: strict 86.1 -> 89.6 (6 better, 0 worse), conciseness 69.5 -> 69.1; definition rule changes row 47 only |

`shape` after this pass: 30 words (one yes/no question), 44 (yes/no with follow-ups),
58 (open), +30 (list ask), +60 (whole-list ask). Projected on the 110 released reference
lengths: conciseness 77.1 (`released` 75.7), 6 rows under 12 words per criterion
(`released` 22), three of them three-part yes/no questions measured to pass.

Not fixed, and why:
- Row 74 (pinned artistic deep-fake answer, 287 words against 58) and row 0 (one 63-word
  sentence against 23): expert-reviewed or indivisible text; shortening is an authoring
  decision.
- The answer-replacement cascade seen once on 8 December (a prepared draft shipped in
  place of the generated answer) has no reproduction and was not investigated in this pass.
- `evals/official/score_arm.py` still reads the reconstructed key. The released runner
  wrapper (`run_released_runner.py`) is the instrument for released scores; rewiring
  `score_arm` -> sidecar -> `paired_ab` is a separate change.
- Hard mode: `run_hard.sh` (16 rows, seed 476, shipped default against `shape` plus the
  trim) was started and stopped after one row at the operator's request, to save quota. No
  hard-mode number exists for any R475 change.
