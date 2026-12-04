#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""定位「push 假警报」的真正根因 —— 四组对照实验（2026-12-04）。

【已知】
  · `run_script` 的 PATH = `/bin:/usr/bin`（**不含** `/usr/local/bin`）
  · `gh` 装在 `/usr/local/bin/gh` ⇒ 上面两个 PATH 都**找不到** ✗
  · local `.git/config` 有两条 `credential.helper`：
      ① 空值（清空继承的 osxkeychain）
      ② `!gh auth git-credential`（依赖 gh）
  · `git push --dry-run` ⇒ rc=128 + `gh: command not found`
  · **但** `git log origin/main..HEAD` = **0** ⇒ 远端有全部提交 ✗ 矛盾

【本脚本：四组对照，全部 `--dry-run`（**不真推**）】
  A. 现状                     ⇒ 复现基线
  B. `PATH` 加 `/usr/local/bin` ⇒ 若 rc=0 ⇒ **PATH 是根因**
  C. `-c credential.helper=osxkeychain` ⇒ 若 rc=0 ⇒ **helper 配置是根因**
  D. B + C 双修               ⇒ 若 A 之外的都失败、D 成功 ⇒ 两个都要修

【另查】
  · `~/.netrc` 是否存在（git 在 helper 全失败后会走它）✓
  · `git log origin/main..HEAD` 计数（确认「已推」）
  · `git log HEAD..origin/main` 计数（确认「落后」）

⚠️ **绝不真推** —— 全部 `--dry-run` ✓
⚠️ **不改任何配置** —— 用 `-c` 临时覆盖，不写文件 ✓
⚠️ 不打印凭证 ✓
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BASE_ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0")


def _push(extra_env=None, extra_cfg=()):
    """跑一次 `git push --dry-run origin main` ⇒ (rc, 尾部错误)"""
    env = dict(BASE_ENV)
    if extra_env:
        env.update(extra_env)
    cmd = ["git", "-C", str(REPO)]
    for c in extra_cfg:
        cmd += ["-c", c]
    cmd += ["push", "--dry-run", "origin", "main"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=90,
                           env=env, stdin=subprocess.DEVNULL)
        tail = ((r.stderr or "") + (r.stdout or "")).strip().splitlines()
        return r.returncode, (tail[-2:] if tail else [])
    except subprocess.TimeoutExpired:
        return -1, ["**超时**"]


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                            # noqa: BLE001
        pass

    print("=" * 62)
    print("### 现状")
    print("  PATH = %s" % os.environ.get("PATH", "（空）"))

    print("\n### 四组对照（全部 --dry-run，**不真推**）")
    groups = [
        ("A 现状", {}, ()),
        ("B PATH+usr/local", {"PATH": "/usr/local/bin:" + os.environ.get("PATH", "")}, ()),
        ("C helper=osxkeychain", {}, ("credential.helper=osxkeychain",)),
        ("D B+C 双修", {"PATH": "/usr/local/bin:" + os.environ.get("PATH", "")},
         ("credential.helper=osxkeychain",)),
    ]
    results = {}
    for label, env, cfg in groups:
        rc, tail = _push(env, cfg)
        results[label] = rc
        print("\n  【%s】rc=**%d** %s"
              % (label, rc, "✅ 成功" if rc == 0 else "❌ 失败"))
        for t in tail:
            print("     | %s" % t[:105])

    print("\n" + "=" * 62)
    print("### 判定")
    a, b, c, d = (results["A 现状"], results["B PATH+usr/local"],
                  results["C helper=osxkeychain"], results["D B+C 双修"])
    if a == 0:
        print("  ⚠️ 现状就成功 ⇒ **之前看到的报错不是 push 造成的**")
        print("     ⇒ 查 `cleanup_data_tracking.py` 的 `_git` 是否传了额外参数 ✗")
    elif b == 0 and c != 0:
        print("  ✅ **根因 = PATH** ⇒ `gh` 找不到")
        print("     ⇒ 修法：在 push 前把 `/usr/local/bin` 加进 PATH ✓")
    elif c == 0 and b != 0:
        print("  ✅ **根因 = credential.helper 配置**")
        print("     ⇒ 修法：删掉 local `.git/config` 里那两条 helper（恢复 osxkeychain）✓")
    elif d == 0:
        print("  ✅ **两个都是根因** ⇒ PATH 和 helper 都要修 ✓")
    else:
        print("  ❌ 四组全失败 ⇒ 凭证本身失效 ⇒ 查 `~/.netrc` / 钥匙串条目 ✗")

    # ---------- 补充信息 ----------
    print("\n### 凭证来源排查")
    for p, label in ((Path(os.path.expanduser("~/.netrc")), "~/.netrc"),
                     (Path(os.path.expanduser("~/.git-credentials")), "~/.git-credentials")):
        print("  %-22s %s" % (label, "✅ 存在" if p.is_file() else "❌ 无"))

    print("\n### 领先/落后远端")
    for args, label in ((["log", "origin/main..HEAD", "--oneline"], "未推送"),
                        (["log", "HEAD..origin/main", "--oneline"], "落后远端")):
        try:
            r = subprocess.run(["git", "-C", str(REPO)] + args,
                               capture_output=True, text=True, timeout=30,
                               env=BASE_ENV, stdin=subprocess.DEVNULL)
            n = len([x for x in (r.stdout or "").splitlines() if x.strip()])
            print("  %-10s **%d** 个" % (label, n))
        except Exception as e:                   # noqa: BLE001
            print("  %-10s ❌ %s" % (label, type(e).__name__))

    print("\n### 最近 3 次 push 的痕迹（reflog）")
    try:
        r = subprocess.run(["git", "-C", str(REPO), "reflog", "-3"],
                           capture_output=True, text=True, timeout=20,
                           env=BASE_ENV, stdin=subprocess.DEVNULL)
        for ln in (r.stdout or "").strip().splitlines()[:3]:
            print("  %s" % ln[:110])
    except Exception:                            # noqa: BLE001
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
