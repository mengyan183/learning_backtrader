# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/fix_trade_log_1203.py` ✓。

为什么放行（2026-12-11，用户要求）：修正 `trade_log.csv` 里 12-03 的错误数量 ✗

错的来源：
  `trade_log.csv` 记：
    `2026-12-03,BTC-USDT,sell,**0.059952**,53617.91,okx_fills_agg` ✗
  OKX `fills-history` 的真相（12-03 共 6 条）：
    buy 0.015 / sell 0.00007601 / sell 0.0299 /
    buy 0.01288546 / buy 0.01116769 / buy 0.00594685
    ⇒ sell 合计 **0.02997601** ✓
  ⇒ `0.059952 = 2 × 0.02997601` ✗ **2 倍**
  根因：`okx_trades_probe` 遍历 `SPOT`/`MARGIN`/`SWAP` 时
    **没按 `fillId` 去重** ⇒ 同一批成交被算两次 ✗
    （已在 `fix_1211ap` 修 ✓）

改什么（**只 1 行**）：
  qty  `0.059952`   ⇒ `0.02997601`
  px   `53617.91`   ⇒ `52939.85`（按 OKX 真相重算的加权均价）

⚠️ **会写 `Data/trade_log.csv`** —— 但已做保护：
  · 先备份 `trade_log.csv.bak-<ts>` ✓
  · 默认 dry-run，`--apply` 才写 ✓
  · **只匹配 1 行**（`date=2026-12-03` + `symbol=BTC-USDT` + `action=sell`）
    ⇒ 0 行或多行 ⇒ **中止**（不猜）✗
  · 校验旧值必须是 `0.059952` ⇒ 不符则中止 ✗
  · 改完自动验证 ✓

⚠️ 不打印密钥 ✓
"""
