# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_check_export.py` ✓。

为什么放行（2026-11-30）：导出的 JSONL 在 Mac 的 `Data/yinxiang/`，
Windows 侧看不到 ✗ 需要确认内容质量（`content` 是否为空、
`noteTitle` 是否够长）来决定要不要逐篇调 `getNoteDetail` ✓

⚠️ **只读** —— 读本地 JSONL + 统计，不发任何网络请求 ✓
"""
