#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 12-03 的**全部**交易/流水，核算「已实现亏损 279.46」（2026-12-11）。

【为什么】
  用户说：10月均价 **62500**、12月卖出均价 **54293.8**、
          **已实现亏损 279.46**（含手续费）
  而我按 `fills-history` 算出来是 **-207 ~ -109** ✗ 差 ~70-170
  ⇒ 说明**我漏了记录** ✗

  已知（之前探针，`limit=50` 且**未分页**）：
    SPOT   6 条：buy 0.015 / sell 0.00007601 / sell 0.0299 /
                 buy 0.0128855 / buy 0.0111677 / buy 0.00594685
    MARGIN 2 条：sell 0.027276 / sell 0.0027
  ⇒ 合计 sell 0.059952 @ 加权 53617.9

  可能的漏项：
    ① `fills-history` **分页**（`limit=50` + `after`/`before`）
    ② `/account/bills`（**账户流水**，含 `type=5` 交易、`type=9/10` 借币还币）
       ⚠️ 我之前查的是 `/asset/bills`（**资金流水**）⇒ **不同接口** ✗
    ③ `/trade/orders-history`（含**已撤单/部分成交**）
    ④ **借币利息**（MARGIN 卖出后要还币 ⇒ 利息算亏损）

【查什么】
  ① `fills-history` 的 SPOT/MARGIN/SWAP **全量**（分页拉到底）
  ② `/account/bills` 的 12-03 全部（按 `type` 分类）
  ③ `/trade/orders-history` 的 12-03
  ④ 按「成本 62500」核算**已实现盈亏**，看能否凑出 **279.46**
  ⑤ 逐笔明细（供人工核对）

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
D = "2026-12-03"
COST = 62500.0

#: `/account/bills` 的 `type` 中文名（OKX 文档）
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

    def _d8(ts_ms):
        return dt.datetime.fromtimestamp(
            int(ts_ms) / 1000, dt.timezone.utc
        ).astimezone(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d")

    # ---------- ① fills-history 全量（分页）----------
    print("=" * 60)
    print("### ① `fills-history` 全量（**分页拉到底**）")
    _all = []
    for inst_type in ("SPOT", "MARGIN", "SWAP"):
        _seen = set()
        _cursor = None
        for _page in range(10):                     # 最多 10 页 × 100
            path = ("/api/v5/trade/fills-history?instType=%s&limit=100"
                    % inst_type)
            if _cursor:
                path += "&after=%s" % _cursor
            try:
                r = sp._okx_request(creds, path)
            except Exception as e:                  # noqa: BLE001
                print("  %-6s ❌ %s" % (inst_type, str(e)[:100]))
                break
            data = r.get("data") or []
            if not data:
                break
            _new = 0
            for x in data:
                _k = (x.get("tradeId"), x.get("ts"), x.get("fillSz"))
                if _k in _seen:
                    continue
                _seen.add(_k)
                _new += 1
                _all.append((inst_type, x))
            _cursor = data[-1].get("billId") or data[-1].get("tradeId")
            print("  %-6s 第 %d 页 %d 条（新增 %d）"
                  % (inst_type, _page + 1, len(data), _new))
            if len(data) < 100 or not _cursor:
                break
    _d = [(t, x) for t, x in _all if _d8(x.get("ts")) == D]
    print("  ⇒ **%s 共 %d 条**" % (D, len(_d)))
    for t, x in sorted(_d, key=lambda y: int(y[1].get("ts") or 0)):
        print("     %-6s %-10s %-5s sz=%-12s px=%-10s fee=%-14s feeCcy=%s"
              % (t, x.get("instId"), x.get("side"), x.get("fillSz"),
                 x.get("fillPx"), x.get("fee"), x.get("feeCcy")))

    # ---------- ② /account/bills（**账户**流水，不是 asset）----------
    print("\n### ② `/account/bills`（**账户**流水 —— 我之前查的是 `/asset/bills` ✗）")
    try:
        r = sp._okx_request(creds, "/api/v5/account/bills?limit=100")
        rows = r.get("data") or []
        print("  code=%s | 总 %d 条" % (r.get("code"), len(rows)))
        _h = [(x, _d8(x.get("ts"))) for x in rows if _d8(x.get("ts")) == D]
        print("  ⇒ **%s 共 %d 条**" % (D, len(_h)))
        for x, _dd in sorted(_h, key=lambda y: int(y[0].get("ts") or 0)):
            _t = int(x.get("type") or 0)
            print("     %-12s %-6s %-10s %-10s balChg=%-12s bal=%s"
                  % (_dd, _TYPES.get(_t, "type=%s" % _t),
                     x.get("ccy"), x.get("instId"),
                     x.get("balChg"), x.get("bal")))
    except Exception as e:                          # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))

    # ---------- ③ orders-history ----------
    print("\n### ③ `/trade/orders-history`（含已撤/部分成交）")
    try:
        r = sp._okx_request(
            creds, "/api/v5/trade/orders-history?instType=SPOT&limit=100")
        rows = r.get("data") or []
        print("  SPOT code=%s | 总 %d 条" % (r.get("code"), len(rows)))
        _h = [(x, _d8(x.get("cTime"))) for x in rows
              if _d8(x.get("cTime")) == D]
        print("  ⇒ **%s 共 %d 条**" % (D, len(_h)))
        for x, _dd in sorted(_h, key=lambda y: int(y[0].get("cTime") or 0)):
            print("     %-12s %-10s %-5s sz=%-12s avgPx=%-10s state=%s"
                  % (_dd, x.get("instId"), x.get("side"),
                     x.get("sz"), x.get("avgPx"), x.get("state")))
    except Exception as e:                          # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))

    # ---------- ④ 按成本 62500 核算已实现盈亏 ----------
    print("\n" + "=" * 60)
    print("### ④ 按成本 **%g** 核算**已实现**盈亏" % COST)
    _sells = [x for t, x in _d if str(x.get("side")) == "sell"]
    _buys = [x for t, x in _d if str(x.get("side")) == "buy"]
    _sq = sum(float(x.get("fillSz") or 0) for x in _sells)
    _sv = sum(float(x.get("fillSz") or 0) * float(x.get("fillPx") or 0)
              for x in _sells)
    _bq = sum(float(x.get("fillSz") or 0) for x in _buys)
    _bv = sum(float(x.get("fillSz") or 0) * float(x.get("fillPx") or 0)
              for x in _buys)
    _fee = sum(abs(float(x.get("fee") or 0)) for t, x in _d
               if str(x.get("feeCcy") or "").upper() in ("USDT", ""))
    print("  卖 %d 笔：qty=**%.8f** 额=**%.2f** 均价=%.2f"
          % (len(_sells), _sq, _sv, _sv / _sq if _sq else 0))
    print("  买 %d 笔：qty=%.8f 额=%.2f" % (len(_buys), _bq, _bv))
    print("  手续费（USDT 计价）：**%.4f**" % _fee)

    print("\n  【口径 A】卖出全部按 10月成本 %g 计：" % COST)
    _a = _sv - _sq * COST - _fee
    print("     %.2f − %.8f × %g − %.4f = **%.2f**"
          % (_sv, _sq, COST, _fee, _a))

    print("\n  【口径 B】FIFO（先用 10月的 0.029976@%g，再用 12-03 买入）：" % COST)
    _cost_b = min(_sq, 0.029976) * COST + max(0.0, _sq - 0.029976) * 53000
    _b = _sv - _cost_b - _fee
    print("     成本 = %.2f ⇒ **%.2f**" % (_cost_b, _b))

    print("\n  【口径 C】只看「10月那部分」的已实现：")
    _c = min(_sq, 0.029976) * (53617.9 - COST) - _fee
    print("     %.6f × (53617.9 − %g) − %.4f = **%.2f**"
          % (min(_sq, 0.029976), COST, _fee, _c))

    print("\n  ⇒ 用户说 **−279.46** ⇒ 对比上面三个，看哪个最接近 ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
