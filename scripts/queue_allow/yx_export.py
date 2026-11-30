# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_export.py` ✓。

为什么放行（2026-11-30）：需在 Mac 上调印象笔记 API 导出「微信」「投资」
两个笔记本的**只读**内容，落盘到 `Data/yinxiang/*.jsonl` ✓

⚠️ **只读** —— 只调 `searchNotesByFilter`（查询），
   不创建/不修改/不删除任何笔记 ✓
⚠️ Token 从 `~/.config/yinxiang-skill/token` 读，**不硬编码** ✓
⚠️ `--probe` 只查 4 次（`limit:1`），`--apply` 才真导出 ✓
"""
