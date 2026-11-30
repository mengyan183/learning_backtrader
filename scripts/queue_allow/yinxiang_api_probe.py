# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yinxiang_api_probe.py` ✓。

为什么放行（2026-11-30）：skill 装在 Mac 的 `~/.openclaw/skills/`，
Windows 侧看不到 ✗ 需要确认 `SKILL.md` 里有没有 HTTP 端点 ✓

⚠️ **只读** —— `os.walk` + 读 `.md` 文本 + 正则匹配，不执行任何代码 ✓
"""
