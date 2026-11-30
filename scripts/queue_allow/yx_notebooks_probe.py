# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yx_notebooks_probe.py` ✓。

为什么放行（2026-11-30）：需在 Mac 上调 skill 的只读脚本拿笔记本列表 ✓

⚠️ 只跑 **`list-notebooks.sh` / `list-notes.sh`（只读）** ——
   不创建、不修改、不删除任何笔记 ✓
⚠️ `list-notes` 只统计条数与字段名，**不打印笔记正文** ✓
