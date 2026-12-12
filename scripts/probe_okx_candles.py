#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 OKX 拉 12-03~08 的**真实日线价**（2026-12-12）。

【为什么】
  `positions.csv` 的 12-03~08 那 6 行是 `backfill_btc_snapshots.py` 补的 ✗
  `price` 当时填的是 `accAvgPx`（成本价）⇒ **不是当时真实价** ✗
  ⇒ 浮亏显示 `-24%`（12-03/04）和 `0%`（12-05~08）✗ 都是假的 ✓

  用户问：「能从 OKX API 拿到 12-03/04 的真实价吗？」✓

【能不能】
  能 ✓ —— `/api/v5/market/history-candles`
    · `candles` 只保留**最近 1440 根**（1D ⇒ 约 4 年 ✓ 够）
    · `history-candles` 更久 ✓ 本探针用这个

  ⚠️ **时区歧义**（必须先说清）：
    · 我们的 `date` = **美东自然日** ⇒ 12-03 = `12-03 05:00 UTC ~ 12-04 05:00 UTC`
    · OKX 日线 = **UTC 自然日** ⇒ 12-03 = `12-03 00:00 UTC ~ 12-04 00:00 UTC`
    ⇒ 差 **5 小时** ✗ ⇒ 用 OKX 的「12-03 收盘」≈ 我们要的，但**不完全等于** ✓
    ⚠️ 作为**历史行的展示价**足够 ✓（影响 <1%）

【查什么】
  ① `BTC-USDT` 的日线（12-02 ~ 12-10），打印**开/高/低/收/量**
  ② 明确给出每天该用哪个价（**收盘价** = `close`）
  ③ 与 `positions.csv` 现在填的 `47495.26` 对比，看差多少
  ④ 给出**建议的改法**（如果值得改）

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
from __future__ import annotations

import importlib.util as u
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
SP = REPO / "scripts" / "sync_positions.py"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import datetime as dt

    spec = u.spec_from_file_location("sp", str(SP))
    sp = u.module_from_spec(spec)
    spec.loader.exec_module(sp)
    creds = sp._okx_creds()
    if not creds:
        print("❌ 无凭据")
        return 1

    _tz8 = dt.timezone(dt.timedelta(hours=8))
    # 12-02 ~ 12-10（UTC 日线）
    _b = dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc)
    _e = dt.datetime(2026, 12, 11, tzinfo=dt.timezone.utc)
    AFTER = str(int(_b.timestamp() * 1000))
    BEFORE = str(int(_e.timestamp() * 1000))

    print("=" * 60)
    print("### ① `BTC-USDT` 日线（`history-candles`，UTC）")
    print("  区间：%s ~ %s（UTC）"
          % (_b.strftime("%Y-%m-%d"), _e.strftime("%Y-%m-%d")))
    try:
        r = sp._okx_request(
            creds,
            "/api/v5/market/history-candles?instId=BTC-USDT&bar=1D"
            "&after=%s&before=%s&limit=100" % (AFTER, BEFORE))
        rows = r.get("data") or []
        print("  code=%s | **%d 根**" % (r.get("code"), len(rows)))
        if not rows:
            print("  ⚠️ **空** ⇒ 可能参数方向反了（OKX 的 `after`/`before` 语义特殊）")
            print("     试试不带参数：")
            r2 = sp._okx_request(
                creds,
                "/api/v5/market/history-candles?instId=BTC-USDT&bar=1D"
                "&limit=100")
            rows = r2.get("data") or []
            print("     ⇒ **%d 根**" % len(rows))
        # OKX 返回 [[ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm], ...]
        # 按时间**升序**排
        _p = []
        for x in rows:
            try:
                _ts = int(x[0])
                _d = dt.datetime.fromtimestamp(
                    _ts / 1000, dt.timezone.utc).date()
                _p.append((_d, float(x[1]), float(x[2]), float(x[3]),
                           float(x[4])))
            except Exception:                         # noqa: BLE001
                continue
        _p.sort()
        print("\n  日期(UTC)    开        高        低        **收**")
        for _d, _o, _h, _l, _c in _p:
            print("  %s  %-9.2f %-9.2f %-9.2f **%.2f**"
                  % (_d, _o, _h, _l, _c))

        # ② 结论：12-03~08 的收盘价
        print("\n### ② 建议填入 `positions.csv` 的价（用**收盘价**）")
        _want = ["2026-12-03", "2026-12-04", "2026-12-05",
                 "2026-12-06", "2026-12-07", "2026-12-08"]
        _px = {str(_d): _c for _d, _o, _h, _l, _c in _p}
        for _w in _want:
            _v = _px.get(_w)
            print("  %s  ⇒ %s"
                  % (_w, ("**%.2f**" % _v) if _v else "**无数据** ✗"))

        # ③ 与现在填的 47495.26 对比
        print("\n### ③ 与现在填的 `47495.26` 对比")
        for _w in _want:
            _v = _px.get(_w)
            if not _v:
                continue
            print("  %s  真实 %.2f  vs  现在 47495.26 ⇒ 差 **%+.2f（%+.2f%%）**"
                  % (_w, _v, _v - 47495.26,
                     (_v / 47495.26 - 1) * 100))

        # ④ 建议
        print("\n### ④ 建议")
        _ok = [w for w in _want if _px.get(w)]
        if len(_ok) >= 4:
            print("  ✅ **能拿到 %d/%d 天** ⇒ 可以补真实价 ✓" % (len(_ok), len(_want)))
            print("     ⚠️ 但要注意：")
            print("       · OKX 日线是 **UTC**，我们 `date` 是**美东自然日**")
            print("         ⇒ 差 5 小时 ⇒ 「12-03 收盘」不完全等于我们的 12-03 ✓")
            print("       · 这些是**历史行**，`invest_research` 只取**最新日期**")
            print("         ⇒ **不影响简报** ✓ 只在「OKX 连续挂几天」时才会用到 ✓")
            print("     ⇒ 我的判断：**可补，但优先级低** ✓")
        else:
            print("  ⚠️ 只拿到 %d/%d 天 ⇒ 不建议补（数据不全）" % (len(_ok), len(_want)))
    except Exception as e:                            # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
