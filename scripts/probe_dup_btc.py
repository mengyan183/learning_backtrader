#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 BTC 重复行（2026-12-21）。

【现象】
  12-18 简报：
    `🔻 BTC ... 现价 **45557.3** ... 浮盈亏 -58.09 (-4.08%)`
    `🔻 BTC ... 现价 **46344.9** ... 浮盈亏 -34.48 (-2.42%)`
    `账户明细: ... **币2755** / 现金634｜⚠️ **未归因-1366**（持仓缺行）`
  ⇒ **同一天两个 BTC 行** ✗

【查什么】
  ① positions.csv 的 crypto 行（date >= 12-14）：
     date, symbol, qty, price, cost, market_value
  ② 重复检测：groupby(date, symbol) 计数 > 1
  ③ accounts.csv 的 crypto 行（date >= 12-14）
  ④ features.csv 的 vix / putcall / fg_index（12-16 起）
  ⑤ putcall_daily_latest.csv 最后 6 行（看 ratio 0.74）
  ⑥ vix.csv 最后 6 行

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import pandas as pd

    print("=" * 60)
    print("### ① positions.csv 的 crypto 行（date >= 12-14）")
    p = DATA / "positions.csv"
    if not p.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(p)
        d["date"] = d["date"].astype(str).str[:10]
        _c = d[d["account"].astype(str) == "crypto"] \
            if "account" in d.columns else d
        _cols = [x for x in ("date", "symbol", "qty", "price", "cost",
                             "market_value") if x in d.columns]
        print(_c[_c["date"] >= "2026-12-14"][_cols]
              .sort_values(["date", "symbol"]).to_string(index=False))

        print("\n### ② 重复检测 groupby(date, symbol)")
        _g = d.groupby(["date", "symbol"]).size()
        _dup = _g[_g > 1]
        print("  重复组数：**%d**" % len(_dup))
        if len(_dup):
            print(_dup.to_string())

    print("\n" + "=" * 60)
    print("### ③ accounts.csv 的 crypto 行（date >= 12-14）")
    a = DATA / "accounts.csv"
    if a.is_file():
        d = pd.read_csv(a)
        d["date"] = d["date"].astype(str).str[:10]
        _c = d[d["account"].astype(str) == "crypto"] \
            if "account" in d.columns else d
        _cols = [x for x in ("date", "account", "net_value", "cash",
                             "day_pnl", "market_value") if x in d.columns]
        print(_c[_c["date"] >= "2026-12-14"][_cols].to_string(index=False))

    print("\n" + "=" * 60)
    print("### ④ features.csv（12-16 起）")
    f = DATA / "features.csv"
    if f.is_file():
        d = pd.read_csv(f)
        d["date"] = d["date"].astype(str).str[:10]
        _cols = [x for x in ("date", "vix", "term", "price", "breadth",
                             "fed", "putcall", "fg_index") if x in d.columns]
        print(d[_cols][d["date"] >= "2026-12-16"].to_string(index=False))

    print("\n" + "=" * 60)
    print("### ⑤ putcall_daily_latest.csv 最后 6 行")
    pc = DATA / "raw" / "putcall_daily_latest.csv"
    if pc.is_file():
        d = pd.read_csv(pc)
        d["date"] = d["date"].astype(str).str[:10]
        print(d.tail(6).to_string(index=False))

    print("\n### ⑥ vix.csv 最后 6 行")
    vx = DATA / "raw" / "vix.csv"
    if vx.is_file():
        d = pd.read_csv(vx)
        d["date"] = d["date"].astype(str).str[:10]
        print(d.tail(6).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
