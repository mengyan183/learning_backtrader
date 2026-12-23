# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/backfill_putcall_gap.py` ✓。

为什么放行（2026-12-23，用户要求）：✗

补 `putcall.csv` 的 **2019-10-07 → 2023-12-29**（1066 个交易日）空洞
数据源：CBOE `daily_options` JSON（2026-12-23 探针已确认 2019-2023 有数据 ✓）

⚠️ 节流：--sleep 0.5s / --max-seconds 1200 / 连续失败 8 次中止 / 可续跑
⚠️ 只写 `Data/raw/putcall_daily_gap.csv`（新文件）
   ⇒ build_putcall 的 glob `putcall_daily*.csv` 会读到 ✓
⚠️ 不打印密钥 ✓
"""
