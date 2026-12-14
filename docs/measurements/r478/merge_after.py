"""The held-out sample as R478 serves it: rerun rows from the new run, the rest replayed.

    python merge_after.py <benchmark-repo>

Rows R478 can change at generation (the list, clause and prepared-answer rows) were answered and
judged again: ``after.judged.json`` (14 rows), then ``after2`` (rows 31 and 109 after row 31's text
was made plainer and the reading-list clause added) and ``after5`` (row 109 after the clause took the
Act's map and full-word "Article N:" labels were kept). A later file replaces an earlier one's row;
``after3`` and ``after4`` are the intermediate row-109 runs, kept as records. Every other held-out row keeps its recorded answer and
judgement from ``base.judged.json``: the R478 prompt changes do not reach it, and its references go
through R478's citation focus exactly as the route calls it and are rescored with the released
``compute_ref_scores`` (a prepared answer skips the focus, as on the route). Writes
``after_full.judged.json``; row 43, from the R477 sample, is left out.
"""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")


def main() -> None:
    sys.path.insert(0, str(Path(sys.argv[1]) / "src"))
    sys.path.insert(1, str(REPO))
    from ref_scoring import compute_ref_scores  # noqa: PLC0415

    from app.integrations.regenold.citation_focus import focus_citations  # noqa: PLC0415
    from app.routes.regenold import (  # noqa: PLC0415
        _looks_like_scenario_shape,
        _reconcile_protected_set,
        _reference_described_in_prose,
    )

    prepared = {int(k): v for k, v in json.loads((REPO / "docs/measurements/r477/prepared_rows.json").read_text()).items()}
    base = {e["row_index"]: e for e in json.loads((HERE / "base.judged.json").read_text(encoding="utf-8"))}
    after: dict[int, dict] = {}
    for name in ("after", "after2", "after5"):
        for e in json.loads((HERE / f"{name}.judged.json").read_text(encoding="utf-8")):
            after[e["row_index"]] = e
    out, replayed = [], []
    for row in sorted(base):
        if row in after:
            out.append(after[row])
            continue
        e = copy.deepcopy(base[row])
        key = [k.strip() for k in str(e.get("references") or "").split(";") if k.strip()]
        if not prepared.get(row) and len(e["candidate_references"]) >= 2:
            q, a, refs = e["question"], e["candidate_answer"], list(e["candidate_references"])
            new = focus_citations(
                refs, q, a,
                protected=_reconcile_protected_set(q, a, refs, stage2_landed=True),
                described=_reference_described_in_prose,
                scenario=bool(_looks_like_scenario_shape(q)),
            )
            if new != refs:
                e["candidate_references"] = new
                if key:
                    s = compute_ref_scores(new, key)
                    for field in ("loose_found_pct", "loose_extra_pct", "strict_found_pct", "strict_extra_pct"):
                        e[field] = s[field]
                replayed.append({"row": row, "before": refs, "after": new, "key": key})
        out.append(e)
    (HERE / "after_full.judged.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"rows {len(out)}: rerun {len([r for r in base if r in after])}, replayed citation changes {len(replayed)}")
    for r in replayed:
        print("  ", r)


if __name__ == "__main__":
    main()
