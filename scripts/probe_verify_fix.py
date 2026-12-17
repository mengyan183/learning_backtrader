#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 plist 顺序 + features.csv 的 putcall 重建结果（2026-12-17）。

【为什么】
  ① `install_daily_plist` 的 verify 只打印 env/launchd 状态
     ⇒ **没验证装进去的 plist 顺序**（fetch_putcall 是否在 pipeline.run 之前）✗
  ② `run_pipeline` 的 stdout 是空的
     ⇒ **看不到 features.csv 的 putcall 变了多少** ✗

【查 3 项】
  ① `~/Library/LaunchAgents/com.xingguo.fg-daily.plist` 里
     fetch_putcall 是否在 pipeline.run 之前
  ② `Data/features.csv` 的 putcall 最近 5 行
     ⇒ 预期：12-14=11.38、12-15=7.41、12-16=7.28
  ③ `Data/features.csv` 的 fg_index / zone / target_position 最近 5 行
     ⇒ 看 putcall 变了之后 fg_index 变了多少

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    print("=" * 60)
    print("### ① 已安装的 plist 顺序")
    p = os.path.expanduser(
        "~/Library/LaunchAgents/com.xingguo.fg-daily.plist")
    if not os.path.isfile(p):
        print("  ❌ 不存在：%s" % p)
    else:
        s = io.open(p, encoding="utf-8", errors="replace").read()
        _a = s.find("scripts/fetch_putcall.py")
        _b = s.find("pipeline.run(write=True)")
        print("  文件：%s（%d 字符）" % (p, len(s)))
        print("  fetch_putcall 位置 = %d" % _a)
        print("  pipeline.run  位置 = %d" % _b)
        print("  ⇒ fetch_putcall 在前？**%s**" % (_a >= 0 and _b >= 0 and _a < _b))

    print("\n" + "=" * 60)
    print("### ② `features.csv` 的 putcall 最近 6 行")
    f = DATA / "features.csv"
    if not f.is_file():
        print("  ❌ 不存在")
    else:
        import pandas as pd
        d = pd.read_csv(f)
        d["date"] = d["date"].astype(str).str[:10]
        _cols = [c for c in ("date", "putcall", "fg_index", "zone",
                             "target_position", "target_position_raw")
                 if c in d.columns]
        print(d[_cols].tail(6).to_string(index=False))
        print("\n  预期：12-14≈**11.38**、12-15≈**7.41**、12-16≈**7.28**")

    print("\n" + "=" * 60)
    print("### ③ 重建前后对比（从 git 取不到 features ⇒ 只看当前）")
    if f.is_file():
        import pandas as pd
        d = pd.read_csv(f)
        d["date"] = d["date"].astype(str).str[:10]
        _r = d[d["date"] >= "2026-12-10"]
        if "putcall" in d.columns:
            print("  putcall：")
            print(_r[["date", "putcall"]].to_string(index=False))
        if "fg_index" in d.columns:
            print("  fg_index：")
            print(_r[["date", "fg_index"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
