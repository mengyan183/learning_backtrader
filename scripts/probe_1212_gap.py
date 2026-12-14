#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 12-12/13 的 crypto 快照 + FIFO 行为空的原因（2026-12-14）。

【现象】
  简报（生成 12-14）显示：
    · 持仓: positions.csv(快照 **2026-12-11**)  ✗ 12-12/13 呢？
    · BTC 现价 46681.5（= 12-11 的价）
    · 实时参考 Binance **47939.73** ⇒ 差 **+2.7%**
    · **没有**「BTC 总盈亏（FIFO 口径）」行 ✗

  而远端 `invest_research.py` 里 `_crypto_fifo` **有 3 处** ✓ 代码已落地

【查什么】
  ① `positions.csv` 的**日期范围** + 12-10~14 逐日的 account 分布
  ② `accounts.csv` 同
  ③ `/tmp/fg_daily.log` 里 **12-12/13/14** 的运行记录（有没有跑、有没有报错）
  ④ **真跑 `_crypto_fifo`**（在 Mac 的真实数据上）⇒ 看返回什么
  ⑤ `trade_log.csv` 的 crypto 记录数 + `fee` 列是否存在
  ⑥ `snap["crypto_fifo"]` 在渲染时的值（模拟 `build_snapshot` 的那段）

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import importlib.util as u
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
DATA = REPO / "Data"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import pandas as pd

    # ---------- ① positions ----------
    print("=" * 60)
    print("### ① `positions.csv` 日期范围 + 12-10~14 逐日")
    _p = DATA / "positions.csv"
    if not _p.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(_p)
        d["date"] = d["date"].astype(str).str[:10]
        print("  总 %d 行 | 日期 **%s → %s**"
              % (len(d), d["date"].min(), d["date"].max()))
        _tail = sorted(d["date"].unique())[-6:]
        print("  最后 6 个日期：%s" % _tail)
        for _dt in ("2026-12-10", "2026-12-11", "2026-12-12",
                    "2026-12-13", "2026-12-14"):
            c = d[d["date"] == _dt]
            if not len(c):
                print("     %s  **无行** ✗" % _dt)
                continue
            _accs = c["account"].value_counts().to_dict() if "account" in c.columns else {}
            _syms = c["symbol"].tolist() if "symbol" in c.columns else []
            print("     %s  %d 行 | %s | %s"
                  % (_dt, len(c), _accs, _syms[:6]))

    # ---------- ② accounts ----------
    print("\n### ② `accounts.csv` 日期范围 + 12-10~14")
    _a = DATA / "accounts.csv"
    if not _a.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(_a)
        d["date"] = d["date"].astype(str).str[:10]
        print("  总 %d 行 | 日期 **%s → %s**"
              % (len(d), d["date"].min(), d["date"].max()))
        for _dt in ("2026-12-10", "2026-12-11", "2026-12-12",
                    "2026-12-13", "2026-12-14"):
            c = d[d["date"] == _dt]
            print("     %s  **%d 行**%s"
                  % (_dt, len(c),
                     (" | " + str(c[["account", "net_value"]]
                                  .to_dict("records"))[:110]) if len(c) else ""))

    # ---------- ③ 日志 ----------
    print("\n### ③ `/tmp/fg_daily.log` 里 12-12~14 的记录")
    _log = Path("/tmp/fg_daily.log")
    if not _log.is_file():
        print("  ❌ 日志不存在")
    else:
        _txt = _log.read_text(encoding="utf-8", errors="replace").splitlines()
        _hit = [x for x in _txt
                if any(k in x for k in ("2026-12-12", "2026-12-13",
                                        "2026-12-14", "12-12", "12-13",
                                        "12-14"))
                or "[sync]" in x or "[okx]" in x or "fifo" in x.lower()]
        print("  匹配 **%d 行**（最后 25 行）" % len(_hit))
        for x in _hit[-25:]:
            print("     %s" % x[:160])

    # ---------- ④ 真跑 _crypto_fifo ----------
    print("\n" + "=" * 60)
    print("### ④ 真跑 `_crypto_fifo`（Mac 真实数据）")
    try:
        spec = u.spec_from_file_location(
            "ir", str(REPO / "scripts" / "invest_research.py"))
        ir = u.module_from_spec(spec)
        spec.loader.exec_module(ir)

        _rows = []
        if _p.is_file():
            d = pd.read_csv(_p)
            d["date"] = d["date"].astype(str).str[:10]
            if "account" in d.columns:
                _c = d[d["account"] == "crypto"]
                if len(_c):
                    _mx = _c["date"].max()
                    _c = _c[_c["date"] == _mx]
                    for _, r in _c.iterrows():
                        _rows.append({
                            "symbol": r.get("symbol"),
                            "qty": r.get("qty"),
                            "last_close": r.get("price"),
                            "account": "crypto",
                        })
                    print("  输入 %d 行（crypto 最新日期 %s）" % (len(_rows), _mx))
        print("  输入明细：%s" % _rows)
        _res = ir._crypto_fifo(_rows)
        print("  ⇒ **返回 %d 个币**" % len(_res))
        for _k, _v in _res.items():
            print("     %s: realized=%.2f unrealized=%s total=%s avg_cost=%s"
                  % (_k, _v.get("realized") or 0,
                     _v.get("unrealized"), _v.get("total"),
                     _v.get("avg_cost")))
        if not _res:
            print("  🔴 **返回空** ⇒ 简报不会显示 FIFO 行 ✗")
    except Exception as e:                            # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))
        import traceback
        traceback.print_exc()

    # ---------- ⑤ trade_log ----------
    print("\n### ⑤ `trade_log.csv` 的 crypto 记录")
    _t = DATA / "trade_log.csv"
    if not _t.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(_t, dtype={"symbol": str})
        print("  总 %d 行 | 列：%s" % (len(d), list(d.columns)))
        if "symbol" in d.columns:
            _ccy = d["symbol"].astype(str).str.upper().str.replace(
                r"-(USDT|USDC|USD)$", "", regex=True)
            print("  按币种：%s" % _ccy.value_counts().to_dict())
        if "fee" in d.columns:
            print("  ✅ **有 `fee` 列** ⇒ 可以算含手续费")
        else:
            print("  ⚠️ **无 `fee` 列** ⇒ FIFO 只能不含手续费 ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
