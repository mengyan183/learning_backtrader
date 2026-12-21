# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_feat_dates.py` ✓。

为什么放行（2026-12-21，用户要求）：✗

`run_pipeline` 返回 rc=0，但 **stdout 为空** ✗ ⇒ 看不到结果
要确认：crypto_features.csv / portfolio_features.csv 是否到 **12-18**
       features.csv 的 putcall 是否**没被改坏**

查：
  ① Data/crypto_features.csv：行数 + 最后 5 个日期
  ② Data/portfolio_features.csv：行数 + 最后 5 个日期
  ③ Data/features.csv：最后 5 行（date / putcall / fg_index）
  ④ 每个文件的 mtime

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
