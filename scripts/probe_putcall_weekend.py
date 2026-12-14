#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 PUT-CALL 突变 + 周末 crypto 快照能否补（2026-12-14）。

【两件事】

## ① PUT-CALL 从 15.1 → 38.0（一天内翻倍多）

  简报对比：
    · 12-11 那份：`PUT-CALL **15.1** 极度恐惧(T-1)〔12-10〕`
    · 12-14 那份：`PUT-CALL **38.0** 恐惧`
  而 VIX/TERM/PRICE **完全没变**（15.7 / 12.8 / 6.5）✗
  ⇒ 说明**只有 PUT-CALL 更新了** ✗

  查：
    · `features.csv` 里 `put_call` 列最近 10 行
    · `raw/` 下 PUT-CALL 的源文件（可能 `put_call.csv` / `cboe_*.csv`）
    · 源文件的最近 10 行 + 单位（15.1 vs 38.0 是**比值**还是**百分位**？）

## ② 周末（12-12 周六 / 12-13 周日）的 crypto 快照能不能补

  现状（12-14 探针）：
    · `positions.csv` 最新 crypto 行 = **12-11** ✗
    · 12-12/13 缺失
  根因（已修）：`sync_positions` 的 `or` bug ⇒ 股票存在就整体跳过 ✗
    ⇒ `fix_1212ab` 改成**分账户跳过** ✓

  ⇒ 但 `crypto_date()` 只返回**今天**（美东 12-13）✗
    ⇒ 跑 `sync_positions` 只能补 **12-13**，补不了 **12-12** ✗

  查：
    · `positions.csv` 12-10~14 的 crypto 行（确认缺哪几天）
    · **OKX `fills-history` 在 12-11~12-13 有没有成交**
      ⇒ 如果**没有** ⇒ `qty` 一直是 `0.029976` ⇒ 可以用 `backfill` 补 ✓
      ⇒ 如果**有** ⇒ 必须真跑 `sync_positions` 拿实时余额 ✓
    · OKX 当前 BTC 余额（`/account/balance` 的 `eq`）
      ⇒ 与 `0.029976` 对比，确认周末没变 ✓

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import importlib.util as u
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
DATA = REPO / "Data"
SP = REPO / "scripts" / "sync_positions.py"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import datetime as dt

    import pandas as pd

    # ---------- ① PUT-CALL ----------
    print("=" * 60)
    print("### ① `features.csv` 的 PUT-CALL 最近 10 行")
    _f = DATA / "features.csv"
    if not _f.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(_f)
        print("  列：%s" % list(d.columns)[:20])
        _cols = [c for c in d.columns
                 if "put" in c.lower() or "call" in c.lower()]
        print("  PUT-CALL 相关列：**%s**" % _cols)
        if "date" in d.columns and _cols:
            _tail = d[["date"] + _cols].tail(10)
            print(_tail.to_string(index=False))

    print("\n### ①b `raw/` 下 PUT-CALL 源文件")
    _raw = DATA / "raw"
    if _raw.is_dir():
        _cand = [p for p in sorted(_raw.iterdir())
                 if p.suffix == ".csv"
                 and any(k in p.name.lower()
                         for k in ("put", "call", "cboe", "pcr", "skew"))]
        print("  候选文件：%s" % [p.name for p in _cand])
        for p in _cand[:3]:
            try:
                _d = pd.read_csv(p)
                print("\n  ---- %s（%d 行，列 %s）----"
                      % (p.name, len(_d), list(_d.columns)[:8]))
                print(_d.tail(10).to_string(index=False))
            except Exception as e:                    # noqa: BLE001
                print("  %s ❌ %s" % (p.name, str(e)[:90]))

    # ---------- ② 周末 crypto ----------
    print("\n" + "=" * 60)
    print("### ② `positions.csv` 12-10~14 的 crypto 行")
    _p = DATA / "positions.csv"
    if not _p.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(_p)
        d["date"] = d["date"].astype(str).str[:10]
        print("  总 %d 行 | 日期 %s → %s"
              % (len(d), d["date"].min(), d["date"].max()))
        for _dt in ("2026-12-10", "2026-12-11", "2026-12-12",
                    "2026-12-13", "2026-12-14"):
            _c = d[(d["date"] == _dt)
                   & (d.get("account") == "crypto")] if "account" in d.columns \
                else d[d["date"] == _dt]
            if not len(_c):
                print("     %s  **无 crypto 行** ✗" % _dt)
                continue
            for _, r in _c.iterrows():
                print("     %s  %-6s qty=%-12g px=%-10s"
                      % (_dt, r.get("symbol"), float(r.get("qty") or 0),
                         r.get("price")))

    # ---------- ③ OKX 有没有周末成交 ----------
    print("\n### ③ OKX `fills-history` 在 12-11~12-13 的成交")
    try:
        spec = u.spec_from_file_location("sp", str(SP))
        sp = u.module_from_spec(spec)
        spec.loader.exec_module(sp)
        creds = sp._okx_creds()
        if not creds:
            print("  ❌ 无凭据")
        else:
            _tz8 = dt.timezone(dt.timedelta(hours=8))
            _b = dt.datetime(2026, 12, 11, tzinfo=dt.timezone.utc)
            _e = dt.datetime(2026, 12, 14, tzinfo=dt.timezone.utc)
            _n = 0
            for _it in ("SPOT", "MARGIN"):
                try:
                    r = sp._okx_request(
                        creds,
                        "/api/v5/trade/fills-history?instType=%s"
                        "&begin=%s&end=%s&limit=100"
                        % (_it, int(_b.timestamp() * 1000),
                           int(_e.timestamp() * 1000)))
                    _rows = r.get("data") or []
                    print("  %-6s code=%s | **%d 条**"
                          % (_it, r.get("code"), len(_rows)))
                    for x in sorted(_rows, key=lambda y: int(y.get("ts") or 0)):
                        _ts = int(x.get("ts") or 0)
                        _d8 = dt.datetime.fromtimestamp(
                            _ts / 1000, dt.timezone.utc).astimezone(
                                _tz8).strftime("%Y-%m-%d %H:%M")
                        print("     %s %-10s %-5s sz=%-12s px=%s"
                              % (_d8, x.get("instId"), x.get("side"),
                                 x.get("fillSz"), x.get("fillPx")))
                        _n += 1
                except Exception as e:                # noqa: BLE001
                    print("  %-6s ❌ %s" % (_it, str(e)[:110]))
            print("\n  ⇒ 12-11~12-13 共 **%d 笔成交**" % _n)
            if _n == 0:
                print("     ⇒ **周末无交易** ✓ ⇒ `qty` 一直是 `0.029976`")
                print("     ⇒ 可以**直接补快照**（不用真跑 `sync_positions`）✓")
            else:
                print("     ⇒ **有交易** ✗ ⇒ 必须真跑 `sync_positions` 拿余额 ✓")

            # ---------- ④ 当前余额 ----------
            print("\n### ④ OKX 当前 BTC 余额")
            try:
                r = sp._okx_request(creds, "/api/v5/account/balance")
                _det = ((r.get("data") or [{}])[0].get("details") or [])
                for x in _det:
                    if str(x.get("ccy")).upper() == "BTC":
                        print("     BTC  eq=**%s**  eqUsd=**%s**  cashBal=%s"
                              % (x.get("eq"), x.get("eqUsd"),
                                 x.get("cashBal")))
            except Exception as e:                    # noqa: BLE001
                print("     ❌ %s: %s" % (type(e).__name__, str(e)[:110]))
    except Exception as e:                            # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
