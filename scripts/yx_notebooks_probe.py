#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拿笔记本列表 + `get-note-detail.sh` 的参数（2026-11-30）。

【为什么】
  ① 用户要求「先获取有哪些笔记本」✓
  ② `list-notes.sh` 返回里 `content` 是空的（`includeContent:false`）✗
     但 `noteTitle` 塞了大段正文 ⚠️ ⇒ 要看 `get-note-detail.sh` 怎么取真正文 ✓
  ③ 还没看到分页字段（`total`/`hasMore`）⇒ 只统计条数，不打印内容 ✓

【输出极简】笔记本列表全打（通常 < 30 个），其余只报结构 ✓
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

BASE = os.path.expanduser("~/.openclaw/skills/yinxiang-skill")


def _run(name, timeout=60):
    p = os.path.join(BASE, "scripts", name)
    if not os.path.isfile(p):
        return None, "（无 %s）" % name
    try:
        r = subprocess.run(["bash", p], capture_output=True, text=True,
                           timeout=timeout)
        return (r.stdout or ""), (r.stderr or "")
    except subprocess.TimeoutExpired:
        return None, "超时 %ds" % timeout
    except OSError as e:
        return None, "执行失败：%s" % e


def main():
    # ① 笔记本列表（用户要求）
    print("### 1. list-notebooks.sh 输出")
    out, err = _run("list-notebooks.sh")
    if out is None:
        print("  " + err)
    else:
        print("  rc ok，长度 %d" % len(out))
        try:
            j = json.loads(out)
            data = j.get("data") or j
            # 常见结构：{"data":{"notebookList":[{...}]}}
            lst = None
            for k in ("notebookList", "notebooks", "list"):
                if isinstance(data.get(k), list):
                    lst = data[k]
                    break
            if lst is None and isinstance(data, list):
                lst = data
            if lst is None:
                print("  顶层 key：%s" % list(j.keys()))
                print("  data key：%s" % (list(data.keys())
                                          if isinstance(data, dict) else "?"))
            else:
                print("  共 %d 个笔记本：" % len(lst))
                for nb in lst[:40]:
                    if isinstance(nb, dict):
                        nm = (nb.get("notebookName") or nb.get("name")
                              or nb.get("title") or "?")
                        gid = (nb.get("notebookGuid") or nb.get("guid")
                               or nb.get("id") or "?")
                        print("    %-32s %s" % (str(nm)[:32], str(gid)[:40]))
                    else:
                        print("    " + str(nb)[:80])
        except (ValueError, AttributeError):
            print("  （非 JSON，前 600 字）")
            print(out[:600])

    # ② get-note-detail.sh 源码（看参数）
    print("\n### 2. get-note-detail.sh 源码")
    p = os.path.join(BASE, "scripts", "get-note-detail.sh")
    if os.path.isfile(p):
        for ln in open(p, encoding="utf-8", errors="replace").read().splitlines():
            print("  " + ln[:130])
    else:
        print("  （不存在）")

    # ③ list-notes 只报结构（不打印正文）
    print("\n### 3. list-notes.sh 结构（不打印内容）")
    out, err = _run("list-notes.sh")
    if out is None:
        print("  " + err)
        return 0
    try:
        j = json.loads(out)
    except ValueError:
        print("  非 JSON，长度 %d" % len(out))
        return 0
    data = j.get("data") or {}
    lst = data.get("noteDetailList") or []
    print("  条数：%d" % len(lst))
    print("  data 顶层 key：%s" % list(data.keys()))
    print("  status：%s" % j.get("status"))
    if lst:
        print("  单条字段：%s" % list(lst[0].keys()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
