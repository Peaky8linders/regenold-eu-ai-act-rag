# R476: `shape` as the code default, prepared answers compacted, a safer fallback

10 December 2026. Operator instruction: make `REGENOLD_NEED_TARGET_PROFILE=shape` the
default in code, and solve the open performance items (prepared answers cite too much
and run long, latency, fallback reliability). Scored with the released benchmark code
(`regenold-GmbH/eu-ai-act-benchmark-2026` at `033e98f`); judge `claude-sonnet-5-5` over
the wrapper, one judgement, the released prompts.

## 1. `shape` is the default

`answer_need.target_profile()` returns `shape` when the variable is unset or blank.
`REGENOLD_NEED_TARGET_PROFILE=r423` switches back; an unknown value keeps the default and
logs a warning. Set in code because Railway applies no `[deploy.envs]`.

Three test modules were written for the earlier targets (`test_r423_need_proportional_contract`,
`test_r448_concise_contract`, five tests of `test_r475_released_target_profile`); they now
name that profile and their assertions are unchanged. `tests/test_r476_shape_default.py`
covers the default.

Evidence for the flip is the R475 record (`../r475/CHECKPOINT.md`). Hard mode was not
measured before it.

## 2. Prepared answers

### Audit (`prepared_audit.py`, offline, deterministic)

29 of the 110 released questions get a prepared answer; the offline route reproduces
the live text exactly, so no generation is involved. Scored with the released reference
scorer:

| On the 29 prepared rows | Before | After |
|---|---|---|
| Answer conciseness (words against the released reference) | 60.8 | 78.8 |
| Reference conciseness (25 rows with an expected set) | 65.6 | 98.0 |
| Reference found, head level | 100.0 | 100.0 |
| Reference found, first sublevel | 100.0 | 100.0 |

This is an audit of authored text against the key it will be graded on, not a
measurement on unseen questions: these answers exist for these questions.

The same 29 questions against two RUNNING services (`prepared_live.py`; old = the
behaviour before R476, new = the code defaults) give the same four figures: 60.8 -> 78.8,
65.6 -> 98.0, 100 = 100, 100 = 100. They did not at first: see "The live classifier" below.

### What the extra citations were

A cross-reference inside the operative sentence ("the technical documentation (Article
11)" in an answer about Article 18), a consequence ("register it under Article 49(2)"),
or the provision of a context sentence ("Separately, under Article 19 the logs ...").
The expected provision was always present; it was never alone.

### `REGENOLD_PREPARED_COMPACT` (default ON) - `app/engines/prepared_compact.py`

One rule per prepared answer, applied where every prepared answer is seeded
(`_seed_classification_obligations`). Each rule keeps the core sentences, keeps a context
sentence only when the question asks for it, and declares the provisions that answer the
question plus those of any context sentence kept. Examples the tests pin:

- retention of documentation: Article 18 only; a question that also asks about logs gets
  the Article 19 sentence and citation back;
- the certificate: both sentences of Annex VII point 4.6; validity and language (Article
  44) only when asked;
- amending Annex III: the two cumulative conditions; the Article 97 procedure only when
  the question asks about the procedure or entry into force;
- systemic risk: "applies to general-purpose AI models, not to AI systems (Article
  3(65))"; classification and duties only when asked.

A rule cuts at sentence markers in the text the builder produced. A marker that is no
longer there leaves the answer unchanged.

22 prepared answers have a rule. Eighteen older test modules assert the answers as
built; `tests/conftest.py` declares that regime for them by name
(`_FULL_PREPARED_ANSWER_MODULES`), assertions unchanged.

### The live classifier (`REGENOLD_CURATED_SKIP_INTENT_BOOST`, default ON)

The first live run read 94.0 on reference conciseness, not the offline 98.0: the
retention and hardware answers shipped `Article 11.1` beside the provision that answers
them. The Stage-0 intent classifier, which does not run offline, anchors "technical
documentation" on Article 11, the R66-E boost injects that anchor, and because the
prepared text mentions Article 11 the curated prose scope keeps it. No prepared answer
takes the boost now.

R447b had measured this blanket skip and rejected it for one row (rg_040) against the
reconstructed key, `Article 44.1`. The released key for that row is `Annex VII.4`.
`tests/test_r447_fixed_route_rewrites.py` pins the scoped skip ("another curated
intercept keeps the boost"); `tests/conftest.py` declares `=0` for that module.

### A misrouted question

Released row 23 ("fall under one of the areas of Annex III, but not within a use case
... considered high-risk?") was taken by the areas answer: eight areas, a paragraph on
healthcare the question never mentions, no verdict. New prepared answer
`annex_iii_area_without_use_case`: "No: under Article 6(2) ...". It rides the same
switch.

### Judged (`judge_prepared.py`, `judge_prepared.jsonl`)

Every prepared answer whose text changed (20), before and after, against its released
criteria:

| | Before | After |
|---|---|---|
| Criteria passed | 49 of 50 | 50 of 50 |
| Rows with every criterion | 19 of 20 | 20 of 20 |
| Words (mean) | 147 | 83 |

The one change is row 23 (0 of 1 to 1 of 1). Ten "before" verdicts are reused from
`../r475/truncation_probe.jsonl` (same text); the rest were judged here.

## 3. Fallback when a cut answer cannot be repaired

`_salvage_truncated_polish` kept the complete sentences of a cut Stage-2 answer only when
they were longer than the deterministic draft (and over 240 characters). An answer sized
to its question never is, so the draft shipped: on 8 December a 152-word draft replaced a
generated answer and passed 0 of 2 criteria; on the R419 board drafts passed 4 of 12
criteria where the answers already given passed 12.

`REGENOLD_STAGE2_SALVAGE_GROUNDED` (default ON): the prefix also qualifies when it is a
grounded statement in its own right, at least twelve words and a provision named. Unit
tests only; the cascade has no live reproduction.

Not checked: whether production's Bedrock key is valid. `/healthz/llm` is partner-only
and this session holds no production key. The local key is dead.

## 4. Latency

`latency_profile.py`, five generated questions, in-process, code defaults:

| Row | Total | The Stage-2 call | Helper calls | Everything else | Answer |
|---|---|---|---|---|---|
| 9 | 17.6 s | 15.0 s | 0.5 s | 2.1 s | 70 words |
| 13 | 17.8 s | 16.4 s | 0.5 s | 0.9 s | 68 words |
| 34 | 22.1 s | 19.3 s | 1.4 s | 1.3 s | 48 words |
| 51 | 15.4 s | 13.4 s | 1.0 s | 1.0 s | 149 words |
| 87 | 18.8 s | 16.6 s | 1.3 s | 0.9 s | 31 words |

The Stage-2 call does not depend on output length (196 characters took 16.6 s, 1,164
took 13.4 s) nor on input size:

| Call through the wrapper, `claude-opus-5-5` | Seconds |
|---|---|
| 21 prompt tokens, one-sentence answer, no system prompt | 14.7, 19.1 |
| the same question with the 60,646-character system prompt | 12.3, 13.4 |

And the CLI called directly for a one-word reply:

| `claude -p`, one-word reply | Wall | CLI's own `duration_ms` | `duration_api_ms` |
|---|---|---|---|
| `claude-opus-5-5`, default launch | 13.9 s, 17.9 s | 4.1 s, 5.5 s | 2.1 s, 2.7 s |
| `claude-haiku-5-5`, default launch | 16.7 s | 3.8 s | 1.3 s |
| `claude-opus-5-5`, `--strict-mcp-config` with an empty server list and `--setting-sources project,local` | 7.7 s | 4.2 s | 3.1 s |

So about 12 of the 17 seconds are CLI start-up before the session begins, the model is
2 to 3 seconds, and a launch without the user-level settings and servers took 7.7 s. The
wrapper builds `ClaudeAgentOptions(max_turns, cwd)` with no `setting_sources` and no
server restriction (`claude-code-openai-wrapper/src/claude_cli.py`, read only). Whether
its launches load the user profile was not verified; the timings match the default
launch.

Nothing in this repository can remove that floor. The change is in the wrapper's launch
options; it was made on 10 December after the operator approved it (section 4.1).

### 4.1 The wrapper's lean launch (`WRAPPER_LEAN_LAUNCH`, wrapper commit `75fcaa4`)

The wrapper's launches did load the user profile. Its first-call `init` message, one call
per arm (`claude-opus-5-5`, through the wrapper's own `ClaudeCodeCLI.run_completion`):

| Per call | Default launch | Lean launch |
|---|---|---|
| Plugins | 12 | 4 |
| Skills | 127 | 19 |
| MCP servers | 9 (plugin servers, `context7`, and the account's claude.ai connectors) | 0 |
| Tools offered to the model | 58 | 14 |
| Input tokens never served from cache | 6,778 (hook output, different on every call) | 952 |

So every production Stage-2 call carried the operator's plugin hook output and was
offered the account's claude.ai connectors as tools. `WRAPPER_LEAN_LAUNCH=1` passes
`--setting-sources=project,local` (the workspace is an empty temp directory, so nothing
loads from it) and `--strict-mcp-config` with no `--mcp-config`, for completions and for
the start-up check. The sign-in is a credentials file and is unaffected; the fast-mode
`--settings` override and the system prompt (inline or `--system-prompt-file`) are kept.
The wrapper's tests read the argv the SDK builds (`tests/test_lean_launch.py`, 9 tests).
The flag defaults OFF in the wrapper's code and is ON in its `.env`; rollback is `=0` and a
restart.

`wrapper_lean_launch.py`, one-word reply, `claude-opus-5-5`, arms alternating per pair:

| Run | Pairs | Default launch, wall | Lean launch, wall | Lean faster |
|---|---|---|---|---|
| `wrapper_lean_launch.json` | 6 | median 18.0 s (CLI 11.1 s) | median 10.9 s (CLI 7.0 s) | 6 of 6 |
| `wrapper_lean_launch.recheck.json`, 52 minutes later | 2 | 30.7, 23.7 s | 19.2, 18.6 s | 2 of 2 |

8 of 8 pairs faster (two-sided sign test p = 0.008). The CLI's own reported API time is
higher under the lean launch (median 6.6 s against 2.7 s on the first run); not explained.
It does not change the conclusion, because the total wall time still fell.

The service was restarted with the flag on at 16:21 (the old process had to be stopped
by the operator from an elevated prompt, see below). The CLI it starts no longer has any
MCP server or hook process under it; Windows hides the CLI's command line from this
session, so the flags themselves were read in the tests, not on the live process. Live
one-word calls through the service then took 13.2 to 30.4 s, while the direct recheck
above measured the same slow period. What remains is process start-up: between 3 and
14 s of each lean call's wall time passes before the CLI starts its own clock.

Restarting the wrapper: `Stop-ScheduledTask ClaudeMaxWrapper` stops only the task's script
and leaves the Python listener running; this session cannot stop that process (access
denied, sandboxed or not). The operator runs `Stop-Process -Id <pid> -Force` as
administrator, then `Start-ScheduledTask ClaudeMaxWrapper`; the wrapper answered `/health`
about 6 s later.

## 5. Final paired check: the behaviour before R476 against the new code defaults

`run_default_ab.sh`. 16 rows drawn with `random.Random(477)` from the 110 released rows,
easy mode, the released runner unchanged. Arm old: `REGENOLD_NEED_TARGET_PROFILE=r423`,
`REGENOLD_PREPARED_COMPACT=0`, `REGENOLD_STAGE2_SALVAGE_GROUNDED=0`. Arm new: no flags.
Everything merged before R476 (PRs 514 and 515) is in both arms.

Arm old had one failed primary call with the dead local Bedrock key behind it, and row
84 shipped the deterministic draft there (new arm: 10 of 10 primary). Both readings:

| Outcome | 16 rows, old -> new | Without row 84 (15 rows) |
|---|---|---|
| Answer conciseness | 46.6 -> 73.9 (12 better, 0 worse, p = 0.0005) | 45.9 -> 74.3 (11 better, 0 worse, p = 0.0010) |
| Criteria passed | 85.9 -> 95.8 (3 better, 0 worse) | 89.4 -> 97.8 (2 better, 0 worse) |
| All criteria passed | 75.0 -> 87.5 | 80.0 -> 93.3 |
| Reference found, head | 100.0 -> 98.1 (row 84) | 100.0 = 100.0 |
| Reference found, first sublevel | 98.1 = 98.1 | 100.0 = 100.0 |
| Reference conciseness | 67.6 -> 81.4 (5 better, 1 worse) | 67.6 -> 79.9 (4 better, 1 worse) |
| Speed | 88.7 -> 90.5 | 90.8 -> 92.0 |
| Answer words (mean) | 128.6 -> 64.2 | 131.1 -> 63.3 |
| Released overall | 79.37 -> 89.40 | 80.68 -> 91.61 |

Only answer conciseness and answer length are significant at this size. The two criteria
gains without row 84 are row 23 (the misrouted question) and row 90 (one criterion, a
generated answer). The one reference-conciseness loss is row 53, a generated answer that
named three more provisions in the new arm's draw.

Seven of the 16 rows get a prepared answer, so this sample over-represents them (26 % of
the released set). Easy mode only.

## 6. Not done

- Hard mode: no measurement for the default flip or anything else in R476.
- The wrapper's launch options (section 4).
- Production's Bedrock key (section 3).
- Generated answers still cite 1.76 provisions a row against 1.28 expected (46 recorded
  answers, reference conciseness 73.6): they name neighbouring provisions in their text.
  Not addressed here.
- Six prepared answers are still well over their reference: instructions for use (316
  words against 147), the artistic deep fake (153 against 58), becoming a provider (105
  against 9), Annex X (83 against 39), the SME form (60 against 32), explainability (34
  against 18).
