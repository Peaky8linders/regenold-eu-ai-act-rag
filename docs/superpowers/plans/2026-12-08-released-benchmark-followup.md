# Released-Benchmark Follow-up Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Calibrate the Stage-2 answer-length contract to the released benchmark's reference answers, make that change measurable with the released harness, and produce a shareable follow-up for regenold.

**Architecture:** One new prompt-side lever, `REGENOLD_NEED_TARGET_PROFILE` (default `r423` = today's bytes; `released` = targets taken from the released reference answers), inside `app/engines/answer_need.py`. One preregistered paired A/B that runs both arms through the unmodified released runner. One document built from data by a script that asserts every number it prints.

**Tech Stack:** Python 3.12 (repo venv), pytest, the released benchmark at `033e98f` in its own uv-managed Python 3.13 venv (`docs/measurements/paper_2611_04546/setup_bench_env.sh`), the local Claude Max wrapper for Stage-2 and for the substitute judge.

**Spec:** `docs/reviews/2026-11-23-released-benchmark-review.md` (findings) and the calibration table in Task 1 (measured 2026-12-08 on the released workbook).

## Global Constraints

- Base branch: `origin/main` at `7c0e2247` (what production runs). Work branch `feat/released-benchmark-followup`.
- A default must not change without a measured gate and the operator's confirmation (AGENTS.md "Requires Confirmation"). Every lever ships default OFF / legacy.
- Every runtime flag read in `app/engines` must be registered in `_engine_cache_key` (`tests/test_r355_cache_key_complete.py`).
- Prompt-side changes are not reference-neutral (AGENTS.md invariant 5): the A/B reports the reference axes too.
- Measure with a paired A/B on a seeded sample, never the full official 110; live judge runs stay under about one hour each (operator directive, 2026-10-25).
- No parallel wrapper jobs. No `NEO4J_AUTO_SEED`. No secrets printed or committed.
- Evidence a document cites is never regenerated underneath it: new runs go to `docs/measurements/r475/`, the 23 November outputs stay untouched.
- Legal version: Regulation (EU) 2024/1689 as adopted, state of affairs 1 May 2026 (pre-Omnibus).
- Commit only when the operator asks.

## Review Focus

- An unknown profile value (`REGENOLD_NEED_TARGET_PROFILE=relased`) must fall back to the legacy targets and log a warning, never crash or half-apply. Test in Task 1.
- With the flag unset the Stage-2 user message must be byte-identical to today's. Test in Task 1.
- A scenario-shaped yes/no ask must get the yes/no target, not the 180-word scenario ceiling, under `released`. Test in Task 1.
- An A/B where both arms dispatch identical prompts must be refused as void, not read as a null result. Check in Task 2.
- A document claim whose source number changed must fail the build. Assert in Task 4.

---

### Task 1: `REGENOLD_NEED_TARGET_PROFILE`

**Files:**
- Modify: `app/engines/answer_need.py` (constants near :93-98 and :142; `answer_need()` :406-496; `concise_limits()` :641-654)
- Modify: `app/routes/regenold.py` (`_engine_cache_key`, beside `REGENOLD_NEED_PROPORTIONAL_CONTRACT` near :1779)
- Test: `tests/test_r475_released_target_profile.py`

**Calibration (released workbook, 110 rows, estimator run on each question):**

| Group | n | Reference median (words) | Stated today (words) |
| --- | ---: | ---: | ---: |
| Yes/no asks | 31 | 34 | 120 |
| Other asks | 79 | 60 | 120 |
| Scenario asks | 12 | 36.5 | 120, ceiling 180 |
| Reference chars per word | | 6.56 | 5.4 assumed |

**Interfaces:**
- Produces: `target_profile() -> str` returning `"r423"` or `"released"`; under `released`, `answer_need()` returns `target_words = 34` for a yes/no ask and `60` otherwise, plus `8` words per engaged item beyond the first on an anchored ask, capped at `110`; `target_chars = round(target_words * 6.5)`; `concise_limits()` returns `(need.target_words, min(4, max(2, need.items + 1)))` for every ask, scenario included.

- [ ] **Step 1: Write the failing tests** in `tests/test_r475_released_target_profile.py`:
  - `test_default_profile_is_byte_identical`: with the env var unset, `answer_need("Which article of the EU AI Act governs human oversight measures?", "")` has `target_chars == 650` and `target_words == 120`; `target_profile() == "r423"`.
  - `test_released_yes_no_target`: with `released`, a yes/no ask (`"Is every Annex III AI system automatically high-risk?"`) has `target_words == 34`, `target_chars == 221`.
  - `test_released_direct_target`: with `released`, the human-oversight ask has `target_words == 60`, `target_chars == 390`.
  - `test_released_items_scale_and_cap`: an anchored ask engaging N items gets `60 + 8*(N-1)`, never above `110`.
  - `test_released_scenario_gets_no_180_ceiling`: a 15+ word scenario yes/no ask has `concise_limits(...)[0] == need.target_words` and at most 4 sentences.
  - `test_unknown_profile_falls_back_and_warns`: `=relased` yields the legacy numbers and one `WARNING` log record.
  - `test_shape_clause_states_the_released_target`: `shape_directive(need)` contains `"about 34 words"` under `released` and `"about 120 words"` unset.
  - `test_profile_is_in_the_engine_cache_key`: `_engine_cache_key` differs between the two values for the same question.
- [ ] **Step 2: Run** `pytest tests/test_r475_released_target_profile.py -q`. Expected: FAIL (`target_profile` undefined).
- [ ] **Step 3: Implement** `target_profile()` (fresh `os.environ` read, allow-list of the two names, warning on anything else) and branch `answer_need()` / `concise_limits()` on it. The legacy branch keeps every existing constant and line order.
- [ ] **Step 4: Register** the flag in `_engine_cache_key`.
- [ ] **Step 5: Run** `pytest tests/test_r475_released_target_profile.py tests/test_r423_need_proportional_contract.py tests/test_r448_concise_contract.py tests/test_r355_cache_key_complete.py -q`. Expected: all pass.

### Task 2: Preregistered paired A/B (runs when the wrapper is signed in)

**Files:**
- Create: `docs/measurements/r475/PROTOCOL.md`, `docs/measurements/r475/run_ab.sh`, `docs/measurements/r475/analyse_ab.py`
- Reuse: `docs/measurements/paper_2611_04546/sample_run_2026-11-23/{launch_local_service,regenold_adapter,run_released_runner,cross_check}.py`

**Interfaces:**
- Consumes: Task 1's flag. Arm A = code defaults; arm B = arm A plus `REGENOLD_NEED_TARGET_PROFILE=released`.
- Produces: `docs/measurements/r475/{easy,hard}.{a,b}.judged.json` and `ab_result.json` with, per axis, both arm means, the paired difference, wins/losses/ties and the two-sided sign-test p-value.

- [ ] **Step 1: Write `PROTOCOL.md` before any run**: sample `random.Random(20261208).sample(range(110), 50)`, first 10 = screen set (dispatch check only), remaining 40 = gate set, first 20 of those = hard subset; primary outcome answer conciseness (released formula); guard outcomes answer correctness loose/strict (no significant loss; report discordant rows), reference loose/strict/conciseness, overall; judge `claude-sonnet-5-5` over the wrapper, one judgement per answer, discordant rows re-judged twice; void rules (any fallback-served row, identical dispatched prompts, judge failure rate above 10 %).
- [ ] **Step 2: Write `run_ab.sh`**: start arm servers on ports 8139/8140 via the launcher's `--set`, prove the arms differ (one request per arm, compare the `ANSWER SHAPE` line in the service log or the answer length on the screen set), collect answers with `--judge deferred` (A then B, sequential), then `--rejudge` with the wrapper judge.
- [ ] **Step 3: Write `analyse_ab.py`** using the released `summarize_results.summarize` per arm and a paired per-row comparison; exit non-zero when a void rule trips.
- [ ] **Step 4: Dry-run `analyse_ab.py`** on the 23 November judged files as both arms. Expected: every difference 0, verdict "void: arms identical".
- [ ] **Step 5: Run the A/B** once `curl 127.0.0.1:8000/v1/chat/completions` answers; record the outcome in `docs/measurements/r475/CHECKPOINT.md`.

### Task 3: Correct the 23 November review

**Files:**
- Modify: `docs/reviews/2026-11-23-released-benchmark-review.md`

- [ ] **Step 1:** State that the sample ran on local `main` at `a119f637`, three commits behind production (`7c0e2247`), and that findings A and B were re-verified on `7c0e2247`.
- [ ] **Step 2:** Add the findings measured on 2026-12-08: row 14's key (`Article 50.4` where the reference answer paraphrases Article 50(5)), the 42/48 and 14/16 denominators in the text around Tables 6 and 7, and the length calibration table from Task 1.

### Task 4: Follow-up document for regenold

**Files:**
- Create: `docs/measurements/r475/build_followup.py`, output `docs/reports/Benchmark-Follow-up-2026-12-08.html`

**Interfaces:**
- Consumes: the released workbook (via `setup_bench_env.sh`), `released_harness_probe.json`, the 23 November judged files.

- [ ] **Step 1: Write `build_followup.py`** in the house style of `docs/reports/Appendix-Expert-Review-2026-11-03.html` (same CSS variables). Page 1: title, one introduction, the observations table, a short reading guide. No flag names, round numbers or function names in the document.
- [ ] **Step 2: Assert every fact** before rendering: each quoted criterion, reference answer and Act passage is a verbatim substring of its source; each number is recomputed from the workbook or the result files; the build fails otherwise.
- [ ] **Step 3: Build** and open the HTML; check that no placeholder or internal name remains.
- [ ] **Step 4: Independent fact-check** by a fresh agent against the workbook, the paper text and the adopted Act before the document is called ready.
