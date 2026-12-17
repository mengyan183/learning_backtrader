#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 features.csv 重建后六因子列（2026-12-17）。

【现象】
  rebuild（run_pipeline）后 fg_index 变了：
    12-14: 19.5（简报）→ **16.83**  ⇒ 降 2.67 ✗
    12-15: 16.1（简报）→ **13.06**  ⇒ 降 3.04 ✗
    12-16: 15.1（简报）→ **14.67**  ⇒ 降 0.43 ✓（putcall 0.10×3.84=0.38）
  ⇒ 12-16 的降幅与 putcall 权重吻合 ✓
  ⇒ 12-14/15 降了 2.7~3.0 ✗ ⇒ **别的因子也变了** ✗

【查什么】
  ① features.csv 的六因子列（vix/term/price/breadth/fed/putcall）
     12-10~12-16
  ② 与 12-16 简报的六因子对比：
     VIX 10.8 / TERM 10.2 / PRICE 8.6 / BREADTH 34.0 / FED 23.0 / PUT-CALL 11.2
  ③ 与 12-15 简报的六因子对比：
     VIX 7.8 / TERM 11.0 / PRICE 4.7 / BREADTH 33.9 / FED 23.0 / PUT-CALL 37.7
  ④ 与 12-14 简报的六因子对比：
     VIX 14.8 / TERM 12.3 / PRICE 4.9 / BREADTH 43.1 / FED 23.0 / PUT-CALL 37.8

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

    f = DATA / "features.csv"
    if not f.is_file():
        print("❌ features.csv 不存在")
        return 1
    d = pd.read_csv(f)
    d["date"] = d["date"].astype(str).str[:10]
    cols = ["date"] + [c for c in ("vix", "term", "price", "breadth",
                                   "fed", "putcall", "fg_index", "zone")
                       if c in d.columns]
    print("### features.csv 的六因子（12-10 起）")
    print(d[cols][d["date"] >= "2026-12-10"].to_string(index=False))

    print("\n### 与简报对比（12-16 简报：VIX 10.8 / TERM 10.2 / PRICE 8.6 / "
          "BREADTH 34.0 / FED 23.0 / PUT-CALL 11.2）")
    print("### 12-15 简报：VIX 7.8 / TERM 11.0 / PRICE 4.7 / BREADTH 33.9 / "
          "FED 23.0 / PUT-CALL 37.7")
    print("### 12-14 简报：VIX 14.8 / TERM 12.3 / PRICE 4.9 / BREADTH 43.1 / "
          "FED 23.0 / PUT-CALL 37.8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
