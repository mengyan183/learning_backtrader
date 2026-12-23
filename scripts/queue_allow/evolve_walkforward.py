# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/evolve_walkforward.py` ✓。

为什么放行（2026-12-23，用户要求）：✗

putcall 空洞已补（1066 天）→ features.csv 的 putcall / fg_index 全历史变
⇒ 重跑 walk-forward 看变体结论是否变化 ✓

⚠️ 只跑 `--write`（写 walkforward-report.md）
   ⇒ 不跑 `--decision`（那会追加 decision-log.md ⇒ 需人工审批）
"""
