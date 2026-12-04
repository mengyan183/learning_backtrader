#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把仓库里的 CRLF 文件规范化为 LF（2026-11-30）。

【为什么】
  `.gitattributes` 写了 `*.py text eol=lf`，但仓库里有文件**存的是 CRLF**
  （历史遗留，早于 `.gitattributes`）✗

【关键：怎么找到它们】
  ❌ `git diff --numstat` —— **不行** ✗
     Mac 上工作区 == index（都是 CRLF）⇒ 无差异 ⇒ 一个都找不到 ✗
     （实测第二次任务：扫出 19 个全是 `Data/` 运行时产物，`.py` 一个没有）
  ✅ `git ls-files --eol` —— 直接读 **index 里存的行尾** ✓
     筛 `i/crlf` 且 `attr` 要求 `eol=lf` 的 ⇒ 那些才是该转的 ✓

【做什么】
  ① `git ls-files --eol` 找出 `i/crlf` + `attr eol=lf` 的文件
  ② 逐个 `git add --renormalize -- <file>`
  ③ **安全阀**：staged 的每个文件必须「增删行数相等」（纯行尾差异）✗
     任一不满足 ⇒ `git reset` 整体中止 ✓
  ④ 全满足 ⇒ commit + push ✓

【退出码】
  0 = 成功（含「无需改动」）；2 = 安全阀拦截；1 = 其他失败
"""
from __future__ import annotations

import subprocess
import sys

#: 从本文件位置推导仓库根（`scripts/` 的上一级）✓
#: ⚠️ 别硬编码 `/Users/xingguo/...` ✗ —— 那样 Windows 上跑不了 dry-run ✓
ROOT = __import__("os").path.dirname(
    __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
MSG = "chore: 按 .gitattributes 规范行尾为 LF"


def _git(*args, timeout=180):
    # 🔴 2026-12-04：**必须传 `env=_wide_env()`** ✗
    #   `run_script` 的 PATH 是 `/bin:/usr/bin`（launchd 极窄）⇒
    #   `git push` 找不到 `/usr/local/bin/gh` ⇒
    #   `credential.helper = !gh auth git-credential` 失败 ⇒ rc=128 ✗
    #   ⇒ 复用 `queue_core._wide_env`（PATH 末尾补 `/usr/local/bin`）✓
    from queue_core import _wide_env
    return subprocess.run(["git", "-C", ROOT] + list(args),
                          capture_output=True, text=True, timeout=timeout,
                          env=_wide_env())


def _crlf_files():
    """index 里是 CRLF、且 `.gitattributes` 要求 LF 的文件 ✓"""
    r = _git("ls-files", "--eol")
    if r.returncode != 0:
        return None
    out = []
    for ln in r.stdout.splitlines():
        # 形如：`i/crlf  w/crlf  attr/text=auto eol=lf\t<path>`
        if "\ti/crlf" not in ln and not ln.startswith("i/crlf"):
            continue
        if "eol=lf" not in ln:
            continue
        parts = ln.split("\t")
        if len(parts) == 2:
            out.append(parts[1])
    return out


def main():
    apply = "--apply" in sys.argv

    files = _crlf_files()
    if files is None:
        print("❌ git ls-files --eol 失败")
        return 1
    print("index 里是 CRLF、但要求 LF 的文件：%d 个" % len(files))
    if not files:
        print("✅ 无需改动")
        return 0
    for f in files[:60]:
        print("  " + f)
    if len(files) > 60:
        print("  …（还有 %d 个）" % (len(files) - 60))

    # 逐个 renormalize（**不碰**任何未列出的文件）✓
    for f in files:
        r = _git("add", "--renormalize", "--", f)
        if r.returncode != 0:
            print("❌ %s：%s" % (f, (r.stderr or "")[:150]))
            _git("reset")
            return 1

    # 安全阀
    r = _git("diff", "--cached", "--numstat")
    staged, bad = [], []
    for ln in r.stdout.splitlines():
        parts = ln.split("\t")
        if len(parts) != 3:
            continue
        a, d, f = parts
        staged.append(f)
        if not (a.isdigit() and d.isdigit() and a == d and a != "0"):
            bad.append((f, a, d))

    print("\nstaged %d 个文件" % len(staged))
    if bad:
        print("⛔ **安全阀拦截**：%d 个不是纯行尾差异 ✗" % len(bad))
        for f, a, d in bad[:10]:
            print("   %s +%s -%s" % (f, a, d))
        print("   ⇒ 已 `git reset` 撤销暂存，**没有提交任何东西** ✓")
        _git("reset")
        return 2

    # staged 必须 ⊆ 目标列表（防意外 add）
    extra = set(staged) - set(files)
    if extra:
        print("⛔ **安全阀拦截**：staged 里有 %d 个不在目标列表 ✗" % len(extra))
        for f in list(extra)[:10]:
            print("   " + f)
        _git("reset")
        return 2

    if not apply:
        print("\n[dry-run] 全部合规 ✓ 加 `--apply` 才提交 ✓")
        _git("reset")
        return 0

    r = _git("commit", "-m", "%s（%d 个）" % (MSG, len(staged)))
    if r.returncode != 0:
        print("❌ commit 失败：%s" % (r.stderr or "")[:300])
        return 1
    print("\n✅ 已提交：%s" % (r.stdout or "").strip().splitlines()[0][:120])

    r = _git("push", "origin", "HEAD:main", timeout=300)
    if r.returncode != 0:
        print("⚠️ push 失败：%s" % (r.stderr or "")[:300])
        print("   提交已在本地 ✓ 下次 push 会带上 ✓")
        return 1
    print("✅ 已推送 origin/main")
    return 0


if __name__ == "__main__":
    sys.exit(main())
