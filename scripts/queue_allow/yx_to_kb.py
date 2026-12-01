# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_to_kb.py` ✓。

为什么放行（2026-12-01）：需在 Mac 上把印象笔记正文写入 ChromaDB
集合 `yinxiang`（复用 `Data/kb/chroma` + Ollama bge-m3）✓

⚠️ **只写 ChromaDB** —— 不动 `Data/yinxiang/*.jsonl` 源文件，
   不碰 `yt_trading` 集合（新集合 `yinxiang` 独立）✓
⚠️ 默认增量（已有 id 跳过），`--full` 才重建集合 ✓
"""
