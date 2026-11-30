# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_fetch_detail.py` ✓。

为什么放行（2026-11-30）：需在 Mac 上逐篇调印象笔记 `getNoteDetail`
拿正文（列表接口 `includeContent:false` ⇒ `content` 全空 ✗）✓

⚠️ **只读** —— 只调 `getNoteDetail`（查询），不创建/不修改/不删除 ✓
⚠️ 带三道保护：**断点续传**（已有 GUID 跳过）、**限速 0.15s**、
   **单篇重试 2 次** ⇒ 中断不重来、不刷爆接口 ✓
⚠️ 默认 dry-run，`--apply` 才真跑 ✓
