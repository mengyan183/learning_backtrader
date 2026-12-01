# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_restore_missing.py` ✓。

为什么放行（2026-12-01）：`yx_prune_short.py` 误删了 10 条「主题索引」笔记 ✗
（「教育」「美股」「债券」「期货产品」这类标题即内容的标签式笔记）
⇒ 需按「JSONL 有、集合没有」的差集补回 ✓

⚠️ 只**补缺失的块**，不重算已有块的向量 ✓
⚠️ `chunk_all` **不过滤短块**（绕过 `MIN_CHARS`）✓
⚠️ 默认 dry-run，`--apply` 才补 ✓
"""
