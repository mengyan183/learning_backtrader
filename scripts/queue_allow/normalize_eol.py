# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/normalize_eol.py` ✓。

为什么放行（2026-11-30）：需在 **Mac** 上执行 `git add --renormalize` +
commit + push（Windows 侧的 `.gitattributes` 无法改写仓库里的 blob）✗

⚠️ 本脚本会 **commit + push** ✗ —— 但带安全阀：
   ① `git add --renormalize .` 后检查每个 staged 文件
   ② **必须**「增删行数相等」（纯行尾差异），否则整体 `git reset` 中止 ✓
   ③ 默认 dry-run，`--apply` 才真提交 ✓
"""
