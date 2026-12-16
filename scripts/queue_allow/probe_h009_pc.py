# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_h009_pc.py` ✓。

为什么放行（2026-12-16，用户要求）：✗

## ① H-009 的 falsified 复核
  12-15 输出：`[H-009] 跳过（当前状态 falsified，不再自动复检）`
  我的实现（`check_h009`）：
    · 高占比组 `ratio > 0.28`、低占比组 `ratio < 0.20`
    · `fwd10 = price[t+10]/price[t] − 1`
    · 两比例 z 检验
    · 判据：高占比组负收益率 ≤ 低占比组，或 p > 0.05 ⇒ falsified
  ⚠️ 需要看：**样本数 n**、**p 值**、**两组负收益率**
    ⇒ 如果 n 只有 5-6 条 ⇒ 统计功效很低 ⇒ p > 0.05 是必然 ✗
    ⇒ 那 falsified 可能是**样本不足的假阴性** ✗

## ② PUT-CALL 的 ratio→分位
  简报：
    12-14: `PUT-CALL 37.8（ratio 0.91）`
    12-15: `PUT-CALL 37.7（ratio 1.01）`
  ⇒ ratio 涨 0.10 ⇒ 分位只跌 0.1 ✗
  ⚠️ `putcall` = `1 - pct`（逆向）
    ⇒ ratio 涨 ⇒ 分位应该**跌** ✓
    ⇒ 但跌 0.1 太少 ✗
  ⚠️ 需要看：
    · `putcall_daily_latest.csv` 的 12-11~12-15 的 `total_ratio`
    · `features.csv` 的 `putcall` 列
    · `_factor_source_dates` 返回的 `putcall` 日期
    · `_putcall_ratio` 返回的值
    · **两者是不是同一天** ✗

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
