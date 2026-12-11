#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 `positions.csv` 里 12-03/04 的 BTC **成本价**改成 62500（2026-12-11）。

【为什么】
  `backfill_btc_snapshots.py` 补这 6 行时，成本统一用了 `COST = accAvgPx
  = 47495.2562` ✗
  但 `accAvgPx` 是 **OKX 当前全部持仓**的加权成本 ⇒ 混入了后来的买入 ✗
  而 12-03/04 那 0.014988 BTC 的真实来源是：

    trade_log 历史买入：
      2026-06-04  BTC  buy  0.015  @ **60000**
      2026-06-06  BTC  buy  0.015  @ **65000**
      ⇒ 加权均价 = (0.015×60000 + 0.015×65000) / 0.03 = **62500** ✓

  ⇒ 所以 12-03/04 的 `cost` 应为 **62500** ✓（用户裁定）

【只改什么】
  · `date` ∈ {2026-12-03, 2026-12-04}
  · `account == "crypto"` 且 `symbol` 以 `BTC` 开头
  · **只改 `cost` 列** ⇒ `62500`
  ⚠️ `price` **不动**（保持 `47495.26`）
     ⇒ 于是 `浮亏 = (47495.26 − 62500) × 0.014988 ≈ **−225（−15%）**`
     ⇒ 而 12-03 时 BTC 真实价 ~53000 ⇒ 真实浮亏约 −15% ✓ **接近** ✓
     ⚠️ `market_value` 也**不动**（它是 `qty × price`，与 `cost` 无关）✓

【安全】
  · 先备份 `positions.csv` → `.bak-<ts>` ✓
  · 默认 **dry-run**，`--apply` 才写 ✓
  · 只改匹配的行；0 行 ⇒ 中止 ✗
  · 打印改前/改后 ✓
"""
from __future__ import annotations

import argparse
import datetime
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
POS = DATA / "positions.csv"

DATES = ("2026-12-03", "2026-12-04")
NEW_COST = 62500.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真写回")
    ap.add_argument("--dry-run", action="store_true", help="只看不改")
    args = ap.parse_args()
    args.apply = args.apply and not args.dry_run

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import pandas as pd

    if not POS.is_file():
        print("❌ 不存在：%s" % POS)
        return 1
    d = pd.read_csv(POS)
    d["date"] = d["date"].astype(str).str[:10]

    print("=" * 60)
    print("### 改 12-03/04 的 BTC 成本 ⇒ %g（%s）"
          % (NEW_COST, "APPLY" if args.apply else "dry-run"))
    print("  文件 %d 行" % len(d))

    # ---------- ① 定位 ----------
    _m = (d["date"].isin(DATES)
          & (d["account"] == "crypto")
          & (d["symbol"].astype(str).str.upper().str.startswith("BTC")))
    hits = d[_m]
    print("\n### ① 匹配到 **%d 行**（期望 2）" % len(hits))
    if len(hits) != len(DATES):
        print("  ⚠️ 期望 %d 行，实际 %d 行" % (len(DATES), len(hits)))
        if len(hits) == 0:
            print("  ✗ **中止** —— 0 行 ⇒ 那两天没有 BTC 行 ✗")
            return 1
    for _, r in hits.iterrows():
        print("     %-12s %-10s qty=%-12g cost=**%g** ⇒ **%g**"
              % (r["date"], r["symbol"], float(r["qty"]),
                 float(r["cost"]), NEW_COST))

    # ---------- ② 改 ----------
    print("\n### ② 改动")
    _old = hits["cost"].tolist()
    print("  旧 cost：%s" % [round(float(x), 4) for x in _old])
    print("  新 cost：**%g**" % NEW_COST)
    print("  ⚠️ `price` / `market_value` **不动** ✓")

    if not args.apply:
        print("\n[dry-run] 加 `--apply` 才写回 ✓")
        return 0

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = DATA / ("positions.csv.bak-cost-%s" % ts)
    shutil.copy2(POS, bak)
    print("\n  备份 ⇒ %s" % bak.name)

    d.loc[_m, "cost"] = NEW_COST
    d.to_csv(POS, index=False, encoding="utf-8")
    print("  ✅ 已写回：%d 行" % len(d))

    # ---------- ③ 验证 ----------
    print("\n### ③ 验证")
    chk = pd.read_csv(POS)
    chk["date"] = chk["date"].astype(str).str[:10]
    _c = chk[(chk["date"].isin(DATES))
             & (chk["account"] == "crypto")
             & (chk["symbol"].astype(str).str.upper().str.startswith("BTC"))]
    for _, r in _c.iterrows():
        _px = float(r["price"])
        _qty = float(r["qty"])
        _pnl = (_px - NEW_COST) * _qty
        _pct = (_px / NEW_COST - 1) * 100 if NEW_COST else 0
        print("     %-12s cost=**%g** price=%g ⇒ 浮亏 %.2f（%.2f%%）"
              % (r["date"], float(r["cost"]), _px, _pnl, _pct))
    _ok = all(abs(float(x) - NEW_COST) < 1e-6 for x in _c["cost"])
    if _ok and len(_c) == len(DATES):
        print("\n✅ **成本已改为 %g** ✓" % NEW_COST)
    else:
        print("\n❌ 验证失败 ✗")
        return 1
    print("\n  回滚：cp %s positions.csv" % bak.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
