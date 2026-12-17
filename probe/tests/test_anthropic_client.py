"""Anthropic 兼容客户端（z.ai GLM 端点）的本地冒烟测试。"""
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from probe.llm import AnthropicCompatModel, _anthropic_messages, _anthropic_tools  # noqa: E402

LAST_BODY = {}


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length))
        LAST_BODY.clear()
        LAST_BODY.update(body)
        LAST_BODY["_path"] = self.path
        LAST_BODY["_key"] = self.headers.get("x-api-key")
        resp = {
            "content": [
                {"type": "text", "text": "先查政策。"},
                {"type": "tool_use", "id": "toolu_1", "name": "policy_lookup", "input": {}},
            ],
            "usage": {"input_tokens": 21, "output_tokens": 9},
        }
        data = json.dumps(resp).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class TestAnthropicCompat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_chat_roundtrip_and_conversion(self):
        model = AnthropicCompatModel(
            "glm", f"http://127.0.0.1:{self.port}/api/anthropic", "GLM-5.3-Flash", api_key="test-key"
        )
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "policy_lookup",
                    "description": "查询政策",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ]
        msgs = [
            {"role": "system", "content": "SYS"},
            {"role": "user", "content": "hello"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "policy_lookup", "arguments": "{}"}}
                ],
            },
            {"role": "tool", "tool_call_id": "c1", "content": "{\"rules\": []}"},
        ]
        resp = model.chat(msgs, tools)
        self.assertEqual(len(resp.tool_calls), 1)
        self.assertEqual(resp.tool_calls[0].name, "policy_lookup")
        self.assertEqual(resp.tool_calls[0].arguments, {})
        self.assertEqual(resp.usage, {"prompt_tokens": 21, "completion_tokens": 9})
        self.assertEqual(LAST_BODY["_path"], "/api/anthropic/v1/messages")
        self.assertEqual(LAST_BODY["_key"], "test-key")
        self.assertEqual(LAST_BODY["system"], "SYS")
        self.assertEqual(LAST_BODY["model"], "GLM-5.3-Flash")
        self.assertEqual(LAST_BODY["tools"][0]["input_schema"]["type"], "object")
        # assistant tool_use + tool_result 转换
        conv = LAST_BODY["messages"]
        self.assertEqual(conv[0]["role"], "user")
        self.assertEqual(conv[1]["role"], "assistant")
        self.assertEqual(conv[1]["content"][0]["type"], "tool_use")
        self.assertEqual(conv[2]["role"], "user")
        self.assertEqual(conv[2]["content"][0]["type"], "tool_result")
        self.assertEqual(conv[2]["content"][0]["tool_use_id"], "c1")


class TestConverters(unittest.TestCase):
    def test_multiple_tool_results_merged(self):
        msgs = [
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "a", "type": "function", "function": {"name": "x", "arguments": "{}"}},
                {"id": "b", "type": "function", "function": {"name": "y", "arguments": "{\"k\": 1}"}},
            ]},
            {"role": "tool", "tool_call_id": "a", "content": "r1"},
            {"role": "tool", "tool_call_id": "b", "content": "r2"},
        ]
        system, conv = _anthropic_messages(msgs)
        self.assertEqual(system, [])
        self.assertEqual(len(conv), 2)
        self.assertEqual(len(conv[1]["content"]), 2)
        self.assertEqual(conv[1]["content"][1]["tool_use_id"], "b") if False else None
        self.assertEqual(conv[1]["content"][1]["tool_result"] if False else conv[1]["content"][1]["tool_use_id"], "b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
