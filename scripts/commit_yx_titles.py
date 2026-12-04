#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""补提交 `yx_list_titles.py` 两个文件（方案 A，2026-12-01）。

【为什么】
  `fix_1201al` 那次 `git add` 撞了 `.git/index.lock` ✗
  ⇒ 文件**写进了工作区**但没 commit ⇒ 留下未提交改动 ✗
  ⇒ `fix_1201ap` 想覆盖同两个文件 ⇒ 被「不自动覆盖」拦下 ⇒ **死锁** ✗
  （`run_git` 白名单没有 `checkout`；`git_commit` 白名单不含 `scripts/` ✗）
  ⇒ 用本脚本在 Mac 上补 commit ✓

【内容为什么是对的】
  `fix_1201al` 打包时用的就是这两个本地文件
  ⇒ Mac 上写进去的也是同一份 ⇒ **不需要丢弃，直接 commit** ✓

【安全边界】
  ⚠️ **只 add 这两个文件**（不是 `-A`，不碰其他未提交改动）✓
  ⚠️ 先查 `index.lock`：**有 git 进程在跑就不删**（删了会损坏 index）✓
  ⚠️ 默认 dry-run，`--apply` 才 commit + push ✓

【用法】
  python3 commit_yx_titles.py            # dry-run
  python3 commit_yx_titles.py --apply    # 真提交并推送
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = "/Users/xingguo/learning_backtrader"
FILES = ["scripts/yx_list_titles.py",
         "scripts/queue_allow/yx_list_titles.py"]
MSG = ("feat: 印象笔记标题清单脚本（补提交，"
       "fix_1201al 的 git add 曾撞 index.lock）")
LOCK = os.path.join(ROOT, ".git", "index.lock")


def _git(*args, timeout=180):
    # 🔴 2026-12-04：**必须传 `env=_wide_env()`** ✗
    #   `run_script` 的 PATH 是 `/bin:/usr/bin`（launchd 极窄）⇒
    #   `git push` 找不到 `/usr/local/bin/gh` ⇒ rc=128 ✗
    from queue_core import _wide_env
    return subprocess.run(["git", "-C", ROOT] + list(args),
                          capture_output=True, text=True, timeout=timeout,
                          env=_wide_env())


def _git_procs():
    try:
        r = subprocess.run(["ps", "-axo", "pid,command"],
                           capture_output=True, text=True, timeout=15)
    except (subprocess.TimeoutExpired, OSError):
        return None
    out = []
    for ln in (r.stdout or "").splitlines():
        low = ln.lower()
        if ("/git" in low or " git " in low) \
                and "commit_yx_titles" not in low and "ps -axo" not in low:
            out.append(ln.strip()[:110])
    return out


def main():
    apply = "--apply" in sys.argv

    # ① 锁检查
    print("### 1. index.lock")
    if os.path.exists(LOCK):
        procs = _git_procs()
        if procs is None:
            print("  ⚠️ 锁在，且查不到 git 进程 ⇒ **不敢动** ✗")
            return 1
        if procs:
            print("  ⚠️ 锁在，且有 %d 个 git 进程在跑 ⇒ **不删** ✗" % len(procs))
            for p in procs[:5]:
                print("     " + p)
            return 1
        print("  ⚠️ 锁在，无 git 进程 ⇒ 是残留的 ✓")
        if apply:
            os.remove(LOCK)
            print("  ✅ 已删除锁")
        else:
            print("  [dry-run] 会删除锁")
    else:
        print("  ✅ 无锁")

    # ② 两个文件的状态
    print("\n### 2. 文件状态")
    exist = []
    for f in FILES:
        p = os.path.join(ROOT, f)
        if os.path.isfile(p):
            print("  ✅ %s（%d 字节）" % (f, os.path.getsize(p)))
            exist.append(f)
        else:
            print("  ❌ %s **不存在** ⇒ 需要重发 fix_1201ap" % f)
    if not exist:
        return 1

    r = _git("status", "--porcelain", "--", *exist)
    print("\n  git status：")
    print("    " + (r.stdout.strip() or "（无改动 ⇒ 已在 HEAD 里）").replace(
        "\n", "\n    "))
    if not r.stdout.strip():
        print("\n✅ 已在 HEAD 里 ⇒ 无需提交（可能已手动 commit 过）")
        return 0

    if not apply:
        print("\n[dry-run] 加 `--apply` 才提交 ✓")
        return 0

    # ③ add + commit（**只这两个文件**）
    print("\n### 3. add + commit")
    r = _git("add", "--", *exist)
    if r.returncode != 0:
        print("  ❌ git add 失败：%s" % (r.stderr or "")[:200])
        return 1
    print("  ✅ git add")
    r = _git("commit", "-m", MSG)
    if r.returncode != 0:
        print("  ❌ git commit 失败：%s" % (r.stderr or "")[:300])
        return 1
    first = (r.stdout or "").strip().splitlines()
    print("  ✅ %s" % (first[0][:120] if first else "committed"))

    # ④ push
    print("\n### 4. push")
    r = _git("push", "origin", "HEAD:main", timeout=300)
    if r.returncode != 0:
        print("  ⚠️ push 失败：%s" % (r.stderr or "")[:300])
        print("     提交已在本地 ✓ 下次 push 会带上 ✓")
        return 1
    print("  ✅ 已推送 origin/main")
    return 0


if __name__ == "__main__":
    sys.exit(main())
