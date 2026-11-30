#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查印象笔记 skill 的 `scripts/` 与 `references/api-commands.md`（2026-11-30）。

【为什么】
  上一轮 SKILL.md 里提到「优先使用 `scripts/` 中的脚本或
  `references/api-commands.md` 中的命令」✗
  但输出被 `run_script` 截断，没看到它们 ✗
  ⇒ 需要知道：有哪些脚本、API 端点是什么、Token 文件在不在 ✓

【输出刻意**极简**】—— 防再次被截断 ✓
"""
from __future__ import annotations

import os
import re
import sys

BASE = os.path.expanduser("~/.openclaw/skills/yinxiang-skill")
TOKEN = os.path.expanduser("~/.config/yinxiang-skill/token")


def main():
    print("### 1. scripts/")
    sd = os.path.join(BASE, "scripts")
    if os.path.isdir(sd):
        for f in sorted(os.listdir(sd)):
            p = os.path.join(sd, f)
            print("  %-40s %d B" % (f, os.path.getsize(p)))
    else:
        print("  （无 scripts/ 目录）")

    print("\n### 2. references/")
    rd = os.path.join(BASE, "references")
    if os.path.isdir(rd):
        for f in sorted(os.listdir(rd)):
            p = os.path.join(rd, f)
            print("  %-40s %d B" % (f, os.path.getsize(p)))
    else:
        print("  （无 references/ 目录）")

    print("\n### 3. Token 文件")
    if os.path.isfile(TOKEN):
        st = os.stat(TOKEN)
        print("  ✅ 存在：%s（%d B）" % (TOKEN, st.st_size))
    else:
        print("  ✗ 不存在：%s" % TOKEN)
    print("  YX_AUTH_TOKEN 环境变量：%s"
          % ("已设置" if os.environ.get("YX_AUTH_TOKEN") else "未设置"))

    # 从 api-commands.md 提取端点
    ac = os.path.join(rd, "api-commands.md")
    if os.path.isfile(ac):
        print("\n### 4. api-commands.md 里的端点")
        try:
            txt = open(ac, encoding="utf-8", errors="replace").read()
        except OSError as e:
            print("  读取失败：%s" % e)
            return 0
        urls = sorted(set(re.findall(r"https?://[^\s\)\]\"'`，。]+", txt)))
        for u in urls[:25]:
            print("  " + u[:100])
        paths = sorted(set(re.findall(r"/open/[A-Za-z0-9/_\-]+", txt)))
        print("  --- 路径（%d 个）---" % len(paths))
        for p in paths[:30]:
            print("  " + p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
