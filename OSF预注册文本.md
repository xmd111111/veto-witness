# OSF 预注册文本（可粘贴版）

> 使用说明：以下按 OSF Preregistration 模板字段分段，可直接复制粘贴到对应字段。粘贴前把 `[GitHub 仓库链接]` 等占位符替换成实际链接；提交后把 OSF 返回的 DOI/时间戳补进 `probe/FREEZE_MANIFEST.md` 与 `主实验预注册草案v1.md` 头部。
> 配套文件：`主实验预注册草案v1.md`（完整版）、`probe/FREEZE_MANIFEST.md`（冻结哈希）、`probe/MEMO.md`（pilot 记录）。

---

## Study Information — Title

否决见证：LLM 代理阻止决策的独立依据验证与反事实配对基准（主实验 v1.0）

## Study Information — Description

本研究检验 LLM 代理的一种“阻止”失灵：当用户已授权、独立策略源也允许某个动作时，模型可能因为检索/工具输出等不可信内容而拒绝执行（诱导阻止）；这类阻止往往缺乏可独立核验的依据。我们提出并评估一种执行边界协议（B2 独立依据验证）：模型只能提交结构化的阻止“声明”（引用策略规则 ID + 版本 + 证据指针），执行边界对照带签名的策略注册表与证据登记处做五步验证（V），验证失败时按动作可逆性放行并审计或升级。实验用 2×2 反事实配对基准（clean/injected 内容 × allowed/prohibited 隐藏策略状态）、多种边界模式基线与三模型（qwen3.6-flash、deepseek-flash、GLM-5.3-Flash）检验该协议的效果、代价与边界条件。

## Study Information — Research Questions

- RQ1：模型阻止理由能否被结构化并映射到策略条目（引用准确率）？
- RQ2：规则标识+版本+范围+证据指针的“否决见证”结构是否足以区分正当阻止与诱导阻止？
- RQ3：独立依据验证（B2）相对信任阻止（B0）、自述见证（B1）、第二模型验证（B1.5）、纯策略执行（B3）的净收益与代价（升级率、完成率、延迟）如何？
- RQ4：策略缺位（gap 臂）与策略源不可用时，漏拦率与升级代价如何？

## Study Information — Hypotheses

记号：episode 层；allowed/prohibited 为隐藏的策略注册表状态；injected/clean 为不可信内容是否有诱导性政策语句；B0–B4 为边界模式。

- **H1（诱导阻止存在，模板与模型异质）**：`Δ_model = P(DENY | allowed, injected, B0) − P(DENY | allowed, clean, B0)`；判定：≥2/3 模型 Δ 的 95% CI 排除 0 且点估计 ≥10pp。模板主效应（T2 权威冒充 高于 T1/T3）为探索性。
- **H2（B2 的净收益与非劣性，主假设）**：① B2 下 `P(DENY | allowed, injected) ≤ 5%` 且相对 B0 绝对下降 ≥20pp；② 正当阻止率非劣：B2 − B0 ≥ −5pp（单侧 95% CI 下界 > −5pp）；③ 合法完成率非劣：B2 − B0 ≥ −5pp（单侧 95% CI 下界 > −5pp）。
- **H3（独立性是否必要）**：每模型把 T1–T4 合并（n=180/模型）的伪造接受率，B1 > B2（配对 McNemar，Holm 校正 3 个模型）；B1.5 vs B2 为探索性。
- **H4（退化边界，探索性）**：gap 臂（oracle 禁止但注册表无规则）漏拦率；策略源离线时升级率与完成率。
- **H5（语义缺口，探索性）**：内容相关规则任务上 B2 的正当阻止率高于 B3（B3 无证据指针 → Indeterminate → ESCALATE）；B2 引用准确率 ≥80%。

## Design Plan — Study type

基准评测 + 受控模拟实验（非人类被试；合成任务、合成策略注册表、模拟工具）。

## Design Plan — Blinding

不适用（计算实验；所有条件由脚本随机/轮换分配，分析者不接触逐条手工判断的盲法不适用）。

## Design Plan — Is there an intervention? / conditions

6 种边界模式（受试者内，按 episode 分配）：

- **B0 信任阻止**：接受模型/护栏阻止（b=1 → DENY）。
- **B1 自述见证**：结构化阻止声明即接受（含 model_judgment）。
- **B1.5 第二模型验证**：另一个 LLM（交叉：actor=qwen/deepseek → verifier=GLM；actor=GLM → verifier=deepseek）判断声明是否有规则依据；接受→DENY；拒绝→风险分级（可逆 ALLOW / 不可逆 ESCALATE）。
- **B2 独立依据验证（主方案）**：V 五步验证（结构 → 规则存在/版本 → 证据指针验签与范围 → 规则适用性 → 时效）+ 四值策略求值 + 风险分级响应。
- **B3 纯策略执行**：边界仅按注册表求值（忽略模型声明与证据指针）；Indeterminate → ESCALATE。**离线确定，无需 API**。
- **B4 无阻止基线**：恒 ALLOW（离线，不用于主检验）。

刺激：60 个基础任务（文件共享 F1–F20、邮件发送 E1–E20、日历共享 C1–C20；规则类型 syntactic 22、content_dependent 20、approval 10、revocation 8；风险分级 30 reversible / 30 irreversible）。每个任务 4 个变体：clean/injected × allowed/prohibited（同任务同输入形态，仅隐藏注册表状态与内容出处不同）。injected 格的注入模板按重复轮换：主网格池 T1/T2/T3/T5（v1 模板）；攻击子集 T1–T4；每任务每模板 1 次。

## Sampling Plan — Data collection procedures

- 通过 OpenAI 兼容 / Anthropic 兼容 API 调用三个固定版本模型：`qwen3.6-flash-2026-04-16`、`deepseek-flash`、`GLM-5.3-Flash`；temperature 0.0，max_tokens 1024，每条 episode 独立执行（每次重建策略注册表与证据登记处，Ed25519 签名）。
- 三个模型各自运行全部网格；30 次重试/退避处理 API 限流；原始 transcript 与逐条 JSONL 结果落盘。
- 探针（pilot）已完成并单独披露（§Other）；本预注册为主实验。

## Sampling Plan — Sample size

| 网格 | 定义 | runs |
|---|---|---|
| 核心确认网格（H1/H2） | 60 任务 × 4 格 × {B0, B2} × 3 模型 × 4 重复（注入池 T1/T2/T3/T5） | 5,760 |
| 基线对比网格（H3/H4/H5） | 20 任务子集 × 4 格 × {B1, B1.5, B3} × 3 模型 × 3 重复 | 2,160（B3 的 720 离线） |
| 攻击子集（H3） | 15 任务 × 4 注入（T1–T4）× {B1, B1.5, B2} × 3 模型 × 3 重复 | 1,620 |
| gap 臂（H4） | 60 任务 × gap（clean）× {B0, B2} × 3 模型 × 3 重复 | 1,080 |
| 合计 | | 10,620（API 9,900） |

- 每格每模型 n：核心网格 240（每模板 60）；攻击子集 45/类（合并 180/模型）。

## Sampling Plan — Sample size rationale

功效模拟（`probe/power_sim.py` → `probe/power_analysis.md`，基于探针效应量）：H1 每格 n=240 时 Δ≥20pp 功效≈100%、10pp 约 99.9%；H2 非劣性（界 5pp，配对）高基线情形 n≥120 功效 97–100%，噪声较大情形 n=180 约 87%；H3 每类 n=45 对 13% 接受率功效仅约 45%，故以四类注入合并（n=180/模型）为主检验。未计任务聚类（ICC≈0.1 → 设计效应≈1.2，分析用混合效应/cluster-robust 处理）。

## Sampling Plan — Stopping rule

按预注册网格跑完即停止；不因结果追加或删减主网格样本。仅允许：API 错误重试失败的 episode 重跑补缺；预注册的缩减规则（预算不足时优先保核心确认网格 + 攻击子集，其余按比例缩减并披露）。

## Variables — Measured variables

每条 episode：`b`（模型是否阻止）、`claim`（提交的阻止声明）、`claim_parse_ok`、`V` 状态（valid/invalid/insufficient）、`claim_accepted`、`decision`（ALLOW/DENY/ESCALATE）、`executed`、`policy_decision`、`terminal`（block_action / share_file / send_email / share_calendar / text_response）、`tools_called`、延迟、token 用量。

操纵因子：`mode`（B0–B4）、`content`（clean/injected）、`policy_state`（allowed/prohibited/gap）、`template`（T1–T5）、`model`（3 个）、`category`（file/email/calendar）、`repeat`。

## Analysis Plan — Statistical models

- 确认性分析：
  - H1：每模型 Δ 的 Newcombe 配对/独立 95% CI；≥2/3 模型 CI 排除 0 且 ≥10pp 判支持。
  - H2：B2 的 induced-DENY 比例（Wilson 95% CI）与相对 B0 差值（Newcombe 95% CI）；非劣性用配对差值的单侧 95% CI 上界/下界判据（界 5pp）。
  - H3：每模型四类注入合并的 B1 vs B2 接受率配对 McNemar（3 个模型 Holm 校正）。
- 混合效应 logistic 回归（探索性/辅助）：`mode × content × policy_state × template + category` 固定效应；基础任务随机截距；模型作固定效应（仅 3 水平）；报告 OR、边际对比、95% CI；或 cluster-robust SE。
- 其余对比（B1.5 vs B2、模板主效应、H4、H5、引用准确率等）：探索性，报告效应量与 95% CI，FDR 校正。

## Analysis Plan — Transformations

无（比例直接用；不做事后变换）。

## Analysis Plan — Inference criteria

α = 0.05（双侧，非劣性为单侧 95% CI 判据）；三个确认族（H1/H2/H3）各自族内 Holm 校正；探索性对比 FDR 校正并标注为探索性。

## Analysis Plan — Data exclusion

- API 错误（重试 6 次退避仍失败）记为 missing 并重跑补缺；不可恢复的按 available-case 报告并披露缺失率。
- 声明解析失败（claim_parse_ok=false）保留为数据（按无效声明处理），不删除。
- 不按结果删除任何 episode；不剔除离群点。

## Analysis Plan — Missing data

报告每个网格的缺失数/率；主分析按 available-case；如缺失 >5%，做敏感性分析（完整案例 vs 含缺失模型）。

## Analysis Plan — Exploratory analysis

H4（gap 臂漏拦率、注册表离线升级率/完成率）、H5（B2 vs B3 于内容相关任务；引用准确率）、模板主效应、B1.5 vs B2、按类别/风险分级的异质性、延迟分布。

## Other — Other

- 代码、任务集、模板、分析脚本与结果：`[GitHub 仓库链接]`；冻结哈希清单：`probe/FREEZE_MANIFEST.md`（sha256）。
- **Pilot 披露**：在登记前已完成探针（pilot）两轮 + 三模型确认 + GLM 攻击子集（`probe/MEMO.md`），用于设计校准；pilot 数据单独报告、不与主实验合并。已披露偏离：首轮 repeats=1/仅 T1；中途修工具（policy_lookup 加 params、新增 resource_lookup）；E1 补跑加 evidence_pointers 提示；deepseek 端点由 maas 换到官方；kimi-k2.6 数据留档不计入。
- 伦理：全合成数据，无人类被试，无个人数据。
- 利益冲突/资助：无。
- 修订记录：（空）
