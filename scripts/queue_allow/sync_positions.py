# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/sync_positions.py` ✓。

为什么放行（2026-12-14，用户要求补 crypto 12-13 的净值）：✗

背景：
  · `positions.csv` 的 crypto 到 **12-13** ✓（`fix_1212ae` 补的）
    但 12-12/13 的 `price` 是 `46681.5`（照抄 12-11）✗
  · `accounts.csv` 的 crypto **停在 12-11** ✗
    ⇒ 净值 2032.75，而真实应约 **2071**（BTC 涨了 2.7%）✗

要跑的命令：
  `sync_positions.py --only-crypto --allow-overwrite`
  · `--only-crypto` ⇒ **股票强制跳过**（不动富途）✓
  · `--allow-overwrite` ⇒ 允许重写 crypto 12-13 ✓
  ⇒ 补 accounts 的 crypto 12-13 净值 + positions 12-13 真实价 ✓

⚠️ 为什么必须 `--only-crypto`：
  光加 `--allow-overwrite` 会**同时重写股票 12-11** ✗
  ⇒ 拿的是**现在的**富途持仓 ⇒ 若 12-11 收盘后有交易
    ⇒ 12-11 历史被改成 12-14 的持仓 ✗
    ⇒ `derive_trades` 靠相邻日差集反推 ⇒ **凭空多出假交易** ✗
  （2026-11-20 教训的场景 ✓）

⚠️ **会写 `Data/positions.csv` + `Data/accounts.csv`**
  · 只写 crypto（`_skip_stock=True`、`_drop_stock=False`）✓
  · 股票一行不动 ✓
  · `sync_positions` 自身有备份机制 ✓

⚠️ 不打印密钥 ✓
"""
