# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/untrack_trade_log.py` ✓。

为什么放行（2026-12-04）：用户明确 **`Data/` 的数据文件一律只存 Mac 本地** ✓
实测 `Data/trade_log.csv` 是**唯一漏网**的数据文件 ✗
  · `trade_log_futu.csv` / `_derived` / `_merged` **都在 .gitignore**
  · `positions.csv` / `accounts.csv` / `features.csv` **也都在**
  · **只有 `trade_log.csv` 被跟踪** ✗
⇒ MT-62 当初只加了 `futu`，**漏了手工账本** ✗

⚠️ **必须在 Mac 上跑** ✗ —— Windows 侧**无 push 权限**（只能 pull）✓
⚠️ `git rm --cached` **不删本地文件** ✓（只停止跟踪）
⚠️ **只处理这一个文件** —— 不碰 `Data/kb`（408 个知识库，**有意入库**）✗
   也不碰 `Data/briefs`（简报归档，**有意入库**）✗
⚠️ commit **显式给路径** —— 不带路径会误提交工作区里已 staged 的无关文件 ✗
⚠️ `.gitignore` **不在这里提交**（由同步包带上）✓
"""
