# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_putcall_after_fill.py` ✓。

为什么放行（2026-12-23，用户要求）：✗

`putcall_daily_gap.csv` 1066 行已补（2019-10-07 → 2023-12-29）✓
`putcall.csv` 重建 5064 条 ✓
`run_pipeline` 重建了 features.csv ✓（但 stdout 空 ✗）

查：
  ① putcall.csv 行数/范围/2020-2023 是否连续
  ② features 关键日期 putcall（空洞期/空洞后/最近）
  ③ features 最近 8 行（putcall / fg_index / zone / target_position）
  ④ putcall 全历史 min/max/mean/NaN

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
