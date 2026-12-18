# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_vix_jump.py` ✓。

为什么放行（2026-12-18，用户要求）：✗

现象：
  12-16 简报：`VIX 10.8 极度恐惧(T-1)〔12-15〕`
  12-17 简报：`VIX **41.4** 中性(T-1)〔12-16〕`  ⇒ **+30.6** ✗

因子定义（`fg_system/factors/vix.py`）：
  score = 100 * (1 - (0.7*level_pct + 0.3*chg_pct))
  level_pct = rolling_pct(vix, 756)
  chg_pct   = rolling_pct(chg5, 756)  （chg5 = vix.ffill().pct_change(5)）

查：
  ① vix.csv 最近 12 行
  ② vix3m.csv 最近 6 行
  ③ 用 rolling_pct 重算 12-14/15/16 的 level_pct / chg_pct / score
  ④ features.csv 的 vix 列 12-10~12-17

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
