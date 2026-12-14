"""Run the RELEASED benchmark runner unchanged, swapping only the judge transport.

    python run_released_runner.py --benchmark REPO --judge bedrock:MODEL_ID -- <runner args>
    python run_released_runner.py --benchmark REPO --judge deferred        -- <runner args>
    python run_released_runner.py --benchmark REPO --judge bedrock:MODEL_ID --rejudge DEFERRED.json -- <runner args>

Everything except the judge call is the released code: ``run_benchmark.main()`` parses the
runner args, builds the easy/hard histories and the pushback, times the method call, scores
references and conciseness, checkpoints, and records ``run_config``.

``--judge bedrock:MODEL_ID``  judge calls go through this repo's ``app.llm.bedrock_client``
    (``BedrockProvider.complete``: one model, no fallback chain). The runner's pydantic schema is
    enforced with a forced Converse tool; system prompt, user message and temperature are the
    runner's own. ``JUDGE_MODEL`` is set to ``bedrock/MODEL_ID`` so ``run_config`` records it.
``--judge deferred``  NO judge is called. Each judge request is recorded verbatim to
    ``<output>.judge_requests.jsonl`` and answered with an explicit placeholder
    (``passed=False``, consideration ``JUDGE DEFERRED``); ``run_config.judge_model`` reads
    ``deferred/none``. Never summarize such a file; judge it with ``--rejudge``.
``--rejudge FILE``  re-runs the runner's own ``evaluate_row`` on each saved row with a replay
    method that returns the saved final answer, so the judge sees exactly what the live run
    produced; the live latency is restored afterwards (the replay's own timing is discarded).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]


def _inline_refs(schema: dict) -> dict:
    defs = schema.get("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(dict(defs[node["$ref"].split("/")[-1]]))
            return {k: walk(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


def main() -> None:
    argv = sys.argv[1:]
    split = argv.index("--") if "--" in argv else len(argv)
    own, runner_args = argv[:split], argv[split + 1:]
    parser = argparse.ArgumentParser()
    parser.add_argument("--benchmark", required=True, type=Path)
    parser.add_argument("--judge", required=True, help="bedrock:MODEL_ID or deferred")
    parser.add_argument("--rejudge", type=Path, default=None)
    args = parser.parse_args(own)

    deferred = args.judge == "deferred"
    transport = "deferred" if deferred else args.judge.split(":", 1)[0]
    if transport not in ("deferred", "bedrock", "wrapper"):
        parser.error("--judge must be bedrock:MODEL_ID, wrapper:MODEL_ID or deferred")
    model_id = None if deferred else args.judge.split(":", 1)[1]
    os.environ["JUDGE_MODEL"] = "deferred/none" if deferred else f"{transport}/{model_id}"

    sys.path.insert(0, str(args.benchmark / "src"))
    sys.path.insert(1, str(HERE))
    import run_benchmark as rb  # noqa: PLC0415  (reads JUDGE_MODEL at import)

    output = Path(runner_args[runner_args.index("--output") + 1]) if "--output" in runner_args else None
    requests_log = output.with_suffix(output.suffix + ".judge_requests.jsonl") if output else None
    calls_log = output.with_suffix(output.suffix + ".judge_calls.jsonl") if output else None

    def record(path: Path | None, item: dict) -> None:
        if path:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")

    def placeholder(system: str, user: str, response_model):
        record(requests_log, {"schema": response_model.__name__, "system": system, "user": user})
        if response_model is rb.JudgeToneResponse:
            return rb.JudgeToneResponse(consideration="JUDGE DEFERRED", appropriateness_passed=False, clarity_passed=False)
        block = user.split("# Correctness criteria:\n", 1)[1]
        items = re.findall(r"^\d+\. (.*)$", block, flags=re.M)
        return rb.JudgeCorrectnessResponse(criteria=[
            rb.CriterionJudgeResult(criterion=text, consideration="JUDGE DEFERRED", passed=False) for text in items
        ])

    def bedrock(system: str, user: str, response_model, temperature: float):
        sys.path.insert(0, str(REPO))
        from app.llm.bedrock_client import BedrockRequest, get_bedrock_provider  # noqa: PLC0415

        name = response_model.__name__
        request = BedrockRequest(
            user=user, system=system, model=model_id, max_tokens=4096, temperature=temperature,
            timeout_seconds=180,
            tool_config={
                "tools": [{"toolSpec": {"name": name, "description": f"Return the {name} judgement.",
                                        "inputSchema": {"json": _inline_refs(response_model.model_json_schema())}}}],
                "toolChoice": {"tool": {"name": name}},
            },
        )
        last = None
        for attempt in range(1, 4):
            started = time.perf_counter()
            res = get_bedrock_provider().complete(request)
            record(calls_log, {"schema": name, "attempt": attempt, "model": res.model, "error": res.error,
                               "elapsed_s": round(time.perf_counter() - started, 2),
                               "input_tokens": res.input_tokens, "output_tokens": res.output_tokens})
            if res.error:
                last = res.error
                continue
            for block in res.tool_use:
                if block.get("name") == name:
                    return response_model.model_validate(block.get("input") or {})
            try:
                return response_model.model_validate_json(res.text)
            except Exception as exc:  # noqa: BLE001
                last = f"no tool_use block and unparsable text: {exc}"
        raise RuntimeError(f"bedrock judge failed after 3 attempts: {last}")

    def wrapper(system: str, user: str, response_model):
        """The local Claude Max wrapper (OpenAI-compatible). Measured 2026-11-23 for
        claude-sonnet-5-5: the system slot IS delivered, ``response_format`` is IGNORED
        (prose comes back) and ``temperature`` is not forwarded (Sonnet 5.5 rejects
        non-default sampling anyway). So: the runner's system prompt plus an explicit
        JSON-output instruction, the runner's user message unchanged, no temperature."""
        import urllib.request  # noqa: PLC0415

        schema = json.dumps(_inline_refs(response_model.model_json_schema()))
        system_sent = (f"{system}\n\nOUTPUT FORMAT: respond with ONLY one JSON object, no prose and no "
                       f"code fences, that validates against this JSON schema:\n{schema}")
        body = json.dumps({"model": model_id, "max_tokens": 4096, "messages": [
            {"role": "system", "content": system_sent}, {"role": "user", "content": user}]}).encode("utf-8")
        base = os.environ.get("REGENOLD_JUDGE_WRAPPER_BASE", "http://127.0.0.1:8000/v1").rstrip("/")
        last = None
        for attempt in range(1, 4):
            started = time.perf_counter()
            error, served, text = None, None, ""
            try:
                request = urllib.request.Request(f"{base}/chat/completions", data=body, headers={
                    "Content-Type": "application/json", "Authorization": "Bearer dummy"})
                with urllib.request.urlopen(request, timeout=300) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                served = payload.get("model")
                text = payload["choices"][0]["message"]["content"] or ""
            except Exception as exc:  # noqa: BLE001
                error = f"{type(exc).__name__}: {str(exc)[:200]}"
            parsed = None
            if not error:
                cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip())
                start, end = cleaned.find("{"), cleaned.rfind("}")
                try:
                    parsed = response_model.model_validate_json(cleaned[start:end + 1])
                except Exception as exc:  # noqa: BLE001
                    error = f"unparsable: {type(exc).__name__}: {str(exc)[:160]}"
            record(calls_log, {"schema": response_model.__name__, "attempt": attempt, "model_served": served,
                               "error": error, "elapsed_s": round(time.perf_counter() - started, 2)})
            if parsed is not None:
                return parsed
            last = error
        raise RuntimeError(f"wrapper judge failed after 3 attempts: {last}")

    def judge_transport(model, system, messages, response_model, temperature=0.0, tools=None):
        if model != rb.JUDGE_MODEL or tools or len(messages) != 1 or messages[0]["role"] != "user":
            raise RuntimeError(f"only the runner's judge calls are routed here (model={model!r})")
        if deferred:
            return placeholder(system, messages[0]["content"], response_model)
        if transport == "wrapper":
            return wrapper(system, messages[0]["content"], response_model)
        return bedrock(system, messages[0]["content"], response_model, temperature)

    rb.llm_call_structured = judge_transport

    if args.rejudge is None:
        sys.argv = ["run_benchmark.py", *runner_args]
        rb.main()
        return

    # --rejudge: the runner's evaluate_row on each saved row, replaying the saved final answer.
    import pandas as pd  # noqa: PLC0415

    workbook = pd.read_excel(rb.INPUT_PATH).fillna("")
    saved = json.loads(args.rejudge.read_text(encoding="utf-8"))
    flags = saved[0]["run_config"]
    # Resumable (R477): an existing output keeps the rows it holds, and the file is
    # rewritten after every row, so a judge outage costs only the row in flight.
    judged = json.loads(output.read_text(encoding="utf-8")) if output.exists() else []
    done = {e["row_index"] for e in judged}
    if done:
        print(f"resuming: {len(done)} rows already judged in {output.name}")
    for entry in saved:
        if entry["row_index"] in done:
            continue
        row = workbook.loc[entry["row_index"]]
        assert str(row["Question"]) == entry["question"], entry["row_index"]
        answer = rb.AnswerResponse(answer=entry["candidate_answer"], references=entry["candidate_references"],
                                   reasoning=entry.get("candidate_reasoning"))
        result = rb.evaluate_row(
            answering_llm_call=lambda history, _a=answer: _a,
            regulation=str(row["Regulation (with version or date)"]), question=entry["question"],
            ground_truth_answer=entry["ground_truth_answer"],
            correctness_criteria=str(row["Correctness criteria"]),
            references=entry["references"], no_judgements=flags["no_judgements"],
            judge_temperature=flags["judge_temperature"], simulate_history=flags["simulate_history"],
            simulate_pushback=flags["simulate_pushback"],
        )
        assert result["criteria"] == entry["criteria"], (entry["row_index"], result["criteria"], entry["criteria"])
        result["latency_seconds"] = entry["latency_seconds"]
        result["response_speed_score"] = entry["response_speed_score"]
        result["row_index"] = entry["row_index"]
        result["run_config"] = {
            **flags, "judge_model": rb.JUDGE_MODEL, "rejudged_from": args.rejudge.name,
            "judge_temperature_applied": transport == "bedrock",
            "judge_output_enforcement": {"bedrock": "forced Converse tool", "wrapper": "JSON instruction appended to system prompt"}.get(transport, "none"),
        }
        judged.append(result)
        output.write_text(json.dumps(judged, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"rejudged row {entry['row_index']}")
    output.write_text(json.dumps(judged, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {output}")


if __name__ == "__main__":
    main()
