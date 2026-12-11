#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 `orders-history` 的 `cTime` 原始值 vs 转换后（2026-12-11）。

【为什么】
  `orders-history` 显示 `2026-12-03 18:57:36 buy 0.015 @ 42000` ✗
  而 `fills-history` 里那笔 `42000` 的成交在 **12-05** ✓
  ⇒ 同一笔，日期差 1.5 天 ✗

  而 12-03 的 BTC 价是 **53000** ⇒ `42000` **不可能是** 12-03 的成交 ✗
  ⇒ 要么 OKX 的 `cTime` 语义不是「创建时间」✗
     要么我的转换错了 ✗
  ⇒ 必须看**原始毫秒值**才能判断 ✓

【查什么】
  ① `orders-history` 的**全部字段**（含 `cTime`/`uTime`/`fillTime`/`tradeId`）
     ⇒ 打印**原始字符串** + 按毫秒/秒两种方式转换 ✓
  ② `fills-history` 里 `42000` 那笔的 `ts` 原始值
     ⇒ 与订单的 `cTime` 对比 ✓
  ③ 用**毫秒**和**秒**分别转换，看哪个对 ✓
  ④ 明确结论：`cTime` 是「下单时间」还是「成交时间」？单位是毫秒还是秒？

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

    def _conv(raw, unit="auto"):
        """毫秒/秒自动判定（🔴 2026-12-11：**必须 auto** ✗）。

        事故：我原来硬编码 `unit="s"` 去「试一下」⇒ 把毫秒值当秒
          ⇒ `year 58892 is out of range` ⇒ **整个探针崩** ✗
        ⇒ 改成**按量级自动判定**：
          · `> 1e11` ⇒ 毫秒（2026 年的毫秒约 1.79e12）
          · 否则 ⇒ 秒 ✓
        """
        try:
            _n = float(str(raw).strip())
        except Exception:                             # noqa: BLE001
            return "?"
        if _n <= 0:
            return "?"
        if unit == "ms" or (unit == "auto" and _n > 1e11):
            _n = _n / 1000.0
        try:
            return dt.datetime.fromtimestamp(
                _n, dt.timezone.utc).astimezone(_tz8).strftime(
                    "%Y-%m-%d %H:%M:%S")
        except (ValueError, OSError, OverflowError):
            return "（超范围）"

    # ---------- ① orders-history 全字段 ----------
    print("=" * 60)
    print("### ① `orders-history` 的**原始字段**（SPOT，最近 100 条）")
    try:
        r = sp._okx_request(
            creds, "/api/v5/trade/orders-history?instType=SPOT&limit=100")
        rows = r.get("data") or []
        print("  code=%s | **%d 条**" % (r.get("code"), len(rows)))
        if rows:
            print("  字段清单：%s" % ", ".join(sorted(rows[0].keys())))
        for x in sorted(rows, key=lambda y: int(y.get("cTime") or 0)):
            print("\n  ---- ordId=%s ----" % x.get("ordId"))
            for k in ("cTime", "uTime", "fillTime", "tradeId",
                      "side", "sz", "accFillSz", "avgPx", "px",
                      "state", "instId"):
                if k in x:
                    print("     %-12s %s" % (k, x.get(k)))
            _c = x.get("cTime")
            print("     ⇒ cTime  = **%s**（**下单**时间）" % _conv(_c))
            if x.get("fillTime"):
                print("     ⇒ fillTime = **%s**（**成交**时间 ⇒ 对账该用这个）✓"
                      % _conv(x["fillTime"]))
            if x.get("uTime"):
                print("     ⇒ uTime  = %s（最后更新）" % _conv(x["uTime"]))
    except Exception as e:                            # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))

    # ---------- ② fills-history 里 42000 那笔 ----------
    print("\n" + "=" * 60)
    print("### ② `fills-history` 里 `42000` 那笔的 `ts`")
    try:
        r = sp._okx_request(
            creds, "/api/v5/trade/fills-history?instType=SPOT&limit=100")
        rows = r.get("data") or []
        _hit = [x for x in rows if abs(float(x.get("fillPx") or 0) - 42000) < 1]
        print("  共 **%d 条** `@42000`" % len(_hit))
        for x in _hit:
            print("     ts=%s ⇒ 毫秒：%s ｜ 秒：%s"
                  % (x.get("ts"), _conv(x.get("ts"), "ms"),
                     _conv(x.get("ts"), "s")))
            print("       side=%s sz=%s tradeId=%s ordId=%s"
                  % (x.get("side"), x.get("fillSz"),
                     x.get("tradeId"), x.get("ordId")))
    except Exception as e:                            # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))

    # ---------- ③ 结论 ----------
    print("\n" + "=" * 60)
    print("### ③ 判断")
    print("  · 若 `cTime` 按毫秒转换后 = **12-05** ⇒ 我之前的 `_d8` 有 bug ✗")
    print("  · 若 `cTime` 按毫秒转换后 = **12-03 18:57** ⇒ OKX 的 `cTime` 就是那样 ✗")
    print("     ⇒ 那 `42000` 的价与 12-03 不符 ⇒ 可能是**订单挂了两天**（12-03 下单、12-05 成交）✓")
    print("     ⇒ 而 `fills-history` 的 `ts` 是**成交时刻**（12-05）✓")
    print("  ⇒ **正确做法**：用 `fills-history` 的 `ts`，不用 `orders-history` 的 `cTime` ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
