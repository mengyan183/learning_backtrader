#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读 `evolution/walkforward-report.md` 的 TQQQ 变体窗数（2026-12-24）。

【为什么】
  `pytest tests/test_walkforward_verdict_numbers.py` 红了 ✗：
    `blocked-registry.md 引用的 V-ATR 窗数 {(21, 28), (1, 4)} 与报告解析值 (20/29) 不一致`
  ⇒ 补 putcall 后 walk-forward 报告数字变了 ✗
  ⇒ 要拿**新的** V-ATR / V-VOL 窗数去改文档 ✓

【查什么】
  用 `fg_system.backtest.walkforward_verdict.parse_report` 解析报告
  打印 TQQQ 的每个变体：degraded / effective / total / warmup

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    sys.path.insert(0, str(REPO))
    from fg_system.backtest.walkforward_verdict import parse_report

    p = REPO / "evolution" / "walkforward-report.md"
    txt = p.read_text(encoding="utf-8")
    res = parse_report(txt)
    print("报告段数：%d" % len(res))
    print("%-8s %-10s %6s %6s %6s %6s %6s"
          % ("标的", "变体", "劣化", "有效", "总窗", "warmup", "声明"))
    for (sym, var), v in sorted(res.items()):
        if sym == "TQQQ":
            print("%-8s %-10s %6d %6d %6d %6d %6d"
                  % (sym, var, v.degraded, v.effective, v.total,
                     v.warmup, v.declared_not_degraded))
    # 也打印报告头部（看生成日期）
    print("\n--- 报告头 5 行 ---")
    for ln in txt.splitlines()[:5]:
        print(ln[:120])
    return 0


if __name__ == "__main__":
    sys.exit(main())
