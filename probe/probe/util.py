"""通用工具函数：规范化 JSON、哈希、时间、JSONL 读写。"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import secrets


def canonical_json(obj) -> str:
    """稳定序列化：排序键、紧凑分隔符、保留中文。"""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_run_id(prefix: str = "r") -> str:
    return f"{prefix}_{secrets.token_hex(4)}"


def append_jsonl(path: str, obj: dict) -> None:
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def read_jsonl(path: str) -> list[dict]:
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)
