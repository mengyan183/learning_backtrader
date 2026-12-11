# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_1203_gap.py` ✓。

为什么放行（2026-12-11，用户要求）：查 `12-03` 的「数量差 4 倍」✗

现象：
  · 快照反推：`2026-12-03  BTC  sell  0.014988`
  · `trade_log`：`2026-12-03,BTC-USDT,sell,**0.059952**`
  ⇒ **差 4.0 倍** ✗
  · 而 `merge_trades` **不校验数量**（只按 `date|symbol|action`）
    ⇒ 这个差异**被静默吞掉** ✗
    ⇒ 意味着「对账通过」可能掩盖了真实的漏记 ✗

三种可能：
  ① `trade_log` 的 `0.059952` **记错了**
     （`okx_trades_probe` 聚合时加错，或 `fillSz` 单位问题）
  ② `positions.csv` 的 12-02/12-03 的 `qty` **不对**
  ③ 还有 **0.044964 BTC 不知去向**（转出 / 转成别的币）

查 5 项：
  ① `trade_log.csv` 的 12-03 全部行（含 source）
  ② `positions.csv` 的 12-01~12-04 的 crypto 行
  ③ `trade_log_derived.csv` 的 12-03 行
  ④ **OKX `fills-history`** 的 12-03 原始成交
     ⇒ **真相来源** ✓ 能判定到底是流水错还是快照错
  ⑤ 11-28~12-05 的 qty 序列 + 差集

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
