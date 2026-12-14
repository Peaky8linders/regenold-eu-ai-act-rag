"""Replay candidate citation rules over every recorded generated answer, released scorer.

    <bench-venv-python> -I citation_rules_replay.py <benchmark-repo>

Same population and pairing as ``docs/measurements/r477/citation_focus_replay.py``: one entry per
distinct (row, answer, references) among released-runner outputs, prepared answers excluded. The
recorded references first pass through today's ``focus_citations`` (the baseline arm), then through
each candidate rule (the branch arm); the answer text is unchanged, so each comparison is exact and
paired on the three reference axes. Also prints, from the released key, how often an annex whose own
text says "referred to in Article N" is keyed together with Article N. Writes
``citation_rules_replay.json``.
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from math import comb
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
os.environ.setdefault("REGENOLD_SKIP_DOTENV", "1")


def sign_test(wins: int, losses: int) -> float:
    n, k = wins + losses, min(wins, losses)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def population() -> tuple[list[dict], dict[int, list[str]]]:
    prepared = {int(k): v for k, v in json.loads((REPO / "docs/measurements/r477/prepared_rows.json").read_text()).items()}
    files = sorted(
        p for d in ("r475", "r476", "r477", "r478", "paper_2611_04546/sample_run_2026-11-23")
        for p in (REPO / "docs" / "measurements" / d).glob("*.json")
        if p.name.endswith((".deferred.json", ".judged.json"))
    )
    seen: dict[tuple, dict] = {}
    keys: dict[int, list[str]] = {}
    for path in files:
        try:
            entries = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(entries, list):
            continue
        for e in entries:
            if not isinstance(e, dict) or "candidate_references" not in e:
                continue
            key = [k.strip() for k in str(e.get("references") or "").split(";") if k.strip()]
            row = e["row_index"]
            if key:
                keys[row] = key
            if not key or prepared.get(row):
                continue
            ident = (row, e["candidate_answer"], tuple(e["candidate_references"]))
            seen.setdefault(ident, {"row": row, "question": e["question"], "answer": e["candidate_answer"],
                                    "refs": list(e["candidate_references"]), "key": key})
    return list(seen.values()), keys


def main() -> None:
    bench = Path(sys.argv[1])
    sys.path.insert(0, str(bench / "src"))
    sys.path.insert(1, str(REPO))
    from ref_scoring import compute_ref_scores  # noqa: PLC0415

    from app.data.provision_text import get_provision_text  # noqa: PLC0415
    from app.integrations.regenold import citation_focus as cf  # noqa: PLC0415

    entries, keys = population()

    # How the released key treats an annex that says it is "referred to in Article N".
    lead_ref = {}
    for roman in "I II III IV V VI VII VIII IX X XI XII XIII".split():
        text = (get_provision_text(f"Annex {roman}") or "")[:300]
        m = re.search(r"referred to in Article\s+(\d+)|pursuant to Article\s+(\d+)|in accordance with Article\s+(\d+)", text)
        if m:
            lead_ref[roman] = next(g for g in m.groups() if g)
    co = Counter()
    for key in keys.values():
        heads = {k.split(".")[0] for k in key}
        for roman, art in lead_ref.items():
            if f"Annex {roman}" in heads:
                co[(roman, art, f"Article {art}" in heads)] += 1
    annex_stats = {f"Annex {r} -> Article {a}": {"with_article": co[(r, a, True)], "annex_only": co[(r, a, False)]}
                   for r, a in lead_ref.items() if co[(r, a, True)] + co[(r, a, False)]}

    def score(refs, key):
        s = compute_ref_scores(refs, key)
        return (100 * s["loose_found_pct"], 100 * s["strict_found_pct"], 100 / (1 + s["strict_extra_pct"]))

    from app.routes.regenold import _looks_like_scenario_shape as scenario_shape  # noqa: PLC0415
    from app.routes.regenold import _reconcile_protected_set  # noqa: PLC0415
    from app.routes.regenold import _reference_described_in_prose as described  # noqa: PLC0415

    new_rules_out = cf._rules_out

    def old_rules_out(question, words, own_text=""):
        """R477's guard: any negated word of the referring text rules it out."""
        return bool(cf._negated(question, words))

    def shipped(refs, question, answer, *, d_on, e_on, guard_fix=True):
        """focus_citations exactly as the route calls it, with R478's changes switched as asked."""
        os.environ["REGENOLD_CITATION_FOCUS_UNNAMED"] = "1" if d_on else "0"
        os.environ["REGENOLD_CITATION_FOCUS_QUESTION_LIST"] = "1" if e_on else "0"
        cf._rules_out = new_rules_out if guard_fix else old_rules_out
        return cf.focus_citations(
            refs, question, answer,
            protected=_reconcile_protected_set(question, answer, refs, stage2_landed=True),
            described=described, scenario=bool(scenario_shape(question)),
        )

    def rule_d(refs, question, answer):
        """Drop a reference the prose never names, once a reference it names is kept."""
        if len(refs) < 2:
            return refs
        named = [r for r in refs if described(r, answer)]
        if not named:
            return refs
        q_named = [r for r in refs if not described(r, answer) and described(r, question)]
        return [r for r in refs if r in named or r in q_named]

    def rule_b2(refs, question, answer):
        """An annex whose own text says it is referred to in Article N: drop Article N."""
        named, _, _ = cf._question_articles(question)
        drop = set()
        for ref in refs:
            p = cf._parts(ref)
            if not p or p[0] != "Annex" or p[1] not in lead_ref:
                continue
            art = lead_ref[p[1]]
            if art in named:
                continue
            drop.update(r for r in refs if (q := cf._parts(r)) and q[0] == "Article" and q[1] == art)
        kept = [r for r in refs if r not in drop]
        return kept or refs

    head_re = re.compile(r"\b(Article|Annex)\s+([0-9]+|[IVXLC]+)\b(?![IVXLC])")

    def rule_e(refs, question, answer):
        """The question lists two or more provisions and all are cited: drop the others."""
        asked = {f"{k} {n}" for k, n in head_re.findall(question or "")}
        if len(asked) < 2:
            return refs
        heads = {r: " ".join(r.split(".")[0].split()[:2]) for r in refs}
        if not asked <= set(heads.values()):
            return refs
        kept = [r for r in refs if heads[r] in asked]
        return kept or refs

    def rule_f(refs, question, answer):
        """Article 6(3) is cited: the Annex III it derogates from is the premise, not the answer."""
        if not any(r == "Article 6.3" or r.startswith("Article 6.3.") for r in refs):
            return refs
        kept = [r for r in refs if not (r == "Annex III" or r.startswith("Annex III."))]
        return kept or refs

    variants = {"D_unnamed": rule_d, "B2_annex_referrer": rule_b2, "E_question_list": rule_e,
                "F_derogation_premise": rule_f,
                "D+E": lambda r, q, a: rule_e(rule_d(r, q, a), q, a)}
    if hasattr(cf, "unnamed_drop_enabled"):
        # The shipped module: baseline = R477's behaviour, branch = R478 as shipped.
        variants["guard_fix"] = "guard"
        variants["shipped_R478"] = None
    out = {"n_answers": len(entries), "n_rows": len({e["row"] for e in entries}), "annex_key_stats": annex_stats, "variants": {}}
    for name, fn in variants.items():
        rows = []
        for e in entries:
            if fn is None:
                base = shipped(e["refs"], e["question"], e["answer"], d_on=False, e_on=False, guard_fix=False)
                new = shipped(e["refs"], e["question"], e["answer"], d_on=True, e_on=True)
            elif fn == "guard":
                base = shipped(e["refs"], e["question"], e["answer"], d_on=False, e_on=False, guard_fix=False)
                new = shipped(e["refs"], e["question"], e["answer"], d_on=False, e_on=False)
            else:
                base = shipped(e["refs"], e["question"], e["answer"], d_on=False, e_on=False, guard_fix=False) \
                    if hasattr(cf, "unnamed_drop_enabled") else cf.focus_citations(e["refs"], e["question"], e["answer"])
                new = fn(base, e["question"], e["answer"])
            b, n = score(base, e["key"]), score(new, e["key"])
            rows.append({"row": e["row"], "base": base, "new": new, "key": e["key"], "b": b, "n": n})
        changed = [r for r in rows if r["base"] != r["new"]]
        axes = {}
        for i, axis in enumerate(("loose_found", "strict_found", "ref_conciseness")):
            better = sum(1 for r in rows if r["n"][i] > r["b"][i] + 1e-9)
            worse = sum(1 for r in rows if r["n"][i] < r["b"][i] - 1e-9)
            axes[axis] = {"before": round(fmean(r["b"][i] for r in rows), 2), "after": round(fmean(r["n"][i] for r in rows), 2),
                          "better": better, "worse": worse, "p": sign_test(better, worse)}
        out["variants"][name] = {"answers_changed": len(changed), "rows_changed": sorted({r["row"] for r in changed}),
                                 "axes": axes,
                                 "losses": [{k: r[k] for k in ("row", "base", "new", "key")} for r in changed
                                            if r["n"][0] < r["b"][0] - 1e-9 or r["n"][1] < r["b"][1] - 1e-9]}
    (HERE / "citation_rules_replay.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "variants"}, indent=1))
    for name, v in out["variants"].items():
        print(name, "changed", v["answers_changed"], "rows", v["rows_changed"])
        for axis, a in v["axes"].items():
            print(f"   {axis:16} {a['before']:6} -> {a['after']:6}  better {a['better']} worse {a['worse']} p={a['p']:.2g}")
        for loss in v["losses"]:
            print("   LOSS", loss)


if __name__ == "__main__":
    main()
