# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_crypto_status.py` ✓。

为什么放行（2026-12-14，用户问「crypto 是否已补齐」）：✗

背景：
  · `fix_1212ae` 补了 12-12/13 的 **positions 行** ✓
    但 `price` 退回「当前价 46681.50」（= 12-11 的价）✗
  · `fix_1212af`（改价 + 日线不传 `after`/`before`）**task 还没跑** ✗
    （`t-20261214-110839.result.json` 不存在）
  · `accounts.csv` 的 crypto 净值**可能停在 12-11** ✗

查 5 项：
  ① `positions.csv` 的 crypto 行（12-10~14）
     ⇒ 12-12/13 的 `price` 是 46681.50（错）还是真实价
  ② `accounts.csv` 的 crypto 行（12-10~14）
     ⇒ 12-12/13 有没有净值行
  ③ OKX 当前 `eq` / `eqUsd` ⇒ 与 positions 最新行对比
  ④ OKX 日线（**不传 `after`/`before`**）⇒ 12-12/13 真实收盘价
     ⇒ 判断 `fix_1212af` 能否修好
  ⑤ 结论：还差什么 + 该用哪个方案

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
