#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 crypto 数据是否补齐（2026-12-14）。

【背景】
  `fix_1212ae` 补了 12-12/13 的 **positions 行** ✓
  但 `price` 退回「当前价 46681.50」（12-11 的价）✗
  而 `fix_1212af`（改价 + 日线不传 after/before）**task 还没跑** ✗

  同时 `accounts.csv` 的 crypto 净值**可能停在 12-11** ✗

【查什么】
  ① `positions.csv` 的 crypto 行（12-10 ~ 12-14）
     ⇒ 12-12/13 的 `price` 是 `46681.50`（错）还是真实价（对）
  ② `accounts.csv` 的 crypto 行（12-10 ~ 12-14）
     ⇒ 12-12/13 有没有净值行
  ③ OKX 当前 `eqUsd` / `eq`
     ⇒ 与 `positions` 最新行对比，算「净值差多少」
  ④ OKX 日线（**不传 after/before**）⇒ 12-12/13 的真实收盘价
     ⇒ 供判断 `fix_1212af` 能否修好
  ⑤ 结论：还差什么

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import importlib.util as u
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
DATA = REPO / "Data"
SP = REPO / "scripts" / "sync_positions.py"
DATES = ("2026-12-10", "2026-12-11", "2026-12-12",
         "2026-12-13", "2026-12-14")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import datetime as dt

    import pandas as pd

    # ---------- ① positions ----------
    print("=" * 60)
    print("### ① `positions.csv` 的 crypto 行")
    _p = DATA / "positions.csv"
    if not _p.is_file():
        print("  ❌ 不存在")
        d = None
    else:
        d = pd.read_csv(_p)
        d["date"] = d["date"].astype(str).str[:10]
        print("  总 %d 行 | 日期 %s → %s"
              % (len(d), d["date"].min(), d["date"].max()))
        for _dt in DATES:
            _c = d[(d["date"] == _dt) & (d.get("account") == "crypto")] \
                if "account" in d.columns else d.iloc[0:0]
            if not len(_c):
                print("     %s  **无 crypto 行** ✗" % _dt)
                continue
            for _, r in _c.iterrows():
                _px = r.get("price")
                _flag = ""
                try:
                    if abs(float(_px) - 46681.5) < 0.01:
                        _flag = "  ← **= 12-11 的价（估算，错）** ✗"
                except (TypeError, ValueError):
                    pass
                print("     %s  %-6s qty=%-10g price=**%-10s**%s"
                      % (_dt, r.get("symbol"), float(r.get("qty") or 0),
                         _px, _flag))

    # ---------- ② accounts ----------
    print("\n### ② `accounts.csv` 的 crypto 行")
    _a = DATA / "accounts.csv"
    if not _a.is_file():
        print("  ❌ 不存在")
    else:
        a = pd.read_csv(_a)
        a["date"] = a["date"].astype(str).str[:10]
        print("  总 %d 行 | 日期 %s → %s"
              % (len(a), a["date"].min(), a["date"].max()))
        for _dt in DATES:
            _c = a[(a["date"] == _dt) & (a.get("account") == "crypto")] \
                if "account" in a.columns else a.iloc[0:0]
            if not len(_c):
                print("     %s  **无 crypto 净值行** ✗" % _dt)
                continue
            for _, r in _c.iterrows():
                print("     %s  net_value=**%s**  cash=%s"
                      % (_dt, r.get("net_value"), r.get("cash")))

    # ---------- ③④ OKX ----------
    print("\n### ③ OKX 当前 BTC")
    _eq = _equsd = None
    _px_map = {}
    try:
        spec = u.spec_from_file_location("sp", str(SP))
        sp = u.module_from_spec(spec)
        spec.loader.exec_module(sp)
        creds = sp._okx_creds()
        if not creds:
            print("  ❌ 无凭据")
        else:
            r = sp._okx_request(creds, "/api/v5/account/balance")
            for x in ((r.get("data") or [{}])[0].get("details") or []):
                if str(x.get("ccy")).upper() == "BTC":
                    _eq = float(x.get("eq") or 0)
                    _equsd = float(x.get("eqUsd") or 0)
                    print("     eq=**%s**  eqUsd=**%s**  cashBal=%s"
                          % (x.get("eq"), x.get("eqUsd"), x.get("cashBal")))
                    if _eq:
                        print("     ⇒ 单价 = eqUsd/eq = **%.2f**"
                              % (_equsd / _eq))

            # ④ 日线（**不传 after/before**）✓
            print("\n### ④ OKX 日线（不传 `after`/`before`）")
            r2 = sp._okx_request(
                creds,
                "/api/v5/market/history-candles?instId=BTC-USDT&bar=1D"
                "&limit=100")
            _rows = r2.get("data") or []
            print("     拉到 **%d 根**" % len(_rows))
            for x in _rows:
                try:
                    _dd = dt.datetime.fromtimestamp(
                        int(x[0]) / 1000, dt.timezone.utc).date().isoformat()
                    _px_map[_dd] = float(x[4])
                except Exception:                     # noqa: BLE001
                    continue
            for _dt in DATES:
                print("     %s  ⇒ %s"
                      % (_dt, ("**%.2f**" % _px_map[_dt])
                         if _dt in _px_map else "**无** ✗"))
    except Exception as e:                            # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))

    # ---------- ⑤ 结论 ----------
    print("\n" + "=" * 60)
    print("### ⑤ 结论：crypto 还差什么")
    _miss_px = [x for x in ("2026-12-12", "2026-12-13")
                if d is not None and not _px_map.get(x)]
    _bad_px = []
    if d is not None and "account" in d.columns:
        for _dt in ("2026-12-12", "2026-12-13"):
            _c = d[(d["date"] == _dt) & (d["account"] == "crypto")]
            if len(_c):
                try:
                    if abs(float(_c.iloc[0]["price"]) - 46681.5) < 0.01:
                        _bad_px.append(_dt)
                except (TypeError, ValueError):
                    pass
    print("  · positions 12-12/13 的行：%s"
          % ("**有** ✓" if d is not None and "account" in d.columns
             and all(len(d[(d["date"] == x) & (d["account"] == "crypto")])
                     for x in ("2026-12-12", "2026-12-13"))
             else "**缺** ✗"))
    print("  · price 仍是 12-11 的估算值：**%s**"
          % (_bad_px if _bad_px else "否 ✓"))
    print("  · accounts 的 crypto 12-12/13 净值：见 ②")
    if _equsd and d is not None and "account" in d.columns:
        _c = d[d["account"] == "crypto"]
        if len(_c):
            _last = _c.sort_values("date").iloc[-1]
            _mv = float(_last["qty"]) * (_px_map.get("2026-12-13")
                                         or float(_last["price"]))
            print("  · 12-13 应有市值 ≈ **%.2f**（qty × 日线收盘）" % _mv)
            print("    而 OKX 当前 eqUsd = **%.2f**" % _equsd)
    print("\n  ⇒ 若 price 仍错 ⇒ 等 `fix_1212af` 的 task 跑 ✓")
    print("  ⇒ 若 accounts 缺净值 ⇒ 需 `sync_positions --allow-overwrite` ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
