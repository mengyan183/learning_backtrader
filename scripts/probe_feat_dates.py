#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""确认 `run_pipeline` 后 features 的日期（2026-12-21）。

【背景】
  `run_pipeline` 返回 rc=0，但 **stdout 为空** ✗ ⇒ 看不到结果
  要确认：crypto_features.csv / portfolio_features.csv 是否到 **12-18**
         features.csv 的 putcall 是否**没被改坏**

【查什么】
  ① Data/crypto_features.csv：行数 + 最后 5 个日期
  ② Data/portfolio_features.csv：行数 + 最后 5 个日期
  ③ Data/features.csv：最后 5 行（date / putcall / fg_index）
  ④ 每个文件的 mtime（看是不是刚被重写）

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import pandas as pd

    for name in ("crypto_features.csv", "portfolio_features.csv"):
        p = DATA / name
        print("=" * 60)
        print("### %s" % name)
        if not p.is_file():
            print("  ❌ 不存在")
            continue
        d = pd.read_csv(p)
        _dc = d.columns[0]
        print("  rows=%d  cols=%d  mtime=%s"
              % (len(d), len(d.columns),
                 time.strftime("%Y-%m-%d %H:%M:%S",
                               time.localtime(os.path.getmtime(p)))))
        if "date" in d.columns:
            d["date"] = d["date"].astype(str).str[:10]
            print("  last 5 dates: %s" % list(d["date"].tail(5)))
            print("  max date: **%s**" % d["date"].max())
        else:
            print("  cols[:6]: %s" % list(d.columns[:6]))

    p = DATA / "features.csv"
    print("=" * 60)
    print("### features.csv（最后 5 行）")
    if p.is_file():
        d = pd.read_csv(p)
        d["date"] = d["date"].astype(str).str[:10]
        _c = [x for x in ("date", "putcall", "fg_index") if x in d.columns]
        print(d[_c].tail(5).to_string(index=False))
        print("  mtime=%s" % time.strftime(
            "%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(p))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
