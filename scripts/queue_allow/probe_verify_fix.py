# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_verify_fix.py` ✓。

为什么放行（2026-12-17，用户要求）：✗

两个 task 都成功，但**都没验证到位**：
  ① `install_daily_plist` 的 verify 只打印 env/launchd 状态
     ⇒ **没验证装进去的 plist 顺序** ✗
  ② `run_pipeline` 的 stdout 是空的
     ⇒ **看不到 features.csv 的 putcall 变了多少** ✗

查 3 项：
  ① `~/Library/LaunchAgents/com.xingguo.fg-daily.plist` 里
     fetch_putcall 是否在 pipeline.run 之前
  ② `Data/features.csv` 的 putcall 最近 6 行
     ⇒ 预期：12-14≈11.38、12-15≈7.41、12-16≈7.28
  ③ `features.csv` 的 fg_index / zone / target_position 最近 6 行
     ⇒ 看 putcall 变了之后 fg_index 变了多少

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
