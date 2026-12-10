#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""**立刻**验证 `_covered` 修复后快照是否有 BTC 行（不等明天）。

【为什么】
  `fix_1209aj` 修了 `_covered` 没筛日期的 bug ⇒ 但只有**每日链真跑一次**
  才能验证。用户要求**现在**就验，不等 12-11 早上。

【做法】
  ① 打印 `trading_date()` —— 决定会写哪一天 ✓
     · 返回 12-09（已存在）⇒ `sync_positions` 会**拒绝覆盖** ⇒ 无害但无效果
     · 返回 12-10（新日期）⇒ **会写** ✓
  ② **真跑** `sync_positions.py`（`FG_SYNC_MODE=live`）
  ③ 查 `positions.csv` **最新日期**的 crypto 行（有 BTC 吗？）
  ④ 查 `accounts.csv` 最新行
  ⑤ 查 `/tmp/fg_daily.log` 里**本次新产生**的 `[okx]` 行

【安全性】
  · 如果 `trading_date()` 返回已存在的日期 ⇒ 脚本**自己会拒绝** ✓ 不改任何东西
  · 如果返回新日期 ⇒ 写入的是**本来明天早上也会写**的那一天 ✓ 无副作用
  · **不删除、不覆盖历史** ✓
"""
from __future__ import annotations

import importlib.util as u
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import pandas as pd                                       # noqa: E402

SP = REPO / "scripts" / "sync_positions.py"
DATA = REPO / "Data"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    print("=" * 60)
    print("### ① `trading_date()` 现在返回哪天")
    try:
        spec = u.spec_from_file_location("sp", str(SP))
        sp = u.module_from_spec(spec)
        spec.loader.exec_module(sp)
        d = sp.trading_date()
        print("  ⇒ **%s**" % d)
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))
        return 1

    # 看该日是否已存在
    p = DATA / "positions.csv"
    if p.is_file():
        _pd = pd.read_csv(p)
        _pd["date"] = _pd["date"].astype(str).str[:10]
        _exists = ( _pd["date"] == d).any()
        print("  该日快照**是否已存在**：**%s**"
              % ("是 ⇒ 会拒绝覆盖（无害）" if _exists else "否 ⇒ 会写入 ✓"))
        print("  当前最新日期：%s" % _pd["date"].max())

    # ---------- ② 真跑 ----------
    print("\n### ② 真跑 `sync_positions.py`")
    env = dict(os.environ)
    env["FG_SYNC_MODE"] = "live"
    py = str(REPO / ".venv" / "bin" / "python")
    py = py if os.path.isfile(py) else sys.executable
    try:
        r = subprocess.run([py, "scripts/sync_positions.py"], cwd=str(REPO),
                           capture_output=True, text=True, timeout=300, env=env)
        out = (r.stdout or "") + (r.stderr or "")
        print("  rc=%s" % r.returncode)
        for ln in out.splitlines()[-30:]:
            print("     %s" % ln[:170])
        if not out.strip():
            print("     （无输出）")
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))

    # ---------- ③ 查结果 ----------
    print("\n### ③ `positions.csv` 最新日期的 crypto 行")
    if not p.is_file():
        print("  ❌ 不存在")
        return 0
    dd = pd.read_csv(p)
    dd["date"] = dd["date"].astype(str).str[:10]
    latest = dd["date"].max()
    cur = dd[dd["date"] == latest]
    print("  最新日期 **%s**（共 %d 行）" % (latest, len(cur)))
    for _, r in cur.iterrows():
        print("     %-8s %-30s qty=%-12g mv=%s"
              % (r["account"], str(r["name"])[:30], float(r["qty"]),
                 r.get("market_value")))
    _btc = any("BTC" in str(x).upper() for x in cur["symbol"])
    _una = any(str(x).upper() == "UNATTR" for x in cur["symbol"])
    print("\n  ⇒ BTC 行：**%s** ｜ UNATTR 行：**%s**"
          % ("**有** ✓✓✓" if _btc else "**没有** ✗",
             "有（说明仍缺行）" if _una else "没有 ✓"))

    # ---------- ④ accounts ----------
    print("\n### ④ `accounts.csv` 最新日期")
    a = DATA / "accounts.csv"
    if a.is_file():
        ad = pd.read_csv(a)
        ad["date"] = ad["date"].astype(str).str[:10]
        for _, r in ad[ad["date"] == ad["date"].max()].iterrows():
            print("     %-8s 净值=%-10s cash=%-10s"
                  % (r["account"], r["net_value"], r.get("cash")))

    # ---------- ⑤ 日志 ----------
    print("\n### ⑤ `/tmp/fg_daily.log` 最近的 `[okx]` 行")
    log = Path("/tmp/fg_daily.log")
    if log.is_file():
        txt = log.read_text(encoding="utf-8", errors="replace")
        lines = [x for x in txt.splitlines() if "[okx]" in x]
        for x in lines[-6:]:
            print("     %s" % x[:170])
    else:
        print("  （无日志文件）")

    print("\n" + "=" * 60)
    if _btc:
        print("✅ **验证通过** —— `_covered` 修复生效，快照有 BTC 行 ✓")
    else:
        print("❌ **仍无 BTC** —— 需继续查（`_covered` 不是唯一原因）✗")
    return 0


if __name__ == "__main__":
    sys.exit(main())
