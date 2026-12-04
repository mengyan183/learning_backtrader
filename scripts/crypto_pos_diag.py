#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BTC 持仓消失的归因诊断（2026-12-04）。

【要区分两种情况】
  A. **真平仓** —— OKX 返回 `pos=0` ⇒ `sync_positions.py` 的 `if qty_raw == 0: continue`
  B. **接口失败** —— `_okx_request` 抛异常或 `code != "0"` ⇒
     `sync_positions.py:461-468` **静默 `return accounts, positions`** ✗
     ⇒ `accounts.csv` 照写「含借币负债…BTC 市值见 positions」，
       但 `positions.csv` 里**没有 BTC** ✗

  两者在简报里**表现完全一样**（crypto 净值在、BTC 行没有）✗
  ⇒ 必须查：OKX 接口是否可用、日志里有没有失败记录、成交记录有没有平仓单 ✓

【七步】
  ① `positions.csv` 最新日 + 标的清单（BTC 在不在）
  ② `accounts.csv` 最新 crypto 净值 + note（是否仍说「含借币负债」）
  ③ **OKX 直连探活** `/api/v5/account/positions`（只打 code/msg/条数，不打印密钥）
  ④ `trade_log_futu.csv`（券商流水，权威）最新日期 + BTC 记录
  ⑤ `trade_log.csv`（手工）BTC 记录
  ⑥ `/tmp/fg_daily.log` 里 grep `[okx]`（失败/错误会打在这里）
  ⑦ `trade_log_merged.csv` 对账差异（merge_trades 的 rc=1 原因）

【只读】不改任何文件；OKX 只调**只读**接口 ✓
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

DATA = REPO / "Data"
LOG = Path("/tmp/fg_daily.log")


def _head(t):
    print("\n### " + t)


def s1_positions():
    _head("① positions.csv")
    p = DATA / "positions.csv"
    if not p.is_file():
        print("  ❌ 不存在")
        return
    import pandas as pd
    d = pd.read_csv(p, parse_dates=["date"])
    last = d["date"].max()
    cur = d[d["date"] == last]
    print("  最新日 **%s** | 该日 %d 行" % (last.date(), len(cur)))
    for acct, g in cur.groupby("account"):
        print("    [%s] %s" % (acct, ", ".join(sorted(g["symbol"].astype(str)))))
    # 最近 6 个交易日的 BTC 有无
    days = sorted(d["date"].unique())[-6:]
    print("  近 6 日 BTC 是否在持仓：")
    for dd in days:
        has = "BTC" in " ".join(d[d["date"] == dd]["symbol"].astype(str)).upper()
        print("    %s  %s" % (str(dd)[:10], "✅ 在" if has else "❌ **无**"))


def s2_accounts():
    _head("② accounts.csv（crypto 行）")
    p = DATA / "accounts.csv"
    if not p.is_file():
        print("  ❌ 不存在")
        return
    import pandas as pd
    d = pd.read_csv(p, parse_dates=["date"])
    cr = d[d["account"].astype(str).str.contains("crypto", case=False)]
    if cr.empty:
        print("  ⚠️ 无 crypto 行")
        return
    for _, r in cr.sort_values("date").tail(3).iterrows():
        note = str(r.get("note") or "")
        print("  %s | 净值 %.2f | note: %s"
              % (str(r["date"])[:10], r["net_value"],
                 (note[:70] + "…") if len(note) > 70 else note))


def s3_okx():
    _head("③ OKX 直连探活（只读）")
    try:
        import importlib.util as u
        spec = u.spec_from_file_location(
            "sp", str(REPO / "scripts" / "sync_positions.py"))
        sp = u.module_from_spec(spec)
        spec.loader.exec_module(sp)
    except Exception as e:                       # noqa: BLE001
        print("  ⚠️ 无法加载 sync_positions：%s: %s"
              % (type(e).__name__, str(e)[:120]))
        return
    for fn in ("_okx_creds", "load_okx_creds", "_load_creds"):
        if hasattr(sp, fn):
            try:
                creds = getattr(sp, fn)()
            except Exception as e:               # noqa: BLE001
                print("  ❌ %s() 失败：%s" % (fn, str(e)[:120]))
                return
            # 🔴 2026-12-04：**缺凭据 ≠ 接口失败** ✗
            #   实测：`_okx_creds()` 在凭据文件不存在时 **`return None`** ✗
            #   若不当心，`_okx_request(None, ...)` 会抛 `TypeError:
            #     'NoneType' object is not subscriptable` ⇒ 被误报成
            #     「接口异常」⇒ 得出**错误结论**（以为 OKX 挂了）✗
            #   ⇒ 先判空，明确区分「没凭据」和「接口坏了」✓
            if not creds:
                print("  ⚠️ **凭据文件不存在**（`~/.okx_credentials.json`）✗")
                print("     ⇒ 无法探活。但这**本身就是一个可能原因** ——")
                print("       `sync_positions.py:410` 会打「缺少凭据文件，跳过加密账户」")
                print("       然后**只写 accounts、不写 positions** ⇒ BTC 行消失 ✗")
                print("     ⇒ 请先看 ⑥ 日志里有没有「缺少凭据文件」✓")
                return
            print("  ✅ creds 已加载（%d 个键，**不打印内容**）" % len(creds))
            try:
                r = sp._okx_request(creds, "/api/v5/account/positions")
            except Exception as e:               # noqa: BLE001
                print("  ❌ **接口异常**：%s: %s"
                      % (type(e).__name__, str(e)[:200]))
                print("     ⇒ 这就是「BTC 消失」的**直接原因**（A 类：接口失败）✗")
                return
            code = r.get("code")
            data = r.get("data") or []
            print("  code=%s msg=%s | 持仓条数 **%d**"
                  % (code, r.get("msg"), len(data)))
            for pos in data:
                print("     %-16s pos=%-10s avgPx=%s markPx=%s"
                      % (pos.get("instId"), pos.get("pos"),
                         pos.get("avgPx"), pos.get("markPx")))
            if code == "0" and not data:
                print("     ⇒ 接口正常但**无持仓** ⇒ B 类：**真的平仓了** ✓")
            return
    print("  ⚠️ 未找到 creds 加载函数（名字可能不同）⇒ 需人工确认")


def _tl(fn, label, want_btc=True):
    p = DATA / fn
    if not p.is_file():
        print("  %-22s ❌ 不存在" % label)
        return
    rows = [ln.rstrip() for ln in p.open(encoding="utf-8", errors="replace")]
    btc = [r for r in rows if "BTC" in r.upper()]
    print("  %-22s %d 行 | 最后一行：%s"
          % (label, len(rows), (rows[-1][:70] if rows else "—")))
    if want_btc:
        print("     BTC 记录 %d 条，最近 3 条：" % len(btc))
        for b in btc[-3:]:
            print("       %s" % b[:100])


def s4_tradelogs():
    _head("④⑤ 成交记录")
    _tl("trade_log_futu.csv", "trade_log_futu（权威）")
    _tl("trade_log.csv", "trade_log（手工）")


def s6_log():
    _head("⑥ /tmp/fg_daily.log 里的 OKX 记录")
    if not LOG.is_file():
        print("  ⚠️ 日志不存在：%s" % LOG)
        return
    hits = []
    for ln in LOG.open(encoding="utf-8", errors="replace"):
        if "[okx]" in ln.lower():
            hits.append(ln.rstrip())
    print("  含 `[okx]` 的行 **%d** 条" % len(hits))
    for h in hits[-8:]:
        print("    " + h[:150])
    if not hits:
        print("  ✅ 无失败/错误记录 ⇒ OKX 调用**没报错**（倾向 B 类：真平仓）")


def s7_audit():
    _head("⑦ merge_trades 对账（rc=1 原因）")
    p = DATA / "trade_log_merged.csv"
    if not p.is_file():
        print("  ⚠️ trade_log_merged.csv 不存在（`--write` 没跑成）")
        return
    rows = p.open(encoding="utf-8", errors="replace").read().splitlines()
    print("  merged %d 行 | 最后一行：%s"
          % (len(rows), (rows[-1][:80] if rows else "—")))
    print("  ⇒ 详细差异需跑：`merge_trades.py --audit`")


def main():
    print("=" * 58)
    print("BTC 持仓消失归因诊断")
    print("=" * 58)
    s1_positions()
    s2_accounts()
    s3_okx()
    s4_tradelogs()
    s6_log()
    s7_audit()
    print("\n" + "=" * 58)
    print("判定表：")
    print("  ③ code=0 且 data 非空 ⇒ **接口正常，BTC 应该还在** ⇒ 是写入环节丢了 ✗")
    print("  ③ code=0 且 data 空   ⇒ **真平仓** ✓")
    print("  ③ 接口异常/⑥ 有 [okx] 失败 ⇒ **接口失败** ⇒ 简报的 BTC 行缺失是假象 ✗")
    return 0


if __name__ == "__main__":
    sys.exit(main())
