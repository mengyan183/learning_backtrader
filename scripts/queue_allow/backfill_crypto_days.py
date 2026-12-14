# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/backfill_crypto_days.py` ✓。

为什么放行（2026-12-14，用户问「今天能补齐周末 crypto 快照吗」）：✗

现状：
  `positions.csv` 的 crypto 行停在 **12-11** ✗
  12-12（周六）、12-13（周日）、12-14 都缺 ✗

根因（已修）：`sync_positions` 的 `or` bug
  ⇒ 股票 12-11 已存在 ⇒ **整体 return 0** ⇒ crypto 也不写 ✗
  ⇒ `fix_1212ab` 改成**分账户跳过** ✓

⇒ 但 `crypto_date()` 只返回**今天**（美东 12-13）✗
  ⇒ 跑 `sync_positions` 只能写 12-13，补不了 12-12 ✗
⇒ 所以需要本脚本按日期逐个补 ✓

已确认（2026-12-14 探针）：
  · OKX `fills-history` 在 **12-11~12-13 共 0 笔成交** ✓
  · OKX 当前 BTC `eq = 0.029976`（与 12-11 完全一致）✓
  ⇒ **周末无交易** ⇒ `qty` 一直是 `0.029976` ✓
  ⇒ 可以直接补快照（不用真跑 `sync_positions`）✓

price 用什么：
  **OKX 日线真实收盘价**（`history-candles?bar=1D`）✓
  ⚠️ OKX 日线是 **UTC**、我们 `date` 是**美东** ⇒ 差 5 小时 ⇒ 误差 <1% ✓
  ⚠️ 取不到日线时 ⇒ 退回最新行的 `price`（当前价）并标注 ✓

改什么：
  · 对 `--dates`（默认 `2026-12-12,2026-12-13`）
    · 已有 crypto 行 ⇒ **跳过** ✓
    · 没有 ⇒ 插入（`qty` 取**最新 crypto 行的 qty**）
  · **只改 `positions.csv`**，不动 `accounts.csv` ✗
    ⇒ crypto 净值未知 ⇒ 编不出来 ✓
    ⇒ 而 `derive_trades` 只用 `qty` ✓

⚠️ **会写 `Data/positions.csv`** —— 已做保护：
  · 先备份 `positions.csv.bak-cd-<ts>` ✓
  · 默认 dry-run，`--apply` 才写 ✓
  · 已有的日期**跳过**（幂等）✓
  · 改完验证 12-10~12-14 连续 ✓

⚠️ 不打印密钥 ✓
"""
