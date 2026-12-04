#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 `gh` 为何在 watcher 环境可用、在 `run_script` 环境不可用（2026-12-04）。

【背景】
  同步链：`windows → 飞书 → mac → github → gitee → windows` ✓
  `cleanup_data_tracking.py` 的 `git push origin HEAD:main` **返回非零**：
    gh auth git-credential get: gh: command not found
    fatal: could not read Username for 'https://github.com': Device not configured
  但提交**确实到了 gitee** ⇒ 说明 `fg_sync_ingest._catch_up_push` **补推成功** ✓
  ⇒ 两个环境对 `gh` 的可见性不同 ✗

【已排除的假设】
  · plist **没有** `EnvironmentVariables` ⇒ 继承 launchd 默认 PATH ✗
  · `fg-sync-watcher.py` **没有** `os.environ` / `PATH` 设置 ⇒ 同上 ✗
  ⇒ 所以差异只能来自**进程启动方式**或**shell 初始化**，必须实测 ✓

【查八项】
  ① `run_script` 环境的 `PATH` / `sys.executable`
  ② `shutil.which("gh")` / `which("git")`（**当前进程**）
  ③ `gh` 的常见位置逐个 `os.path.exists`（`/usr/local/bin` / `/opt/homebrew/bin` / `~/.local/bin`）
  ④ 登录 shell 里的 `which gh`（`bash -lc` ⇒ 会加载 `~/.zprofile` / `~/.bash_profile`）
  ⑤ plist 实际内容（`~/Library/LaunchAgents/`）
  ⑥ `/tmp/fg_sync_watcher.log` 里的 push / gh 相关行
  ⑦ `git config --local --get-all credential.helper`（**不覆盖**）
  ⑧ **真实** `git push --dry-run origin main`（**不清空 helper**）⇒ 看真凭证链
     以及 `git log origin/main..HEAD --oneline`（有多少未推送提交）

【顺带清理】
  ⚠️ 删除冗余的 `scripts/push_diag.py` + 白名单（重复造轮子且更差）✗
     `pack_many` **带不动删除**（`_patch_payload` 直接 `open()`）⇒ 只能这里删 ✓

⚠️ **只读**（除删那 2 个冗余文件）✓
⚠️ 不打印凭证 ✓
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
#: 冗余脚本（重复造轮子，被 `git_push_diag.py` 覆盖）⇒ 删 ✗
DELETE_FILES = (
    "scripts/push_diag.py",
    "scripts/queue_allow/push_diag.py",
)
GH_CANDIDATES = (
    "/usr/local/bin/gh",          # Intel Homebrew
    "/opt/homebrew/bin/gh",       # Apple Silicon Homebrew
    "/usr/bin/gh",
    "~/.local/bin/gh",
    "~/.gh/bin/gh",
)


def _run(cmd, timeout=30, env=None, cwd=None):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           env=env, cwd=cwd, stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout or ""), (r.stderr or "")
    except subprocess.TimeoutExpired:
        return -1, "", "**超时**"
    except Exception as e:                       # noqa: BLE001
        return -1, "", "%s: %s" % (type(e).__name__, str(e)[:100])


def _git(*args, timeout=45, clean=False):
    """clean=True ⇒ 加 `-c credential.helper=`（**只用于对照**）"""
    cmd = ["git", "-C", str(REPO)]
    if clean:
        cmd += ["-c", "credential.helper="]
    cmd += list(args)
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    return _run(cmd, timeout=timeout, env=env)


def _git_cfg(key, all_=False, origin=False):
    """查配置 **不覆盖任何配置** ✓"""
    cmd = ["git", "-C", str(REPO), "config"]
    if origin:
        cmd.append("--show-origin")
    cmd.append("--get-all" if all_ else "--get")
    cmd.append(key)
    rc, out, _ = _run(cmd, timeout=15)
    return out.strip() if rc == 0 else ""


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                            # noqa: BLE001
        pass

    # ---------- 顺带清理 ----------
    print("=" * 60)
    print("### ⓿ 清理冗余脚本")
    for rel in DELETE_FILES:
        p = REPO / rel
        if not p.is_file():
            print("  ⏭ %s：不存在" % rel)
            continue
        rc, _, err = _git("rm", "-f", rel)
        if rc == 0:
            print("  ✅ 已删 %s" % rel)
        else:
            print("  ❌ %s：%s" % (rel, err[:120]))

    # ---------- ① 当前环境 ----------
    print("\n### ① run_script 进程环境")
    print("  sys.executable = %s" % sys.executable)
    print("  PATH = %s" % os.environ.get("PATH", "（空）"))
    print("  SHELL = %s" % os.environ.get("SHELL", "（空）"))
    print("  launchd?  %s" % ("（无法判断）"))

    # ---------- ② which ----------
    print("\n### ② 当前进程 which")
    for exe in ("gh", "git", "python3", "curl"):
        print("  %-8s %s" % (exe, shutil.which(exe) or "**None** ⚠️"))

    # ---------- ③ 常见位置 ----------
    print("\n### ③ gh 的常见位置")
    found = []
    for c in GH_CANDIDATES:
        p = Path(os.path.expanduser(c))
        ok = p.is_file()
        if ok:
            found.append(str(p))
        print("  %-28s %s" % (c, "✅ 存在" if ok else "❌ 无"))
    print("  ⇒ 找到 **%d** 个" % len(found))

    # ---------- ④ 登录 shell ----------
    print("\n### ④ 登录 shell 里的 which gh")
    for sh in ("/bin/zsh", "/bin/bash"):
        if not os.path.exists(sh):
            continue
        rc, out, err = _run([sh, "-lc", "which gh; echo PATH=$PATH"],
                            timeout=20)
        head = (out or err or "").strip().splitlines()
        print("  %s -lc:" % sh)
        for ln in head[:3]:
            print("     %s" % ln[:110])

    # ---------- ⑤ plist ----------
    print("\n### ⑤ LaunchAgent plist")
    for p in (Path(os.path.expanduser(
                  "~/Library/LaunchAgents/com.xingguo.fg-sync-watcher.plist")),
              REPO / "scripts" / "com.xingguo.fg-sync-watcher.plist"):
        if not p.is_file():
            print("  %s ⇒ 不存在" % p)
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        has_env = "EnvironmentVariables" in txt
        print("  %s ⇒ **EnvironmentVariables: %s**"
              % (p.name, "有 ⚠️" if has_env else "无（继承 launchd 默认）"))

    # ---------- ⑥ watcher 日志 ----------
    print("\n### ⑥ /tmp/fg_sync_watcher.log 里的 push / gh")
    lg = Path("/tmp/fg_sync_watcher.log")
    if not lg.is_file():
        print("  ⚠️ 日志不存在")
    else:
        hits = []
        for ln in lg.open(encoding="utf-8", errors="replace"):
            low = ln.lower()
            if "push" in low or "gh " in low or "gh:" in low:
                hits.append(ln.rstrip())
        print("  命中 **%d** 行，最近 5 行：" % len(hits))
        for h in hits[-5:]:
            print("     %s" % h[:120])

    # ---------- ⑦ credential.helper ----------
    print("\n### ⑦ credential.helper（**含来源**）")
    v = _git_cfg("credential.helper", all_=True, origin=True)
    for ln in (v.splitlines() or ["（无）"]):
        print("  %s" % ln[:110])
    print("  ⇒ **空值**那一行 = `credential.helper =`（**清空**继承的 osxkeychain）✗")

    # ---------- ⑧ 真实 push 预演 ----------
    print("\n### ⑧ 真实 push 预演（**不清空 helper**）")
    rc, out, err = _git("push", "--dry-run", "origin", "main", timeout=60)
    print("  退出码 **%d**" % rc)
    for ln in ((err or out or "").strip().splitlines())[-4:]:
        print("  | %s" % ln[:110])
    print("\n  未推送提交数：")
    rc2, out2, _ = _git("log", "origin/main..HEAD", "--oneline", timeout=30)
    lines = [x for x in (out2 or "").splitlines() if x.strip()]
    print("     **%d** 个" % len(lines))
    for ln in lines[:5]:
        print("     %s" % ln[:100])

    print("\n" + "=" * 60)
    print("判定表：")
    print("  ③/④ 找到 gh 但 ② 没有 ⇒ **PATH 差异** ⇒ 在脚本里显式加绝对路径 ✓")
    print("  ④ 也没有 gh           ⇒ **gh 真的没装** ⇒ push 靠 osxkeychain ✓")
    print("  ⑦ 有空值 helper        ⇒ **主动清空了 osxkeychain** ⇒ 删掉那行即可 ✓")
    print("  ⑧ rc=0                ⇒ push **本来就能成功** ⇒ 之前的失败是 `-c helper=` 造成的 ✗")
    return 0


if __name__ == "__main__":
    sys.exit(main())
