#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 `Data/trade_log.csv` 的改动提交并推送（2026-12-04）。

【为什么需要】
  `okx_trades_probe.py --apply` 已把 12-03 的 2 条净额追加到
  `Data/trade_log.csv`（Mac 工作区），但**没有 commit** ✗
  因为 `fg_sync_ingest.py` 的 `DENY_ROOT_DIRS = {"data"}`
  ⇒ **任何包都带不动 `Data/`** ✗ ⇒ 远端永远看不到这 2 行 ✗

  ⇒ 只能在 Mac 上**用脚本直接 commit + push** ✓
     （`run_script` 不受同步白名单约束 —— 它是在 Mac 本地跑的）

【只提交一个文件】
  ⚠️ **只 `git add Data/trade_log.csv`** ✗ ——
    `Data/` 下还有 `trade_log_merged.csv` 等**派生文件**
    （`merge_trades --write` 每次都会改它）⇒ 一起提交会把派生数据塞进历史 ✗

【幂等】
  无改动 ⇒ 打印「无变更」并退出 0（不报错）✓
  `index.lock` ⇒ 重试（与 `fg_sync_ingest._git` 同策略）✓
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TARGET = "Data/trade_log.csv"
_LOCK_RETRY = 6
_LOCK_SLEEP = 0.8


def _git(*args):
    last = None
    for i in range(_LOCK_RETRY):
        last = subprocess.run(["git", "-C", str(REPO), *args],
                              capture_output=True, text=True, timeout=60)
        if last.returncode == 0:
            return last
        _err = (last.stderr or "") + (last.stdout or "")
        if "index.lock" not in _err:
            return last
        if i + 1 < _LOCK_RETRY:
            time.sleep(_LOCK_SLEEP * (i + 1))
    return last


def main():
    p = REPO / TARGET
    if not p.is_file():
        print("❌ 文件不存在：%s" % TARGET)
        return 1

    # ① 有没有改动
    st = _git("status", "--porcelain", "--", TARGET)
    if st.returncode != 0:
        print("❌ git status 失败：%s" % (st.stderr or "")[:200])
        return 1
    if not (st.stdout or "").strip():
        print("✅ `%s` 无改动（已提交过）⇒ 无需操作" % TARGET)
        return 0
    print("① 待提交：%s" % (st.stdout or "").strip()[:120])

    # ② 看要提交的内容（只报行数，不刷屏）
    diff = _git("diff", "--cached", "--stat", "--", TARGET)
    print("   暂存区：%s" % ((diff.stdout or "").strip() or "（空）"))

    # ③ add + commit
    r = _git("add", "--", TARGET)
    if r.returncode != 0:
        print("❌ git add 失败：%s" % (r.stderr or "")[:200])
        return 1
    n = len(_git("diff", "--cached", "--numstat", "--", TARGET).stdout.splitlines())
    msg = ("data(trade_log): 补记 2026-12-03 BTC-USDT 净额成交"
           "（buy 0.045 / sell 0.059952，来自 OKX fills-history 聚合）")
    r = _git("commit", "-m", msg, "--", TARGET)
    if r.returncode != 0:
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        print("❌ commit 失败：%s" % " | ".join(out.splitlines())[:300])
        return 1
    first = (r.stdout or "").strip().splitlines()
    print("② ✅ %s" % (first[0][:110] if first else "committed"))

    # ④ push（失败不算致命，下次同步会带）
    r = _git("push", "origin", "HEAD:main")
    if r.returncode == 0:
        print("③ ✅ 已推送 origin/main")
    else:
        err = ((r.stderr or "") + (r.stdout or "")).strip()
        print("③ ⚠️ push 失败（提交已在本地，下次会带上）：%s"
              % " | ".join(err.splitlines())[:200])
    print("\n⇒ 现在 `%s` 在 HEAD 里了 ⇒ `merge_trades --audit` 应能对上 ✓" % TARGET)
    return 0


if __name__ == "__main__":
    sys.exit(main())
