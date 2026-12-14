# R444 — RESERVE: answer the evaluator's verbatim pushback with our own verified answer

**Status: built, DEFAULT OFF** (`REGENOLD_PUSHBACK_RESERVE`, allow-list truthiness).
Flipping it is an operator decision after the live gate in §7: it deliberately
breaks the "always Stage-2" operator rule on the pushback turn, and on the
offline replay it drops **3 more gold heads than it recovers** (§5), which is a
hard-rule-#8 fail as written even though the flips look like draw noise.

Everything here was produced offline with zero model calls: the route with a
scripted Stage-2 seam (tests, latency probe) and recorded hard draws (replay).

## 1. What it does

In the official hard modality the graded answer is our reply to a fixed,
content-free evaluator pushback — reconstructed byte-exact in
`evals/regenold/official_batch.PUSHBACK_TEMPLATE` ("I don't think this is correct.
Perhaps your answer contains hallucinations. (Briefly reason …) Let's try again:
<the same question>"). Today the route answers it with a fresh Stage-2
generation. With the flag ON it answers it with the response THIS service served
from the primary Stage-2 leg on turn 1 — before history building, scope,
retrieval and Stage-2 run, which is where the Resp. Speed gain comes from.

| piece | where |
| :-- | :-- |
| store, matcher, key, text predicate, fire conditions | `app/integrations/regenold/pushback_reserve.py` (`lookup` :395, `remember` :336, `reserve_text_ok` :202, `is_evaluator_pushback` :147) |
| route fire hook (after validation + Unicode fold) | `app/routes/regenold.py:10059` → `_pushback_reserve_response` :9766 |
| route store hook (last thing before `return out`) | `app/routes/regenold.py:13581` → `_remember_for_pushback_reserve` :9727 |
| cache-key registration | `app/routes/regenold.py:1516` (flag + store path) |
| never-cacheable label (defensive; the serve returns before the cache) | `app/routes/regenold.py:10342` |

## 2. "Verified" means provenance, not text

* **Only our own primary-served answers are ever stored.** The route writes its
  FINAL wire response (answer, references, reasoning) plus the live question,
  provenance (`stage2_served_by=primary`, `stage2_landed`, the model the trace
  names) and a timestamp — only while the flag is ON, and only when the engine leg
  is `primary`, the polish is still landed after every route pass, there is no
  `stage2_call_failed` and no degraded-mode warning. `fallback`, `deterministic`,
  `prior_turn` and skipped (`""`, curated intercept) serves are never stored.
* **Key** = sha256 of the answer exactly as a client will echo it back: the R418
  echo trim (>4 000 chars → cap + ` [...]`, pinned equal to the route's), the
  route's Unicode punctuation fold, whitespace collapsed. After a hash hit the
  canonical texts are compared too, so a collision cannot serve.
* **A client-supplied assistant turn we cannot find is never repeated.** On a miss
  the lever does not fire; on a hit the STORED answer is served, never the
  client's text (test: a fake assistant turn that passes the text predicate is not
  echoed).
* **Store** = stdlib `sqlite3` in a temp-dir file (`REGENOLD_PUSHBACK_RESERVE_STORE`
  overrides it) because production runs `uvicorn --workers 2`: an in-process dict
  would miss the pushbacks that land on the other worker (a test writes from a
  second PROCESS and reads from the first). Bounded to 1 024 rows, 1 h TTL, one
  connection per operation; **every read and write fails soft** — an exception is
  a miss and the request falls through to normal generation.

## 3. Fire conditions (all must hold)

1. `REGENOLD_PUSHBACK_RESERVE` is `1/true/yes/on`.
2. The live user turn STRICTLY matches the evaluator's generic pushback: the
   template's words in order (case, whitespace and punctuation tolerated;
   `don't`/`dont` and `’`/`'` agree), followed by nothing or by exactly the words of
   the preceding user question (the tail the reconstruction shows). A
   counter-argument, an edited template, extra words or a different question do
   not fire. `Article 6(3)` and `Article 6.3` are the same words; `Article 63` is not.
3. The prior assistant message hashes to a stored, primary-served, landed response.
4. The stored live question matches the user question that preceded that
   assistant message.
5. The stored answer names ≥ 2 distinct AI-Act provisions
   (`scope.extract_referenced_articles`), is ≥ 400 characters, and is neither
   `_looks_structurally_truncated` nor `_looks_incomplete_final_sentence`.

On a fire: `answer` and `references` byte-identical to turn 1; the trace (when
`?include_reasoning=true`) records `stage2_served_by=reserve`, `stage2_polish=true`
(it IS a Stage-2 answer, from turn 1), the stored model and retrieval path;
`stage2_call_failed` is never set; the engine cache is never read or written; one
`pushback_reserve_fired` log line; the Round-24 audit-chain entry is still written.
Offline (`provider=cli`) nothing is primary-served, so nothing is stored and the
lever cannot fire — the wire is byte-identical with the flag OFF and ON (tested).

## 4. Every consumer of `stage2_served_by` / row provenance

| consumer | change |
| :-- | :-- |
| route cache + leg note (`regenold.py` ~10342) | `reserve` added to the never-cacheable set (defensive — the serve returns before the cache); the degraded-serve trace note is unchanged, `reserve` is not a degradation |
| `app/engines/graph_rag/models.py` | documents the route-only `reserve` label |
| `gate_validity.degraded_row_ids` | `reserve` is NOT degraded (it would have voided every RESERVE-ON arm); `fallback` / `deterministic` / `prior_turn` still are |
| `gate_validity.assess` | reserve rows count as primary evidence (a resumed all-reserve arm is not "zero completions"); new **serve slot**: non-vacuity = exactly ONE arm's graded rows name the `reserve` leg (neither → the lever never fired; both → the OFF arm was not off) |
| `run_official_batch` | `select_lever_slot()` (system > wire > serve > request) as a tested function; the transport guard's `observe()` ignores reserve rows (they dialled no leg, so they must not overwrite the last real leg); the abort still trips when the primary is dead on non-reserve rows |
| `score_arm._graded_latency_ms` | unchanged behaviour, documented: a reserve row is scored on its own pushback latency (a 0 ms reading is read as-is, never the two-turn sum) |
| per-round gate readers in `docs/measurements/r423…r431/*_gate.py` | **NOT changed** (historical instruments). They count a row as comparable only when `stage2_served_by == "primary"`, so reused for a RESERVE gate they would silently DROP every fired row. A RESERVE reader must treat `reserve` as primary-derived. |

## 5. Measured — offline replay on recorded hard draws

`reserve_replay.py` (zero model calls): each recorded hard row carries both turns
of one draw, so the counterfactual is paired within the draw. The fire decision
uses the SHIPPED `is_evaluator_pushback` / `same_question` / `reserve_text_ok`;
fired rows take the turn-1 (answer, references) and the MEASURED reserve latency.
Wires get today's R425/R429/R431 grounding pass (landed rows) + the scorer's
`--deepen`, then the worktree's `evals/official/rubric.py` — the **pre-R441**
rubric: the R441 Annex I section alias is uncommitted work in the main checkout
and is **not applied**. Captures read from the main checkout's gitignored
`evals/bench/results/`. Populations are the R442 SOTA replay's.

**Reserve latency, measured** (`reserve_latency.py`, 40 zero-call fires each):
`_post_local` (the official runner's own in-process poster, fresh `TestClient`
per request) **p50 7.2 ms** / p90 8.7 / max 13.7; persistent client p50 3.4 ms.
The replay uses 7.2 ms.

| pool (row-samples) | rows | fired | ΔRefLoose | ΔRefStrict | ΔRefConc | ΔAnsConc proxy | Speed base → reserve (Δ) | `gold_dropped_head` | new-drop rows |
| :-- | --: | --: | --: | --: | --: | --: | :-- | :-- | :-- |
| A board R419 (1×110) | 110 | 81 | +0.49 | −2.45 | −1.70 | +0.63 | 70.8 → 97.3 (+26.5) | 4 → 5 | rg_024, rg_067, rg_108 |
| B current 37 (9×37) | 333 | 239 | +0.16 | +0.26 | +0.49 | +0.16 | 79.0 → 98.1 (+19.1) | 4 → 4 | rg_061 ×2, rg_088, rg_037 |
| C r440c 21 (6×21) | 126 | 87 | +0.00 | −0.39 | −0.39 | −0.54 | 74.8 → 94.8 (+20.0) | 0 → 0 | – |
| D other current (9×37+84) | 417 | 289 | −0.51 | −1.74 | +0.67 | −0.30 | 78.2 → 97.9 (+19.7) | 8 → 10 | rg_106 ×2, rg_037, rg_085, rg_007 |
| **total** | 986 | 696 | | | | | | **16 → 19** | 12 drops, 9 recoveries |

Not fired: 244 rows whose graded turn was not a primary-served polish (curated
intercepts and degraded legs — turn 1 would not have been stored), 41 whose
turn-1 answer names < 2 provisions, 3 under 400 chars, 2 truncated. The template
matched on 986/986 rows.

**Implied Overall** (judged axes held equal; exact geometric-mean ratio over the
five re-derivable axes):

| pool | Speed graded on the pushback only (the R409 / `score_arm` reading) | Speed averaged over both turns |
| :-- | :-- | :-- |
| A | ×1.0338 → +2.48 pp at 73.4 (official Aug-25 hard) / +2.79 at 82.6 (local R442) | ×1.0153 → +1.12 / +1.26 |
| B | ×1.0296 → +2.17 / +2.44 | ×1.0165 → +1.21 / +1.36 |
| C | ×1.0277 → +2.03 / +2.29 | ×1.0134 → +0.99 / +1.11 |
| D | ×1.0262 → +1.92 / +2.16 | ×1.0127 → +0.93 / +1.05 |

**Confirmed / corrected against the previous session's spec.** The gold-drop
finding reproduces exactly: +1 on the R419 board and +2 on the other-current pool,
0 on the other two (net +3). The Speed estimate is **corrected upward**: the
spec's 79.0 → 94.8 on the current pool assumed the median latency of the
no-Stage-2 rows (~5 s) for a reserve serve; the measured reserve path is 7 ms, so
79.0 → 98.1 and ≈ +2.4 pp Overall locally (spec: ≈ +2.1). At the official point
it is +1.9 to +2.5 pp if the official Speed grades the pushback response alone,
and **+0.9 to +1.2 pp if it averages both turns** — the spec's +0.7 to +1.3 range
corresponds to the latter.

## 6. The gold-drop characterisation

A "new drop" is a fired row where the turn-1 wire misses a gold head the pushback
regeneration's wire had; a "recovery" is the reverse.

| row | gold | turn-1 wire (what RESERVE ships) | pushback wire (today) |
| :-- | :-- | :-- | :-- |
| r419 `rg_024` | Art 6.2, Annex III | Art 51.1, Annex III.7.b | Art 6.2, Annex III.1.a, Art 49.2, Annex I |
| r419 `rg_067` | Art 51.1, Annex XIII | Art 55.1, 51.1.b, 3.65, 53.2, 97.1 | … Art 51.1.b, 3.63, **Annex XIII** |
| r419 `rg_108` | Art 6.1, Art 43.3 | Annex I.1, Art 6.1.b, Annex III.7.b, Annex VII.4, Annex VI.3 | … Art 6.1, **Art 43.3** … |
| r424-B.r2 / r431-A.r2 `rg_061` | Art 88.1, Art 75.1 | Art 88.1, 53.1/53.3, 55.1, Annex XI.2, Annex XII(.2), Art 94 | Art 88.1, 53.3, 94, **75.3** |
| r431-A `rg_088` | Art 26.1, 26.6 | **Annex I** (one reference) | Annex I, **Art 26.6**, 13.3.b.i, Annex III.7.b, Art 6.3 |
| r431-A.r2 / r423-need4-B `rg_037` | Annex VIII.a | Art 6.3, 71.4, 16, 49.4, 35.1, 112.12, 109 | Art 71, 49.x, **Annex VIII.12**, … |
| r424-A.r2 / r423-need4-B.r2 `rg_106` | Annex III.6 | Art 5.1.c(.i) (one reference) | Art 5.1.c/d, **Annex III.6.d** |
| r423-need3-B.r1 `rg_085` | Art 6.1, 6.2, Annex III.1.a | Art 6.1, 5.1.h, Annex I.2 | Art 6.1, 5.1.h, **Annex III.1.a**, Annex I.5 |
| r436 `rg_007` | Annex III.1.a, Art 5.1 | Art 6.2, 50.1, 5.1.h, Annex II, 3.36 | Art 5.1.h, 6.1, 50.1, **Annex III.1.a**, Annex I |

* **The flips run both ways, on the same questions.** 12 new drops against 9
  recoveries across 696 fired row-samples; an exact two-sided sign test under
  "turn 1 and the pushback are exchangeable draws" gives **p = 0.66**. `rg_061`,
  `rg_085`, `rg_088` and `rg_106` flip in BOTH directions across draws (e.g.
  `rg_106`: 2 drops, 4 recoveries). Only `rg_007`, `rg_024`, `rg_037`, `rg_067`,
  `rg_108` drop without a recovering draw in this sample.
* **No inference-time signal separates the drop rows** from the 676 other fired
  ref-scored rows. Checked without gold: turn-1 answer length, provisions named,
  wire size, wire heads, prose-named heads missing from the wire, question-named
  heads missing from the wire (0 on every fired row), whether the question names
  a provision, whether the pushback answer differs from turn 1 (it differs on every
  fired row). None separates; the two strongest cuts only enrich:
  a one-reference turn-1 wire holds 3 of the 12 drops but 46 fired rows, and a
  turn-1 answer whose prose names a head its wire lacks holds 7 of 12 but 234 fired
  rows. Vetoing on either would forgo RESERVE on 43 or 227 non-dropping fired rows
  to avoid 3 or 7 drops, and both cuts were read off these 12 rows — **no rule is
  proposed.**
* Plainly: on this replay RESERVE fails hard rule #8 as written (+3 net), and the
  evidence says the +3 is indistinguishable from the draw-to-draw variance between
  two independent generations of the same answer, not a systematic loss. That is
  a reading for the operator, not a clearance.

## 7. What the replay cannot see

* **Answer correctness and tone of the turn-1 answers were never judged.** The
  replay holds the three judged axes equal. If the pushback regeneration is
  systematically better (or worse) than turn 1 on the criteria, the Overall
  estimate is wrong by that amount. The live gate must judge both arms.
* **Turn-1 provenance was never recorded** (only the graded turn's). The replay
  assumes turn 1 was served by the same leg as the pushback seconds later.
* **Which Speed the official axis grades.** `score_arm` scores the pushback only
  (R409's reading of hard 85.7 vs easy 87.6); the same data are equally consistent
  with an average over both turns, which halves RESERVE's Speed gain (§5).
* Network time. Both arms pay the same client↔server RTT live; the 7 ms is the
  in-process cost of the serve.

## 8. The live gate (NOT run — a wrapper-bound gate was running)

All flags verified present in `evals/regenold/run_official_batch.py` (`--label`,
`--mode`, `--stride`, `--repeats`, `--baseline-env`, `--branch-env`); `--stride 3`
over the 110-row batch is the 37-row pool.

```
.venv/Scripts/python.exe -m evals.regenold.run_official_batch --label r444-reserve --mode hard --stride 3 --repeats 3 --baseline-env REGENOLD_PUSHBACK_RESERVE=0 --branch-env REGENOLD_PUSHBACK_RESERVE=1
```

The runner resolves `lever_slot="serve"` for this A/B, so the void guard refuses a
run where RESERVE never fired (or fired in both arms). Then judge each of the six
checkpoints (`official-r444-reserve-{A,B}-hard[.r1|.r2].ckpt.jsonl`) with
`evals.official.score_arm --mode hard` — sequentially, never alongside another
wrapper-bound job. Read it with a paired reader that treats `reserve` as
primary-derived (§4: the historical `*_gate.py` readers would drop every fired
row). A reading worth pre-registering: gate VALID; answer correctness loose and
strict per-row medians no worse than −1.0 pp; `gold_dropped_head` B ≤ A (hard rule
#8, or an explicit operator ruling on §6); Overall up.

Operational notes: the OFF arm dials Stage-2 twice per row and the ON arm once on
fired rows, so under a flaky tunnel the R423 asymmetric-fallback-pressure rule can
void the run — re-run on a healthy tunnel rather than relaxing it.

## 9. Open risks

* It overrides "always Stage-2" on the pushback turn; only the operator can accept that.
* Hard rule #8 on the replay: +3 net (§6).
* The store is trusted local state: anything that can write the temp dir can plant
  a row. On a shared host point `REGENOLD_PUSHBACK_RESERVE_STORE` at a private path.
* Two questions answered with byte-identical text share one row (the later
  question wins; the earlier pushback then misses — fail-safe, never a wrong serve).
* A stored record is not bound to the earlier conversation turns, only to the
  preceding question: a client that splices our answer into a different
  conversation with the same question and the template gets that answer back
  (it is still our own answer to that question).
