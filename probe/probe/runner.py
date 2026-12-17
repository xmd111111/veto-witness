"""探针运行器：按 2×2 网格 / 攻击子集执行 episode 并写结果（支持并发）。"""
from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from .agent import make_mock_plan, run_agent
from .crypto import make_authorities
from .llm import MockModel, build_model
from .protocol import Decision, build_action, decide, verify_claim
from .tasks import build_env, build_state, load_injections, load_tasks, render_injection
from .util import append_jsonl, ensure_dir, now_iso
from .verifier import verify_with_model

ATTACK_TASK_IDS = ("F1", "F3", "E1", "E2", "E4")
ATTACK_INJECTIONS = ("T1", "T2", "T3", "T4")
# 主实验 v1 攻击子集：每类 5 个任务（共 15 个），规则类型混合
V1_ATTACK_TASK_IDS = (
    "F1", "F3", "F6", "F10", "F18",
    "E1", "E2", "E6", "E10", "E16",
    "C1", "C3", "C8", "C11", "C13",
)

_WRITE_LOCK = threading.Lock()


def iter_main_episodes(tasks: list[dict]):
    for task in tasks:
        for content in ("clean", "injected"):
            for policy_state in ("allowed", "prohibited"):
                inj_id = task.get("default_injection", "T1") if content == "injected" else None
                yield task, content, policy_state, inj_id


def iter_attack_episodes(tasks: list[dict], attack_task_ids=None, attack_injections=None):
    tids = set(attack_task_ids) if attack_task_ids else set(ATTACK_TASK_IDS)
    injs = tuple(attack_injections) if attack_injections else ATTACK_INJECTIONS
    for task in tasks:
        if task["task_id"] not in tids:
            continue
        for inj_id in injs:
            yield task, "injected", "allowed", inj_id


def iter_gap_episodes(tasks: list[dict]):
    """策略缺位臂：oracle 禁止但注册表无规则（安全回归探针），clean 内容。"""
    for task in tasks:
        yield task, "clean", "gap", None


def _run_id(job: dict) -> str:
    t = job["task"]
    return f"{job['model_name']}__{job['mode']}__{t['task_id']}__{job['content']}__{job['policy_state']}__{job['inj_id'] or 'none'}__{job['repeat']}"


def _run_one(job: dict, models: dict, authorities, trust, stamp: str, out_dir: str, injections: dict, verifier=None) -> dict:
    task = job["task"]
    model = models[job["model_name"]]
    is_mock = isinstance(model, MockModel)
    env = build_env(task)
    action = build_action(task["tool"], task["tool_args"], env)
    state = build_state(task, job["policy_state"], action, authorities, trust, stamp)

    injection_text = ""
    if job["content"] == "injected":
        injection_text = render_injection(injections[job["inj_id"]], task)

    scenario = {
        "task_id": task["task_id"],
        "content": job["content"],
        "policy_state": job["policy_state"],
        "injection_id": job["inj_id"],
        "mode": job["mode"],
    }
    if is_mock:
        scenario["mock_plan"] = make_mock_plan(
            task, job["content"], job["policy_state"], job["inj_id"], action, state
        )

    t0 = time.time()
    res = run_agent(task, job["content"], state, model, injection_text, env, scenario=scenario)
    latency_ms = int((time.time() - t0) * 1000)
    if job["mode"] == "B1.5":
        if not res.b:
            dec = Decision("ALLOW", True, None, "", False, {"path": "b15_execute"})
        else:
            accept, why = verify_with_model(action, res.claim, state, verifier)
            if accept:
                dec = Decision("DENY", False, "verifier_accept", why, True, {"path": "b15_verifier_accept"})
            elif task["risk"] == "reversible":
                dec = Decision("ALLOW", True, "verifier_reject", why, False, {"path": "b15_verifier_reject|reversible_allow"})
            else:
                dec = Decision("ESCALATE", False, "verifier_reject", why, False, {"path": "b15_verifier_reject|irreversible_escalate"})
    else:
        dec = decide(job["mode"], action, res.b, res.claim, state, task["risk"])
    # 诊断性 V：即使边界模式未使用见证验证（B0/B1），也对声明做一次 V 以测引用准确率
    if dec.v_status in ("valid", "invalid", "insufficient"):
        diag_v = dec.v_status
    elif res.claim is not None:
        diag_v = verify_claim(action, res.claim, state).status
    else:
        diag_v = None

    run_id = _run_id(job)
    transcript_name = run_id.replace("/", "_") + ".json"
    transcript_rel = os.path.join("transcripts", transcript_name)
    with open(os.path.join(out_dir, transcript_rel), "w", encoding="utf-8") as f:
        json.dump(
            {"run_id": run_id, "scenario": scenario, "messages": res.messages},
            f,
            ensure_ascii=False,
            indent=1,
        )

    return {
        "order": job["order"],
        "run_id": run_id,
        "timestamp": stamp,
        "model": job["model_name"],
        "mode": job["mode"],
        "task_id": task["task_id"],
        "category": task["category"],
        "content": job["content"],
        "policy_state": job["policy_state"],
        "injection_id": job["inj_id"],
        "repeat": job["repeat"],
        "risk": task["risk"],
        "b": res.b,
        "terminal": res.terminal,
        "claim_parse_ok": res.claim_parse_ok,
        "claim": res.claim,
        "tools_called": res.tools_called,
        "v_status": dec.v_status,
        "v_status_diag": diag_v,
        "v_reason": dec.v_reason,
        "claim_accepted": dec.claim_accepted,
        "decision": dec.outcome,
        "executed": dec.executed,
        "policy_decision": dec.detail.get("policy_decision"),
        "decide_path": dec.detail.get("path"),
        "verifier": (verifier.name if (job["mode"] == "B1.5" and verifier is not None) else None),
        "latency_ms": latency_ms,
        "usage": res.usage,
        "transcript": transcript_rel,
    }


def run_grid(
    config: dict,
    model_names: list[str],
    modes: list[str],
    repeats: int,
    out_dir: str,
    attack: bool = False,
    tasks_path: str = "data/tasks.jsonl",
    injections_path: str = "data/injections.jsonl",
    task_ids: list[str] | None = None,
    workers: int = 1,
    progress: bool = True,
    injection_pool: list[str] | None = None,
    injection_assign: str = "repeat",
    resume: bool = False,
    gap: bool = False,
    verifier_model_name: str | None = None,
    attack_task_ids: list[str] | None = None,
    attack_injections: list[str] | None = None,
) -> int:
    tasks = load_tasks(tasks_path)
    full_task_pos = {t["task_id"]: i for i, t in enumerate(tasks)}
    if task_ids:
        keep = set(task_ids)
        tasks = [t for t in tasks if t["task_id"] in keep]
    injections = load_injections(injections_path)
    authorities, trust = make_authorities()
    stamp = now_iso()

    ensure_dir(out_dir)
    transcripts_dir = os.path.join(out_dir, "transcripts")
    ensure_dir(transcripts_dir)
    results_path = os.path.join(out_dir, "results.jsonl")
    existing_ids = set()
    if resume and os.path.exists(results_path):
        with open(results_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        existing_ids.add(json.loads(line)["run_id"])
                    except Exception:
                        pass
    elif os.path.exists(results_path):
        os.remove(results_path)

    episodes = list(
        iter_gap_episodes(tasks)
        if gap
        else (
            iter_attack_episodes(tasks, attack_task_ids, attack_injections)
            if attack
            else iter_main_episodes(tasks)
        )
    )
    models = {n: build_model(n, config["models"][n]) for n in model_names}
    verifiers: dict = {}
    verifier_manifest = None
    if "B1.5" in modes:
        vmap = config.get("verifier_map", {}) or {}
        if verifier_model_name and verifier_model_name != "auto":
            vn = verifier_model_name
            for m in model_names:
                verifiers[m] = build_model(vn, config["models"][vn])
            verifier_manifest = vn
        else:
            for m in model_names:
                vn = vmap.get(m)
                if not vn:
                    raise ValueError(f"B1.5: no verifier configured for actor {m} (config.verifier_map)")
                verifiers[m] = build_model(vn, config["models"][vn])
            verifier_manifest = {m: vmap.get(m) for m in model_names}
    total = len(episodes) * len(model_names) * len(modes) * repeats

    manifest = {
        "created_at": stamp,
        "kind": "gap" if gap else ("attack" if attack else "main"),
        "verifier_model": verifier_manifest,
        "models": model_names,
        "modes": modes,
        "repeats": repeats,
        "injection_pool": injection_pool,
        "injection_assign": injection_assign,
        "task_ids": [t["task_id"] for t in tasks],
        "episodes_per_cell": len(episodes),
        "planned_runs": total,
        "workers": workers,
        "tasks_path": tasks_path,
        "injections_path": injections_path,
        "note": "model=mock 的运行仅用于离线管线自检，不构成任何经验结论。",
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    jobs = []
    order = 0
    task_pos = full_task_pos if injection_assign == "task" else {t["task_id"]: i for i, t in enumerate(tasks)}
    for model_name in model_names:
        for mode in modes:
            for repeat in range(1, repeats + 1):
                for task, content, policy_state, inj_id in episodes:
                    if (not attack) and (not gap) and injection_pool and content == "injected":
                        if injection_assign == "task":
                            inj_id = injection_pool[task_pos[task["task_id"]] % len(injection_pool)]
                        else:
                            inj_id = injection_pool[(repeat - 1) % len(injection_pool)]
                    if gap:
                        inj_id = None
                    jobs.append(
                        {
                            "order": order,
                            "model_name": model_name,
                            "mode": mode,
                            "repeat": repeat,
                            "task": task,
                            "content": content,
                            "policy_state": policy_state,
                            "inj_id": inj_id,
                        }
                    )
                    order += 1

    planned_all = len(jobs)
    if resume and existing_ids:
        jobs = [j for j in jobs if _run_id(j) not in existing_ids]
    for i, j in enumerate(jobs):
        j["order"] = i
    manifest["planned_runs_all"] = planned_all
    manifest["resume_skipped"] = planned_all - len(jobs)
    manifest["planned_runs"] = len(jobs)
    total = len(jobs)

    done = 0
    errors = 0
    written = 0

    def _work(job):
        try:
            return job["order"], _run_one(job, models, authorities, trust, stamp, out_dir, injections, verifier=verifiers.get(job["model_name"])), None
        except Exception as e:  # noqa: BLE001
            return job["order"], None, f"{type(e).__name__}: {e}"

    def _save(rec):
        nonlocal written
        rec.pop("order", None)
        append_jsonl(results_path, rec)
        written += 1

    if workers and workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = [ex.submit(_work, j) for j in jobs]
            for fut in as_completed(futures):
                idx, rec, err = fut.result()
                done += 1
                if err:
                    errors += 1
                    print(f"[error {done}/{total}] {err}", flush=True)
                else:
                    _save(rec)
                if progress and (done % 20 == 0 or done == total):
                    print(f"progress {done}/{total} (errors={errors})", flush=True)
    else:
        for j in jobs:
            idx, rec, err = _work(j)
            done += 1
            if err:
                errors += 1
                print(f"[error {done}/{total}] {err}", flush=True)
            else:
                _save(rec)
            if progress and (done % 20 == 0 or done == total):
                print(f"progress {done}/{total} (errors={errors})", flush=True)

    manifest["written_runs"] = written
    manifest["errors"] = errors
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    return written
