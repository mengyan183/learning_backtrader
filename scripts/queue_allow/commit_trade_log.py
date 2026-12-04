# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/commit_trade_log.py` ✓。

为什么放行（2026-12-04）：`okx_trades_probe.py --apply` 已把 12-03 的
2 条净额追加到 `Data/trade_log.csv`（Mac 工作区），但**没有 commit** ✗
因为 `fg_sync_ingest.py` 的 `DENY_ROOT_DIRS = {"data"}`
⇒ **任何包都带不动 `Data/`** ⇒ 远端永远看不到这 2 行 ✗
⇒ 只能在 Mac 上**用脚本直接 commit + push** ✓

⚠️ **只提交 `Data/trade_log.csv` 一个文件** ✗ ——
   `Data/` 下还有 `trade_log_merged.csv` 等**派生文件**
   （`merge_trades --write` 每次都会改）⇒ 一起提交会把派生数据塞进历史 ✗
⚠️ 幂等：无改动 ⇒ 打印「无变更」退出 0 ✓
⚠️ `index.lock` ⇒ 重试 6 次（递增退避）✓
⚠️ push 失败**不算致命**（提交已在本地，下次同步会带上）✓
"""
