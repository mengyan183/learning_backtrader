#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清理残留的 `.git/index.lock`（2026-12-01）。

【为什么】
  `fix_1201al` 入库失败：
    `fatal: Unable to create '.git/index.lock': File exists`
  ⇒ 上一次 git 操作被中断（或进程还在跑）⇒ 锁没释放 ✗
  ⇒ 之后**所有** `git add` 都会失败 ⇒ 所有包都进不来 ✗

【安全边界】
  ⚠️ **先查有没有 git 进程在跑** ✗
     有 ⇒ **不删**（可能是正常的并发操作，删了会损坏 index）
     无 ⇒ 才删锁 ✓
  ⚠️ 只删 `index.lock`，不碰其他 `.lock` ✓
  ⚠️ 默认 dry-run，`--apply` 才删 ✓
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = "/Users/xingguo/learning_backtrader"
LOCK = os.path.join(ROOT, ".git", "index.lock")


def _git_procs():
    """有没有正在跑的 git 进程（排除本脚本自己）。"""
    try:
        r = subprocess.run(["ps", "-axo", "pid,command"],
                           capture_output=True, text=True, timeout=15)
    except (subprocess.TimeoutExpired, OSError):
        return None
    hits = []
    for ln in (r.stdout or "").splitlines():
        low = ln.lower()
        if "/git" in low or " git " in low:
            if "git_unlock" in low or "ps -axo" in low:
                continue
            hits.append(ln.strip()[:120])
    return hits


def main():
    apply = "--apply" in sys.argv
    print("### 1. 锁文件")
    if not os.path.exists(LOCK):
        print("  ✅ 不存在：%s（无需处理）" % LOCK)
        return 0
    st = os.stat(LOCK)
    print("  ⚠️ 存在：%s（%d 字节）" % (LOCK, st.st_size))

    print("\n### 2. 正在跑的 git 进程")
    procs = _git_procs()
    if procs is None:
        print("  ⚠️ 查不到（ps 失败）⇒ **不敢删** ✗")
        return 1
    if procs:
        print("  ⚠️ 有 %d 个 git 进程在跑 ⇒ **不删**（可能是正常操作）✗"
              % len(procs))
        for p in procs[:8]:
            print("     " + p)
        print("  ⇒ 等它们结束再重跑本脚本 ✓")
        return 1
    print("  ✅ 无 git 进程在跑 ⇒ 锁是残留的 ✓")

    if not apply:
        print("\n[dry-run] 加 `--apply` 才删 ✓")
        return 0
    try:
        os.remove(LOCK)
        print("\n✅ 已删除 %s" % LOCK)
    except OSError as e:
        print("\n❌ 删除失败：%s" % e)
        return 1

    # 验证
    r = subprocess.run(["git", "-C", ROOT, "status", "--porcelain"],
                       capture_output=True, text=True, timeout=60)
    print("   git status rc=%d（0 ⇒ 仓库可用 ✓）" % r.returncode)
    return 0


if __name__ == "__main__":
    sys.exit(main())
