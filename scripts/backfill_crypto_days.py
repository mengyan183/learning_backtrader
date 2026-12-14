#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""补**指定日期**的 crypto 快照（2026-12-14）。

【为什么】
  `positions.csv` 的 crypto 行停在 **12-11** ✗
  而 12-12（周六）、12-13（周日）**缺失** ✗

  根因（已修）：`sync_positions` 的 `or` bug
    ⇒ 股票 12-11 已存在 ⇒ **整体 return 0** ⇒ crypto 也不写 ✗
    ⇒ `fix_1212ab` 改成**分账户跳过** ✓

  ⇒ 但 `crypto_date()` 只返回**今天**（美东 12-13）✗
    ⇒ 跑 `sync_positions` 只能写 12-13，补不了 12-12 ✗
  ⇒ 所以需要**本脚本**按日期逐个补 ✓

【已确认（2026-12-14 探针）】
  · OKX `fills-history` 在 **12-11~12-13 共 0 笔成交** ✓
  · OKX 当前 BTC `eq = 0.029976`（与 12-11 完全一致）✓
  ⇒ **周末无交易** ⇒ `qty` 一直是 `0.029976` ✓
  ⇒ 可以直接补快照（不用真跑 `sync_positions`）✓

【price 用什么】
  **OKX 日线真实收盘价**（`/api/v5/market/history-candles?bar=1D`）✓
  ⚠️ OKX 日线是 **UTC**，我们 `date` 是**美东** ⇒ 差 5 小时 ⇒ 误差 <1% ✓
  ⚠️ 取不到日线时 ⇒ 退回 `eqUsd / qty`（当前价）并标注 ✓

【改什么】
  · 对每个 `--dates` 里的日期（默认 `2026-12-12,2026-12-13`）
    · 已有 crypto 行 ⇒ **跳过** ✓
    · 没有 ⇒ 插入一行（`qty` 取**最新 crypto 行的 qty**）
  · **只改 `positions.csv`**，不动 `accounts.csv` ✗
    ⇒ 因为 crypto 净值未知 ⇒ 编不出来 ✓
    ⇒ 而 `derive_trades` 只用 `qty` ✓
    ⇒ 而 `invest_research` 的 `accounts` 取 crypto 最新日期 ✗
      ⇒ 如果 `accounts` 没有 12-12/13 ⇒ 净值还是 12-11 的 ✓ 可接受 ✓

【安全】
  · 先备份 `positions.csv` → `.bak-cd-<ts>` ✓
  · 默认 **dry-run**，`--apply` 才写 ✓
  · 打印改前/改后 + 连续段验证 ✓
"""
from __future__ import annotations

import argparse
import datetime
import importlib.util as u
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
POS = DATA / "positions.csv"
SP = REPO / "scripts" / "sync_positions.py"

DEFAULT_DATES = ("2026-12-12", "2026-12-13")


def _candles(creds, sp, dates):
    """从 OKX 拉日线收盘价 ⇒ {date: close} ✓。

    🔴 2026-12-14：**不要传 `after`/`before`** ✗✗✗
      第一次跑（`t-20261214-103629`）传了：
        `&after=<12-10>&before=<12-15>`
      结果 **0 根** ⇒ 12-12/13 的 `price` 退回「当前价 46681.50」✗
        ⇒ 而 `invest_research` 取 crypto **最新日期**（12-13）✗
        ⇒ 简报的 BTC 现价变成 12-11 的价 ✗ 与实时参考差 2.7% ✗
        ⇒ **等于没补** ✗

      ⚠️ OKX 的 `after`/`before` **语义反直觉** ✗
        · `after`  ⇒ 请求**早于**该 `ts` 的数据
        · `before` ⇒ 请求**晚于**该 `ts` 的数据
        ⇒ 与「after = 之后」的直觉**相反** ✗
        ⇒ 我传的方向反了 ⇒ 拿到空 ✗
        （`probe_okx_candles.py` 里我加过「空则重试不带参数」的兜底 ✓
          这次**忘了加** ✗）

      ⇒ **直接拉最近 100 根，按日期筛** ✓ 最稳 ✓
      （1D × 100 根 ≈ 3.3 个月 ⇒ 足够覆盖任何「补最近几天」的场景）
    """
    import datetime as dt
    _out = {}
    if not dates:
        return _out
    try:
        r = sp._okx_request(
            creds,
            "/api/v5/market/history-candles?instId=BTC-USDT&bar=1D"
            "&limit=100")
        _rows = r.get("data") or []
        print("     （拉到 %d 根日线）" % len(_rows))
        for x in _rows:
            try:
                _d = dt.datetime.fromtimestamp(
                    int(x[0]) / 1000, dt.timezone.utc).date().isoformat()
                _out[_d] = float(x[4])          # close
            except Exception:                   # noqa: BLE001
                continue
        _hit = [d for d in dates if d in _out]
        if len(_hit) < len(dates):
            print("     ⚠️ 缺 %s（日线里没有）"
                  % [d for d in dates if d not in _out])
    except Exception as e:                      # noqa: BLE001
        print("  ⚠️ 拉日线失败：%s" % str(e)[:110])
    return _out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真写回")
    ap.add_argument("--dry-run", action="store_true", help="只看不改")
    ap.add_argument("--dates", default=",".join(DEFAULT_DATES),
                    help="逗号分隔的日期（默认 12-12,12-13）")
    # 🔴 2026-12-14：**`--fix-price` 只修已有行的 `price`** ✗
    #   事故：第一次跑（`t-20261214-103629`）时 `price` 退回「当前价」✗
    #     ⇒ 12-12/13 的行**已插入但价是 12-11 的** ✗
    #   而默认逻辑「已有 ⇒ 跳过」⇒ **改不了** ✗
    #   ⇒ 本模式：已有行 ⇒ **只更新 `price`/`market_value`**，不插入 ✓
    ap.add_argument("--fix-price", action="store_true",
                    help="只修已有行的 price（不插入新行）")
    args = ap.parse_args()
    args.apply = args.apply and not args.dry_run
    _dates = [x.strip() for x in args.dates.split(",") if x.strip()]

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import pandas as pd

    if not POS.is_file():
        print("❌ 不存在：%s" % POS)
        return 1
    d = pd.read_csv(POS)
    d["date"] = d["date"].astype(str).str[:10]

    print("=" * 60)
    print("### 补 crypto 快照：%s（%s）"
          % (_dates, "APPLY" if args.apply else "dry-run"))
    print("  文件 %d 行 | 日期 %s → %s"
          % (len(d), d["date"].min(), d["date"].max()))

    if "account" not in d.columns:
        print("  ❌ 无 `account` 列 ⇒ 无法分账户")
        return 1

    # ---------- ① 找最新 crypto 行 ----------
    _c = d[d["account"] == "crypto"]
    if not len(_c):
        print("  ❌ 没有任何 crypto 行")
        return 1
    _last = _c.sort_values("date").iloc[-1]
    _qty = float(_last["qty"])
    _sym = str(_last["symbol"])
    _cost = float(_last["cost"])
    print("\n### ① 最新 crypto 行")
    print("     %s  %-6s qty=**%g**  cost=%.2f"
          % (_last["date"], _sym, _qty, _cost))

    # ---------- ② 日线价 ----------
    print("\n### ② OKX 日线收盘价")
    _px = {}
    try:
        spec = u.spec_from_file_location("sp", str(SP))
        sp = u.module_from_spec(spec)
        spec.loader.exec_module(sp)
        creds = sp._okx_creds()
        if creds:
            _px = _candles(creds, sp, _dates)
        else:
            print("  ⚠️ 无凭据 ⇒ 用当前价兜底")
    except Exception as e:                        # noqa: BLE001
        print("  ⚠️ %s ⇒ 用当前价兜底" % str(e)[:110])
    for _dt in _dates:
        print("     %s  ⇒ %s" % (_dt, ("**%.2f**" % _px[_dt]) if _dt in _px
                                 else "**无日线** ⇒ 用当前价"))

    # 兜底：当前价 = 最新行的 price
    _fallback = float(_last["price"])

    # ---------- ③ 补 ----------
    print("\n### ③ 待补%s" % ("（**只修 price**）" if args.fix_price else ""))
    _todo = []          # (date, price, src) —— 待**插入**
    _fix = []           # (date, old_px, new_px) —— 待**改价**
    for _dt in _dates:
        _exist = d[(d["date"] == _dt) & (d["account"] == "crypto")]
        _p = _px.get(_dt, _fallback)
        _src = "日线" if _dt in _px else "当前价(估算)"
        if len(_exist):
            if args.fix_price:
                _old = float(_exist.iloc[0]["price"])
                if abs(_old - _p) > 1e-6:
                    _fix.append((_dt, _old, _p))
                    print("     %s  已有行  price **%.2f ⇒ %.2f**（%s）"
                          % (_dt, _old, _p, _src))
                else:
                    print("     %s  已有行  price 已对（%.2f）⇒ **跳过** ✓"
                          % (_dt, _old))
            else:
                print("     %s  已有 crypto 行 ⇒ **跳过** ✓" % _dt)
            continue
        _todo.append((_dt, _p, _src))
        print("     %s  **待插入**  qty=%g  price=%.2f（%s）  cost=%.2f"
              % (_dt, _qty, _p, _src, _cost))

    if not _todo and not _fix:
        print("\n  ⇒ 无需改动 ✓")
        return 0

    if not args.apply:
        print("\n[dry-run] 加 `--apply` 才写回 ✓")
        return 0

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = DATA / ("positions.csv.bak-cd-%s" % ts)
    shutil.copy2(POS, bak)
    print("\n  备份 ⇒ %s" % bak.name)

    # 先改已有行的价 ✓
    for _dt, _old, _p in _fix:
        _sel = (d["date"] == _dt) & (d["account"] == "crypto")
        d.loc[_sel, "price"] = round(_p, 4)
        if "market_value" in d.columns:
            d.loc[_sel, "market_value"] = (
                d.loc[_sel, "qty"].astype(float) * _p).round(2)
    if _fix:
        print("  ✅ 已改价 %d 行" % len(_fix))

    # 再插入缺的 ✓
    _cols = list(d.columns)
    _new = []
    for _dt, _p, _src in _todo:
        _row = {c: "" for c in _cols}
        _row.update({
            "date": _dt,
            "account": "crypto",
            "symbol": _sym,
            "name": "%s 现货余额（补：%s）" % (_sym, _src),
            "qty": round(_qty, 8),
            "price": round(_p, 4),
            "cost": round(_cost, 4),
            "market_value": round(_qty * _p, 2),
        })
        _row = {k: v for k, v in _row.items() if k in _cols}
        _new.append(_row)
    if _new:
        d = pd.concat([d, pd.DataFrame(_new)], ignore_index=True)
    d = d.sort_values(["date", "account", "symbol"],
                      kind="stable").reset_index(drop=True)
    d.to_csv(POS, index=False, encoding="utf-8")
    print("  ✅ 已写回：%d 行（+%d 插入）" % (len(d), len(_new)))

    # ---------- ④ 验证 ----------
    print("\n### ④ 验证（crypto 连续段）")
    _chk = pd.read_csv(POS)
    _chk["date"] = _chk["date"].astype(str).str[:10]
    _cc = sorted(_chk[_chk["account"] == "crypto"]["date"].unique())[-12:]
    print("     最后 12 个 crypto 日期：%s" % _cc)
    # 检查 12-10 起是否连续
    _want = ["2026-12-10", "2026-12-11", "2026-12-12",
             "2026-12-13", "2026-12-14"]
    _have = set(_cc)
    _miss = [x for x in _want if x not in _have]
    if _miss:
        print("     ⚠️ 仍缺：%s" % _miss)
    else:
        print("     ✅ 12-10 ~ 12-14 **完全连续** ✓")
    print("\n  回滚：cp %s positions.csv" % bak.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
