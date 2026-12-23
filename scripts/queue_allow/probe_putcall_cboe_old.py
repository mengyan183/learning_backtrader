# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_putcall_cboe_old.py` ✓。

为什么放行（2026-12-23，用户要求）：✗

想补 `putcall.csv` 的 2019-10-07 → 2023-12-29（1066 天）空洞
唯一数据源：`fetch_putcall.fetch_day(d)`（cdn.cboe.com daily_options JSON）
⚠️ 但该 endpoint 可能只覆盖 2024 起（`putcall_daily_1.csv` 从 2024-01-02 开始）

探 7 个日期：2019-10-07 / 2020-01-02 / 2021-06-01 / 2022-06-01 /
            2023-12-29 / 2024-01-02（对照）/ 2026-12-18（对照）

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
