# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_putcall_src.py` ✓。

为什么放行（2026-12-14，用户要求查 PUT-CALL 源文件停在 10-07）：✗

现象：
  · 12-11 那份简报：`PUT-CALL **15.1** 极度恐惧(T-1)〔12-10〕`
  · 12-14 那份简报：`PUT-CALL **38.0** 恐惧`（**没有〔MM-DD〕标注**）
  而 VIX/TERM/PRICE/BREADTH/FED **全部没变** ✗

  之前探针看到 `putcall_daily_2.csv` 最后一行 = **2026-10-07** ✗
  ⇒ 那 38.0 是从哪来的？✗

查 5 项：
  ① `raw/` 下所有 `putcall*.csv` ⇒ 文件名 / 行数 / 列 / 最后 5 行
  ② `features.csv` 的 `put_call` 列（最后 15 行）
  ③ **谁写这些文件**（grep 脚本，找采集器）
  ④ 简报的 38.0 是哪天的（从 `features.csv` 反查）
  ⑤ 结论：是「采集器挂了」还是「口径变了」

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
