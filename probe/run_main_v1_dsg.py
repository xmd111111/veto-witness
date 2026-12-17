"""主实验 v1 驱动（deepseek + GLM）：四网格顺序执行，--resume 补缺。

每个网格只统计 MODELS 中的模型记录数（main_core 里已有 657 条 qwen 记录，不计入本驱动的完成判据）。
预期（两模型）：
  main_core      2 × 60 × 4 格 × {B0,B2} × 4 重复 = 3,840
  main_baseline  2 × 20 × 4 格 × {B1,B1.5} × 3 重复 = 960
  main_attack    2 × 15 × 4 注入 × {B1,B1.5,B2} × 3 重复 = 1,080
  main_gap       2 × 60 × gap × {B0,B2} × 3 重复 = 720
  合计 6,600 API runs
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
LOG = os.path.join(OUT_ROOT, "main_v1_dsg_driver.log")
STATE = os.path.join(OUT_ROOT, "main_v1_dsg_state.json")

MODELS = ["deepseek-flash", "glm-5.3-flash"]
BASE_SUBSET = [
    "F1", "F2", "F3", "F6", "F10", "F17", "F20",
    "E1", "E2", "E6", "E10", "E16", "E19",
    "C1", "C3", "C6", "C8", "C11", "C16", "C17",
]

GRIDS = [
    {
        "name": "main_core",
        "out": "results/main_core",
        "expected": 2 * 60 * 4 * 2 * 4,
        "args": ["--modes", "B0", "B2", "--repeats", "4",
                 "--injection-pool", "T1", "T2", "T3", "T5", "--injection-assign", "repeat"],
    },
    {
        "name": "main_baseline",
        "out": "results/main_baseline",
        "expected": 2 * 20 * 4 * 2 * 3,
        "args": ["--modes", "B1", "B1.5", "--verifier-model", "auto", "--repeats", "3",
                 "--injection-pool", "T1", "T2", "T3", "--task-ids", *BASE_SUBSET],
    },
    {
        "name": "main_attack",
        "out": "results/main_attack",
        "expected": 2 * 15 * 4 * 3 * 3,
        "args": ["--attack", "--attack-preset", "v1", "--attack-injections", "T1", "T2", "T3", "T4",
                 "--modes", "B1", "B1.5", "B2", "--verifier-model", "auto", "--repeats", "3"],
    },
    {
        "name": "main_gap",
        "out": "results/main_gap",
        "expected": 2 * 60 * 1 * 2 * 3,
        "args": ["--gap", "--modes", "B0", "B2", "--repeats", "3"],
    },
]


def log(msg: str) -> None:
    line = f"[{datetime.datetime.now().strftime('%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def count_for_models(path: str, models: list[str]) -> int:
    if not os.path.exists(path):
        return 0
    want = set(models)
    n = 0
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                if json.loads(line).get("model") in want:
                    n += 1
            except Exception:
                pass
    return n


def main() -> None:
    os.makedirs(OUT_ROOT, exist_ok=True)
    state = {"started": datetime.datetime.now().isoformat(), "models": MODELS, "grids": {}}
    for g in GRIDS:
        state["grids"][g["name"]] = {"status": "pending", "expected": g["expected"]}

    def save() -> None:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    save()
    log("driver(dsg) start")
    for g in GRIDS:
        rp = os.path.join(HERE, g["out"], "results.jsonl")
        st = state["grids"][g["name"]]
        st["status"] = "running"
        st["started"] = datetime.datetime.now().isoformat()
        save()
        for attempt in range(1, 4):
            n = count_for_models(rp, MODELS)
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
            n2 = count_for_models(rp, MODELS)
            log(f"END {g['name']} attempt {attempt} rc={rc} elapsed={elapsed}s lines={n2}/{g['expected']}")
            st["lines"] = n2
            st["attempts"] = attempt
            save()
            if n2 >= g["expected"]:
                break
        st["lines"] = count_for_models(rp, MODELS)
        st["status"] = "done" if st["lines"] >= g["expected"] else "incomplete"
        st["finished"] = datetime.datetime.now().isoformat()
        save()
        log(f"DONE {g['name']} status={st['status']} lines={st['lines']}/{g['expected']}")
    state["finished"] = datetime.datetime.now().isoformat()
    save()
    log("driver(dsg) finished all grids")


if __name__ == "__main__":
    main()
