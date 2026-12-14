# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_1212_gap.py` ✓。

为什么放行（2026-12-14，用户要求分析简报后定位）：✗

现象（简报生成 12-14）：
  · 持仓: positions.csv(快照 **2026-12-11**)  ✗ 12-12/13 呢？
  · BTC 现价 46681.5（= 12-11 的价）
  · 实时参考 Binance **47939.73** ⇒ 差 **+2.7%**
  · **没有**「BTC 总盈亏（FIFO 口径）」行 ✗

而远端 `invest_research.py` 里 `_crypto_fifo` **有 3 处** ✓ 代码已落地
⇒ 说明 **`_crypto_fifo` 返回了空** ✗ 或渲染被跳过 ✗

查 6 项：
  ① `positions.csv` 的**日期范围** + 12-10~14 逐日 account 分布
     ⇒ 12-12/13 有没有 crypto 行（应该有，因为 `crypto_date()` 是自然日）
  ② `accounts.csv` 同
  ③ `/tmp/fg_daily.log` 里 **12-12/13/14** 的运行记录
     ⇒ 每日链跑了没、有没有报错
  ④ **真跑 `_crypto_fifo`**（Mac 真实数据）⇒ 看返回什么
  ⑤ `trade_log.csv` 的 crypto 记录数 + **`fee` 列是否存在**
  ⑥ 输入明细（`pos_rows` 的 symbol/qty/last_close）

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
