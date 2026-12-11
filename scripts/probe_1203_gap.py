#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 `12-03` 的「数量差 4 倍」（2026-12-11）。

【现象】
  对账回执里：
    `2026-12-03   BTC   sell   0.014988`   ← 快照反推
  而 `trade_log.csv` 里：
    `2026-12-03,BTC-USDT,sell,0.059952`    ← 流水记录
  ⇒ **差 4 倍**（0.059952 / 0.014988 = 4.0）✗
  ⇒ 而 `merge_trades` **不校验数量**（只按 `date|symbol|action`）
    ⇒ 这个差异**被静默吞掉** ✗
  ⇒ 意味着「对账通过」可能掩盖了真实的漏记 ✗

【两种可能】
  ① `trade_log` 的 `0.059952` **记错了**
     （`okx_trades_probe` 聚合时把多笔卖单加错，或 `fillSz` 单位问题）
  ② `positions.csv` 的 12-02 或 12-03 的 `qty` **不对**
     （某天快照缺行/多行，或 `cashBal` 取错）
  ③ 还有 **0.044964 BTC 不知去向**（转出到别处 / 转成别的币）

【查什么】
  ① `trade_log.csv` 里 **12-03 的全部行**（含 symbol/action/qty/price/source）
  ② `positions.csv` 的 **12-01~12-04** 的 crypto 行（qty/price/mv）
  ③ `trade_log_derived.csv` 的 **12-03** 行
  ④ **OKX `fills-history`** 的 12-03 原始成交（`fillSz`/`fillPx`/`side`）
     ⇒ 这是**真相来源** ✓ 能判定到底是流水错还是快照错
  ⑤ `12-03` 前后 `qty` 的差集序列

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
from __future__ import annotations

import importlib.util as u
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import pandas as pd                                       # noqa: E402

DATA = REPO / "Data"
SP = REPO / "scripts" / "sync_positions.py"
D = "2026-12-03"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    # ---------- ① trade_log ----------
    print("=" * 60)
    print("### ① `trade_log.csv` 里 %s 的全部行" % D)
    p = DATA / "trade_log.csv"
    if not p.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(p, dtype={"symbol": str})
        d["date"] = d["date"].astype(str).str[:10]
        cur = d[d["date"] == D]
        print("  共 **%d 行**" % len(cur))
        for _, r in cur.iterrows():
            print("     %-12s %-12s %-5s qty=%-12s px=%-10s src=%s"
                  % (r["date"], r["symbol"], r["action"],
                     r.get("quantity"), r.get("price"), r.get("source")))

    # ---------- ② positions ----------
    print("\n### ② `positions.csv` 的 12-01~12-04 crypto 行")
    pp = DATA / "positions.csv"
    if not pp.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(pp)
        d["date"] = d["date"].astype(str).str[:10]
        for dt in ("2026-12-01", "2026-12-02", D, "2026-12-04"):
            c = d[(d["date"] == dt) & (d["account"] == "crypto")]
            if not len(c):
                print("     %-12s **无 crypto 行** ✗" % dt)
                continue
            for _, r in c.iterrows():
                print("     %-12s %-10s qty=%-14g px=%-10g mv=%s"
                      % (dt, r["symbol"], float(r["qty"]),
                         float(r["price"]), r.get("market_value")))

    # ---------- ③ derived ----------
    print("\n### ③ `trade_log_derived.csv` 里 %s 的行" % D)
    pd_ = DATA / "trade_log_derived.csv"
    if not pd_.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(pd_, dtype={"symbol": str})
        d["date"] = d["date"].astype(str).str[:10]
        cur = d[d["date"] == D]
        print("  共 **%d 行**" % len(cur))
        for _, r in cur.iterrows():
            print("     %-12s %-12s %-5s qty=%s"
                  % (r["date"], r["symbol"], r["action"], r.get("quantity")))

    # ---------- ④ OKX fills-history（真相）----------
    print("\n### ④ OKX `fills-history` 的 %s 原始成交（**真相来源**）" % D)
    try:
        spec = u.spec_from_file_location("sp", str(SP))
        sp = u.module_from_spec(spec)
        spec.loader.exec_module(sp)
        creds = sp._okx_creds()
        r = sp._okx_request(
            creds, "/api/v5/trade/fills-history?instType=SPOT&limit=100")
        rows = (r.get("data") or [])
        print("  总 **%d** 条" % len(rows))
        _hit = []
        for x in rows:
            ts = int(x.get("fillTime") or 0)
            import datetime as _dt
            _d = _dt.datetime.fromtimestamp(
                ts / 1000, _dt.timezone.utc).astimezone(
                _dt.timezone(_dt.timedelta(hours=-5))).strftime("%Y-%m-%d")
            if _d == D:
                _hit.append((x, _d))
        print("  其中 **%s 有 %d 条**" % (D, len(_hit)))
        _sum_buy = _sum_sell = 0.0
        for x, _d in _hit:
            _sz = float(x.get("fillSz") or 0)
            _side = str(x.get("side") or "")
            if _side == "buy":
                _sum_buy += _sz
            else:
                _sum_sell += _sz
            print("     %-12s %-12s %-5s sz=%-12s px=%-10s fee=%s"
                  % (_d, x.get("instId"), _side, x.get("fillSz"),
                     x.get("fillPx"), x.get("fee")))
        print("\n  ⇒ 汇总：buy **%.8f** / sell **%.8f** / 净 **%+.8f**"
              % (_sum_buy, _sum_sell, _sum_buy - _sum_sell))
        print("  ⇒ `trade_log` 记的 sell 是 **0.059952**")
        if abs(_sum_sell - 0.059952) < 1e-6:
            print("     ⇒ **流水对** ✓ ⇒ 问题在快照/反推 ✗")
        else:
            print("     ⇒ **流水与 OKX 不符** ✗ ⇒ `trade_log` 记错了 ✗")
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))

    # ---------- ⑤ 差集序列 ----------
    print("\n### ⑤ 11-28~12-05 的 BTC qty 序列（看差集）")
    if pp.is_file():
        d = pd.read_csv(pp)
        d["date"] = d["date"].astype(str).str[:10]
        _c = d[(d["account"] == "crypto")
               & (d["date"] >= "2026-11-28") & (d["date"] <= "2026-12-05")]
        _prev = None
        for _, r in _c.sort_values("date").iterrows():
            _q = float(r["qty"])
            _d_txt = ""
            if _prev is not None:
                _d_txt = "  Δ **%+.8f**" % (_q - _prev)
            print("     %-12s %-10s qty=%-14g%s"
                  % (r["date"], r["symbol"], _q, _d_txt))
            _prev = _q
    return 0


if __name__ == "__main__":
    sys.exit(main())
