#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""列出全部笔记的**标题 + 正文长度**，供人工分类（2026-12-01）。

【为什么】
  知识库里混进了「微信」和「投资」两个笔记本的 139 篇笔记 ✗
  「微信」里有大量交易相关的公众号文章，但也有**生活类**（失眠、减肥、租房…）✗
  ⇒ 需要看清全貌，才能决定「哪些与投资无关」✓

【输出】
  按笔记本分组，每条一行：`序号 | 正文长度 | 标题`
  ⚠️ 标题截断到 40 字（防输出超 `run_script` 限长）✓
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
    total = 0
    for fn in sorted(os.listdir(D)):
        if not fn.endswith(".full.jsonl"):
            continue
        p = os.path.join(D, fn)
        rows = []
        for ln in open(p, encoding="utf-8"):
            if ln.strip():
                try:
                    rows.append(json.loads(ln))
                except ValueError:
                    pass
        nb = fn.replace(".full.jsonl", "")
        print("=== %s（%d 篇）===" % (nb, len(rows)))
        for k, r in enumerate(rows, 1):
            c = len(str(r.get("content") or ""))
            t = str(r.get("noteTitle") or "").replace("\n", " ")
            print("%3d|%6d|%s" % (k, c, t[:40]))
            total += 1
        print()
    print("合计 %d 篇" % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
