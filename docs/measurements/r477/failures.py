"""Every failure in a judged released-runner file: criteria, tone, and degraded serves.

    python failures.py JUDGED.json [SIDECAR.jsonl] [--brief]

A row "fails" when any criterion is judged failed or a tone verdict fails. With the adapter
sidecar, a row whose answer took under two seconds is marked as a prepared answer, and the
sidecar's raw response is checked for an empty answer (a degraded serve).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    judged = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    brief = "--brief" in sys.argv
    prepared = {int(k): v for k, v in json.loads((HERE / "prepared_rows.json").read_text()).items()}
    failing = []
    for e in sorted(judged, key=lambda x: x["row_index"]):
        row = e["row_index"]
        crit = [c for j in e["judgements_correctness"] for c in j["criteria"]]
        fails = [c for c in crit if not c["passed"]]
        tone = [t for t in e.get("judgements_tone") or [] if not (t["appropriateness_passed"] and t["clarity_passed"])]
        empty = not (e.get("candidate_answer") or "").strip()
        if fails or tone or empty:
            failing.append(row)
            kind = "prepared" if prepared.get(row) else "generated"
            print(f"\nROW {row} ({kind}) criteria {len(crit) - len(fails)}/{len(crit)}"
                  f"{' TONE' if tone else ''}{' EMPTY' if empty else ''}")
            if brief:
                continue
            print("  Q:", e["question"][:300])
            print("  REFERENCE:", (e.get("ground_truth_answer") or "")[:300])
            for c in fails:
                print("  FAILED:", c["criterion"], "|", c["consideration"][:500])
            for t in tone:
                print("  TONE:", "appropriate" if t["appropriateness_passed"] else "INAPPROPRIATE",
                      "clear" if t["clarity_passed"] else "UNCLEAR", "|", t["consideration"][:400])
            print("  ANSWER:", e["candidate_answer"][:900])
            print("  REFS:", e["candidate_references"], "key:", e.get("references"))
    n = len(judged)
    print(f"\n{len(failing)} of {n} rows have a failure: {failing}")


if __name__ == "__main__":
    main()
