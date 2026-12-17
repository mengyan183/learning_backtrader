# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_putcall_files.py` ✓。

为什么放行（2026-12-17，用户要求）：✗

## 背景
  `features.csv` 的 `putcall` 变了：
    12-16 的简报时：12-14 = **37.83**, 12-15 = **37.70**
    现在（12-17）： 12-14 = **11.51**, 12-15 = **11.38**, 12-16 = **11.24**
  ⇒ 12-14/15 **都变了** ✗（差 26）

## 三个文件
  · `putcall_daily_latest.csv`（81 行，2026-08-21 → 12-15）← `fetch_putcall.py` 默认输出
  · `putcall_daily.csv`（? 行）← `build_putcall.py` 的**层 2 输入**
  · `putcall.csv`（? 行）← `build_putcall.py` 输出 ⇒ `pipeline.py` 读它

## 查 5 项
  ① 三个文件的行数 + 日期范围
  ② 三个文件 12-10~16 的 `total_ratio`（看是否一致）
  ③ `RANK_WINDOW`（config.py）
  ④ 用 `putcall.csv` 的 756 日窗口重算 12-14/15 的 `1 - pct`
     ⇒ 看是否 = **11.5 / 11.4** ✓（确认 `features.csv` 用的是 `putcall.csv`）
  ⑤ `features.csv` 的 `putcall` 列

## 为什么重要
  用户问「`putcall_daily_latest.csv` 和 `putcall.csv` 合并会有什么影响」
  ⇒ 合并会**重算全历史 756 日分位** ⇒ features.csv 的 putcall 全变
    ⇒ 贪恐指数全变 ⇒ 假说验证结论可能变 ✗
  ⇒ 所以**必须先搞清「37.8 → 11.5」是重建还是新数据**

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
