"""Bounded paid R448 paired screen for the two tracked Annex VIII / drone rows.

Protocol: tracked reconstructed-gold questions only; REGENOLD_CONCISE_CONTRACT
OFF vs ON; three independently requested generations per arm and question;
clear the route response cache before every generation; require every answer to
land on the configured Stage-2 primary; score all gold criteria with three
independent grouped Bedrock Qwen judge repetitions.

Run from the repository root with the workspace Python:
    ../.venv/Scripts/python.exe docs/measurements/r448/paid_paired_screen_rg037_rg085.py

The root workspace .env is loaded explicitly (it lives one directory above this
worktree). No environment values or credentials are written to the artifacts.
The run is intentionally fail-closed: a provider preflight failure spends no
benchmark generations, and any degraded/non-primary generation invalidates the
screen rather than being scored as an R448 answer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
# This script lives under docs/, so Python otherwise places only that subtree
# on sys.path; make imports resolve to the active branch rather than a sibling
# checkout that may appear earlier in ambient PYTHONPATH.
sys.path.insert(0, str(REPO))
DEFAULT_OUT = HERE / "paid-screen-rg037-rg085-20260927"
GOLD_PATH = REPO / "docs" / "measurements" / "r388" / "official_gold_n110.jsonl"
IDS = ("rg_037", "rg_085")
SAMPLES = 3
MAX_GENERATION_ATTEMPTS = 16
CONCISE_ENV = "REGENOLD_CONCISE_CONTRACT"
CONCISE_MARKER = "LENGTH LIMIT (a ceiling for this reply, not a target):"
JUDGE_MODEL = "qwen.qwen3-235b-a22b-2507-v1:0"
JUDGE_REPEATS = 3


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, data: Any) -> None:
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def append_jsonl(path: Path, data: Any) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def load_gold() -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for line in GOLD_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("id") in IDS:
            if row["id"] in rows:
                raise RuntimeError(f"duplicate tracked gold row: {row['id']}")
            rows[row["id"]] = row
    if set(rows) != set(IDS):
        raise RuntimeError(f"tracked gold is missing targets: {sorted(set(IDS) - set(rows))}")
    if len(rows["rg_037"].get("criteria") or []) != 6:
        raise RuntimeError("rg_037 tracked gold changed: expected its six Annex VIII criteria")
    if len(rows["rg_085"].get("criteria") or []) != 4:
        raise RuntimeError("rg_085 tracked gold changed: expected its four drone criteria")
    for qid, row in rows.items():
        if not row.get("question") or not row.get("expected_refs"):
            raise RuntimeError(f"tracked gold row {qid} lacks question or grounding refs")
    return rows


def load_runtime_env() -> Path:
    env_path = REPO.parent / ".env"
    if not env_path.is_file():
        raise RuntimeError(f"required workspace .env not found at {env_path}")
    from dotenv import load_dotenv

    load_dotenv(env_path, override=False)
    # The workspace .env has now been explicitly loaded. Do not let application
    # imports search for a different, checkout-local .env.
    os.environ["REGENOLD_SKIP_DOTENV"] = "1"
    os.environ["REGENOLD_SKIP_STARTUP_LOG"] = "1"
    os.environ["R388_JUDGE_GROUPED"] = "1"
    os.environ["R388_JUDGE_TEMPERATURE"] = "0.1"
    return env_path


def error_category(error: Any) -> str | None:
    if not error:
        return None
    low = str(error).lower()
    if "network_error" in low or "timed out" in low or "connection" in low:
        return "network_error"
    if "api_status_" in low or "accessdenied" in low or "validationexception" in low:
        return "provider_rejected"
    return "provider_error"


def stage2_provenance(body: dict[str, Any]) -> dict[str, Any]:
    trace: Any = body.get("reasoning")
    if isinstance(trace, str):
        try:
            trace = json.loads(trace)
        except (TypeError, json.JSONDecodeError):
            trace = None
    if not isinstance(trace, dict):
        return {"stage2_polish": None, "stage2_model": "", "stage2_served_by": ""}
    model = ""
    served_by = ""
    for note in trace.get("notes") or []:
        if not isinstance(note, str):
            continue
        if not model and "stage2_model=" in note:
            model = note.split("stage2_model=", 1)[1].split()[0]
        if not served_by and "stage2_served_by=" in note:
            served_by = note.split("stage2_served_by=", 1)[1].split()[0]
    return {
        "stage2_polish": trace.get("stage2_polish"),
        "stage2_model": model,
        "stage2_served_by": served_by,
        "retrieval_path": trace.get("retrieval_path"),
        "engine_confidence": trace.get("engine_confidence"),
    }


def cache_snapshot(cache: Any) -> dict[str, int]:
    return {
        "entries": len(getattr(cache, "_data", {}) or {}),
        "hits": int(getattr(cache, "hits", 0) or 0),
        "misses": int(getattr(cache, "misses", 0) or 0),
    }


def generation_is_valid(record: dict[str, Any], stage2_model: str) -> bool:
    """Whether this attempt is eligible for the paired answer/judge sample."""
    arm = record.get("arm")
    expected_marker = arm == "ON"
    provenance = record.get("provenance") or {}
    transport = record.get("stage2_transport") or {}
    calls = record.get("stage2_primary_calls") or []
    return bool(
        arm in {"OFF", "ON"}
        and int(record.get("http_status") or 0) == 200
        and str(record.get("answer") or "").strip()
        and not record.get("route_warning")
        and provenance.get("stage2_polish") is True
        and provenance.get("stage2_served_by") == "primary"
        and provenance.get("stage2_model") == stage2_model
        and any(
            call.get("contains_r448_length_limit") == expected_marker
            and call.get("error_category") is None
            and call.get("has_text")
            for call in calls
        )
        and int(transport.get("primary_ok", 0) or 0) >= 1
        and int(transport.get("fallback_attempts", 0) or 0) == 0
        and int(transport.get("primary_failed", 0) or 0) == 0
        and int((record.get("engine_cache_after") or {}).get("hits", 0) or 0) == 0
    )


def run_preflights(stage2_model: str) -> dict[str, Any]:
    from app.llm.openai_wrapper_provider import (
        OpenAIWrapperRequest,
        get_openai_wrapper_provider,
        resolve_wrapper_model,
    )
    from app.llm.stage2_policy import check_primary_base_url
    from app.llm.bedrock_client import BedrockRequest, get_bedrock_provider

    wrapper = get_openai_wrapper_provider()
    wrapper_base = str(getattr(wrapper, "_base_url", "") or "")
    if not check_primary_base_url(wrapper_base):
        raise RuntimeError("Stage-2 primary endpoint is outside the configured allowlist")
    start = time.perf_counter()
    response = wrapper.complete(
        OpenAIWrapperRequest(
            user="Reply with the single word ALIVE.",
            model=stage2_model,
            max_tokens=16,
            temperature=0.0,
            timeout_seconds=45.0,
        )
    )
    wrapper_probe = {
        "ok": not bool(response.error) and bool((response.text or "").strip()),
        "transport": "openai_wrapper_primary",
        "configured_model": stage2_model,
        "wire_model": resolve_wrapper_model(stage2_model),
        "elapsed_ms": round((time.perf_counter() - start) * 1000.0, 1),
        "reported_elapsed_ms": int(getattr(response, "elapsed_ms", 0) or 0),
        "prompt_tokens": int(getattr(response, "prompt_tokens", 0) or 0),
        "completion_tokens": int(getattr(response, "completion_tokens", 0) or 0),
        "error_category": error_category(response.error),
    }
    if not wrapper_probe["ok"]:
        raise RuntimeError(
            "Stage-2 primary preflight failed; no benchmark generations were sent "
            f"(category={wrapper_probe['error_category'] or 'empty_response'})"
        )

    bedrock = get_bedrock_provider()
    start = time.perf_counter()
    judged = bedrock.complete(
        BedrockRequest(
            user="Reply with the single word ALIVE.",
            model=JUDGE_MODEL,
            max_tokens=16,
            temperature=0.0,
            timeout_seconds=60.0,
        )
    )
    judge_probe = {
        "ok": not bool(judged.error) and bool((judged.text or "").strip()),
        "transport": "bedrock_judge",
        "model": JUDGE_MODEL,
        "elapsed_ms": round((time.perf_counter() - start) * 1000.0, 1),
        "reported_elapsed_ms": int(getattr(judged, "elapsed_ms", 0) or 0),
        "input_tokens": int(getattr(judged, "input_tokens", 0) or 0),
        "output_tokens": int(getattr(judged, "output_tokens", 0) or 0),
        "error_category": error_category(judged.error),
    }
    if not judge_probe["ok"]:
        raise RuntimeError(
            "Bedrock judge preflight failed; no benchmark generations were sent "
            f"(category={judge_probe['error_category'] or 'empty_response'})"
        )
    return {"stage2_primary": wrapper_probe, "judge": judge_probe}


def do_generations(
    *,
    gold: dict[str, dict[str, Any]],
    out_dir: Path,
    stage2_model: str,
    existing_attempts: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    from pydantic import SecretStr
    from fastapi.testclient import TestClient
    from app.config import settings
    from app.main import app
    from app.rate_limit import limiter
    from app.routes.regenold import _ENGINE_CACHE
    from app.llm import stage2_policy
    from app.llm.openai_wrapper_provider import get_openai_wrapper_provider

    local_key = "regenold-r448-paid-screen"
    settings.regenold.api_key = SecretStr(local_key)
    client = TestClient(app)
    wrapper = get_openai_wrapper_provider()
    original_complete = wrapper.complete
    active: dict[str, Any] | None = None
    active_lock = threading.Lock()

    def tracked_complete(request: Any) -> Any:
        nonlocal active
        request_model = str(getattr(request, "model", "") or "")
        is_target_model = request_model.strip().lower() == stage2_model.strip().lower()
        if not is_target_model:
            return original_complete(request)
        user = str(getattr(request, "user", "") or "")
        event: dict[str, Any] = {
            "requested_model": request_model,
            "user_chars": len(user),
            "user_sha256": hashlib.sha256(user.encode("utf-8")).hexdigest(),
            "contains_r448_length_limit": CONCISE_MARKER in user,
        }
        started = time.perf_counter()
        result = original_complete(request)
        event.update(
            {
                "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
                "reported_elapsed_ms": int(getattr(result, "elapsed_ms", 0) or 0),
                "response_model": str(getattr(result, "model", "") or ""),
                "error_category": error_category(getattr(result, "error", None)),
                "finish_reason": getattr(result, "finish_reason", None),
                "prompt_tokens": int(getattr(result, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(result, "completion_tokens", 0) or 0),
                "has_text": bool((getattr(result, "text", "") or "").strip()),
            }
        )
        with active_lock:
            if active is not None:
                active["stage2_primary_calls"].append(event)
        return result

    # The route and the preflight use the same process-wide primary provider.
    wrapper.complete = tracked_complete
    generation_path = out_dir / "generations.jsonl"
    invalid: list[str] = []
    accepted: dict[str, dict[str, Any]] = {
        str(record["key"]): record
        for record in existing_attempts or []
        if record.get("key") and generation_is_valid(record, stage2_model)
    }
    attempts_this_run = 0
    historical_attempt_count = len(existing_attempts or [])
    try:
        with client:
            for sample in range(SAMPLES):
                for question_index, qid in enumerate(IDS):
                    # Balance which arm goes first across samples and questions.
                    arms = ("OFF", "ON") if (sample + question_index) % 2 == 0 else ("ON", "OFF")
                    for arm in arms:
                        generation_key = f"{qid}#{arm}#s{sample}"
                        if generation_key in accepted:
                            continue
                        if historical_attempt_count + attempts_this_run >= MAX_GENERATION_ATTEMPTS:
                            invalid.append(
                                f"{generation_key}: bounded generation-attempt cap "
                                f"({MAX_GENERATION_ATTEMPTS}) reached"
                            )
                            return list(accepted.values()), invalid
                        os.environ[CONCISE_ENV] = "0" if arm == "OFF" else "1"
                        flag_value = os.environ.get(CONCISE_ENV, "").strip().lower()
                        flag_is_on = flag_value not in {"0", "false", "no", "off"}
                        if flag_is_on != (arm == "ON"):
                            raise RuntimeError(f"could not set the R448 flag for arm {arm}")

                        _ENGINE_CACHE.clear()
                        stage2_policy.reset_transport_stats()
                        with active_lock:
                            active = {
                                "stage2_primary_calls": [],
                                "arm": arm,
                                "id": qid,
                                "sample": sample,
                            }

                        try:
                            limiter.reset()
                        except Exception:  # noqa: BLE001 — the local limiter is best-effort
                            pass
                        attempts_this_run += 1
                        start = time.perf_counter()
                        response = client.post(
                            "/api/v1/regenold/eu-ai-act/ask?include_reasoning=true",
                            json=[{"role": "user", "content": gold[qid]["question"]}],
                            headers={"X-Regenold-Api-Key": local_key},
                            timeout=180.0,
                        )
                        wall_ms = round((time.perf_counter() - start) * 1000.0, 1)
                        with active_lock:
                            provider_calls = list(active["stage2_primary_calls"])
                            active = None

                        body: dict[str, Any] = {}
                        if response.status_code == 200:
                            try:
                                parsed = response.json()
                                if isinstance(parsed, dict):
                                    body = parsed
                            except Exception:  # noqa: BLE001
                                pass
                        answer = str(body.get("answer") or "")
                        provenance = stage2_provenance(body)
                        transport = stage2_policy.transport_stats()
                        after_cache = cache_snapshot(_ENGINE_CACHE)
                        record = {
                            "key": f"{qid}#{arm}#s{sample}",
                            "id": qid,
                            "sample": sample,
                            "arm": arm,
                            "concise_contract_enabled": arm == "ON",
                            "question": gold[qid]["question"],
                            "answer": answer,
                            "answer_chars": len(answer),
                            "answer_words": len(answer.split()),
                            "answer_sha256": hashlib.sha256(answer.encode("utf-8")).hexdigest(),
                            "references": list(body.get("references") or []),
                            "latency_ms": wall_ms,
                            "http_status": response.status_code,
                            "route_warning": body.get("warning"),
                            "provenance": provenance,
                            "stage2_primary_calls": provider_calls,
                            "stage2_transport": transport,
                            "engine_cache_after": after_cache,
                            "captured_at": utc_now(),
                        }

                        expected_marker = arm == "ON"
                        marked_main_calls = [
                            call for call in provider_calls
                            if call["contains_r448_length_limit"] == expected_marker
                        ]
                        problems = []
                        if response.status_code != 200:
                            problems.append(f"HTTP {response.status_code}")
                        if not answer:
                            problems.append("empty answer")
                        if body.get("warning"):
                            problems.append("route reported degraded fallback")
                        if provenance.get("stage2_polish") is not True:
                            problems.append("Stage-2 polish did not land")
                        if provenance.get("stage2_served_by") != "primary":
                            problems.append(
                                "answer was not marked as served by the Stage-2 primary"
                            )
                        if provenance.get("stage2_model") != stage2_model:
                            problems.append(
                                "trace model does not match the configured Stage-2 model"
                            )
                        if not any(
                            call["contains_r448_length_limit"] == expected_marker
                            and call["error_category"] is None
                            and call["has_text"]
                            for call in provider_calls
                        ):
                            problems.append(
                                "no successful Stage-2 primary request with the expected "
                                "R448 prompt marker"
                            )
                        if not marked_main_calls:
                            problems.append("could not verify the arm's Stage-2 prompt marker")
                        if int(transport.get("primary_ok", 0) or 0) < 1:
                            problems.append("Stage-2 transport counters show no primary success")
                        if int(transport.get("fallback_attempts", 0) or 0) > 0:
                            problems.append("Stage-2 fallback was attempted")
                        if int(transport.get("primary_failed", 0) or 0) > 0:
                            problems.append("Stage-2 primary reported a failed call")
                        if after_cache["hits"] > 0:
                            problems.append("route returned an engine-cache hit")
                        record["generation_valid"] = not problems
                        record["generation_invalid_reasons"] = problems
                        append_jsonl(generation_path, record)

                        if problems:
                            print(
                                f"  INVALID attempt {record['key']}: "
                                f"{' ; '.join(problems)}; retaining attempt for audit",
                                flush=True,
                            )
                        else:
                            accepted[record["key"]] = record
                            print(
                                f"  {record['key']}: {record['answer_chars']} chars, "
                                f"{wall_ms / 1000:.1f}s, primary Stage-2, "
                                f"prompt marker={'ON' if expected_marker else 'OFF'}",
                                flush=True,
                            )
    finally:
        wrapper.complete = original_complete
        try:
            client.close()
        except Exception:  # noqa: BLE001
            pass
    expected_keys = {
        f"{qid}#{arm}#s{sample}"
        for qid in IDS
        for arm in ("OFF", "ON")
        for sample in range(SAMPLES)
    }
    missing_keys = sorted(expected_keys - set(accepted))
    if missing_keys:
        attempts_by_key: dict[str, list[dict[str, Any]]] = {}
        for attempt in read_jsonl(generation_path):
            attempts_by_key.setdefault(str(attempt.get("key") or ""), []).append(attempt)
        for key in missing_keys:
            count = len(attempts_by_key.get(key, []))
            last = attempts_by_key.get(key, [{}])[-1]
            reasons = last.get("generation_invalid_reasons") or ["no attempt recorded"]
            invalid.append(
                f"{key}: {count} attempt(s), last result: {'; '.join(reasons)}"
            )
    return list(accepted.values()), invalid


def do_judging(
    generations: list[dict[str, Any]],
    *,
    gold: dict[str, dict[str, Any]],
    out_dir: Path,
) -> list[dict[str, Any]]:
    from app.llm.bedrock_client import get_bedrock_provider
    from evals.official import judge

    judge.configure_judge(provider="bedrock", model=JUDGE_MODEL, grouped=True)
    bedrock = get_bedrock_provider()
    original_complete = bedrock.complete
    provider_calls: list[dict[str, Any]] = []
    calls_lock = threading.Lock()

    def tracked_bedrock(request: Any) -> Any:
        started = time.perf_counter()
        result = original_complete(request)
        event = {
            "model": str(getattr(request, "model", "") or ""),
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
            "reported_elapsed_ms": int(getattr(result, "elapsed_ms", 0) or 0),
            "error_category": error_category(getattr(result, "error", None)),
            "has_text": bool((getattr(result, "text", "") or "").strip()),
            "input_tokens": int(getattr(result, "input_tokens", 0) or 0),
            "output_tokens": int(getattr(result, "output_tokens", 0) or 0),
        }
        with calls_lock:
            provider_calls.append(event)
        return result

    bedrock.complete = tracked_bedrock
    judge_path = out_dir / "judgements.jsonl"
    judged_records: list[dict[str, Any]] = []
    try:
        for index, generation in enumerate(generations, 1):
            qid = generation["id"]
            gold_row = gold[qid]
            row_for_judge = {
                "id": generation["key"],
                "question": gold_row["question"],
                "answer": generation["answer"],
                "criteria": list(gold_row["criteria"]),
                "expected_refs": list(gold_row["expected_refs"]),
            }
            before_calls = len(provider_calls)
            try:
                verdict = judge.judge_row(row_for_judge, repeats=JUDGE_REPEATS)
            except Exception as exc:  # noqa: BLE001 — preserve as unknown, never as FAIL
                verdict = {
                    "criteria": [False] * len(gold_row["criteria"]),
                    "criterion_remarks": [],
                    "tone_ok": False,
                    "tone_remark": "",
                    "_judge_runs": 0,
                    "_tone_runs": 0,
                    "_criteria_rate_min": None,
                    "_criteria_rate_max": None,
                    "_corr_runs": [None] * JUDGE_REPEATS,
                    "_tone_runs_raw": [None] * JUDGE_REPEATS,
                    "_judge_errors": JUDGE_REPEATS,
                    "_judge_exception": type(exc).__name__,
                }
            calls_for_row = provider_calls[before_calls:]
            vector = (
                list(verdict.get("criteria") or [])
                if int(verdict.get("_judge_runs", 0) or 0) > 0
                else None
            )
            votes = []
            raw_runs = list(verdict.get("_corr_runs") or [])
            for repeat in range(JUDGE_REPEATS):
                run = raw_runs[repeat] if repeat < len(raw_runs) else None
                votes.append(list(run) if isinstance(run, list) else None)
            tone_votes = list(verdict.get("_tone_runs_raw") or [])
            while len(tone_votes) < JUDGE_REPEATS:
                tone_votes.append(None)
            tone_vector = (
                bool(verdict.get("tone_ok"))
                if int(verdict.get("_tone_runs", 0) or 0) > 0
                else None
            )
            record = {
                "generation_key": generation["key"],
                "id": qid,
                "sample": generation["sample"],
                "arm": generation["arm"],
                "answer_chars": generation["answer_chars"],
                "criteria_text": list(gold_row["criteria"]),
                "criteria_majority": vector,
                "criteria_votes_by_repeat": votes,
                "tone_majority": tone_vector,
                "tone_votes_by_repeat": tone_votes[:JUDGE_REPEATS],
                "criterion_remarks": list(verdict.get("criterion_remarks") or []),
                "tone_remark": str(verdict.get("tone_remark") or ""),
                "judge_runs": int(verdict.get("_judge_runs", 0) or 0),
                "tone_runs": int(verdict.get("_tone_runs", 0) or 0),
                "judge_errors": int(verdict.get("_judge_errors", 0) or 0),
                "criteria_rate_min": verdict.get("_criteria_rate_min"),
                "criteria_rate_max": verdict.get("_criteria_rate_max"),
                "judge_exception_type": verdict.get("_judge_exception"),
                "judge_identity": judge.judge_identity(),
                "provider_calls": calls_for_row,
                "captured_at": utc_now(),
            }
            append_jsonl(judge_path, record)
            judged_records.append(record)
            passed = sum(1 for value in (vector or []) if value)
            total = len(gold_row["criteria"])
            print(
                f"  judge {index:02d}/{len(generations)} {generation['key']}: "
                f"criteria {passed if vector is not None else 'unknown'}/"
                f"{total}, live={record['judge_runs']}/{JUDGE_REPEATS}, "
                f"tone={record['tone_runs']}/{JUDGE_REPEATS}, "
                f"Bedrock calls={len(calls_for_row)}",
                flush=True,
            )
    finally:
        bedrock.complete = original_complete
    return judged_records


def _mean(values: list[float]) -> float | None:
    return round(statistics.mean(values), 2) if values else None


def build_summary(
    generations: list[dict[str, Any]],
    judgements: list[dict[str, Any]],
    gold: dict[str, dict[str, Any]],
    preflights: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    judge_by_key = {row["generation_key"]: row for row in judgements}
    by_id: dict[str, Any] = {}
    paired_chars: list[int] = []
    pair_criterion_changes = {"on_gained": 0, "on_lost": 0, "unchanged_pass": 0, "unchanged_fail": 0, "unknown": 0}

    for qid in IDS:
        q_generations = [row for row in generations if row["id"] == qid]
        per_arm: dict[str, Any] = {}
        for arm in ("OFF", "ON"):
            arm_rows = sorted(
                (row for row in q_generations if row["arm"] == arm),
                key=lambda row: row["sample"],
            )
            char_counts = [int(row["answer_chars"]) for row in arm_rows]
            crit_stats = []
            for criterion_index, text in enumerate(gold[qid]["criteria"]):
                passed = failed = unknown = 0
                for generation in arm_rows:
                    judgment = judge_by_key.get(generation["key"])
                    vector = judgment.get("criteria_majority") if judgment else None
                    value = (
                        vector[criterion_index]
                        if isinstance(vector, list) and criterion_index < len(vector)
                        else None
                    )
                    if value is True:
                        passed += 1
                    elif value is False:
                        failed += 1
                    else:
                        unknown += 1
                crit_stats.append(
                    {
                        "criterion": text,
                        "passed": passed,
                        "failed": failed,
                        "unknown": unknown,
                        "pass_rate_known": round(passed / (passed + failed), 4)
                        if passed + failed else None,
                    }
                )
            judged_complete = [
                judge_by_key[row["key"]]
                for row in arm_rows
                if row["key"] in judge_by_key
                and judge_by_key[row["key"]].get("judge_runs") == JUDGE_REPEATS
            ]
            full_vectors = [
                item.get("criteria_majority")
                for item in judged_complete
                if isinstance(item.get("criteria_majority"), list)
            ]
            per_arm[arm] = {
                "n_generations": len(arm_rows),
                "answer_chars": char_counts,
                "mean_answer_chars": _mean(char_counts),
                "median_answer_chars": round(statistics.median(char_counts), 2) if char_counts else None,
                "criterion_passes": sum(item["passed"] for item in crit_stats),
                "criterion_failures": sum(item["failed"] for item in crit_stats),
                "criterion_unknowns": sum(item["unknown"] for item in crit_stats),
                "criterion_retention_rate_known": (
                    round(
                        sum(item["passed"] for item in crit_stats)
                        / max(1, sum(item["passed"] + item["failed"] for item in crit_stats)),
                        4,
                    )
                    if any(item["passed"] + item["failed"] for item in crit_stats)
                    else None
                ),
                "all_criteria_passed_generations": sum(
                    1 for vector in full_vectors
                    if len(vector) == len(gold[qid]["criteria"]) and all(vector)
                ),
                "full_three_repeat_judgements": len(judged_complete),
                "criterion_by_criterion": crit_stats,
            }

        off_by_sample = {row["sample"]: row for row in q_generations if row["arm"] == "OFF"}
        on_by_sample = {row["sample"]: row for row in q_generations if row["arm"] == "ON"}
        char_deltas = []
        for sample in range(SAMPLES):
            off = off_by_sample.get(sample)
            on = on_by_sample.get(sample)
            if not off or not on:
                continue
            delta = int(on["answer_chars"]) - int(off["answer_chars"])
            paired_chars.append(delta)
            char_deltas.append({
                "sample": sample,
                "off_chars": off["answer_chars"],
                "on_chars": on["answer_chars"],
                "on_minus_off_chars": delta,
                "on_vs_off_percent": round(100.0 * delta / max(1, int(off["answer_chars"])), 2),
            })
            off_j = judge_by_key.get(off["key"])
            on_j = judge_by_key.get(on["key"])
            ov = off_j.get("criteria_majority") if off_j else None
            nv = on_j.get("criteria_majority") if on_j else None
            for index in range(len(gold[qid]["criteria"])):
                old = ov[index] if isinstance(ov, list) and index < len(ov) else None
                new = nv[index] if isinstance(nv, list) and index < len(nv) else None
                if old is None or new is None:
                    pair_criterion_changes["unknown"] += 1
                elif old is False and new is True:
                    pair_criterion_changes["on_gained"] += 1
                elif old is True and new is False:
                    pair_criterion_changes["on_lost"] += 1
                elif old and new:
                    pair_criterion_changes["unchanged_pass"] += 1
                else:
                    pair_criterion_changes["unchanged_fail"] += 1
        off_mean = per_arm["OFF"]["mean_answer_chars"]
        on_mean = per_arm["ON"]["mean_answer_chars"]
        by_id[qid] = {
            "criteria_count": len(gold[qid]["criteria"]),
            "arms": per_arm,
            "paired_answer_length_deltas": char_deltas,
            "mean_paired_on_minus_off_chars": _mean([item["on_minus_off_chars"] for item in char_deltas]),
            "mean_answer_length_change_percent": (
                round(100.0 * (on_mean - off_mean) / max(1, off_mean), 2)
                if off_mean is not None and on_mean is not None else None
            ),
        }

    all_by_arm: dict[str, Any] = {}
    for arm in ("OFF", "ON"):
        rows = [row for row in generations if row["arm"] == arm]
        lengths = [int(row["answer_chars"]) for row in rows]
        pass_count = fail_count = unknown_count = 0
        full_vectors = 0
        full_pass = 0
        judged_rows = []
        for generation in rows:
            judged = judge_by_key.get(generation["key"])
            vector = judged.get("criteria_majority") if judged else None
            if isinstance(vector, list):
                judged_rows.append(judged)
                pass_count += sum(1 for value in vector if value is True)
                fail_count += sum(1 for value in vector if value is False)
                if judged.get("judge_runs") == JUDGE_REPEATS:
                    full_vectors += 1
                    if len(vector) == len(gold[generation["id"]]["criteria"]) and all(vector):
                        full_pass += 1
            else:
                unknown_count += len(gold[generation["id"]]["criteria"])
        all_by_arm[arm] = {
            "n_generations": len(rows),
            "mean_answer_chars": _mean(lengths),
            "median_answer_chars": round(statistics.median(lengths), 2) if lengths else None,
            "answer_chars": lengths,
            "criterion_passes": pass_count,
            "criterion_failures": fail_count,
            "criterion_unknowns": unknown_count,
            "criterion_retention_rate_known": round(pass_count / (pass_count + fail_count), 4)
            if pass_count + fail_count else None,
            "full_three_repeat_judgements": sum(
                1 for item in judged_rows if item.get("judge_runs") == JUDGE_REPEATS
            ),
            "all_criteria_passed_generations": full_pass,
        }
    off_mean = all_by_arm["OFF"]["mean_answer_chars"]
    on_mean = all_by_arm["ON"]["mean_answer_chars"]
    provider_events = [event for row in judgements for event in row.get("provider_calls", [])]
    return {
        "status": "complete" if len(generations) == 12 and len(judgements) == 12 else "incomplete",
        "protocol": {
            "ids": list(IDS),
            "generation_samples_per_arm_per_question": SAMPLES,
            "generation_count_expected": 12,
            "judgements_per_answer": JUDGE_REPEATS,
            "grouped_judge": True,
            "judge_model": JUDGE_MODEL,
            "judge_temperature": 0.1,
            "stage2_model": preflights["stage2_primary"]["configured_model"],
            "generation_transport": "local FastAPI TestClient with live Stage-2 primary",
            "gold_source": str(GOLD_PATH.relative_to(REPO)).replace("\\", "/"),
            "gold_notice": "Tracked reconstructed gold; not the original evaluator's annotations.",
            "cache_policy": "clear route engine cache before every generation; require zero cache hits and a successful primary Stage-2 call",
        },
        "generation_attempt_count": len(read_jsonl(out_dir / "generations.jsonl"))
        if (out_dir / "generations.jsonl").is_file()
        else len(generations),
        "preflights": preflights,
        "paired": {
            "by_question": by_id,
            "overall_mean_answer_chars": {
                "OFF": all_by_arm["OFF"]["mean_answer_chars"],
                "ON": all_by_arm["ON"]["mean_answer_chars"],
            },
            "overall_mean_answer_length_change_percent": (
                round(100.0 * (on_mean - off_mean) / max(1, off_mean), 2)
                if off_mean is not None and on_mean is not None else None
            ),
            "paired_on_minus_off_chars": paired_chars,
            "mean_paired_on_minus_off_chars": _mean(paired_chars),
            "criterion_changes_across_paired_samples": pair_criterion_changes,
        },
        "arms_overall": all_by_arm,
        "judge_call_health": {
            "actual_bedrock_calls_including_retries": len(provider_events),
            "calls_with_provider_error": sum(1 for event in provider_events if event["error_category"]),
            "input_tokens_reported": sum(event["input_tokens"] for event in provider_events),
            "output_tokens_reported": sum(event["output_tokens"] for event in provider_events),
            "all_answers_have_three_live_criterion_runs": all(
                row.get("judge_runs") == JUDGE_REPEATS for row in judgements
            ) if judgements else False,
            "all_answers_have_three_live_tone_runs": all(
                row.get("tone_runs") == JUDGE_REPEATS for row in judgements
            ) if judgements else False,
        },
        "generations": generations,
        "judgements": judgements,
        "finished_at": utc_now(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--phase",
        choices=("all", "generate", "resume-generate", "judge"),
        default="all",
    )
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    out_dir = args.out_dir if args.out_dir.is_absolute() else REPO / args.out_dir
    generation_path = out_dir / "generations.jsonl"
    judgement_path = out_dir / "judgements.jsonl"
    manifest_path = out_dir / "manifest.json"
    result_path = out_dir / "results.json"

    fresh_run = args.phase in ("all", "generate")
    if fresh_run:
        if out_dir.exists() and any(out_dir.iterdir()):
            raise SystemExit(f"refusing to overwrite existing screen artifacts: {out_dir}")
        out_dir.mkdir(parents=True, exist_ok=True)
        manifest: dict[str, Any] = {
            "label": "r448-paid-paired-screen-rg037-rg085-20260927",
            "status": "starting",
            "started_at": utc_now(),
            "protocol": "R448 concise contract OFF/ON, 3 generations per arm per target; Bedrock Qwen grouped judge x3 per captured answer.",
            "artifacts": {},
        }
    else:
        if not generation_path.is_file():
            raise SystemExit(f"checkpoint missing: {generation_path}")
        if not manifest_path.is_file():
            raise SystemExit(f"screen manifest missing: {manifest_path}")
        if judgement_path.exists() or result_path.exists():
            raise SystemExit(f"refusing to overwrite existing judge artifacts: {out_dir}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("label") != "r448-paid-paired-screen-rg037-rg085-20260927":
            raise SystemExit(f"refusing to resume artifacts from another screen: {out_dir}")

    gold = load_gold()
    env_path = load_runtime_env()
    from app.config import settings
    from app.engines._graph_rag_impl import effective_stage2_model

    stage2_model = str(effective_stage2_model(complex_question=True) or "").strip()
    if not stage2_model:
        raise SystemExit("configured Stage-2 model could not be resolved")
    settings_snapshot = {
        "generation_provider": os.getenv("P2P_GRAPH_RAG_PROVIDER", "(unset)"),
        "stage2_model": stage2_model,
        "tracked_stage2_model": getattr(settings.graph_rag, "stage2_model", ""),
        "tracked_complex_model": getattr(settings.graph_rag, "complex_model", ""),
        "dotenv_loaded": env_path.is_file(),
    }
    manifest["settings"] = settings_snapshot
    manifest["resume_started_at"] = utc_now() if not fresh_run else None
    write_json(manifest_path, manifest)

    if args.phase in ("all", "generate", "resume-generate"):
        print("Running bounded primary-transport and Bedrock-judge preflights…", flush=True)
        try:
            preflights = run_preflights(stage2_model)
        except Exception as exc:  # noqa: BLE001 — record health result, then fail closed
            manifest.update({
                "status": "preflight_failed",
                "preflight_error_type": type(exc).__name__,
                "finished_at": utc_now(),
            })
            write_json(manifest_path, manifest)
            print(f"Preflight failed; no benchmark generations run ({type(exc).__name__}).", flush=True)
            return 2
        write_json(out_dir / "preflights.json", preflights)
        print(
            "Preflights passed: Stage-2 primary model="
            f"{stage2_model} ({preflights['stage2_primary']['elapsed_ms']:.0f} ms); "
            f"Bedrock judge={JUDGE_MODEL} ({preflights['judge']['elapsed_ms']:.0f} ms).",
            flush=True,
        )
        manifest["status"] = "generating"
        manifest["preflights"] = preflights
        write_json(manifest_path, manifest)
        previous_attempts = (
            read_jsonl(generation_path) if args.phase == "resume-generate" else []
        )
        generations, invalid = do_generations(
            gold=gold,
            out_dir=out_dir,
            stage2_model=stage2_model,
            existing_attempts=previous_attempts,
        )
        if invalid:
            attempts = read_jsonl(generation_path)
            manifest.update({
                "status": "generation_incomplete",
                "generation_count": len(generations),
                "generation_attempt_count": len(attempts),
                "invalid_generation_attempts": [
                    {
                        "key": record.get("key"),
                        "reasons": record.get("generation_invalid_reasons") or [],
                    }
                    for record in attempts if not generation_is_valid(record, stage2_model)
                ],
                "bounded_attempt_cap": MAX_GENERATION_ATTEMPTS,
                "finished_at": utc_now(),
            })
            manifest.pop("invalid_rows", None)
            manifest["artifacts"] = {"generations": generation_path.name}
            write_json(manifest_path, manifest)
            print("Screen invalid; no criteria were scored on degraded/non-primary generations.", flush=True)
            return 3
        if len(generations) != 12:
            manifest.update({"status": "generation_incomplete", "generation_count": len(generations), "generation_attempt_count": len(read_jsonl(generation_path)), "finished_at": utc_now()})
            write_json(manifest_path, manifest)
            return 3
    else:
        preflights_path = out_dir / "preflights.json"
        if not preflights_path.is_file():
            raise SystemExit(f"cannot judge: preflight record missing: {preflights_path}")
        preflights = json.loads(preflights_path.read_text(encoding="utf-8"))
        generations = [
            record for record in read_jsonl(generation_path)
            if generation_is_valid(record, stage2_model)
        ]
        generation_keys = [record.get("key") for record in generations]
        if len(generations) != 12 or len(set(generation_keys)) != 12:
            raise SystemExit(
                "expected 12 unique valid captured generations, found "
                f"{len(generations)}"
            )

    if args.phase in ("generate", "resume-generate"):
        manifest.update({
            "status": "generation_complete_judging_pending",
            "generation_count": len(generations),
            "generation_attempt_count": len(read_jsonl(generation_path)),
            "finished_at": utc_now(),
            "artifacts": {"generations": generation_path.name, "preflights": "preflights.json"},
        })
        write_json(manifest_path, manifest)
        return 0

    if args.phase in ("all", "judge"):
        print(f"Judging {len(generations)} answers: 3 grouped repeats per answer…", flush=True)
        manifest["status"] = "judging"
        write_json(manifest_path, manifest)
        judgements = do_judging(generations, gold=gold, out_dir=out_dir)
        result = build_summary(generations, judgements, gold, preflights, out_dir)
        write_json(result_path, result)
        manifest.update({
            "status": result["status"],
            "generation_count": len(generations),
            "generation_attempt_count": len(read_jsonl(generation_path)),
            "invalid_generation_attempts": [
                {
                    "key": record.get("key"),
                    "reasons": record.get("generation_invalid_reasons") or [],
                }
                for record in read_jsonl(generation_path)
                if not generation_is_valid(record, stage2_model)
            ],
            "bounded_attempt_cap": MAX_GENERATION_ATTEMPTS,
            "judged_answer_count": len(judgements),
            "finished_at": utc_now(),
            "artifacts": {
                "generations": generation_path.name,
                "judgements": judgement_path.name,
                "preflights": "preflights.json",
                "results": result_path.name,
            },
        })
        write_json(manifest_path, manifest)
        print("\n=== Screen summary ===", flush=True)
        print("question   arm    n   mean chars   criteria pass/known   all-criteria answers", flush=True)
        for qid in IDS:
            for arm in ("OFF", "ON"):
                stats = result["paired"]["by_question"][qid]["arms"][arm]
                print(
                    f"{qid:<10} {arm:<5} {stats['n_generations']:>1} "
                    f"{stats['mean_answer_chars']:>11.1f}   "
                    f"{stats['criterion_passes']}/{stats['criterion_passes'] + stats['criterion_failures']} "
                    f"({stats['criterion_retention_rate_known']})   "
                    f"{stats['all_criteria_passed_generations']}/"
                    f"{stats['full_three_repeat_judgements']}",
                    flush=True,
                )
        print(
            "Overall mean length: OFF="
            f"{result['paired']['overall_mean_answer_chars']['OFF']} chars; ON="
            f"{result['paired']['overall_mean_answer_chars']['ON']} chars; "
            f"delta={result['paired']['mean_paired_on_minus_off_chars']} chars "
            f"({result['paired']['overall_mean_answer_length_change_percent']}%).",
            flush=True,
        )
        print(
            "Criterion changes ON vs OFF (paired generation/criterion observations): "
            f"{result['paired']['criterion_changes_across_paired_samples']}",
            flush=True,
        )
        print(
            f"Bedrock judge calls including retries: "
            f"{result['judge_call_health']['actual_bedrock_calls_including_retries']}; "
            f"provider errors: {result['judge_call_health']['calls_with_provider_error']}; "
            f"tokens in/out: {result['judge_call_health']['input_tokens_reported']}/"
            f"{result['judge_call_health']['output_tokens_reported']}.",
            flush=True,
        )
        print(f"Artifacts: {out_dir}", flush=True)
        return 0 if result["status"] == "complete" else 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
