#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""清理 `Data/` 漏网跟踪 + 删除废弃脚本（2026-12-04，在 Mac 上跑）。

【三件事】
  ① **删除废弃脚本**（`git rm -f`，工作区也删）：
     · `scripts/commit_trade_log.py` —— 方向错了（`Data/` 不该入库）✗
     · `scripts/queue_allow/commit_trade_log.py` —— 同上
     · `scripts/untrack_trade_log.py` —— 被本脚本取代（只处理单文件）✗
     · `scripts/queue_allow/untrack_trade_log.py`
  ② **停止跟踪运行态 JSON**（`git rm --cached`，**保留本地文件**）：
     · `Data/state.json`（熔断/弹药状态 ⇒ 持仓决策相关，算隐私）✗
     · `Data/realtime_state.json`（**每 10 秒更新** ⇒ 入库会让历史膨胀）✗
     ⇒ 两者 `.gitignore` 里**早就有规则**（第 48 / 59 行），
       但「先提交后忽略」⇒ 已跟踪的文件不受 gitignore 影响 ✗
  ③ commit + push（`index.lock` 重试）✓

【为什么不用包同步删文件】
  `pack_many._patch_payload` 第 278 行直接 `open()` 读文件 ⇒
  **删除的文件会 `FileNotFoundError`** ✗ ⇒ patch 模式**带不动删除** ✗
  ⇒ 只能 `run_script` 在 Mac 本地 `git rm` ✓

【幂等】
  已删/已不跟踪 ⇒ 跳过，最后若无变更则打印「无变更」退出 0 ✓

【安全】
  ⚠️ `--cached` 对 `Data/*.json` ⇒ **不删本地文件** ✓
  ⚠️ `-f` 对 `scripts/*.py` ⇒ **删工作区**（这是意图：废弃脚本要清掉）✓
  ⚠️ commit **先校验 staged 只有本次涉及的文件** ⇒ 防误带 ✓
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
#: 要**物理删除**的脚本（含白名单）✓
DELETE_FILES = (
    "scripts/commit_trade_log.py",
    "scripts/queue_allow/commit_trade_log.py",
    "scripts/untrack_trade_log.py",
    "scripts/queue_allow/untrack_trade_log.py",
)
#: 要**停止跟踪但保留本地**的运行态文件 ✓
UNTRACK_FILES = (
    "Data/state.json",
    "Data/realtime_state.json",
)
_LOCK_RETRY = 6
_LOCK_SLEEP = 0.8


def _git(*args):
    # 🔴 2026-12-04：**必须传 `env=_wide_env()`** ✗
    #   `run_script` 的 PATH 是 `/bin:/usr/bin`（launchd 极窄）⇒
    #   `git push` 找不到 `/usr/local/bin/gh` ⇒ rc=128 ✗
    #   ⇒ 复用 `queue_core._wide_env`（PATH 末尾补 `/usr/local/bin`）✓
    from queue_core import _wide_env
    _env = _wide_env()
    last = None
    for i in range(_LOCK_RETRY):
        last = subprocess.run(["git", "-C", str(REPO), *args],
                              capture_output=True, text=True, timeout=60,
                              env=_env)
        if last.returncode == 0:
            return last
        _err = (last.stderr or "") + (last.stdout or "")
        if "index.lock" not in _err:
            return last
        if i + 1 < _LOCK_RETRY:
            time.sleep(_LOCK_SLEEP * (i + 1))
    return last


def _tracked(rel):
    return _git("ls-files", "--error-unmatch", rel).returncode == 0


def main():
    done = []

    # ① 删除废弃脚本
    print("### ① 删除废弃脚本")
    for rel in DELETE_FILES:
        if not _tracked(rel):
            print("  ⏭ %s：已不在 git ⇒ 跳过" % rel)
            continue
        r = _git("rm", "-f", rel)
        if r.returncode != 0:
            print("  ❌ %s：%s" % (rel, (r.stderr or "")[:160]))
            return 1
        print("  ✅ %s" % rel)
        done.append(rel)

    # ② 停止跟踪运行态 JSON（保留本地）
    print("\n### ② 停止跟踪运行态 JSON（**保留本地文件**）")
    for rel in UNTRACK_FILES:
        p = REPO / rel
        if not _tracked(rel):
            print("  ⏭ %s：已不跟踪 ⇒ 跳过（本地文件：%s）"
                  % (rel, "存在" if p.is_file() else "**不存在**"))
            continue
        r = _git("rm", "--cached", rel)
        if r.returncode != 0:
            print("  ❌ %s：%s" % (rel, (r.stderr or "")[:160]))
            return 1
        # 确认 gitignore 已覆盖（否则下次 `git add -A` 会捡回来）
        ig = _git("check-ignore", "-q", rel)
        print("  ✅ %s（本地文件%s；gitignore 覆盖：%s）"
              % (rel, "保留" if p.is_file() else "**缺失**⚠️",
                 "是" if ig.returncode == 0 else "**否** ⚠️"))
        done.append(rel)

    if not done:
        print("\n✅ 无变更 ⇒ 无需提交")
        return 0

    # ③ commit —— 先校验 staged 只有本次涉及的文件
    print("\n### ③ 提交")
    _st = [x for x in (_git("diff", "--cached", "--name-only").stdout or "").splitlines()
           if x.strip()]
    _want = set(DELETE_FILES) | set(UNTRACK_FILES)
    _extra = [x for x in _st if x not in _want]
    if _extra:
        print("  ⛔ staged 里有**本次之外**的文件，**中止**（防误提交）：")
        for x in _extra[:8]:
            print("     - %s" % x)
        print("  ⇒ 先在 Mac 上处理它们，再重跑 ✓")
        return 1
    if not _st:
        print("  ⚠️ staged 为空（可能已被 sync 提交）⇒ 跳过 commit")
    else:
        msg = ("chore(data): 删除废弃脚本 + 停止跟踪 state/realtime_state"
               "（数据只存 Mac 本地）")
        r = _git("commit", "-m", msg)
        if r.returncode != 0:
            out = ((r.stdout or "") + (r.stderr or "")).strip()
            print("  ❌ commit 失败：%s" % " | ".join(out.splitlines())[:300])
            return 1
        first = (r.stdout or "").strip().splitlines()
        print("  ✅ %s" % (first[0][:110] if first else "committed"))

    # ④ push
    r = _git("push", "origin", "HEAD:main")
    if r.returncode == 0:
        print("### ④ ✅ 已推送 origin/main")
    else:
        err = ((r.stderr or "") + (r.stdout or "")).strip()
        print("### ④ ⚠️ push 失败（提交在本地，下次会带上）：%s"
              % " | ".join(err.splitlines())[:180])

    print("\n⇒ `Data/state.json` / `realtime_state.json` **本地文件未动** ✓")
    print("⇒ 远端不再跟踪它们 ⇒ `Data/` 的数据文件**全部只在 Mac** ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
