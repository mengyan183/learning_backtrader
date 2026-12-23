#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证补完 putcall 空洞 + 重建 features 后的效果（2026-12-23）。

【背景】
  `putcall_daily_gap.csv` 1066 行已补（2019-10-07 → 2023-12-29）✓
  `putcall.csv` 重建为 5064 条（2006-11-01 → 2026-12-21）✓
  `run_pipeline` 重建了 features.csv ✓

【查什么】
  ① putcall.csv：行数 / 范围 / 2020-2023 的日期是否连续
  ② features.csv：**关键日期的 putcall**（补前 vs 补后）
       · 空洞期：2020-06-30、2021-06-30、2022-06-30、2023-06-30
       · 空洞后：2024-01-02、2025-01-02、2026-01-02、2026-10-12
       · 最近：12-18、12-21、12-22
  ③ features.csv 的 fg_index / zone 最近 8 行
  ④ putcall 的 min / max / mean（全历史）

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
    _g = pc["date"].diff().dt.days
    print("  gap>4 天数：%d（空洞是否已无）" % int((_g > 4).sum()))
    _yrs = pc[(pc["date"] >= "2020-01-01") & (pc["date"] <= "2023-12-31")]
    print("  2020-2023 行数：**%d**" % len(_yrs))

    f = pd.read_csv(DATA / "features.csv")
    f["date"] = f["date"].astype(str).str[:10]
    print("\n" + "=" * 60)
    print("### ② features.csv 关键日期的 putcall")
    for d in ("2020-06-30", "2021-06-30", "2022-06-30", "2023-06-30",
              "2024-01-02", "2025-01-02", "2026-01-02", "2026-10-12",
              "2026-12-18", "2026-12-21", "2026-12-22"):
        r = f[f["date"] == d]
        if len(r):
            print("  %s  putcall=%.3f  fg_index=%.2f"
                  % (d, float(r["putcall"].iloc[0]),
                     float(r["fg_index"].iloc[0])))
        else:
            print("  %s  (no row)" % d)

    print("\n" + "=" * 60)
    print("### ③ features.csv 最近 8 行")
    _c = [x for x in ("date", "putcall", "fg_index", "zone",
                      "target_position") if x in f.columns]
    print(f[_c].tail(8).to_string(index=False))

    print("\n" + "=" * 60)
    print("### ④ putcall 全历史统计")
    print("  min=%.2f  max=%.2f  mean=%.2f  NaN=%d"
          % (f["putcall"].min(), f["putcall"].max(),
             f["putcall"].mean(), int(f["putcall"].isna().sum())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
