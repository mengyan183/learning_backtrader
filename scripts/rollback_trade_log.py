#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回滚 `trade_log.csv` 的 12-03 `sell`（2026-12-11，**撤销我的错误修改**）。

【为什么回滚】
  `fix_trade_log_1203.py` 把 12-03 的 sell 从 `0.059952` 改成了 `0.029976` ✗
  依据是「`0.059952 = 2 × 0.02997601` ⇒ 同一批成交被算两次」✗
  **但这是错的** ✗

  决定性证据（`probe_fillid.py` 实测）：
    SPOT   ordId：4153805706396790785 / 4153710675312865281 /
                  4153709109528850433 / 4153688208741593089 /
                  4153673259671711746（5 个不同订单）
    MARGIN ordId：4153665929034952707（1 个订单）
    ⇒ **ordId 交集 0 个** ⇒ **两批独立成交** ✓
    ⇒ `SPOT sell 0.02997601` + `MARGIN sell 0.02997600`
      = **0.05995201** ≈ 原值 `0.059952` ✓

  旁证：
    · `SPOT` 的卖价 `52939.8/53816.4` vs `MARGIN` 的 `54293.8`
      ⇒ 差 2.6% ⇒ 同一批的话价格该相同 ✗
    · 净持仓：`0.045 − 0.05995201 = −0.01495201`
      ⇒ `0.029976 − 0.01495201 = 0.01502399`
      ⇒ 快照 `0.014988` ⇒ 差 `0.000036`（手续费）✓ 吻合

【怎么做】
  ① 找最新的 `trade_log.csv.bak-*`（`fix_trade_log_1203.py` 建的那个）✓
  ② 校验备份里 12-03 的 sell 是 **`0.059952`**（确认是改前的版本）✓
  ③ 复制回 `trade_log.csv` ✓
  ④ 验证 ✓

⚠️ **只回滚这一行** —— 但备份是**整文件**，所以：
   · 如果备份之后 `trade_log` 有**别的合法修改** ⇒ 会被一起回滚掉 ✗
   · ⇒ 所以本脚本**不用整文件 cp**，而是**只改那一行** ✓
     （从备份读回原值，写进当前文件）✓

【安全】
  · 先备份当前 `trade_log.csv` ⇒ `.pre-rollback-<ts>` ✓
  · 默认 **dry-run**，`--apply` 才写 ✓
  · 只匹配 1 行，0 行或多行 ⇒ 中止 ✗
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

DATE, SYMBOL, ACTION = "2026-12-03", "BTC-USDT", "sell"
#: 被改成的错值（用于校验「确实被改过」）
WRONG_QTY = 0.029976
#: 正确值（`SPOT 0.02997601 + MARGIN 0.02997600`）
RIGHT_QTY = 0.059952
RIGHT_PX = 53617.91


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

    print("=" * 60)
    print("### 回滚 `trade_log.csv` 的 12-03 sell（%s）"
          % ("APPLY" if args.apply else "dry-run"))
    if not TL.is_file():
        print("❌ 不存在：%s" % TL)
        return 1

    lines = TL.read_text(encoding="utf-8").splitlines()
    print("  文件 %s（%d 行）" % (TL.name, len(lines)))

    # ---------- ① 找当前那行 ----------
    print("\n### ① 当前 12-03 sell 行")
    hits = []
    for i, ln in enumerate(lines):
        p = ln.split(",")
        if (len(p) >= 5 and p[0].strip() == DATE
                and p[1].strip().upper() == SYMBOL
                and p[2].strip().lower() == ACTION):
            hits.append((i, p))
    if len(hits) != 1:
        print("  ✗ **中止** —— 期望 1 行，实际 %d 行 ✗" % len(hits))
        for i, p in hits:
            print("     行 %d：%s" % (i + 1, ",".join(p)))
        return 1
    idx, parts = hits[0]
    print("  行 %d：`%s`" % (idx + 1, ",".join(parts)))
    _q = float(parts[3])
    print("  当前 qty = **%g**" % _q)

    # ---------- ② 校验确实是错值 ----------
    print("\n### ② 校验")
    if abs(_q - WRONG_QTY) > 1e-6:
        if abs(_q - RIGHT_QTY) < 1e-6:
            print("  ✓ 当前已是**正确值** `%g` ⇒ 无需回滚 ✓" % RIGHT_QTY)
            return 0
        print("  ⚠️ 当前 `%g` 既不是错值也不是正确值 ⇒ **中止**（不猜）✗"
              % _q)
        return 1
    print("  ✓ 确认是错值 `%g` ⇒ 将回滚为 **%g**" % (WRONG_QTY, RIGHT_QTY))

    # ---------- ③ 找备份并核对 ----------
    print("\n### ③ 备份核对")
    baks = sorted(DATA.glob("trade_log.csv.bak-*"))
    if not baks:
        print("  ⚠️ **没有备份** ⇒ 用已知正确值 `%g`（来自 OKX 真相）✓"
              % RIGHT_QTY)
    else:
        _b = baks[-1]
        print("  最新备份：%s" % _b.name)
        _bl = [ln for ln in _b.read_text(encoding="utf-8").splitlines()
               if ln.startswith("%s,%s,%s," % (DATE, SYMBOL, ACTION))]
        if _bl:
            _bq = float(_bl[0].split(",")[3])
            print("  备份里的 qty = **%g**" % _bq)
            if abs(_bq - RIGHT_QTY) < 1e-6:
                print("  ✓ 与正确值一致 ⇒ 可放心回滚 ✓")
            else:
                print("  ⚠️ 备份里是 `%g`，与预期 `%g` 不符 ⇒ **中止** ✗"
                      % (_bq, RIGHT_QTY))
                return 1
        else:
            print("  ⚠️ 备份里没有该行 ⇒ 用已知正确值 ✓")

    # ---------- ④ 改写 ----------
    new_parts = list(parts)
    new_parts[3] = "%g" % RIGHT_QTY
    new_parts[4] = "%.2f" % RIGHT_PX
    new_line = ",".join(new_parts)
    print("\n### ④ 回滚")
    print("  改前：`%s`" % ",".join(parts))
    print("  改后：`%s`" % new_line)

    if not args.apply:
        print("\n[dry-run] 加 `--apply` 才写回 ✓")
        return 0

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bak2 = DATA / ("trade_log.csv.pre-rollback-%s" % ts)
    shutil.copy2(TL, bak2)
    print("\n  备份当前状态 ⇒ %s" % bak2.name)

    lines[idx] = new_line
    TL.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("  ✅ 已回滚（%d 行）" % len(lines))

    # ---------- ⑤ 验证 ----------
    print("\n### ⑤ 验证")
    _chk = TL.read_text(encoding="utf-8").splitlines()
    _h = [ln for ln in _chk
          if ln.startswith("%s,%s,%s," % (DATE, SYMBOL, ACTION))]
    for ln in _h:
        print("     `%s`" % ln)
    if len(_h) == 1 and abs(float(_h[0].split(",")[3]) - RIGHT_QTY) < 1e-6:
        print("\n✅ **回滚成功** ✓")
    else:
        print("\n❌ 验证失败 ✗")
        return 1
    print("\n  如需再撤：cp %s trade_log.csv" % bak2.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
