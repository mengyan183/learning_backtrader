#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断 `git push` 的「假失败」：为什么报 github 凭证错误却推成功 —— 2026-12-04。

【现象】
  `cleanup_data_tracking.py` 的 `git push origin HEAD:main` 返回**非零**：
    gh auth git-credential get: gh: command not found
    fatal: could not read Username for 'https://github.com': Device not configured
  但提交 `90afd53b` **确实出现在 gitee 的 `origin/main`** 上 ✓
  ⇒ 说明**推成功了**，报错来自**另一个 URL** ✗

【最可能的原因】
  `origin` 配了**多个 push URL**（`git remote set-url --add`）⇒
  一次 push 会推**所有** URL ⇒ gitee 成功、github 失败 ⇒
  `git push` 返回非零（只要**任一** URL 失败），但 gitee 那边已经推上去了 ✗

【查七项】
  ① `git remote -v` —— 看有没有**多个** URL
  ② `remote.origin.url` / `remote.origin.pushurl` 的**全部取值**（`--get-all`）
  ③ `url.<base>.insteadOf` 重写规则（可能把 gitee 改写成 github）
  ④ `credential.helper`（`gh auth git-credential` 就是这个）
  ⑤ `which gh` / `gh --version`（`gh` 是否装了）
  ⑥ `push.default` / `remote.pushDefault`
  ⑦ `git push --dry-run origin HEAD:main` —— **复现**，看退出码

【只读】全部是 `git config` / `which` / `--dry-run`，**不推任何东西** ✓
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _run(*args, timeout=30):
    """跑 git 命令 ⇒ (rc, stdout, stderr) ✓

    🔴 2026-12-04：**必须禁掉交互式凭证提示** ✗
      事故：`git push --dry-run` **也会尝试认证** ⇒ 卡在
        `Username for 'https://github.com':` 等输入 ✗
        本地试跑时脚本直接挂住、无输出 ✗
      ⇒ `GIT_TERMINAL_PROMPT=0` ⇒ **立即失败**而不是等 ✓
      ⇒ 加 `-c credential.helper=`（清空助手）⇒ 也不走 gh ✓
      ⚠️ 双保险：`timeout` + 非交互 ✓
    """
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="")
    try:
        r = subprocess.run(["git", "-C", str(REPO),
                            "-c", "credential.helper=", *args],
                           capture_output=True, text=True, timeout=timeout,
                           env=env, stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout or ""), (r.stderr or "")
    except subprocess.TimeoutExpired:
        return -1, "", "**超时**（%ds）⇒ 可能在等凭证" % timeout
    except Exception as e:                       # noqa: BLE001
        return -1, "", "%s: %s" % (type(e).__name__, str(e)[:120])


def _cfg(key, all_=False, origin=False):
    """查 git 配置 ✓ **不带 `-c` 覆盖** —— 否则查不到真实配置 ✗

    🔴 2026-12-04：**配置查询不能用被覆盖的 runner** ✗
      事故：`_run` 统一加了 `-c credential.helper=`（为了 push 快速失败）
        ⇒ 用它查 `credential.helper` 永远返回**空** ✗
        ⇒ 而真实配置可能在 `~/.gitconfig` 或系统级 ✓
      ⇒ 配置查询走**独立**的 subprocess（不覆盖任何配置）✓
    """
    args = ["git", "-C", str(REPO), "config"]
    if origin:
        args.append("--show-origin")
    args.append("--get-all" if all_ else "--get")
    args.append(key)
    try:
        r = subprocess.run(args, capture_output=True, text=True,
                           timeout=15, stdin=subprocess.DEVNULL,
                           env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
        return (r.stdout or "").strip() if r.returncode == 0 else ""
    except Exception:                            # noqa: BLE001
        return ""


def main():
    # ⚠️ Windows 控制台默认 GBK ⇒ `⇒` / `✓` 会 `UnicodeEncodeError` ✗
    #   （实测：`'gbk' codec can't encode character '\u21d2'`）
    #   Mac 是 UTF-8 无此问题；这里强制一遍，两边都能跑 ✓
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                            # noqa: BLE001
        pass
    print("=" * 60)
    print("① git remote -v")
    rc, out, err = _run("remote", "-v")
    for ln in (out or err or "").splitlines():
        print("   " + ln)
    n_push = sum(1 for ln in (out or "").splitlines() if "(push)" in ln)
    print("   ⇒ push URL **%d** 个 %s"
          % (n_push, "⚠️ **多于 1 个 ⇒ 一次 push 推多个**" if n_push > 1 else "✓"))

    print("\n② remote.origin.url / pushurl（**全部取值**）")
    for key in ("remote.origin.url", "remote.origin.pushurl"):
        vals = [v for v in _cfg(key, all_=True).splitlines() if v.strip()]
        print("   %-24s %s" % (key, vals or "（无）"))
        for v in vals:
            # 只显示 host，**不显示 token** ✓
            host = v.split("//")[-1].split("/")[0] if "//" in v else v.split(":")[0]
            print("      host = %s" % host)

    print("\n③ url.<base>.insteadOf 重写规则")
    rc, out, _ = _run("config", "--get-regexp", r"^url\..*\.insteadof$")
    print("   " + (out.strip().replace("\n", "\n   ") if rc == 0 and out.strip()
                   else "（无）✓"))

    print("\n④ credential.helper（**含来源文件**）")
    for key in ("credential.helper", "credential.https://github.com.helper",
                "credential.https://gitee.com.helper"):
        v = _cfg(key, all_=True, origin=True)
        print("   %s" % key)
        for ln in (v.splitlines() or ["（无）"]):
            print("      %s" % ln[:100])
    print("   ⇒ 若 helper 是 `gh auth git-credential` 而 ⑤ `gh` 未装")
    print("     ⇒ **凭证助手失效** ⇒ https 推送拿不到用户名 ✗")

    print("\n⑤ gh 命令")
    p = shutil.which("gh")
    print("   which gh = %s %s" % (p, "" if p else "⚠️ **未安装** ⇒ 但 credential.helper 引用了它"))

    print("\n⑥ push 目标")
    for key in ("push.default", "remote.pushDefault",
                "branch.main.remote", "branch.main.merge"):
        print("   %-24s %s" % (key, _cfg(key) or "（无）"))

    print("\n⑦ 复现：`git push --dry-run origin HEAD:main`")
    rc, out, err = _run("push", "--dry-run", "origin", "HEAD:main", timeout=60)
    print("   退出码 **%d** %s" % (rc, "✓ 成功" if rc == 0 else "⚠️ 非零（但可能已推成功）"))
    for ln in ((err or out or "").strip().splitlines())[-6:]:
        print("   | " + ln[:110])

    print("\n" + "=" * 60)
    print("判定表：")
    print("  ② push URL > 1 个  ⇒ **一次 push 推多个** ⇒ 任一失败即非零 ✗")
    print("     ⇒ 修法：`git remote set-url --delete --push origin <失败的URL>` ✓")
    print("  ③ 有 insteadOf 重写 ⇒ 被悄悄改到 github ⇒ 查规则来源 ✓")
    print("  ④ helper 引用 gh 但 ⑤ gh 未装 ⇒ **凭证助手失效** ⇒ 建议换成 store/osxkeychain ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
