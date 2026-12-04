#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""确认 watcher 是不是 launchd 拉起的，以及它的真实 PATH（2026-12-04）。

【为什么必须先查这个】
  四组对照已证明：**PATH 缺 `/usr/local/bin` ⇒ `gh` 找不到 ⇒ push 失败** ✗
  而 `run_script` 的 PATH 是 `/bin:/usr/bin`（极窄）✗
  ⇒ 但「未推送 0 个」说明**有人 push 成功了** ✓
  ⇒ 若 watcher 也是 launchd 拉起 ⇒ 它的 PATH 同样不含 `/usr/local/bin`
    ⇒ 它的 push **也失败** ⇒ 那「未推送 0」就是**本地 ref 陈旧**的假象 ✗
    ⇒ 意味着 Mac 上的提交**可能都没到 gitee**，而我看不到 ✗
  ⇒ 若 watcher 是**终端/bsk 拉起** ⇒ 继承用户 shell 的 PATH（含 `/usr/local/bin`）
    ⇒ 它的 push 能成功 ✓ ⇒ 只需修 `run_script` 的 PATH ✓

【查六项】
  ① `launchctl list | grep fg-sync` —— 是否注册、有无 PID、上次退出码
  ② `launchctl print gui/<uid>/com.xingguo.fg-sync-watcher` —— 详细状态
  ③ `ps aux | grep fg-sync-watcher` —— 有没有进程、PPID 是多少
  ④ `ps -o pid,ppid,command -p <pid>` + 父进程是什么
  ⑤ **`ps eww -p <pid>`** —— **读该进程的真实环境变量**（关键：PATH）
  ⑥ `~/Library/LaunchAgents/` 里 plist 的存在与 mtime

⚠️ **只读** ✓ 不启停任何服务 ✓
⚠️ 不打印凭证（只截 PATH 相关行）✓
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

LABEL = "com.xingguo.fg-sync-watcher"
PAT = "fg-sync-watcher"


def _sh(cmd, timeout=25):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           timeout=timeout, stdin=subprocess.DEVNULL)
        return (r.stdout or "") + (r.stderr or "")
    except Exception as e:                       # noqa: BLE001
        return "（失败 %s: %s）" % (type(e).__name__, str(e)[:80])


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                            # noqa: BLE001
        pass

    print("=" * 62)
    print("### ① launchctl list | grep fg-sync")
    out = _sh("launchctl list | grep -i fg-sync || echo '（未注册）'")
    for ln in out.strip().splitlines()[:6]:
        print("   " + ln[:110])
    print("   ⇒ 第 1 列 = PID（`-` 表示**没在跑**），第 2 列 = 上次退出码")

    print("\n### ② launchctl print")
    uid = os.getuid()
    out = _sh("launchctl print gui/%d/%s 2>&1 | head -30" % (uid, LABEL))
    keys = ("state =", "pid =", "program =", "path =", "last exit",
            "runs =", "environment")
    hit = [ln.strip() for ln in out.splitlines()
           if any(k in ln for k in keys)]
    if hit:
        for ln in hit[:8]:
            print("   " + ln[:110])
    else:
        print("   （无关键字段 ⇒ 可能未加载）")
        print("   " + (out.strip().splitlines() or ["（空）"])[0][:110])

    print("\n### ③ ps aux | grep watcher")
    out = _sh("ps aux | grep -v grep | grep '%s' || echo '（无进程）'" % PAT)
    lines = [x for x in out.strip().splitlines() if x.strip()]
    pids = []
    for ln in lines[:4]:
        print("   " + ln[:150])
        m = re.match(r"\S+\s+(\d+)\s+(\d+)", ln)
        if m:
            pids.append((int(m.group(1)), int(m.group(2))))
    if not pids:
        print("   ⇒ **没有 watcher 进程在跑** ⇒ 任务由别处触发（或按需启动）")

    # ---------- ④⑤ 父进程 + 真实 PATH ----------
    for pid, ppid in pids[:2]:
        print("\n### ④ pid=%d 的父进程链" % pid)
        cur = ppid
        for depth in range(4):
            o = _sh("ps -o pid=,comm= -p %d" % cur)
            s = (o or "").strip()
            if not s:
                break
            print("   %s%s" % ("  " * depth, s[:100]))
            nxt = _sh("ps -o ppid= -p %d" % cur).strip()
            if not nxt or not nxt.isdigit() or int(nxt) in (0, 1, cur):
                break
            cur = int(nxt)

        print("\n### ⑤ pid=%d 的**真实 PATH**" % pid)
        o = _sh("ps eww -p %d 2>/dev/null | tr ' ' '\\n' | grep -E '^PATH=' "
                "| head -n 1" % pid)
        path = (o or "").strip()
        if path:
            print("   %s" % path[:200])
            has = "/usr/local/bin" in path
            print("   ⇒ 含 `/usr/local/bin`：**%s** %s"
                  % (has, "✅ 能找到 gh" if has else "❌ **找不到 gh** ✗"))
        else:
            print("   ⚠️ 读不到（`ps eww` 权限不足或进程已退出）")

    print("\n### ⑥ LaunchAgents plist")
    d = Path(os.path.expanduser("~/Library/LaunchAgents"))
    if d.is_dir():
        hits = sorted(d.glob("*fg-sync*"))
        if hits:
            for p in hits:
                import datetime
                mt = datetime.datetime.fromtimestamp(p.stat().st_mtime)
                print("   %s  mtime=%s" % (p.name, mt.strftime("%Y-%m-%d %H:%M")))
        else:
            print("   ⚠️ **没有 fg-sync 相关 plist** ⇒ 不是 launchd 管理的")
    else:
        print("   ⚠️ `~/Library/LaunchAgents` 不存在")

    print("\n" + "=" * 62)
    print("判定表：")
    print("  ① PID 是数字 + ⑤ PATH 含 /usr/local/bin")
    print("     ⇒ **launchd 拉起且 PATH 够宽** ⇒ 只需修 `run_script` 的 PATH ✓")
    print("  ① PID 是 `-` 或 ③ 无进程 + ⑥ 有 plist")
    print("     ⇒ plist 注册但**没在跑** ⇒ 任务由别处触发 ⇒ 查是谁 ✓")
    print("  ⑥ 无 plist + ③ 有进程")
    print("     ⇒ **终端/bsk 拉起** ⇒ 继承 shell PATH ⇒ 只需修 `run_script` ✓")
    print("  ⑤ PATH 不含 /usr/local/bin 且 ① PID 是数字")
    print("     ⇒ **watcher 的 push 也失败** ⇒ 「未推送 0」是 ref 陈旧 ✗")
    print("     ⇒ **必须查 gitee 上是否真有 Mac 的最新提交** ✗")
    return 0


if __name__ == "__main__":
    sys.exit(main())
