# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/commit_yx_titles.py` ✓。

为什么放行（2026-12-01）：`fix_1201al` 的 `git add` 撞 `index.lock` ⇒
文件留在工作区但没 commit ⇒ `fix_1201ap` 被「不自动覆盖」拦下 ⇒ 死锁 ✗
需在 Mac 上补 commit ✓

⚠️ **只 add 两个指定文件**（不是 `-A`）⇒ 不碰其他未提交改动 ✓
⚠️ 先查 `index.lock` + git 进程：**有进程在跑就不删锁** ✓
⚠️ 默认 dry-run，`--apply` 才 commit + push ✓
"""
