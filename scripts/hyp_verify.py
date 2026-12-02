#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 Mac 上的真实数据复核 H-001~H-004 的结论（2026-12-02）。

【为什么下发】
  `Data/positions.csv` / `Data/accounts.csv` **被 .gitignore 忽略** ✗
  ⇒ `origin/main` 里没有 ⇒ Windows 侧只有 1 天旧副本 ✗
  ⇒ 无法本地复核 ⇒ 必须读 Mac 上的完整数据 ✓

【复核什么】
  · **数据可用性**：日期范围 / 唯一日期数 / 是否**连续**（决定 H-008/009 是否真不足）
  · **H-001**：AXTX+CRCG 市值序列（**剔除加仓**）+ ρ(d市值, d净值)
  · **H-002**：cash<0 天数占比 + **当前值**（判断是否已过时）
  · **H-003**：杠杆产品 vs BTC 的日均绝对收益（区间 09-17~10-01）
  · **H-004**：09-22 vs 最新日 的浮亏合计

【只读】只读 CSV，不改任何数据 ✓
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import pandas as pd          # noqa: E402

DATA = REPO / "Data"


def _load():
    p = pd.read_csv(DATA / "positions.csv", parse_dates=["date"])
    a = pd.read_csv(DATA / "accounts.csv", parse_dates=["date"])
    return p, a


def main():
    p, a = _load()

    # ============ ① 数据可用性 ============
    print("### ① 数据可用性")
    for nm, d in (("positions", p), ("accounts", a)):
        ds = sorted(d["date"].dt.date.unique())
        print("  %-10s %d 行 | %s → %s | **%d 个唯一日**"
              % (nm, len(d), ds[0], ds[-1], len(ds)))
    ds = sorted(a["date"].dt.date.unique())
    # 连续性：相邻日期差 ≤ 4 天（容忍周末+假日）视为连续
    gaps = [(ds[i + 1] - ds[i]).days for i in range(len(ds) - 1)]
    big = [g for g in gaps if g > 4]
    print("  相邻间隔 > 4 天的次数：**%d**（0 ⇒ 连续；>0 ⇒ 有断档）" % len(big))
    if big:
        print("     最大间隔 **%d 天**" % max(big))
    print("  ⇒ H-008 判据「需 ≥40」：%d %s 40"
          % (len(ds), ">=" if len(ds) >= 40 else "<"))
    print("  ⇒ H-009 判据「需 ≥10」：%d %s 10"
          % (len(ds), ">=" if len(ds) >= 10 else "<"))

    # ============ ② H-001 ============
    print("\n### ② H-001（AXTX+CRCG 拖累）")
    tgt = p[p["symbol"].astype(str).isin(["AXTX", "CRCG"])]
    if tgt.empty:
        print("  ⚠️ positions 里没有 AXTX/CRCG")
    else:
        piv = tgt.pivot_table(index="date", columns="symbol",
                              values="market_value", aggfunc="sum").sort_index()
        qty0 = tgt.sort_values("date").groupby("symbol")["qty"].first()
        px = tgt.pivot_table(index="date", columns="symbol",
                             values="price", aggfunc="mean").sort_index()
        # **剔除加仓**：用「初始持仓量 × 当日价」⇒ 只反映价格变化 ✓
        adj = px.mul(qty0, axis=1).sum(axis=1)
        raw = piv.sum(axis=1)
        print("  市值(原始) %s → %s  **%+.1f%%**"
              % (format(raw.iloc[0], ",.2f"), format(raw.iloc[-1], ",.2f"),
                 (raw.iloc[-1] / raw.iloc[0] - 1) * 100))
        print("  市值(**剔加仓**) %s → %s  **%+.1f%%**"
              % (format(adj.iloc[0], ",.2f"), format(adj.iloc[-1], ",.2f"),
                 (adj.iloc[-1] / adj.iloc[0] - 1) * 100))
        # ρ(d市值, d净值)
        net = a.groupby("date")["net_value"].sum().sort_index()
        d_mv = raw.pct_change(fill_method=None).dropna()
        d_net = net.pct_change(fill_method=None).dropna()
        j = d_mv.to_frame("mv").join(d_net.to_frame("net"), how="inner")
        if len(j) >= 5:
            rho = j["mv"].corr(j["net"])
            print("  ρ(d市值, d净值) = **%.3f**（%d 个观测）⇒ 判据 ρ≤0.3 %s"
                  % (rho, len(j), "触发" if rho <= 0.3 else "**不触发**"))
        else:
            print("  ⚠️ 可比日数仅 %d（<5）⇒ 无法算 ρ" % len(j))

    # ============ ③ H-002 ============
    print("\n### ③ H-002（负现金持续）")
    st = a[a["account"].astype(str).str.contains("stock", case=False)]
    if st.empty:
        st = a
    tot = len(st)
    neg = int((st["cash"] < 0).sum())
    print("  股票账户 %d 天中 cash<0 **%d 天（%.0f%%）**"
          % (tot, neg, neg / tot * 100 if tot else 0))
    print("  **最新一天**（%s）cash = **%s**"
          % (st["date"].max().date(),
             format(st.sort_values("date")["cash"].iloc[-1], ",.2f")))
    last10 = st.sort_values("date").tail(10)
    print("  近 10 天 cash<0 的天数：**%d**"
          % int((last10["cash"] < 0).sum()))

    # ============ ④ H-003 ============
    print("\n### ④ H-003（杠杆产品波动 > BTC）")
    p2 = p.copy()
    p2["ret"] = p2.groupby("symbol")["price"].pct_change(fill_method=None)
    w = p2[(p2["date"] >= "2026-09-17") & (p2["date"] <= "2026-10-01")]
    g = w.groupby("symbol")["ret"].apply(lambda s: s.abs().mean())
    g = g.dropna().sort_values(ascending=False)
    for s, v in g.items():
        print("  %-6s |日收益|均值 = %.4f" % (s, v))
    if "BTC" in g.index or "BTC-USDT" in g.index:
        b = g.get("BTC", g.get("BTC-USDT"))
        hi = [s for s, v in g.items() if v > b and s not in ("BTC", "BTC-USDT")]
        print("  ⇒ 波动高于 BTC 的：**%d 个**（共 %d 个非 BTC 标的）"
              % (len(hi), len([s for s in g.index if s not in ("BTC", "BTC-USDT")])))
    print("  观测天数：**%d**（09-17~10-01）" % w["date"].nunique())

    # ============ ⑤ H-004 ============
    print("\n### ⑤ H-004（浮亏扩大）")
    p3 = p.copy()
    p3["unrl"] = p3["qty"] * (p3["price"] - p3["cost"])
    u = p3.groupby("date")["unrl"].sum().sort_index()
    d0 = u.index[0]
    print("  %s 浮亏 = **%s**" % (d0.date(), format(u.iloc[0], ",.2f")))
    print("  %s 浮亏 = **%s**" % (u.index[-1].date(), format(u.iloc[-1], ",.2f")))
    print("  ⇒ %s（%+.2f）"
          % ("**扩大**" if u.iloc[-1] < u.iloc[0] else "缩小",
             u.iloc[-1] - u.iloc[0]))

    print("\n" + "=" * 50)
    print("复核完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
