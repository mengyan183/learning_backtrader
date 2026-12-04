# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/push_diag.py` ✓。

为什么放行（2026-12-04）：`cleanup_data_tracking.py` 的
`git push origin HEAD:main` 返回**非零**：
  gh auth git-credential get: gh: command not found
  fatal: could not read Username for 'https://github.com': Device not configured
但提交 `90afd53b` **确实出现在 gitee 的 `origin/main`** ✓
⇒ **推成功了**，报错来自**别处** ✗

⚠️ **Windows 侧无法复现**（实测）：
  · `origin` 只有 **1 个** push URL（gitee）✓
  · `credential.helper = manager`（`C:/Program Files/Git/etc/gitconfig`）
    ⇒ **不是** `gh auth git-credential` ✗
  · `gh` 未安装
⇒ 所以 Mac 上的配置与 Windows **不同**，必须到 Mac 上查 ✓

⚠️ **只读** —— 全是 `git config` / `which` / `--dry-run` ✓
⚠️ **不打印凭证** —— URL 只显示 host ✓
⚠️ `GIT_TERMINAL_PROMPT=0` + `credential.helper=` 清空 ⇒ **不卡在等输入** ✓
"""
