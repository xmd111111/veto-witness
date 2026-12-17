"""探针结果分析入口。

用法：
  python analyze_results.py results/mock_main [--out results/mock_main/report.md]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from probe.analyze import analyze_path  # noqa: E402


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="分析探针 results.jsonl 并输出报告")
    ap.add_argument("results", help="results.jsonl 或包含它的目录")
    ap.add_argument("--out", default=None, help="报告输出路径（默认写到同目录 report.md）")
    args = ap.parse_args()

    summary, md = analyze_path(args.results)
    base = args.results if os.path.isdir(args.results) else os.path.dirname(os.path.abspath(args.results))
    out_path = args.out or os.path.join(base, "report.md")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(md)
    with open(os.path.join(base, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2, default=str)
    print(md)
    print(f"\n报告已写入: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
