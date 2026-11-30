#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""试探 `list-notes.sh`：怎么调、返回什么结构（2026-11-30）。

【为什么】
  Token 已落盘 ✓ 但不知道：
    ① `list-notes.sh` 接受什么参数（分页？笔记本过滤？）
    ② 返回什么结构（JSON？字段名？）
    ③ 默认返回几条（有无上限）
  ⇒ 这三点决定导出器怎么写 ✓

【只读】跑的是 skill 自带的只读脚本（list），不创建/不修改任何笔记 ✓
"""
from __future__ import annotations

import os
import subprocess
import sys

BASE = os.path.expanduser("~/.openclaw/skills/yinxiang-skill")


def _cat(rel, limit=1200):
    p = os.path.join(BASE, rel)
    if not os.path.isfile(p):
        print("  （无 %s）" % rel)
        return
    print("  --- %s ---" % rel)
    try:
        txt = open(p, encoding="utf-8", errors="replace").read()
    except OSError as e:
        print("  读取失败：%s" % e)
        return
    for ln in txt.splitlines()[:60]:
        print("  " + ln[:120])


def main():
    print("### 1. _common.sh（公共库）")
    _cat("scripts/_common.sh")

    print("\n### 2. list-notes.sh（源码）")
    _cat("scripts/list-notes.sh")

    print("\n### 3. 实跑 list-notes.sh")
    p = os.path.join(BASE, "scripts", "list-notes.sh")
    if not os.path.isfile(p):
        print("  （脚本不存在）")
        return 0
    try:
        r = subprocess.run(["bash", p], capture_output=True, text=True,
                           timeout=60)
    except subprocess.TimeoutExpired:
        print("  ⏱ 超时 60s")
        return 0
    except OSError as e:
        print("  执行失败：%s" % e)
        return 0

    print("  rc=%d" % r.returncode)
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    print("  stdout 长度：%d" % len(out))
    print("  --- 前 900 字 ---")
    print(out[:900])
    if len(out) > 900:
        print("  …（截断）")
    if err:
        print("  --- stderr 前 300 字 ---")
        print(err[:300])
    return 0


if __name__ == "__main__":
    sys.exit(main())
