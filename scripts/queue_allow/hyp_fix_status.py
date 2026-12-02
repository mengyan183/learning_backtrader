# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/hyp_fix_status.py` ✓。

为什么放行（2026-12-02）：复核发现 4 条 adopted 里 3 条有问题 ✗
· H-002 负现金**已反转**（近 10 天仅 1 天，最新 +2859）⇒ 该 expired
· H-008/H-009 判据**已满足**（46≥40 / 46≥10）⇒ 该 open
· H-001 展示数字该改用**剔加仓 -54.9%**（原 -74.1% 含减仓影响）
⇒ 需精确改 `evolution/hypotheses.md` 的状态列 ✓

⚠️ **只做行内替换**（按 ID 定位 + 旧状态必须匹配）—— 不整文件覆盖 ✗
   （Mac 上该文件被 `evolve_review` 持续更新，Windows 副本可能落后）
⚠️ 只 `git add evolution/hypotheses.md`（不 push，交给 sync）✓
⚠️ 默认 dry-run，`--apply` 才写 ✓
"""
