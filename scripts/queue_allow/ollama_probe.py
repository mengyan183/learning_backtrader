# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/ollama_probe.py` ✓。

为什么放行（2026-12-01）：`yx_to_kb.py` 入库失败在 Ollama embedding 层 ✗
需要确认服务在不在、`bge-m3` 在不在、能否出向量 ✓

⚠️ **只读** —— 只调 `/api/tags` 与一次 `/api/embed`，不写数据 ✓
"""
