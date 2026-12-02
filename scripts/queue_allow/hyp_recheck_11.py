# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/hyp_recheck_11.py` ✓。

为什么放行（2026-12-02）：`hyp_stale_check.py` 报出 **11 条 adopted 已过期**
（超 30 天未复核）⇒ 需逐条用真实数据复检 ✓
而 `features.csv` / `positions.csv` **未被 git 跟踪** ⇒ Windows 侧是旧副本
（`features.csv` 只到 2026-09-18）⇒ 必须 Mac 上跑 ✓

⚠️ **只读** —— 只读 CSV + pandas 计算，不改任何文件 ✓
⚠️ 覆盖 11 条：规律型 7 条 / schema 依赖 1 条 / 事件型 3 条 ✓
"""
