# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_check_content.py` ✓。

为什么放行（2026-11-30）：`content` 可能是印象笔记的 **ENML/HTML**，
直接入 ChromaDB 会污染向量 ⇒ 必须先判格式 ✓

⚠️ **只读** —— 读本地 JSONL + 正则统计，不发网络请求 ✓
"""
