# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_dump_detail.py` ✓。

为什么放行（2026-11-30）：`content` 全空 ⇒ 需确认 `getNoteDetail` 的
**完整字段名**（正文可能在 `noteContent` / `body` 等别处）✓

⚠️ **只读** —— 只调一次 `getNoteDetail`，不写任何文件 ✓
"""
