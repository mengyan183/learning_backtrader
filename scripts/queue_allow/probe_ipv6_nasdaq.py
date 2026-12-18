# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_ipv6_nasdaq.py` ✓。

为什么放行（2026-12-18，用户要求）：✗

背景（12-18 探针）：
  DNS ✅（IPv4 + IPv6）→ TCP 443 ✅ 0.12s → HTTPS ❌ 15s 超时
  走代理 127.0.0.1:7890 也 ❌；cdn.cboe.com 直连 ✅

怀疑：urllib 先试 IPv6（无路由）⇒ 卡到超时

查：
  ① getaddrinfo 顺序（IPv6 在前？）
  ② 强制 IPv4 的 TCP 443
  ③ 强制 IPv6 的 TCP 443
  ④ 强制 IPv4 的 HTTPS GET
  ⑤ 强制 IPv6 的 HTTPS GET
  ⑥ curl -4 / -6

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
