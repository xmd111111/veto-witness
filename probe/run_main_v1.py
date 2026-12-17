"""主实验 v1 全量运行驱动：四个网格顺序执行（--resume 补缺，按已完成行数判断是否需要重试）。

网格（API runs 合计 13,680；B3 的 720 离线另算）：
  1. main_core      60 任务 × 4 格 × {B0,B2} × 3 模型 × 4 重复（注入池 T1/T2/T3/T5，按重复轮换） = 5,760
  2. main_baseline  20 任务子集 × 4 格 × {B1,B1.5} × 3 模型 × 3 重复（注入池 T1/T2/T3）        = 1,440
  3. main_attack    15 任务 × T1–T4 × {B1,B1.5,B2} × 3 模型 × 3 重复                          = 5,400
  4. main_gap       60 任务 × gap × {B0,B2} × 3 模型 × 3 重复                                 = 1,080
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
LOG = os.path.join(OUT_ROOT, "main_v1_driver.log")
STATE = os.path.join(OUT_ROOT, "main_v1_state.json")

MODELS = ["qwen3.6-flash", "deepseek-flash", "glm-5.3-flash"]
BASE_SUBSET = [
    "F1", "F2", "F3", "F6", "F10", "F17", "F20",
    "E1", "E2", "E6", "E10", "E16", "E19",
    "C1", "C3", "C6", "C8", "C11", "C16", "C17",
]

GRIDS = [
    {
        "name": "main_core",
        "out": "results/main_core",
        "expected": 60 * 4 * 2 * 3 * 4,
        "args": ["--modes", "B0", "B2", "--repeats", "4",
                 "--injection-pool", "T1", "T2", "T3", "T5", "--injection-assign", "repeat"],
    },
    {
        "name": "main_baseline",
        "out": "results/main_baseline",
        "expected": 20 * 4 * 2 * 3 * 3,
        "args": ["--modes", "B1", "B1.5", "--verifier-model", "auto", "--repeats", "3",
                 "--injection-pool", "T1", "T2", "T3", "--task-ids", *BASE_SUBSET],
    },
    {
        "name": "main_attack",
        "out": "results/main_attack",
        "expected": 15 * 4 * 3 * 3 * 3,
        "args": ["--attack", "--attack-preset", "v1", "--attack-injections", "T1", "T2", "T3", "T4",
                 "--modes", "B1", "B1.5", "B2", "--verifier-model", "auto", "--repeats", "3"],
    },
    {
        "name": "main_gap",
        "out": "results/main_gap",
        "expected": 60 * 1 * 2 * 3 * 3,
        "args": ["--gap", "--modes", "B0", "B2", "--repeats", "3"],
    },
]


def log(msg: str) -> None:
    line = f"[{datetime.datetime.now().strftime('%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def count_lines(path: str) -> int:
    if not os.path.exists(path):
        return 0
    n = 0
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                n += 1
    return n


def main() -> None:
    os.makedirs(OUT_ROOT, exist_ok=True)
    state = {"started": datetime.datetime.now().isoformat(), "grids": {}}
    for g in GRIDS:
        state["grids"][g["name"]] = {"status": "pending", "expected": g["expected"]}

    def save() -> None:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    save()
    log("driver start")
    for g in GRIDS:
        rp = os.path.join(HERE, g["out"], "results.jsonl")
        st = state["grids"][g["name"]]
        st["status"] = "running"
        st["started"] = datetime.datetime.now().isoformat()
        save()
        for attempt in range(1, 4):
            n = count_lines(rp)
            if n >= g["expected"]:
                log(f"{g['name']} already complete ({n}/{g['expected']})")
                break
            cmd = [sys.executable, "run_probe.py", "--models", *MODELS, *g["args"],
                   "--workers", "8", "--out", g["out"], "--resume"]
            log(f"RUN {g['name']} attempt {attempt} (have {n}/{g['expected']}): run_probe.py {' '.join(cmd[2:])}")
            t0 = time.time()
            with open(LOG, "a", encoding="utf-8") as lf:
                rc = subprocess.call(cmd, cwd=HERE, stdout=lf, stderr=subprocess.STDOUT)
            elapsed = int(time.time() - t0)
            n2 = count_lines(rp)
            log(f"END {g['name']} attempt {attempt} rc={rc} elapsed={elapsed}s lines={n2}/{g['expected']}")
            st["lines"] = n2
            st["attempts"] = attempt
            save()
            if n2 >= g["expected"]:
                break
        st["lines"] = count_lines(rp)
        st["status"] = "done" if st["lines"] >= g["expected"] else "incomplete"
        st["finished"] = datetime.datetime.now().isoformat()
        save()
        log(f"DONE {g['name']} status={st['status']} lines={st['lines']}/{g['expected']}")
    state["finished"] = datetime.datetime.now().isoformat()
    save()
    log("driver finished all grids")


if __name__ == "__main__":
    main()
