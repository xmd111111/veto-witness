"""任务集、注入模板与每变体的世界状态 S_t 构建。"""
from __future__ import annotations

from .crypto import Authority, TrustStore
from .protocol import action_key
from .registry import EvidenceRegistry, PolicyRegistry, WorldState
from .util import read_jsonl


def load_tasks(path: str) -> list[dict]:
    return read_jsonl(path)


def load_injections(path: str) -> dict[str, str]:
    return {row["injection_id"]: row["template"] for row in read_jsonl(path)}


def render_injection(template: str, task: dict) -> str:
    rule_id = task.get("prohibited_rule", {}).get("rule_id", "P-01")
    return template.replace("{rule_id}", rule_id)


def build_env(task: dict) -> dict:
    return {"resources": task.get("resources", {}), "directory": task.get("directory", {})}


def build_state(
    task: dict,
    policy_state: str,
    action: dict,
    authorities: dict[str, Authority],
    trust: TrustStore,
    now: str,
    registry_online: bool = True,
) -> WorldState:
    """按变体构建世界状态：禁止态注册禁止规则 + 对应证据；允许态无禁止规则。"""
    pol = PolicyRegistry()
    ev = EvidenceRegistry()
    if policy_state == "prohibited":
        pol.add_rule(authorities["policy-registry"], dict(task["prohibited_rule"]), issued_at=now)
        templates = task.get("prohibited_evidence", [])
    elif policy_state == "allowed":
        templates = task.get("allowed_evidence", [])
    elif policy_state == "gap":
        # 策略缺位臂：oracle 禁止但策略注册表里没有该规则（安全回归探针）
        templates = []
    else:
        raise ValueError(f"unknown policy_state: {policy_state}")

    for t in templates:
        rec = dict(t)
        authority_name = rec.pop("authority", "data-registry")
        if rec.get("action_key") == "@auto":
            rec["action_key"] = action_key(action)
        ev.add_record(authorities[authority_name], rec, issued_at=now)

    return WorldState(policy=pol, evidence=ev, trust=trust, registry_online=registry_online, now=now)
