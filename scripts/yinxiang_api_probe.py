#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从印象笔记 skill 的 SKILL.md 里找 **API 端点**（2026-11-30）。

【为什么】
  已知 skill 是 prompt 型（`trigger.command: /yinxiang`），靠 Agent 调 API ✗
  若 `SKILL.md` 里写了 HTTP 端点 + 认证头
  ⇒ **我可以直接写 Python 批量调**，不必经过 openclaw 对话 ✓
  ⇒ 这才是「批量导出 → 入 ChromaDB」的可行路径 ✓

【只读】
  只读 `SKILL.md` 文本、只 grep，不执行包里任何代码 ✓
"""
from __future__ import annotations

import os
import re
import sys

BASE = os.path.expanduser("~/.openclaw/skills/yinxiang-skill")

PAT = re.compile(
    r"(https?://[^\s\)\]\"'`，。]+"
    r"|YX_AUTH_TOKEN|Authorization|Bearer|X-[A-Za-z-]+"
    r"|/api/[A-Za-z0-9/_\{\}\-]+)")


def main():
    if not os.path.isdir(BASE):
        print("❌ 目录不存在：%s" % BASE)
        return 1

    print("=== 目录清单 ===")
    for dirpath, dirs, files in os.walk(BASE):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        rel = os.path.relpath(dirpath, BASE)
        for f in sorted(files):
            p = os.path.join(dirpath, f)
            print("  %-46s %d B" % (os.path.join(rel, f).lstrip("./"),
                                    os.path.getsize(p)))

    # 找 SKILL.md（可能在子目录）
    md = []
    for dirpath, dirs, files in os.walk(BASE):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for f in files:
            if f.lower().endswith(".md"):
                md.append(os.path.join(dirpath, f))

    print("\n=== Markdown 文件：%d 个 ===" % len(md))
    for p in md:
        print("  " + os.path.relpath(p, BASE))

    print("\n=== 命中的端点/认证关键字 ===")
    seen = set()
    for p in md:
        try:
            txt = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for m in PAT.finditer(txt):
            v = m.group(1).strip()
            if v in seen or len(v) < 6:
                continue
            seen.add(v)
            print("  %-58s  ← %s" % (v[:58], os.path.basename(p)))

    if not seen:
        print("  （没找到 URL / 认证头 —— 可能由 Agent 侧封装）")

    # 打印 SKILL.md 里含「api/接口/端点/http」的行
    print("\n=== 含 api/接口/端点 的行（最多 40 行）===")
    n = 0
    for p in md:
        try:
            lines = open(p, encoding="utf-8", errors="replace").read().splitlines()
        except OSError:
            continue
        for ln in lines:
            low = ln.lower()
            if any(k in low for k in ("api", "接口", "端点", "http", "curl",
                                      "token")):
                print("  " + ln.strip()[:150])
                n += 1
                if n >= 40:
                    print("  …（截断）")
                    return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
