# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/unify_crypto_symbol.py` ✓。

为什么放行（2026-12-11，用户要求统一 symbol）：消除数据层不一致 ✗

背景：
  · `positions.csv` 里 crypto 的 `symbol` **两种格式并存** ✗
    - `sync_okx` 新写的 = **币种** `BTC` ✓
    - 历史手工/旧代码 = **交易对** `BTC-USDT` ✗
  · `derive_trades` 按 symbol 分组 ⇒ 同一天出现两个「标的」⇒
    `BTC` 凭空多一笔 buy、`BTC-USDT` 凭空多一笔 sell ✗
  · 对账报 `2026-12-03|BTC|buy`、`2026-12-05|BTC|buy` ✗
  · `fix_1211aj` 已在**对账层**加归一化兜住 ✓
    ⇒ 但**数据层仍不统一** ⇒ 本次统一 ✓

统一成 **`BTC`**（币种）：
  与 `sync_okx` 现行写法一致 ✓
  ⚠️ **不改 `trade_log.csv`** ✗ —— 那是真实流水，`BTC-USDT` 是交易对格式 ✓
     对账靠 `merge_trades._base_symbol()` 归一化 ✓

规则：只改 `account == "crypto"` 的行，
  `XXX-USDT` / `XXX-USDC` / `XXX-USD` ⇒ `XXX` ✓
  ⚠️ **不用 `split("-")[0]`** —— 会误伤 `BRK-B` 这类股票代码 ✗

⚠️ **会写 `Data/positions.csv`** —— 但：
  · 先备份 `.bak-<ts>` ✓
  · 默认 dry-run，`--apply` 才写 ✓
  · **只改 crypto 行**，股票行不碰 ✓
  · 若归一化后的名字与**股票标的冲突** ⇒ **中止**（需人工判断）✗
  · 打印改前/改后的 symbol 分布，可核对 ✓
"""
