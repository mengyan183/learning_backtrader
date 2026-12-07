# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/merge_trades.py` ✓。

为什么放行（2026-12-07）：验证补记后**三源是否对得上** ✓

背景：
  · 12-03 的 8 笔成交已补记（`okx_fills_agg` 2 条）✓
  · 12-05 的 `buy 0.015 @ 42000` 刚补记 ✓
  · 但 `merge_trades --audit` 一直 **rc=1**（三源对不上）✗
  ⇒ 补完后是否恢复 rc=0，需要实测 ✓

⚠️ **只读** —— 只用 `--audit`，**不加 `--write`**（不写 `trade_log_merged.csv`）✓
⚠️ **不加 `--alert`** —— 避免推飞书告警打扰 ✓
⚠️ 它是「对账视图」，**永不覆盖原始表**（`trade_log.csv` / `trade_log_futu.csv`）✓
"""
