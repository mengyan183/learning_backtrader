#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""H-008 / H-009 回归（2026-12-02，数据在 Mac）。

【为什么现在能跑】
  2026-12-02 复核确认：`positions.csv` / `accounts.csv` **46 个唯一日**
  （仅 1 处 9 天断档）⇒ **满足** H-008「≥40」与 H-009「≥10」的判据 ✗
  原来标 `verifying`（样本不足）是**流程误判** ⇒ 已改 `open` ✓

【H-008】
  假说：2 倍及以上杠杆标的**市值占比**越高 ⇒ 累计盈亏**日变动**越大
  方法：OLS 回归 `|Δunrealized| ~ lev_ratio`
  判据：斜率 ≤ 0 或 R² < 0.10 ⇒ **不成立**

【H-009】
  假说：单标的占比 **>28%** 后，T+10 负收益概率高于占比 **<20%** 时
  方法：两比例 z 检验（不依赖 scipy，用 `erf` 算正态 CDF）
  判据：高占比组 ≤ 低占比组，或 **p > 0.05** ⇒ **不成立**

【两个必须遵守的口径】
  ① `accounts.unrealized_pnl` **不可信**（17/17 天不一致，15 天恒报 0）
     ⇒ 一律用 `positions.csv` **自算** `qty × (price - cost)` ✓
  ② 日期口径 **2026-10-20 切换**（Mac 本地日 → 美东交易日）
     ⇒ 分段报告「切换前 / 切换后 / 全部」✓

【只读】只读 CSV，不改任何数据 ✓
"""
from __future__ import annotations

import sys
from math import erf, sqrt
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import numpy as np                  # noqa: E402
import pandas as pd                 # noqa: E402

from fg_system import position_plan as pp       # noqa: E402

DATA = REPO / "Data"
SWITCH = pd.Timestamp("2026-10-20")             # 日期口径切换点 ✓


def _norm_cdf(z):
    return 0.5 * (1 + erf(z / sqrt(2)))


def _ols(x, y):
    """一元 OLS ⇒ (斜率, 截距, R², 斜率 p 值, n) ✓"""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    n = len(x)
    if n < 3:
        return None
    xm, ym = x.mean(), y.mean()
    sxx = ((x - xm) ** 2).sum()
    if sxx == 0:
        return None
    b = ((x - xm) * (y - ym)).sum() / sxx
    a = ym - b * xm
    resid = y - (a + b * x)
    sse = (resid ** 2).sum()
    sst = ((y - ym) ** 2).sum()
    r2 = 1 - sse / sst if sst else 0.0
    # 斜率标准误（自由度 n-2）
    if n > 2 and sse > 0:
        se = sqrt(sse / (n - 2) / sxx)
        t = b / se if se else 0.0
        # 用正态近似算双侧 p（n≈45 时 t 与 z 差异很小）✓
        p = 2 * (1 - _norm_cdf(abs(t)))
    else:
        p = 1.0
    return b, a, r2, p, n


def _load():
    p = pd.read_csv(DATA / "positions.csv", parse_dates=["date"])
    p["unrl"] = p["qty"] * (p["price"] - p["cost"])
    p["lev"] = p["symbol"].map(lambda s: pp.leverage_of(s))
    return p


def h008(p):
    print("### H-008（杠杆占比 vs 累计盈亏日波动）")
    print("  判据：斜率 ≤ 0 或 R² < 0.10 ⇒ 不成立")

    def _run(sub, label):
        d = sub.groupby("date").agg(
            mv=("market_value", "sum"), unrl=("unrl", "sum")).sort_index()
        lev = sub[sub["lev"] > 1].groupby("date")["market_value"].sum()
        d["lev_mv"] = lev.reindex(d.index).fillna(0.0)
        d["ratio"] = d["lev_mv"] / d["mv"]
        d["d_unrl"] = d["unrl"].diff().abs()
        d = d.dropna()
        r = _ols(d["ratio"], d["d_unrl"])
        if not r:
            print("  %-8s 样本不足（n=%d）✗" % (label, len(d)))
            return
        b, _a, r2, pv, n = r
        verdict = ("**不成立**" if (b <= 0 or r2 < 0.10) else "**成立**")
        print("  %-8s n=%-3d 斜率=%+.1f R²=%.3f p=%.3f ⇒ %s"
              % (label, n, b, r2, pv, verdict))

    _run(p, "全部")
    _run(p[p["date"] < SWITCH], "切换前")
    _run(p[p["date"] >= SWITCH], "切换后")


def h009(p):
    print("\n### H-009（占比 >28% 的 T+10 负收益概率）")
    print("  判据：高组 ≤ 低组，或 p > 0.05 ⇒ 不成立")
    days = sorted(p["date"].unique())
    idx = {d: i for i, d in enumerate(days)}
    rows = []
    for d, g in p.groupby("date"):
        tot = g["market_value"].sum()
        if not tot:
            continue
        i = idx[d]
        if i + 10 >= len(days):
            continue                       # 没有 T+10 ✓
        d10 = days[i + 10]
        for _, r in g.iterrows():
            share = r["market_value"] / tot
            fut = p[(p["date"] == d10) & (p["symbol"] == r["symbol"])]
            if fut.empty or not r["price"]:
                continue
            ret10 = float(fut["price"].iloc[0]) / float(r["price"]) - 1
            rows.append((d, r["symbol"], share, ret10))
    if not rows:
        print("  ⚠️ 无可用样本")
        return
    df = pd.DataFrame(rows, columns=["date", "symbol", "share", "ret10"])
    hi = df[df["share"] > 0.28]
    lo = df[df["share"] < 0.20]
    if not len(hi) or not len(lo):
        print("  ⚠️ 分组为空：高组 %d / 低组 %d" % (len(hi), len(lo)))
        return
    ph = (hi["ret10"] < 0).mean()
    pl = (lo["ret10"] < 0).mean()
    nh, nl = len(hi), len(lo)
    pp_ = (hi["ret10"].lt(0).sum() + lo["ret10"].lt(0).sum()) / (nh + nl)
    se = sqrt(pp_ * (1 - pp_) * (1 / nh + 1 / nl)) if 0 < pp_ < 1 else 0
    z = (ph - pl) / se if se else 0.0
    pval = 2 * (1 - _norm_cdf(abs(z)))
    verdict = ("**不成立**" if (ph <= pl or pval > 0.05) else "**成立**")
    print("  高组(>28%%) n=%-3d 负收益占比 **%.1f%%**" % (nh, ph * 100))
    print("  低组(<20%%) n=%-3d 负收益占比 **%.1f%%**" % (nl, pl * 100))
    print("  差值 %+.1fpp | z=%.2f | p=%.3f ⇒ %s"
          % ((ph - pl) * 100, z, pval, verdict))


def main():
    p = _load()
    ds = sorted(p["date"].dt.date.unique())
    print("数据：%s → %s，**%d 个唯一日**（H-008 需≥40 ✓ / H-009 需≥10 ✓）\n"
          % (ds[0], ds[-1], len(ds)))
    h008(p)
    h009(p)
    print("\n" + "=" * 46)
    print("⚠️ 日期口径 %s 切换 ⇒ 「全部」段跨切换点，结论以分段为准 ✓"
          % SWITCH.date())
    return 0


if __name__ == "__main__":
    sys.exit(main())
