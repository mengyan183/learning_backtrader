#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复核 H-009 的 falsified + 查 PUT-CALL 的 ratio→分位（2026-12-16）。

【① H-009 的 falsified 复核】
  12-15 输出：`[H-009] 跳过（当前状态 falsified，不再自动复检）`
  我的实现（`check_h009`）：
    · 高占比组 `ratio > 0.28`、低占比组 `ratio < 0.20`
    · `fwd10 = price[t+10]/price[t] − 1`
    · 两比例 z 检验
    · 判据：高占比组负收益率 ≤ 低占比组，或 p > 0.05 ⇒ falsified
  ⚠️ 需要看：**样本数 n**、**p 值**、**两组负收益率**
    ⇒ 如果 n 只有 5-6 条 ⇒ 统计功效很低 ⇒ p > 0.05 是必然 ✗
    ⇒ 那 falsified 可能是**样本不足的假阴性** ✗

【② PUT-CALL 的 ratio→分位】
  简报：
    12-14: `PUT-CALL 37.8 恐惧(T-1)〔12-11〕（ratio 0.91）`
    12-15: `PUT-CALL 37.7 恐惧(T-1)〔12-14〕（ratio 1.01）`
  ⇒ ratio 涨 0.10 ⇒ 分位只跌 0.1 ✗
  ⚠️ 而 `putcall` 因子 = `1 - pct`（逆向）
    ⇒ ratio 涨 ⇒ 分位应该**跌** ✓
    ⇒ 但跌 0.1 太少 ✗
  ⚠️ 需要看：
    · `putcall_daily_latest.csv` 的 12-11~12-15 的 `total_ratio`
    · `features.csv` 的 `putcall` 列（12-11~12-15）
    · `_factor_source_dates` 返回的 `putcall` 日期
    · `_putcall_ratio` 返回的值
    · 两者是不是**同一天**

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import importlib.util as u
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

    # ---------- ① H-009 ----------
    print("=" * 60)
    print("### ① H-009 复核")
    try:
        spec = u.spec_from_file_location(
            "ev", str(REPO / "scripts" / "evolve_verify.py"))
        ev = u.module_from_spec(spec)
        spec.loader.exec_module(ev)
        r = ev.check_h009()
        print("  check_h009() ⇒ %s" % r)

        # 手工复现一遍，看 n 和 p
        acc = ev._accounts()
        if "account" in acc.columns:
            acc = acc[acc["account"] == "stock"]
        acc = acc[["date", "net_value"]].dropna().sort_values("date")
        pos = ev._positions()
        if "account" in pos.columns:
            pos = pos[pos["account"] == "stock"]
        pos = pos.copy()
        for c in ("market_value", "price"):
            pos[c] = pd.to_numeric(pos[c], errors="coerce")
        df = pos.merge(acc, on="date", how="inner")
        df = df[df["net_value"] > 0]
        df["ratio"] = df["market_value"] / df["net_value"]
        df = df.dropna(subset=["ratio", "price"])
        df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
        df["fwd10"] = (df.groupby("symbol")["price"].shift(-10)
                       / df["price"] - 1.0)
        df = df.dropna(subset=["fwd10"])
        hi = df[df["ratio"] > 0.28]
        lo = df[df["ratio"] < 0.20]
        print("\n  样本：高占比组 **%d** 条 / 低占比组 **%d** 条"
              % (len(hi), len(lo)))
        print("  高占比组负收益率：**%.1f%%**"
              % (float((hi["fwd10"] < 0).mean()) * 100 if len(hi) else 0))
        print("  低占比组负收益率：**%.1f%%**"
              % (float((lo["fwd10"] < 0).mean()) * 100 if len(lo) else 0))
        print("\n  高占比组明细（symbol, date, ratio, fwd10）：")
        for _, x in hi.head(12).iterrows():
            print("     %-6s %s ratio=%.3f fwd10=%.4f"
                  % (x["symbol"], str(x["date"])[:10], x["ratio"], x["fwd10"]))
        print("\n  低占比组明细：")
        for _, x in lo.head(12).iterrows():
            print("     %-6s %s ratio=%.3f fwd10=%.4f"
                  % (x["symbol"], str(x["date"])[:10], x["ratio"], x["fwd10"]))
    except Exception as e:                              # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))

    # ---------- ② PUT-CALL ----------
    print("\n" + "=" * 60)
    print("### ② PUT-CALL 的 ratio → 分位")
    _p = DATA / "raw" / "putcall_daily_latest.csv"
    if _p.is_file():
        d = pd.read_csv(_p)
        d["date"] = d["date"].astype(str).str[:10]
        print("  `putcall_daily_latest.csv`：%d 行 | 日期 %s → %s"
              % (len(d), d["date"].min(), d["date"].max()))
        print("  最后 6 行：")
        _c = [x for x in ("date", "total_ratio", "index_ratio",
                          "equity_ratio") if x in d.columns]
        print(d[_c].tail(6).to_string(index=False))
    else:
        print("  ❌ 不存在")

    _f = DATA / "features.csv"
    if _f.is_file():
        d = pd.read_csv(_f)
        d["date"] = d["date"].astype(str).str[:10]
        _c = [x for x in ("date", "putcall") if x in d.columns]
        if len(_c) == 2:
            print("\n  `features.csv` 的 putcall（最后 8 行）：")
            print(d[_c].tail(8).to_string(index=False))
        else:
            print("\n  ⚠️ features.csv 无 putcall 列")

    # ---------- ③ 直接调两个函数 ----------
    print("\n" + "=" * 60)
    print("### ③ 直接调 `_factor_source_dates` / `_putcall_ratio`")
    try:
        spec = u.spec_from_file_location(
            "ir", str(REPO / "scripts" / "invest_research.py"))
        ir = u.module_from_spec(spec)
        spec.loader.exec_module(ir)
        _f = DATA / "features.csv"
        _main = pd.read_csv(_f)["date"].astype(str).str[:10].max() \
            if _f.is_file() else None
        print("  main_date = **%s**" % _main)
        _sd = ir._factor_source_dates(_main)
        print("  _factor_source_dates ⇒ %s" % _sd)
        print("  _putcall_ratio(%s) ⇒ **%s**"
              % (_main, ir._putcall_ratio(_main)))
        if _sd.get("putcall"):
            print("  _putcall_ratio(%s) ⇒ **%s**"
                  % (_sd["putcall"], ir._putcall_ratio(_sd["putcall"])))
    except Exception as e:                              # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
