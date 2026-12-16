# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_h004_why.py` ✓。

为什么放行（2026-12-16，用户要求分析假说结论）：✗

现象：
  `[H-004] 跳过（当前状态 falsified，不再自动复检）` ✗

  而 12-14 我把 `check_h004()` 改成「**只取 `account == "stock"`**」✓
  简报显示：`YINN 浮亏 -1412.84`、09-22 是 `-1033.40`
  ⇒ `abs(-1412.84) <= abs(-1033.40)` = **False** ⇒ 应该 **adopted** ✗
  ⇒ 但结果是 **falsified** ✗ **矛盾** ✗

查 4 项：
  ① `positions.csv` 的 account 分布 + 日期范围
  ② stock 账户的**逐日浮亏**（前 3 天 + 后 3 天）
  ③ 最新日期的 stock 行（看 **`cost` vs `price`**）
     ⇒ 如果 `sync_futu` 把 cost 写成 price ⇒ 浮亏 = 0 ✗
       ⇒ `abs(0) <= abs(-1033)` = True ⇒ **falsified** ✗
  ④ 直接调用 `check_h004()` 看返回什么

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
