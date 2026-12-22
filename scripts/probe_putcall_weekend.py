#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 PUT-CALL 在周末是否出现**预期外断档**（2026-12-22）。

【背景】
  `fetch_putcall.scan_recent` 会**跳过周末**（`cursor.weekday() >= 5`）✓
  ⇒ `putcall_daily_latest.csv` / `putcall.csv` 没有周六/周日行 ✓（正常）
  用户要确认：**周末过后（周一）PUT-CALL 会不会断档/滞后异常** ✗

【查什么】
  ① `putcall.csv`：行数、范围、**周末行数**、最近 12 行
  ② `putcall_daily_latest.csv`：最近 12 行（周末行？）
  ③ `features.csv` 的 `putcall` 列最近 20 行（**有没有 NaN**）
  ④ 对最近 30 个 features 日期：`putcall.csv` 有没有**同一天**的行？
     没有的话 ⇒ 滞后几天（trading days）
  ⑤ `prices.csv` 有、`putcall.csv` 没有的日期（2026 年）⇒ **意外缺口**
  ⑥ `features` 的 `putcall` 连续相等的段（ffill 痕迹）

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

    pc = pd.read_csv(DATA / "raw" / "putcall.csv")
    pc["date"] = pd.to_datetime(pc["date"].astype(str).str[:10])
    print("=" * 60)
    print("### ① putcall.csv")
    print("  rows=%d  %s → %s"
          % (len(pc), pc["date"].min().date(), pc["date"].max().date()))
    _wd = pc["date"].dt.weekday
    print("  周末行（Sat/Sun）：**%d**" % int((_wd >= 5).sum()))
    print("  最近 12 行:")
    print(pc.tail(12)[["date", "total_ratio"]].to_string(index=False))

    print("\n" + "=" * 60)
    print("### ② putcall_daily_latest.csv")
    lt = DATA / "raw" / "putcall_daily_latest.csv"
    if lt.is_file():
        dl = pd.read_csv(lt)
        dl["date"] = pd.to_datetime(dl["date"].astype(str).str[:10])
        print("  rows=%d  %s → %s"
              % (len(dl), dl["date"].min().date(), dl["date"].max().date()))
        print("  周末行：**%d**" % int((dl["date"].dt.weekday >= 5).sum()))
        print(dl.tail(12)[["date", "total_ratio"]].to_string(index=False))

    print("\n" + "=" * 60)
    print("### ③ features.csv 的 putcall 最近 20 行")
    f = pd.read_csv(DATA / "features.csv")
    f["date"] = f["date"].astype(str).str[:10]
    _c = [x for x in ("date", "putcall", "fg_index") if x in f.columns]
    print(f[_c].tail(20).to_string(index=False))
    if "putcall" in f.columns:
        print("  NaN 行数（最近 60 行）：%d"
              % int(f["putcall"].tail(60).isna().sum()))

    print("\n" + "=" * 60)
    print("### ④ 最近 30 个 features 日期：putcall.csv 有没有同天行")
    _pcd = set(pc["date"].dt.strftime("%Y-%m-%d"))
    _last = f["date"].tail(30).tolist()
    _miss = [d for d in _last if d not in _pcd]
    print("  最近 30 天里 putcall.csv 缺同天行的：**%d**" % len(_miss))
    for d in _miss:
        print("   ", d, pd.Timestamp(d).strftime("%a"))

    print("\n" + "=" * 60)
    print("### ⑤ prices 有、putcall 没有的日期（2026 年）")
    px = pd.read_csv(DATA / "raw" / "prices.csv")
    px["date"] = pd.to_datetime(px["date"].astype(str).str[:10])
    _pd = set(px["date"].dt.strftime("%Y-%m-%d"))
    _pcd2 = set(pc["date"].dt.strftime("%Y-%m-%d"))
    _gap = sorted(d for d in _pd if d >= "2026-01-01" and d not in _pcd2)
    print("  **%d** 天：%s" % (len(_gap), _gap[:20]))
    for d in _gap[:20]:
        print("   ", d, pd.Timestamp(d).strftime("%a"))

    print("\n" + "=" * 60)
    print("### ⑥ features putcall 连续相等的段（最近 60 行）")
    _s = f[["date", "putcall"]].tail(60).reset_index(drop=True)
    _same = _s["putcall"].eq(_s["putcall"].shift())
    _runs = []
    _start = None
    for i, eq in enumerate(_same):
        if eq and _start is None:
            _start = i - 1
        if not eq and _start is not None:
            _runs.append((_s.loc[_start, "date"], _s.loc[i - 1, "date"],
                          i - _start))
            _start = None
    if _start is not None:
        _runs.append((_s.loc[_start, "date"], _s.loc[len(_s) - 1, "date"],
                      len(_s) - _start))
    for a, b, n in _runs:
        print("   %s → %s  **%d 天相同**" % (a, b, n))
    return 0


if __name__ == "__main__":
    sys.exit(main())
