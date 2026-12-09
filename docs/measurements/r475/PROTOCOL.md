# R475 paired A/B: answer-length targets from the released reference answers

Written 8 December 2026, before either arm was run. Changes to this file after the first
run are listed at the bottom with their reason.

## Question

Does stating the released reference answers' own lengths in the Stage-2 contract raise
answer conciseness on the released benchmark without lowering answer correctness?

## Arms

Both arms run this checkout (`feat/released-benchmark-followup`, cut from `7c0e2247`) on
code defaults plus credentials, Stage-2 on the local wrapper, started by
`docs/measurements/paper_2611_04546/sample_run_2026-11-23/launch_local_service.py`.

- **A (shipped):** no flag. Port 8139.
- **B (candidate):** `REGENOLD_NEED_TARGET_PROFILE=released`. Port 8140.

Nothing else differs. The launch line of each server prints its `arm_flags`; that line and
`tests/test_r475_released_target_profile.py::test_stage2_user_message_carries_the_profile_target`
are the proof that the arms dispatch different prompts.

## Instrument

The released runner (`regenold-GmbH/eu-ai-act-benchmark-2026` at `033e98f`), unmodified,
through `run_released_runner.py`. Scores from the released `summarize_results.py`.

Judge: `claude-sonnet-5-5` over the local wrapper, standing in for the paper's GPT-5.4. One
judgement per answer. The wrapper does not forward temperature and ignores
`response_format`; a JSON-only instruction is appended to the judge's system prompt. Every
number from this run is therefore a paired comparison under a substitute judge, not a
benchmark score.

## Sample

`random.Random(20261208).sample(range(110), 50)` over the released workbook's row indices.
The official rows are used because only they carry the reference answers and criteria the
released metric needs; 60 rows stay untouched.

- **Screen set** (first 10 drawn): 4, 15, 21, 40, 46, 65, 68, 78, 86, 107. One request per
  arm per row, no judge. Used only to confirm both servers answer and to see realised
  lengths before the gate. Not part of any reported comparison.
- **Gate set, easy mode** (remaining 40): 1, 3, 7, 8, 10, 11, 16, 19, 22, 24, 26, 27, 29,
  33, 42, 43, 47, 50, 54, 56, 57, 61, 66, 67, 70, 72, 73, 75, 76, 79, 80, 82, 83, 92, 93,
  94, 96, 97, 99, 102.
- **Gate set, hard mode** (first 20 of those 40 as drawn): 7, 8, 26, 29, 33, 47, 50, 56,
  57, 66, 67, 73, 75, 76, 79, 80, 82, 83, 96, 97.

## Outcomes

Per row, B against A, on the released formulas.

- **Primary:** answer conciseness, `100 / max(1, answer_words / reference_words)`.
- **Guards:** criteria passed (loose), all criteria passed (strict), expected references
  found at head level and at first-sublevel level, reference conciseness, latency.
- **Reported, not tested:** regulatory tone, the eight-metric overall.

For each outcome: both arm means, mean paired difference, rows where B is better / worse /
equal, and the two-sided exact sign test over the unequal rows.

## Decision rule

Recommend switching the default to `released` only if all of these hold in easy mode and
none is contradicted in hard mode:

1. Answer conciseness: B better on more rows than worse, sign test p < 0.05.
2. Strict correctness: B does not lose significantly (sign test p >= 0.05 against B), and
   the rows where B loses a criterion are listed with the criterion.
3. Head-level reference correctness: B does not lose significantly. Rows where B drops an
   expected head are listed.

Anything else is reported as "no recommendation" with the numbers. Failing to detect a loss
on 40 rows is not proof of none; the write-up says so. Rows where the arms disagree on a
criterion are judged twice more and decided by the majority of three before rule 2 is read.

## Void rules

The comparison is void, and no difference is reported, if any of these holds:

- either server's `/healthz/llm` shows a fallback-served or refused Stage-2 call during
  the run (`fallback_attempts`, `refused` above 0), or `primary_ok` is 0;
- more than 10 % of judge calls fail or return unparsable output in either arm;
- the two arms' row sets differ;
- every non-curated answer is byte-identical between arms.

## Run order

Answers first, judge afterwards, one wrapper job at a time: A easy, B easy, A hard, B hard,
then the judge over the four files. Each run stays under about 30 minutes.

## Changes after the first run

None.

- 8 December 2026, after the screen set and before any judged result: the operator asked for a
  smaller representative sample, judged, to find and fix issues rather than a 40-row gate. The
  easy-mode run was stopped with arm A at 31 of 40 rows. The sample is
  `random.Random(20261208).sample(<the 31 rows arm A had answered>, 20)`: 3 8 19 22 24 26 27 42 43 47 50 54 56 61 66 70 73 75 80 82.
  Files: `sample.{a,b}.*`. With 20 rows the decision rule above cannot be met; the run is
  diagnostic and the default stays unchanged.
