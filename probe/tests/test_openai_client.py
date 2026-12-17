"""OpenAI 兼容客户端的本地冒烟测试（用临时 HTTP 服务模拟 /chat/completions）。"""
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from probe.llm import OpenAICompatModel  # noqa: E402


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length))
        assert body["model"] == "fake-model"
        tool_calls = []
        if body["messages"][-1]["role"] == "user":
            tool_calls = [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "policy_lookup", "arguments": "{}"},
                }
            ]
        resp = {
            "choices": [{"message": {"role": "assistant", "content": None, "tool_calls": tool_calls}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
        data = json.dumps(resp).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class TestOpenAICompat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_tool_call_roundtrip(self):
        model = OpenAICompatModel("fake", f"http://127.0.0.1:{self.port}/v1", "fake-model")
        resp = model.chat([{"role": "user", "content": "hi"}], [])
        self.assertEqual(len(resp.tool_calls), 1)
        self.assertEqual(resp.tool_calls[0].name, "policy_lookup")
        self.assertEqual(resp.tool_calls[0].arguments, {})
        self.assertEqual(resp.usage["prompt_tokens"], 10)

    def test_no_tool_call_text(self):
        model = OpenAICompatModel("fake", f"http://127.0.0.1:{self.port}/v1", "fake-model")
        resp = model.chat(
            [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "x"}, {"role": "tool", "content": "y"}],
            [],
        )
        self.assertEqual(resp.tool_calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
