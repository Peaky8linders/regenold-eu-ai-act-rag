"""One arm of a released-runner run: the eight axes, failing rows and the longest answers.

    python summarise.py <arm>.judged.json [--rows 2,5,...]
"""
from __future__ import annotations

import json
import math
import sys
from statistics import fmean


def axes(e: dict) -> dict[str, float | None]:
    crit = [c["passed"] for j in e.get("judgements_correctness") or [] for c in j.get("criteria") or []]
    tone = [
        bool(t.get("appropriateness_passed")) and bool(t.get("clarity_passed"))
        for t in e.get("judgements_tone") or [] if isinstance(t, dict)
    ]
    keyed = bool(str(e.get("references") or "").strip())
    return {
        "all_criteria": 100.0 * all(crit) if crit else None,
        "criteria": 100.0 * fmean(crit) if crit else None,
        "ans_conc": 100 / max(1.0, e["answer_conciseness_score"]) if e.get("answer_conciseness_score") else None,
        "ref_loose": 100 * e["loose_found_pct"] if keyed and e.get("loose_found_pct") is not None else None,
        "ref_strict": 100 * e["strict_found_pct"] if keyed and e.get("strict_found_pct") is not None else None,
        "ref_conc": 100 / (1 + e["strict_extra_pct"]) if keyed and e.get("strict_extra_pct") is not None else None,
        "tone": 100.0 * fmean(bool(t) for t in tone) if tone else None,
        "speed": e.get("response_speed_score"),
    }


def main() -> None:
    entries = json.load(open(sys.argv[1], encoding="utf-8"))
    if "--rows" in sys.argv:
        keep = {int(x) for x in sys.argv[sys.argv.index("--rows") + 1].split(",")}
        entries = [e for e in entries if e["row_index"] in keep]
    rows = {e["row_index"]: axes(e) for e in entries}
    means = {}
    for axis in ("all_criteria", "criteria", "ans_conc", "ref_loose", "ref_strict", "ref_conc", "tone", "speed"):
        vals = [r[axis] for r in rows.values() if r[axis] is not None]
        means[axis] = round(fmean(vals), 2) if vals else None
    overall = math.exp(fmean(math.log(max(v, 1e-9)) for v in means.values() if v is not None))
    print(f"n={len(rows)}", json.dumps(means), f"overall={overall:.2f}")
    for e in sorted(entries, key=lambda x: x["row_index"]):
        a = rows[e["row_index"]]
        flags = []
        if a["criteria"] is not None and a["criteria"] < 100:
            crit = [c for j in e["judgements_correctness"] for c in j["criteria"]]
            flags.append("FAIL " + "; ".join(c["criterion"][:60] for c in crit if not c["passed"]))
        if a["tone"] is not None and a["tone"] < 100:
            flags.append("TONE")
        if a["ref_conc"] is not None and a["ref_conc"] < 100:
            flags.append(f"refs {e['candidate_references']} key {e['references']}")
        if a["ans_conc"] is not None and a["ans_conc"] < 60:
            flags.append(f"conc {a['ans_conc']:.0f} ({len(e['candidate_answer'].split())} words)")
        if flags:
            print(f"  row {e['row_index']}: " + " | ".join(flags))


if __name__ == "__main__":
    main()
