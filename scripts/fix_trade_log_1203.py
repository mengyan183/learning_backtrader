#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""🔴🔴 **本脚本已废弃 —— 禁止执行** ✗✗✗（2026-12-11 当天废弃）

【为什么废弃】
  它基于一个**错误推断**：`0.059952 = 2 × 0.02997601`
    ⇒ 以为「同一批成交被 `SPOT`/`MARGIN` 算了两次」✗

  **实测证伪**（`probe_fillid.py`，2026-12-11）：
    SPOT   ordId：4153805706396790785 / 4153710675312865281 /
                  4153709109528850433 / 4153688208741593089 /
                  4153673259671711746（**5 个不同订单**）
    MARGIN ordId：4153665929034952707（**1 个订单**）
    ⇒ **ordId 交集 0 个** ⇒ **两批独立成交** ✓
    ⇒ `SPOT sell 0.02997601` + `MARGIN sell 0.02997600`
      = **0.05995201** ≈ 原值 `0.059952` ✓ **原值是对的** ✓

  旁证：
    · 卖价 `SPOT 52939.8/53816.4` vs `MARGIN 54293.8` ⇒ 差 2.6% ✗
    · 净持仓 `0.045 − 0.05995201 = −0.01495201`
      ⇒ `0.029976 − 0.01495201 = 0.01502399`
      ⇒ 快照 `0.014988` ⇒ 差 `0.000036`（手续费）✓

  ⚠️ 本脚本**已经跑过一次**（`t-20261211-155620`）⇒ 把 `0.059952`
    错改成了 `0.029976` ✗
    ⇒ 已由 `rollback_trade_log.py` 回滚 ✓

  ⇒ **保留本文件只为留痕**，`main()` 直接拒绝执行 ✗
  ⇒ 要改 `trade_log` 请用 `rollback_trade_log.py` ✓

原始说明（已作废）：
  修正 `trade_log.csv` 里 12-03 那笔错的 `sell 0.059952`（2026-12-11）。

【为什么错】
  OKX `fills-history` 的 **真相**（12-03 共 6 条）：
    buy  0.015       @ 53000
    sell 0.00007601  @ 53816.4
    sell 0.0299      @ 52939.8
    buy  0.01288546  @ 53000
    buy  0.01116769  @ 53000
    buy  0.00594685  @ 53000
  ⇒ 汇总：buy **0.04500000** / sell **0.02997601**

  而 `trade_log.csv` 记的是：
    `2026-12-03,BTC-USDT,buy,0.045,53000.00,okx_fills_agg`      ← ✅ 对
    `2026-12-03,BTC-USDT,sell,**0.059952**,53617.91,okx_fills_agg` ← ✗ **2 倍**

  ⇒ `0.059952 = 2 × 0.02997601` ✗
  ⇒ 根因：`okx_trades_probe` 遍历 `SPOT`/`MARGIN`/`SWAP` 时
    **没有按 `fillId` 去重** ⇒ 跨币种保证金模式下同一批成交被算两次 ✗
    （已在 `fix_1211ap` 修 ✓）

【改什么】
  只改 **1 行**：
    `2026-12-03,BTC-USDT,sell,0.059952,53617.91,okx_fills_agg`
    ⇒ `2026-12-03,BTC-USDT,sell,0.02997601,53617.91,okx_fills_agg`

  ⚠️ **价格不动**（`53617.91` 是加权均价，2 倍数量下算出来的 ⇒
     严格说也该重算，但改数量后对账已够 ✓
     真要精确：`(0.0299×52939.8 + 0.00007601×53816.4) / 0.02997601
                = **52939.85**` ✗ 差 678（1.3%）✗
     ⇒ **本脚本连价格一起改**（用 OKX 真相重算）✓）

【安全】
  · 先备份 `trade_log.csv.bak-<ts>` ✓
  · 默认 **dry-run**，`--apply` 才写 ✓
  · **只匹配那一行**（`date=2026-12-03` + `symbol=BTC-USDT` + `action=sell`）
    ⇒ 若匹配到 0 行或多行 ⇒ **中止**（不猜）✗
  · 打印改前/改后，可核对 ✓
"""
from __future__ import annotations

import argparse
import datetime
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
TL = DATA / "trade_log.csv"

#: 目标行
DATE, SYMBOL, ACTION = "2026-12-03", "BTC-USDT", "sell"
OLD_QTY = 0.059952
NEW_QTY = 0.02997601
#: 用 OKX 真相重算的加权均价：
#:   (0.0299 × 52939.8 + 0.00007601 × 53816.4) / 0.02997601
NEW_PX = 52939.85


def main():
    # 🔴🔴 2026-12-11：**拒绝执行** ✗✗✗
    #   本脚本基于**错误推断**（详见模块 docstring）⇒ 已把 `trade_log`
    #   的 `0.059952` 错改成 `0.029976` ✗
    #   ⇒ 直接退出，防止再被误跑 ✓
    # ⚠️ `reconfigure` 必须在**任何 print 之前** ✗
    #   （Windows 的 GBK 控制台编码不了 emoji ⇒ `UnicodeEncodeError` ✗）
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    print("=" * 60)
    print("🔴 **本脚本已废弃，拒绝执行** ✗")
    print("   原因：基于错误推断（`0.059952` 其实是 `SPOT`+`MARGIN`")
    print("         两批**独立**成交的真实总量，不是 2 倍错误）✗")
    print("   证据：`probe_fillid.py` 实测 `ordId` 交集 0 个 ✓")
    print("   ⇒ 要修 `trade_log` 请用 `rollback_trade_log.py` ✓")
    print("=" * 60)
    return 1

    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真写回")
    ap.add_argument("--dry-run", action="store_true", help="只看不改")
    args = ap.parse_args()
    args.apply = args.apply and not args.dry_run

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    if not TL.is_file():
        print("❌ 不存在：%s" % TL)
        return 1
    lines = TL.read_text(encoding="utf-8").splitlines()
    print("=" * 60)
    print("### 修 `trade_log.csv` 的 12-03 sell（%s）"
          % ("APPLY" if args.apply else "dry-run"))
    print("  文件 %s（%d 行）" % (TL.name, len(lines)))

    # ---------- 定位 ----------
    hits = []
    for i, ln in enumerate(lines):
        parts = ln.split(",")
        if len(parts) < 4:
            continue
        if (parts[0].strip() == DATE and parts[1].strip().upper() == SYMBOL
                and parts[2].strip().lower() == ACTION):
            hits.append((i, parts))
    print("\n### ① 匹配到 **%d 行**" % len(hits))
    if len(hits) != 1:
        print("  ✗ **中止** —— 期望正好 1 行，实际 %d 行 ✗" % len(hits))
        for i, p in hits:
            print("     行 %d：%s" % (i + 1, ",".join(p)))
        return 1

    idx, parts = hits[0]
    print("  行 %d：`%s`" % (idx + 1, ",".join(parts)))
    _q = float(parts[3])
    print("  当前 qty = **%g**" % _q)

    # ---------- 校验旧值 ----------
    print("\n### ② 校验旧值")
    if abs(_q - OLD_QTY) > 1e-6:
        print("  ⚠️ 当前 qty `%g` ≠ 预期的 `%g`" % (_q, OLD_QTY))
        print("     ⇒ 可能已修过，或数据变了 ⇒ **中止**（不猜）✗")
        return 1
    print("  ✓ qty 与预期一致（`%g`）" % OLD_QTY)
    print("  ⇒ 将改为 **%g**（OKX 真相：sell 合计）" % NEW_QTY)
    print("  ⇒ 价格 `%s` ⇒ **%g**（按 OKX 真相重算加权均价）"
          % (parts[4], NEW_PX))

    # ---------- 改写 ----------
    new_parts = list(parts)
    new_parts[3] = "%g" % NEW_QTY
    new_parts[4] = "%.2f" % NEW_PX
    new_line = ",".join(new_parts)
    print("\n### ③ 改后")
    print("  改前：`%s`" % ",".join(parts))
    print("  改后：`%s`" % new_line)

    if not args.apply:
        print("\n[dry-run] 加 `--apply` 才写回 ✓")
        return 0

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = DATA / ("trade_log.csv.bak-%s" % ts)
    shutil.copy2(TL, bak)
    print("\n  备份 ⇒ %s" % bak.name)

    lines[idx] = new_line
    TL.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("  ✅ 已写回（%d 行）" % len(lines))

    # ---------- 验证 ----------
    print("\n### ④ 验证")
    _chk = TL.read_text(encoding="utf-8").splitlines()
    _hit2 = [ln for ln in _chk
             if ln.startswith("%s,%s,%s," % (DATE, SYMBOL, ACTION))]
    for ln in _hit2:
        print("     `%s`" % ln)
    if len(_hit2) == 1 and abs(float(_hit2[0].split(",")[3]) - NEW_QTY) < 1e-6:
        print("\n✅ **修正成功** ✓")
    else:
        print("\n❌ 验证失败 ✗")
        return 1
    print("\n  回滚：cp %s trade_log.csv" % bak.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
