# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/gh_env_diag.py` ✓。

为什么放行（2026-12-04）：查 `gh` 为何在 watcher 环境可用、
在 `run_script` 环境不可用 —— 这决定了「补推兜底」是否可靠 ✓

已排除的假设：
  · plist **没有** `EnvironmentVariables` ⇒ 继承 launchd 默认 PATH ✗
  · `fg-sync-watcher.py` **没有** `os.environ` / `PATH` 设置 ⇒ 同上 ✗
⇒ 差异只能来自**进程启动方式**或**shell 初始化**，必须实测 ✓

顺带清理：删除冗余的 `scripts/push_diag.py` + 白名单
（重复造轮子 —— `scripts/git_push_diag.py` 早就存在且更好）✗
⇒ `pack_many` **带不动删除**（`_patch_payload` 直接 `open()`）⇒ 只能脚本删 ✓

⚠️ **只读**（除删那 2 个冗余文件）✓
⚠️ 不打印凭证 ✓
⚠️ ⑧ 用**真实** helper 预演（不清空）⇒ 能看到真相 ✓
"""
