#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 PUT-CALL 的数据来源与新鲜度（2026-12-14）。

【现象】
  · 12-11 那份简报：`PUT-CALL **15.1** 极度恐惧(T-1)〔12-10〕`
  · 12-14 那份简报：`PUT-CALL **38.0** 恐惧`（**没有〔MM-DD〕标注**）
  而 VIX/TERM/PRICE/BREADTH/FED **全部没变** ✗

  `putcall_daily_2.csv` 最后一行 = **2026-10-07** ✗
  ⇒ 那 38.0 是从哪来的？

【查什么】
  ① `raw/` 下所有 `putcall*.csv`（含 `putcall_daily.csv`）
     ⇒ 文件名 / 行数 / 列 / **最后 5 行**
  ② `features.csv` 的 `put_call` 列（最后 15 行）
     ⇒ 12-11 那天是多少、12-14 有没有
  ③ **谁写这些文件**（grep 脚本）
     ⇒ 找更新 PUT-CALL 的采集器
  ④ 简报的「38.0」是哪天的
     ⇒ 从 `features.csv` 反查：哪个日期的 `put_call` 值能映射到 38.0 分位
  ⑤ 结论：是「采集器挂了」还是「口径变了」

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
RAW = DATA / "raw"
SCRIPTS = REPO / "scripts"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import pandas as pd

    # ---------- ① raw 下的 putcall 文件 ----------
    print("=" * 60)
    print("### ① `raw/` 下的 putcall 文件")
    _files = sorted([p for p in RAW.glob("*.csv")
                     if "putcall" in p.name.lower()
                     or "put_call" in p.name.lower()]) if RAW.is_dir() else []
    print("  找到 **%d 个**：%s" % (len(_files), [p.name for p in _files]))
    for p in _files:
        try:
            d = pd.read_csv(p)
            print("\n  ---- %s（%d 行，%d 列）----"
                  % (p.name, len(d), len(d.columns)))
            print("     列：%s" % list(d.columns)[:12])
            if "date" in d.columns:
                d["date"] = d["date"].astype(str).str[:10]
                print("     日期范围：**%s → %s**"
                      % (d["date"].min(), d["date"].max()))
                print("     最后 5 行：")
                print(d.tail(5).to_string(index=False)[:800])
        except Exception as e:                        # noqa: BLE001
            print("  %s ❌ %s" % (p.name, str(e)[:90]))

    # ---------- ② features.csv 的 put_call ----------
    print("\n" + "=" * 60)
    print("### ② `features.csv` 的 put_call 列")
    _f = DATA / "features.csv"
    if not _f.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(_f)
        _cols = [c for c in d.columns if "put" in c.lower()]
        print("  相关列：**%s**" % _cols)
        if "date" in d.columns and _cols:
            d["date"] = d["date"].astype(str).str[:10]
            _show = ["date"] + _cols
            print("  最后 15 行：")
            print(d[_show].tail(15).to_string(index=False))

    # ---------- ③ 谁写 putcall ----------
    print("\n" + "=" * 60)
    print("### ③ 谁写 putcall 文件")
    _hits = []
    for p in sorted(SCRIPTS.glob("*.py")):
        try:
            s = p.read_text(encoding="utf-8", errors="replace")
        except Exception:                             # noqa: BLE001
            continue
        if re.search(r"putcall|put_call|PUT_CALL", s, re.I):
            _n = len(re.findall(r"putcall|put_call|PUT_CALL", s, re.I))
            _hits.append((p.name, _n))
    print("  命中 **%d 个脚本**：" % len(_hits))
    for n, c in sorted(_hits, key=lambda x: -x[1])[:8]:
        print("     %-30s %d 处" % (n, c))

    # ---------- ④ 38.0 从哪来 ----------
    print("\n" + "=" * 60)
    print("### ④ 简报的 38.0 可能对应哪一天")
    _f2 = DATA / "features.csv"
    if _f2.is_file():
        d = pd.read_csv(_f2)
        _pc = [c for c in d.columns if "put" in c.lower()]
        if "date" in d.columns and _pc:
            _c = _pc[0]
            d["date"] = d["date"].astype(str).str[:10]
            _tail = d[["date", _c]].tail(8)
            print("  最近 8 个日期的 `%s`：" % _c)
            print(_tail.to_string(index=False))
            print("\n  ⚠️ 若这些值都是 `0.7~0.9` 量级 ⇒ 那是**比值**")
            print("     而简报的 15.1/38.0 是**分位数** ⇒ 由比值换算 ✓")
            print("  ⚠️ 若最近值**没变** ⇒ 采集器停了 ✗")
    return 0


if __name__ == "__main__":
    sys.exit(main())
