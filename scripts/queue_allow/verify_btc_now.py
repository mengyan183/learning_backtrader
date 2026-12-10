# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/verify_btc_now.py` ✓。

为什么放行（2026-12-10）：**立刻**验证 `_covered` 修复，不等明天 ✗

背景：
  `fix_1209aj` 修了 `_covered` 没筛日期的 bug（历史有 BTC 行 ⇒ 当日跳过）✗
  但只有**每日链真跑一次**才能验证 ⇒ 用户要求现在就验 ✓

⚠️ **这个脚本会写盘** —— 但**只在安全前提下**：
  · 先打印 `trading_date()`
  · 若该日**已存在** ⇒ `sync_positions.py` **自己会拒绝覆盖** ✓ 不改任何东西
  · 若是**新日期** ⇒ 写入的是「**本来明天早上也会写**」的那一天 ✓ 无副作用
  · **不删除、不覆盖历史** ✓

做 5 件事：
  ① 打印 `trading_date()` + 该日是否已存在
  ② 真跑 `sync_positions.py`（`FG_SYNC_MODE=live`）
  ③ 查 `positions.csv` **最新日期**的 crypto 行（有 BTC 吗？有 UNATTR 吗？）
  ④ 查 `accounts.csv` 最新行
  ⑤ 查 `/tmp/fg_daily.log` 最近的 `[okx]` 行

⚠️ 不打印密钥 ✓
"""
