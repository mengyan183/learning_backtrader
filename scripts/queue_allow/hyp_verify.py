# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/hyp_verify.py` ✓。

为什么放行（2026-12-02）：`Data/positions.csv` / `accounts.csv` **被 .gitignore** ✗
⇒ `origin/main` 没有 ⇒ Windows 侧只有 1 天旧副本 ⇒ 无法本地复核 ✗
⇒ 需读 Mac 上的完整数据验证 H-001~H-004 ✓

⚠️ **只读** —— 只读 CSV + pandas 计算，不改任何数据 ✓
"""
