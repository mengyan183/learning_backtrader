#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 H-004 为什么是 falsified（2026-12-16）。

【现象】
  `evolve_verify.py` 的 `check_h004()`：
    ```python
    pos = _positions()
    if "account" in pos.columns:
        pos = pos[pos["account"] == "stock"]
    ...
    d0, d1 = dates[0], dates[-1]
    p0, p1 = pnl_by_date[d0], pnl_by_date[d1]
    falsified = abs(p1) <= abs(p0)
    ```

  12-15 的假说输出：`[H-004] 跳过（当前状态 falsified，不再自动复检）` ✗

  但简报显示：
    `YINN 浮亏 -1412.84 (-33.55%)`
  而 09-22 是 `-1033.40`
  ⇒ `abs(-1412.84) <= abs(-1033.40)` = **False** ⇒ 应该 **adopted** ✗
  ⇒ 但结果是 **falsified** ✗ **矛盾** ✗

【查什么】
  ① `positions.csv` 里 `account == "stock"` 的**最新日期** + 那天的浮亏
  ② 逐日 `pnl_by_date`（前 3 天 + 后 3 天）
  ③ **`cost` 是否等于 `price`**（如果 `sync_futu` 把 cost 写成 price ⇒ 浮亏 = 0 ✗）
  ④ 直接调用 `check_h004()` 看返回什么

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

    p = DATA / "positions.csv"
    if not p.is_file():
        print("❌ positions.csv 不存在")
        return 1
    d = pd.read_csv(p)
    d["date"] = d["date"].astype(str).str[:10]
    print("=" * 60)
    print("### ① positions.csv 概况")
    print("  总 %d 行 | 日期 %s → %s"
          % (len(d), d["date"].min(), d["date"].max()))
    if "account" in d.columns:
        print("  account 分布：%s" % d["account"].value_counts().to_dict())

    # ---------- ② stock 逐日浮亏 ----------
    print("\n### ② stock 账户的逐日浮亏（前后各 3 天）")
    _s = d[d["account"] == "stock"] if "account" in d.columns else d
    _s = _s.copy()
    for c in ("qty", "price", "cost"):
        _s[c] = pd.to_numeric(_s[c], errors="coerce")
    _s["pnl"] = _s["qty"] * (_s["price"] - _s["cost"])
    _g = _s.groupby("date")["pnl"].sum().sort_index()
    print("  日期数：**%d**" % len(_g))
    print("  前 3 天：")
    for k, v in list(_g.items())[:3]:
        print("     %s  pnl=**%.2f**" % (k, v))
    print("  后 3 天：")
    for k, v in list(_g.items())[-3:]:
        print("     %s  pnl=**%.2f**" % (k, v))

    # ---------- ③ cost == price 检查 ----------
    print("\n### ③ 最新日期的 stock 行（看 cost vs price）")
    _last = _g.index[-1]
    _rows = _s[_s["date"] == _last]
    for _, r in _rows.iterrows():
        print("     %s %-6s qty=%-8g price=%-10s cost=%-10s pnl=%.2f"
              % (_last, r.get("symbol"), float(r.get("qty") or 0),
                 r.get("price"), r.get("cost"),
                 float(r.get("pnl") or 0)))

    # ---------- ④ 直接调 check_h004 ----------
    print("\n### ④ 直接调 `check_h004()`")
    try:
        spec = u.spec_from_file_location(
            "ev", str(REPO / "scripts" / "evolve_verify.py"))
        ev = u.module_from_spec(spec)
        spec.loader.exec_module(ev)
        r = ev.check_h004()
        print("  ⇒ %s" % r)
    except Exception as e:                              # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
