#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查 `.full.jsonl` 里 `content` 的**格式**（2026-11-30）。

【为什么】
  N+1 已成功（139/139）✓ 但不知道 `content` 是：
    ① **纯文本** ⇒ 直接分块入库 ✓
    ② **HTML/ENML**（印象笔记常见）⇒ 必须先剥标签 ✗
       否则 ChromaDB 里全是 `<div><span style="...">` ✗
    ③ **Markdown** ⇒ 可直接用 ✓

【判据】
  统计含 `<en-note>` / `<div` / `<span` / `<br` 的条数占比 ⇒
    >50% ⇒ ENML/HTML ⇒ **必须清洗** ✓
"""
from __future__ import annotations

import json
import os
import re
import sys

D = "/Users/xingguo/learning_backtrader/Data/yinxiang"
TAG_RE = re.compile(r"<(en-note|div|span|br|p|a|img|table|li|h[1-6])\b", re.I)


def main():
    for fn in ("微信.full.jsonl", "投资.full.jsonl"):
        p = os.path.join(D, fn)
        if not os.path.isfile(p):
            print("（无 %s）" % fn)
            continue
        rows = []
        for ln in open(p, encoding="utf-8"):
            if ln.strip():
                try:
                    rows.append(json.loads(ln))
                except ValueError:
                    pass
        if not rows:
            print("%-18s 空" % fn)
            continue

        cl = [len(str(r.get("content") or "")) for r in rows]
        n_tag = sum(1 for r in rows if TAG_RE.search(str(r.get("content") or "")))
        n_enml = sum(1 for r in rows
                     if "<en-note" in str(r.get("content") or "").lower())
        n_empty = sum(1 for c in cl if c == 0)

        cl_s = sorted(cl)
        print("=== %s ===" % fn)
        print("  条数：%d" % len(rows))
        print("  content 长度：min %d / 中位 %d / 均值 %d / max %d"
              % (cl_s[0], cl_s[len(cl_s) // 2], sum(cl) // len(cl), cl_s[-1]))
        print("  content 为空的：%d 条" % n_empty)
        print("  含 HTML 标签：%d 条（%d%%）"
              % (n_tag, n_tag * 100 // len(rows)))
        print("  含 <en-note>：%d 条" % n_enml)
        print("  ⇒ 判定：%s"
              % ("**HTML/ENML，必须清洗** ✗" if n_tag * 2 > len(rows)
                 else "纯文本/轻量标记，可直接用 ✓"))

        # 样例：找一条有内容的
        for r in rows:
            c = str(r.get("content") or "")
            if len(c) > 100:
                print("  样例（前 260 字）：")
                print("    " + c[:260].replace("\n", "\\n"))
                break
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
