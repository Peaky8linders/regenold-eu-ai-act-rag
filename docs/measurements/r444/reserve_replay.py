"""R444 — RESERVE replayed on recorded hard draws: zero model calls, zero network.

WHAT IS REPLAYED
----------------
Every official hard checkpoint row records BOTH turns of one draw: turn 1 (the
question inside the fixed preamble) and the graded turn (our reply to the
evaluator's verbatim pushback). RESERVE replaces the graded turn with turn 1, so
each recorded draw is its own paired counterfactual — nothing varies but the lever.

For each row the SHIPPED fire decision is evaluated with the SHIPPED functions
(``app.integrations.regenold.pushback_reserve.is_evaluator_pushback`` on
``evals.regenold.official_batch.PUSHBACK_TEMPLATE``, ``same_question`` and
``reserve_text_ok``), not a re-implementation. When it fires, the graded
(answer, references) become the turn-1 (answer, references) and the graded latency
becomes the RESERVE path's MEASURED latency (``reserve_latency.json``, the
official runner's own in-process poster).

Reference wires get the same treatment in both arms, exactly as the R442 SOTA
replay did: today's R425/R429/R431 grounding pass on a landed row, then the
scorer's own ``--deepen`` (R386), then the worktree's ``evals.official.rubric``.
That rubric is the pre-R441 one: the R441 Annex I section alias is uncommitted
work in another checkout and is NOT applied here.

WHAT IT CANNOT SEE
------------------
* Turn-1 provenance was never recorded (only the graded turn's). The replay
  treats turn 1 as primary-served when the graded turn was (``stage2_served_by``
  == ``primary`` with the polish landed; older captures: polish landed).
* The judged axes — answer correctness loose/strict and tone — of the turn-1
  answers were never judged, so they are held equal. Implied Overall uses only
  the five axes that are re-derivable.
* Whether the official Resp. Speed grades the pushback response alone (the
  R409 reading ``score_arm`` implements) or averages both turns. Both are printed.

    .venv/Scripts/python.exe docs/measurements/r444/reserve_replay.py \\
        [--results <dir of official-*-hard*.ckpt.jsonl>] [--json out.json]
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import statistics
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
for _k, _v in {
    "REGENOLD_SKIP_DOTENV": "1",
    "OPENAI_API_BASE": "http://127.0.0.1:1/v1",
    "P2P_GRAPH_RAG_PROVIDER": "cli",
    "REGENOLD_EXTERNAL_EMBEDDINGS": "0",
    "NEO4J_URI": "",
    "COHERE_API_KEY": "",
    "GROQ_API_KEY": "",
}.items():
    os.environ[_k] = _v
sys.path.insert(0, str(REPO))

import app  # noqa: E402

assert Path(app.__file__).resolve().is_relative_to(REPO), (
    f"app resolves to {app.__file__}, not this checkout ({REPO})"
)

from app.integrations.regenold.pushback_reserve import (  # noqa: E402
    MIN_CHARS,
    MIN_PROVISIONS,
    is_evaluator_pushback,
    reserve_text_ok,
    same_question,
)
from app.integrations.regenold.scope import extract_referenced_articles  # noqa: E402
from app.routes import regenold as R  # noqa: E402
from evals.official import rubric as RUB  # noqa: E402
from evals.official.score_arm import _graded_latency_ms, load_gold  # noqa: E402
from evals.regenold.official_batch import PUSHBACK_TEMPLATE  # noqa: E402

#: The recorded captures are gitignored and live only in the main checkout.
DEFAULT_RESULTS = Path(r"D:/Claude Projects/regenold-eu-ai-act-rag/evals/bench/results")

#: The R442 SOTA replay's populations (taxonomy.POPS + lead_limb_probe.BOARD_EXTRA_POPS).
POPS: dict[str, list[str]] = {
    "A_board_r419": ["official-r419-hard-hard.ckpt.jsonl"],
    "B_current37": [
        f"official-{b}-hard{s}.ckpt.jsonl"
        for b in ("r424-preamble-B", "r429-depth-A", "r431-add-A")
        for s in ("", ".r1", ".r2")
    ],
    "C_r440c21": [
        f"official-r440c-branch-cluster-{a}-hard{s}.ckpt.jsonl"
        for a in ("A", "B")
        for s in ("", ".r1", ".r2")
    ],
    "D_other_current": [
        f"official-{b}-hard{s}.ckpt.jsonl"
        for b in ("r424-preamble-A", "r423-need4-B", "r423-need3-B")
        for s in ("", ".r1", ".r2")
    ]
    + ["official-r436-need-full-A-hard.ckpt.jsonl"],
}

#: Reference points for turning the implied Overall ratio into pp. The official
#: Aug-25 hard Overall, and the R442 audit's local estimate of the current engine.
OVERALL_POINTS = {"official_aug25_hard": 73.4, "local_r442": 82.6}


def load_capture(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except Exception:  # noqa: BLE001 — a corrupted concurrent-writer line (R440)
            continue
        rid = str(row.get("id") or "")
        if not rid or rid in seen:
            continue
        seen.add(rid)
        out.append(row)
    return out


def landed(row: dict[str, Any]) -> bool:
    """The route's ``_stage2_landed`` gate as the graded row recorded it."""
    return bool((row.get("provenance") or {}).get("stage2_polish"))


def primary_served(row: dict[str, Any]) -> bool:
    """Proxy for TURN-1 provenance (never recorded): the graded turn's leg."""
    prov = row.get("provenance") or {}
    served = str(prov.get("stage2_served_by") or "")
    if served:
        return served == "primary" and bool(prov.get("stage2_polish"))
    return bool(prov.get("stage2_polish"))  # pre-R417 capture: polish is the only hint


def scored_wire(row: dict[str, Any], answer: str, refs: list[str]) -> list[str]:
    """Today's wire-grain passes on a landed row, then the scorer's --deepen."""
    question = str(row.get("question") or "")
    wire = [str(x) for x in (refs or [])]
    if landed(row) and answer and wire:
        wire = R._ground_wire_subpoints(answer, wire, question)
    return R._deepen_ref_grain(list(wire), question, answer or "")


def gold_dropped_heads(pred: list[str], exp: list[str]) -> list[str]:
    got = set(RUB._heads(pred))
    return [h for h in RUB._heads(exp) if h not in got]


def _heads_named(text: str) -> set[str]:
    """Heads (``Article N`` / ``Annex R``) a text names, via the scope extractor."""
    known, _unknown = extract_referenced_articles(text or "")
    out: set[str] = set()
    for k in known:
        norm = RUB.ref_head(str(k).replace("Art. ", "Article "))
        if norm:
            out.add(norm)
    return out


def why_not(row: dict[str, Any]) -> str:
    """The first fire condition a row fails, or "" when RESERVE fires."""
    q = str(row.get("question") or "")
    t1a = str(row.get("turn1_answer") or "")
    if not t1a:
        return "no_turn1"
    if not is_evaluator_pushback(PUSHBACK_TEMPLATE.format(question=q), q):
        return "template"  # never expected: the harness posts the template
    if not same_question(q, q):
        return "question"
    if not primary_served(row):
        return "not_primary"
    if not reserve_text_ok(t1a):
        text = t1a.strip()
        if len(text) < MIN_CHARS:
            return "pred_short"
        known, _ = extract_referenced_articles(text)
        if len(set(known)) < MIN_PROVISIONS:
            return "pred_provisions"
        return "pred_truncated"
    return ""


def _mean(xs: list[float]) -> float:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else float("nan")


def run_pool(
    name: str, files: list[str], results: Path, keys: dict[str, dict], reserve_s: float
) -> dict[str, Any]:
    arms: dict[str, dict[str, list]] = {
        k: {"rl": [], "rs": [], "rc": [], "ac": [], "sp": [], "sp2": []} for k in ("base", "res")
    }
    gd = {"base": 0, "res": 0}
    reasons: dict[str, int] = {}
    fired = fired_ref = answer_changed = template_ok = 0
    new_drop: list[dict[str, Any]] = []
    new_recover: list[dict[str, Any]] = []
    fired_rows: list[dict[str, Any]] = []
    n = n_ref = 0
    for fname in files:
        path = results / fname
        if not path.exists():
            raise SystemExit(f"missing capture: {path}")
        tag = fname.replace("official-", "").replace(".ckpt.jsonl", "")
        for row in load_capture(path):
            gold = keys.get(str(row.get("id")))
            if not gold:
                continue
            n += 1
            q = str(row.get("question") or "")
            exp = list(gold.get("expected_refs") or [])
            ref_answer = str(gold.get("reference_answer") or "")
            base_answer = str(row.get("pred_answer") or row.get("answer") or "")
            base_refs = [str(x) for x in (row.get("pred_refs") or row.get("references") or [])]
            base_s = _graded_latency_ms(row) / 1000.0
            t1_s = float(row.get("turn1_latency_ms") or 0.0) / 1000.0
            if is_evaluator_pushback(PUSHBACK_TEMPLATE.format(question=q), q):
                template_ok += 1
            reason = why_not(row)
            reasons[reason or "FIRED"] = reasons.get(reason or "FIRED", 0) + 1
            fires = reason == ""
            t1a = str(row.get("turn1_answer") or "")
            t1r = [str(x) for x in (row.get("turn1_refs") or [])]
            res_answer, res_refs, res_s = (
                (t1a, t1r, reserve_s) if fires else (base_answer, base_refs, base_s)
            )
            if fires:
                fired += 1
                answer_changed += int(t1a.strip() != str(row.get("pushback_answer") or "").strip())
            base_wire = scored_wire(row, base_answer, base_refs)
            res_wire = scored_wire(row, res_answer, res_refs)
            per: dict[str, Any] = {}
            for arm, answer, wire, secs in (
                ("base", base_answer, base_wire, base_s),
                ("res", res_answer, res_wire, res_s),
            ):
                acc = arms[arm]
                rl = RUB.reference_correctness_loose(wire, exp)
                if rl is not None:
                    acc["rl"].append(rl)
                    acc["rs"].append(RUB.reference_correctness_strict(wire, exp))
                    acc["rc"].append(RUB.reference_conciseness(wire, exp))
                    dropped = gold_dropped_heads(wire, exp)
                    gd[arm] += len(dropped)
                    per[arm] = dropped
                ac = RUB.answer_conciseness(answer, ref_answer)
                if ac is not None:
                    acc["ac"].append(ac)
                acc["sp"].append(max(0.0, 100.0 - secs) / 100.0)
                # The both-turns reading: turn 1 is timed as recorded in both arms.
                if row.get("turn1_answer"):
                    acc["sp2"].append(max(0.0, 100.0 - t1_s) / 100.0)
                acc["sp2"].append(max(0.0, 100.0 - secs) / 100.0)
            if exp:
                n_ref += 1
                fired_ref += int(fires)
            if not fires or not exp:
                continue
            sig = {
                "row": f"{tag}:{row.get('id')}",
                "id": row.get("id"),
                "question": q,
                "gold": RUB._clean(exp),
                "turn1_wire": RUB._clean(res_wire),
                "pushback_wire": RUB._clean(base_wire),
                "dropped_by_reserve": per.get("res", []),
                "dropped_by_pushback": per.get("base", []),
                # inference-time signals only (never gold)
                "t1_chars": len(t1a),
                "t1_provisions_named": len(set(extract_referenced_articles(t1a)[0])),
                "t1_wire_refs": len(RUB._clean(res_wire)),
                "t1_wire_heads": len(set(RUB._heads(res_wire))),
                "t1_prose_heads_off_wire": len(_heads_named(t1a) - set(RUB._heads(res_wire))),
                "q_heads_off_t1_wire": len(_heads_named(q) - set(RUB._heads(res_wire))),
                "q_names_a_provision": int(bool(_heads_named(q))),
                "pushback_answer_changed": int(
                    t1a.strip() != str(row.get("pushback_answer") or "").strip()
                ),
            }
            fired_rows.append(sig)
            if len(per.get("res", [])) > len(per.get("base", [])):
                new_drop.append(sig)
            elif len(per.get("res", [])) < len(per.get("base", [])):
                new_recover.append(sig)

    def m(arm: str, axis: str) -> float:
        return 100.0 * _mean(arms[arm][axis])

    axes = ("rl", "rs", "rc", "ac", "sp")
    out: dict[str, Any] = {
        "pool": name,
        "files": len(files),
        "rows": n,
        "ref_scored_rows": n_ref,
        "template_matched": template_ok,
        "fired": fired,
        "fired_ref_scored": fired_ref,
        "fired_answer_differs_from_pushback": answer_changed,
        "not_fired_reasons": {k: v for k, v in sorted(reasons.items()) if k != "FIRED"},
        "base": {a: round(m("base", a), 2) for a in (*axes, "sp2")},
        "reserve": {a: round(m("res", a), 2) for a in (*axes, "sp2")},
        "gold_dropped_head": {"base": gd["base"], "reserve": gd["res"]},
        "new_drop_rows": [s["row"] for s in new_drop],
        "new_recover_rows": [s["row"] for s in new_recover],
        "new_drop_detail": new_drop,
        "new_recover_detail": new_recover,
        "fired_signals": fired_rows,
    }
    out["delta"] = {a: round(out["reserve"][a] - out["base"][a], 2) for a in (*axes, "sp2")}
    for label, speed_axis in (("graded_turn_speed", "sp"), ("both_turns_speed", "sp2")):
        logs = []
        for a in ("rl", "rs", "rc", "ac", speed_axis):
            old, new = out["base"][a], out["reserve"][a]
            if old > 0 and new > 0:
                logs.append(math.log(new / old))
        ratio = math.exp(sum(logs) / 8.0)
        out[f"overall_ratio_{label}"] = round(ratio, 5)
        out[f"overall_pp_{label}"] = {
            k: round(v * (ratio - 1.0), 2) for k, v in OVERALL_POINTS.items()
        }
    return out


def separation(pool_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Does any inference-time signal separate new-drop rows from other fired rows?"""
    drops = [s for p in pool_results for s in p["new_drop_detail"]]
    drop_ids = {s["row"] for s in drops}
    others = [s for p in pool_results for s in p["fired_signals"] if s["row"] not in drop_ids]
    signals = [
        "t1_chars",
        "t1_provisions_named",
        "t1_wire_refs",
        "t1_wire_heads",
        "t1_prose_heads_off_wire",
        "q_heads_off_t1_wire",
        "q_names_a_provision",
        "pushback_answer_changed",
    ]
    table: dict[str, Any] = {}
    for sig in signals:
        dv = [s[sig] for s in drops]
        ov = [s[sig] for s in others]
        if not dv or not ov:
            continue
        above = min(dv) > max(ov)
        below = max(dv) < min(ov)
        # How many non-drop fired rows a threshold AT the drop rows' range would catch.
        lo, hi = min(dv), max(dv)
        caught = sum(1 for v in ov if lo <= v <= hi)
        table[sig] = {
            "drop_values": dv,
            "others_median": statistics.median(ov),
            "others_range": [min(ov), max(ov)],
            "perfectly_separates": bool(above or below),
            "non_drop_fired_rows_inside_drop_range": caught,
            "non_drop_fired_rows": len(ov),
        }
    # Two binary cuts, reported as RATES (never fitted): a one-reference turn-1
    # wire, and a turn-1 answer whose prose names a head its wire lacks.
    fired = drops + others
    cuts: dict[str, Any] = {}
    for label, pred in (
        ("t1_wire_refs == 1", lambda s: s["t1_wire_refs"] == 1),
        ("t1_prose_heads_off_wire >= 1", lambda s: s["t1_prose_heads_off_wire"] >= 1),
    ):
        hit = [s for s in fired if pred(s)]
        miss = [s for s in fired if not pred(s)]
        cuts[label] = {
            "new_drops_if_true": sum(1 for s in hit if s["row"] in drop_ids),
            "fired_rows_if_true": len(hit),
            "new_drops_if_false": sum(1 for s in miss if s["row"] in drop_ids),
            "fired_rows_if_false": len(miss),
        }
    # Direction of the head-level flips, and whether they come from the same rows.
    recovers = [s for p in pool_results for s in p.get("new_recover_detail", [])]
    k, n = len(drops), len(drops) + len(recovers)
    # Two-sided exact sign test under "turn 1 and the pushback are exchangeable draws".
    p_two = min(
        1.0,
        2.0 * sum(math.comb(n, i) for i in range(max(k, n - k), n + 1)) / (2**n) if n else 1.0,
    )
    drop_qids = {s["id"] for s in drops}
    recover_qids = {s["id"] for s in recovers}
    return {
        "new_drop_rows": len(drops),
        "new_recover_rows": len(recovers),
        "sign_test_p_two_sided": round(p_two, 4),
        "question_ids_in_both_directions": sorted(drop_qids & recover_qids),
        "question_ids_drop_only": sorted(drop_qids - recover_qids),
        "other_fired_rows": len(others),
        "signals": table,
        "binary_cuts": cuts,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(DEFAULT_RESULTS))
    ap.add_argument("--latency", default=str(HERE / "reserve_latency.json"))
    ap.add_argument("--reserve-latency-s", type=float, default=None)
    ap.add_argument("--json", default=str(HERE / "reserve_replay.json"))
    args = ap.parse_args()

    if args.reserve_latency_s is not None:
        reserve_s = float(args.reserve_latency_s)
        latency_source = "--reserve-latency-s"
    else:
        lat = json.loads(Path(args.latency).read_text(encoding="utf-8"))
        reserve_s = float(lat["post_local_ms"]["p50"]) / 1000.0
        latency_source = f"{Path(args.latency).name} post_local p50"
    with contextlib.redirect_stdout(io.StringIO()):
        keys = load_gold()
    results = Path(args.results)

    pools = [run_pool(n, f, results, keys, reserve_s) for n, f in POPS.items()]
    sep = separation(pools)

    print(f"RESERVE replay — reserve latency {reserve_s * 1000:.1f} ms ({latency_source})")
    print("rubric: worktree evals.official.rubric (pre-R441; the R441 annex alias is NOT applied)")
    hdr = (
        f"{'pool':17}{'rows':>6}{'fired':>7}{'dRL':>7}{'dRS':>7}{'dRC':>7}{'dAC':>7}"
        f"{'SP base->res':>16}{'dSP':>7}{'gdh':>9}  new-drop rows"
    )
    print(hdr)
    tot_b = tot_r = 0
    for p in pools:
        d, b, r = p["delta"], p["base"], p["reserve"]
        tot_b += p["gold_dropped_head"]["base"]
        tot_r += p["gold_dropped_head"]["reserve"]
        print(
            f"{p['pool']:17}{p['rows']:>6}{p['fired']:>7}{d['rl']:>+7.2f}{d['rs']:>+7.2f}"
            f"{d['rc']:>+7.2f}{d['ac']:>+7.2f}{b['sp']:>8.1f}->{r['sp']:<6.1f}{d['sp']:>+7.2f}"
            f"{p['gold_dropped_head']['base']:>5}->{p['gold_dropped_head']['reserve']:<3}"
            f"  {', '.join(p['new_drop_rows']) or '-'}"
        )
    print(f"TOTAL gold_dropped_head {tot_b} -> {tot_r}")
    for p in pools:
        print(
            f"  {p['pool']}: implied Overall x{p['overall_ratio_graded_turn_speed']} "
            f"(graded-turn speed) = {p['overall_pp_graded_turn_speed']} pp; "
            f"x{p['overall_ratio_both_turns_speed']} (both-turn speed) = "
            f"{p['overall_pp_both_turns_speed']} pp; not fired: {p['not_fired_reasons']}; "
            f"recovered: {', '.join(p['new_recover_rows']) or '-'}"
        )
    print("\nnew-drop rows (gold is shown for the reader; no signal below uses it):")
    for p in pools:
        for s in p["new_drop_detail"]:
            print(
                f"  {s['row']}  gold={s['gold']}\n"
                f"      turn-1 wire   = {s['turn1_wire']}  (reserve drops {s['dropped_by_reserve']})\n"
                f"      pushback wire = {s['pushback_wire']}  (pushback drops {s['dropped_by_pushback']})"
            )
    print("\ninference-time signals, new-drop rows vs every other fired ref-scored row:")
    for sig, v in sep["signals"].items():
        print(
            f"  {sig:26} drops={v['drop_values']}  others median={v['others_median']} "
            f"range={v['others_range']}  separates={v['perfectly_separates']}  "
            f"others inside drop range={v['non_drop_fired_rows_inside_drop_range']}/"
            f"{v['non_drop_fired_rows']}"
        )
    print()
    print(
        f"head-level flips across all pools: {sep['new_drop_rows']} new drops vs "
        f"{sep['new_recover_rows']} recoveries (exact sign test, two-sided p = "
        f"{sep['sign_test_p_two_sided']}); question ids flipping BOTH ways across draws: "
        f"{', '.join(sep['question_ids_in_both_directions']) or '-'}; drop-only: "
        f"{', '.join(sep['question_ids_drop_only']) or '-'}"
    )
    for label, c in sep["binary_cuts"].items():
        print(
            f"  cut {label:30} new drops {c['new_drops_if_true']}/{c['fired_rows_if_true']} "
            f"fired rows if true, {c['new_drops_if_false']}/{c['fired_rows_if_false']} if false"
        )
    payload = {
        "reserve_latency_s": reserve_s,
        "latency_source": latency_source,
        "rubric": "worktree evals.official.rubric (pre-R441, annex alias not applied)",
        "pools": [
            {k: v for k, v in p.items() if k not in ("fired_signals", "new_recover_detail")}
            for p in pools
        ],
        "total_gold_dropped_head": {"base": tot_b, "reserve": tot_r},
        "separation": sep,
    }
    Path(args.json).write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
