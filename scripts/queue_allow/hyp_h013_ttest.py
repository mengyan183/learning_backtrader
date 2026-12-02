# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/hyp_h013_ttest.py` ✓。

为什么放行（2026-12-02）：H-013 等长重算得出「切换前 23.07 → 切换后 23.36（+0.29）」
⇒ 按判据（「不小于即证伪」）判 `expired`，但 +0.29 只占 1.3%
⇒ 需加 Welch t 检验判断是否显著 ✓
⇒ `features.csv` 未被 git 跟踪 ⇒ Windows 侧只到 2026-09-18（缺切换后数据）
⇒ 必须 Mac 上跑 ✓

⚠️ **只读** —— 只读 `features.csv` + 手算 Welch（不依赖 scipy）✓
"""
