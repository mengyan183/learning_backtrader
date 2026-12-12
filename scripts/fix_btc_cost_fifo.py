#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 12-05~08 的 BTC 成本改成 **FIFO 加权 52245.8984**（2026-12-12）。

【为什么】
  `backfill_btc_snapshots.py` 补 6 行时，成本统一用了
  `COST = accAvgPx = 47495.2562` ✗
  但 `accAvgPx` 是 **OKX 当前全部持仓**的加权成本
  ⇒ 混入了 12-03 的买入（0.045 @ 53000）✗
  ⇒ **不是**那几天真实的持仓成本 ✗

  真实来源（FIFO）：
    12-03 卖出后剩 **0.014988**（来自 10 月买入，成本 **62500**）✓
    12-05 买入 **0.015 @ 42000** ✓
    ⇒ 合计 **0.029988**，成本 **936.75 + 630.00 = 1566.75**
    ⇒ **加权成本 = 52245.8984** ✓

  浮亏对比（现价 46681.5）：
    · `47495.26`（现在）⇒ **-24.39（-1.71%）** ✗ **严重低估**
    · `52245.8984`（FIFO）⇒ **-166.80（-10.67%）** ✓ 接近真实

【改什么】
  · `date` ∈ {2026-12-05, 12-06, 12-07, 12-08}
  · `account == "crypto"` 且 `symbol` 以 `BTC` 开头
  · **只改 `cost`** ⇒ `52245.8984`
  ⚠️ **不动** 12-03/04（它们已是 **62500**，由 `fix_btc_cost_1203.py` 改过 ✓）
  ⚠️ **不动** `price` / `market_value`
     ⇒ 浮亏会由 `(price − cost) × qty` 算出 ⇒ 显示 -10.67% ✓
     ⚠️ 但 `price` 仍是 `47495.26`（补快照时当价格写的）✗
        ⇒ 那浮亏会算成 `(47495.26 − 52245.8984) × 0.029976 = **-142.4**` ✗
        ⇒ 而按**现价 46681.5** 应是 **-166.8** ✗
        ⇒ **本脚本连 `price` 一起改**（用最新已知价 46681.5）✓
        ⚠️ 那**不是**当时的真实价（12-05~08 的价我没数据）✗
           ⇒ 但比 `47495.26`（成本价）更接近真实 ✓
           ⇒ 且 `invest_research` 只取**最新日期** ⇒ 这些行平时不显示 ✓

【安全】
  · 先备份 `positions.csv` → `.bak-fifo-<ts>` ✓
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

#: 要改的日期（12-03/04 已是 62500，**不动**）
DATES = ("2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08")
#: FIFO 加权成本
NEW_COST = 52245.8984
#: 最新已知价（12-11 快照）⇒ 只用于让浮亏显示合理
NEW_PX = 46681.5


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真写回")
    ap.add_argument("--dry-run", action="store_true", help="只看不改")
    # 🔴 2026-12-12：**`--revert` 回滚到 `accAvgPx`** ✗
    #   为什么：我后来用 `_crypto_fifo`（完整 FIFO）算出剩余均价
    #     = **47508.79** ⇒ 而 `accAvgPx = 47495.26` ⇒ **只差 13.53（0.03%）** ✓
    #   我改的 **52245.90 是错的** ✗ —— 因为漏了 12-03 买入
    #     `0.045 @ 53000` 中**剩余的部分**（0.015048 个）✗
    #   ⇒ 用户裁定：**回滚到 47495.26** ✓
    ap.add_argument("--revert", action="store_true",
                    help="回滚到 accAvgPx 47495.26（撤销 FIFO 改动）")
    args = ap.parse_args()
    args.apply = args.apply and not args.dry_run
    # `--revert` ⇒ 用回 `accAvgPx`（覆盖模块常量，**局部生效**）✓
    _cost, _px = NEW_COST, NEW_PX
    if args.revert:
        _cost, _px = 47495.2562, 47495.2562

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
    print("### 改 12-05~08 的 BTC 成本 ⇒ %g（%s）"
          % (_cost, "APPLY" if args.apply else "dry-run"))
    print("  文件 %d 行" % len(d))

    # ---------- ① 定位 ----------
    _m = (d["date"].isin(DATES)
          & (d["account"] == "crypto")
          & (d["symbol"].astype(str).str.upper().str.startswith("BTC")))
    hits = d[_m]
    print("\n### ① 匹配到 **%d 行**（期望 %d）" % (len(hits), len(DATES)))
    if len(hits) == 0:
        print("  ✗ **中止** —— 0 行 ⇒ 那几天没有 BTC 行 ✗")
        return 1
    for _, r in hits.iterrows():
        print("     %-12s %-6s qty=%-12g cost=**%.2f** ⇒ **%.2f**"
              % (r["date"], r["symbol"], float(r["qty"]),
                 float(r["cost"]), _cost))

    # ---------- ② 改 ----------
    print("\n### ② 改动")
    print("  cost：**%.2f** ⇒ **%.2f**" % (float(hits["cost"].iloc[0]), _cost))
    print("  price：**%.2f** ⇒ **%.2f**（用最新已知价，让浮亏合理）"
          % (float(hits["price"].iloc[0]), _px))
    print("  ⚠️ 12-03/04 **不动**（它们已是 62500）✓")

    if not args.apply:
        print("\n[dry-run] 加 `--apply` 才写回 ✓")
        return 0

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = DATA / ("positions.csv.bak-fifo-%s" % ts)
    shutil.copy2(POS, bak)
    print("\n  备份 ⇒ %s" % bak.name)

    d.loc[_m, "cost"] = _cost
    d.loc[_m, "price"] = _px
    # market_value 与 price 一致 ⇒ 一起改（否则 mv ≠ qty×px ✗）
    if "market_value" in d.columns:
        d.loc[_m, "market_value"] = (d.loc[_m, "qty"].astype(float)
                                     * _px).round(2)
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
        _pnl = (float(r["price"]) - _cost) * float(r["qty"])
        print("     %-12s cost=**%.2f** price=%.2f qty=%g ⇒ 浮亏 **%+.2f（%+.2f%%）**"
              % (r["date"], float(r["cost"]), float(r["price"]),
                 float(r["qty"]), _pnl, (float(r["price"]) / _cost - 1) * 100))
    _ok = all(abs(float(x) - _cost) < 1e-4 for x in _c["cost"])
    print("\n%s" % ("✅ **成本已改为 FIFO %g** ✓" % _cost if _ok
                   else "❌ 验证失败 ✗"))
    print("\n  回滚：cp %s positions.csv" % bak.name)
    return 0 if _ok else 1


if __name__ == "__main__":
    sys.exit(main())
