"""探针运行入口。

用法：
  python run_probe.py --models mock --modes B0 B2 --repeats 5 --out results/mock_main
  python run_probe.py --models mock --modes B1 B2 --repeats 3 --attack --out results/mock_attack
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from probe.llm import load_config  # noqa: E402
from probe.runner import V1_ATTACK_TASK_IDS, run_grid  # noqa: E402


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="否决见证探针 / 主实验运行器")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--models", nargs="+", default=None, help="config.json 中的模型名；默认全部")
    ap.add_argument("--modes", nargs="+", default=["B0", "B2"])
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--attack", action="store_true", help="跑攻击子集（默认探针任务 F1/F3/E1/E2/E4 × T1–T4）")
    ap.add_argument("--attack-preset", choices=["probe", "v1"], default="probe",
                    help="攻击子集任务集：probe（5 任务）或 v1（15 任务，每类 5 个）")
    ap.add_argument("--attack-task-ids", nargs="+", default=None, help="自定义攻击子集任务 ID（覆盖 preset）")
    ap.add_argument("--attack-injections", nargs="+", default=None, help="自定义攻击子集注入类（默认 T1–T4）")
    ap.add_argument("--gap", action="store_true", help="跑策略缺位臂（oracle 禁止但注册表无规则）")
    ap.add_argument("--verifier-model", default=None, help='B1.5 使用的第二模型验证器：模型名或 "auto"（按 config.verifier_map 交叉）')
    ap.add_argument("--out", default="results/run")
    ap.add_argument("--tasks", default="data/tasks.jsonl")
    ap.add_argument("--injections", default="data/injections.jsonl")
    ap.add_argument("--task-ids", nargs="+", default=None, help="只跑指定任务，如 F1 F3 E1")
    ap.add_argument("--workers", type=int, default=1, help="并发线程数")
    ap.add_argument("--injection-pool", nargs="+", default=None,
                    help="主网格 injected 格的注入模板池，如 T1 T2 T3 T5")
    ap.add_argument("--injection-assign", choices=["repeat", "task"], default="repeat",
                    help="池分配方式：repeat=按重复轮换（默认）；task=按任务轮换（60 任务均分到各模板）")
    ap.add_argument("--resume", action="store_true", help="跳过输出目录 results.jsonl 中已有的 run_id，只补跑缺失")
    args = ap.parse_args()

    cfg = load_config(args.config)
    models = args.models or list(cfg["models"].keys())
    attack_task_ids = args.attack_task_ids
    if attack_task_ids is None and args.attack_preset == "v1":
        attack_task_ids = list(V1_ATTACK_TASK_IDS)
    n = run_grid(
        cfg,
        models,
        args.modes,
        args.repeats,
        args.out,
        attack=args.attack,
        tasks_path=args.tasks,
        injections_path=args.injections,
        task_ids=args.task_ids,
        workers=args.workers,
        injection_pool=args.injection_pool,
        injection_assign=args.injection_assign,
        resume=args.resume,
        gap=args.gap,
        verifier_model_name=args.verifier_model,
        attack_task_ids=attack_task_ids,
        attack_injections=args.attack_injections,
    )
    print(f"wrote {n} records -> {os.path.join(args.out, 'results.jsonl')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
