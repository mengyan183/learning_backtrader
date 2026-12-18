#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 Nasdaq 超时的网络/代理原因（2026-12-18）。

【背景】
  `update_crypto` 7/7 个标的 `The read operation timed out` ✗
  `fetch.py`：
    · `_opener(url)` 按 **PROXY_HOSTS=("okx.com",)** 分流
      ⇒ nasdaq **直连**（ProxyHandler({}) 显式不用代理）✗
    · `_get`：timeout=**35s**、retries=**5**
      ⇒ 7 标的 × 5 次 × 35s ≈ 1225s ⇒ 600s 超时 ✗

【查什么】
  ① 环境变量里的代理（task runner 的 plist 设了 HTTP_PROXY=127.0.0.1:7890）
  ② DNS：api.nasdaq.com 能否解析
  ③ 直连 TCP 443（socket，8s 超时）
  ④ 直连 HTTPS GET（urllib，15s）—— 同 `_get` 但单次
  ⑤ 走本地代理 127.0.0.1:7890 的 HTTPS GET（15s）
  ⑥ 对照：直连 cdn.cboe.com（fetch_sentiment 用的，刚才是成功的）
  ⑦ 代理端口探测：127.0.0.1:7890 / 10.30.6.49:9090

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import socket
import ssl
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import os

    print("=" * 60)
    print("### ① 环境变量里的代理")
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
              "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy",
              "FG_PROXY"):
        v = os.environ.get(k)
        if v is not None:
            print("  %-12s = %s" % (k, v))

    print("\n" + "=" * 60)
    print("### ② DNS：api.nasdaq.com")
    try:
        t0 = time.time()
        info = socket.getaddrinfo("api.nasdaq.com", 443, type=socket.SOCK_STREAM)
        ips = sorted({x[4][0] for x in info})
        print("  ✅ 解析成功（%.2fs）：%s" % (time.time() - t0, ips[:5]))
    except Exception as e:                                # noqa: BLE001
        print("  ❌ 解析失败：%s: %s" % (type(e).__name__, str(e)[:120]))

    print("\n" + "=" * 60)
    print("### ③ 直连 TCP 443（8s）")
    for host in ("api.nasdaq.com", "cdn.cboe.com"):
        try:
            t0 = time.time()
            s = socket.create_connection((host, 443), timeout=8)
            s.close()
            print("  %-20s ✅ 连接成功（%.2fs）" % (host, time.time() - t0))
        except Exception as e:                            # noqa: BLE001
            print("  %-20s ❌ %s: %s" % (host, type(e).__name__, str(e)[:80]))

    print("\n" + "=" * 60)
    print("### ④ 直连 HTTPS GET（15s）—— 同 `_get` 单次")

    def _get_direct(url, timeout=15):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        op = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ctx))
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "*/*",
            "Referer": "https://www.nasdaq.com/market-activity/",
            "Accept-Language": "en-US,en;q=0.9"})
        t0 = time.time()
        try:
            with op.open(req, timeout=timeout) as r:
                body = r.read(200)
            return True, time.time() - t0, len(body)
        except Exception as e:                            # noqa: BLE001
            return False, time.time() - t0, "%s: %s" % (type(e).__name__,
                                                        str(e)[:100])

    _u = ("https://api.nasdaq.com/api/quote/BITX/historical"
          "?assetclass=etf&fromdate=2026-12-16&limit=9999")
    ok, dt, info = _get_direct(_u)
    print("  api.nasdaq.com  ⇒ %s  %.2fs  %s"
          % ("✅ 成功" if ok else "❌ 失败", dt, info))
    ok2, dt2, info2 = _get_direct("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv")
    print("  cdn.cboe.com    ⇒ %s  %.2fs  %s"
          % ("✅ 成功" if ok2 else "❌ 失败", dt2, info2))

    print("\n" + "=" * 60)
    print("### ⑤ 走本地代理 127.0.0.1:7890")
    _p = "http://127.0.0.1:7890"

    def _get_proxy(url, proxy, timeout=15):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        op = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}),
            urllib.request.HTTPSHandler(context=ctx))
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0", "Accept": "*/*"})
        t0 = time.time()
        try:
            with op.open(req, timeout=timeout) as r:
                body = r.read(200)
            return True, time.time() - t0, len(body)
        except Exception as e:                            # noqa: BLE001
            return False, time.time() - t0, "%s: %s" % (type(e).__name__,
                                                        str(e)[:100])

    okp, dtp, infop = _get_proxy(_u, _p)
    print("  nasdaq via 127.0.0.1:7890 ⇒ %s  %.2fs  %s"
          % ("✅ 成功" if okp else "❌ 失败", dtp, infop))

    print("\n" + "=" * 60)
    print("### ⑥ 代理端口探测")
    for h, port in (("127.0.0.1", 7890), ("10.30.6.49", 9090)):
        try:
            s = socket.create_connection((h, port), timeout=3)
            s.close()
            print("  %s:%d  ✅ 可连" % (h, port))
        except Exception as e:                            # noqa: BLE001
            print("  %s:%d  ❌ %s: %s" % (h, port, type(e).__name__,
                                         str(e)[:80]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
