#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探 CBOE 的 `daily_options` JSON 对 2019-2023 是否有数据（2026-12-23）。

【为什么】
  想补 `putcall.csv` 的 **2019-10-07 → 2023-12-29**（1066 天）空洞
  ⇒ 唯一的数据源是 `fetch_putcall.fetch_day(d)`：
     `https://cdn.cboe.com/data/us/options/market_statistics/daily/{d}_daily_options`
  ⚠️ 但该 endpoint 可能只覆盖 2024 起（`putcall_daily_1.csv` 从 2024-01-02 开始 ✗）

【查什么】
  对 6 个日期（含已知好的对照）调 `fetch_day` + `parse_row`：
    · 2019-10-07（空洞第一天）
    · 2020-01-02
    · 2021-06-01
    · 2022-06-01
    · 2023-12-29（空洞最后一天）
    · 2024-01-02（已知有数据，对照）
    · 2026-12-18（已知有数据，对照）
  打印每个：能否取到 + 解析出的 total_ratio

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import fetch_putcall as fp

    dates = [date(2019, 10, 7), date(2020, 1, 2), date(2021, 6, 1),
             date(2022, 6, 1), date(2023, 12, 29),
             date(2024, 1, 2), date(2026, 12, 18)]
    for d in dates:
        try:
            body = fp.fetch_day(d)
            if body is None:
                print("  %s  ❌ None（404/403/无 ratios）" % d)
                continue
            row = fp.parse_row(d, body)
            if row is None:
                print("  %s  ⚠️ body 有但 parse_row=None" % d)
                continue
            print("  %s  ✅ total_ratio=%.2f  index=%.2f  equity=%.2f"
                  % (d, row.get("total_ratio") or -1,
                     row.get("index_ratio") or -1,
                     row.get("equity_ratio") or -1))
        except Exception as e:                            # noqa: BLE001
            print("  %s  ❌ %s: %s" % (d, type(e).__name__, str(e)[:120]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
