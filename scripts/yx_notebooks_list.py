#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印笔记本列表 + 找 `searchNotesByFilter` 的过滤参数（2026-11-30）。

【为什么】
  上一轮 key 写错（`notebookList` vs 实际 `noteBookList`）⇒ 没打印出笔记本名 ✗
  且 `list-notes.sh` 的请求体被截断 ⇒ 不知道「按笔记本过滤」的参数名 ✗

【做什么】
  ① 跑 `list-notebooks.sh`，**打印全部笔记本名 + GUID** ✓
  ② 在 `references/api-commands.md` 里 grep `searchNotesByFilter` 附近的参数说明 ✓
  ③ 报告「微信」「投资」是否命中 ✓
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

BASE = os.path.expanduser("~/.openclaw/skills/yinxiang-skill")
TARGETS = ("微信", "投资")


def main():
    # ① 笔记本列表
    print("### 1. 笔记本列表")
    p = os.path.join(BASE, "scripts", "list-notebooks.sh")
    out = ""
    try:
        r = subprocess.run(["bash", p], capture_output=True, text=True,
                           timeout=60)
        out = r.stdout or ""
    except (subprocess.TimeoutExpired, OSError) as e:
        print("  执行失败：%s" % e)

    nbs = []
    if out:
        try:
            j = json.loads(out)
            data = j.get("data") or {}
            lst = data.get("noteBookList") or data.get("notebookList") or []
            nbs = lst
        except ValueError:
            print("  非 JSON，长度 %d" % len(out))

    print("  共 %d 个笔记本：" % len(nbs))
    for nb in nbs:
        if not isinstance(nb, dict):
            continue
        nm = (nb.get("notebookName") or nb.get("name")
              or nb.get("title") or "?")
        gid = (nb.get("notebookGuid") or nb.get("guid")
               or nb.get("id") or "?")
        mark = " ★" if any(t in str(nm) for t in TARGETS) else ""
        print("    %-28s %s%s" % (str(nm)[:28], str(gid)[:40], mark))

    # ② 过滤参数
    print("\n### 2. searchNotesByFilter 的过滤参数")
    ac = os.path.join(BASE, "references", "api-commands.md")
    if os.path.isfile(ac):
        txt = open(ac, encoding="utf-8", errors="replace").read()
        i = txt.find("searchNotesByFilter")
        if i < 0:
            print("  （文档里没有 searchNotesByFilter）")
        else:
            seg = txt[max(0, i - 200):i + 2200]
            # 只打含关键字词的行，控长度
            n = 0
            for ln in seg.splitlines():
                low = ln.lower()
                if any(k in low for k in ("notebook", "guid", "offset", "limit",
                                          "hasmore", "total", "filter",
                                          "keyword", "tag", "createtime")):
                    print("  " + ln.strip()[:130])
                    n += 1
                    if n >= 22:
                        break
            if not n:
                print("  （附近没有关键字段）")
    else:
        print("  （无 api-commands.md）")

    # ③ 命中报告
    print("\n### 3. 目标笔记本命中情况")
    for t in TARGETS:
        hit = [nb for nb in nbs
               if isinstance(nb, dict)
               and t in str(nb.get("notebookName") or nb.get("name") or "")]
        if hit:
            for nb in hit:
                print("  ✅ %s → %s" % (
                    nb.get("notebookName") or nb.get("name"),
                    nb.get("notebookGuid") or nb.get("guid")))
        else:
            print("  ✗ 「%s」未找到" % t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
