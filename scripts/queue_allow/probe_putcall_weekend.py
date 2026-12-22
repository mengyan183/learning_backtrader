# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_putcall_weekend.py` ✓。

为什么放行（2026-12-22，用户要求）：✗

`fetch_putcall.scan_recent` 会跳过周末 ✓ ⇒ 数据里没有周六/周日行（正常）
用户要确认：**周末过后（周一）PUT-CALL 会不会断档/滞后异常** ✗

查：
  ① putcall.csv：行数、范围、周末行数、最近 12 行
  ② putcall_daily_latest.csv：最近 12 行
  ③ features.csv 的 putcall 列最近 20 行（NaN？）
  ④ 最近 30 个 features 日期：putcall.csv 有没有同天行
  ⑤ prices 有、putcall 没有的日期（2026）
  ⑥ features putcall 连续相等的段（ffill 痕迹）

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
