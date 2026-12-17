#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 12-15 的 `putcall` 7.1 vs 11.38 矛盾（2026-12-17）。

【现象】
  `features.csv` 的 `putcall`：
    12-14 = 11.507937 = 87/756  ⇒ pct = 669/756 = 88.49%
    12-15 = 11.375661 = 86/756  ⇒ pct = 670/756 = 88.62%
    12-16 = 11.243386 = 85/756  ⇒ pct = 671/756 = 88.76%
  ⇒ 每天只 **+1** 个计数 ✗

  而 `putcall.csv` 的 `total_ratio`：
    12-14 = 1.01
    12-15 = **1.04**
  ⇒ 我按 756 日窗口重算 12-15：pct = **92.9%**（702/756）✗ 差 32

【关键怀疑】
  ⚠️ 我上次**直接用 `putcall.csv` 的索引**重算 ✗
  ⇒ 而 pipeline 用的是 **`wide.index`**（`prices.csv` 的日期）✗
    ⇒ `wide[("PUT_CALL","ratio")] = putcall.reindex(wide.index)`
    ⇒ 若 `wide.index` 有 `putcall.csv` 没有的日期 ⇒ reindex 出 NaN
      ⇒ `s.ffill()` 填成前值 ⇒ **窗口里的样本变多** ✗
  ⇒ 756 行的窗口含义**完全不同** ✗

【查 5 项】
  ① `putcall.csv` 与 `prices.csv` 的日期差（谁多谁少）
  ② 用 **wide.index** 重算 12-14/15/16 的 `1 - pct`
  ③ 在 12-15 的窗口里：**什么 v 给出 670/756**（反推当时用的 ratio）
  ④ 12-15 窗口里 `x <= 1.01` / `x <= 1.04` 的计数
  ⑤ `features.csv` 的 `putcall` 与两种重算的对比

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "Data" / "raw"
DATA = REPO / "Data"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import pandas as pd

    # ---------- ① 日期差 ----------
    print("=" * 60)
    print("### ① `putcall.csv` vs `prices.csv` 的日期")
    _pc = pd.read_csv(RAW / "putcall.csv", parse_dates=["date"])
    _pc["date"] = _pc["date"].dt.strftime("%Y-%m-%d")
    _px = pd.read_csv(RAW / "prices.csv", parse_dates=["date"])
    _px["date"] = _px["date"].dt.strftime("%Y-%m-%d")
    _px_dates = set(_px["date"])
    _pc_dates = set(_pc["date"])
    print("  putcall.csv: **%d** 个日期（%s → %s）"
          % (len(_pc_dates), min(_pc_dates), max(_pc_dates)))
    print("  prices.csv : **%d** 个日期（%s → %s）"
          % (len(_px_dates), min(_px_dates), max(_px_dates)))
    _only_pc = _pc_dates - _px_dates
    _only_px = _px_dates - _pc_dates
    print("  只在 putcall：**%d** 个%s"
          % (len(_only_pc),
             ("  例：" + str(sorted(_only_pc)[:5])) if _only_pc else ""))
    print("  只在 prices ：**%d** 个%s"
          % (len(_only_px),
             ("  例：" + str(sorted(_only_px)[:5])) if _only_px else ""))

    # ---------- ② 用 wide.index 重算 ----------
    print("\n" + "=" * 60)
    print("### ② 用 `wide.index`（prices.csv 日期）重算 `1 - pct`")
    _w = pd.Series(float("nan"), index=pd.Index(sorted(_px_dates),
                                                name="date"))
    _s_pc = _pc.set_index("date")["total_ratio"].astype(float)
    _w = _s_pc.reindex(_w.index)
    _w = _w.ffill()
    print("  reindex 后：%d 行，NaN **%d** 个（ffill 前）"
          % (len(_w), int(_s_pc.reindex(_w.index).isna().sum())))
    print("  ffill 后非 NaN：**%d** 个" % int(_w.notna().sum()))

    def _rpct(series, window=756):
        return series.rolling(window, min_periods=window).apply(
            lambda x: (x <= x[-1]).mean(), raw=True)

    _p = _rpct(_w)
    print("\n  用 wide.index 重算：")
    for _d in ("2026-12-10", "2026-12-11", "2026-12-14",
               "2026-12-15", "2026-12-16"):
        if _d in _p.index:
            _v = float(_w.loc[_d])
            _pct = float(_p.loc[_d])
            print("     %s  ratio=**%.2f**  pct=%.2f%%  1-pct=**%.2f**"
                  % (_d, _v, _pct * 100, (1 - _pct) * 100))
        else:
            print("     %s  **不在 wide.index**" % _d)

    # ---------- ③ 反推 12-15 的 v ----------
    print("\n" + "=" * 60)
    print("### ③ 12-15 的窗口里：什么 v 给出 670/756")
    _win = _w.loc[:_w.index[_w.index.get_loc("2026-12-15")]].tail(756)
    print("  窗口 %s → %s（%d 行）"
          % (_win.index.min(), _win.index.max(), len(_win)))
    _cnt_101 = int((_win <= 1.01).sum())
    _cnt_104 = int((_win <= 1.04).sum())
    print("  x <= 1.01 的计数：**%d**" % _cnt_101)
    print("  x <= 1.04 的计数：**%d**" % _cnt_104)
    _vals = sorted(set(_win.dropna()))
    _hit = [v for v in _vals if int((_win <= v).sum()) == 670]
    print("  计数 = 670 的 v 值：**%s**" % (_hit[:6] if _hit else "无"))
    # 也看 12-14 窗口
    _win14 = _w.loc[:_w.index[_w.index.get_loc("2026-12-14")]].tail(756)
    print("  12-14 窗口 %s → %s：x<=1.01 计数 **%d**"
          % (_win14.index.min(), _win14.index.max(),
             int((_win14 <= 1.01).sum())))

    # ---------- ④ 对比 features ----------
    print("\n" + "=" * 60)
    print("### ④ `features.csv` 的 `putcall` vs 重算")
    _f = pd.read_csv(DATA / "features.csv")
    _f["date"] = _f["date"].astype(str).str[:10]
    for _d in ("2026-12-14", "2026-12-15", "2026-12-16"):
        _row = _f[_f["date"] == _d]
        if not len(_row):
            continue
        _fv = float(_row.iloc[0]["putcall"])
        _rv = (1 - float(_p.loc[_d])) * 100 if _d in _p.index else float("nan")
        print("  %s  features=**%.6f**  重算=**%.2f**  差=**%.2f**"
              % (_d, _fv, _rv, _fv - _rv))

    # ---------- ⑤ 12-15 的 ratio 有没有被修订 ----------
    print("\n" + "=" * 60)
    print("### ⑤ `putcall.csv` 里 12-15 的行（原始）")
    print(_pc[_pc["date"] >= "2026-12-10"].to_string(index=False)[:1200])
    return 0


if __name__ == "__main__":
    sys.exit(main())
