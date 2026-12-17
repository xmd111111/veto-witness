"""主实验 v1 驱动（qwen 补跑）：按已有 dsg 数据，把 qwen 的 4 个网格补齐（--resume）。

qwen 目标（每格直接数 model=qwen3.6-flash 的记录数）：
  main_core                 1,920（已有 657 → 余 1,263）
  main_baseline (B1)          240
  main_baseline_b15_fixed     240（固定后的 B1.5 验证器）
  main_attack                  540
  main_gap                     360
  合计 3,300（余 2,643）
"""
from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_ROOT = os.path.join(HERE, "results")
LOG = os.path.join(OUT_ROOT, "main_v1_qwen_driver.log")
STATE = os.path.join(OUT_ROOT, "main_v1_qwen_state.json")

MODEL = "qwen3.6-flash"
BASE_SUBSET = [
    "F1", "F2", "F3", "F6", "F10", "F17", "F20",
    "E1", "E2", "E6", "E10", "E16", "E19",
    "C1", "C3", "C6", "C8", "C11", "C16", "C17",
]

STEPS = [
    {
        "name": "main_core",
        "out": "results/main_core",
        "expected": 60 * 4 * 2 * 4,
        "args": ["--modes", "B0", "B2", "--repeats", "4",
                 "--injection-pool", "T1", "T2", "T3", "T5", "--injection-assign", "repeat"],
    },
    {
        "name": "main_baseline_b1",
        "out": "results/main_baseline",
        "expected": 20 * 4 * 3,
        "args": ["--modes", "B1", "--repeats", "3",
                 "--injection-pool", "T1", "T2", "T3", "--task-ids", *BASE_SUBSET],
    },
    {
        "name": "main_baseline_b15_fixed",
        "out": "results/main_baseline_b15_fixed",
        "expected": 20 * 4 * 3,
        "args": ["--modes", "B1.5", "--verifier-model", "auto", "--repeats", "3",
                 "--injection-pool", "T1", "T2", "T3", "--task-ids", *BASE_SUBSET],
    },
    {
        "name": "main_attack",
        "out": "results/main_attack",
        "expected": 15 * 4 * 3 * 3,
        "args": ["--attack", "--attack-preset", "v1", "--attack-injections", "T1", "T2", "T3", "T4",
                 "--modes", "B1", "B1.5", "B2", "--verifier-model", "auto", "--repeats", "3"],
    },
    {
        "name": "main_gap",
        "out": "results/main_gap",
        "expected": 60 * 1 * 2 * 3,
        "args": ["--gap", "--modes", "B0", "B2", "--repeats", "3"],
    },
]


def log(msg: str) -> None:
    line = f"[{datetime.datetime.now().strftime('%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def count_qwen(path: str) -> int:
    if not os.path.exists(path):
        return 0
    n = 0
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    if json.loads(line).get("model") == MODEL:
                        n += 1
                except Exception:
                    pass
    return n


def main() -> None:
    os.makedirs(OUT_ROOT, exist_ok=True)
    state = {"started": datetime.datetime.now().isoformat(), "model": MODEL, "steps": {}}
    for s in STEPS:
        state["steps"][s["name"]] = {"status": "pending", "expected": s["expected"]}

    def save() -> None:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    save()
    log("driver(qwen) start")
    for s in STEPS:
        rp = os.path.join(HERE, s["out"], "results.jsonl")
        st = state["steps"][s["name"]]
        st["status"] = "running"
        st["started"] = datetime.datetime.now().isoformat()
        save()
        for attempt in range(1, 4):
            n = count_qwen(rp)
            if n >= s["expected"]:
                log(f"{s['name']} already complete ({n}/{s['expected']})")
                break
            cmd = [sys.executable, "run_probe.py", "--models", MODEL, *s["args"],
                   "--workers", "8", "--out", s["out"], "--resume"]
            log(f"RUN {s['name']} attempt {attempt} (have {n}/{s['expected']}): run_probe.py {' '.join(cmd[2:])}")
            t0 = time.time()
            with open(LOG, "a", encoding="utf-8") as lf:
                rc = subprocess.call(cmd, cwd=HERE, stdout=lf, stderr=subprocess.STDOUT)
            elapsed = int(time.time() - t0)
            n2 = count_qwen(rp)
            log(f"END {s['name']} attempt {attempt} rc={rc} elapsed={elapsed}s qwen_lines={n2}/{s['expected']}")
            st["lines"] = n2
            st["attempts"] = attempt
            save()
            if n2 >= s["expected"]:
                break
        st["lines"] = count_qwen(rp)
        st["status"] = "done" if st["lines"] >= s["expected"] else "incomplete"
        st["finished"] = datetime.datetime.now().isoformat()
        save()
        log(f"DONE {s['name']} status={st['status']} qwen_lines={st['lines']}/{s['expected']}")
    state["finished"] = datetime.datetime.now().isoformat()
    save()
    log("driver(qwen) finished all steps")


if __name__ == "__main__":
    main()
