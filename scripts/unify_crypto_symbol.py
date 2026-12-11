#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一 `positions.csv` 里 crypto 的 `symbol`（`BTC-USDT` ⇒ `BTC`）。

【为什么】
  `positions.csv` 里 crypto 的 symbol **两种格式并存** ✗：
    · `sync_okx` 新写的 = **币种** `BTC` ✓
    · 历史手工/旧代码 = **交易对** `BTC-USDT` ✗
  ⇒ `derive_trades` 按 symbol 分组 ⇒ 同一天出现两个「标的」⇒
    `BTC` 那边凭空多出一笔 buy、`BTC-USDT` 那边凭空多出一笔 sell ✗
  ⇒ 对账报 `2026-12-03|BTC|buy`、`2026-12-05|BTC|buy` ✗
  （`fix_1211aj` 已在**对账层**加归一化兜住 ✓，但**数据层仍不统一** ✗）

【统一成哪个】
  **`BTC`**（币种）✓ —— 与 `sync_okx` 的现行写法一致 ✓
  ⚠️ **不改 `trade_log.csv`** ✗ —— 那是真实流水，`BTC-USDT` 是交易对格式 ✓
     对账靠 `merge_trades._base_symbol()` 归一化 ✓

【规则】
  只改 `account == "crypto"` 的行：
    `XXX-USDT` / `XXX-USDC` / `XXX-USD` ⇒ `XXX` ✓
  ⚠️ **不用 `split("-")[0]`** —— 会误伤 `BRK-B` 这类股票代码 ✗
     （但本脚本只动 crypto，股票行不碰 ✓）

【安全】
  · 先备份 `.bak-<ts>` ✓
  · 默认 **dry-run**，要 `--apply` 才写 ✓
  · 打印**改前/改后**的 symbol 分布，可核对 ✓
"""
from __future__ import annotations

import argparse
import datetime
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
QUOTE = ("-USDT", "-USDC", "-USD")


def _base(sym):
    s = str(sym or "").upper()
    for q in QUOTE:
        if s.endswith(q) and len(s) > len(q):
            return s[:-len(q)]
    return s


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

    p = DATA / "positions.csv"
    if not p.is_file():
        print("❌ 不存在：%s" % p)
        return 1
    d = pd.read_csv(p)
    d["date"] = d["date"].astype(str).str[:10]

    print("=" * 60)
    print("### ① crypto 的 symbol 分布（%s）"
          % ("APPLY" if args.apply else "dry-run"))
    if "account" not in d.columns:
        print("  ❌ 没有 `account` 列 ⇒ 无法安全区分，中止 ✗")
        return 1
    _cp = d[d["account"] == "crypto"]
    print("  crypto 共 **%d 行**" % len(_cp))
    _dist = _cp["symbol"].astype(str).value_counts()
    for sym, n in _dist.items():
        _mark = ""
        if _base(sym) != sym.upper():
            _mark = "  ← **需归一化 ⇒ %s**" % _base(sym)
        print("     %-14s %4d 行%s" % (sym, n, _mark))

    # ---------- ② 待改的行 ----------
    _need = _cp[_cp["symbol"].astype(str).map(lambda x: _base(x) != x.upper())]
    print("\n### ② 待改 **%d 行**" % len(_need))
    if len(_need):
        print("  %-12s %-8s %-14s ⇒ %s"
              % ("日期", "账户", "原 symbol", "新 symbol"))
        for _, r in _need.head(20).iterrows():
            print("  %-12s %-8s %-14s ⇒ %s"
                  % (r["date"], r["account"], r["symbol"],
                     _base(r["symbol"])))
        if len(_need) > 20:
            print("  ……（共 %d 行）" % len(_need))
        print("\n  日期范围：%s → %s"
              % (_need["date"].min(), _need["date"].max()))
    else:
        print("  ⇒ 无需改（已统一）✓")
        return 0

    # ---------- ③ 安全检查：股票行有没有同名 ----------
    _stock_syms = set(d[d["account"] != "crypto"]["symbol"].astype(str).str.upper())
    _conflict = {_base(x) for x in _need["symbol"].astype(str)} & _stock_syms
    if _conflict:
        print("\n  ⚠️ **与股票标的冲突**：%s ⇒ 中止（需人工判断）✗"
              % ", ".join(sorted(_conflict)))
        return 1
    print("\n  ✓ 无股票标的冲突")

    if not args.apply:
        print("\n[dry-run] 加 `--apply` 才写回 ✓")
        return 0

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = DATA / ("positions.csv.bak-%s" % ts)
    shutil.copy2(p, bak)
    print("\n  备份 ⇒ %s" % bak.name)

    _mask = (_cp["symbol"].astype(str).map(lambda x: _base(x) != x.upper()))
    _idx = _cp[_mask].index
    d.loc[_idx, "symbol"] = d.loc[_idx, "symbol"].astype(str).map(_base)
    d.to_csv(p, index=False, encoding="utf-8")
    print("  ✅ 已写回：%d 行" % len(d))

    # ---------- ④ 验证 ----------
    print("\n### ④ 改后 crypto 的 symbol 分布")
    chk = pd.read_csv(p)
    for sym, n in chk[chk["account"] == "crypto"]["symbol"].astype(
            str).value_counts().items():
        print("     %-14s %4d 行" % (sym, n))
    print("\n  回滚：cp %s positions.csv" % bak.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
