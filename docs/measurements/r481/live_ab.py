"""R481 live paired A/B on a seeded sample of pool questions (one wrapper job at a time).

    python live_ab.py sample CAPTURE.json REACH.json N OUT_SAMPLE.json   (N = 0: the whole frame)
    python live_ab.py run SAMPLE.json OUT_ANSWERS.jsonl OUT_JUDGE.jsonl [--env-file PATH]
    python live_ab.py repeat SAMPLE.json FIRST_ANSWERS.jsonl OUT.jsonl    (arms A, B, C; no judge)
    python live_ab.py answers SAMPLE.json OUT_ANSWERS.jsonl [--env-file PATH]
    python live_ab.py judge SAMPLE.json OUT_ANSWERS.jsonl OUT_JUDGE.jsonl [--axes correctness refs]
    python live_ab.py report SAMPLE.json OUT_ANSWERS.jsonl OUT_JUDGE.jsonl OUT_REPORT.json

``sample``: the pool questions whose offline dispatched message changes with both R481
switches on (``reach.py``), shuffled with seed 20261221, the first N. A pool question that
is a probe-corpus row carries that row's gold references.

``run``: ``answers`` and ``judge`` in one sequential wrapper job: a row's two answers, then
that row's judge calls, then the next row, printing running tallies. Stopping early leaves a
complete, judged prefix of the seeded order.

``answers``: each question is asked once per arm through the in-process route, Stage-2
live over the local wrapper (``OPENAI_API_BASE``, default ``127.0.0.1:8000``), with the
credentials the benchmark launcher loads (Neo4j, Cohere, Groq) and code-default flags.
Arm A sets ``REGENOLD_KG_BUDGET_TRIM=0 REGENOLD_COORD_MAP_LISTED=0``; arm B has both
ON (they were ON by default when the runs were drawn; section 5 of the CHECKPOINT turned both OFF). The arms alternate first position row by row so wrapper drift and the
classifier's state hit both. Each row records the leg that served Stage-2 (transport
counters) and the graph budget's output. Resumable; writes after every row.

``judge``: position-swapped pairwise judge (``evals.harness.ab_judge``), judge
``claude-sonnet-5-5`` over the wrapper, after ``answers`` has finished (never both at once).

``report``: per judged axis, wins/losses/ties and a two-sided sign test; answer length and
reference counts paired with sign tests; reference lists changed; and, on probe-corpus rows,
the easyhard_ab reference scores and ``gold_dropped_head`` (invariant #5). Rows where either
arm was not served by the primary leg are excluded from both arms.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics as st
import sys
import time
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
LAUNCHER = REPO / "docs/measurements/paper_2611_04546/sample_run_2026-11-23"
MAIN_ENV = Path("D:/Claude Projects/regenold-eu-ai-act-rag/.env")
SEED = 20261221
ARM_ENV = {
    "A": {"REGENOLD_KG_BUDGET_TRIM": "0", "REGENOLD_COORD_MAP_LISTED": "0"},
    "B": {"REGENOLD_KG_BUDGET_TRIM": "1", "REGENOLD_COORD_MAP_LISTED": "1"},
    "C": {"REGENOLD_KG_BUDGET_TRIM": "0", "REGENOLD_COORD_MAP_LISTED": "1"},
}
FLAGS = ("REGENOLD_KG_BUDGET_TRIM", "REGENOLD_COORD_MAP_LISTED")
sys.path.insert(0, str(REPO))


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _append(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _sign_test(wins: int, losses: int) -> float:
    from evals.harness.ab_judge import _sign_test_two_sided

    return _sign_test_two_sided(wins, losses)


# --- sample ------------------------------------------------------------------------------


def cmd_sample(args: argparse.Namespace) -> None:
    capture = json.loads(Path(args.capture).read_text(encoding="utf-8"))
    reach = json.loads(Path(args.reach).read_text(encoding="utf-8"))
    keys = sorted(reach["both"]["changed_keys"],
                  key=lambda k: (0, int(k[1:])) if k[:1] == "p" and k[1:].isdigit() else (1, k))
    random.Random(SEED).shuffle(keys)
    n = args.n or len(keys)
    from evals.harness.probe_set import load_probe_set

    gold = {r.live_question.strip(): r for r in load_probe_set(multiturn=False)}
    rows = []
    for key in keys[:n]:
        question = capture[key]["question"]
        probe = gold.get(question.strip())
        rows.append({
            "key": key, "question": question,
            "probe_id": probe.id if probe else None,
            "expected_refs": list(probe.expected_refs) if probe else [],
            "expected_keywords": list(probe.expected_keywords) if probe else [],
        })
    Path(args.out).write_text(json.dumps({"seed": SEED, "frame": len(keys), "rows": rows}, indent=1) + "\n",
                              encoding="utf-8")
    print(f"sampled {len(rows)} of {len(keys)} changed questions; {sum(1 for r in rows if r['probe_id'])} carry probe gold")


# --- answers -----------------------------------------------------------------------------


def _live_environment(env_file: Path) -> None:
    os.environ.update({
        "REGENOLD_SKIP_DOTENV": "1", "NEO4J_AUTO_SEED": "0", "OPENAI_API_KEY": "dummy",
        "P2P_GRAPH_RAG_PROVIDER": "openai_wrapper", "P2P_GRAPH_RAG_ENABLE_STAGE2": "1",
        "OPENAI_API_BASE": os.environ.get("OPENAI_API_BASE", "http://127.0.0.1:8000/v1"),
    })
    sys.path.insert(0, str(LAUNCHER))
    from dotenv import dotenv_values
    from launch_local_service import CREDENTIALS, _auto_ca_bundle

    values = dotenv_values(env_file)
    for name in CREDENTIALS:
        if values.get(name):
            os.environ[name] = values[name]
    bundle = _auto_ca_bundle()
    if bundle:
        os.environ.pop("SSLKEYLOGFILE", None)
        for name in ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "AWS_CA_BUNDLE"):
            os.environ[name] = bundle
    for name in FLAGS:
        os.environ.pop(name, None)


def _require_graph() -> None:
    """Refuse to spend wrapper time without the graph: production has it, and its blocks and budget differ."""
    from app.graph.client import get_graph_client

    if not get_graph_client().enabled:
        raise SystemExit("graph client not enabled (is this the project .venv, with the neo4j driver?); nothing spent")


def _ask(arm: str, question: str, key: str, timeout: float) -> dict:
    import app.engines.kg_context as kg
    from app.llm import stage2_policy
    from evals.harness.ab_judge import _clear_engine_cache
    from evals.regenold.runner_v2 import _post_local

    for name in FLAGS:
        os.environ.pop(name, None)
    os.environ.update(ARM_ENV[arm])
    _clear_engine_cache()
    budgets: list[dict] = []
    real = kg._budget_context_parts

    def record(parts, total_limit):
        kept, trimmed = real(parts, total_limit)
        budgets.append({"in": len(parts), "out": len(kept), "out_chars": sum(map(len, kept)), "trimmed": trimmed})
        return kept, trimmed

    before = dict(stage2_policy.transport_stats())
    with patch.object(kg, "_budget_context_parts", side_effect=record):
        body, latency, status, err, _att, _retried = _post_local(
            "x://local?include_reasoning=true", key, [{"role": "user", "content": question}], timeout,
        )
    after = dict(stage2_policy.transport_stats())
    delta = {k: after.get(k, 0) - before.get(k, 0) for k in after if isinstance(after.get(k), int)}
    served = "primary" if delta.get("primary_ok", 0) > 0 else ("fallback" if delta.get("fallback_ok", 0) > 0 else "none")
    for name in FLAGS:
        os.environ.pop(name, None)
    return {"answer": str(body.get("answer") or ""), "refs": list(body.get("references") or []),
            "latency_ms": float(latency), "status": int(status), "error": err, "served": served,
            "transport": {k: v for k, v in delta.items() if v}, "budgets": budgets}


def cmd_answers(args: argparse.Namespace) -> None:
    _live_environment(Path(args.env_file))
    from evals.harness.ab_judge import _wrapper_up
    from evals.regenold.runner_v2 import _ensure_local_auth

    _require_graph()
    if not _wrapper_up(60.0):  # one real completion; a cold CLI start takes 7 to 18 s (R476)
        raise SystemExit(f"wrapper down at {os.environ['OPENAI_API_BASE']}; nothing spent")
    sample = json.loads(Path(args.sample).read_text(encoding="utf-8"))["rows"]
    out = Path(args.out)
    done = {r["key"] for r in _jsonl(out)}
    key = _ensure_local_auth()
    misses = 0
    for i, row in enumerate(sample):
        if row["key"] in done:
            continue
        order = ("A", "B") if i % 2 == 0 else ("B", "A")
        record = {"key": row["key"], "order": "".join(order)}
        for arm in order:
            record[arm] = _ask(arm, row["question"], key, args.timeout)
        _append(out, record)
        served = (record["A"]["served"], record["B"]["served"])
        print(f"{i + 1}/{len(sample)} {row['key']} served {served}"
              f" words A {len(record['A']['answer'].split())} B {len(record['B']['answer'].split())}"
              f" refs A {len(record['A']['refs'])} B {len(record['B']['refs'])}", flush=True)
        misses = 0 if served == ("primary", "primary") else misses + 1
        if misses >= 3:
            raise SystemExit("3 consecutive rows not served by the primary leg on both arms; stopped")
        time.sleep(0.5)


# --- judge -------------------------------------------------------------------------------


def _judge_setup(model: str, timeout: float):
    os.environ.setdefault("OPENAI_API_BASE", "http://127.0.0.1:8000/v1")
    os.environ.setdefault("OPENAI_API_KEY", "dummy")
    from evals.judge.runner import _load_article_summaries, _resolve_caller, set_judge_model

    set_judge_model(model)
    return _resolve_caller("wrapper", timeout_s=timeout), _load_article_summaries()


def _judge_row(rec: dict, row: dict, axes: list[str], caller, summaries, done: set, out: Path) -> list[dict]:
    """Position-swapped verdicts for one answered row; nothing for a row an arm did not serve from primary."""
    from evals.harness.ab_judge import ArmAnswer, _pairwise_verdict_outcome

    if (rec["A"]["served"], rec["B"]["served"]) != ("primary", "primary"):
        return []
    rd = {"question": row["question"], "expected_keywords": row["expected_keywords"],
          "expected_refs": row["expected_refs"]}
    arms = {a: ArmAnswer(answer=rec[a]["answer"], refs=rec[a]["refs"], latency_ms=rec[a]["latency_ms"],
                         http_status=rec[a]["status"]) for a in ("A", "B")}
    verdicts = []
    for axis in axes:
        if (rec["key"], axis) in done:
            continue
        verdict, agreed, outcome = _pairwise_verdict_outcome(rd, axis, arms["A"], arms["B"], caller, summaries)
        v = {"key": rec["key"], "axis": axis, "verdict": verdict, "agreed": agreed, "outcome": outcome}
        _append(out, v)
        verdicts.append(v)
    return verdicts


def cmd_repeat(args: argparse.Namespace) -> None:
    """Three arms, answers only, on the rows where the old budget lost a block in the first run.

    A old behaviour, B both fixes, C the coordinate line only (``--arms`` picks a subset). The rows are chosen by the budget
    record of arm A, not by any outcome. Scored on gold references only (``repeat_report.py``).
    """
    _live_environment(Path(args.env_file))
    from evals.harness.ab_judge import _wrapper_up
    from evals.regenold.runner_v2 import _ensure_local_auth

    _require_graph()
    if not _wrapper_up(60.0):
        raise SystemExit(f"wrapper down at {os.environ['OPENAI_API_BASE']}; nothing spent")
    first = {r["key"]: r for r in _jsonl(Path(args.first))}
    rows = [r for r in json.loads(Path(args.sample).read_text(encoding="utf-8"))["rows"]
            if any(b["out"] < b["in"] for b in first[r["key"]]["A"]["budgets"])]
    out = Path(args.out)
    done = {r["key"] for r in _jsonl(out)}
    key = _ensure_local_auth()
    misses, started = 0, time.time()
    orders = [args.arms[k:] + args.arms[:k] for k in range(len(args.arms))]
    for i, row in enumerate(rows):
        if row["key"] in done:
            continue
        rec = {"key": row["key"], "order": orders[i % len(orders)]}
        for arm in rec["order"]:
            rec[arm] = _ask(arm, row["question"], key, args.timeout)
        _append(out, rec)
        served = [rec[a]["served"] for a in args.arms]
        print(f"{i + 1}/{len(rows)} {row['key']} served {served} refs " + " | ".join(f"{a} {rec[a]['refs']}" for a in args.arms)
              + f" | {(time.time() - started) / 60:.1f} min", flush=True)
        misses = 0 if served == ["primary"] * len(args.arms) else misses + 1
        if misses >= 3:
            raise SystemExit("3 consecutive rows not served by the primary leg on every arm; stopped")


def cmd_judge(args: argparse.Namespace) -> None:
    caller, summaries = _judge_setup(args.model, args.timeout)
    sample = {r["key"]: r for r in json.loads(Path(args.sample).read_text(encoding="utf-8"))["rows"]}
    out = Path(args.out)
    done = {(r["key"], r["axis"]) for r in _jsonl(out)}
    for rec in _jsonl(Path(args.answers)):
        for v in _judge_row(rec, sample[rec["key"]], args.axes, caller, summaries, done, out):
            print(rec["key"], v["axis"], v["outcome"], flush=True)


def cmd_run(args: argparse.Namespace) -> None:
    """Answers and judge for one row at a time, in seeded order, as one sequential wrapper job."""
    _live_environment(Path(args.env_file))
    from evals.harness.ab_judge import _wrapper_up
    from evals.regenold.runner_v2 import _ensure_local_auth

    _require_graph()
    if not _wrapper_up(60.0):  # one real completion; a cold CLI start takes 7 to 18 s (R476)
        raise SystemExit(f"wrapper down at {os.environ['OPENAI_API_BASE']}; nothing spent")
    caller, summaries = _judge_setup(args.model, args.judge_timeout)
    sample = json.loads(Path(args.sample).read_text(encoding="utf-8"))["rows"]
    out, jout = Path(args.out), Path(args.judge_out)
    answered = {r["key"]: r for r in _jsonl(out)}
    done = {(r["key"], r["axis"]) for r in _jsonl(jout)}
    tally: dict[str, dict[str, int]] = {}
    for v in _jsonl(jout):
        tally.setdefault(v["axis"], {}).setdefault(v["outcome"], 0)
        tally[v["axis"]][v["outcome"]] += 1
    key = _ensure_local_auth()
    misses = 0
    started = time.time()
    for i, row in enumerate(sample):
        rec = answered.get(row["key"])
        if rec is None:
            order = ("A", "B") if i % 2 == 0 else ("B", "A")
            rec = {"key": row["key"], "order": "".join(order)}
            for arm in order:
                rec[arm] = _ask(arm, row["question"], key, args.timeout)
            _append(out, rec)
        served = (rec["A"]["served"], rec["B"]["served"])
        for v in _judge_row(rec, row, args.axes, caller, summaries, done, jout):
            tally.setdefault(v["axis"], {}).setdefault(v["outcome"], 0)
            tally[v["axis"]][v["outcome"]] += 1
        summary = "; ".join(
            f"{axis} B {c.get('B', 0)} A {c.get('A', 0)} tie {c.get('tie', 0) + c.get('position_disagreement', 0)}"
            f" invalid {c.get('invalid', 0)}" for axis, c in tally.items())
        print(f"{i + 1}/{len(sample)} {row['key']} served {served} words A {len(rec['A']['answer'].split())}"
              f" B {len(rec['B']['answer'].split())} | {summary} | {(time.time() - started) / 60:.1f} min", flush=True)
        misses = 0 if served == ("primary", "primary") else misses + 1
        if misses >= 3:
            raise SystemExit("3 consecutive rows not served by the primary leg on both arms; stopped")


# --- report ------------------------------------------------------------------------------


def _paired(pairs: list[tuple[float, float]]) -> dict:
    """Per-row paired comparison: means, rows where B is higher / lower, two-sided sign test."""
    higher = sum(1 for a, b in pairs if b > a)
    lower = sum(1 for a, b in pairs if b < a)
    return {"mean_A": round(st.mean(a for a, _ in pairs), 4) if pairs else 0,
            "mean_B": round(st.mean(b for _, b in pairs), 4) if pairs else 0,
            "B_higher": higher, "B_lower": lower, "p_two_sided": _sign_test(higher, lower)}


def _mechanism(answer: str, refs: list[str]) -> dict:
    """What the two switches act on: coordinates the prose names, and the grain on the wire."""
    from app.data.provision_coordinates import coordinate_exists
    from app.routes.regenold import _prose_named_subpoints

    named = sorted({leaf for leaves in _prose_named_subpoints(answer).values() for leaf in leaves})
    return {"prose_coords": len(named), "prose_coords_invalid": sum(1 for c in named if not coordinate_exists(c)),
            "invalid": [c for c in named if not coordinate_exists(c)],
            "wire_subparagraph": sum(1 for r in refs if "." in r), "wire_refs": len(refs)}


def _heads(refs: list[str]) -> set[str]:
    from evals.bench.metrics import article_heads

    return set(article_heads(refs))


def cmd_report(args: argparse.Namespace) -> None:
    from evals.harness.easyhard_ab import _score_row
    from evals.harness.probe_set import ProbeRow

    sample = {r["key"]: r for r in json.loads(Path(args.sample).read_text(encoding="utf-8"))["rows"]}
    answers = [r for r in _jsonl(Path(args.answers)) if r["key"] in sample]
    valid = [r for r in answers if (r["A"]["served"], r["B"]["served"]) == ("primary", "primary")
             and r["A"]["status"] == 200 and r["B"]["status"] == 200]
    report: dict = {"asked": len(answers), "valid": len(valid),
                    "excluded": [r["key"] for r in answers if r not in valid]}
    judged = _jsonl(Path(args.judge)) if args.judge and Path(args.judge).exists() else []
    kept = {r["key"] for r in valid}
    judged = [j for j in judged if j["key"] in kept]
    axes: dict[str, dict] = {}
    for j in judged:
        a = axes.setdefault(j["axis"], {"B": 0, "A": 0, "tie": 0, "position_disagreement": 0, "invalid": 0})
        a[j["outcome"]] = a.get(j["outcome"], 0) + 1
    for a in axes.values():
        a["p_two_sided"] = _sign_test(a["B"], a["A"])
    report["judge"] = axes

    words = [(len(r["A"]["answer"].split()), len(r["B"]["answer"].split())) for r in valid]
    shorter = sum(1 for a, b in words if b < a)
    longer = sum(1 for a, b in words if b > a)
    report["answer_words"] = {
        "mean_A": round(st.mean(a for a, _ in words), 1) if words else 0,
        "mean_B": round(st.mean(b for _, b in words), 1) if words else 0,
        "B_shorter": shorter, "B_longer": longer, "p_two_sided": _sign_test(shorter, longer),
    }
    counts = [(len(r["A"]["refs"]), len(r["B"]["refs"])) for r in valid]
    fewer = sum(1 for a, b in counts if b < a)
    more = sum(1 for a, b in counts if b > a)
    added: dict[str, int] = {}
    removed: dict[str, int] = {}
    for r in valid:
        for h in _heads(r["B"]["refs"]) - _heads(r["A"]["refs"]):
            added[h] = added.get(h, 0) + 1
        for h in _heads(r["A"]["refs"]) - _heads(r["B"]["refs"]):
            removed[h] = removed.get(h, 0) + 1
    report["references"] = {
        "lists_changed": sum(1 for r in valid if r["A"]["refs"] != r["B"]["refs"]),
        "head_sets_changed": sum(1 for r in valid if _heads(r["A"]["refs"]) != _heads(r["B"]["refs"])),
        "mean_A": round(st.mean(a for a, _ in counts), 2) if counts else 0,
        "mean_B": round(st.mean(b for _, b in counts), 2) if counts else 0,
        "B_fewer": fewer, "B_more": more, "p_two_sided": _sign_test(fewer, more),
        "heads_added_by_B": dict(sorted(added.items(), key=lambda x: -x[1])),
        "heads_removed_by_B": dict(sorted(removed.items(), key=lambda x: -x[1])),
    }
    gold_rows = [r for r in valid if sample[r["key"]]["expected_refs"]]
    scored = {"A": [], "B": []}
    for r in gold_rows:
        s = sample[r["key"]]
        probe = ProbeRow(id=s["probe_id"], source="probe", category="", is_multiturn=False,
                         messages=({"role": "user", "content": s["question"]},),
                         expected_refs=tuple(s["expected_refs"]), expected_keywords=tuple(s["expected_keywords"]))
        for arm in ("A", "B"):
            scored[arm].append(_score_row(probe, r[arm]["answer"], r[arm]["refs"]))
    if gold_rows:
        report["gold_rows"] = {
            "n": len(gold_rows),
            **{axis: _paired([(a[axis], b[axis]) for a, b in zip(scored["A"], scored["B"], strict=True)])
               for axis in ("ref_loose", "ref_strict", "ref_conc", "kw_recall")},
            "gold_dropped_head": {
                "sum_A": int(sum(x["gold_dropped_head"] for x in scored["A"])),
                "sum_B": int(sum(x["gold_dropped_head"] for x in scored["B"])),
                **{k: v for k, v in _paired([(a["gold_dropped_head"], b["gold_dropped_head"])
                                              for a, b in zip(scored["A"], scored["B"], strict=True)]).items()
                   if k in ("B_higher", "B_lower", "p_two_sided")},
            },
            "dropped_by_B_only": [
                {"key": r["key"], "refs": sorted(set(b["gold_dropped_head_refs"]) - set(a["gold_dropped_head_refs"]))}
                for r, a, b in zip(gold_rows, scored["A"], scored["B"], strict=True)
                if set(b["gold_dropped_head_refs"]) - set(a["gold_dropped_head_refs"])
            ],
            "dropped_by_A_only": [
                {"key": r["key"], "refs": sorted(set(a["gold_dropped_head_refs"]) - set(b["gold_dropped_head_refs"]))}
                for r, a, b in zip(gold_rows, scored["A"], scored["B"], strict=True)
                if set(a["gold_dropped_head_refs"]) - set(b["gold_dropped_head_refs"])
            ],
        }
    mech = {arm: [_mechanism(r[arm]["answer"], r[arm]["refs"]) for r in valid] for arm in ("A", "B")}
    report["mechanism"] = {
        "prose_coords_invalid": {"sum_A": sum(m["prose_coords_invalid"] for m in mech["A"]),
                                 "sum_B": sum(m["prose_coords_invalid"] for m in mech["B"]),
                                 **_paired([(a["prose_coords_invalid"], b["prose_coords_invalid"])
                                            for a, b in zip(mech["A"], mech["B"], strict=True)]),
                                 "examples_A": sorted({c for m in mech["A"] for c in m["invalid"]})[:20],
                                 "examples_B": sorted({c for m in mech["B"] for c in m["invalid"]})[:20]},
        "prose_coords": _paired([(a["prose_coords"], b["prose_coords"]) for a, b in zip(mech["A"], mech["B"], strict=True)]),
        "wire_subparagraph": _paired([(a["wire_subparagraph"], b["wire_subparagraph"])
                                      for a, b in zip(mech["A"], mech["B"], strict=True)]),
    }
    budget_fired = sum(1 for r in valid if any(b["trimmed"] for b in r["B"]["budgets"]))
    report["live_reach"] = {
        "B_budget_trimmed_rows": budget_fired,
        "graph_chars_mean_A": round(st.mean(sum(b["out_chars"] for b in r["A"]["budgets"]) for r in valid), 0) if valid else 0,
        "graph_chars_mean_B": round(st.mean(sum(b["out_chars"] for b in r["B"]["budgets"]) for r in valid), 0) if valid else 0,
        "latency_ms_median_A": st.median(r["A"]["latency_ms"] for r in valid) if valid else 0,
        "latency_ms_median_B": st.median(r["B"]["latency_ms"] for r in valid) if valid else 0,
    }
    Path(args.out).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1))


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("capture")
    s.add_argument("reach")
    s.add_argument("n", type=int)
    s.add_argument("out")
    a = sub.add_parser("answers")
    a.add_argument("sample")
    a.add_argument("out")
    a.add_argument("--env-file", default=str(MAIN_ENV))
    a.add_argument("--timeout", type=float, default=240.0)
    rr = sub.add_parser("run")
    rr.add_argument("sample")
    rr.add_argument("out")
    rr.add_argument("judge_out")
    rr.add_argument("--env-file", default=str(MAIN_ENV))
    rr.add_argument("--timeout", type=float, default=240.0)
    rr.add_argument("--axes", nargs="+", default=["correctness"])
    rr.add_argument("--model", default="claude-sonnet-5-5")
    rr.add_argument("--judge-timeout", type=float, default=180.0)
    rp = sub.add_parser("repeat")
    rp.add_argument("sample")
    rp.add_argument("first")
    rp.add_argument("out")
    rp.add_argument("--arms", default="ABC", choices=("ABC", "AC", "AB"))
    rp.add_argument("--env-file", default=str(MAIN_ENV))
    rp.add_argument("--timeout", type=float, default=240.0)
    j = sub.add_parser("judge")
    j.add_argument("sample")
    j.add_argument("answers")
    j.add_argument("out")
    j.add_argument("--axes", nargs="+", default=["correctness"])
    j.add_argument("--model", default="claude-sonnet-5-5")
    j.add_argument("--timeout", type=float, default=180.0)
    r = sub.add_parser("report")
    r.add_argument("sample")
    r.add_argument("answers")
    r.add_argument("judge")
    r.add_argument("out")
    args = parser.parse_args()
    {"sample": cmd_sample, "answers": cmd_answers, "run": cmd_run, "repeat": cmd_repeat, "judge": cmd_judge,
     "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    main()
