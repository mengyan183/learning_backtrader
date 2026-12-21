#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测替代数据源能不能拿加密 ETF 价格（2026-12-21）。

【背景】
  `update_crypto` 7/7 超时（Nasdaq 服务端掐断）✗
  候选替代源：
    A. yfinance（`fetch_vix_live` 已在用）
    B. 富途 OpenD（`sync_futu` 在用，127.0.0.1:11111）

【查什么】
  ① yfinance 是否已装 + 版本
  ② yfinance 拉 BITX 最近 5 天（成功？）
  ③ 富途 OpenD 连接 + 拉 US.BITX 日线（成功？）
  ④ 打印各自的最后几行

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import sys


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    print("=" * 60)
    print("### ① yfinance")
    try:
        import yfinance as yf
        print("  ✅ yfinance 已装：%s" % getattr(yf, "__version__", "?"))
    except Exception as e:                                # noqa: BLE001
        print("  ❌ 未装：%s: %s" % (type(e).__name__, str(e)[:120]))
        yf = None

    if yf is not None:
        print("\n### ② yfinance 拉 BITX")
        try:
            t = yf.Ticker("BITX")
            h = t.history(period="5d")
            print("  rows=%d" % len(h))
            if len(h):
                print(h.tail(5).to_string())
        except Exception as e:                            # noqa: BLE001
            print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))

    print("\n" + "=" * 60)
    print("### ③ 富途 OpenD 拉 US.BITX 日线")
    try:
        import futu
        print("  futu 版本：%s" % getattr(futu, "__version__", "?"))
        from futu import OpenQuoteContext
        ctx = OpenQuoteContext(host="127.0.0.1", port=11111)
        try:
            from futu import KLType
            # 🔴 2026-12-21：`request_history_kline` 返回 **3 个值**
            #   （ret, data, page_req_key）✗ —— 我上次按 2 个解包 ⇒ ValueError ✗
            #   ⇒ 这里**兼容 2/3 元组** ✓（`get_history_kline` 是 2 元组）
            _r = ctx.request_history_kline(
                "US.BITX", start="2026-12-01", end="2026-12-21",
                ktype=KLType.K_DAY, max_count=30)
            ret = _r[0] if isinstance(_r, tuple) and len(_r) else _r
            data = _r[1] if isinstance(_r, tuple) and len(_r) > 1 else None
            print("  返回长度=%s  ret=%s"
                  % (len(_r) if isinstance(_r, tuple) else "?",
                     ret))
            if ret != futu.RET_OK:
                print("  ⚠️ futu 返回非 OK：%s" % (data,))
            if hasattr(data, "tail"):
                print("  rows=%d" % len(data))
                print(data.tail(5).to_string())
            else:
                print("  data=%r" % (data,))
        finally:
            try:
                ctx.close()
            except Exception:                             # noqa: BLE001
                pass
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
