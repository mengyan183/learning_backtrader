#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 Nasdaq 超时是不是 IPv6 导致的（2026-12-18）。

【背景】
  12-18 探针（fix_1212bf）：
    DNS ✅（返回 IPv4 **+ IPv6**）
    TCP 443 ✅ 0.12s（socket.create_connection 会自动 fallback）
    直连 HTTPS ❌ 15.25s `The read operation timed out`
    走代理 127.0.0.1:7890 ❌ 同样超时
    cdn.cboe.com 直连 ✅ 1.30s 200

【关键怀疑】
  DNS 返回了 **IPv6**（2600:1415:...）✗
  ⇒ 而 `socket.create_connection` 会自动 fallback 到 IPv4 ✓（所以 ③ 成功）
  ⇒ 但 urllib 的 `open()` 也走 getaddrinfo ⇒ 如果它**先试 IPv6**
    ⇒ Mac 没有 IPv6 路由 ⇒ **卡到超时** ✗

【查什么】
  ① `getaddrinfo` 返回的顺序（IPv6 在前还是 IPv4 在前）
  ② **强制 IPv4** 的 TCP 443 连接（能否连通 + 耗时）
  ③ **强制 IPv6** 的 TCP 443 连接（能否连通 + 耗时）
  ④ **强制 IPv4** 的 HTTPS GET（monkeypatch getaddrinfo）
  ⑤ **强制 IPv6** 的 HTTPS GET
  ⑥ curl -4 / -6（如果可用）

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import socket
import ssl
import sys
import time
import urllib.request


def _resolve(host):
    infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    v4 = sorted({i[4][0] for i in infos if i[0] == socket.AF_INET})
    v6 = sorted({i[4][0] for i in infos if i[0] == socket.AF_INET6})
    return infos, v4, v6


def _https_get(url, timeout=15):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    op = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ctx))
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0", "Accept": "*/*",
        "Referer": "https://www.nasdaq.com/market-activity/"})
    t0 = time.time()
    try:
        with op.open(req, timeout=timeout) as r:
            body = r.read(200)
        return True, time.time() - t0, len(body)
    except Exception as e:                                # noqa: BLE001
        return False, time.time() - t0, "%s: %s" % (type(e).__name__,
                                                    str(e)[:90])


def _force_family(fam):
    """返回一个 monkeypatch 用的 getaddrinfo（只保留指定 family）"""
    orig = socket.getaddrinfo

    def patched(host, port, family=0, type=0, proto=0, flags=0):
        res = orig(host, port, family, type, proto, flags)
        return [r for r in res if r[0] == fam]
    return patched


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    print("=" * 60)
    print("### ① getaddrinfo 顺序")
    infos, v4, v6 = _resolve("api.nasdaq.com")
    print("  总数 %d：v4=%d  v6=%d" % (len(infos), len(v4), len(v6)))
    print("  v4:", v4[:4])
    print("  v6:", v6[:4])
    print("  前 6 个 family：", [i[0].name for i in infos[:6]])

    print("\n" + "=" * 60)
    print("### ②③ 强制 family 的 TCP 443 连接（5s）")
    for name, fam, ips in (("IPv4", socket.AF_INET, v4),
                           ("IPv6", socket.AF_INET6, v6)):
        for ip in ips[:2]:
            t0 = time.time()
            try:
                s = socket.socket(fam, socket.SOCK_STREAM)
                s.settimeout(5)
                s.connect((ip, 443))
                s.close()
                print("  %s %-28s ✅ %.2fs" % (name, ip, time.time() - t0))
            except Exception as e:                        # noqa: BLE001
                print("  %s %-28s ❌ %.2fs  %s: %s"
                      % (name, ip, time.time() - t0, type(e).__name__,
                         str(e)[:70]))

    print("\n" + "=" * 60)
    print("### ④⑤ 强制 family 的 HTTPS GET（15s）")
    url = ("https://api.nasdaq.com/api/quote/BITX/historical"
           "?assetclass=etf&fromdate=2026-12-16&limit=9999")
    for name, fam in (("IPv4", socket.AF_INET), ("IPv6", socket.AF_INET6)):
        _orig = socket.getaddrinfo
        socket.getaddrinfo = _force_family(fam)
        try:
            ok, dt, info = _https_get(url)
            print("  强制 %s ⇒ %s  %.2fs  %s"
                  % (name, "✅ 成功" if ok else "❌ 失败", dt, info))
        finally:
            socket.getaddrinfo = _orig

    print("\n" + "=" * 60)
    print("### ⑥ curl -4 / -6（如果可用）")
    import shutil
    import subprocess
    _c = shutil.which("curl") or "/usr/bin/curl"
    for flag in ("-4", "-6"):
        try:
            t0 = time.time()
            r = subprocess.run(
                [_c, flag, "-sS", "-o", "/dev/null", "-w", "%{http_code}",
                 "--max-time", "10", url],
                capture_output=True, text=True, timeout=15)
            print("  curl %s ⇒ rc=%s  %.2fs  out=%s  err=%s"
                  % (flag, r.returncode, time.time() - t0,
                     (r.stdout or "").strip()[:20],
                     (r.stderr or "").strip()[:70]))
        except Exception as e:                            # noqa: BLE001
            print("  curl %s ⇒ ❌ %s" % (flag, str(e)[:80]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
