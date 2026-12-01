# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/git_unlock.py` ✓。

为什么放行（2026-12-01）：`fix_1201al` 入库失败在
`fatal: Unable to create '.git/index.lock': File exists` ✗
残留锁会**阻塞所有后续包** ⇒ 必须能清理 ✓

⚠️ **先查有没有 git 进程在跑** —— 有则**不删**（删了会损坏 index）✓
⚠️ 只删 `index.lock`，默认 dry-run ✓
"""
