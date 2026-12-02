#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对比最近几份简报的**评级**与**关键数字**（2026-12-02）。

【为什么】
  `run_invest_research` 的回执只有日志，**不含简报正文** ✗
  ⇒ 无法从回执验证「同一数据日两次跑，评级是否一致」✗
  ⇒ 简报已归档到 `Data/briefs/` ⇒ 从那里读 ✓

【判据】
  同一数据日（`数据日 YYYY-MM-DD`）的多份简报：
    · 评级**相同** ⇒ `temperature=0` 生效 ✓
    · 关键数字（有效敞口/当前仓位/偏离/合计需减）**相同** ⇒ 方案 A 生效 ✓

【只读】只读本地 md 文件，不发网络请求 ✓
"""
from __future__ import annotations

import glob
import os
import re
import sys

ROOT = "/Users/xingguo/learning_backtrader"
PATS = [os.path.join(ROOT, "Data", "briefs", "**", "*.md"),
        os.path.join(ROOT, "Data", "invest_brief_*.md")]

RE_DATE = re.compile(r"数据日\s*(\d{4}-\d{2}-\d{2})")
#: 🔴 2026-12-02：**匹配整行**（评级已改成「区间」如 `减仓 ~ 强烈减仓`）✗
#   原写法 `(\S+)` 在空格处停 ⇒ 区间被截成左端（`减仓`）⇒ 误读 ✗
RE_RATE = re.compile(r"评级[:：]\s*(.+?)(?:\n|$)")
RE_EFF = re.compile(r"有效敞口:\s*([\d.]+)")
RE_POS = re.compile(r"当前\s*([\d.]+)%")
RE_DEV = re.compile(r"减仓\s*([\d.]+)pp")
RE_SUM = re.compile(r"合计需减\s*(\d+)")


def main():
    files = []
    for p in PATS:
        files.extend(glob.glob(p, recursive=True))
    files = sorted(set(files), key=lambda f: os.path.getmtime(f), reverse=True)
    if not files:
        print("❌ 找不到简报文件")
        return 1

    print("最近 6 个简报文件：")
    rows = []
    for f in files[:6]:
        try:
            t = open(f, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        d = RE_DATE.search(t)
        r = RE_RATE.search(t)
        e = RE_EFF.search(t)
        pos = RE_POS.search(t)
        dev = RE_DEV.search(t)
        sm = RE_SUM.search(t)
        mt = os.path.getmtime(f)
        import datetime as dt
        ts = dt.datetime.fromtimestamp(mt).strftime("%m-%d %H:%M")
        rows.append({
            "file": os.path.relpath(f, ROOT),
            "mtime": ts,
            "data_date": d.group(1) if d else "?",
            "rating": r.group(1) if r else "?",
            "eff": e.group(1) if e else "?",
            "pos": pos.group(1) if pos else "?",
            "dev": dev.group(1) if dev else "?",
            "sum": sm.group(1) if sm else "?",
        })

    print("%-34s %-12s %-8s %-10s %-8s %-6s %-7s %-6s"
          % ("文件", "生成", "数据日", "评级", "敞口", "仓位", "偏离", "需减"))
    for r in rows:
        print("%-34s %-12s %-8s %-10s %-8s %-6s %-7s %-6s"
              % (r["file"][-34:], r["mtime"], r["data_date"], r["rating"],
                 r["eff"], r["pos"], r["dev"], r["sum"]))

    # 按数据日分组对比
    print("\n=== 同一数据日的多份对比 ===")
    by_date = {}
    for r in rows:
        by_date.setdefault(r["data_date"], []).append(r)
    for d, rs in sorted(by_date.items()):
        if len(rs) < 2:
            continue
        ratings = {x["rating"] for x in rs}
        effs = {x["eff"] for x in rs}
        poss = {x["pos"] for x in rs}
        devs = {x["dev"] for x in rs}
        sums = {x["sum"] for x in rs}
        print("数据日 %s（%d 份）" % (d, len(rs)))
        print("  评级   ：%s  %s" % (sorted(ratings),
                                     "✅ 一致" if len(ratings) == 1 else "❌ 不同"))
        print("  有效敞口：%s  %s" % (sorted(effs),
                                     "✅ 一致" if len(effs) == 1 else "❌ 不同"))
        print("  当前仓位：%s  %s" % (sorted(poss),
                                     "✅ 一致" if len(poss) == 1 else "❌ 不同"))
        print("  偏离   ：%s  %s" % (sorted(devs),
                                     "✅ 一致" if len(devs) == 1 else "❌ 不同"))
        print("  合计需减：%s  %s" % (sorted(sums),
                                     "✅ 一致" if len(sums) == 1 else "❌ 不同"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
