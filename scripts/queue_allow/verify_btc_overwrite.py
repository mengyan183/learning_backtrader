# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/verify_btc_overwrite.py` ✓。

为什么放行（2026-12-10，用户选**方案 A**）：验证 `_covered` 修复 ✗

背景：
  · `fix_1209aj` 修了 `_covered` 没筛日期的 bug（历史有 BTC 行 ⇒ 当日跳过）✗
  · 但 `trading_date()` 现在返回 **12-09**，而该日快照已存在
    ⇒ `sync_positions.py` **默认拒绝覆盖** ⇒ 无法验证 ✗
  · 用户选**方案 A**：**允许覆盖 12-09**，先备份 ✓

⚠️ **这个脚本会写盘** —— 但已按用户要求保护：
  ① **先备份** `accounts.csv` / `positions.csv`（带时间戳 `.bak-<ts>`）✓
  ② 再跑 `--allow-overwrite`
  ③ **不自动恢复** —— 留 `.bak` 供用户决定 ✓
  ④ 报告**净值变化**（今天价格覆盖 12-09 的代价）✓

代价（用户已知）：
  · `positions`：BTC 数量 **0.029976**（正确 ✓，12-05 后未变）
    价格用**今天**的（12-09 真实 ~50207，差 ~1%）✗
  · `accounts`：净值从 **2139.34** 变成今天的（差 ~12 元，0.6%）✗

回滚：
  ```bash
  cd <repo>/Data
  cp accounts.csv.bak-<ts> accounts.csv
  cp positions.csv.bak-<ts> positions.csv
  ```

⚠️ 不打印密钥 ✓
"""
