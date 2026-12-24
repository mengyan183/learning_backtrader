# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_walkforward_vals.py` ✓。

为什么放行（2026-12-24，用户要求）：✗

`pytest tests/test_walkforward_verdict_numbers.py` 红了 ✗：
  `blocked-registry.md 引用的 V-ATR 窗数 {(21, 28), (1, 4)} 与报告解析值 (20/29) 不一致`
⇒ 补 putcall 后 walk-forward 报告数字变了 ✗
⇒ 要拿**新的** V-ATR / V-VOL 窗数去改文档 ✓

查：用 walkforward_verdict.parse_report 解析报告，打印 TQQQ 各变体窗数

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
