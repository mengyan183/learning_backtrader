# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_backfill_meta.py` ✓。

为什么放行（2026-12-01）：印象笔记 API 不返回创建时间 ✗
需给 `yinxiang` 集合回填 `imported_at`（取文件 mtime）✓

⚠️ **只改 metadata**（`col.update`）⇒ **不重算 embedding** ✓
   若误用 `col.add` 会重算 320 块向量（约 5 分钟）✗
⚠️ 默认 dry-run，`--apply` 才写 ✓
"""
