# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yinxiang_skill_inspect.py` ✓。

为什么放行（2026-11-30）：skill 装在 **Mac** 的 `~/.openclaw/skills/`，
Windows 侧看不到 ✗

⚠️ **只读** —— 只 `os.walk` + 读文本，不执行包里任何代码 ✓
"""
