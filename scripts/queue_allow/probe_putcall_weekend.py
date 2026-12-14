# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_putcall_weekend.py` ✓。

为什么放行（2026-12-14）：查两件独立的事 ✗

## ① PUT-CALL 从 15.1 → 38.0（一天内翻倍多）

  简报对比：
    · 12-11 那份：`PUT-CALL **15.1** 极度恐惧(T-1)〔12-10〕`
    · 12-14 那份：`PUT-CALL **38.0** 恐惧`
  而 VIX/TERM/PRICE **完全没变**（15.7 / 12.8 / 6.5）✗
  ⇒ 说明**只有 PUT-CALL 更新了** ✗

  查：`features.csv` 的 put_call 列 + `raw/` 下源文件 + 单位

## ② 周末（12-12 周六 / 12-13 周日）crypto 快照能不能补

  现状：`positions.csv` 最新 crypto = **12-11** ✗
  根因（已修）：`sync_positions` 的 `or` bug ⇒ `fix_1212ab` 改分账户跳过 ✓

  ⇒ 但 `crypto_date()` 只返回**今天**（美东 12-13）✗
    ⇒ 只能补 **12-13**，补不了 **12-12** ✗

  查：
    · `positions.csv` 12-10~14 的 crypto 行
    · **OKX 12-11~12-13 有没有成交**
      ⇒ 无 ⇒ `qty` 不变 ⇒ 可直接补快照 ✓
      ⇒ 有 ⇒ 必须真跑 `sync_positions` ✓
    · OKX 当前 BTC `eq` ⇒ 与 `0.029976` 对比

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
