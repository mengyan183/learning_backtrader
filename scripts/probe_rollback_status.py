#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""确认 `rollback_trade_log.py` 在 Mac 上跑了没（2026-12-11）。

【背景】
  `fix_trade_log_1203.py` 把 `trade_log.csv` 的
    `12-03,BTC-USDT,sell` 从 `0.059952` 错改成 `0.029976` ✗
  （`t-20261211-155620` 已跑完）

  而 `probe_fillid.py` 证明 `0.059952` 才是对的（`ordId` 交集 0 个）✓
  ⇒ 已发 `rollback_trade_log.py`（`fix_1211au`）回滚 ✓
  ⇒ 但 **task `t-20261211-161227` 没有 result** ⇒ 不确定跑了没 ✗

【查什么】
  ① `trade_log.csv` 里 `12-03,BTC-USDT,sell` 的**当前值**
     ⇒ `0.059952` = 已回滚 ✓
     ⇒ `0.029976` = **还没回滚** ✗
  ② `trade_log.csv` 的 **mtime**（判断最近有没有被写）
  ③ **备份文件**是否存在：
     · `.bak-20261211-155724`（改错前的备份）
     · `.pre-rollback-*`（回滚前的备份 ⇒ 有则说明回滚跑过 ✓）
  ④ `docs/task-queue/` 里 `t-20261211-161227*` 的**文件**（task 落地了没）
  ⑤ `/tmp/fg_daily.log` 里 `rollback` 相关行

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
TL = DATA / "trade_log.csv"
TASK = "t-20261211-161227"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import datetime as dt

    DATE, SYMBOL, ACTION = "2026-12-03", "BTC-USDT", "sell"
    print("=" * 60)

    # ---------- ① 当前值 ----------
    print("### ① `trade_log.csv` 的 12-03 sell **当前值**")
    if not TL.is_file():
        print("  ❌ 不存在：%s" % TL)
        return 1
    lines = TL.read_text(encoding="utf-8").splitlines()
    hits = [ln for ln in lines
            if ln.startswith("%s,%s,%s," % (DATE, SYMBOL, ACTION))]
    print("  文件 %d 行 | 匹配 **%d** 行" % (len(lines), len(hits)))
    for ln in hits:
        print("     `%s`" % ln)
    if len(hits) == 1:
        _q = float(hits[0].split(",")[3])
        print("\n  ⇒ qty = **%g**" % _q)
        if abs(_q - 0.059952) < 1e-6:
            print("     ✅ **已回滚**（正确值）✓")
        elif abs(_q - 0.029976) < 1e-6:
            print("     🔴 **还没回滚**（仍是错值）✗")
        else:
            print("     ⚠️ 既不是 0.059952 也不是 0.029976 ⇒ 需人工看 ✗")

    # ---------- ② mtime ----------
    print("\n### ② `trade_log.csv` 的 mtime")
    print("  **%s**"
          % dt.datetime.fromtimestamp(TL.stat().st_mtime)
          .strftime("%Y-%m-%d %H:%M:%S"))

    # ---------- ③ 备份 ----------
    print("\n### ③ 备份文件")
    for _pat in ("trade_log.csv.bak-*", "trade_log.csv.pre-rollback-*"):
        _bs = sorted(DATA.glob(_pat))
        print("  `%s` ⇒ **%d** 个" % (_pat, len(_bs)))
        for _b in _bs[-4:]:
            print("     %s" % _b.name)
    _pre = list(DATA.glob("trade_log.csv.pre-rollback-*"))
    if _pre:
        print("\n  ⇒ **有 `.pre-rollback-*`** ⇒ 回滚**跑过** ✓")
    else:
        print("\n  ⇒ **没有 `.pre-rollback-*`** ⇒ 回滚**没跑**（或没写备份）✗")

    # ---------- ④ task 文件 ----------
    print("\n### ④ `docs/task-queue/` 里 `%s*`" % TASK)
    _q = REPO / "docs" / "task-queue"
    _fs = sorted(_q.glob("%s*" % TASK)) if _q.is_dir() else []
    print("  文件 **%d** 个" % len(_fs))
    for _f in _fs:
        print("     %-52s %d 字节"
              % (_f.name, _f.stat().st_size))

    # ---------- ⑤ 日志 ----------
    print("\n### ⑤ `/tmp/fg_daily.log` 里 rollback 相关行")
    _log = Path("/tmp/fg_daily.log")
    if not _log.is_file():
        print("  ❌ 日志不存在")
    else:
        _txt = _log.read_text(encoding="utf-8", errors="replace")
        _h = [x for x in _txt.splitlines()
              if "rollback" in x.lower() or "回滚" in x
              or TASK in x]
        print("  共 **%d** 行" % len(_h))
        for x in _h[-8:]:
            print("     %s" % x[:170])
        if not _h:
            print("     （无）⇒ task 可能还没被 OpenClaw 拾取 ✗")

    # ---------- 结论 ----------
    print("\n" + "=" * 60)
    _cur = float(hits[0].split(",")[3]) if len(hits) == 1 else None
    if _cur is not None and abs(_cur - 0.059952) < 1e-6:
        print("✅ **回滚已完成** ⇒ `trade_log` 已恢复正确值 ✓")
    elif _pre:
        print("⚠️ 有 `.pre-rollback-*` 但值不对 ⇒ 回滚**跑了但失败** ✗")
        print("   ⇒ 看 `docs/task-queue/%s.result.json` 的报错 ✓" % TASK)
    else:
        print("🔴 **回滚未执行** ⇒ 需重新下发 task ✗")
        print("   ⇒ 或手工在 Mac 上跑：")
        print("      py scripts/rollback_trade_log.py --apply")
    return 0


if __name__ == "__main__":
    sys.exit(main())
