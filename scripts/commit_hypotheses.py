#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""提交 Mac 本地 `evolution/hypotheses.md` 的未提交改动（2026-12-14）。

【为什么】
  `fix_1212ao` 同步时中止：
    `⛔ 与 Mac 本地未提交修改冲突，中止（不自动覆盖），冲突文件：
      - evolution/hypotheses.md`

  根因：**`evolve_h001.py` 每天跑 ⇒ 改 `hypotheses.md` ⇒ 但改完不提交** ✗
    ⇒ 每天都会产生「未提交改动」✗
    ⇒ 我每次发包都会撞上 ✗

  ⇒ 用户要求：**下发任务提交 `hypotheses.md` 的本地改动** ✓
    ⚠️ **只提交这一个文件** ✗（不能 `git add -A`）

【做什么】
  ① 查 `git status --porcelain` ⇒ 确认 `evolution/hypotheses.md` 有改动
     · 没有改动 ⇒ 打印「无需提交」⇒ **直接返回 0** ✓
  ② **只** `git add evolution/hypotheses.md` ✓
     ⚠️ 绝不用 `git add -A` / `git add .` ✗（会带进其他未跟踪文件）
  ③ `git commit -m "chore(hypotheses): 提交 Mac 本地改动（evolve 每日写）"`
  ④ 打印 `git log -1 --stat` 确认**只改了 1 个文件** ✓

【⚠️ 不 push】
  ⇒ `fg_sync_ingest` 同步时会 push ✓
  ⇒ 或用户手动 push ✓
  ⇒ 本脚本**只 commit** ✓（避免 push 失败/代理问题）

【⚠️ 环境】
  `run_script` 的 PATH 是 `/bin:/usr/bin`（launchd 极窄）✗
  ⇒ 必须传 `env=_wide_env()`（`queue_core`）✓
  ⇒ 还要处理 `index.lock` 重试 ✓
  （参考 `cleanup_data_tracking.py` 的 `_git()` ✓）
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TARGET = "evolution/hypotheses.md"
_LOCK_RETRY = 3
_LOCK_SLEEP = 0.6

MSG = "chore(hypotheses): 提交 Mac 本地改动（evolve 每日写）"


def _git(*args):
    """跑 git（带 `_wide_env` + `index.lock` 重试）✓"""
    try:
        sys.path.insert(0, str(REPO / "scripts"))
        from queue_core import _wide_env
        _env = _wide_env()
    except Exception:                                   # noqa: BLE001
        _env = None
    last = None
    for i in range(_LOCK_RETRY):
        last = subprocess.run(
            ["git", "-C", str(REPO), *args],
            capture_output=True, text=True, timeout=90, env=_env)
        if last.returncode == 0:
            return last
        _err = (last.stderr or "") + (last.stdout or "")
        if "index.lock" not in _err:
            return last
        if i + 1 < _LOCK_RETRY:
            time.sleep(_LOCK_SLEEP * (i + 1))
    return last


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    print("=" * 60)
    print("### 提交 `%s` 的本地改动" % TARGET)

    # ---------- ① 查状态 ----------
    st = _git("status", "--porcelain")
    if st.returncode != 0:
        print("❌ git status 失败：%s" % (st.stderr or st.stdout)[:300])
        return 1
    _lines = [x for x in (st.stdout or "").splitlines() if x.strip()]
    print("  `git status --porcelain` 共 **%d 行**" % len(_lines))
    for x in _lines[:20]:
        print("     %s" % x[:110])

    _hit = [x for x in _lines if TARGET in x]
    if not _hit:
        print("\n  ⇒ `%s` **没有未提交改动** ⇒ 无需提交 ✓" % TARGET)
        return 0
    print("\n  ⇒ 命中：%s" % _hit)

    # ---------- ② 只 add 这一个文件 ----------
    print("\n### ① 只 add `%s`" % TARGET)
    a = _git("add", TARGET)
    if a.returncode != 0:
        print("  ❌ git add 失败：%s" % (a.stderr or a.stdout)[:300])
        return 1
    print("  ✅ 已 add ✓")

    # 确认暂存区只有这一个文件 ✓
    c = _git("diff", "--cached", "--name-only")
    _staged = [x.strip() for x in (c.stdout or "").splitlines() if x.strip()]
    print("  暂存区文件：**%s**" % _staged)
    if _staged != [TARGET]:
        print("  ⚠️ 暂存区不止 `%s`（实际 %s）⇒ **中止** ✗" % (TARGET, _staged))
        return 1

    # ---------- ③ commit ----------
    print("\n### ② commit")
    r = _git("commit", "-m", MSG)
    if r.returncode != 0:
        _err = (r.stderr or "") + (r.stdout or "")
        if "nothing to commit" in _err:
            print("  ⇒ 没有可提交的内容 ✓")
            return 0
        print("  ❌ commit 失败：%s" % _err[:400])
        return 1
    print("  ✅ commit 成功 ✓")

    # ---------- ④ 验证 ----------
    print("\n### ③ 验证（只改了 1 个文件）")
    l = _git("log", "-1", "--stat", "--format=%h %s")
    print((l.stdout or "").rstrip()[:800])
    return 0


if __name__ == "__main__":
    sys.exit(main())
