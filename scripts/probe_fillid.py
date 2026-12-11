#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 `SPOT` 与 `MARGIN` 的 `fillId` 是否相同（2026-12-11）。

【为什么必须查】
  `trade_log.csv` 的 12-03 `sell` 已从 `0.059952` 改成 `0.029976` ✗
  （`fix_trade_log_1203.py` 干的，`t-20261211-155620` 已跑完）

  改的依据是「`0.059952 = 2 × 0.02997601` ⇒ 同一批成交被算了两次」✗
  但这个推断**只基于数量巧合** ✗

  **唯一决定性的判据是 `fillId`**：
    · `SPOT` 和 `MARGIN` 的 `fillId` **相同**
      ⇒ 同一批成交被两个 `instType` 重复返回
      ⇒ `0.059952` 是 2 倍错误 ⇒ 改成 `0.029976` **正确** ✓
    · `fillId` **不同**
      ⇒ 是两批独立成交（现货 + 杠杆）
      ⇒ `0.059952` 是真实总量 ⇒ 改成 `0.029976` **错误** ✗ 要回滚

【旁证（已有，但不是决定性）】
  · `SPOT`  的 sell 价：`53816.4` / `52939.8`
  · `MARGIN` 的 sell 价：`54293.8` / `54293.8`
  ⇒ 价格差 **2.6%** ⇒ 若是同一批，价格该**完全相同** ⇒ 倾向「不同」✗
  · 净持仓：`0.045 − 0.05995201 = −0.01495201`
    ⇒ `0.029976 − 0.01495201 = 0.01502399`
    ⇒ 快照 `0.014988` ⇒ 差 `0.000036`（手续费）✓ **吻合**
  ⇒ 两条旁证都指向「`0.059952` 是对的」✗

【查什么】
  ① `SPOT` 和 `MARGIN` 的**全部字段**（含 `fillId`/`tradeId`/`ordId`）
  ② 按 `fillId` 分组看**是否有交集**
  ③ `ordId` 也看（同一订单的不同 `instType` 表示）
  ④ 明确的结论：改对了还是改错了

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

    SINCE = dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc)
    print("=" * 60)
    print("### ① 逐 instType 的**全部字段**")
    _by_type = {}
    for inst_type in ("SPOT", "MARGIN"):
        path = ("/api/v5/trade/fills-history?instType=%s&limit=50"
                % inst_type)
        try:
            r = sp._okx_request(creds, path)
        except Exception as e:                            # noqa: BLE001
            print("  %-6s ❌ %s" % (inst_type, str(e)[:120]))
            continue
        data = r.get("data") or []
        print("\n  ---- %s（%d 条）----" % (inst_type, len(data)))
        _keep = []
        for x in data:
            ts = int(x.get("ts") or 0)
            _d = dt.datetime.fromtimestamp(ts / 1000, dt.timezone.utc)
            if _d < SINCE:
                continue
            _keep.append(x)
            print("     fillId=%-24s tradeId=%-24s ordId=%s"
                  % (x.get("fillId"), x.get("tradeId"), x.get("ordId")))
            print("       %-6s %-12s sz=%-12s px=%s"
                  % (x.get("side"), x.get("instId"),
                     x.get("fillSz"), x.get("fillPx")))
        _by_type[inst_type] = _keep

    # ---------- ② fillId 交集 ----------
    print("\n### ② `fillId` 是否相同（**决定性判据**）")
    _spot = {x.get("fillId") for x in _by_type.get("SPOT", [])
             if x.get("fillId")}
    _margin = {x.get("fillId") for x in _by_type.get("MARGIN", [])
               if x.get("fillId")}
    print("  SPOT   fillId %d 个：%s" % (len(_spot), sorted(_spot)[:6]))
    print("  MARGIN fillId %d 个：%s" % (len(_margin), sorted(_margin)[:6]))
    _inter = _spot & _margin
    print("  ⇒ **交集 %d 个**" % len(_inter))
    if _inter:
        print("     ⇒ **同一批成交** ⇒ `0.059952` 是 2 倍错误 ⇒ "
              "改成 `0.029976` **正确** ✓")
    else:
        print("     ⇒ **不同成交** ⇒ `0.059952` 是真实总量 ⇒ "
              "改成 `0.029976` **错误** ✗ 要回滚 ✗")

    # ---------- ③ ordId 交集（辅助）----------
    print("\n### ③ `ordId` 是否相同（辅助判据）")
    _so = {x.get("ordId") for x in _by_type.get("SPOT", []) if x.get("ordId")}
    _mo = {x.get("ordId") for x in _by_type.get("MARGIN", []) if x.get("ordId")}
    print("  SPOT   ordId %d 个" % len(_so))
    print("  MARGIN ordId %d 个" % len(_mo))
    print("  ⇒ 交集 **%d** 个" % len(_so & _mo))

    # ---------- ④ 数量与价格对比 ----------
    print("\n### ④ 数量/价格对比")
    for inst_type, rows in _by_type.items():
        _sell = [x for x in rows if str(x.get("side")) == "sell"]
        _q = sum(float(x.get("fillSz") or 0) for x in _sell)
        _pxs = sorted({float(x.get("fillPx") or 0) for x in _sell})
        print("  %-6s sell %d 条 | 合计 **%.8f** | 价格 %s"
              % (inst_type, len(_sell), _q, _pxs))
    _all = sum(float(x.get("fillSz") or 0)
               for rows in _by_type.values() for x in rows
               if str(x.get("side")) == "sell")
    print("  ⇒ 全部 sell 合计 **%.8f**" % _all)
    print("     ⇒ 若 `fillId` 无交集 ⇒ 正确值是 **%.8f**（= trade_log 原来的 0.059952）"
          % _all)

    # ---------- ⑤ 结论 ----------
    print("\n" + "=" * 60)
    if _inter:
        print("✅ 结论：`fillId` 有交集 ⇒ 原 `0.059952` 是**重复累加** ✗")
        print("   ⇒ 现在改成 `0.029976` **是对的** ⇒ **无需回滚** ✓")
    else:
        print("🔴 结论：`fillId` **无交集** ⇒ 是**两批独立成交** ✓")
        print("   ⇒ 原 `0.059952` **是对的** ✗")
        print("   ⇒ 现在改成 `0.029976` **是错的** ⇒ **必须回滚** ✗")
        print("\n   回滚命令（在 Mac 上）：")
        print("     cd <repo>/Data")
        print("     cp trade_log.csv.bak-20261211-155724 trade_log.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
