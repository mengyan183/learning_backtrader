# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/crypto_pos_diag.py` ✓。

为什么放行（2026-12-04）：12-03 简报里 **BTC 持仓凭空消失**（只剩 YINN）✗
· `有效敞口 8718 = 2906×3` ⇒ 只有 YINN
· `1/1 个标的超上限`（上份 2/2）
· `减仓顺序` 只有 YINN
· crypto 净值 2243.67 → 2070.45

两种可能**在简报里表现完全一样** ✗
  A. **真平仓** —— OKX 返回 `pos=0` ⇒ `if qty_raw == 0: continue`
  B. **接口失败/缺凭据** —— `sync_positions.py:461-468` **静默 return**
     ⇒ 只写 `accounts`、不写 `positions` ⇒ BTC 行消失 ✗
     （而 `accounts` 的 note 仍写「含借币负债…BTC 市值见 positions」⇒ 误导 ✗）

⇒ 需查 OKX 直连 + 券商流水 + `/tmp/fg_daily.log` 才能归因 ✓

⚠️ **只读** —— 不改任何文件；OKX 只调 `/api/v5/account/positions`（只读）✓
⚠️ **不打印密钥** —— 只报「creds 已加载 N 个键」✓
"""
