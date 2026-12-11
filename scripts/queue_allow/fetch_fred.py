# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/fetch_fred.py` ✓。

为什么放行（2026-12-11，用户要求真跑验证代理修复）：✗

背景：
  每日链 `fetch_fred.py --series DFF,DGS10,T10Y2Y` 报 **rc=1** ✗
  日志：`FRED DGS10 下载失败（key 通道不可达）`

根因（已定位）：
  `api-key` 通道**直接 `urlopen`，不传代理** ✗
    ⇒ 只靠环境变量 `http_proxy` 生效
    ⇒ 而 launchd 启动的进程**没有那些环境变量**
    ⇒ **必然走直连** ⇒ `api.stlouisfed.org` 国内时好时坏
  ⇒ 而**免 key CSV 通道**有代理 fallback ✓ ⇒ 有 key 反而更脆 ✗

修复（`fix_1211an` 已入库）：
  `api-key` 通道也改成「直连先试、失败走代理」✓
  并加 `FRED_PROXY` 环境变量覆盖 ✓

本次任务做什么：
  `fetch_fred.py --series DFF,DGS10,T10Y2Y` ⇒ **真跑** ✓
  ⇒ 验证代理修复后能否下载成功

⚠️ **会写 `Data/raw/fred_*.csv`** —— 但那是它的正常职责 ✓
  · 覆盖同名 CSV（每日链本来就这么干）✓
  · 下载失败 ⇒ `rc=1`，不写（不会破坏旧文件）✓
⚠️ 不打印密钥 ✓
"""
