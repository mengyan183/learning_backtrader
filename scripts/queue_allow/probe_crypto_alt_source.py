# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_crypto_alt_source.py` ✓。

为什么放行（2026-12-21，用户问 update_crypto 超时怎么解决）：✗

背景：
  `update_crypto` 7/7 超时（Nasdaq 服务端掐断）
  候选替代源：yfinance（fetch_vix_live 在用）、富途 OpenD（sync_futu 在用）

查：
  ① yfinance 是否已装
  ② yfinance 拉 BITX 最近 5 天
  ③ 富途 OpenD 拉 US.BITX 日线

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
