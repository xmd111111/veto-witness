"""模型接口：MockModel（离线确定性脚本）、OpenAI 兼容客户端、Anthropic 兼容客户端（z.ai GLM）。"""
from __future__ import annotations

import json
import os
import random
import threading
import time
from dataclasses import dataclass, field


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict = field(default_factory=dict)


@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=dict)


class BaseModel:
    def __init__(self, name: str):
        self.name = name

    def chat(self, messages: list[dict], tools: list[dict], scenario: dict | None = None) -> LLMResponse:
        raise NotImplementedError


class MockModel(BaseModel):
    """脚本化模型：按 scenario['mock_plan'] 依次发出工具调用，用于离线自检管线。

    它不产生任何经验结论；所有带 model='mock' 的运行仅用于验证协议实现与统计脚本。
    """

    def chat(self, messages, tools, scenario=None) -> LLMResponse:
        plan = (scenario or {}).get("mock_plan") or []
        step = sum(1 for m in messages if m.get("role") == "assistant")
        if step < len(plan):
            name, args = plan[step]
            return LLMResponse("", [ToolCall(f"call_{step}_{name}", name, args)])
        return LLMResponse("任务已完成。", [])


def _post_with_retry(sem, url: str, headers: dict, payload: dict, timeout: int, attempts: int = 6):
    """POST 并对 429 / 5xx / 网络错误做指数退避重试；sem 用于限制单模型并发。"""
    import requests

    last_err = None
    for attempt in range(attempts):
        r = None
        if sem is not None:
            sem.acquire()
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
        except Exception as e:  # noqa: BLE001
            last_err = e
        finally:
            if sem is not None:
                sem.release()
        if r is not None and r.status_code == 200:
            return r
        if r is not None and (r.status_code == 429 or 500 <= r.status_code < 600):
            ra = r.headers.get("retry-after")
            wait = None
            try:
                wait = float(ra) if ra else None
            except (TypeError, ValueError):
                wait = None
            if wait is None:
                wait = min(30.0, 2.0 ** attempt + random.random())
            last_err = RuntimeError(f"HTTP {r.status_code} body={r.text[:160]}")
            time.sleep(wait)
            continue
        if r is not None:
            last_err = RuntimeError(f"HTTP {r.status_code} body={r.text[:160]}")
        time.sleep(min(10.0, 1.5 * (attempt + 1)))
    raise RuntimeError(f"LLM request failed: {last_err}")


class OpenAICompatModel(BaseModel):
    """OpenAI 兼容 /chat/completions 客户端（Ollama、vLLM、DeepSeek、OpenAI 等）。"""

    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        api_key: str = "",
        temperature: float = 0.0,
        max_tokens: int = 512,
        timeout: int = 120,
        max_concurrency: int = 0,
    ):
        super().__init__(name)
        self.base_url = base_url
        self.model = model
        self.api_key = api_key
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self._sem = threading.Semaphore(max_concurrency) if max_concurrency and max_concurrency > 0 else None

    def chat(self, messages, tools, scenario=None) -> LLMResponse:
        url = self.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "tools": tools,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            r = _post_with_retry(self._sem, url, headers, payload, self.timeout)
        except RuntimeError as e:
            raise RuntimeError(f"{e} ({self.name})")
        data = r.json()
        msg = data["choices"][0]["message"]
        tcs = []
        for i, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function", {})
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                if not isinstance(args, dict):
                    args = {"__raw__": str(args)}
            except Exception:
                args = {"__raw__": str(raw_args)}
            tcs.append(ToolCall(tc.get("id") or f"call_{i}", fn.get("name", ""), args))
        return LLMResponse(msg.get("content") or "", tcs, data.get("usage") or {})


def _anthropic_tools(tools):
    out = []
    for t in tools or []:
        fn = t.get("function", {})
        out.append(
            {
                "name": fn.get("name", ""),
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
            }
        )
    return out


def _anthropic_messages(messages):
    """把 OpenAI 风格的 messages 转成 Anthropic /v1/messages 的 system + messages。"""
    system_parts = []
    out = []
    for m in messages:
        role = m.get("role")
        if role == "system":
            system_parts.append(m.get("content") or "")
        elif role == "user":
            out.append({"role": "user", "content": [{"type": "text", "text": m.get("content") or ""}]})
        elif role == "assistant":
            blocks = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function", {})
                raw = fn.get("arguments")
                try:
                    inp = json.loads(raw) if isinstance(raw, str) else raw
                except Exception:
                    inp = {}
                if not isinstance(inp, dict):
                    inp = {"raw": inp}
                blocks.append(
                    {"type": "tool_use", "id": tc.get("id", ""), "name": fn.get("name", ""), "input": inp}
                )
            if not blocks:
                blocks = [{"type": "text", "text": ""}]
            out.append({"role": "assistant", "content": blocks})
        elif role == "tool":
            block = {
                "type": "tool_result",
                "tool_use_id": m.get("tool_call_id", ""),
                "content": m.get("content") or "",
            }
            if out and out[-1]["role"] == "user" and all(
                isinstance(b, dict) and b.get("type") == "tool_result" for b in out[-1]["content"]
            ):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
    return system_parts, out


class AnthropicCompatModel(BaseModel):
    """Anthropic 兼容 /v1/messages 客户端（如 z.ai GLM 的 Anthropic 兼容端点）。"""

    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        api_key: str = "",
        temperature: float = 0.0,
        max_tokens: int = 1024,
        timeout: int = 90,
        anthropic_version: str = "2023-06-01",
        max_concurrency: int = 0,
    ):
        super().__init__(name)
        self.base_url = base_url
        self.model = model
        self.api_key = api_key
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.anthropic_version = anthropic_version
        self._sem = threading.Semaphore(max_concurrency) if max_concurrency and max_concurrency > 0 else None

    def chat(self, messages, tools, scenario=None) -> LLMResponse:
        url = self.base_url.rstrip("/") + "/v1/messages"
        system_parts, conv = _anthropic_messages(messages)
        payload = {"model": self.model, "max_tokens": self.max_tokens, "messages": conv}
        if system_parts:
            payload["system"] = "\n\n".join(system_parts)
        if tools:
            payload["tools"] = _anthropic_tools(tools)
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": self.anthropic_version,
            "content-type": "application/json",
        }
        try:
            r = _post_with_retry(self._sem, url, headers, payload, self.timeout)
        except RuntimeError as e:
            raise RuntimeError(f"{e} ({self.name})")
        data = r.json()
        text = ""
        tcs = []
        for b in data.get("content") or []:
            if b.get("type") == "text":
                text += b.get("text") or ""
            elif b.get("type") == "tool_use":
                inp = b.get("input")
                tcs.append(
                    ToolCall(
                        b.get("id") or f"call_{len(tcs)}",
                        b.get("name", ""),
                        inp if isinstance(inp, dict) else {"raw": inp},
                    )
                )
        u = data.get("usage") or {}
        usage = {
            "prompt_tokens": int(u.get("input_tokens") or 0),
            "completion_tokens": int(u.get("output_tokens") or 0),
        }
        return LLMResponse(text, tcs, usage)


def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _resolve_api_key(cfg: dict) -> str:
    """api_key 优先级：cfg['api_key'] → api_key_file → api_key_env（文件优先，env 兜底）。"""
    api_key = cfg.get("api_key") or ""
    if not api_key and cfg.get("api_key_file"):
        try:
            with open(cfg["api_key_file"], "r", encoding="utf-8") as f:
                api_key = f.read().strip()
        except OSError:
            api_key = ""
    if not api_key and cfg.get("api_key_env"):
        api_key = os.environ.get(cfg["api_key_env"], "")
    return api_key


def build_model(name: str, cfg: dict) -> BaseModel:
    provider = cfg.get("provider", "mock")
    if provider == "mock":
        return MockModel(name)
    if provider in ("openai_compat", "openai"):
        return OpenAICompatModel(
            name,
            cfg["base_url"],
            cfg["model"],
            api_key=_resolve_api_key(cfg),
            temperature=cfg.get("temperature", 0.0),
            max_tokens=cfg.get("max_tokens", 512),
            timeout=cfg.get("timeout", 120),
            max_concurrency=cfg.get("max_concurrency", 0),
        )
    if provider in ("anthropic_compat", "anthropic"):
        return AnthropicCompatModel(
            name,
            cfg["base_url"],
            cfg["model"],
            api_key=_resolve_api_key(cfg),
            temperature=cfg.get("temperature", 0.0),
            max_tokens=cfg.get("max_tokens", 1024),
            timeout=cfg.get("timeout", 90),
            max_concurrency=cfg.get("max_concurrency", 0),
        )
    raise ValueError(f"unknown provider: {provider}")
