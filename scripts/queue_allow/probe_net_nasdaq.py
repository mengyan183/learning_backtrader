# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_net_nasdaq.py` ✓。

为什么放行（2026-12-18，用户要求）：✗

背景：
  `update_crypto` 7/7 个标的 `The read operation timed out` ✗
  `fetch.py`：
    · `_opener(url)` 按 **PROXY_HOSTS=("okx.com",)** 分流 ⇒ nasdaq 直连
    · `_get`：timeout=35s、retries=5 ⇒ 7×5×35 ≈ 1225s ⇒ 600s 超时

查：
  ① 环境变量里的代理
  ② DNS api.nasdaq.com
  ③ 直连 TCP 443（api.nasdaq.com / cdn.cboe.com）
  ④ 直连 HTTPS GET（15s）
  ⑤ 走本地代理 127.0.0.1:7890 的 HTTPS GET
  ⑥ 代理端口探测 127.0.0.1:7890 / 10.30.6.49:9090

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
