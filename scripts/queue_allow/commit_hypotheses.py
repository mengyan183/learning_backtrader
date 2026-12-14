# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/commit_hypotheses.py` ✓。

为什么放行（2026-12-14，用户要求）：✗

背景：
  `fix_1212ao` 同步时中止：
    `⛔ 与 Mac 本地未提交修改冲突，中止（不自动覆盖），冲突文件：
      - evolution/hypotheses.md`

  根因：**`evolve_h001.py` 每天跑 ⇒ 改 `hypotheses.md` ⇒ 但改完不提交** ✗
    ⇒ 每天都会产生「未提交改动」✗
    ⇒ 每次发包都会撞上 ✗

  用户要求：**下发任务提交 `hypotheses.md` 的本地改动** ✓
    ⚠️ **只提交这一个文件** ✗（不能 `git add -A`）

做什么：
  ① `git status --porcelain` ⇒ 确认 `evolution/hypotheses.md` 有改动
     · 没有 ⇒ 打印「无需提交」⇒ return 0 ✓
  ② **只** `git add evolution/hypotheses.md` ✓
  ③ 确认暂存区**只有这一个文件** ✓（否则中止）
  ④ `git commit -m "chore(hypotheses): 提交 Mac 本地改动（evolve 每日写）"`
  ⑤ 打印 `git log -1 --stat` 确认只改了 1 个文件 ✓

⚠️ **不 push** ⇒ `fg_sync_ingest` 同步时会 push ✓

⚠️ 环境：`run_script` 的 PATH 是 `/bin:/usr/bin`（launchd 极窄）✗
  ⇒ 必须传 `env=_wide_env()`（`queue_core`）✓
  ⇒ 还要处理 `index.lock` 重试 ✓
  （参考 `cleanup_data_tracking.py` 的 `_git()` ✓）

⚠️ 不打印密钥 ✓
"""
