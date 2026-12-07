#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 `positions.csv` 的 12-04 快照是否缺 BTC 行 + OKX 最近成交（2026-12-07）。

【回答两个问题】
  ① **`positions.csv` 的 2026-12-04 快照到底有没有 BTC 行** ✗
     —— 一直从简报推断「没有」，但**没读过文件** ✓
     若**有** ⇒ 「未归因719」的文案「持仓缺行」就是**指错方向** ✗
     若**没有** ⇒ 修复方向正确 ✓
  ② **OKX 最近成交**（`/trade/fills-history`）——
     为「补记 BTC 那笔买入」提供真实数据 ✓

【另查】
  ③ `accounts.csv` 的 12-04 行（净值 / cash / note）
  ④ `positions.csv` 的日期分布（确认 12-04 是最后一天）

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
from __future__ import annotations

import importlib.util as u
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import pandas as pd                                       # noqa: E402

DATA = REPO / "Data"
D04 = "2026-12-04"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    # ---------- ① positions.csv ----------
    print("=" * 60)
    print("### ① `positions.csv` 的 %s" % D04)
    p = DATA / "positions.csv"
    if not p.is_file():
        print("  ❌ 文件不存在")
    else:
        d = pd.read_csv(p)
        d["date"] = d["date"].astype(str).str[:10]
        print("  总行数 %d | 日期范围 %s → %s | 唯一日 **%d**"
              % (len(d), d["date"].min(), d["date"].max(), d["date"].nunique()))
        print("  最后 4 个日期：%s"
              % ", ".join(sorted(d["date"].unique())[-4:]))
        cur = d[d["date"] == D04]
        print("\n  **%s 共 %d 行**：" % (D04, len(cur)))
        for _, r in cur.iterrows():
            print("     %-10s %-34s qty=%-12g px=%-10g cost=%-10g mv=%s"
                  % (r["account"], str(r["name"])[:34], float(r["qty"]),
                     float(r["price"]), float(r["cost"]),
                     r.get("market_value")))
        has_btc = any("BTC" in str(x).upper() for x in cur["symbol"])
        print("\n  ⇒ **有没有 BTC 行：%s** %s"
              % ("**有** ✓" if has_btc else "**没有** ✗",
                 "" if has_btc else "（「未归因」文案方向正确 ✓）"))

    # ---------- ③ accounts.csv ----------
    print("\n### ③ `accounts.csv` 的 %s" % D04)
    a = DATA / "accounts.csv"
    if not a.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(a)
        d["date"] = d["date"].astype(str).str[:10]
        cur = d[d["date"] == D04]
        for _, r in cur.iterrows():
            print("     %-8s 净值=%-10s cash=%-10s mv=%s"
                  % (r["account"], r["net_value"], r.get("cash"),
                     r.get("securities_mv")))
            note = str(r.get("note") or "")
            if note:
                print("        note: %s" % note[:90])

    # ---------- ② OKX 最近成交 ----------
    print("\n### ② OKX `/trade/fills-history` 最近成交")
    try:
        spec = u.spec_from_file_location(
            "sp", str(REPO / "scripts" / "sync_positions.py"))
        sp = u.module_from_spec(spec)
        spec.loader.exec_module(sp)
    except Exception as e:                                # noqa: BLE001
        print("  ⚠️ 无法加载 sync_positions：%s" % str(e)[:100])
        return 0
    creds = sp._okx_creds()
    if not creds:
        print("  ❌ 凭据不存在 ⇒ 无法查成交")
        return 0
    from datetime import datetime, timedelta, timezone
    since = datetime(2026, 12, 3, tzinfo=timezone.utc)
    rows = []
    for it in ("SPOT", "MARGIN", "SWAP"):
        try:
            r = sp._okx_request(
                creds, "/api/v5/trade/fills-history?instType=%s&limit=50" % it)
        except Exception as e:                            # noqa: BLE001
            print("  %-6s ❌ %s" % (it, str(e)[:80]))
            continue
        data = r.get("data") or []
        print("  %-6s code=%s | 条数 %d" % (it, r.get("code"), len(data)))
        for f in data:
            ts = f.get("ts")
            try:
                dt = datetime.fromtimestamp(int(ts) / 1000, tz=timezone.utc)
            except (TypeError, ValueError):
                continue
            if dt < since:
                continue
            rows.append((dt.astimezone(timezone(timedelta(hours=8)))
                         .strftime("%Y-%m-%d %H:%M"),
                         f.get("instId"), f.get("side"),
                         f.get("fillSz"), f.get("fillPx")))
    print("\n  ⇒ 12-03 之后成交 **%d** 条：" % len(rows))
    for t, inst, side, sz, px in sorted(rows):
        print("     %s  %-14s %-4s sz=%-12s px=%s" % (t, inst, side, sz, px))
    return 0


if __name__ == "__main__":
    sys.exit(main())
