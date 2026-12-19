# R480 — the evidence gaps behind released rows 58 and 65 (IN PROGRESS)

19 December 2026. No app code changed yet. Work stopped at the operator's Claude 5-hour limit (13:23,
resets 15:10 Bucharest).

## Established

* **R479's diagnosis of row 58 is wrong in part.** It came from offline captures. Live
  (`capture_prompts.py --live`), the "fair gender and geographical representation" sentence IS in the
  dispatched message, in both forms the message takes: 17,456 chars when the Stage-0 classifier answers
  (Article 68 in full through the graph block) and 57,855 when it does not (the sentence is only the
  tail of sub-point 68(2)(c), and 68(3)(b) to (d) are missing).
* **Row 65 is confirmed live.** Nothing from Annex VIII is sent, and the Article 71 excerpt holds
  paragraphs 1, 2 and 5: not 3 (deployers) nor 6 (the Commission is the controller).
* **Shared cause:** `select_relevant_paragraphs` ranks by raw shared words and packs whole paragraphs
  into 1,200 chars, so what fits beats what is asked. Articles 68 (3,073) and 71 (2,233) fit at 4,000.
* **The classifier's Groq key allows 100 requests a day** (`openai/gpt-oss-120b`, 429 RPD, 100 used).
  Past that, `classify_intent` falls back to a wrapper call with a 3.5 s timeout, which three of three
  calls exceeded, and returns None. The R479 run had only 4 such fallbacks, so they do not explain its
  latency. Both arms of a comparison must run under the same classifier state.

## Replay (`replay_prompts.py`, `replay_summary.py`): 11 of 48 answers, NOT conclusive

Word patterns, not the judge; one or two answers per arm. All five row 58 facts: short form 2 of 2 as
shipped; long form 0 of 2 as shipped, 1 of 1 with Article 68 in full (the miss is "advises and supports
the AI Office"). Row 65: no arm states the conformity documents, **including the two that were given
Annex VIII in full** (0 of 2): those answers name the Annex's sections without their content. So adding
the annex may not be enough on its own; the 88-word limit may matter. One answer per arm decides nothing.

## Next

1. Finish the replay after the reset (same command; it skips the answers already in `replay.jsonl`).
   `SHORT.json` / `LONG.json` are captures in the session scratchpad `r480/live.json` and `live1.json`;
   the short form needs a working classifier to capture again.
2. Resume the stopped offline design study (run `wf_45c675eb-3e0`): excerpt rule, long delegated
   annex, risks.
3. Then failing tests, the fix, the full suite, and a paired live check with both arms drawn afresh.
4. Correct row 58 in the R479 record.
