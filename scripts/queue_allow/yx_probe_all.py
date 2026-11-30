# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_probe_all.py` ✓。

为什么放行（2026-11-30）：skill 装在 Mac 的 `~/.openclaw/skills/`，
Windows 侧看不到 ✗ 需要一次拿全 token 状态 + 脚本清单 + API 端点 ✓

⚠️ **只读** —— 列目录 + 读文本 + 正则，不执行任何代码 ✓
   Token 只报「存在 + 长度 + 前 4 字符」，**不回显全文** ✓
"""
