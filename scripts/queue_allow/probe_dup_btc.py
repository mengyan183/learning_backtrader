# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_dup_btc.py` ✓。

为什么放行（2026-12-21，用户要求）：✗

现象（12-18 简报）：
  `🔻 BTC ... 现价 **45557.3** ... 浮盈亏 -58.09 (-4.08%)`
  `🔻 BTC ... 现价 **46344.9** ... 浮盈亏 -34.48 (-2.42%)`
  `账户明细: ... **币2755** / 现金634｜⚠️ **未归因-1366**（持仓缺行）`
⇒ **同一天两个 BTC 行** ✗

查：
  ① positions.csv crypto 行（date >= 12-14）
  ② 重复检测 groupby(date, symbol)
  ③ accounts.csv crypto 行（date >= 12-14）
  ④ features.csv 12-16 起
  ⑤ putcall_daily_latest.csv 最后 6 行
  ⑥ vix.csv 最后 6 行

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
