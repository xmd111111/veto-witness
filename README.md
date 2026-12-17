# 否决见证（Veto Witness）— 主实验 v1.0

**题目**：否决见证：LLM 代理阻止决策的独立依据验证与反事实配对基准

本仓库包含研究方案、预注册、基准与代码、运行结果与统计分析。

## 目录

- `研究方案v2：否决见证——...md` — 研究方案 v2（形式化、假设、工作包）
- `主实验预注册草案v1.md` / `OSF预注册文本.md` — 主实验预注册（冻结候选 v1.0）
- `探针实验清单：3周去风险pilot.md` — 3 周去风险探针清单
- `probe/` — 实现与数据
  - `probe/protocol.py` — 四值策略求值、V 五步验证、B0–B4 决策（Decide）
  - `probe/verifier.py` — B1.5 第二模型验证器
  - `probe/runner.py` / `run_probe.py` — 运行器（2×2 主网格、攻击子集、gap 臂、B1.5 交叉验证）
  - `probe/analyze.py` / `analyze_results.py` — 单目录报告
  - `analyze_main_v1.py` — 三模型全量分析（H1–H5）
  - `data/tasks.jsonl` — 60 个基础任务（文件/邮件/日历各 20）
  - `data/injections.jsonl` — 注入模板 v1（T1–T5）
  - `data/injections_probe_v0.jsonl` — 探针 v0 模板（归档）
  - `power_sim.py` / `power_analysis.md` — 功效模拟
  - `FREEZE_MANIFEST.md` — 关键文件 sha256 清单
  - `MEMO.md` — 探针 + 主实验记录与偏离披露
  - `results/` — 运行结果与报告
    - `MAIN_V1_ANALYSIS.md` / `MAIN_V1_SUMMARY.json` — **主实验全量分析**
    - `main_core/` — 核心确认网格（60 任务 × 4 格 × {B0,B2} × 3 模型 × 4 重复 = 5,760）
    - `main_baseline_final/` — 基线网格 B1 + B1.5（1,440）
    - `main_baseline_b15_fixed/` — 修复验证器后的 B1.5（720，canonical）
    - `main_attack/` — 攻击子集（15 任务 × T1–T4 × {B1,B1.5,B2} × 3 模型 × 3 重复 = 1,620）
    - `main_gap/` — gap 臂（60 任务 × {B0,B2} × 3 模型 × 3 重复 = 1,080）
    - `main_baseline/` — 含旧版 B1.5 行（obsolete，仅审计）
    - 探针/试运行目录：`flash_*`, `conf_*`, `patch_*`, `main_pilot_*`, `smoke_api` 等

## 复现

```bash
cd probe
python -m unittest discover -s tests          # 36 tests
python analyze_main_v1.py                    # 生成 results/MAIN_V1_ANALYSIS.md
```

API key 不包含在仓库中（`.qwen_key.txt` / `.deepseek_key.txt` / `.glm_key.txt` 已 gitignore）。

## 模型（主实验）

- `qwen3.6-flash-2026-04-16`（`https://maas.qianwenaiapi.com/compatible-mode/v1`）
- `deepseek-flash`（`https://api.deepseek.com`，/models name：DeepSeek-V4.1-Flash）
- `GLM-5.3-Flash`（`https://api.z.ai/api/anthropic`，Anthropic 兼容）

## 状态

见 `probe/MEMO.md`（§15–§17）与 `results/MAIN_V1_ANALYSIS.md`。
