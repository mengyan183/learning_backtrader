#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""补齐 12-03~12-08 的 **BTC 快照行**（2026-12-11）。

【为什么】
  `positions.csv` 的 BTC 行**不连续**（12-03/04/07/08 缺、12-05/06 无快照）✗
  ⇒ `derive_trades` 按相邻日差集反推 ⇒ **假 sell + 假 buy** ✗
  ⇒ `merge_trades` 报 `反推有、合并无：2026-12-09|BTC|buy` ✗

  而 OKX 是 **7×24** ⇒ 12-05（周六）真实买入 `0.015` ✗
  ⇒ 旧代码用 `trading_date()` 把它归到 12-04 ⇒ **完全丢失** ✗

【补什么】
  只补 `positions.csv` 的 crypto 行（**不动 `accounts.csv`**）✓
  ⚠️ 理由：12-03~07 的 crypto **净值未知**（`accounts.csv` 没那些天）✗
     编不出来 ⇒ 不补 ✓
     而 `derive_trades` **只用 `qty`** ✓ ⇒ 补 `positions` 就够 ✓

【数量来源】真实成交（`trade_log.csv` + OKX fills）
  12-01/02: 0.014988（10-01 买入 0.029976 − 12-03 卖出 0.014988）✓
  12-03/04: **0.014988**（12-03 的 8 笔净额 ≈ 0，见 `okx_trades_probe`）✓
  12-05/06/07/08: **0.029976**（12-05 周六买入 0.015）✓
  12-09/10: 0.029976（已有）✓

【价格】用 `accAvgPx`（47495.26）**估算** ✓
  ⚠️ 不是当时的真实价 ✗ 但 `derive_trades` **不用 price** ✓
     `invest_research` 取**最新日期** ⇒ 不会用到这些历史行 ✓

【安全】
  · 先备份 `.bak-<ts>` ✓
  · **只插入缺失的行**（已存在的日期跳过）✓
  · 12-08 的 `UNATTR` 行**替换**为 BTC 行 ✓
  · `--dry-run` 只看不改 ✓
"""
from __future__ import annotations

import argparse
import datetime
import io
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
HDR = ["date", "account", "symbol", "name", "qty", "price",
       "cost", "market_value", "notional", "margin", "bucket", "currency"]

#: (日期, qty) —— 只补 crypto BTC 行
PLAN = [
    ("2026-12-03", 0.014988),
    ("2026-12-04", 0.014988),
    ("2026-12-05", 0.029976),      # 周六（7×24 真实成交日）✓
    ("2026-12-06", 0.029976),      # 周日
    ("2026-12-07", 0.029976),
    ("2026-12-08", 0.029976),      # 替换 UNATTR
]
COST = 47495.25620496397


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真写回（默认 dry-run）")
    ap.add_argument("--dry-run", action="store_true", help="只看不改")
    args = ap.parse_args()
    args.apply = args.apply and not args.dry_run
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    import pandas as pd

    p = DATA / "positions.csv"
    if not p.is_file():
        print("❌ 不存在：%s" % p)
        return 1
    d = pd.read_csv(p)
    for c in HDR:
        if c not in d.columns:
            d[c] = ""
    d["date"] = d["date"].astype(str).str[:10]

    print("=" * 60)
    print("### 补 BTC 快照（%s）" % ("APPLY" if args.apply else "dry-run"))
    print("  当前 %d 行 | 日期 %s → %s"
          % (len(d), d["date"].min(), d["date"].max()))

    new_rows = []
    for dt, qty in PLAN:
        _cur = d[(d["date"] == dt) & (d["account"] == "crypto")]
        _has_btc = any(str(x).upper().startswith("BTC") for x in _cur["symbol"])
        _has_una = any(str(x).upper() == "UNATTR" for x in _cur["symbol"])
        _px = round(COST, 4)
        _mv = round(qty * COST, 2)
        _state = ("已有 BTC ⇒ 跳过" if _has_btc
                  else ("替换 UNATTR" if _has_una else "新增"))
        print("  %-12s qty=%-10g ⇒ **%s**" % (dt, qty, _state))
        if _has_btc:
            continue
        new_rows.append({
            "date": dt, "account": "crypto", "symbol": "BTC",
            "name": "BTC 现货余额（历史补齐·价格估算）",
            "qty": qty, "price": _px, "cost": round(COST, 4),
            "market_value": _mv, "notional": _mv,
            "margin": "", "bucket": "system", "currency": "USDT",
        })

    if not new_rows:
        print("\n⇒ 无需补（都已存在）✓")
        return 0
    print("\n  待写 **%d 行**" % len(new_rows))
    if not args.apply:
        print("\n[dry-run] 加 `--apply` 才写回 ✓")
        return 0

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = DATA / ("positions.csv.bak-%s" % ts)
    shutil.copy2(p, bak)
    print("\n  备份 ⇒ %s" % bak.name)

    # 先剔除要补的日期上的 UNATTR 行（替换），再追加新行
    _plan_dates = {r["date"] for r in new_rows}
    _drop = ((d["date"].isin(_plan_dates))
             & (d["account"] == "crypto")
             & (d["symbol"].astype(str).str.upper() == "UNATTR"))
    if _drop.any():
        print("  剔除 UNATTR **%d** 行（将被 BTC 行替换）" % int(_drop.sum()))
        d = d[~_drop]

    d = pd.concat([d, pd.DataFrame(new_rows, columns=HDR)], ignore_index=True)
    d = d.sort_values(["date", "account", "symbol"],
                      kind="stable").reset_index(drop=True)
    d.to_csv(p, index=False, encoding="utf-8")
    print("  ✅ 已写回：%d 行" % len(d))

    # ---------- 验证 ----------
    print("\n### 验证：逐日 crypto 行")
    chk = pd.read_csv(p)
    chk["date"] = chk["date"].astype(str).str[:10]
    for dt, _q in PLAN:
        _c = chk[(chk["date"] == dt) & (chk["account"] == "crypto")]
        _s = list(_c["symbol"])
        print("  %-12s %s" % (dt, ", ".join(str(x) for x in _s) or "（空）"))
    print("\n### 验证：BTC 行是否连续（12-01 起）")
    _btc_days = sorted(set(
        chk[chk["symbol"].astype(str).str.upper().str.startswith("BTC")]["date"]))
    _from = [x for x in _btc_days if x >= "2026-12-01"]
    print("  %s" % ", ".join(_from))
    print("\n  回滚：cp %s positions.csv" % bak.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
