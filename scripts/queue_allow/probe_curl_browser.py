# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_curl_browser.py` ✓。

为什么放行（2026-12-18，用户要求）：✗

背景：
  `curl -4` ⇒ rc=92 0.43s `HTTP/2 stream 1 was not closed cleanly: INTERNAL_ERROR`
  ⇒ TCP/TLS 通、服务端掐断响应流
  ⇒ 怀疑 UA / Referer / HTTP 版本 被 Akamai 反爬拦了

试 4 组：
  A. 默认 UA（baseline）
  B. 浏览器头 + HTTP/2
  C. 浏览器头 + HTTP/1.1
  D. 代码里的头 + HTTP/1.1

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
