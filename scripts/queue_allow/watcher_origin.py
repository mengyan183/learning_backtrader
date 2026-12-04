# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/watcher_origin.py` ✓。

为什么放行（2026-12-04）：确认 watcher 是否由 **launchd** 拉起 ✓

四组对照已证明：
  · `PATH` 缺 `/usr/local/bin` ⇒ `gh` 找不到 ⇒ **push 失败**（rc=128）✗
  · `run_script` 的 PATH 是 `/bin:/usr/bin`（极窄）✗
但 `git log origin/main..HEAD` = **0** ⇒ 有人 push 成功了 ✓

⇒ 若 watcher 也是 launchd 拉起 ⇒ 它的 PATH 同样窄 ⇒ push 也失败
  ⇒ 那「未推送 0」就是**本地 ref 陈旧**的假象 ✗
  ⇒ 意味着 Mac 上的提交**可能都没到 gitee**，而我看不到 ✗
⇒ 若 watcher 是**终端/bsk 拉起** ⇒ 继承 shell PATH（含 `/usr/local/bin`）
  ⇒ 它的 push 能成功 ⇒ 只需修 `run_script` 的 PATH ✓

查六项：launchctl list / launchctl print / ps aux / 父进程链 /
**`ps eww` 读真实 PATH** / LaunchAgents plist

⚠️ **只读** —— 不启停任何服务 ✓
⚠️ 不打印凭证（只截 PATH 行）✓
"""
