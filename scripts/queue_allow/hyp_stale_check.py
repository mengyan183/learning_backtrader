# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/hyp_stale_check.py` ✓。

为什么放行（2026-12-02）：`adopted` 是**永久状态**、没有时效 ✗
⇒ H-002「负现金会持续」2026-10 标 adopted，2026-12 已反转但状态没变 ✗
⇒ 需定期检查哪些 `adopted` 超过 30 天未复核 ✓

⚠️ **只读** —— 只读 `evolution/hypotheses.md`，不写任何文件 ✓
⚠️ 零维护：从备注列「复核」附近的日期推断最后复核日（不改表格结构）✓
"""
