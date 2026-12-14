# R448 late records (27 and 28 September 2026)

Committed on 14 December 2026 from the `fix/r448-quality-first-reports` worktree, where they were left
untracked after PRs #471 and #472 merged. Nothing here changes code.

| record | what it is |
| :-- | :-- |
| `paid-screen-rg037-rg085-20260927/` | the R448 concise contract OFF and ON, 3 generations per arm on rows 37 and 85, each answer judged 3 times (Bedrock Qwen 3 235B, grouped). Script: `paid_paired_screen_rg037_rg085.py` |
| `paid-stratified-list-scenario-20260928/` | the same OFF/ON pair on 12 rows fixed before generation (6 list questions, 6 scenarios), 72 generations, 216 judge calls. Script: `paid_paired_stratified_list_scenario.py`; the row audit is `stratified-list-scenario-audit.jsonl` |
| `live/showcase_live_rerun.json`, `live/judge-cache-*.jsonl`, `run_live_showcase_recheck.py` | the 28 September live rerun of the appendix showcase questions |
| `../r388/score-r448-live-rerun-{easy,hard}.json`, `../r388/score-r448-smoke-easy.json` | scorecards of that rerun and of its smoke run |

What they show: the concise contract kept every criterion the long answers passed and roughly halved
the length. Rows 37 and 85: 30 of 30 criterion votes passed in both arms, mean answer 2,126 -> 1,194
characters. The 12 stratified rows: 141 passed and 3 failed in both arms, mean answer 1,658 -> 984
characters.

**Read them as history.** Every score here is against the reconstructed key
(`docs/measurements/r388/official_gold_n110.jsonl`), which R475 found equal to the released expected
references on 47 of 110 rows and with reference answers 1.55 times longer than the released ones. The
judge is Qwen 3, not the substitute judge used from R475 on. The answer lengths and the per-criterion
votes remain valid descriptions of what was generated on those days.

The appendix edit left in that worktree (`docs/reports/Appendix-Remediation-Showcase.html`, dated
28 September) is not committed: `main` already carries the 29 September version.
