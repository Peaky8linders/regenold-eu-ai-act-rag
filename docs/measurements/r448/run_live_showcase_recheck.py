"""Sequential runner for live re-check of the 6 official appendix cases and 4 showcase cases.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from dotenv import dotenv_values

REPO = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
LIVE = HERE / "live"
LIVE.mkdir(parents=True, exist_ok=True)

BASE = "https://regenold-eu-ai-act-rag-production.up.railway.app"
ASK = f"{BASE}/api/v1/regenold/eu-ai-act/ask"
LABEL = "r448-live-rerun"
APPENDIX = "rg_046,rg_097,rg_018,rg_075,rg_096,rg_105"
SHOWCASE_IDS = "part1_q06,part1_q10,part1_q16,part1_q17"
JUDGE = ["--judge-provider", "bedrock", "--judge-model", "qwen.qwen3-235b-a22b-2507-v1:0"]

LOG_FILE = LIVE / "showcase_rerun.log"


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def get_env() -> dict[str, str]:
    env = {str(k): str(v) for k, v in os.environ.items() if v is not None}
    dotenv = dotenv_values(REPO / ".env")
    for k, v in dotenv.items():
        if v:
            env[str(k)] = str(v)
    key = dotenv.get("P2P_REGENOLD_API_KEY") or ""
    if not key:
        raise SystemExit("P2P_REGENOLD_API_KEY missing from .env")
    env["REGENOLD_API_KEY"] = str(key)
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("REGENOLD_SKIP_DOTENV", None)
    return env


def run_cmd(cmd: list[str], env: dict[str, str]) -> int:
    log("+ " + " ".join(cmd))
    p = subprocess.run(cmd, cwd=str(REPO), env=env)
    return p.returncode


def main() -> int:
    env = get_env()
    log("=== STARTING LIVE SHOWCASE AND APPENDIX RECHECK ===")
    
    # 1. Run the 6 official appendix cases (easy + hard)
    log("Step 1: Running official batch for 6 appendix cases in both modes...")
    rc = run_cmd([
        sys.executable, "-m", "evals.regenold.run_official_batch",
        "--label", LABEL, "--mode", "both", "--endpoint", ASK, "--ids", APPENDIX
    ], env)
    log(f"run_official_batch exit={rc}")
    if rc != 0:
        log("ERROR: run_official_batch failed")
        return rc

    # 2. Score easy and hard ckpts with Bedrock Qwen3-235B
    log("Step 2: Scoring official batch with Bedrock Qwen3-235B (3 repeats)...")
    for mode in ("easy", "hard"):
        ckpt = REPO / "evals" / "bench" / "results" / f"official-{LABEL}-{mode}.ckpt.jsonl"
        cache = LIVE / "judge-cache-live-bedrock-rerun.jsonl"
        rc = run_cmd([
            sys.executable, "-m", "evals.official.score_arm",
            "--ckpt", str(ckpt), "--label", LABEL, "--mode", mode,
            "--repeats", "3", *JUDGE, "--cache-file", str(cache)
        ], env)
        log(f"score_arm {mode} exit={rc}")

    # 3. Run the 4 showcase questions via live_expert_recheck.py
    log("Step 3: Running the 4 showcase questions (Cases A, B, C, D)...")
    expert_script = HERE.parent / "r447" / "live_expert_recheck.py"
    showcase_out = LIVE / "showcase_live_rerun.json"
    rc = run_cmd([
        sys.executable, str(expert_script),
        f"--ids={SHOWCASE_IDS}", f"--out={showcase_out}"
    ], env)
    log(f"live_expert_recheck exit={rc}")

    log("=== COMPLETED ALL RECHECK RUNS ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
