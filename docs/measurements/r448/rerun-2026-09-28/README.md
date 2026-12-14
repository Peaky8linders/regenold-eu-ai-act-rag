# R448 live rerun of 28 September 2026 (committed 14 December 2026)

These files were left uncommitted in the `r448-conciseness-followup` working copy after PR #471
merged. They are kept for the record; nothing on `main` reads them.

| File | What it is |
|---|---|
| `score-r448-live-rerun-easy.json`, `score-r448-live-rerun-hard.json` | The six showcase rows rerun live on 28 September, scored by `evals.official.score_arm` with the Qwen 3 235B judge on Bedrock (grouped, 3 repeats). Easy overall 88.8, hard 84.7. |
| `score-r448-smoke-easy.json` | The smoke run before it. |
| `judge-cache-live-bedrock-rerun.jsonl`, `judge-cache-smoke-bedrock.jsonl` | The judge verdict caches of those runs. |
| `showcase_live_rerun.json` | The raw live answers. |

⚠ **Superseded instrument.** These scores use the reconstructed key
(`docs/measurements/r388/official_gold_n110.jsonl`) and the inferred `r391_report` rubric, not the
key and scorer regenold released on 4 November (`regenold-GmbH/eu-ai-act-benchmark-2026` at
`033e98f`). The reconstructed key matches the released one on 47 of 110 reference sets, and its
reference answers are 1.55 times longer (`docs/reviews/2026-11-23-released-benchmark-review.md`,
finding A). Do not compare these numbers with anything scored by the released code.
