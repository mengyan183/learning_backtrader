# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/cleanup_data_tracking.py` ✓。

为什么放行（2026-12-04）：
  ① **删除废弃脚本**（方向错了 + 被取代）：
     · `commit_trade_log.py` —— 把 `Data/` 推上 git，违背「只存本地」✗
     · `untrack_trade_log.py` —— 只处理单文件，被本脚本取代 ✗
  ② **停止跟踪运行态 JSON**（`Data/` 数据文件全部只在 Mac）：
     · `Data/state.json`（熔断/弹药 ⇒ 持仓决策相关）✗
     · `Data/realtime_state.json`（**每 10 秒更新** ⇒ 入库会让历史膨胀）✗
     ⇒ 两者 `.gitignore` 早就有规则（48 / 59 行），但「先提交后忽略」✗

⚠️ **为什么不用包同步删文件**：
   `pack_many._patch_payload` 第 278 行直接 `open()` 读文件 ⇒
   删除的文件会 `FileNotFoundError` ⇒ **patch 模式带不动删除** ✗
   ⇒ 只能 `run_script` 在 Mac 本地 `git rm` ✓

⚠️ `--cached` 对 `Data/*.json` ⇒ **不删本地文件** ✓
⚠️ `-f` 对 `scripts/*.py` ⇒ 删工作区（意图：废弃脚本要清掉）✓
⚠️ commit 前**校验 staged 只有本次涉及的文件** ⇒ 防误带 ✓
"""
