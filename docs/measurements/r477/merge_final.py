"""The final arm: the third arm, with the rows whose prompt the list-member rule changes redrawn.

    python merge_final.py

The list-member rule (`_LIST_MEMBER_RULE`, under ``REGENOLD_CONCISE_CLARITY``) is appended only for
a list ask, so on the 32 other sampled rows the dispatched prompt of the final code is byte-identical
to the third arm's and its draws stand. ``list_rows.json`` names the 8 generated rows whose prompt
changes (computed from the prompt builder, not chosen by outcome); they were answered and judged again
on the final code (``run_final_list.sh``). Writes ``final.judged.json``.
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> None:
    third = {e["row_index"]: e for e in json.loads((HERE / "fixed2.judged.json").read_text(encoding="utf-8"))}
    redrawn = {e["row_index"]: e for e in json.loads((HERE / "final_list.judged.json").read_text(encoding="utf-8"))}
    listed = set(json.loads((HERE / "list_rows.json").read_text()))
    assert set(redrawn) == listed, (sorted(redrawn), sorted(listed))
    assert len(third) == 40 and listed <= set(third)
    for row, entry in redrawn.items():
        assert entry["run_config"]["judge_model"] == third[row]["run_config"]["judge_model"]
        assert entry["question"] == third[row]["question"]
    final = [redrawn.get(row, third[row]) for row in sorted(third)]
    (HERE / "final.judged.json").write_text(json.dumps(final, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"final.judged.json: {len(final)} rows, {len(redrawn)} redrawn on the final code: {sorted(redrawn)}")


if __name__ == "__main__":
    main()
