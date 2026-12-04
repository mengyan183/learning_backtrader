#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""停止跟踪 `Data/trade_log.csv`（保留 Mac 本地文件）—— 2026-12-04。

【为什么】
  用户明确（2026-12-04）：**`Data/` 的数据文件一律只存 Mac 本地，不进 git** ✓
  实测：`trade_log.csv` 是**唯一漏网**的数据文件 ✗
    · `trade_log_futu.csv` / `_derived` / `_merged` **都在 .gitignore**
    · `positions.csv` / `accounts.csv` / `features.csv` **也都在**
    · **只有 `trade_log.csv` 被跟踪** ✗
  ⇒ MT-62 当初只加了 `futu`，**漏了手工账本** ✗
  ⇒ 我因此误以为「它该入库」，写了 `commit_trade_log.py`
    把 12-03 的成交推上了 gitee（提交 `7e8b6da5`）✗

【本脚本】
  ① `git rm --cached Data/trade_log.csv` ⇒ **停止跟踪、保留本地文件** ✓
  ② `.gitignore` 已加 `Data/trade_log.csv`（本次同包）✓
  ③ commit + push（`index.lock` 重试）✓

【幂等】
  已不跟踪 ⇒ 打印「已停止跟踪」退出 0 ✓

【安全】
  ⚠️ `--cached` **不删本地文件** ✓（`git status` 会显示 deleted，但磁盘上还在）
  ⚠️ **只处理这一个文件** —— 不碰 `Data/kb`（408 个知识库文件，**有意入库**）✗
     也不碰 `Data/briefs`（简报归档，**有意入库**）✗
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

    # ① 还在跟踪吗 / 有没有**待提交的删除**
    #   🔴 2026-12-04：**「已不跟踪」不等于「已提交」** ✗
    #     事故：第一版 `git commit -m msg -- <path>` 对「已 staged 的删除」
    #       **不生效**（`-- <path>` 只提交**工作区**变更）✗
    #       实测：`git rm --cached` 成功、`commit` 失败 ⇒ 删除留在 index 里 ✗
    #     而重跑时 `ls-files` 已返回非零（不跟踪了）⇒ 走幂等分支直接
    #       `return 0` ⇒ **永远补不上那个删除** ⇒ 死锁 ✗
    #   ⇒ 幂等分支必须**检查 index 里有没有 D 状态** ✓
    _tracked = _git("ls-files", "--error-unmatch", TARGET).returncode == 0
    _staged = _git("diff", "--cached", "--name-status", "--", TARGET).stdout or ""
    _has_staged_del = _staged.strip().startswith("D")
    if not _tracked and not _has_staged_del:
        print("✅ `%s` 已不跟踪且无待提交 ⇒ 无需操作" % TARGET)
        print("   （本地文件是否存在：%s）"
              % ("是" if p.is_file() else "**否** ⚠️"))
        return 0

    if _tracked:
        print("① `%s` **仍被跟踪** ⇒ 执行 `git rm --cached`" % TARGET)
        print("   本地文件：%s（%.0f KB）"
              % ("存在" if p.is_file() else "**不存在** ⚠️",
                 p.stat().st_size / 1024 if p.is_file() else 0))
        r = _git("rm", "--cached", TARGET)
        if r.returncode != 0:
            print("❌ git rm --cached 失败：%s" % (r.stderr or "")[:200])
            return 1
        print("② ✅ 已停止跟踪（本地文件**保留**）")
    else:
        print("① 已不跟踪，但 index 里有**待提交的删除** ⇒ 补提交 ✓")
        print("   本地文件：%s" % ("存在" if p.is_file() else "**不存在** ⚠️"))

    # ③ 确认 .gitignore 生效
    r = _git("check-ignore", "-v", TARGET)
    if r.returncode == 0:
        print("③ ✅ 已被 .gitignore 覆盖：%s" % (r.stdout or "").strip()[:90])
    else:
        print("③ ⚠️ **未被 .gitignore 覆盖** ⇒ 下次可能又被 `git add` 捡回来 ✗")

    # ④ commit —— **先校验 staged 只有该文件**，再**不带路径**提交 ✓
    #   ⚠️ 为什么不能 `commit -- <path>`：对 staged 删除不生效（见 ① 的注释）✗
    #   ⚠️ 为什么不能裸 `commit -m`：会把**别的 staged 文件**一起带上 ✗
    #     （Windows 侧实测误带过 `docs/task-queue/*.json`）
    #   ⇒ 折中：**先检查 `diff --cached --name-only` 只有该文件** ✓
    #     若不止 ⇒ 中止（宁可不动，也不误提交）✓
    _st = [x for x in (_git("diff", "--cached", "--name-only").stdout or "").splitlines()
           if x.strip()]
    if set(_st) != {TARGET}:
        print("⛔ staged 不止该文件，**中止**（防误提交）：")
        for x in _st[:6]:
            print("   - %s" % x)
        print("   ⇒ 先在 Mac 上处理这些 staged 变更，再重跑 ✓")
        return 1
    msg = ("chore(gitignore): 停止跟踪 Data/trade_log.csv"
           "（数据文件只存 Mac 本地，不进 git）")
    r = _git("commit", "-m", msg)
    if r.returncode != 0:
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        print("❌ commit 失败：%s" % " | ".join(out.splitlines())[:300])
        return 1
    first = (r.stdout or "").strip().splitlines()
    print("④ ✅ %s" % (first[0][:110] if first else "committed"))

    # ⑤ push
    r = _git("push", "origin", "HEAD:main")
    if r.returncode == 0:
        print("⑤ ✅ 已推送 origin/main")
    else:
        err = ((r.stderr or "") + (r.stdout or "")).strip()
        print("⑤ ⚠️ push 失败（提交在本地，下次会带上）：%s"
              % " | ".join(err.splitlines())[:180])

    print("\n⇒ 远端不再有 `%s`；Mac 本地文件**未动** ✓" % TARGET)
    print("⇒ 注意：`commit_trade_log.py` 从此**失效**（git add 会被忽略）✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
