#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 `sync_okx` 修好后 BTC 行是否真会回来（2026-12-07）。

【为什么不用直接跑 `sync_positions.py`】
  它会**写** `accounts.csv` / `positions.csv`，而且当日快照已存在 ⇒
  要么被 `--allow-overwrite` 拦、要么**覆盖 12-04 的历史快照** ✗
  ⇒ 所以这里**只调 `sync_okx()` 拿返回值**，**不写任何文件** ✓

【真跑，不是模拟】
  `sync_okx(accounts, positions, date)` 是 `sync_positions.py` 的**原函数**，
  内部照常调 OKX `/account/balance` + `/account/positions`，
  照常走「杠杆仓位 → 现货追加」两段逻辑 ✓
  只是传进去的是**空 DataFrame**、拿回来的结果**不落盘** ✓

【看三件事】
  ① `accounts` 行：净值 / 负债文案
  ② `positions` 行：**有没有 BTC**（这是本次验证的核心）✗
  ③ 若没有 BTC ⇒ 打印 `balance.details` 原文，判断是哪一步丢的

⚠️ **只读** —— 不写 `accounts.csv` / `positions.csv` ✓
⚠️ 不打印密钥 ✓
"""
from __future__ import annotations

import importlib.util as u
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import pandas as pd                                       # noqa: E402


def _load():
    spec = u.spec_from_file_location(
        "sp", str(REPO / "scripts" / "sync_positions.py"))
    m = u.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    sp = _load()
    creds = sp._okx_creds()
    if not creds:
        print("❌ 凭据文件不存在（~/.okx_credentials.json）⇒ 无法验证")
        return 1
    print("✅ creds 已加载（%d 个键）" % len(creds))

    # ---------- 先单独看两个接口 ----------
    print("\n### ① `/account/positions` 原始返回")
    try:
        r = sp._okx_request(creds, "/api/v5/account/positions")
        data = r.get("data") or []
        print("  code=%s msg=%s | 条数 **%d**"
              % (r.get("code"), r.get("msg"), len(data)))
        for p in data:
            print("     %-18s pos=%s" % (p.get("instId"), p.get("pos")))
    except Exception as e:                                # noqa: BLE001
        print("  ❌ **接口异常**：%s: %s" % (type(e).__name__, str(e)[:150]))
        print("     ⇒ 这正是修复要覆盖的场景（不再提前 return）✓")

    print("\n### ② `/account/balance` 的 details（**全部字段**）")
    try:
        r = sp._okx_request(creds, "/api/v5/account/balance")
        d = (r.get("data") or [{}])[0]
        print("  totalEq=%s" % d.get("totalEq"))
        # 🔴 2026-12-07：**打印全部键** ✗ —— 为了确认 `eqUsd` 到底有没有
        #   事故：`eq` 对非稳定币是**币数**（BTC eq=0.029976）⇒
        #     我用 `eq < 1.0` 挡微量币 ⇒ **把 BTC 也挡了** ✗
        #   修法想改用 `eqUsd`（USDT 计价）⇒ 但**必须先确认字段存在** ✓
        dets = d.get("details") or []
        if dets:
            print("  details 的键：%s" % ", ".join(sorted(dets[0].keys())))
        for x in dets:
            eq = float(x.get("eq") or 0)
            cb = float(x.get("cashBal") or 0)
            if eq == 0 and cb == 0:
                continue
            print("     ---- %s ----" % x.get("ccy"))
            for k in sorted(x.keys()):
                v = x.get(k)
                if v in (None, "", "0", 0):
                    continue
                print("        %-16s %s" % (k, v))
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))

    # ---------- 真跑 sync_okx（不落盘） ----------
    print("\n### ③ 真跑 `sync_okx()`（**不写文件**）")
    a = pd.DataFrame(columns=sp.ACCOUNTS_HEADER)
    p = pd.DataFrame(columns=sp.POSITIONS_HEADER)
    try:
        a2, p2 = sp.sync_okx(a, p, "2026-12-04")
    except Exception as e:                                # noqa: BLE001
        print("  ❌ 抛异常：%s: %s" % (type(e).__name__, str(e)[:200]))
        return 1

    print("\n  accounts 行 **%d**：" % len(a2))
    for _, r in a2.iterrows():
        print("     %s | 净值 %s | cash=%s"
              % (r["account"], r["net_value"], r.get("cash")))
        note = str(r.get("note") or "")
        if note:
            print("     note: %s" % note[:100])

    print("\n  positions 行 **%d**：" % len(p2))
    for _, r in p2.iterrows():
        print("     %-10s %-28s qty=%-12g px=%g mv=%s"
              % (r["symbol"], str(r["name"])[:28], float(r["qty"]),
                 float(r["price"]), r.get("market_value")))

    btc = [r for _, r in p2.iterrows()
           if "BTC" in str(r["symbol"]).upper()]
    print("\n" + "=" * 58)
    if btc:
        print("✅ **BTC 行回来了**（%d 行）⇒ 修复有效 ✓" % len(btc))
        for r in btc:
            print("   %s qty=%g px=%g" % (r["symbol"], float(r["qty"]),
                                          float(r["price"])))
    else:
        print("❌ **仍无 BTC 行** ⇒ 修复没覆盖到，需查：")
        print("   · `balance.details` 里 BTC 的 `eq` 是否 < 1.0（被门槛挡）")
        print("   · `positions` 里是否已有 `BTC-*`（被 `_covered` 跳过）")
        print("   · `cashBal` 是否 ≤ 0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
