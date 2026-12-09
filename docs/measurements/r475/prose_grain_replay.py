"""Zero-variance replay: what would the RELEASED scorer give if the wire kept the first-sublevel
coordinates the answer's own prose names?

Same recorded answers and wires through both arms; only the reference list differs.

    REGENOLD_SKIP_DOTENV=1 python prose_grain_replay.py <benchmark-repo> <result.json> [...]

Policies, applied per parent (Article N / Annex X) the wire already cites:
  shipped    the recorded wire
  prose_all  every prose-named leaf of that parent, truncated to the first sublevel, prose order
  prose_lead only the FIRST prose-named leaf of that parent
A parent the prose does not sub-point keeps its wire entries. No parent is added or removed.
"""
from __future__ import annotations

import json
import re
import sys
from math import comb
from pathlib import Path
from statistics import fmean

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))
sys.path.insert(1, str(Path(sys.argv[1]) / "src"))
from ref_scoring import compute_ref_scores  # noqa: E402

from app.routes.regenold import _prose_named_subpoints  # noqa: E402

HEAD = re.compile(r"^(Article \d+|Annex [IVXL]+)", re.I)


def head(ref: str) -> str:
    match = HEAD.match(ref.strip())
    return match.group(1).lower() if match else ref.strip().lower()


def first_sublevel(ref: str) -> str:
    parts = ref.strip().split(".")
    return ".".join(parts[:2])


def rewrite(wire: list[str], answer: str, lead_only: bool) -> list[str]:
    named = {k.lower(): [first_sublevel(v) for v in vals] for k, vals in _prose_named_subpoints(answer).items()}
    out: list[str] = []
    done: set[str] = set()
    for ref in wire:
        parent = head(ref)
        leaves = named.get(parent)
        if not leaves:
            out.append(ref)
            continue
        if parent in done:
            continue
        done.add(parent)
        chosen = leaves[:1] if lead_only else leaves
        out.extend(leaf for leaf in dict.fromkeys(chosen))
    return list(dict.fromkeys(out))


def sign_test(wins: int, losses: int) -> float:
    n, k = wins + losses, min(wins, losses)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


records = []
for path in map(Path, sys.argv[2:]):
    for entry in json.loads(path.read_text(encoding="utf-8")):
        expected = [r.strip().lower() for r in entry["references"].split(";") if r.strip()]
        if expected:
            records.append((path.name, entry["row_index"], entry, expected))

print(f"{len(records)} recorded answers with expected references, from {len(sys.argv) - 2} files")
base = {}
for policy in ("shipped", "prose_all", "prose_lead"):
    strict, loose, conc, changed = [], [], [], 0
    per = {}
    for name, row, entry, expected in records:
        wire = entry["candidate_references"]
        refs = wire if policy == "shipped" else rewrite(wire, entry["candidate_answer"], policy == "prose_lead")
        changed += refs != wire
        score = compute_ref_scores(refs, expected)
        triple = (100 * score["loose_found_pct"], 100 * score["strict_found_pct"], 100 / (1 + score["strict_extra_pct"]))
        per[(name, row)] = triple
        loose.append(triple[0])
        strict.append(triple[1])
        conc.append(triple[2])
    if policy == "shipped":
        base = per
    line = f"{policy:10s} loose {fmean(loose):5.1f}  strict {fmean(strict):5.1f}  ref conciseness {fmean(conc):5.1f}  lists changed {changed:3d}"
    if policy != "shipped":
        for axis, label in ((1, "strict"), (2, "conciseness")):
            better = sum(per[k][axis] > base[k][axis] + 1e-9 for k in per)
            worse = sum(per[k][axis] < base[k][axis] - 1e-9 for k in per)
            line += f" | {label}: {better} better / {worse} worse (p={sign_test(better, worse):.4f})"
        line += f" | head sets changed: {sum(per[k][0] != base[k][0] for k in per)}"
    print(line)
