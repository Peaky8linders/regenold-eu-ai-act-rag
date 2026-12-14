"""Bounded paid R448 paired evaluation across list and scenario questions.

Protocol: six list-style and six multi-branch scenario questions from the
tracked reconstructed-gold R388 corpus; three independent generations per arm
and question; clear the route engine cache before every generation; require the
configured Stage-2 primary and verify the R448 prompt marker; score every gold
criterion with three grouped Bedrock Qwen judge repetitions per captured answer.

Run from this worktree with the workspace Python:
    ../.venv/Scripts/python.exe docs/measurements/r448/paid_paired_stratified_list_scenario.py

The workspace .env is loaded explicitly from the parent checkout. Credentials
are never written to artifacts. Attempts, including invalid/degraded responses,
are append-only in generations.jsonl; invalid attempts are never scored. Use
--phase resume-generate to retry missing paired draws, or --phase judge to
resume an interrupted scoring pass. No production defaults are changed.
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
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO))
GOLD_PATH = REPO / "docs" / "measurements" / "r388" / "official_gold_n110.jsonl"
DEFAULT_OUT = HERE / "paid-stratified-list-scenario-20260928"

# The strata and membership are declared before generation, not inferred from
# measured answers. These are new draws; the earlier rg_037/rg_085 screen is not
# reused as evidence here.
COHORT: dict[str, dict[str, str]] = {
    "list": {
        "rg_014": "Enumerates the high-risk education and vocational-training uses.",
        "rg_046": "Requests all required instructions-for-use information categories.",
        "rg_052": "Requests minimum quality-management-system elements.",
        "rg_055": "Requests the permitted objectives/exceptions to a prohibition.",
        "rg_063": "Requests the categories of actors within the Act's scope.",
        "rg_097": "Requests the full set of Annex III areas and a classification distinction.",
    },
    "scenario": {
        "rg_088": "Applies intended-use and logging rules to a deployer fact pattern.",
        "rg_102": "Applies the FRIA trigger to a private public-service contractor scenario.",
        "rg_103": "Applies synthetic-content transparency rules to a classroom scenario.",
        "rg_106": "Tests a concrete supermarket system against the law-enforcement risk category.",
        "rg_107": "Applies education, derogation, and profiling rules to a personalised recommendation.",
        "rg_108": "Applies product conformity-assessment and database rules to an industrial robot.",
    },
}
IDS = tuple(qid for stratum in COHORT.values() for qid in stratum)
STRATUM_BY_ID = {qid: stratum for stratum, members in COHORT.items() for qid in members}
SAMPLES = 3
EXPECTED_GENERATIONS = len(IDS) * 2 * SAMPLES
MAX_GENERATION_ATTEMPTS = 144  # 72 planned draws plus at most 72 retries across the whole checkpoint.
CONCISE_ENV = "REGENOLD_CONCISE_CONTRACT"
CONCISE_MARKER = "LENGTH LIMIT (a ceiling for this reply, not a target):"
JUDGE_MODEL = "qwen.qwen3-235b-a22b-2507-v1:0"
JUDGE_REPEATS = 3
LABEL = "r448-paid-paired-stratified-list-scenario-20260928"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def append_jsonl(path: Path, data: Any) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(data, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def corpus_sha256() -> str:
    return hashlib.sha256(GOLD_PATH.read_bytes()).hexdigest()


def load_gold() -> dict[str, dict[str, Any]]:
    selected = set(IDS)
    rows: dict[str, dict[str, Any]] = {}
    for line in GOLD_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        qid = row.get("id")
        if qid in selected:
            if qid in rows:
                raise RuntimeError(f"duplicate tracked-gold row: {qid}")
            if not row.get("question") or not row.get("criteria"):
                raise RuntimeError(f"tracked-gold row {qid} lacks a question or criteria")
            if row.get("criteria_unstable") is True:
                raise RuntimeError(f"selected tracked-gold rubric is marked unstable: {qid}")
            rows[qid] = row
    missing = sorted(selected - set(rows))
    if missing:
        raise RuntimeError(f"tracked gold is missing selected rows: {missing}")
    return rows


def load_runtime_env() -> Path:
    env_path = REPO.parent / ".env"
    if not env_path.is_file():
        raise RuntimeError(f"required workspace .env not found at {env_path}")
    from dotenv import load_dotenv

    load_dotenv(env_path, override=False)
    os.environ["REGENOLD_SKIP_DOTENV"] = "1"
    os.environ["REGENOLD_SKIP_STARTUP_LOG"] = "1"
    os.environ["R388_JUDGE_GROUPED"] = "1"
    os.environ["R388_JUDGE_TEMPERATURE"] = "0.1"
    return env_path


def error_category(error: Any) -> str | None:
    if not error:
        return None
    low = str(error).lower()
    if any(token in low for token in ("network_error", "timed out", "connection", "timeout")):
        return "network_error"
    if any(token in low for token in ("throttl", "rate limit", "too many requests")):
        return "throttled"
    if any(token in low for token in ("api_status_", "accessdenied", "validationexception")):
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
        raise RuntimeError("Stage-2 primary preflight failed; no benchmark generations were sent")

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
        raise RuntimeError("Bedrock judge preflight failed; no benchmark generations were sent")
    return {"stage2_primary": wrapper_probe, "judge": judge_probe}


def expected_generation_keys() -> set[str]:
    return {
        f"{qid}#{arm}#s{sample}"
        for qid in IDS
        for arm in ("OFF", "ON")
        for sample in range(SAMPLES)
    }


def unique_valid_generations(
    attempts: list[dict[str, Any]], stage2_model: str
) -> list[dict[str, Any]]:
    """Collapse append-only retry/resume history to one valid draw per key."""
    latest: dict[str, dict[str, Any]] = {}
    for record in attempts:
        key = str(record.get("key") or "")
        if key and generation_is_valid(record, stage2_model):
            latest[key] = record
    return [
        latest[key]
        for key in sorted(expected_generation_keys())
        if key in latest
    ]


def do_generations(
    *,
    gold: dict[str, dict[str, Any]],
    out_dir: Path,
    stage2_model: str,
    existing_attempts: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    from pydantic import SecretStr
    from fastapi.testclient import TestClient
    from app.config import settings
    from app.main import app
    from app.rate_limit import limiter
    from app.routes.regenold import _ENGINE_CACHE
    from app.llm import stage2_policy
    from app.llm.openai_wrapper_provider import get_openai_wrapper_provider

    local_key = "regenold-r448-stratified-screen"
    settings.regenold.api_key = SecretStr(local_key)
    client = TestClient(app)
    wrapper = get_openai_wrapper_provider()
    original_complete = wrapper.complete
    active: dict[str, Any] | None = None
    active_lock = threading.Lock()
    generation_path = out_dir / "generations.jsonl"
    invalid: list[str] = []
    # Last valid attempt wins: a timed-out resume invocation may have continued
    # in the background after the client returned, then a safe resume was started.
    # Every duplicate attempt is kept in generations.jsonl, but each paired draw
    # appears only once in the scoring set.
    accepted: dict[str, dict[str, Any]] = {}
    for record in existing_attempts:
        if record.get("key") and generation_is_valid(record, stage2_model):
            accepted[str(record["key"])] = record

    attempts_this_run = 0
    historical_attempt_count = len(existing_attempts)
    cap_reached = False

    def tracked_complete(request: Any) -> Any:
        nonlocal active
        request_model = str(getattr(request, "model", "") or "")
        if request_model.strip().lower() != stage2_model.strip().lower():
            return original_complete(request)
        user = str(getattr(request, "user", "") or "")
        event: dict[str, Any] = {
            "requested_model": request_model,
            "user_chars": len(user),
            "user_sha256": sha256_text(user),
            "contains_r448_length_limit": CONCISE_MARKER in user,
        }
        started = time.perf_counter()
        try:
            result = original_complete(request)
        except Exception as exc:  # noqa: BLE001 — record a failed primary call before propagating
            event.update({
                "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
                "error_category": error_category(type(exc).__name__) or "provider_error",
                "exception_type": type(exc).__name__,
                "has_text": False,
            })
            with active_lock:
                if active is not None:
                    active["stage2_primary_calls"].append(event)
            raise
        event.update({
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
            "reported_elapsed_ms": int(getattr(result, "elapsed_ms", 0) or 0),
            "response_model": str(getattr(result, "model", "") or ""),
            "error_category": error_category(getattr(result, "error", None)),
            "finish_reason": getattr(result, "finish_reason", None),
            "prompt_tokens": int(getattr(result, "prompt_tokens", 0) or 0),
            "completion_tokens": int(getattr(result, "completion_tokens", 0) or 0),
            "has_text": bool((getattr(result, "text", "") or "").strip()),
        })
        with active_lock:
            if active is not None:
                active["stage2_primary_calls"].append(event)
        return result

    wrapper.complete = tracked_complete
    try:
        with client:
            for sample in range(SAMPLES):
                for question_index, qid in enumerate(IDS):
                    # Interleave paired arm order, balanced across questions/draws.
                    arms = ("OFF", "ON") if (sample + question_index) % 2 == 0 else ("ON", "OFF")
                    for arm in arms:
                        key = f"{qid}#{arm}#s{sample}"
                        if key in accepted:
                            continue
                        if historical_attempt_count + attempts_this_run >= MAX_GENERATION_ATTEMPTS:
                            invalid.append(
                                f"{key}: hard generation-attempt cap "
                                f"({MAX_GENERATION_ATTEMPTS}) reached"
                            )
                            cap_reached = True
                            break

                        os.environ[CONCISE_ENV] = "0" if arm == "OFF" else "1"
                        flag_value = os.environ.get(CONCISE_ENV, "").strip().lower()
                        flag_is_on = flag_value not in {"0", "false", "no", "off"}
                        if flag_is_on != (arm == "ON"):
                            raise RuntimeError(f"could not set the R448 flag for arm {arm}")
                        _ENGINE_CACHE.clear()
                        stage2_policy.reset_transport_stats()
                        with active_lock:
                            active = {"stage2_primary_calls": [], "arm": arm, "id": qid, "sample": sample}
                        try:
                            limiter.reset()
                        except Exception:  # noqa: BLE001 — local rate limiter is best-effort
                            pass

                        attempts_this_run += 1
                        started = time.perf_counter()
                        response = None
                        response_exception: str | None = None
                        try:
                            response = client.post(
                                "/api/v1/regenold/eu-ai-act/ask?include_reasoning=true",
                                json=[{"role": "user", "content": gold[qid]["question"]}],
                                headers={"X-Regenold-Api-Key": local_key},
                                timeout=180.0,
                            )
                        except Exception as exc:  # noqa: BLE001 — persist transport/route exceptions too
                            response_exception = type(exc).__name__
                        wall_ms = round((time.perf_counter() - started) * 1000.0, 1)
                        with active_lock:
                            provider_calls = list(active["stage2_primary_calls"] if active else [])
                            active = None

                        body: dict[str, Any] = {}
                        if response is not None and response.status_code == 200:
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
                        status = response.status_code if response is not None else None
                        record: dict[str, Any] = {
                            "key": key,
                            "id": qid,
                            "stratum": STRATUM_BY_ID[qid],
                            "sample": sample,
                            "arm": arm,
                            "concise_contract_enabled": arm == "ON",
                            "question": gold[qid]["question"],
                            "criteria_count": len(gold[qid]["criteria"]),
                            "question_sha256": sha256_text(gold[qid]["question"]),
                            "answer": answer,
                            "answer_chars": len(answer),
                            "answer_words": len(answer.split()),
                            "answer_sha256": sha256_text(answer),
                            "references": list(body.get("references") or []),
                            "latency_ms": wall_ms,
                            "http_status": status,
                            "route_warning": body.get("warning"),
                            "response_exception_type": response_exception,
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
                        problems: list[str] = []
                        if status != 200:
                            problems.append(f"HTTP {status}" if status is not None else "request raised")
                        if not answer:
                            problems.append("empty answer")
                        if body.get("warning"):
                            problems.append("route reported degraded fallback")
                        if provenance.get("stage2_polish") is not True:
                            problems.append("Stage-2 polish did not land")
                        if provenance.get("stage2_served_by") != "primary":
                            problems.append("answer was not served by the Stage-2 primary")
                        if provenance.get("stage2_model") != stage2_model:
                            problems.append("trace model does not match configured Stage-2 model")
                        if not any(
                            call.get("contains_r448_length_limit") == expected_marker
                            and call.get("error_category") is None
                            and call.get("has_text")
                            for call in provider_calls
                        ):
                            problems.append("no successful primary call with the expected prompt marker")
                        if not marked_main_calls:
                            problems.append("could not verify the arm's Stage-2 prompt marker")
                        if int(transport.get("primary_ok", 0) or 0) < 1:
                            problems.append("transport counters show no primary success")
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
                            print(f"  INVALID {key}: {'; '.join(problems)}; retained, not scored", flush=True)
                        else:
                            accepted[key] = record
                            print(
                                f"  {key}: {record['answer_chars']} chars, {wall_ms / 1000:.1f}s, "
                                f"primary Stage-2, marker={'ON' if expected_marker else 'OFF'}",
                                flush=True,
                            )
                    if cap_reached:
                        break
                if cap_reached:
                    break
    finally:
        wrapper.complete = original_complete
        try:
            client.close()
        except Exception:  # noqa: BLE001
            pass

    missing_keys = sorted(expected_generation_keys() - set(accepted))
    attempts_by_key: dict[str, list[dict[str, Any]]] = {}
    for attempt in read_jsonl(generation_path):
        attempts_by_key.setdefault(str(attempt.get("key") or ""), []).append(attempt)
    for key in missing_keys:
        if any(key in item for item in invalid):
            continue
        attempts = attempts_by_key.get(key, [])
        last = attempts[-1] if attempts else {}
        reasons = last.get("generation_invalid_reasons") or ["no attempt recorded"]
        invalid.append(f"{key}: {len(attempts)} attempt(s); last result: {'; '.join(reasons)}")
    return list(accepted.values()), invalid


def do_judging(
    generations: list[dict[str, Any]],
    *,
    gold: dict[str, dict[str, Any]],
    out_dir: Path,
    existing_judgements: list[dict[str, Any]],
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
        try:
            result = original_complete(request)
        except Exception as exc:  # noqa: BLE001 — count raised provider attempts as well
            event = {
                "model": str(getattr(request, "model", "") or ""),
                "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
                "error_category": error_category(type(exc).__name__) or "provider_error",
                "exception_type": type(exc).__name__,
                "has_text": False,
                "input_tokens": 0,
                "output_tokens": 0,
            }
            with calls_lock:
                provider_calls.append(event)
            raise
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
    judged_by_key = {
        str(item["generation_key"]): item
        for item in existing_judgements
        if item.get("generation_key")
    }
    try:
        for index, generation in enumerate(generations, 1):
            key = generation["key"]
            if key in judged_by_key:
                continue
            qid = generation["id"]
            gold_row = gold[qid]
            row_for_judge = {
                "id": key,
                "question": gold_row["question"],
                "answer": generation["answer"],
                "criteria": list(gold_row["criteria"]),
                "expected_refs": list(gold_row["expected_refs"]),
            }
            before_calls = len(provider_calls)
            try:
                verdict = judge.judge_row(row_for_judge, repeats=JUDGE_REPEATS)
            except Exception as exc:  # noqa: BLE001 — no live run is UNKNOWN, never FAIL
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
            live_criterion_runs = int(verdict.get("_judge_runs", 0) or 0)
            majority = (
                list(verdict.get("criteria") or []) if live_criterion_runs > 0 else None
            )
            raw_runs = list(verdict.get("_corr_runs") or [])
            criterion_votes: list[list[bool] | None] = []
            for repeat in range(JUDGE_REPEATS):
                run = raw_runs[repeat] if repeat < len(raw_runs) else None
                criterion_votes.append(
                    list(run) if isinstance(run, list) and len(run) == len(gold_row["criteria"])
                    else None
                )
            tone_votes = list(verdict.get("_tone_runs_raw") or [])
            while len(tone_votes) < JUDGE_REPEATS:
                tone_votes.append(None)
            tone_runs = int(verdict.get("_tone_runs", 0) or 0)
            tone_majority = bool(verdict.get("tone_ok")) if tone_runs > 0 else None
            record = {
                "generation_key": key,
                "id": qid,
                "stratum": STRATUM_BY_ID[qid],
                "sample": generation["sample"],
                "arm": generation["arm"],
                "answer_chars": generation["answer_chars"],
                "criteria_text": list(gold_row["criteria"]),
                "criteria_majority": majority,
                "criteria_votes_by_repeat": criterion_votes,
                "tone_majority": tone_majority,
                "tone_votes_by_repeat": tone_votes[:JUDGE_REPEATS],
                "criterion_remarks": list(verdict.get("criterion_remarks") or []),
                "tone_remark": str(verdict.get("tone_remark") or ""),
                "judge_runs": live_criterion_runs,
                "tone_runs": tone_runs,
                "judge_errors": int(verdict.get("_judge_errors", 0) or 0),
                "criteria_rate_min": verdict.get("_criteria_rate_min"),
                "criteria_rate_max": verdict.get("_criteria_rate_max"),
                "judge_exception_type": verdict.get("_judge_exception"),
                "judge_identity": judge.judge_identity(),
                "provider_calls": calls_for_row,
                "captured_at": utc_now(),
            }
            append_jsonl(judge_path, record)
            judged_by_key[key] = record
            passed = sum(value is True for value in (majority or []))
            print(
                f"  judge {index:02d}/{len(generations)} {key}: "
                f"criteria {passed if majority is not None else 'unknown'}/"
                f"{len(gold_row['criteria'])}, live={live_criterion_runs}/{JUDGE_REPEATS}, "
                f"tone={tone_runs}/{JUDGE_REPEATS}, calls={len(calls_for_row)}",
                flush=True,
            )
    finally:
        bedrock.complete = original_complete
    return [judged_by_key[generation["key"]] for generation in generations if generation["key"] in judged_by_key]


def _mean(values: list[float]) -> float | None:
    return round(statistics.mean(values), 2) if values else None


def _blank_changes() -> dict[str, int]:
    return {
        "on_gained": 0,
        "on_lost": 0,
        "unchanged_pass": 0,
        "unchanged_fail": 0,
        "unknown": 0,
        "complete_three_repeat_observations": 0,
        "complete_three_repeat_on_gained": 0,
        "complete_three_repeat_on_lost": 0,
        "complete_three_repeat_unchanged_pass": 0,
        "complete_three_repeat_unchanged_fail": 0,
        "complete_three_repeat_unknown": 0,
    }


def _add_pair_changes(
    target: dict[str, int],
    off_judgement: dict[str, Any] | None,
    on_judgement: dict[str, Any] | None,
    criterion_count: int,
) -> None:
    off_vector = off_judgement.get("criteria_majority") if off_judgement else None
    on_vector = on_judgement.get("criteria_majority") if on_judgement else None
    full_repeats = bool(
        off_judgement and on_judgement
        and off_judgement.get("judge_runs") == JUDGE_REPEATS
        and on_judgement.get("judge_runs") == JUDGE_REPEATS
    )
    for index in range(criterion_count):
        old = off_vector[index] if isinstance(off_vector, list) and index < len(off_vector) else None
        new = on_vector[index] if isinstance(on_vector, list) and index < len(on_vector) else None
        if old is None or new is None:
            category = "unknown"
        elif old is False and new is True:
            category = "on_gained"
        elif old is True and new is False:
            category = "on_lost"
        elif old is True and new is True:
            category = "unchanged_pass"
        else:
            category = "unchanged_fail"
        target[category] += 1
        if full_repeats:
            target["complete_three_repeat_observations"] += 1
            target[f"complete_three_repeat_{category}"] += 1


def _arm_metrics(
    qid: str,
    arm: str,
    rows: list[dict[str, Any]],
    judgements_by_key: dict[str, dict[str, Any]],
    criteria: list[str],
) -> dict[str, Any]:
    ordered = sorted((row for row in rows if row["arm"] == arm), key=lambda row: row["sample"])
    lengths = [int(row["answer_chars"]) for row in ordered]
    criterion_stats: list[dict[str, Any]] = []
    for criterion_index, criterion in enumerate(criteria):
        passed = failed = unknown = 0
        for generation in ordered:
            judgment = judgements_by_key.get(generation["key"])
            vector = judgment.get("criteria_majority") if judgment else None
            value = vector[criterion_index] if isinstance(vector, list) and criterion_index < len(vector) else None
            if value is True:
                passed += 1
            elif value is False:
                failed += 1
            else:
                unknown += 1
        known = passed + failed
        criterion_stats.append({
            "criterion_index": criterion_index,
            "criterion": criterion,
            "passed": passed,
            "failed": failed,
            "unknown": unknown,
            "pass_rate_known": round(passed / known, 4) if known else None,
        })
    full_judgements = [
        judgements_by_key[row["key"]]
        for row in ordered
        if row["key"] in judgements_by_key
        and judgements_by_key[row["key"]].get("judge_runs") == JUDGE_REPEATS
        and isinstance(judgements_by_key[row["key"]].get("criteria_majority"), list)
    ]
    all_criteria_passed = sum(
        len(item["criteria_majority"]) == len(criteria) and all(item["criteria_majority"])
        for item in full_judgements
    )
    passes = sum(item["passed"] for item in criterion_stats)
    failures = sum(item["failed"] for item in criterion_stats)
    unknowns = sum(item["unknown"] for item in criterion_stats)
    return {
        "n_generations": len(ordered),
        "answer_chars": lengths,
        "mean_answer_chars": _mean(lengths),
        "median_answer_chars": round(statistics.median(lengths), 2) if lengths else None,
        "criterion_passes": passes,
        "criterion_failures": failures,
        "criterion_unknowns": unknowns,
        "criterion_retention_rate_known": round(passes / (passes + failures), 4) if passes + failures else None,
        "all_criteria_passed_generations": all_criteria_passed,
        "full_three_repeat_judgements": len(full_judgements),
        "criterion_by_criterion": criterion_stats,
    }


def build_summary(
    generations: list[dict[str, Any]],
    judgements: list[dict[str, Any]],
    gold: dict[str, dict[str, Any]],
    preflights: dict[str, Any],
    out_dir: Path,
) -> dict[str, Any]:
    judge_by_key = {row["generation_key"]: row for row in judgements}
    generations_by_id = {qid: [row for row in generations if row["id"] == qid] for qid in IDS}
    by_id: dict[str, Any] = {}
    overall_changes = _blank_changes()

    for qid in IDS:
        q_generations = generations_by_id[qid]
        per_arm = {
            arm: _arm_metrics(qid, arm, q_generations, judge_by_key, gold[qid]["criteria"])
            for arm in ("OFF", "ON")
        }
        off_by_sample = {row["sample"]: row for row in q_generations if row["arm"] == "OFF"}
        on_by_sample = {row["sample"]: row for row in q_generations if row["arm"] == "ON"}
        char_deltas = []
        question_changes = _blank_changes()
        for sample in range(SAMPLES):
            off = off_by_sample.get(sample)
            on = on_by_sample.get(sample)
            if not off or not on:
                continue
            delta = int(on["answer_chars"]) - int(off["answer_chars"])
            char_deltas.append({
                "sample": sample,
                "off_chars": int(off["answer_chars"]),
                "on_chars": int(on["answer_chars"]),
                "on_minus_off_chars": delta,
                "on_vs_off_percent": round(100.0 * delta / max(1, int(off["answer_chars"])), 2),
            })
            off_j, on_j = judge_by_key.get(off["key"]), judge_by_key.get(on["key"])
            _add_pair_changes(question_changes, off_j, on_j, len(gold[qid]["criteria"]))
            _add_pair_changes(overall_changes, off_j, on_j, len(gold[qid]["criteria"]))
        off_mean, on_mean = per_arm["OFF"]["mean_answer_chars"], per_arm["ON"]["mean_answer_chars"]
        by_id[qid] = {
            "stratum": STRATUM_BY_ID[qid],
            "selection_rationale": COHORT[STRATUM_BY_ID[qid]][qid],
            "criteria_count": len(gold[qid]["criteria"]),
            "criteria_text": list(gold[qid]["criteria"]),
            "arms": per_arm,
            "paired_answer_length_deltas": char_deltas,
            "mean_paired_on_minus_off_chars": _mean([item["on_minus_off_chars"] for item in char_deltas]),
            "mean_answer_length_change_percent": (
                round(100.0 * (on_mean - off_mean) / max(1, off_mean), 2)
                if off_mean is not None and on_mean is not None else None
            ),
            "paired_criterion_changes": question_changes,
        }

    by_stratum: dict[str, Any] = {}
    for stratum, members in COHORT.items():
        member_ids = list(members)
        group_generations = [row for row in generations if row["id"] in member_ids]
        group_criteria = sum(len(gold[qid]["criteria"]) for qid in member_ids)
        group_changes = _blank_changes()
        for qid in member_ids:
            stats = by_id[qid]["paired_criterion_changes"]
            for name, value in stats.items():
                group_changes[name] += value
        arm_summaries: dict[str, Any] = {}
        for arm in ("OFF", "ON"):
            arm_rows = [row for row in group_generations if row["arm"] == arm]
            lengths = [int(row["answer_chars"]) for row in arm_rows]
            passes = failures = unknowns = full_three = full_pass = 0
            for generation in arm_rows:
                judgment = judge_by_key.get(generation["key"])
                vector = judgment.get("criteria_majority") if judgment else None
                if isinstance(vector, list):
                    passes += sum(value is True for value in vector)
                    failures += sum(value is False for value in vector)
                    if judgment.get("judge_runs") == JUDGE_REPEATS:
                        full_three += 1
                        if len(vector) == len(gold[generation["id"]]["criteria"]) and all(vector):
                            full_pass += 1
                else:
                    unknowns += len(gold[generation["id"]]["criteria"])
            arm_summaries[arm] = {
                "n_generations": len(arm_rows),
                "mean_answer_chars": _mean(lengths),
                "median_answer_chars": round(statistics.median(lengths), 2) if lengths else None,
                "criterion_passes": passes,
                "criterion_failures": failures,
                "criterion_unknowns": unknowns,
                "criterion_retention_rate_known": round(passes / (passes + failures), 4) if passes + failures else None,
                "all_criteria_passed_generations": full_pass,
                "full_three_repeat_judgements": full_three,
            }
        off_mean = arm_summaries["OFF"]["mean_answer_chars"]
        on_mean = arm_summaries["ON"]["mean_answer_chars"]
        by_stratum[stratum] = {
            "question_ids": member_ids,
            "n_questions": len(member_ids),
            "criteria_per_question": {qid: len(gold[qid]["criteria"]) for qid in member_ids},
            "total_criteria": group_criteria,
            "arms": arm_summaries,
            "mean_answer_length_change_percent": (
                round(100.0 * (on_mean - off_mean) / max(1, off_mean), 2)
                if off_mean is not None and on_mean is not None else None
            ),
            "paired_criterion_changes": group_changes,
        }

    all_arm: dict[str, Any] = {}
    for arm in ("OFF", "ON"):
        rows = [row for row in generations if row["arm"] == arm]
        lengths = [int(row["answer_chars"]) for row in rows]
        passes = failures = unknowns = full_three = all_pass = 0
        for generation in rows:
            judgment = judge_by_key.get(generation["key"])
            vector = judgment.get("criteria_majority") if judgment else None
            criterion_count = len(gold[generation["id"]]["criteria"])
            if isinstance(vector, list):
                passes += sum(value is True for value in vector)
                failures += sum(value is False for value in vector)
                if judgment.get("judge_runs") == JUDGE_REPEATS:
                    full_three += 1
                    if len(vector) == criterion_count and all(vector):
                        all_pass += 1
            else:
                unknowns += criterion_count
        all_arm[arm] = {
            "n_generations": len(rows),
            "mean_answer_chars": _mean(lengths),
            "median_answer_chars": round(statistics.median(lengths), 2) if lengths else None,
            "answer_chars": lengths,
            "criterion_passes": passes,
            "criterion_failures": failures,
            "criterion_unknowns": unknowns,
            "criterion_retention_rate_known": round(passes / (passes + failures), 4) if passes + failures else None,
            "full_three_repeat_judgements": full_three,
            "all_criteria_passed_generations": all_pass,
        }
    off_mean, on_mean = all_arm["OFF"]["mean_answer_chars"], all_arm["ON"]["mean_answer_chars"]

    attempt_rows = read_jsonl(out_dir / "generations.jsonl")
    invalid_attempts = [row for row in attempt_rows if not generation_is_valid(row, preflights["stage2_primary"]["configured_model"])]
    duplicate_attempts = [
        key for key, count in Counter(str(row.get("key") or "") for row in attempt_rows).items()
        if key and count > 1
    ]
    provider_events = [event for row in judgements for event in row.get("provider_calls", [])]
    retrieval_paths = Counter(str(row.get("provenance", {}).get("retrieval_path") or "unknown") for row in generations)
    per_key_attempts = Counter(str(row.get("key") or "") for row in attempt_rows)
    criterion_opportunities = sum(len(gold[qid]["criteria"]) for qid in IDS) * SAMPLES
    return {
        "status": "complete" if len(generations) == EXPECTED_GENERATIONS and len(judgements) == EXPECTED_GENERATIONS else "incomplete",
        "protocol": {
            "label": LABEL,
            "strata": {name: list(members) for name, members in COHORT.items()},
            "questions_per_stratum": {name: len(members) for name, members in COHORT.items()},
            "generation_samples_per_arm_per_question": SAMPLES,
            "generation_count_expected": EXPECTED_GENERATIONS,
            "judgements_per_answer": JUDGE_REPEATS,
            "grouped_judge": True,
            "judge_model": JUDGE_MODEL,
            "judge_temperature": 0.1,
            "stage2_model": preflights["stage2_primary"]["configured_model"],
            "generation_transport": "local FastAPI TestClient with live Stage-2 primary",
            "gold_source": str(GOLD_PATH.relative_to(REPO)).replace("\\", "/"),
            "gold_sha256": corpus_sha256(),
            "gold_notice": "Tracked reconstructed gold; not the original evaluator's annotations.",
            "selection_notice": "Cohort membership and list/scenario strata were fixed before generation.",
            "cache_policy": "Clear route engine cache before every generation; require zero cache hits and successful primary Stage-2 provenance.",
        },
        "generation_health": {
            "planned_valid_generation_count": EXPECTED_GENERATIONS,
            "valid_generation_count": len(generations),
            "judged_answer_count": len(judgements),
            "generation_attempt_count": len(attempt_rows),
            "invalid_attempt_count": len(invalid_attempts),
            "duplicate_attempt_key_count": len(duplicate_attempts),
            "duplicate_attempt_keys": duplicate_attempts,
            "attempts_by_generation_key": dict(sorted(per_key_attempts.items())),
            "retrieval_path_counts_valid_generations": dict(retrieval_paths),
            "invalid_attempts": [
                {
                    "key": row.get("key"),
                    "http_status": row.get("http_status"),
                    "response_exception_type": row.get("response_exception_type"),
                    "reasons": row.get("generation_invalid_reasons") or [],
                }
                for row in invalid_attempts
            ],
        },
        "preflights": preflights,
        "paired": {
            "by_question": by_id,
            "by_stratum": by_stratum,
            "overall_mean_answer_chars": {"OFF": all_arm["OFF"]["mean_answer_chars"], "ON": all_arm["ON"]["mean_answer_chars"]},
            "overall_mean_answer_length_change_percent": (
                round(100.0 * (on_mean - off_mean) / max(1, off_mean), 2)
                if off_mean is not None and on_mean is not None else None
            ),
            "mean_paired_on_minus_off_chars": _mean([
                item["mean_paired_on_minus_off_chars"]
                for item in by_id.values()
                if item["mean_paired_on_minus_off_chars"] is not None
            ]),
            "criterion_observations_per_arm_expected": criterion_opportunities,
            "criterion_changes_across_paired_samples": overall_changes,
        },
        "arms_overall": all_arm,
        "judge_call_health": {
            "actual_bedrock_calls_including_retries": len(provider_events),
            "calls_with_provider_error": sum(bool(event.get("error_category")) for event in provider_events),
            "input_tokens_reported": sum(int(event.get("input_tokens", 0) or 0) for event in provider_events),
            "output_tokens_reported": sum(int(event.get("output_tokens", 0) or 0) for event in provider_events),
            "all_answers_have_three_live_criterion_runs": len(judgements) == EXPECTED_GENERATIONS and all(row.get("judge_runs") == JUDGE_REPEATS for row in judgements),
            "all_answers_have_three_live_tone_runs": len(judgements) == EXPECTED_GENERATIONS and all(row.get("tone_runs") == JUDGE_REPEATS for row in judgements),
            "all_answers_have_three_complete_criterion_vote_vectors": len(judgements) == EXPECTED_GENERATIONS and all(
                len(row.get("criteria_votes_by_repeat") or []) == JUDGE_REPEATS
                and all(isinstance(vote, list) for vote in row["criteria_votes_by_repeat"])
                for row in judgements
            ),
        },
        "interpretation_limits": [
            "Small, deliberately stratified sample; results describe this cohort and are not a population estimate.",
            "The tracked R388 gold is reconstructed, not the original evaluator's annotation set.",
            "Unknown judge outcomes are kept distinct from criterion failures.",
        ],
        "finished_at": utc_now(),
    }


def write_audit_export(out_dir: Path) -> tuple[Path, int]:
    """Export each selected answer beside all raw criterion/tone votes.

    The source JSONL intentionally retains every generation attempt. This
    compact, one-row-per-selected-draw artifact makes it straightforward to
    audit the exact 72 answers used in the published scorecard.
    """
    manifest_path = out_dir / "manifest.json"
    result_path = out_dir / "results.json"
    if not manifest_path.is_file() or not result_path.is_file():
        raise RuntimeError("audit export requires completed manifest and result files")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    result = json.loads(result_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "complete" or result.get("status") != "complete":
        raise RuntimeError("audit export only runs for a completed evaluation")
    stage2_model = result.get("protocol", {}).get("stage2_model")
    generations = unique_valid_generations(
        read_jsonl(out_dir / "generations.jsonl"), str(stage2_model or "")
    )
    judgements = read_jsonl(out_dir / "judgements.jsonl")
    judgements_by_key = {str(row.get("generation_key") or ""): row for row in judgements}
    if len(generations) != EXPECTED_GENERATIONS:
        raise RuntimeError(
            f"audit export expected {EXPECTED_GENERATIONS} unique valid generations, "
            f"found {len(generations)}"
        )
    if len(judgements_by_key) != len(judgements) or set(judgements_by_key) != {
        row["key"] for row in generations
    }:
        raise RuntimeError("audit export requires exactly one judgement for every selected generation")
    for generation in generations:
        judgement = judgements_by_key[generation["key"]]
        if (
            judgement.get("judge_runs") != JUDGE_REPEATS
            or judgement.get("tone_runs") != JUDGE_REPEATS
            or len(judgement.get("criteria_votes_by_repeat") or []) != JUDGE_REPEATS
        ):
            raise RuntimeError(f"incomplete full per-criterion vote record: {generation['key']}")

    export_path = out_dir / "audit.jsonl"
    metadata = {
        "record_type": "run_manifest",
        "label": manifest.get("label"),
        "protocol": result.get("protocol"),
        "generation_health": result.get("generation_health"),
        "judge_call_health": result.get("judge_call_health"),
        "selected_record_count": len(generations),
        "record_layout": "Each subsequent row contains the full selected generation record and its full judgement record, including answer text, primary provenance, full criterion vote vectors/remarks, tone votes, and provider-call metadata.",
    }
    with export_path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(metadata, ensure_ascii=False) + "\n")
        for generation in generations:
            judgement = judgements_by_key[generation["key"]]
            stream.write(json.dumps({
                "record_type": "generation_and_judgement",
                "generation_key": generation["key"],
                "generation": generation,
                "judgement": judgement,
            }, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())

    artifacts = dict(manifest.get("artifacts") or {})
    artifacts["audit_export"] = export_path.name
    manifest.update({
        "status": "complete",
        "valid_generation_count": len(generations),
        "generation_attempt_count": result["generation_health"]["generation_attempt_count"],
        "judged_answer_count": len(judgements),
        "artifacts": artifacts,
    })
    for stale_field in ("interruption_reason", "interrupted_at", "missing_or_invalid_keys"):
        manifest.pop(stale_field, None)
    write_json(manifest_path, manifest)
    return export_path, len(generations)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("all", "generate", "resume-generate", "judge", "audit"), default="all")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    out_dir = args.out_dir if args.out_dir.is_absolute() else REPO / args.out_dir
    generation_path = out_dir / "generations.jsonl"
    judgement_path = out_dir / "judgements.jsonl"
    manifest_path = out_dir / "manifest.json"
    result_path = out_dir / "results.json"
    gold = load_gold()
    gold_hash = corpus_sha256()

    fresh_run = args.phase in {"all", "generate"}
    if fresh_run:
        if out_dir.exists() and any(out_dir.iterdir()):
            raise SystemExit(f"refusing to overwrite existing evaluation artifacts: {out_dir}")
        out_dir.mkdir(parents=True, exist_ok=True)
        manifest: dict[str, Any] = {
            "label": LABEL,
            "status": "starting",
            "started_at": utc_now(),
            "protocol": "R448 concise contract OFF/ON; 6 list and 6 scenario questions; 3 generations per arm/question; 3 grouped Bedrock criterion/tone votes per answer.",
            "source": {
                "gold_path": str(GOLD_PATH.relative_to(REPO)).replace("\\", "/"),
                "gold_sha256": gold_hash,
                "notice": "Tracked reconstructed gold, not original evaluator annotations.",
            },
            "cohort": {
                stratum: [{"id": qid, "rationale": rationale} for qid, rationale in members.items()]
                for stratum, members in COHORT.items()
            },
            "expected_generation_count": EXPECTED_GENERATIONS,
            "generation_attempt_cap": MAX_GENERATION_ATTEMPTS,
            "judgements_per_answer": JUDGE_REPEATS,
            "artifacts": {},
        }
    else:
        if args.phase == "audit":
            if not manifest_path.is_file() or not result_path.is_file():
                raise SystemExit(f"cannot export audit; completed manifest/results missing in {out_dir}")
        elif not manifest_path.is_file() or not generation_path.is_file():
            raise SystemExit(f"cannot resume: manifest/generation checkpoint missing in {out_dir}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("label") != LABEL:
            raise SystemExit(f"refusing to resume another evaluation's artifacts: {out_dir}")
        if manifest.get("source", {}).get("gold_sha256") != gold_hash:
            raise SystemExit("tracked gold changed since this evaluation began; refusing to resume")
        if result_path.exists() and args.phase != "audit":
            raise SystemExit(f"results already exist; refusing to overwrite them: {result_path}")
        if args.phase == "resume-generate" and judgement_path.exists():
            raise SystemExit("judgements already exist; generation cannot be resumed after scoring starts")
        if args.phase == "resume-generate" and manifest.get("status") not in {
            "interrupted", "generation_incomplete", "generating", "generation_complete_judging_pending"
        }:
            raise SystemExit(
                "generation resume requires an interrupted or incomplete generation checkpoint; "
                f"found status={manifest.get('status')!r}"
            )
        if args.phase == "judge" and manifest.get("status") not in {
            "interrupted", "generation_incomplete", "generating", "generation_complete_judging_pending", "judging"
        }:
            raise SystemExit(
                "judge phase requires a finished generation checkpoint; "
                f"found status={manifest.get('status')!r}"
            )
        if args.phase == "judge" and manifest.get("status") == "interrupted":
            raise SystemExit(
                "refusing to score an interrupted run after an earlier invocation "
                "was stopped while live requests may still be in flight"
            )
        if args.phase == "audit" and manifest.get("status") != "complete":
            raise SystemExit(
                "audit export requires a completed evaluation; "
                f"found status={manifest.get('status')!r}"
            )

    if args.phase == "audit":
        export_path, count = write_audit_export(out_dir)
        print(f"Exported {count} selected generation/judgement records to {export_path}", flush=True)
        return 0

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
    if not fresh_run and manifest.get("settings", {}).get("stage2_model") not in (None, stage2_model):
        raise SystemExit("configured Stage-2 model differs from the checkpoint; refusing to mix providers")
    manifest["settings"] = settings_snapshot
    manifest["generation_attempt_cap"] = MAX_GENERATION_ATTEMPTS
    write_json(manifest_path, manifest)

    if args.phase in {"all", "generate", "resume-generate"}:
        if args.phase != "resume-generate":
            print("Running Stage-2 primary and Bedrock judge preflights…", flush=True)
            try:
                preflights = run_preflights(stage2_model)
            except Exception as exc:  # noqa: BLE001 — fail closed before benchmark generations
                preflights = {"ok": False, "error_type": type(exc).__name__, "finished_at": utc_now()}
                write_json(out_dir / "preflights.json", preflights)
                manifest.update({"status": "preflight_failed", "preflights": preflights, "finished_at": utc_now()})
                write_json(manifest_path, manifest)
                print(f"Preflight failed ({type(exc).__name__}); no benchmark generations were sent.", flush=True)
                return 2
            write_json(out_dir / "preflights.json", preflights)
            manifest["preflights"] = preflights
        else:
            preflight_path = out_dir / "preflights.json"
            if not preflight_path.is_file():
                raise SystemExit(f"cannot resume generation; preflight record is missing: {preflight_path}")
            preflights = json.loads(preflight_path.read_text(encoding="utf-8"))
            if not preflights.get("stage2_primary", {}).get("ok") or not preflights.get("judge", {}).get("ok"):
                raise SystemExit("cannot resume generation; recorded provider preflight did not pass")
        print(
            f"Preflights passed; Stage-2={stage2_model}, judge={JUDGE_MODEL}. "
            f"Generating {EXPECTED_GENERATIONS} paired answers (attempt cap {MAX_GENERATION_ATTEMPTS})…",
            flush=True,
        )
        manifest["status"] = "generating"
        write_json(manifest_path, manifest)
        prior_attempts = read_jsonl(generation_path) if generation_path.exists() else []
        generations, invalid = do_generations(
            gold=gold,
            out_dir=out_dir,
            stage2_model=stage2_model,
            existing_attempts=prior_attempts,
        )
        if invalid or len(generations) != EXPECTED_GENERATIONS:
            attempts = read_jsonl(generation_path)
            manifest.update({
                "status": "generation_incomplete",
                "valid_generation_count": len(generations),
                "generation_attempt_count": len(attempts),
                "missing_or_invalid_keys": invalid,
                "finished_at": utc_now(),
                "artifacts": {"generations": generation_path.name, "preflights": "preflights.json"},
            })
            write_json(manifest_path, manifest)
            print(
                f"Generation incomplete: {len(generations)}/{EXPECTED_GENERATIONS} valid. "
                f"Attempts are preserved in {generation_path}; no degraded answers were scored.",
                flush=True,
            )
            return 3
        if args.phase in {"generate", "resume-generate"}:
            manifest.update({
                "status": "generation_complete_judging_pending",
                "valid_generation_count": len(generations),
                "generation_attempt_count": len(read_jsonl(generation_path)),
                "finished_at": utc_now(),
                "artifacts": {"generations": generation_path.name, "preflights": "preflights.json"},
            })
            write_json(manifest_path, manifest)
            print(f"Generation complete; run with --phase judge to score all criteria. Artifacts: {out_dir}", flush=True)
            return 0
    else:
        preflight_path = out_dir / "preflights.json"
        if not preflight_path.is_file():
            raise SystemExit(f"cannot judge: preflight record missing: {preflight_path}")
        preflights = json.loads(preflight_path.read_text(encoding="utf-8"))
        generations = unique_valid_generations(read_jsonl(generation_path), stage2_model)
        keys = [record.get("key") for record in generations]
        if len(generations) != EXPECTED_GENERATIONS or len(set(keys)) != EXPECTED_GENERATIONS:
            raise SystemExit(f"expected {EXPECTED_GENERATIONS} unique valid captured generations, found {len(generations)}")

    if args.phase in {"all", "judge"}:
        if args.phase == "judge":
            preflights = json.loads((out_dir / "preflights.json").read_text(encoding="utf-8"))
        existing_judgements = read_jsonl(judgement_path)
        judged_keys = [str(row.get("generation_key") or "") for row in existing_judgements]
        if len(set(judged_keys)) != len(judged_keys):
            raise SystemExit("duplicate generation keys in existing judgement checkpoint")
        unexpected_judged = sorted(set(judged_keys) - {row["key"] for row in generations})
        if unexpected_judged:
            raise SystemExit(
                "judgement checkpoint contains keys outside the selected valid draw set: "
                f"{unexpected_judged}"
            )
        print(
            f"Scoring {len(generations)} answers with 3 grouped repeats, "
            f"each covering every question criterion…",
            flush=True,
        )
        manifest["status"] = "judging"
        write_json(manifest_path, manifest)
        judgements = do_judging(
            generations,
            gold=gold,
            out_dir=out_dir,
            existing_judgements=existing_judgements,
        )
        result = build_summary(generations, judgements, gold, preflights, out_dir)
        write_json(result_path, result)
        manifest.update({
            "status": result["status"],
            "valid_generation_count": len(generations),
            "generation_attempt_count": len(read_jsonl(generation_path)),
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
        print("\n=== Stratified R448 summary ===", flush=True)
        print("stratum     arm   n   mean chars   criteria pass/known   full-criteria pass / 3-repeat judgments", flush=True)
        for stratum, stats_by_stratum in result["paired"]["by_stratum"].items():
            for arm in ("OFF", "ON"):
                stats = stats_by_stratum["arms"][arm]
                known = stats["criterion_passes"] + stats["criterion_failures"]
                print(
                    f"{stratum:<11} {arm:<4} {stats['n_generations']:>2} "
                    f"{stats['mean_answer_chars']:>11.1f}   "
                    f"{stats['criterion_passes']}/{known} "
                    f"({stats['criterion_retention_rate_known']})   "
                    f"{stats['all_criteria_passed_generations']}/"
                    f"{stats['full_three_repeat_judgements']}",
                    flush=True,
                )
        print(
            "Overall mean chars: OFF="
            f"{result['paired']['overall_mean_answer_chars']['OFF']}; ON="
            f"{result['paired']['overall_mean_answer_chars']['ON']}; "
            f"change={result['paired']['overall_mean_answer_length_change_percent']}%.",
            flush=True,
        )
        print(f"Paired criterion outcomes: {result['paired']['criterion_changes_across_paired_samples']}", flush=True)
        print(
            f"Judge calls={result['judge_call_health']['actual_bedrock_calls_including_retries']}; "
            f"provider errors={result['judge_call_health']['calls_with_provider_error']}; "
            f"all 3 criterion votes per answer={result['judge_call_health']['all_answers_have_three_live_criterion_runs']}; "
            f"unknown majority observations={sum(row['criterion_unknowns'] for row in result['arms_overall'].values())}.",
            flush=True,
        )
        print(f"Artifacts: {out_dir}", flush=True)
        return 0 if result["status"] == "complete" else 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
