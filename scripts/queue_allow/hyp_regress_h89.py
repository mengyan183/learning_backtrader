# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/hyp_regress_h89.py` ✓。

为什么放行（2026-12-02）：复核确认 `positions.csv` 有 **46 个唯一日**
⇒ 满足 H-008「≥40」/ H-009「≥10」的判据 ⇒ 原「样本不足」是流程误判 ✗
⇒ 需在 Mac 上跑真实回归 ✓

⚠️ **只读** —— 只读 CSV + numpy/pandas 计算，不改任何数据 ✓
⚠️ 不依赖 scipy（用 `erf` 算正态 CDF）⇒ 无新依赖 ✓
"""
