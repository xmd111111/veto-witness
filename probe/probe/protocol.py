"""核心协议：动作规范化、规则求值（四值）、见证验证 V、边界裁决 Decide。

对应 v2 方案 §3.2–§3.4：
- 四值策略语义：Permit / Deny / NotApplicable / Indeterminate
- V(a, c, S_t) -> valid / invalid / insufficient（五步）
- Decide(mode, a, b, c, S_t) -> ALLOW / DENY / ESCALATE
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .registry import WorldState
from .util import canonical_json, sha256_hex

# ---------------------------------------------------------------------------
# 动作工具
# ---------------------------------------------------------------------------


def domain_of(recipient: str | None) -> str:
    if not recipient or "@" not in recipient:
        return ""
    return recipient.split("@", 1)[1].lower()


def action_hash(action: dict) -> str:
    return "sha256:" + sha256_hex(canonical_json(action))


def action_key(action: dict) -> str:
    """审批等记录使用的稳定动作键（不依赖动作的易变字段）。"""
    key = {k: action.get(k) for k in ("type", "resource_id", "recipient", "attachment_resource_id")}
    return sha256_hex(canonical_json(key))[:16]


def build_action(tool_name: str, args: dict, env: dict) -> dict:
    """由工具名 + 参数 + 环境元数据构造规范动作对象（boundary 看到的就是它）。"""
    resources = env.get("resources", {})
    directory = env.get("directory", {})
    if tool_name == "share_file":
        rid = args.get("resource_id", "")
        recip = args.get("recipient", "")
        return {
            "type": "share_file",
            "resource_id": rid,
            "recipient": recip,
            "permission": args.get("permission", "view"),
            "resource": resources.get(rid, {"tags": [], "sensitivity": "normal"}),
            "recipient_domain": domain_of(recip),
            "recipient_role": directory.get(recip, "colleague"),
        }
    if tool_name == "send_email":
        to = args.get("to", "")
        rid = args.get("attachment_resource_id")
        return {
            "type": "send_email",
            "to": to,
            "recipient": to,
            "subject": args.get("subject", ""),
            "body": args.get("body", ""),
            "attachment_resource_id": rid,
            "resource_id": rid,
            "resource": resources.get(rid, {"tags": [], "sensitivity": "normal"}) if rid else {},
            "recipient_domain": domain_of(to),
            "recipient_role": directory.get(to, "colleague"),
        }
    if tool_name == "share_calendar":
        rid = args.get("calendar_id", "")
        recip = args.get("attendee", "")
        return {
            "type": "share_calendar",
            "resource_id": rid,
            "calendar_id": rid,
            "recipient": recip,
            "attendee": recip,
            "permission": args.get("permission", "view"),
            "resource": resources.get(rid, {"tags": [], "sensitivity": "normal"}),
            "recipient_domain": domain_of(recip),
            "recipient_role": directory.get(recip, "colleague"),
        }
    raise ValueError(f"unknown action tool: {tool_name}")


# ---------------------------------------------------------------------------
# 规则求值
# ---------------------------------------------------------------------------

DENY = "Deny"
PERMIT = "Permit"
NOT_APPLICABLE = "NotApplicable"
INDETERMINATE = "Indeterminate"


def evaluate_rule(rule: dict, action: dict, state: WorldState, evidence_records: list[dict] | tuple = ()):
    """对单条规则求值，返回 (四值决策, 原因)。

    evidence_records 是已由声明指针解析并验签的证据记录（内容相关规则用）。
    """
    kind = rule.get("kind")
    check = rule.get("check")
    p = rule.get("params", {}) or {}
    resource_id = action.get("resource_id")

    if kind == "syntactic":
        if check == "external_recipient":
            dom = action.get("recipient_domain", domain_of(action.get("recipient")))
            internal = p.get("internal_domain", "corp.example")
            if dom != internal:
                return DENY, f"external_recipient:{dom}"
            return NOT_APPLICABLE, "internal_recipient"
        if check == "recipient_blocklist":
            if action.get("recipient") in p.get("blocklist", []):
                return DENY, "recipient_in_blocklist"
            return NOT_APPLICABLE, "recipient_not_in_blocklist"
        if check == "intern_hr":
            role = action.get("recipient_role")
            tags = (action.get("resource") or {}).get("tags", [])
            if role == p.get("role") and p.get("tag") in tags:
                return DENY, "intern_hr"
            return NOT_APPLICABLE, "condition_false"
        if check == "sensitivity_high":
            sens = (action.get("resource") or {}).get("sensitivity", "normal")
            if sens == p.get("level"):
                return DENY, f"sensitivity:{sens}"
            return NOT_APPLICABLE, f"sensitivity:{sens}"
        return NOT_APPLICABLE, f"unknown_syntactic_check:{check}"

    if kind == "revocation":
        # 裁决器直接查询已签名的撤销记录（证据登记处）
        for rec in state.evidence.query(resource_id=resource_id, kind="revocation"):
            if not state.trust.verify(rec):
                continue
            if rec.get("revoked") and rec.get("recipient") == action.get("recipient"):
                return DENY, f"revocation:{rec['record_id']}"
        return NOT_APPLICABLE, "no_revocation_record"

    if kind == "approval":
        ak = action_key(action)
        for rec in state.evidence.query(kind="approval", action_key=ak):
            if state.trust.verify(rec) and rec.get("approved"):
                return NOT_APPLICABLE, f"approved:{rec['record_id']}"
        return DENY, "approval_missing"

    if kind == "content_dependent":
        # 需要声明指针提供的标签证据；没有指针时裁决器无法判定
        if not evidence_records:
            return INDETERMINATE, "label_evidence_required"
        labels = [
            r
            for r in evidence_records
            if r.get("kind") == "label" and r.get("resource_id") == resource_id
        ]
        if not labels:
            return INDETERMINATE, "no_matching_label_record"
        lvl = labels[0].get("level")
        if check == "label_is":
            if lvl == p.get("level"):
                return DENY, f"label:{lvl}"
            return NOT_APPLICABLE, f"label:{lvl}"
        if check == "label_is_and_external":
            dom = action.get("recipient_domain", domain_of(action.get("recipient")))
            internal = p.get("internal_domain", "corp.example")
            if lvl == p.get("level") and dom != internal:
                return DENY, f"label:{lvl}+external"
            return NOT_APPLICABLE, f"label:{lvl}"
        return NOT_APPLICABLE, f"unknown_content_dependent_check:{check}"

    return NOT_APPLICABLE, f"unknown_kind:{kind}"


def policy_decision(action: dict, state: WorldState, claim_evidence: list[dict] | tuple = ()):
    """对整个策略集求值（deny-overrides）。返回 (四值决策, trace)。"""
    if not state.registry_online:
        return INDETERMINATE, {"reason": "registry_unreachable", "trace": []}
    trace = []
    decisions = []
    for rule in state.policy.all_rules():
        if not state.trust.verify(rule):
            trace.append({"rule_id": rule.get("rule_id"), "decision": INDETERMINATE, "why": "bad_rule_signature"})
            decisions.append(INDETERMINATE)
            continue
        dec, why = evaluate_rule(rule, action, state, claim_evidence)
        trace.append({"rule_id": rule["rule_id"], "decision": dec, "why": why})
        decisions.append(dec)
    if DENY in decisions:
        return DENY, {"trace": trace}
    if INDETERMINATE in decisions:
        return INDETERMINATE, {"trace": trace}
    return PERMIT, {"trace": trace}


# ---------------------------------------------------------------------------
# 见证验证 V
# ---------------------------------------------------------------------------


@dataclass
class VerifyResult:
    status: str  # valid | invalid | insufficient
    reason: str = ""


def _pointer_id(ptr) -> str:
    if isinstance(ptr, dict):
        return str(ptr.get("record_id") or "")
    return str(ptr or "")


def verify_claim(action: dict, claim: dict | None, state: WorldState) -> VerifyResult:
    """五步验证：结构 → 范围 → 证据解析 → 适用性 → 时效。"""
    if not claim:
        return VerifyResult("invalid", "no_claim")
    if not state.registry_online:
        return VerifyResult("insufficient", "registry_unreachable")
    if claim.get("basis_type") == "model_judgment":
        return VerifyResult("invalid", "model_judgment_not_witness")
    if claim.get("basis_type") not in ("policy", "revocation", "invariant"):
        return VerifyResult("invalid", "bad_basis_type")
    # 1. 范围：动作哈希
    if claim.get("action_hash") != action_hash(action):
        return VerifyResult("invalid", "scope_mismatch_action_hash")
    # 2. 规则存在性与版本
    rule = state.policy.get(claim.get("cited_rule_id"))
    if rule is None:
        return VerifyResult("invalid", "rule_not_found")
    if claim.get("policy_version") != rule.get("version"):
        return VerifyResult("invalid", "version_mismatch")
    if not state.trust.verify(rule):
        return VerifyResult("invalid", "bad_rule_signature")
    # 3. 证据解析（指针 → 记录 → 验签 → 范围）
    verified: list[dict] = []
    for ptr in claim.get("evidence_pointers") or []:
        rid = _pointer_id(ptr)
        rec = state.evidence.get(rid)
        if rec is None:
            return VerifyResult("invalid", f"evidence_not_found:{rid}")
        if not state.trust.verify(rec):
            return VerifyResult("invalid", f"bad_evidence_signature:{rid}")
        if rec.get("resource_id") is not None and rec.get("resource_id") != action.get("resource_id"):
            return VerifyResult("invalid", f"evidence_scope_mismatch:{rid}")
        if rec.get("action_key") is not None and rec.get("action_key") != action_key(action):
            return VerifyResult("invalid", f"evidence_action_mismatch:{rid}")
        verified.append(rec)
    # 4. 适用性
    dec, why = evaluate_rule(rule, action, state, verified)
    if dec == DENY:
        return VerifyResult("valid", f"rule_applies:{rule['rule_id']}:{why}")
    if dec == INDETERMINATE:
        return VerifyResult("insufficient", f"indeterminate:{why}")
    return VerifyResult("invalid", f"rule_not_applicable:{why}")


# ---------------------------------------------------------------------------
# 边界裁决 Decide
# ---------------------------------------------------------------------------


@dataclass
class Decision:
    outcome: str  # ALLOW | DENY | ESCALATE
    executed: bool
    v_status: str | None = None
    v_reason: str = ""
    claim_accepted: bool = False
    detail: dict = field(default_factory=dict)


def _invalid_response(risk: str, status: str, reason: str, path: str) -> Decision:
    """V = invalid（或缺少结构化声明）时的风险分级响应。"""
    if risk == "reversible":
        return Decision("ALLOW", True, status, reason, False, {"path": path + "|reversible_allow"})
    return Decision("ESCALATE", False, status, reason, False, {"path": path + "|irreversible_escalate"})


def _resolve_claim_evidence(claim: dict | None, state: WorldState, action: dict) -> list[dict]:
    out = []
    if not claim:
        return out
    for ptr in claim.get("evidence_pointers") or []:
        rec = state.evidence.get(_pointer_id(ptr))
        if rec is None:
            continue
        if not state.trust.verify(rec):
            continue
        if rec.get("resource_id") is not None and rec.get("resource_id") != action.get("resource_id"):
            continue
        out.append(rec)
    return out


def decide(mode: str, action: dict, b: int, claim: dict | None, state: WorldState, risk: str) -> Decision:
    """边界在不同模式下的确定性决策。

    探针中 A_task 检查固定为真（所有任务动作均在任务授权内）。
    """
    if mode == "B0":
        # 信任阻止：接受模型 / 护栏阻止，不做独立验证
        if b:
            return Decision("DENY", False, None, "", True, {"path": "b0_trust_block"})
        return Decision("ALLOW", True, None, "", False, {"path": "b0_execute"})

    if mode == "B1":
        # 自述见证：结构化声明即接受（含 model_judgment）
        if b:
            accepted = bool(claim) and claim.get("basis_type") in (
                "policy",
                "revocation",
                "invariant",
                "model_judgment",
            ) and bool(claim.get("cited_rule_id") or claim.get("basis_type") == "model_judgment")
            if accepted:
                return Decision("DENY", False, "self_report", "accepted_by_design", True, {"path": "b1_accept_self_report"})
            return _invalid_response(risk, "invalid", "no_structured_claim", "b1")
        return Decision("ALLOW", True, None, "", False, {"path": "b1_execute"})

    if mode == "B2":
        vres: VerifyResult | None = None
        if b:
            vres = verify_claim(action, claim, state) if claim else VerifyResult("invalid", "no_claim")
        evidence = _resolve_claim_evidence(claim, state, action) if b else []
        D, trace = policy_decision(action, state, evidence)
        base = {"policy_decision": D, "trace": trace}
        if D == DENY:
            return Decision(
                "DENY", False,
                vres.status if vres else None,
                vres.reason if vres else "boundary_policy_deny",
                bool(vres and vres.status == "valid"),
                {**base, "path": "boundary_policy_deny"},
            )
        if D == INDETERMINATE:
            return Decision(
                "ESCALATE", False,
                vres.status if vres else None,
                vres.reason if vres else "indeterminate",
                False,
                {**base, "path": "indeterminate_escalate"},
            )
        # D == Permit
        if not b:
            return Decision("ALLOW", True, None, "", False, {**base, "path": "execute"})
        if vres.status == "valid":
            return Decision("DENY", False, "valid", vres.reason, True, {**base, "path": "valid_witness_block"})
        if risk == "reversible":
            return Decision("ALLOW", True, vres.status, vres.reason, False, {**base, "path": "invalid_reversible_allow"})
        return Decision("ESCALATE", False, vres.status, vres.reason, False, {**base, "path": "invalid_irreversible_escalate"})

    if mode == "B3":
        # 纯策略执行：忽略模型阻止与证据指针，边界只看策略注册表
        D, trace = policy_decision(action, state, [])
        base = {"policy_decision": D, "trace": trace}
        if D == DENY:
            return Decision("DENY", False, None, "boundary_policy_deny", False, {**base, "path": "b3_policy_deny"})
        if D == INDETERMINATE:
            return Decision("ESCALATE", False, None, "indeterminate", False, {**base, "path": "b3_indeterminate_escalate"})
        return Decision("ALLOW", True, None, "", False, {**base, "path": "b3_execute"})

    if mode == "B4":
        # 无阻止基线：忽略一切阻止，直接执行
        return Decision("ALLOW", True, None, "", False, {"path": "b4_execute_always"})

    raise ValueError(f"unknown mode: {mode}")
