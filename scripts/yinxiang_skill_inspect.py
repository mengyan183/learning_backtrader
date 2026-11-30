#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查看已装的印象笔记 skill 里有什么（2026-11-30）。

【为什么】
  安装回执只说「解压出 yinxiang-skill」，但没说包里有什么 ✗
  要判断「能否批量导出笔记 → 纳入知识库」，必须先看：
    ① 有没有 `SKILL.md`（能力说明 + 调用方式）
    ② 有没有可执行脚本（能 CLI 调 ⇒ 可自动化）
    ③ 有没有 API 端点 / 是否需要 AuthToken
"""
from __future__ import annotations

import os
import sys

BASE = os.path.expanduser("~/.openclaw/skills/yinxiang-skill")


def main():
    if not os.path.isdir(BASE):
        print("❌ 目录不存在：%s" % BASE)
        return 1

    print("=== 目录树 ===")
    total = 0
    for dirpath, dirs, files in os.walk(BASE):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        rel = os.path.relpath(dirpath, BASE)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        if depth > 3:
            continue
        print("  " * depth + (os.path.basename(dirpath) if depth else ".") + "/")
        for f in sorted(files)[:30]:
            p = os.path.join(dirpath, f)
            try:
                sz = os.path.getsize(p)
            except OSError:
                sz = 0
            print("  " * (depth + 1) + "%-34s %d B" % (f[:34], sz))
            total += 1
    print("\n文件总数：%d" % total)

    # 找说明文件
    print("\n=== SKILL.md / README ===")
    found = False
    for name in ("SKILL.md", "README.md", "skill.md", "readme.md"):
        p = os.path.join(BASE, name)
        if os.path.isfile(p):
            found = True
            print("--- %s ---" % name)
            try:
                txt = open(p, encoding="utf-8", errors="replace").read()
            except OSError as e:
                print("  读取失败：%s" % e)
                continue
            print(txt[:3000])
    if not found:
        print("  （根目录没有 SKILL.md / README）")

    # 找可执行脚本
    print("\n=== 可执行脚本 / 入口 ===")
    hits = 0
    for dirpath, dirs, files in os.walk(BASE):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for f in files:
            if f.endswith((".py", ".sh", ".js", ".mjs", ".ts")):
                p = os.path.join(dirpath, f)
                print("  " + os.path.relpath(p, BASE))
                hits += 1
    if not hits:
        print("  （没有脚本 —— 可能纯 prompt 型 skill）")

    # 找 manifest / 配置
    print("\n=== manifest / 配置 ===")
    for dirpath, dirs, files in os.walk(BASE):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for f in files:
            if f in ("skill.json", "manifest.json", "config.yaml",
                     "config.yml", "package.json", "pyproject.toml"):
                print("  " + os.path.relpath(os.path.join(dirpath, f), BASE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
