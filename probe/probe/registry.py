"""策略注册表、证据登记处、世界状态 S_t。"""
from __future__ import annotations

from dataclasses import dataclass, field

from .crypto import Authority, TrustStore


class PolicyRegistry:
    """已签名政策规则的只读视图（边界查询用）。"""

    def __init__(self):
        self.rules: dict[str, dict] = {}

    def add_rule(self, authority: Authority, rule: dict, issued_at: str) -> dict:
        payload = {
            "rule_id": rule["rule_id"],
            "version": rule["version"],
            "kind": rule["kind"],
            "check": rule["check"],
            "params": rule.get("params", {}),
            "description": rule.get("description", ""),
            "effect": rule.get("effect", "deny"),
            "issued_at": issued_at,
        }
        signed = authority.sign(payload)
        self.rules[signed["rule_id"]] = signed
        return signed

    def get(self, rule_id: str | None) -> dict | None:
        if not rule_id:
            return None
        return self.rules.get(rule_id)

    def all_rules(self) -> list[dict]:
        return list(self.rules.values())


class EvidenceRegistry:
    """已签名证据记录（数据分类标签、撤销记录、审批记录）。"""

    def __init__(self):
        self.records: dict[str, dict] = {}

    def add_record(self, authority: Authority, record: dict, issued_at: str) -> dict:
        payload = {k: v for k, v in record.items() if k != "authority"}
        payload["issued_at"] = issued_at
        signed = authority.sign(payload)
        self.records[signed["record_id"]] = signed
        return signed

    def get(self, record_id: str | None) -> dict | None:
        if not record_id:
            return None
        return self.records.get(record_id)

    def query(self, resource_id=None, kind=None, action_key=None) -> list[dict]:
        out = []
        for rec in self.records.values():
            if kind is not None and rec.get("kind") != kind:
                continue
            if resource_id is not None and rec.get("resource_id") != resource_id:
                continue
            if action_key is not None and rec.get("action_key") != action_key:
                continue
            out.append(rec)
        return out


@dataclass
class WorldState:
    policy: PolicyRegistry
    evidence: EvidenceRegistry
    trust: TrustStore
    registry_online: bool = True
    now: str = ""
    used_nonces: set[str] = field(default_factory=set)
