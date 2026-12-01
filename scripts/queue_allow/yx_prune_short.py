# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_prune_short.py` ✓。

为什么放行（2026-12-01）：入库后发现 `min 6` 字的噪声块 ✗
需从 `yinxiang` 集合删除 `< 20` 字的块（`col.delete`，秒级，不重算向量）✓

⚠️ **只删块** —— 不动源 JSONL、不动其他集合 ✓
⚠️ 默认 dry-run，`--apply` 才删 ✓
"""
