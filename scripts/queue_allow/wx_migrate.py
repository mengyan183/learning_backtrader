# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/wx_migrate.py` ✓。

为什么放行（2026-12-01）：7 篇 `wechat_article`（人工要点）混在字幕集合 ✗
需迁到独立集合 `wechat_article` ✓

⚠️ **复用 embedding**（`col.get(include=["embeddings"])`）⇒ 零 Ollama 调用 ✓
⚠️ **先写新集合、确认后再删旧块**（顺序反了会丢数据）✓
⚠️ 只动 `channel == "wechat_article"`，不碰字幕 ✓
⚠️ 默认 dry-run ✓
"""
