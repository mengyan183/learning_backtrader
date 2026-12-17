#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 PUT-CALL 分位从 37.7 → 11.2 的原因（2026-12-17）。

【现象】
  12-16 的简报：
    `PUT-CALL **11.2** 极度恐惧(T-1)〔12-15〕（ratio **1.04**）`
  12-15 的简报：
    `PUT-CALL **37.7** 恐惧(T-1)〔12-14〕（ratio **1.01**）`
  ⇒ ratio 1.01 → 1.04（+0.03）⇒ 分位 **37.7 → 11.2**（-26.5）✗
  ⇒ **极端敏感** ✗

【查什么】
  ① `putcall_daily_latest.csv` 的最后 6 行（看 12-15 的 total_ratio）
  ② `features.csv` 的 putcall 列（12-10~12-16）
  ③ 用 756 日窗口重算 12-15 的 `1 - pct`，看是不是 11.2
  ④ 对比「12-15 简报」和「12-16 简报」里 12-15 的分位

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
    print("### ① `putcall_daily_latest.csv` 最后 8 行")
    p = DATA / "raw" / "putcall_daily_latest.csv"
    if not p.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(p)
        d["date"] = d["date"].astype(str).str[:10]
        _c = [x for x in ("date", "total_ratio") if x in d.columns]
        print(d[_c].tail(8).to_string(index=False))

    print("\n### ② `features.csv` 的 putcall（12-10 起）")
    f = DATA / "features.csv"
    if f.is_file():
        d = pd.read_csv(f)
        d["date"] = d["date"].astype(str).str[:10]
        if "putcall" in d.columns:
            print(d[["date", "putcall"]][d["date"] >= "2026-12-10"]
                  .to_string(index=False))

    print("\n### ③ 用 756 日窗口重算 12-15 的 `1 - pct`")
    if p.is_file():
        d = pd.read_csv(p)
        d["date"] = d["date"].astype(str).str[:10]
        d["total_ratio"] = pd.to_numeric(d["total_ratio"], errors="coerce")
        s = d.set_index("date")["total_ratio"].dropna()
        if len(s):
            print("  源文件日期数：**%d**（%s → %s）"
                  % (len(s), s.index.min(), s.index.max()))
            _t = s.tail(756)
            print("  最近 756 行范围：%s → %s"
                  % (_t.index.min(), _t.index.max()))
            for _d in ("2026-12-14", "2026-12-15"):
                if _d in s.index:
                    _v = s.loc[_d]
                    _pct = float((_t <= _v).mean()) * 100
                    print("     %s  ratio=**%.2f**  pct=**%.1f%%**  1-pct=**%.1f**"
                          % (_d, _v, _pct, 100 - _pct))
    return 0


if __name__ == "__main__":
    sys.exit(main())
