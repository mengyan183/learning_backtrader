# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/run_sync_crypto.py` ✓。

为什么放行（2026-12-14）：`sync_positions` 需要 `FG_SYNC_MODE=live` ✗

事故：`t-20261214-113755` 直接跑 `sync_positions.py --only-crypto --allow-overwrite`
  ⇒ 输出：
    `[sync] FG_SYNC_MODE=static：不调用任何外部 API（公司电脑模式）。`
    `[sync] 现有快照保持原样：accounts 108 行 / positions 260 行。`
  ⇒ **什么都没做** ✗ 而 `rc=0`（静默成功）⇒ **看不出失败** ✗

根因：`dispatch_task.py` 的 `run_script` **不支持传环境变量** ✗
  而 `sync_positions.main()`（733 行）读 `os.environ.get("FG_SYNC_MODE", "static")` ✗
  ⇒ 默认 `static` ⇒ 直接退出 ✓

⇒ 本包装：`os.environ["FG_SYNC_MODE"] = "live"` 后用 `runpy` 跑
  `sync_positions.py --only-crypto --allow-overwrite` ✓

为什么是这两个参数：
  · 补 `accounts.csv` 的 crypto **12-13 净值**（2032.75 → ≈2071）
  · 写 `positions.csv` 的 12-13 `price`（真实 `eqUsd/qty` ≈ 47522.40）
  ⚠️ 不加 `--only-crypto` ⇒ 会**同时重写股票 12-11** ✗
    ⇒ 拿的是**现在的**富途持仓 ⇒ 若 12-11 收盘后有交易
      ⇒ 12-11 历史被改成 12-14 的持仓 ✗
      ⇒ `derive_trades` 靠相邻日差集反推 ⇒ **凭空多出假交易** ✗
  ⇒ `--only-crypto` 让 `_skip_stock` **强制 True** ✓ 股票一行不动 ✓

⚠️ **会写 `Data/positions.csv` + `Data/accounts.csv`**（只 crypto 部分）✓
⚠️ 不打印密钥 ✓
"""
