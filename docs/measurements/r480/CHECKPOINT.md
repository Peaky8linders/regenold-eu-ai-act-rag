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

## State on 20 December 2026 (not finished; the Claude usage limit was reached)

Done on branch `r480-impl` (local, not pushed): `REGENOLD_LEAD_PROVISION_FULL`,
`REGENOLD_LONG_ANNEX_TEXT`, their tests, and `live_pairs.py` / `run_judge.sh`, which have **not been
run**. 86 related tests pass on the final code; the full suite has not been run on it.

Corrections from the two skeptic reports:

* Row 58 is mostly not missing text. The short live message already holds Article 68 in full, and
  shipped answers still left out gender and geography in 3 of 6; with the article also quoted first
  it was 1 of 6. That difference is not significant. Judge it live before calling row 58 fixed.
* The article-level mutual-reference guard in `citation_focus.py` was written and withdrawn. With the
  route's own arguments it made 2 of 279 recorded answers worse (row 76 keeps `Article 6.3`) and none
  better. An earlier replay that read "0 of 328 changed" was run where the route could not be
  imported, so it did not exercise the rule; ignore it.
* Fixed: "What personal data does the EU database contain?" (Article 71(5)) no longer gets Annex VIII,
  and an annex retrieved ninth or lower is added instead of being neither quoted nor added.
* Open: a question that starts with "And what ..." counts as two asks, so the lead rule can fire on it.
  On rows 48 and 94 the lead rule adds only text the question does not ask about.
* `blast_radius.json` predates these fixes. Re-run it.

Left: the "And what" case, the blast radius, the full suite, an independent review, the live paired
run and judge, then the records in `CLAUDE.md` (including R479's wrong row 58 diagnosis) and a PR.
