# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/verify_sync_okx.py` ✓。

为什么放行（2026-12-07）：验证 `sync_positions.py` 修好后 **BTC 行是否真会回来** ✓

背景：
  · 12-04 简报里 `crypto 净值1983（无负债）；**币0** / 现金1264`
    ⇒ `1983 ≠ 0 + 1264`，**差 719**（= BTC `0.014988 × ~47160`）✗
  · 根因判断：`sync_okx` 的「现货追加」写在两个 `return` **之后**
    ⇒ `/account/positions` 一失败就提前返回 ⇒ 追加永不执行 ✗
  · 已修（`fix_1207aa`）：失败只打日志、**不 return** ✓

⚠️ **为什么不直接跑 `sync_positions.py`**：
  它会**写** `accounts.csv` / `positions.csv`，而当日快照已存在
  ⇒ 要么被 `--allow-overwrite` 拦、要么**覆盖 12-04 的历史快照** ✗
  ⇒ 所以这里只调 `sync_okx()` **拿返回值**、**不落盘** ✓

⚠️ **真跑，不是模拟** —— 调的是原函数，照常访问 OKX 两个接口 ✓
⚠️ **只读** —— 不写任何 CSV ✓
⚠️ 不打印密钥 ✓
"""
