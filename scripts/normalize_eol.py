#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把仓库里的 CRLF 文件规范化为 LF（2026-11-30）。

【为什么】
  `.gitattributes` 写了 `*.py text eol=lf`，但仓库里有 **38 个文件存的是 CRLF**
  （历史遗留，早于 `.gitattributes`）✗
  ⇒ 每次 checkout 都会在工作区与 index 之间产生「全文替换」的假 diff ✗

【做什么】
  ① `git add --renormalize .` ⇒ 按 `.gitattributes` 重写 index 里的行尾 ✓
  ② **安全阀**：staged 的每个文件必须「增删行数相等」（= 纯行尾差异）✗
     任何一个不满足 ⇒ **整体中止**，不做任何提交 ✓
  ③ 全满足 ⇒ `git commit` + `git push origin HEAD:main` ✓

【为什么要有安全阀】
  `git add --renormalize .` 会扫**全仓库** ✗
  若此刻工作区恰好有别的未提交改动（比如 `Data/*.csv` 被每日链改过）
  ⇒ 会被一起 `add` 进去 ⇒ **误提交运行时数据** ✗
  ⇒ 用「增删对称」筛：纯行尾差异必然对称，内容改动几乎不可能对称 ✓

【退出码】
  0 = 成功（含「无需改动」）；2 = 安全阀拦截；1 = 其他失败
"""
from __future__ import annotations

import subprocess
import sys

ROOT = "/Users/xingguo/learning_backtrader"
MSG = "chore: 按 .gitattributes 规范行尾为 LF（38 个历史 CRLF 文件）"


def _git(*args, timeout=180):
    return subprocess.run(["git", "-C", ROOT] + list(args),
                          capture_output=True, text=True, timeout=timeout)


def main():
    apply = "--apply" in sys.argv

    # ① 先看现在有多少 CRLF 差异
    r = _git("diff", "--numstat")
    if r.returncode != 0:
        print("❌ git diff 失败：%s" % (r.stderr or "")[:200])
        return 1
    before = [ln for ln in r.stdout.splitlines() if ln.strip()]
    print("当前工作区差异：%d 个文件" % len(before))

    # ② renormalize —— 🔴 **只对「有差异且存在」的文件逐个做** ✗
    #   实测 `git add --renormalize .` 会扫**全仓库** ⇒ 撞上
    #     `Data/kb/subtitles/*.vtt`（在 index 里但工作区已删）
    #     ⇒ `fatal: unable to stat ... No such file or directory` ✗
    #   ⇒ 从 `git diff --numstat` 拿列表，跳过不存在的 ✓
    import os
    cand = []
    for ln in before:
        parts = ln.split("\t")
        if len(parts) == 3 and os.path.isfile(os.path.join(ROOT, parts[2])):
            cand.append(parts[2])
    print("待 renormalize：%d 个（跳过缺失文件 %d 个）"
          % (len(cand), len(before) - len(cand)))
    for f in cand:
        r = _git("add", "--renormalize", "--", f)
        if r.returncode != 0:
            print("❌ %s：%s" % (f, (r.stderr or "")[:150]))
            return 1

    # ③ 看 staged 了什么
    r = _git("diff", "--cached", "--numstat")
    staged = []
    for ln in r.stdout.splitlines():
        parts = ln.split("\t")
        if len(parts) != 3:
            continue
        a, d, f = parts
        staged.append((f, a, d))

    if not staged:
        print("✅ 无需改动（index 已全部符合 .gitattributes）")
        _git("reset")
        return 0

    print("\nstaged %d 个文件：" % len(staged))
    bad = []
    for f, a, d in staged:
        symmetric = a.isdigit() and d.isdigit() and a == d and a != "0"
        print("  %-52s +%-6s -%-6s %s"
              % (f[:52], a, d, "纯行尾 ✓" if symmetric else "⚠️ **非纯行尾**"))
        if not symmetric:
            bad.append(f)

    if bad:
        print("\n⛔ **安全阀拦截**：%d 个文件不是纯行尾差异 ✗" % len(bad))
        print("   （说明工作区有内容改动被一起 add 了）")
        print("   ⇒ 已 `git reset` 撤销暂存，**没有提交任何东西** ✓")
        _git("reset")
        return 2

    if not apply:
        print("\n[dry-run] 全部是纯行尾差异 ✓ 加 `--apply` 才会提交并推送 ✓")
        _git("reset")
        return 0

    # ④ 提交 + 推送
    r = _git("commit", "-m", MSG)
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
