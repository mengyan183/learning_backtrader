#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查导出的 JSONL 内容质量（2026-11-30）。

【要回答】
  ① `content` 是不是真的空（列表接口 `includeContent:false`）✗
  ② `noteTitle` 有多长 —— 如果它塞了正文，可能够用 ✓
  ③ 有多少条**两个字段都短**（真正需要 `getNoteDetail`）✗

【判据】
  · 若 `noteTitle` 平均 > 200 字 ⇒ 标题里就是正文，**不必 N+1** ✓
  · 若 `content` 全空且 `noteTitle` 平均 < 50 字 ⇒ **必须 N+1** ✗
"""
from __future__ import annotations

import json
import os
import sys

D = "/Users/xingguo/learning_backtrader/Data/yinxiang"


def main():
    if not os.path.isdir(D):
        print("❌ 目录不存在：%s" % D)
        return 1

    for fn in sorted(os.listdir(D)):
        if not fn.endswith(".jsonl"):
            continue
        p = os.path.join(D, fn)
        rows = []
        for ln in open(p, encoding="utf-8"):
            ln = ln.strip()
            if ln:
                try:
                    rows.append(json.loads(ln))
                except ValueError:
                    pass
        if not rows:
            print("%-12s 空文件" % fn)
            continue

        tl = [len(str(r.get("noteTitle") or "")) for r in rows]
        cl = [len(str(r.get("content") or "")) for r in rows]
        n_tags = sum(1 for r in rows if r.get("tagList"))

        def _stat(a):
            a = sorted(a)
            return ("min %d / 中位 %d / 均值 %d / max %d"
                    % (a[0], a[len(a) // 2], sum(a) // len(a), a[-1]))

        print("=== %s ===" % fn)
        print("  条数：%d" % len(rows))
        print("  noteTitle 长度：%s" % _stat(tl))
        print("  content   长度：%s" % _stat(cl))
        print("  content 全空：%s" % ("是 ✗" if max(cl) == 0 else "否 ✓"))
        print("  有标签的条数：%d" % n_tags)

        # 两个字段都短的（真正需要 getNoteDetail）
        short = sum(1 for r in rows
                    if len(str(r.get("noteTitle") or "")) < 60
                    and len(str(r.get("content") or "")) < 60)
        print("  两字段都 <60 字：%d 条（%d%%）"
              % (short, short * 100 // max(len(rows), 1)))

        print("  样例（前 2 条 title 前 120 字）：")
        for r in rows[:2]:
            print("    · %s" % str(r.get("noteTitle") or "")[:120].replace("\n", " "))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
