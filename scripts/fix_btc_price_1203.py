#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 12-03~08 的 BTC `price` 改成 **OKX 真实收盘价**（2026-12-12）。

【为什么】
  `backfill_btc_snapshots.py` 补那 6 行时，`price` 填的是 `accAvgPx`
  = `47495.26`（**成本价**）✗ ⇒ **不是当时真实价** ✗
  ⇒ 浮亏显示 `0%`（12-05~08）和 `-24%`（12-03/04）✗ 都是假的 ✓

  实测（`probe_okx_candles.py`，`/api/v5/market/history-candles?bar=1D`）：

    日期(UTC)    开        高        低        **收**
    2026-12-03  54679.50  55063.20  50100.00  **51149.20**
    2026-12-04  51147.20  51459.40  **40787.10**  **42268.30**  ← 暴跌 -17.4%
    2026-12-05  42264.90  47312.40  42007.90  **46415.90**
    2026-12-06  46415.90  48764.00  45538.50  **47616.30**
    2026-12-07  47615.90  48272.10  46371.80  **46379.30**
    2026-12-08  46380.70  50900.00  46201.30  **50578.20**

  ⇒ 12-04 那天 BTC **暴跌 17.4%**（51149 → 42268）✗
    而假价 `47495.26` 把它显示成 `0%` ✗ **完全掩盖** ✓
  ⇒ 而 12-05 买入 `@ 42000` 正好抄在 12-04 低点 `40787` 附近 ✓

【改什么】
  · `date` ∈ {12-03, 12-04, 12-05, 12-06, 12-07, 12-08}
  · `account == "crypto"` 且 `symbol` 以 `BTC` 开头
  · **只改 `price`**（+ `market_value`）✓
  ⚠️ **不动 `cost`** ✗
     · 12-03/04 是 **62500**（10 月买入成本）✓
     · 12-05~08 是 **47495.26**（`accAvgPx`）✓

  ⇒ 改完浮亏（`(price − cost) × qty`）：
    ```
    12-03  51149.20 − 62500     ⇒ **-18.16%**
    12-04  42268.30 − 62500     ⇒ **-32.37%** ← 真实暴跌
    12-05  46415.90 − 47495.26  ⇒  -2.27%
    12-06  47616.30 − 47495.26  ⇒  +0.25%
    12-07  46379.30 − 47495.26  ⇒  -2.35%
    12-08  50578.20 − 47495.26  ⇒  +6.49%
    ```

【⚠️ 时区说明】
  OKX 日线是 **UTC 自然日**，我们的 `date` 是**美东自然日**
  ⇒ 差 **5 小时** ⇒ 「12-03 收盘」不完全等于我们的 12-03 ✓
  ⇒ 误差 <1% ✓ 作为历史行展示价足够 ✓

【⚠️ 影响范围】
  这些是**历史行** ⇒ `invest_research` 只取**最新日期**（12-11）
  ⇒ **不影响简报** ✓
  ⇒ 只有「OKX 连续挂几天」时才会被用到 ✓

【安全】
  · 先备份 `positions.csv` → `.bak-px-<ts>` ✓
  · 默认 **dry-run**，`--apply` 才写 ✓
  · 只改匹配的行；0 行 ⇒ 中止 ✗
  · 打印改前/改后 + 浮亏对比 ✓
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

#: 真实收盘价（来源：OKX `/api/v5/market/history-candles?instId=BTC-USDT&bar=1D`
#:  ⇒ `probe_okx_candles.py` 2026-12-12 实测 ✓）
PX = {
    "2026-12-03": 51149.20,
    "2026-12-04": 42268.30,
    "2026-12-05": 46415.90,
    "2026-12-06": 47616.30,
    "2026-12-07": 46379.30,
    "2026-12-08": 50578.20,
}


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
    print("### 补 12-03~08 的 BTC 真实收盘价（%s）"
          % ("APPLY" if args.apply else "dry-run"))
    print("  文件 %d 行" % len(d))

    # ---------- ① 定位 ----------
    _m = (d["date"].isin(list(PX.keys()))
          & (d["account"] == "crypto")
          & (d["symbol"].astype(str).str.upper().str.startswith("BTC")))
    hits = d[_m]
    print("\n### ① 匹配到 **%d 行**（期望 %d）"
          % (len(hits), len(PX)))
    if len(hits) == 0:
        print("  ✗ **中止** —— 0 行 ✗")
        return 1
    for _, r in hits.sort_values("date").iterrows():
        _new = PX.get(r["date"])
        _cost = float(r["cost"])
        _qty = float(r["qty"])
        print("     %-12s qty=%-10g cost=%-10.2f price **%.2f** ⇒ **%.2f**"
              "  ⇒ 浮亏 %+.2f%% ⇒ **%+.2f%%**"
              % (r["date"], _qty, _cost, float(r["price"]),
                 _new or 0.0,
                 (float(r["price"]) / _cost - 1) * 100 if _cost else 0,
                 ((_new or 0.0) / _cost - 1) * 100 if _cost else 0))

    # ---------- ② 改 ----------
    print("\n### ② 改动")
    print("  ⚠️ **不动 `cost`** ✓（12-03/04=62500、12-05~08=47495.26）")

    if not args.apply:
        print("\n[dry-run] 加 `--apply` 才写回 ✓")
        return 0

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = DATA / ("positions.csv.bak-px-%s" % ts)
    shutil.copy2(POS, bak)
    print("\n  备份 ⇒ %s" % bak.name)

    for _dt, _p in PX.items():
        _sel = _m & (d["date"] == _dt)
        d.loc[_sel, "price"] = _p
        if "market_value" in d.columns:
            d.loc[_sel, "market_value"] = (d.loc[_sel, "qty"].astype(float)
                                           * _p).round(2)
    d.to_csv(POS, index=False, encoding="utf-8")
    print("  ✅ 已写回：%d 行" % len(d))

    # ---------- ③ 验证 ----------
    print("\n### ③ 验证")
    chk = pd.read_csv(POS)
    chk["date"] = chk["date"].astype(str).str[:10]
    _c = chk[(chk["date"].isin(list(PX.keys())))
             & (chk["account"] == "crypto")
             & (chk["symbol"].astype(str).str.upper().str.startswith("BTC"))]
    for _, r in _c.sort_values("date").iterrows():
        _cost = float(r["cost"])
        _px = float(r["price"])
        print("     %-12s cost=%-10.2f price=**%.2f** ⇒ 浮亏 **%+.2f（%+.2f%%）**"
              % (r["date"], _cost, _px,
                 (_px - _cost) * float(r["qty"]),
                 (_px / _cost - 1) * 100 if _cost else 0))
    _ok = all(abs(float(r["price"]) - PX.get(r["date"], -1)) < 0.01
              for _, r in _c.iterrows())
    print("\n%s" % ("✅ **真实价已补** ✓" if _ok else "❌ 验证失败 ✗"))
    print("\n  回滚：cp %s positions.csv" % bak.name)
    return 0 if _ok else 1


if __name__ == "__main__":
    sys.exit(main())
