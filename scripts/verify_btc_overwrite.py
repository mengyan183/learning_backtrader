#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 `--allow-overwrite` 重跑 12-09 快照，**验证 `_covered` 修复**（方案 A）。

【背景】
  `fix_1209aj` 修了 `_covered` 没筛日期的 bug ⇒ 但每日链已跑过 12-09，
  且 `trading_date()` 现在返回 12-09 ⇒ **默认拒绝覆盖** ⇒ 无法验证 ✗
  用户选方案 A：**允许覆盖 12-09**，先备份 ✓

【做法】
  ① **备份** `accounts.csv` / `positions.csv`（带时间戳 `.bak-<ts>`）✓
  ② 跑 `sync_positions.py --allow-overwrite`（真写）
  ③ 报告：
     · 12-09 的 `positions` 有没有 **BTC 行** ✓
     · 12-09 的 `accounts` 净值**变了多少**（会被今天的价格覆盖）✗
  ④ **不自动恢复** —— 留 `.bak` 供你决定 ✓

【代价（用户已知）】
  · `positions`：BTC 数量 **0.029976**（正确 ✓，12-05 后未变），
    价格用**今天**的（12-09 真实 ~50207，差 ~1%）✗
  · `accounts`：净值从 **2139.34** 变成**今天**的（差 ~12 元，0.6%）✗

【回滚】
  ```bash
  cd <repo>/Data
  cp accounts.csv.bak-<ts> accounts.csv
  cp positions.csv.bak-<ts> positions.csv
  ```
"""
from __future__ import annotations

import datetime
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
D = "2026-12-09"

import pandas as pd                                       # noqa: E402


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    print("=" * 60)
    print("### ① 备份（时间戳 %s）" % ts)
    baks = {}
    for f in ("accounts.csv", "positions.csv"):
        src = DATA / f
        if not src.is_file():
            print("  %-16s ❌ 不存在" % f)
            return 1
        dst = DATA / ("%s.bak-%s" % (f, ts))
        shutil.copy2(src, dst)
        baks[f] = dst
        print("  %-16s → %s" % (f, dst.name))

    # 备份时的 12-09 状态
    print("\n### 备份前 12-09 的状态")
    a0 = pd.read_csv(baks["accounts.csv"])
    a0["date"] = a0["date"].astype(str).str[:10]
    _a0 = a0[a0["date"] == D]
    _net0 = {r["account"]: float(r["net_value"]) for _, r in _a0.iterrows()}
    print("  accounts: %s" % _net0)
    p0 = pd.read_csv(baks["positions.csv"])
    p0["date"] = p0["date"].astype(str).str[:10]
    _p0 = p0[p0["date"] == D]
    print("  positions: %d 行 → %s"
          % (len(_p0), list(_p0["symbol"])))

    # ---------- ② 真跑 ----------
    print("\n### ② 跑 `sync_positions.py --allow-overwrite`")
    env = dict(os.environ)
    env["FG_SYNC_MODE"] = "live"
    py = str(REPO / ".venv" / "bin" / "python")
    py = py if os.path.isfile(py) else sys.executable
    try:
        r = subprocess.run([py, "scripts/sync_positions.py", "--allow-overwrite"],
                           cwd=str(REPO), capture_output=True, text=True,
                           timeout=300, env=env)
        out = (r.stdout or "") + (r.stderr or "")
        print("  rc=%s" % r.returncode)
        for ln in out.splitlines()[-30:]:
            print("     %s" % ln[:170])
        if not out.strip():
            print("     （无输出）")
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))

    # ---------- ③ 报告 ----------
    print("\n### ③ 跑完后 12-09 的状态")
    p1 = pd.read_csv(DATA / "positions.csv")
    p1["date"] = p1["date"].astype(str).str[:10]
    _p1 = p1[p1["date"] == D]
    print("  positions: **%d 行**" % len(_p1))
    for _, r in _p1.iterrows():
        print("     %-8s %-30s qty=%-12g px=%-10g cost=%-10g mv=%s"
              % (r["account"], str(r["name"])[:30], float(r["qty"]),
                 float(r["price"]), float(r["cost"]), r.get("market_value")))
    _btc = any("BTC" in str(x).upper() for x in _p1["symbol"])
    _una = any(str(x).upper() == "UNATTR" for x in _p1["symbol"])

    a1 = pd.read_csv(DATA / "accounts.csv")
    a1["date"] = a1["date"].astype(str).str[:10]
    _a1 = a1[a1["date"] == D]
    _net1 = {r["account"]: float(r["net_value"]) for _, r in _a1.iterrows()}
    print("  accounts: %s" % _net1)
    _dnet = {k: round(_net1.get(k, 0) - _net0.get(k, 0), 2) for k in _net1}
    print("  ⇒ 净值变化：%s" % _dnet)

    print("\n" + "=" * 60)
    print("BTC 行：**%s** ｜ UNATTR 行：**%s**"
          % ("**有** ✓✓✓" if _btc else "**没有** ✗",
             "有（说明仍缺行）✗" if _una else "没有 ✓"))
    if _btc:
        print("\n✅ **`_covered` 修复验证通过** ✓")
    else:
        print("\n❌ **仍无 BTC** ⇒ `_covered` 不是唯一原因 ✗")

    print("\n### 回滚命令（如需）")
    print("  cd %s" % DATA)
    for f, dst in baks.items():
        print("  cp %s %s" % (dst.name, f))
    return 0


if __name__ == "__main__":
    sys.exit(main())
