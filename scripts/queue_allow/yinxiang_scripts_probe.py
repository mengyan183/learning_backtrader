# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yinxiang_scripts_probe.py` ✓。

为什么放行（2026-11-30）：skill 装在 Mac 的 `~/.openclaw/skills/`，
Windows 侧看不到 ✗ 需要列 `scripts/` 与 API 端点 ✓

⚠️ **只读** —— 列目录 + 读 `.md` 文本 + 正则，不执行任何代码 ✓
   Token 只报「存在/不存在」，**不回显内容** ✓
"""
