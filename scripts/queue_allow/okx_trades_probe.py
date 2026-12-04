# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/okx_trades_probe.py` ✓。

为什么放行（2026-12-04）：12-03 的 **BTC 持仓消失**，已确认是**真平仓**
（`/api/v5/account/positions` code=0 且 0 条）✗
但 `Data/trade_log.csv` **手工流水停在 2026-10-01** ⇒ 没有卖出记录 ✗
⇒ `merge_trades --audit` 永远 rc=1（快照推到 12-03，流水只到 10-01）✗

⇒ 需从 OKX 拉**真实成交明细**（`/trade/fills-history`，保留 3 个月）
   才能补记 —— **绝不编价格**（编了会污染对账）✗

⚠️ OKX 只调**只读**接口（positions / balance / fills-history）✓
⚠️ **不打印密钥**（只报 creds 键数）✓
⚠️ 默认 **dry-run**；`--apply` 才追加到 `trade_log.csv`（只追加、有去重）✓
"""
