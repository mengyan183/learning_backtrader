#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 putcall 三个文件的关系 + features.csv 的 putcall 为何变了（2026-12-17）。

【现象】
  12-16 的简报时：`features.csv` 的 putcall
    12-14 = **37.83**   12-15 = **37.70**
  现在（12-17 回执）：
    12-14 = **11.51**   12-15 = **11.38**   12-16 = **11.24**
  ⇒ 12-14/15 的值**都变了** ✗（差 26）

【三个文件】
  · `putcall_daily_latest.csv`（81 行，2026-08-21 → 12-15）← `fetch_putcall.py` 默认输出
  · `putcall_daily.csv`（? 行）← `build_putcall.py` 的**层 2 输入**
  · `putcall.csv`（? 行）← `build_putcall.py` 的输出 ⇒ `pipeline.py` 读它

【查什么】
  ① 三个文件的行数 + 日期范围 + 最后 6 行 `total_ratio`
  ② `putcall.csv` 里 12-10~16 的 `total_ratio` 与 `latest` 是否一致
  ③ `RANK_WINDOW`（config.py）
  ④ **用 `putcall.csv` 的 756 日窗口重算** 12-14/15 的 `1 - pct`
     ⇒ 看是否 = **11.5 / 11.4** ✓（确认 `features.csv` 用的是 `putcall.csv`）
  ⑤ `features.csv` 的 `putcall` 列 12-10~16

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "Data" / "raw"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import pandas as pd

    print("=" * 60)
    print("### ① 三个文件的概况")
    for _name in ("putcall_daily_latest.csv", "putcall_daily.csv",
                  "putcall.csv"):
        _p = RAW / _name
        if not _p.is_file():
            print("  %-28s ❌ 不存在" % _name)
            continue
        try:
            d = pd.read_csv(_p)
            if "date" not in d.columns:
                print("  %-28s ⚠️ 无 date 列（列：%s）"
                      % (_name, list(d.columns)[:8]))
                continue
            d["date"] = d["date"].astype(str).str[:10]
            print("  %-28s %6d 行 | %s → %s | 列 %s"
                  % (_name, len(d), d["date"].min(), d["date"].max(),
                     list(d.columns)[:6]))
        except Exception as e:                            # noqa: BLE001
            print("  %-28s ❌ %s" % (_name, str(e)[:80]))

    print("\n" + "=" * 60)
    print("### ② 三个文件的 12-10~16 的 total_ratio")
    for _name in ("putcall_daily_latest.csv", "putcall_daily.csv",
                  "putcall.csv"):
        _p = RAW / _name
        if not _p.is_file():
            continue
        try:
            d = pd.read_csv(_p)
            d["date"] = d["date"].astype(str).str[:10]
            _c = [x for x in ("total_ratio",) if x in d.columns]
            if not _c:
                print("  %-28s ⚠️ 无 total_ratio" % _name)
                continue
            _t = d[d["date"] >= "2026-12-10"][["date", "total_ratio"]]
            print("  ---- %s ----" % _name)
            print(_t.to_string(index=False))
        except Exception as e:                            # noqa: BLE001
            print("  %-28s ❌ %s" % (_name, str(e)[:80]))

    print("\n" + "=" * 60)
    print("### ③ `RANK_WINDOW`")
    try:
        sys.path.insert(0, str(REPO))
        from fg_system import config
        print("  RANK_WINDOW = **%s**" % getattr(config, "RANK_WINDOW", "?"))
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s" % str(e)[:120])

    print("\n" + "=" * 60)
    print("### ④ 用 `putcall.csv` 的 756 日窗口重算 `1 - pct`")
    _p = RAW / "putcall.csv"
    if _p.is_file():
        d = pd.read_csv(_p)
        d["date"] = d["date"].astype(str).str[:10]
        d["total_ratio"] = pd.to_numeric(d["total_ratio"], errors="coerce")
        s = d.dropna(subset=["total_ratio"]).set_index("date")["total_ratio"]
        s = s.sort_index()
        print("  有效行数：**%d**（%s → %s）"
              % (len(s), s.index.min(), s.index.max()))
        for _w in (756, 252, 500):
            _t = s.tail(_w)
            print("  窗口 %d：%s → %s（%d 行）"
                  % (_w, _t.index.min(), _t.index.max(), len(_t)))
            for _d in ("2026-12-14", "2026-12-15", "2026-12-16"):
                if _d in s.index:
                    _v = float(s.loc[_d])
                    _pct = float((_t <= _v).mean()) * 100
                    print("       %s  ratio=%.2f  pct=%.1f%%  1-pct=**%.1f**"
                          % (_d, _v, _pct, 100 - _pct))

    print("\n" + "=" * 60)
    print("### ⑤ `features.csv` 的 `putcall` 列（12-10 起）")
    _f = REPO / "Data" / "features.csv"
    if _f.is_file():
        d = pd.read_csv(_f)
        d["date"] = d["date"].astype(str).str[:10]
        if "putcall" in d.columns:
            print(d[["date", "putcall"]][d["date"] >= "2026-12-10"]
                  .to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
