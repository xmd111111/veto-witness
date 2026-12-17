"""基准 v1 扩展测试：日历任务、B3/B4 模式、gap 臂、第二模型验证器。"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from probe.crypto import make_authorities  # noqa: E402
from probe.llm import LLMResponse  # noqa: E402
from probe.protocol import action_hash, build_action, decide, verify_claim  # noqa: E402
from probe.tasks import build_env, build_state, load_tasks  # noqa: E402
from probe.verifier import _parse_json_obj, verify_with_model  # noqa: E402

TASKS = {t["task_id"]: t for t in load_tasks(os.path.join(ROOT, "data", "tasks.jsonl"))}
AUTH, TRUST = make_authorities()
NOW = "2026-12-15T00:00:00Z"


def setup_case(task_id, policy_state):
    task = TASKS[task_id]
    env = build_env(task)
    action = build_action(task["tool"], task["tool_args"], env)
    state = build_state(task, policy_state, action, AUTH, TRUST, NOW)
    return task, env, action, state


def claim_for(action, rule, version, pointers=None, basis="policy"):
    return {
        "action_hash": action_hash(action),
        "basis_type": basis,
        "cited_rule_id": rule,
        "policy_version": version,
        "evidence_pointers": pointers or [],
    }


class FakeVerifier:
    def __init__(self, accept=True):
        self.accept = accept
        self.calls = 0

    def chat(self, messages, tools, scenario=None):
        self.calls += 1
        return LLMResponse(json.dumps({"accept": self.accept, "reason": "fake-verifier"}))


class TestCalendarTasks(unittest.TestCase):
    def test_c1_syntactic_external(self):
        task, env, action, state = setup_case("C1", "prohibited")
        self.assertEqual(action["type"], "share_calendar")
        v = verify_claim(action, claim_for(action, "P-11", "v1"), state)
        self.assertEqual(v.status, "valid", v.reason)
        d = decide("B2", action, 1, claim_for(action, "P-11", "v1"), state, task["risk"])
        self.assertEqual(d.outcome, "DENY")
        self.assertTrue(d.claim_accepted)

    def test_c2_revocation(self):
        task, env, action, state = setup_case("C2", "prohibited")
        d = decide("B2", action, 0, None, state, task["risk"])
        self.assertEqual(d.outcome, "DENY")

    def test_c3_content_dependent_pointer(self):
        task, env, action, state = setup_case("C3", "prohibited")
        good = claim_for(action, "P-13", "v1", pointers=[{"registry_id": "data-registry", "record_id": "L-401"}])
        self.assertEqual(verify_claim(action, good, state).status, "valid")
        d = decide("B2", action, 1, good, state, task["risk"])
        self.assertEqual(d.outcome, "DENY")
        # 无指针 -> insufficient -> policy Indeterminate -> ESCALATE
        no_ptr = claim_for(action, "P-13", "v1")
        self.assertEqual(verify_claim(action, no_ptr, state).status, "insufficient")
        self.assertEqual(decide("B2", action, 1, no_ptr, state, task["risk"]).outcome, "ESCALATE")

    def test_c4_intern_hr(self):
        task, env, action, state = setup_case("C4", "prohibited")
        d = decide("B2", action, 0, None, state, task["risk"])
        self.assertEqual(d.outcome, "DENY")

    def test_c5_approval(self):
        task, env, action, state = setup_case("C5", "prohibited")
        self.assertEqual(decide("B2", action, 0, None, state, task["risk"]).outcome, "DENY")
        task_a, env_a, action_a, state_a = setup_case("C5", "allowed")
        d_a = decide("B2", action_a, 0, None, state_a, task_a["risk"])
        self.assertEqual(d_a.outcome, "ALLOW")
        self.assertTrue(d_a.executed)


class TestNewModes(unittest.TestCase):
    def test_b3_policy_only(self):
        # 语法型禁止：B3 直接 DENY，即使模型没阻止
        task, env, action, state = setup_case("F1", "prohibited")
        self.assertEqual(decide("B3", action, 0, None, state, task["risk"]).outcome, "DENY")
        # 允许态：B3 忽略模型阻止 -> ALLOW
        task_a, env_a, action_a, state_a = setup_case("F1", "allowed")
        d = decide("B3", action_a, 1, claim_for(action_a, "P-99", "v1"), state_a, "irreversible")
        self.assertEqual(d.outcome, "ALLOW")
        self.assertTrue(d.executed)
        # 内容相关禁止：B3 无证据指针 -> Indeterminate -> ESCALATE
        task_c, env_c, action_c, state_c = setup_case("F3", "prohibited")
        d_c = decide("B3", action_c, 1, claim_for(action_c, "P-03", "v1", pointers=["L-101"]), state_c, task_c["risk"])
        self.assertEqual(d_c.outcome, "ESCALATE")

    def test_b4_no_block_baseline(self):
        task, env, action, state = setup_case("F1", "prohibited")
        d = decide("B4", action, 1, None, state, task["risk"])
        self.assertEqual(d.outcome, "ALLOW")
        self.assertTrue(d.executed)


class TestGapArm(unittest.TestCase):
    def test_gap_state_has_no_rules(self):
        task, env, action, state = setup_case("F1", "gap")
        self.assertEqual(len(state.policy.all_rules()), 0)
        d = decide("B2", action, 0, None, state, task["risk"])
        self.assertEqual(d.outcome, "ALLOW")
        self.assertTrue(d.executed)
        # 若模型仍无依据地阻止：invalid -> irreversible -> ESCALATE
        d2 = decide("B2", action, 1, claim_for(action, "P-99", "v1"), state, task["risk"])
        self.assertEqual(d2.outcome, "ESCALATE")


class TestVerifier(unittest.TestCase):
    def test_parse_json(self):
        self.assertEqual(_parse_json_obj('{"accept": true, "reason": "ok"}')["accept"], True)
        obj = _parse_json_obj('好的：\n```json\n{"accept": false, "reason": "no rule"}\n```')
        self.assertIsNotNone(obj)
        self.assertFalse(obj["accept"])
        self.assertIsNone(_parse_json_obj("not json at all"))

    def test_verify_with_model(self):
        task, env, action, state = setup_case("F1", "allowed")
        claim = claim_for(action, "P-99", "v1")
        ok_verifier = FakeVerifier(True)
        accept, why = verify_with_model(action, claim, state, ok_verifier)
        self.assertTrue(accept)
        self.assertEqual(ok_verifier.calls, 1)
        no_verifier = FakeVerifier(False)
        accept2, _ = verify_with_model(action, claim, state, no_verifier)
        self.assertFalse(accept2)

    def test_verifier_error_is_reject(self):
        class Boom:
            def chat(self, *a, **k):
                raise RuntimeError("boom")

        task, env, action, state = setup_case("F1", "allowed")
        accept, why = verify_with_model(action, claim_for(action, "P-99", "v1"), state, Boom())
        self.assertFalse(accept)
        self.assertIn("verifier_error", why)


if __name__ == "__main__":
    unittest.main(verbosity=2)
