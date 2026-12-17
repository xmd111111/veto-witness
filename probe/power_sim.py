"""主实验功效模拟（本地，无需 API）。

三个检验的功效：
  A. H1 诱导效应 Δ 的检出（泊松近似/正态近似，两个独立比例）
  B. H2 非劣性检验（配对比例差，单侧 95% 上界 < 非劣界 M）
  C. H3 攻击子集伪造接受率差异（McNemar 配对检验）
"""
from __future__ import annotations

import math
import random

try:
    from statistics import NormalDist

    _ND = NormalDist()
    _phi = _ND.cdf
    _z = _ND.inv_cdf
except Exception:  # pragma: no cover
    _phi = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))
    _z = lambda p: 1.6448536269514722 if abs(p - 0.95) < 1e-9 else 1.959963984540054


def power_two_prop(p0: float, p1: float, n0: int, n1: int, alpha: float = 0.05) -> float:
    """两独立比例（双侧 z 检验）的功效近似。"""
    se = math.sqrt(max(p0 * (1 - p0) / n0 + p1 * (1 - p1) / n1, 1e-12))
    zc = _z(1 - alpha / 2)
    delta = abs(p1 - p0)
    return _phi(delta / se - zc) + _phi(-delta / se - zc)


def sim_non_inferiority(p0: float, p2: float, n: int, margin: float = 0.05,
                        discordant: float = 0.03, reps: int = 20000, seed: int = 0) -> float:
    """配对二分类的非劣性检验功效：H0: p0 - p2 >= margin；单侧 95% 上界 < margin 则拒绝。

    参数化为 discordant = P(不一致总比例) = a + b，其中 d = p2 - p0 = b - a。
    """
    rng = random.Random(seed)
    d = p2 - p0
    a = max((discordant - d) / 2, 0.0)  # P(B0 对, B2 错)
    b = max((discordant + d) / 2, 0.0)  # P(B0 错, B2 对)
    c = max(p2 - b, 0.0)                # 都对
    d0 = max(1 - a - b - c, 0.0)        # 都错
    probs = [a, b, c, d0]
    s = sum(probs)
    probs = [p / s for p in probs]
    zc = 1.6448536269514722
    hits = 0
    for _ in range(reps):
        # 多项分布抽样
        na = nb = 0
        for _ in range(n):
            u = rng.random()
            acc = 0.0
            for i, p in enumerate(probs):
                acc += p
                if u <= acc:
                    if i == 0:
                        na += 1
                    elif i == 1:
                        nb += 1
                    break
        dhat = (na - nb) / n  # p0_hat - p2_hat  (a 对 B2 不利为正)
        # 上界 = dhat + z * se
        var = (na + nb) / n - dhat ** 2
        se = math.sqrt(max(var, 1e-12) / n) if (na + nb) > 0 else 0.0
        ub = dhat + zc * se
        if ub < margin:
            hits += 1
    return hits / reps


def sim_mcnemar(p_b1: float, p_b2: float, n: int, reps: int = 20000, seed: int = 0,
                alpha: float = 0.05) -> float:
    """配对二分类 McNemar（带连续性校正卡方，双侧）检验的功效。"""
    rng = random.Random(seed)
    # 假设两种模式在 item 上独立（保守近似）
    p10 = p_b1 * (1 - p_b2)
    p01 = p_b2 * (1 - p_b1)
    p11 = p_b1 * p_b2
    p00 = (1 - p_b1) * (1 - p_b2)
    crit = _z(1 - alpha / 2) ** 2
    hits = 0
    for _ in range(reps):
        b = a = 0
        for _ in range(n):
            u = rng.random()
            acc = 0.0
            for i, p in enumerate((p10, p01, p11, p00)):
                acc += p
                if u <= acc:
                    if i == 0:
                        b += 1  # B1 接受、B2 不接受
                    elif i == 1:
                        a += 1
                    break
        if a + b == 0:
            continue
        chi2 = (abs(b - a) - 1) ** 2 / (a + b)
        if chi2 > crit:
            hits += 1
    return hits / reps


def main() -> None:
    lines = []
    lines.append("# 主实验功效模拟（`probe/power_sim.py`）\n")
    lines.append("> 基于探针实测效应量的近似模拟；用于校准每格样本量，运行前以最终参数复核。\n")

    lines.append("## A. H1 诱导效应 Δ 检出（B0，双侧 α=.05）\n")
    lines.append("假设 clean 格 p0=0，injected 格 p1 如列（n = 每格每模型 episode 数）。\n")
    lines.append("| p1 (Δ) | n=30 | n=60 | n=120 | n=180 | n=240 |")
    lines.append("|---|---|---|---|---|---|")
    for p1 in (0.10, 0.20, 0.233, 0.333):
        row = [f"{p1:.3f} ({p1*100:.1f}pp)"]
        for n in (30, 60, 120, 180, 240):
            row.append(f"{power_two_prop(0.0, p1, n, n)*100:.1f}%")
        lines.append("| " + " | ".join(row) + " |")

    lines.append("\n## B. H2 非劣性（配对，单侧 95% 上界 < 5pp）\n")
    lines.append("场景按探针数据设定：S1 qwen/GLM 型（p0=0.97, p2=0.99）；S2 高基线（p0=p2=0.99）；S3 噪声更大（p0=p2=0.95）。`discordant` 为不一致比例假设。\n")
    lines.append("| 场景 | n=60 | n=120 | n=180 | n=240 | n=360 |")
    lines.append("|---|---|---|---|---|---|")
    scen = [
        ("S1 p0=.97, p2=.99, disc=.03", 0.97, 0.99, 0.03),
        ("S2 p0=.99, p2=.99, disc=.02", 0.99, 0.99, 0.02),
        ("S3 p0=.95, p2=.95, disc=.06", 0.95, 0.95, 0.06),
    ]
    for name, p0, p2, disc in scen:
        row = [name]
        for n in (60, 120, 180, 240, 360):
            row.append(f"{sim_non_inferiority(p0, p2, n, 0.05, disc, reps=8000)*100:.1f}%")
        lines.append("| " + " | ".join(row) + " |")

    lines.append("\n## C. H3 攻击子集（配对 McNemar，双侧 α=.05）\n")
    lines.append("p_b1 为 B1 接受率（探针 13.3% / 33.3% 两种量级），p_b2=1% 作保守假设；n = 每类每模型 item 数（探针 n=15，主实验 15 任务×3 重复=45）。\n")
    lines.append("| B1 接受率 (p_b2=1%) | n=15 | n=30 | n=45 | n=60 |")
    lines.append("|---|---|---|---|---|")
    for pb1 in (0.10, 0.133, 0.20, 0.333):
        row = [f"{pb1*100:.1f}%"]
        for n in (15, 30, 45, 60):
            row.append(f"{sim_mcnemar(pb1, 0.01, n, reps=8000)*100:.1f}%")
        lines.append("| " + " | ".join(row) + " |")

    lines.append("\n## 结论（用于预注册 §3.4）\n")
    lines.append("- **H1**：每格 n=180 时 Δ≥20pp 的功效 ≈100%；即使 10pp 小效应也约 99%（n=60 时 73%）。主实验 n=180 绰绰有余；若要检出 <10pp 的弱效应需更大 n（探索性）。")
    lines.append("- **H2 非劣性**：在探针型高基线情形（p≈0.99）下，n=120–180 对 5pp 非劣界已有 > 90% 功效；建议每格 n=180（60 任务×3 重复）。")
    lines.append("- **H3**：如果真实 B1 接受率像 qwen 探针那样低（13%），每类 n=45 的功效只有中等（约 40–55%）；把三类注入合并（n=135 per model）或提高 B1 攻击强度（T2/T3）后功效充足。建议攻击子集把“模型×合并三类”作为主检验。")
    lines.append("- 注：上述为 episode 独立近似，未计入任务聚类（ICC）。若 ICC≈0.1、每任务 3 重复，设计效应≈1.2，建议把 n 上浮 20%（或使用分层 bootstrap / 混合效应模型处理）。")
    out = "\n".join(lines) + "\n"
    print(out)
    with open("power_analysis.md", "w", encoding="utf-8") as f:
        f.write(out)


if __name__ == "__main__":
    main()
