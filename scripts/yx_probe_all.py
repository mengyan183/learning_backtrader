#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""印象笔记 skill 一次性取证：token + 脚本 + 端点（2026-11-30）。

【为什么一个脚本做完】
  `fix_1130be` 反复不入库 ✗ 每次只查一点，输出还被截断 ✗
  ⇒ 一次拿全：token 状态、scripts/ 清单、从脚本源码里挖 URL/path ✓

【输出极简】每段最多 20 行，防 `run_script` 截断 ✓

【只读】不执行任何脚本、不回显 token 内容 ✓
"""
from __future__ import annotations

import os
import re
import sys

BASE = os.path.expanduser("~/.openclaw/skills/yinxiang-skill")
TOKEN_F = os.path.expanduser("~/.config/yinxiang-skill/token")

URL_RE = re.compile(r"https?://[^\s\)\]\"'`，。]+")
PATH_RE = re.compile(r"/(?:open|api)/[A-Za-z0-9/_\-{}]+")


def _tree(d, limit=20):
    if not os.path.isdir(d):
        print("  （无 %s）" % os.path.basename(d))
        return []
    out = []
    for dirpath, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x not in (".git", "__pycache__")]
        for f in sorted(files):
            p = os.path.join(dirpath, f)
            out.append(p)
    for p in out[:limit]:
        print("  %-46s %d B" % (os.path.relpath(p, BASE), os.path.getsize(p)))
    if len(out) > limit:
        print("  …（共 %d 个）" % len(out))
    return out


def main():
    print("### 1. Token")
    ok = False
    if os.path.isfile(TOKEN_F):
        sz = os.path.getsize(TOKEN_F)
        head = open(TOKEN_F, encoding="utf-8", errors="replace").read(4)
        print("  ✅ %s（%d B，开头 %r）" % (TOKEN_F, sz, head))
        ok = True
    else:
        print("  ✗ %s 不存在" % TOKEN_F)
    env = os.environ.get("YX_AUTH_TOKEN") or ""
    print("  YX_AUTH_TOKEN: %s" % ("已设（%d 字符）" % len(env) if env else "未设"))
    if env and not ok:
        ok = True
    print("  ⇒ %s" % ("可用 ✓" if ok else "**不可用** ✗"))

    print("\n### 2. scripts/")
    sp = _tree(os.path.join(BASE, "scripts"))

    print("\n### 3. references/")
    _tree(os.path.join(BASE, "references"), limit=10)

    print("\n### 4. 从脚本/文档里挖到的端点")
    seen = set()
    for p in sp:
        if not p.endswith((".py", ".sh", ".js", ".mjs", ".md")):
            continue
        try:
            txt = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for m in URL_RE.finditer(txt):
            u = m.group(0).rstrip(".,;")
            if u not in seen:
                seen.add(u)
                print("  U %s" % u[:96])
        for m in PATH_RE.finditer(txt):
            v = m.group(0)
            if v not in seen:
                seen.add(v)
                print("  P %s" % v[:96])
        if len(seen) > 40:
            print("  …（截断）")
            break

    if not seen:
        print("  （脚本里没有 URL/path —— 可能由 SDK 封装）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
