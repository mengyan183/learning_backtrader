# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/probe_equsd_deployed.py` ✓。

为什么放行（2026-12-08）：查 `eqUsd` 修复**到底有没有生效** ✓

背景：
  · `fix_1207ae`（12-07）把 `sync_positions.py` 的现货门槛
    从 `eq` 改成 `eqUsd`，成本改用 `accAvgPx` ✓
  · 但 **12-07 的快照仍无 BTC 行** ✗
    简报：`crypto 净值2060（无负债）；币0 / 现金634｜⚠️ 未归因1426`
  · 1426 ≈ `0.029976 × 47570` ⇒ BTC **确实还在** ✗

查什么：
  ① Mac 上部署的 `sync_positions.py` 源码里有没有 `eqUsd` / `accAvgPx`
  ② `positions.csv` 的 12-07 行有没有 crypto
  ③ `accounts.csv` 的 12-07 `cash` 是 634（新）还是 1264（旧）
  ③b 两个 CSV 的 **mtime**（判断快照何时生成 —— 可能早于修复）
  ③c **`fg_sync_ingest.py`** 的 mtime / md5 / `ALLOWED_DIRS`
     —— 它是「把飞书包落地到 Mac」的编排脚本，
        若它本身落后或白名单漏了 `scripts/` ⇒ 所有修复都到不了 ✗
  ③d **`/tmp/fg_daily.log` 里的 `[okx]` 行**
     —— 能直接看到 12-08 早上跑 `sync_positions` 时的真实输出 ✓
  ④ 真跑 `sync_okx()`（不写文件）看当前代码能否产出 BTC 行

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
