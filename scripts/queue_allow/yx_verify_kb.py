# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_verify_kb.py` ✓。

为什么放行（2026-12-01）：`col.update` 可能清空 `documents` ✗
必须验证正文还在、`kb_search --source` 能检索到 ✓

⚠️ **只读** —— 只 `col.get` / `col.query`，不写任何数据 ✓
"""
