#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 VIX 因子 10.8 → 41.4（+30.6）的原因（2026-12-18）。

【现象】
  12-16 简报：`VIX 10.8 极度恐惧(T-1)〔12-15〕`
  12-17 简报：`VIX **41.4** 中性(T-1)〔12-16〕`  ⇒ **+30.6** ✗

【因子定义】（`fg_system/factors/vix.py`）
    vix = wide[("VIX","close")]
    chg5 = vix.ffill().pct_change(5, fill_method=None)
    level_pct = rolling_pct(vix, 756)       # (x <= x[-1]).mean()
    chg_pct   = rolling_pct(chg5, 756)
    composite = 0.7*level_pct + 0.3*chg_pct
    score     = 100 * (1 - composite)

【查什么】
  ① `Data/raw/vix.csv` 最近 12 行（date, close）
  ② `Data/raw/vix3m.csv` 最近 6 行
  ③ 用 rolling_pct 重算 12-14/15/16 的 level_pct / chg_pct / score
     ⇒ 看是否 = features 的 vix 列
  ④ `features.csv` 的 vix 列 12-10~12-17
  ⑤ 如果重算对不上 ⇒ 说明源数据/窗口变了

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "Data" / "raw"
DATA = REPO / "Data"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import pandas as pd

    print("=" * 60)
    print("### ① `vix.csv` 最近 12 行")
    p = RAW / "vix.csv"
    if not p.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(p)
        print("  列：%s | %d 行" % (list(d.columns)[:6], len(d)))
        print(d.tail(12).to_string(index=False))

    print("\n### ② `vix3m.csv` 最近 6 行")
    p3 = RAW / "vix3m.csv"
    if p3.is_file():
        d3 = pd.read_csv(p3)
        print(d3.tail(6).to_string(index=False))

    print("\n" + "=" * 60)
    print("### ③ 重算 VIX 因子（rolling_pct 756）")
    if p.is_file():
        d = pd.read_csv(p)
        d["date"] = d["date"].astype(str).str[:10]
        d["close"] = pd.to_numeric(d["close"], errors="coerce")
        s = d.dropna(subset=["close"]).set_index("date")["close"].sort_index()

        def _rpct(series, window=756):
            return series.rolling(window, min_periods=window).apply(
                lambda x: (x <= x[-1]).mean(), raw=True)

        chg5 = s.ffill().pct_change(5, fill_method=None)
        lp = _rpct(s)
        cp = _rpct(chg5)
        comp = 0.7 * lp + 0.3 * cp
        score = 100 * (1 - comp)
        print("  %-12s %10s %10s %10s %10s %10s"
              % ("date", "vix", "level%", "chg5%", "chg%", "score"))
        for _d in s.index[-8:]:
            print("  %-12s %10.2f %10.1f %10.2f %10.1f %10.2f"
                  % (_d, s.loc[_d], lp.loc[_d] * 100,
                     chg5.loc[_d] * 100, cp.loc[_d] * 100,
                     score.loc[_d]))

    print("\n" + "=" * 60)
    print("### ④ `features.csv` 的 vix 列（12-10 起）")
    f = DATA / "features.csv"
    if f.is_file():
        d = pd.read_csv(f)
        d["date"] = d["date"].astype(str).str[:10]
        _c = [c for c in ("date", "vix", "term", "price", "breadth", "fed",
                          "putcall", "fg_index") if c in d.columns]
        print(d[_c][d["date"] >= "2026-12-10"].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
