"""Zero-variance replay: should a paragraph the answer names but the wire lacks be cited?

Recorded answers and wires, scored with the RELEASED reference scorer; only the
reference list differs between policies. A candidate is a first-sublevel coordinate the
answer's prose names, whose parent the wire already cites through ANOTHER sub-point
(so no head is added) and which the Regulation contains.

    REGENOLD_SKIP_DOTENV=1 python lead_leaf_replay.py <benchmark-repo> <result.json> [...]

Policies:
  shipped     the recorded wire
  lead        add a candidate named in the answer's FIRST sentence
  lead_grounded  the same, only where the prose also names a paragraph the wire already
                 cites for that article (the shipped rule)
  first       add the first candidate per parent, wherever the prose names it
  all         add every candidate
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

from app.data.provision_coordinates import coordinate_exists  # noqa: E402
from app.integrations.regenold.models import _split_sentences  # noqa: E402
from app.routes.regenold import _prose_named_subpoints  # noqa: E402

HEAD = re.compile(r"^(Article \d+|Annex [IVXL]+)", re.I)


def head(ref: str) -> str:
    match = HEAD.match(ref.strip())
    return match.group(1).lower() if match else ref.strip().lower()


def first_sublevel(ref: str) -> str:
    return ".".join(ref.strip().split(".")[:2])


def candidates(wire: list[str], text: str) -> dict[str, list[str]]:
    """parent -> first-sublevel leaves ``text`` names that the wire lacks."""
    on_wire = {first_sublevel(r) for r in wire}
    leafed = {head(r) for r in wire if "." in r}
    out: dict[str, list[str]] = {}
    for parent, leaves in _prose_named_subpoints(text).items():
        if parent.lower() not in leafed:
            continue
        for leaf in dict.fromkeys(first_sublevel(v) for v in leaves):
            if leaf not in on_wire and coordinate_exists(leaf):
                out.setdefault(parent.lower(), []).append(leaf)
    return out


def rewrite(wire: list[str], answer: str, policy: str) -> list[str]:
    if policy == "shipped":
        return wire
    sentences = _split_sentences(answer or "")
    source = sentences[0] if policy in ("lead", "lead_grounded") and sentences else answer
    grounded = {first_sublevel(v) for vals in _prose_named_subpoints(answer or "").values() for v in vals}
    extra: list[str] = []
    for parent, leaves in candidates(wire, source).items():
        if policy == "lead_grounded" and not any(
            head(r) == parent and "." in r and first_sublevel(r) in grounded for r in wire
        ):
            continue  # the wire's own paragraph is not one the prose names: R425 substitutes there
        extra.extend(leaves if policy == "all" else leaves[:1])
    return list(dict.fromkeys([*wire, *extra]))


def sign_test(wins: int, losses: int) -> float:
    n, k = wins + losses, min(wins, losses)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


records, seen = [], set()
for path in map(Path, sys.argv[2:]):
    for entry in json.loads(path.read_text(encoding="utf-8")):
        expected = [r.strip().lower() for r in entry["references"].split(";") if r.strip()]
        key = (entry["row_index"], entry["candidate_answer"], tuple(entry["candidate_references"]))
        if expected and key not in seen:
            seen.add(key)
            records.append((path.name, entry["row_index"], entry, expected))

print(f"{len(records)} distinct recorded answers with expected references, from {len(sys.argv) - 2} files")
base: dict = {}
for policy in ("shipped", "lead", "lead_grounded", "first", "all"):
    per, changed = {}, 0
    for index, (_name, _row, entry, expected) in enumerate(records):
        wire = entry["candidate_references"]
        refs = rewrite(wire, entry["candidate_answer"], policy)
        changed += refs != wire
        score = compute_ref_scores(refs, expected)
        per[index] = (100 * score["loose_found_pct"], 100 * score["strict_found_pct"], 100 / (1 + score["strict_extra_pct"]))
    if policy == "shipped":
        base = per
    line = (f"{policy:13s} loose {fmean(v[0] for v in per.values()):5.1f}  strict {fmean(v[1] for v in per.values()):5.1f}  "
            f"ref conciseness {fmean(v[2] for v in per.values()):5.1f}  lists changed {changed:3d}")
    if policy != "shipped":
        for axis, label in ((1, "strict"), (2, "conciseness")):
            better = sum(per[k][axis] > base[k][axis] + 1e-9 for k in per)
            worse = sum(per[k][axis] < base[k][axis] - 1e-9 for k in per)
            line += f" | {label}: {better} better / {worse} worse (p={sign_test(better, worse):.4f})"
    print(line)
