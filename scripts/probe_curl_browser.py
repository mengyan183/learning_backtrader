#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 curl 加浏览器头试 Nasdaq API（2026-12-18）。

【背景】
  · 12-18 探针：DNS ✅ / TCP ✅ 0.12s / 强制 IPv4 HTTPS ❌ 15s 超时
  · `curl -4` ⇒ rc=92 0.43s `HTTP/2 stream 1 was not closed cleanly: INTERNAL_ERROR`
    ⇒ TCP/TLS 通、请求发出去了、**服务端掐断响应流** ✗
  ⇒ 怀疑：**UA / Referer / HTTP 版本** 被 Akamai 反爬拦了

【试 4 组】
  A. 默认 UA（baseline，已知 rc=92）
  B. **浏览器头 + HTTP/2**（curl 默认）
  C. **浏览器头 + HTTP/1.1**（--http1.1）
  D. **代码里的头**（UA "Mozilla/5.0" + Referer nasdaq + Accept */*）+ HTTP/1.1

  每组都打印：rc / 耗时 / HTTP 状态码 / 响应前 200 字节

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import subprocess
import sys
import time

URL = ("https://api.nasdaq.com/api/quote/BITX/historical"
       "?assetclass=etf&fromdate=2026-12-16&limit=9999")

BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
              "AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")


def _run(label, args):
    cmd = ["curl", "-4", "-sS", "--max-time", "15",
           "-w", "\n__HTTP__%{http_code}__T__%{time_total}",
           "-D", "/dev/stderr"] + args + [URL]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        dt = time.time() - t0
        out = (r.stdout or "")
        err = (r.stderr or "")
        # 截取 __HTTP__ 标记
        _code = _t = "?"
        if "__HTTP__" in out:
            _seg = out.split("__HTTP__")[-1]
            _code = _seg.split("__T__")[0]
            _t = _seg.split("__T__")[-1]
            out = out.split("__HTTP__")[0]
        print("\n=== %s ===" % label)
        print("  rc=%s  耗时=%.2fs  http=%s  curl_time=%s"
              % (r.returncode, dt, _code, _t))
        print("  body[0:200]: %r" % out[:200])
        _errlines = [x for x in err.splitlines()
                     if x.startswith(("HTTP/", "curl:", "<"))][:6]
        if _errlines:
            print("  err: %s" % " | ".join(x[:110] for x in _errlines))
    except Exception as e:                                # noqa: BLE001
        print("\n=== %s ===\n  ❌ %s: %s" % (label, type(e).__name__,
                                            str(e)[:100]))


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    print("URL:", URL)

    # A. 默认 UA（baseline）
    _run("A. 默认 UA（baseline）", [])

    # B. 浏览器头 + HTTP/2
    _run("B. 浏览器头 + HTTP/2", [
        "-H", "User-Agent: " + BROWSER_UA,
        "-H", "Accept: application/json, text/plain, */*",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", "Referer: https://www.nasdaq.com/market-activity/etf/bitx",
        "-H", "Origin: https://www.nasdaq.com",
        "-H", "Sec-Fetch-Site: same-site",
        "-H", "Sec-Fetch-Mode: cors",
        "-H", "Sec-Fetch-Dest: empty",
    ])

    # C. 浏览器头 + HTTP/1.1
    _run("C. 浏览器头 + HTTP/1.1", [
        "--http1.1",
        "-H", "User-Agent: " + BROWSER_UA,
        "-H", "Accept: application/json, text/plain, */*",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", "Referer: https://www.nasdaq.com/market-activity/etf/bitx",
        "-H", "Origin: https://www.nasdaq.com",
    ])

    # D. 代码里的头（同 _get）+ HTTP/1.1
    _run("D. 代码头 + HTTP/1.1", [
        "--http1.1",
        "-H", "User-Agent: Mozilla/5.0",
        "-H", "Accept: */*",
        "-H", "Referer: https://www.nasdaq.com/market-activity/",
        "-H", "Accept-Language: en-US,en;q=0.9",
    ])
    return 0


if __name__ == "__main__":
    sys.exit(main())
