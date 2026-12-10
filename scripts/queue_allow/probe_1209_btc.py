# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_1209_btc.py` ✓。

为什么放行（2026-12-10）：查「12-09 快照仍无 BTC 行」✗

现象：
  12-09 简报 `crypto 净值2139（无负债）；币1505 / 现金634｜⚠️ 未归因1505`
  ⇒ `币1505` = `_cmv(0) + unattr_mv(1505)`
  ⇒ **`positions.csv` 仍无 BTC 行** ✗
  ⇒ 但 `UNATTR` 兜底生效 ✓、「持仓」段已无 `UNATTR` ✓
     （说明 `invest_research.py` 是最新的 ✓，但 `sync_positions.py` 的追加没生效 ✗）

关键矛盾：
  12-09 是**新日期** ⇒ `_has_today=False` ⇒ 会写 ✓
  `fix_1209ae`（`eqUsd`）12-07 入库 ⇒ 12-10 早上跑时应已落地 ✓
  ⇒ 要么「代码没落地」要么「BTC 又被挡了」✗

查 6 项：
  ① Mac 上 `sync_positions.py` 的 `eqUsd`/`accAvgPx`/`UNATTR`/`追加持仓` 次数 + mtime
  ② `positions.csv` 的 12-09 行（有无 BTC / UNATTR）
  ③ `accounts.csv` 的 12-09 行
  ④ 两个 CSV 的 mtime（判断快照何时生成）
  ⑤ `/tmp/fg_daily.log` 最近的 `[okx]` 行 —— **最关键**：
     有没有 `✅ 追加持仓 BTC`？有没有 `⚠️ BTC 缺 eqUsd`？
     两者都没有 ⇒ `_details` 为空（根本没走到追加）✗
  ⑥ 真跑 `sync_okx()` 看当前代码能否产出 BTC

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
