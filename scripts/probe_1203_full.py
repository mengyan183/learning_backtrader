#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 12-03 的**全部**交易（**显式时间范围** + 正确分页）（2026-12-11）。

【为什么重查】
  用户说「OKX 上 12-03 有**多笔**买入和卖出操作」✗
  而我只查到 **8 条**（4 买 + 4 卖）✗

  根因（我的探针写错了）：
    ① `fills-history` **默认只返回最近 3 天** ✗
       12-03 距今天（12-11）**8 天** ⇒ 不传 `begin`/`end` **查不全** ✗
    ② 分页参数用错：我用了 `after`（**更新**方向）✗
       要拉**更早**的应该用 `before` ✗
    ③ `orders-history` / `account/bills` 同理，都要 `begin`/`end` ✓

  所以之前算出的「8 条 / 已实现 -269.46」**都建立在残缺数据上** ✗

【查什么】
  ① `fills-history` 的 SPOT/MARGIN/SWAP ⇒ `begin`=12-03 00:00、`end`=12-04 00:00
     **`limit=100` + `before` 分页拉到底** ✓
  ② `/account/bills` 同范围（含借币/还币/**利息**）
  ③ `/trade/orders-history` 同范围（含**已撤单/部分成交**）
  ④ 汇总：买卖各多少笔、总量、加权均价、手续费
  ⑤ 按成本 **62500** 核算**已实现盈亏**（三种口径）
  ⑥ 按「卖出均价」反推，看能否凑出用户说的 **-279.46**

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
COST = 62500.0
_TYPES = {1: "充值", 2: "提币", 3: "划转", 4: "小额兑换", 5: "交易",
          6: "闪兑", 7: "大宗", 8: "价差", 9: "借币", 10: "还币",
          11: "系统换币", 12: "策略划拨", 13: "大宗划拨",
          14: "跨币种保证金", 15: "交割", 16: "行权", 17: "期权行权",
          18: "资金费", 19: "自动换币", 20: "自动借币", 22: "手动换币",
          24: "跟单", 25: "跟单划转"}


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

    # 12-03 00:00 ~ 12-04 00:00 **北京时间**
    _tz8 = dt.timezone(dt.timedelta(hours=8))
    _b = dt.datetime(2026, 12, 3, tzinfo=_tz8)
    _e = dt.datetime(2026, 12, 4, tzinfo=_tz8)
    BEGIN = str(int(_b.timestamp() * 1000))
    END = str(int(_e.timestamp() * 1000))
    print("=" * 60)
    print("### 时间范围（北京时间）")
    print("  begin=%s  %s" % (BEGIN, _b.isoformat()))
    print("  end  =%s  %s" % (END, _e.isoformat()))

    def _d8(ts_ms):
        try:
            return dt.datetime.fromtimestamp(
                int(ts_ms) / 1000, dt.timezone.utc
            ).astimezone(_tz8).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:                             # noqa: BLE001
            return "?"

    # ---------- ① fills-history（显式范围 + before 分页）----------
    print("\n### ① `fills-history`（`begin`/`end` + `limit=100` + `before` 分页）")
    _all = []
    for inst_type in ("SPOT", "MARGIN", "SWAP"):
        _cursor = None
        _total = 0
        for _page in range(20):
            path = ("/api/v5/trade/fills-history?instType=%s"
                    "&begin=%s&end=%s&limit=100"
                    % (inst_type, BEGIN, END))
            if _cursor:
                path += "&before=%s" % _cursor
            try:
                r = sp._okx_request(creds, path)
            except Exception as e:                    # noqa: BLE001
                print("  %-6s ❌ %s" % (inst_type, str(e)[:100]))
                break
            data = r.get("data") or []
            print("  %-6s 第 %d 页 **%d 条**" % (inst_type, _page + 1, len(data)))
            if not data:
                break
            _total += len(data)
            for x in data:
                _all.append((inst_type, x))
            _cursor = data[-1].get("billId")
            if len(data) < 100 or not _cursor:
                break
        print("  %-6s ⇒ 合计 **%d 条**" % (inst_type, _total))

    print("\n  ⇒ 全部 **%d 条**，逐笔：" % len(_all))
    for t, x in sorted(_all, key=lambda y: int(y[1].get("ts") or 0)):
        print("     %s %-6s %-10s %-5s sz=%-12s px=%-10s fee=%s %s"
              % (_d8(x.get("ts")), t, x.get("instId"), x.get("side"),
                 x.get("fillSz"), x.get("fillPx"),
                 x.get("fee"), x.get("feeCcy")))

    # ---------- ② /account/bills ----------
    print("\n### ② `/account/bills`（含**借币/还币/利息**）")
    try:
        r = sp._okx_request(
            creds, "/api/v5/account/bills?begin=%s&end=%s&limit=100"
            % (BEGIN, END))
        rows = r.get("data") or []
        print("  code=%s | **%d 条**" % (r.get("code"), len(rows)))
        for x in sorted(rows, key=lambda y: int(y.get("ts") or 0)):
            _t = int(x.get("type") or 0)
            print("     %s %-8s %-6s %-10s balChg=%-14s bal=%s"
                  % (_d8(x.get("ts")), _TYPES.get(_t, "type=%s" % _t),
                     x.get("ccy"), x.get("instId"),
                     x.get("balChg"), x.get("bal")))
    except Exception as e:                            # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))

    # ---------- ③ orders-history ----------
    print("\n### ③ `/trade/orders-history`（含**已撤单**）")
    for inst_type in ("SPOT", "MARGIN"):
        try:
            r = sp._okx_request(
                creds, "/api/v5/trade/orders-history?instType=%s"
                       "&begin=%s&end=%s&limit=100"
                % (inst_type, BEGIN, END))
            rows = r.get("data") or []
            print("  %-6s code=%s | **%d 条**"
                  % (inst_type, r.get("code"), len(rows)))
            # 🔴 2026-12-11：**用 `fillTime` 不用 `cTime`** ✗✗
            #   事故：`orders-history` 显示 `2026-12-03 18:57 buy 0.015 @ 42000` ✗
            #     而 `fills-history` 里那笔在 **12-05** ✓ 差 1.5 天 ✗
            #   实测原始值（`probe_ctime.py`）：
            #     `cTime    = 1796295456797` ⇒ **12-03 18:57:36**（**下单**）
            #     `fillTime = 1796425754260` ⇒ **12-05 07:09:14**（**成交**）
            #   ⇒ **订单挂了两天**（12-03 挂 42000 的限价买、12-05 才成交）✓
            #   ⇒ `cTime` **不是** bug，是**语义不同** ✗ 我用错了 ✗
            #   ⇒ **对账/分析一律用 `fillTime`**（成交时刻）✓
            #   ⚠️ `fills-history` 的 `ts` 就是成交时刻 ✓ 所以生产代码没问题 ✓
            for x in sorted(rows, key=lambda y: int(
                    y.get("fillTime") or y.get("uTime") or 0)):
                _t = x.get("fillTime") or x.get("uTime")
                _note = ""
                if (x.get("fillTime") and x.get("cTime")
                        and int(x["fillTime"]) - int(x["cTime"]) > 3600000):
                    _note = "  ← **挂单 %.1f 天**" % (
                        (int(x["fillTime"]) - int(x["cTime"])) / 86400000.0)
                print("     %s %-10s %-5s sz=%-12s avgPx=%-10s "
                      "filled=%-10s state=%s%s"
                      % (_d8(_t), x.get("instId"),
                         x.get("side"), x.get("sz"), x.get("avgPx"),
                         x.get("accFillSz"), x.get("state"), _note))
        except Exception as e:                        # noqa: BLE001
            print("  %-6s ❌ %s" % (inst_type, str(e)[:120]))

    # ---------- ④ 汇总 ----------
    print("\n" + "=" * 60)
    print("### ④ 汇总")
    _sells = [x for t, x in _all if str(x.get("side")) == "sell"]
    _buys = [x for t, x in _all if str(x.get("side")) == "buy"]
    _sq = sum(float(x.get("fillSz") or 0) for x in _sells)
    _sv = sum(float(x.get("fillSz") or 0) * float(x.get("fillPx") or 0)
              for x in _sells)
    _bq = sum(float(x.get("fillSz") or 0) for x in _buys)
    _bv = sum(float(x.get("fillSz") or 0) * float(x.get("fillPx") or 0)
              for x in _buys)
    _fee_u = sum(abs(float(x.get("fee") or 0)) for t, x in _all
                 if str(x.get("feeCcy") or "").upper() == "USDT")
    _fee_b = sum(abs(float(x.get("fee") or 0)) for t, x in _all
                 if str(x.get("feeCcy") or "").upper() == "BTC")
    print("  卖 **%d 笔**：qty=**%.8f** 额=**%.2f** 均价=**%.2f**"
          % (len(_sells), _sq, _sv, _sv / _sq if _sq else 0))
    print("  买 **%d 笔**：qty=%.8f 额=%.2f 均价=%.2f"
          % (len(_buys), _bq, _bv, _bv / _bq if _bq else 0))
    print("  手续费：USDT **%.4f** ｜ BTC **%.8f**（≈%.2f USDT @62500）"
          % (_fee_u, _fee_b, _fee_b * COST))
    _fee_all = _fee_u + _fee_b * COST
    print("  ⇒ 手续费合计 ≈ **%.2f USDT**" % _fee_all)

    # ---------- ⑤ 三种口径 ----------
    print("\n### ⑤ 按成本 **%g** 核算**已实现**" % COST)
    print("  【A】卖出全部按 %g：" % COST)
    print("     %.2f − %.8f × %g − %.2f = **%.2f**"
          % (_sv, _sq, COST, _fee_all, _sv - _sq * COST - _fee_all))
    _fifo = min(_sq, 0.029976) * COST + max(0.0, _sq - 0.029976) * 53000
    print("  【B】FIFO（先用 10月 0.029976@%g，再 12-03 买入@53000）：" % COST)
    print("     成本 %.2f ⇒ **%.2f**"
          % (_fifo, _sv - _fifo - _fee_all))
    _only = min(_sq, 0.029976) * (_sv / _sq - COST) if _sq else 0
    print("  【C】只看「10月那部分」（%.6f 个）："
          % min(_sq, 0.029976))
    print("     %.2f − %.2f = **%.2f**" % (_only, _fee_all, _only - _fee_all))

    # ---------- ⑥ 反推 279.46 ----------
    print("\n### ⑥ 反推用户说的 **-279.46**")
    if _sq:
        _need = (_sv - _fee_all + 279.46) / _sq
        print("  若亏损 −279.46 ⇒ 卖出总成本 = %.2f ⇒ 每 BTC 成本 **%.2f**"
              % (_sv - _fee_all + 279.46, _need))
        print("  而 10月成本是 62500 ⇒ 差 **%.2f**" % (62500 - _need))
        print("  ⚠️ 若成本就是 62500 ⇒ 亏损应为 **%.2f**"
              % (_sv - _fee_all - _sq * COST))
    return 0


if __name__ == "__main__":
    sys.exit(main())
