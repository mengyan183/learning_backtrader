# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/backfill_btc_snapshots.py` ✓。

为什么放行（2026-12-11，用户决定补历史快照）：消除假交易 ✗

背景：
  · `positions.csv` 的 BTC 行**不连续**（12-03/04/07/08 缺、12-05/06 无快照）✗
  · `derive_trades` 按相邻日差集反推 ⇒ **假 sell + 假 buy** ✗
  · `merge_trades` 报 `反推有、合并无：2026-12-09|BTC|buy` ✗
  · 根因之一：OKX **7×24**，12-05（周六）真实买入 `0.015`，
    而旧代码用 `trading_date()` 归到 12-04 ⇒ **完全丢失** ✗
    （已在 `fix_1211ab` 修成 `crypto_date()` 自然日 ✓）

补什么：
  **只补 `positions.csv` 的 crypto BTC 行**（12-03/04/05/06/07/08 共 6 天）✓
  ⚠️ **不动 `accounts.csv`** ✗
     —— 12-03~07 的 crypto 净值**未知**（`accounts.csv` 没那些天）✗ 编不出来 ✓
     —— 而 `derive_trades` **只用 `qty`** ✓ ⇒ 补 `positions` 就够 ✓

数量来源（真实成交）：
  12-03/04: **0.014988**
  12-05/06/07/08: **0.029976**（12-05 周六买入 0.015）
  ⚠️ 12-08 的 `UNATTR` 行会被**替换**成 BTC 行 ✓

价格：用 `accAvgPx`（47495.26）**估算** ✓
  ⚠️ 不是当时真实价 ✗ 但 `derive_trades` 不用 price ✓
     `invest_research` 取**最新日期** ⇒ 不会用到这些历史行 ✓

安全：
  · 先备份 `positions.csv.bak-<ts>` ✓
  · **只插入缺失的行**（已有 BTC 的日期跳过）✓
  · 剔除 `UNATTR` 后替换 ✓
  · 默认 dry-run，要 `--apply` 才写 ✓

⚠️ 不打印密钥 ✓
"""
