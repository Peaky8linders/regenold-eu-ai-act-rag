"""Capture the exact HTTP request the released runner sends for its judge calls.

Starts a local stand-in for the OpenAI API in a thread, points litellm at it, then calls the
runner's own llm_call_structured() exactly as evaluate_row() does. No real provider is contacted.
Usage: python judge_wire_capture.py <benchmark-repo>
"""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

repo = sys.argv[1]
CAPTURED = []
CANNED_CRITERIA = {"criteria": [{"criterion": "c1", "consideration": "ok", "passed": True}]}
CANNED_TONE = {"consideration": "ok", "appropriateness_passed": True, "clarity_passed": True}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            payload = json.loads(body)
        except Exception:  # noqa: BLE001
            payload = {"_raw": body[:500].decode("utf-8", "replace")}
        CAPTURED.append({"path": self.path, "payload": payload})
        schema_name = json.dumps(payload).lower()
        text = json.dumps(CANNED_TONE if "appropriateness_passed" in schema_name else CANNED_CRITERIA)
        if self.path.endswith("/responses"):
            resp = {
                "id": "resp_capture", "object": "response", "created_at": 0, "status": "completed",
                "model": payload.get("model", "x"), "output": [{
                    "type": "message", "id": "msg_capture", "status": "completed", "role": "assistant",
                    "content": [{"type": "output_text", "text": text, "annotations": []}]}],
                "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
            }
        else:
            resp = {"id": "c", "object": "chat.completion", "created": 0, "model": payload.get("model", "x"),
                    "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
        out = json.dumps(resp).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


server = HTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}/v1"
os.environ.update({"OPENAI_API_BASE": base, "OPENAI_BASE_URL": base, "OPENAI_API_KEY": "sk-capture-dummy",
                   "LITELLM_LOCAL_MODEL_COST_MAP": "True"})
sys.path.insert(0, os.path.join(repo, "src"))
import run_benchmark as rb  # noqa: E402

msg = [{"role": "user", "content": "# Question:\nQ\n\n# Candidate answer:\nA\n\n# Correctness criteria:\n1. c1\n\n"}]
for model, temp in [("openai/gpt-5.4", 0.1), ("openai/gpt-5.4", 0.0), ("openai/gpt-5.5", 0.1)]:
    before = len(CAPTURED)
    try:
        out = rb.llm_call_structured(model=model, system=rb.JUDGE_SYSTEM_CORRECTNESS.format(regulation_name="X"),
                                     messages=msg, response_model=rb.JudgeCorrectnessResponse, temperature=temp)
        status = f"parsed OK -> {out.model_dump()['criteria'][0]['passed']}"
    except Exception as exc:  # noqa: BLE001
        status = f"RAISED {type(exc).__name__}: {str(exc)[:300]}"
    sent = CAPTURED[before:]
    print(f"\n=== {model} judge_temperature={temp}: {status}; requests sent={len(sent)}")
    for c in sent:
        p = c["payload"]
        keys = sorted(k for k in p if k not in ("input", "text", "messages"))
        print("  path:", c["path"], "| top-level keys:", keys)
        print("  temperature on the wire:", p.get("temperature", "<absent>"), "| reasoning:", p.get("reasoning", "<absent>"))
        fmt = (p.get("text") or {}).get("format") if isinstance(p.get("text"), dict) else None
        if fmt:
            print("  text.format:", {k: fmt[k] for k in fmt if k != "schema"}, "| schema keys:", sorted((fmt.get("schema") or {}).keys()))
        roles = [m.get("role") for m in (p.get("input") or p.get("messages") or []) if isinstance(m, dict)]
        print("  roles:", roles)

# Also show the rendered correctness system prompt exactly as the judge receives it.
print("\n=== rendered JUDGE_SYSTEM_CORRECTNESS (repr):")
print(repr(rb.JUDGE_SYSTEM_CORRECTNESS.format(regulation_name="SHOULD-APPEAR-IF-USED")))
server.shutdown()
