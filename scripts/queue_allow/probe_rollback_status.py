# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_rollback_status.py` ✓。

为什么放行（2026-12-11，用户要求）：确认回滚 task 执行情况 ✗

背景：
  · `fix_trade_log_1203.py` 把 `trade_log.csv` 的
    `12-03,BTC-USDT,sell` 从 `0.059952` 错改成 `0.029976` ✗
    （`t-20261211-155620` 已跑完）
  · `probe_fillid.py` 证明 `0.059952` 才是对的
    （`SPOT`/`MARGIN` 的 `ordId` 交集 **0 个** ⇒ 两批独立成交）✓
  · 已发 `rollback_trade_log.py`（`fix_1211au`）回滚 ✓
  · 但 **task `t-20261211-161227` 没有 result** ⇒ 不确定跑了没 ✗

查 5 项：
  ① `trade_log.csv` 的 `12-03,BTC-USDT,sell` **当前值**
     ⇒ `0.059952` = 已回滚 ✓
     ⇒ `0.029976` = 还没回滚 ✗
  ② `trade_log.csv` 的 **mtime**
  ③ **备份文件**：
     · `.bak-20261211-155724`（改错前的）
     · `.pre-rollback-*`（回滚前的 ⇒ 有则说明回滚跑过 ✓）
  ④ `docs/task-queue/` 里 `t-20261211-161227*` 的**文件**
  ⑤ `/tmp/fg_daily.log` 里 rollback 相关行

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
