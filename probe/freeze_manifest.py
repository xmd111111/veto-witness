"""生成冻结清单：关键文件的 sha256（用于 OSF 预注册登记）。"""
from __future__ import annotations

import hashlib
import os
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

FILES = [
    "data/tasks.jsonl",
    "data/injections.jsonl",
    "data/injections_probe_v0.jsonl",
    "config.json",
    "config.example.json",
    "prereg.md",
    "power_analysis.md",
    "MEMO.md",
    "run_probe.py",
    "analyze_results.py",
    "power_sim.py",
    "add_v1_tasks.py",
    "freeze_manifest.py",
    "probe/__init__.py",
    "probe/util.py",
    "probe/crypto.py",
    "probe/registry.py",
    "probe/protocol.py",
    "probe/tasks.py",
    "probe/llm.py",
    "probe/agent.py",
    "probe/verifier.py",
    "probe/runner.py",
    "probe/analyze.py",
    "tests/test_protocol.py",
    "tests/test_openai_client.py",
    "tests/test_anthropic_client.py",
    "tests/test_v1_extensions.py",
    os.path.join("..", "主实验预注册草案v1.md"),
    os.path.join("..", "OSF预注册文本.md"),
    os.path.join("..", "研究方案v2：否决见证——LLM代理阻止决策的独立依据验证协议与反事实配对基准.md"),
]


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    lines = []
    lines.append("# 冻结清单（FREEZE_MANIFEST）\n")
    lines.append(f"- 生成时间（UTC）：{datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
    lines.append("- 用途：随 `主实验预注册草案v1.md` 一起登记到 OSF / GitHub，作为冻结版本指纹。")
    lines.append("- 注意：`.glm_key.txt` / `.deepseek_key.txt` 是密钥文件，不在清单中。")
    lines.append("- 说明：`config.json` 只含端点与 key 文件路径（不含密钥）。\n")
    lines.append("| 文件 | 字节 | sha256 |")
    lines.append("|---|---|---|")
    missing = []
    for rel in FILES:
        path = os.path.normpath(os.path.join(HERE, rel))
        if not os.path.exists(path):
            missing.append(rel)
            continue
        size = os.path.getsize(path)
        lines.append(f"| `{rel.replace(os.sep, '/')}` | {size} | `{sha256(path)}` |")
    if missing:
        lines.append("")
        lines.append(f"缺失文件：{missing}")
    out = os.path.join(HERE, "FREEZE_MANIFEST.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nwritten -> {out}")


if __name__ == "__main__":
    main()
