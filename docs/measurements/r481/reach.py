"""Offline reach of R481: which dispatched Stage-2 messages each switch changes, and how.

    python reach.py DIR SET OUT.json [MAIN.json]

``DIR`` holds ``capture.py`` outputs named ``{SET}_off.json``, ``{SET}_budget.json``,
``{SET}_coords.json`` and ``{SET}_both.json`` (both switches 0; budget only; coordinates
only; both on). ``MAIN.json`` is the same capture on ``main``: the off arm must equal it
byte for byte. Nothing is generated; this counts message changes, not answer quality.
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyse  # noqa: E402

ARMS = ("off", "budget", "coords", "both")


def main() -> None:
    folder, name, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    caps = {arm: json.loads((folder / f"{name}_{arm}.json").read_text(encoding="utf-8")) for arm in ARMS}
    report: dict = {"set": name}
    if len(sys.argv) > 4:
        main_cap = json.loads(Path(sys.argv[4]).read_text(encoding="utf-8"))
        same = [k for k in main_cap if main_cap[k]["message"] == caps["off"][k]["message"]]
        report["off_equals_main"] = f"{len(same)} of {len(main_cap)}"
    per_arm = {arm: analyse.analyse(cap) for arm, cap in caps.items()}
    report["defects"] = {
        arm: {k: v for k, v in r.items() if k not in ("rows",)} for arm, r in per_arm.items()
    }
    off = caps["off"]
    for arm in ARMS[1:]:
        changed = [k for k in off if off[k]["message"] and off[k]["message"] != caps[arm][k]["message"]]
        delta = [len(caps[arm][k]["message"]) - len(off[k]["message"]) for k in changed]
        restored: dict[str, int] = {}
        for k in changed:
            gone = set(per_arm["off"]["rows"][k]["dropped"]) - set(per_arm[arm]["rows"][k]["dropped"])
            for h in gone:
                restored[h] = restored.get(h, 0) + 1
        added_heads = [
            len(set(per_arm[arm]["rows"][k]["coords"]) - set(per_arm["off"]["rows"][k]["coords"])) for k in changed
        ]
        report[arm] = {
            "generated": per_arm["off"]["generated"],
            "changed": len(changed),
            "chars_delta_mean": round(st.mean(delta), 1) if delta else 0,
            "chars_delta_median": st.median(delta) if delta else 0,
            "chars_delta_max": max(delta) if delta else 0,
            "blocks_restored": restored,
            "coordinate_heads_added_mean": round(st.mean(added_heads), 2) if added_heads else 0,
            "changed_keys": changed,
        }
        print(f"{name:8s} {arm:6s} changed {len(changed)} of {per_arm['off']['generated']};"
              f" chars +{report[arm]['chars_delta_mean']} mean, max +{report[arm]['chars_delta_max']};"
              f" restored {restored}; coord heads +{report[arm]['coordinate_heads_added_mean']} mean")
    for arm in ARMS:
        d = report["defects"][arm]
        print(f"  {arm:6s} dropped rows {d['dropped_rows']}, cross-reg dropped {d['cross_reg_dropped']},"
              f" trimmed rows {d['trimmed_rows']}, first listed missing {d['first_missing']},"
              f" listed missing {d['listed_missing']} of {d['listed']}")
    if "off_equals_main" in report:
        print("  off arm equals main:", report["off_equals_main"])
    out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
