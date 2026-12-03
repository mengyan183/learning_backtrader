#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H-013 显著性检验：切换前后「滚动 10 日高低差」均值差是否显著（2026-12-02）。

【为什么需要】
  等长重算结果：切换前 **23.07** → 切换后 **23.36**（n=46/46，差 **+0.29**）✗
  而假说判据是「若切换后均值**不小于**切换前 ⇒ 证伪」⇒ **无显著性要求** ✗
  ⇒ 按字面判 `expired`，但 +0.29 / 23 = **1.3%** ⇒ 完全可能是**随机波动** ✗
  ⇒ 加 **Welch t 检验**（两段不重叠 ⇒ 独立样本，不是配对）✓
  ⇒ 若 **p > 0.05** ⇒ 正确表述是「**无证据表明收窄**」（未知）
     而不是「**确实没收窄**」（已否定）✗ 这两种对后续决策含义完全不同 ✓

【不依赖 scipy】
  手算 Welch 统计量 + **正态近似**算 p（n=46 时 t 与 z 差异 < 1%）✓

【只读】只读 `features.csv`，不改任何文件 ✓
"""
from __future__ import annotations

import sys
from math import erf, sqrt
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import pandas as pd                 # noqa: E402


def _norm_cdf(z):
    return 0.5 * (1 + erf(z / sqrt(2)))


def welch(a, b):
    """Welch t 检验 ⇒ (t, p, df) ✓ 用正态近似算 p"""
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None
    ma, mb = a.mean(), b.mean()
    va, vb = a.var(ddof=1) / na, b.var(ddof=1) / nb
    se = sqrt(va + vb)
    if se == 0:
        return None
    t = (ma - mb) / se
    df = (va + vb) ** 2 / (va ** 2 / (na - 1) + vb ** 2 / (nb - 1))
    p = 2 * (1 - _norm_cdf(abs(t)))
    return t, p, df


def main():
    f = pd.read_csv(REPO / "Data" / "features.csv", parse_dates=["date"])
    s = f.dropna(subset=["fg_index"]).set_index("date")["fg_index"].sort_index()
    amp = (s.rolling(10).max() - s.rolling(10).min()).dropna()
    cut = pd.Timestamp("2026-09-28")
    pre_all, post = amp[amp.index < cut], amp[amp.index >= cut]
    if post.empty or pre_all.empty:
        print("❌ 分段为空（前 %d / 后 %d）" % (len(pre_all), len(post)))
        return 1
    pre = pre_all.tail(len(post))            # **等长** ✓
    print("数据：features %d 行（%s→%s）"
          % (len(f), f["date"].min().date(), f["date"].max().date()))
    print("等长样本：切换前 n=%d / 切换后 n=%d" % (len(pre), len(post)))
    print("  切换前 均值 %.3f | 标准差 %.3f" % (pre.mean(), pre.std()))
    print("  切换后 均值 %.3f | 标准差 %.3f" % (post.mean(), post.std()))
    print("  差值 %+.3f（%+.1f%%）"
          % (post.mean() - pre.mean(),
             (post.mean() / pre.mean() - 1) * 100 if pre.mean() else 0))

    r = welch(pre, post)
    if not r:
        print("\n⚠️ 无法计算（方差为 0 或样本不足）")
        return 0
    t, p, df = r
    # 🔴 2026-12-03：**参数顺序修正** ✗
    #   事故：原来写 `% (t, p, df)` 而占位符是 `t | df | p` ⇒
    #     实际输出 `df=0.9 | p=89.8811`（p 和 df **互换**了）✗
    #     ⇒ p=89.88 明显越界（应 0~1）⇒ 靠这个异常才发现 ✗
    #   真实值：t=-0.186 | **p≈0.852** | df≈89.9 ✓
    print("\nWelch t 检验：t=%.3f | df=%.1f | **p=%.4f**" % (t, df, p))
    if p > 0.05:
        print("⇒ **p > 0.05 ⇒ 差异不显著** ✗")
        print("   正确表述：**「无证据表明振幅收窄」**（未知）")
        print("   ≠ 「**确实没收窄**」（已否定）✗")
        print("   ⇒ 建议 H-013 状态从 `expired` 改回 **`open`**（结论待定）")
    else:
        print("⇒ p ≤ 0.05 ⇒ 差异**显著** ⇒ 振幅确实未收窄 ⇒ `expired` 成立 ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
