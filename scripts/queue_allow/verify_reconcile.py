# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/verify_reconcile.py` ✓。

为什么放行（2026-12-11）：补完快照后验证对账告警是否消失 ✗

背景：
  · `merge_trades --audit` **只读** `Data/trade_log_derived.csv` ✗
    它**不重新生成**那个文件 ✗
  · 每日链顺序：`derive_trades --write` → `merge_trades --write --audit --alert`
  · 2026-12-11 实测：补完 `positions.csv` 后**只跑** `merge_trades --audit`
    ⇒ 仍报 `2026-12-09|BTC|buy` ✗
    ⇒ 因为 `trade_log_derived.csv` 还是**补快照之前**生成的 ✗
  ⇒ 必须先 `derive_trades --write` 再 `merge_trades --audit` ✓
  ⇒ 本脚本把两步串起来 ✓

⚠️ 会写 `Data/trade_log_derived.csv`（派生文件，可重生成 ✓）
⚠️ **不改** `trade_log.csv` / `positions.csv` ✓
⚠️ 不打印密钥 ✓
"""
