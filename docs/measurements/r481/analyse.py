"""Count the two R481 defects in a ``capture.py`` output, read off the dispatched message.

    python analyse.py CAPTURE.json [CAPTURE_B.json]

Budget: a graph block given to ``_budget_context_parts`` whose header is not in the
dispatched message was DROPPED; one whose header is there but whose text is shorter was
TRIMMED. Coordinates: the provisions the EU AI ACT REFERENCES block lists (its ``- [label]``
items) that have paragraph coordinates, against the heads the VALID COORDINATES line names.
With two captures (same questions, two arms) it also prints the paired message changes.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from app.data.provision_coordinates import PROVISION_COORDINATES  # noqa: E402

_LABEL = re.compile(r"^\s*- \[([^\]]+)\]", re.M)
_HEAD = re.compile(r"\b(?:Art\.|Article)\s*(\d{1,3})\b|\bAnnex\s+([IVX]{1,5})\b")
_COORD_HEAD = re.compile(r"(Article \d{1,3}|Annex [IVX]{1,5}) ->")


def header(block: str) -> str:
    first = block.strip().splitlines()[0] if block.strip() else ""
    return first.split(" (")[0].strip()


def has_coordinates(head: str) -> bool:
    return any(c.startswith(head + ".") and c.rsplit(".", 1)[1].isdigit() for c in PROVISION_COORDINATES)


def reference_block(message: str) -> str:
    start = message.find("EU AI ACT REFERENCES:")
    if start < 0:
        return ""
    end = message.find("VALID COORDINATES", start)
    return message[start:end if end > 0 else len(message)]


def listed_heads(message: str) -> list[str]:
    heads: list[str] = []
    for label in _LABEL.findall(reference_block(message)):
        match = _HEAD.search(label)
        if not match:
            continue
        head = f"Article {match.group(1)}" if match.group(1) else f"Annex {match.group(2)}"
        if head not in heads and has_coordinates(head):
            heads.append(head)
    return heads


def coordinate_heads(message: str) -> list[str]:
    start = message.find("VALID COORDINATES")
    if start < 0:
        return []
    line = message[start:message.find("\n", start + 20) if message.find("\n", start + 20) > 0 else None]
    return _COORD_HEAD.findall(line)


def analyse(rows: dict) -> dict:
    out = {"generated": 0, "budget_rows": 0, "dropped_rows": 0, "trimmed_rows": 0,
           "dropped_by_header": {}, "cross_reg_dropped": 0, "coord_line": 0,
           "first_missing": 0, "any_missing": 0, "listed": 0, "listed_missing": 0, "rows": {}}
    for key, row in rows.items():
        message = row["message"]
        if not message:
            continue
        out["generated"] += 1
        dropped: list[str] = []
        trimmed: list[str] = []
        for record in row["budgets"]:
            out_by_header = {header(b): b for b in record["out"]}
            for block in record["in"]:
                name = header(block)
                if name not in message:
                    dropped.append(name)
                elif name in out_by_header and len(out_by_header[name].strip()) < len(block.strip()):
                    trimmed.append(name)
        if row["budgets"]:
            out["budget_rows"] += 1
        if dropped:
            out["dropped_rows"] += 1
            for name in dropped:
                out["dropped_by_header"][name] = out["dropped_by_header"].get(name, 0) + 1
        if trimmed:
            out["trimmed_rows"] += 1
        if "KNOWLEDGE-GRAPH CROSS-REGULATORY MAPPINGS" in dropped:
            out["cross_reg_dropped"] += 1
        listed = listed_heads(message)
        coords = coordinate_heads(message)
        missing = [h for h in listed if h not in coords]
        if coords:
            out["coord_line"] += 1
        out["listed"] += len(listed)
        out["listed_missing"] += len(missing)
        if listed and listed[0] in missing:
            out["first_missing"] += 1
        if missing:
            out["any_missing"] += 1
        out["rows"][key] = {"dropped": dropped, "trimmed": trimmed, "listed": listed,
                            "coords": coords, "missing": missing, "chars": len(message)}
    return out


def main() -> None:
    a = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    ra = analyse(a)
    summary = {k: v for k, v in ra.items() if k != "rows"}
    print(json.dumps(summary, indent=1))
    if len(sys.argv) > 2:
        b = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
        rb = analyse(b)
        print("B:", json.dumps({k: v for k, v in rb.items() if k != "rows"}, indent=1))
        changed = [k for k in a if a[k]["message"] and a[k]["message"] != b.get(k, {}).get("message")]
        grew = [len(b[k]["message"]) - len(a[k]["message"]) for k in changed]
        print(f"paired: {len(changed)} of {ra['generated']} messages changed;"
              f" chars delta mean {sum(grew) / len(grew) if grew else 0:+.0f}")


if __name__ == "__main__":
    main()
