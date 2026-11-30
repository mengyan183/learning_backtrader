# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_list_probe.py` ✓。

为什么放行（2026-11-30）：需要看 skill 自带 `list-notes.sh` 的调用方式与返回结构 ✓

⚠️ 只跑 **`list-notes.sh`（只读）** —— 不创建、不修改、不删除任何笔记 ✓
   输出截断到 900 字，防 `run_script` 限长 ✓
"""
