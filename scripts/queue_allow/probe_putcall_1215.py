# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_putcall_1215.py` ✓。

为什么放行（2026-12-17，用户要求）：✗

## 现象（12-15 的 7.1 vs 11.38 矛盾）
  `features.csv` 的 `putcall`：
    12-14 = 11.507937 = **87/756**  ⇒ pct = 669/756 = 88.49%
    12-15 = 11.375661 = **86/756**  ⇒ pct = 670/756 = 88.62%
    12-16 = 11.243386 = **85/756**  ⇒ pct = 671/756 = 88.76%
  ⇒ 每天只 **+1** 个计数 ✗

  而 `putcall.csv` 的 `total_ratio`：
    12-14 = 1.01
    12-15 = **1.04**
  ⇒ 我按 756 日窗口重算 12-15：pct = **92.9%**（702/756）✗ 差 32

## 关键怀疑
  ⚠️ 我上次**直接用 `putcall.csv` 的索引**重算 ✗
  ⇒ 而 pipeline 用的是 **`wide.index`**（`prices.csv` 的日期）✗
    ⇒ `wide[("PUT_CALL","ratio")] = putcall.reindex(wide.index)`
    ⇒ 若 `wide.index` 有 `putcall.csv` 没有的日期 ⇒ reindex 出 NaN
      ⇒ `s.ffill()` 填成前值 ⇒ **窗口里的样本变多** ✗
  ⇒ 756 行的窗口含义**完全不同** ✗

## 查 5 项
  ① `putcall.csv` 与 `prices.csv` 的日期差（谁多谁少）
  ② 用 **wide.index** 重算 12-14/15/16 的 `1 - pct`
  ③ 在 12-15 的窗口里：**什么 v 给出 670/756**（反推当时用的 ratio）
  ④ 12-15 窗口里 `x <= 1.01` / `x <= 1.04` 的计数
  ⑤ `features.csv` 的 `putcall` 与两种重算的对比

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
