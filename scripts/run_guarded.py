#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_guarded：给每日链的**每一步**套一个硬超时（2026-10-29）。

【为什么】每日链是 `com.xingguo.fg-daily.plist` 里**一整条 `;` 串行**的 shell
字符串（约 20 条命令）✗ —— 任何一步卡住，**后面全部不执行** ✗。
2026-10-28 实测：富途 SDK 无界重连，把 05:30 起的链卡到 08:27 再无声息 ✗
⇒ 排在后面的 `invest_research.py`（投研简报）根本没轮到 ✗，用户两天没收到 ✗。

逐脚本加 `signal.alarm` 要改 10+ 个文件 ✗ ⇒ 这里做**一个通用包装器** ✓，
plist 里把每条命令套一层即可 ✓。

用法：
    .venv/bin/python scripts/run_guarded.py 600 .venv/bin/python scripts/foo.py --bar
    .venv/bin/python scripts/run_guarded.py 600 .venv/bin/python -c "print(1)"

退出码：**原样透传子进程退出码** ✓；超时 ⇒ `124`（与 coreutils `timeout` 一致）✓。
`start_new_session` + 杀**整个进程组** ✓ —— 子进程再派生的孙进程也一起收掉 ✗
（富途 SDK 的重连线程就是这样躲过 `proc.kill()` 的 ✗）。
"""
import json
import os
import signal
import subprocess
import sys
import time

#: 🔴 失败台账 ✓（2026-11-03 用户要求「每日链每步失败即告警」）
#: 为什么写文件而不是当场发飞书 ✗：
#:   ① 链是 `;` 串行 ✗ 某步失败时**后面还有 10 步** ✗ 当场发会刷屏 ✗
#:   ② `run_guarded` 不该耦合飞书 SDK ✗
#: ⇒ 写台账 ✓ 链末由 `report_daily_failures.py` **汇总发一条** ✓
FAIL_LOG = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "Data", "daily_failures.jsonl")


def _label(cmd):
    """给命令起一个**可辨识**的短名 ✓（2026-11-03 修）。

    🔴 原实现用 `os.path.basename(cmd[0])` ✗ —— 而每日链的命令是
       `.venv/bin/python scripts/foo.py ...` 或 `.venv/bin/python -c "..."` ✗
       ⇒ basename 永远是 **`python`** ✗
       ⇒ 日志里全是 `[guard] python rc=2` ✗ **看不出是哪一步** ✗
       （2026-11-03 实测：21 个 `[guard]` 全是 `python` ✗ 完全无法定位 ✗）

    ⇒ 取**第一个 `.py` 参数** ✓；`-c` 则取代码前 40 字 ✓
    """
    for a in cmd[1:]:
        if a.endswith(".py"):
            return os.path.basename(a)
    if "-c" in cmd:
        i = cmd.index("-c")
        if i + 1 < len(cmd):
            return "-c " + cmd[i + 1][:40].replace("\n", " ")
    return os.path.basename(cmd[0]) if cmd else "?"


def _record_failure(rc, cmd, seconds, timeout=False):
    """把一次失败追加进台账 ✓ —— 写不进去也**不能让链挂** ✗。"""
    try:
        os.makedirs(os.path.dirname(FAIL_LOG), exist_ok=True)
        # 🔴 2026-11-03 用户裁定：**超时要记完整命令** ✓
        #    原因：日志里只有 `[guard] python` ✗ 定位不了 ✗
        #    而 `_label` 也只是短名 ✗ 台账必须留**可复现的完整命令** ✓
        #    ⚠️ 上限 800 字符 ✗ —— 太长会撑爆 result 文件 ✗
        full = " ".join(cmd)
        rec = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "label": _label(cmd),           # 短名（便于一眼看 ✓）
            "cmd": full[:800],              # **完整命令** ✓
            "cmd_truncated": len(full) > 800,
            "rc": rc,
            "seconds": round(seconds, 1),
            "timeout": bool(timeout),
        }
        with open(FAIL_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as exc:                # noqa: BLE001
        print("[guard] 失败台账写不进去：%s" % exc, file=sys.stderr)


def _kill_tree(proc):
    """杀整个进程组；Windows 无 `killpg` ⇒ 退回单进程 `kill` ✓。"""
    if hasattr(os, "killpg"):
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            return
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        proc.kill()
    except OSError:
        pass


def run(limit, cmd, record=True):
    """跑 `cmd`，最多 `limit` 秒。返回退出码（超时 124）。

    `record=False` ⇒ **不记台账** ✓（2026-11-30：给 `--retry` 用 ——
    中间那次失败不该进 `daily_failures.jsonl`，否则告警会翻倍 ✗）
    """
    t0 = time.time()
    try:
        proc = subprocess.Popen(cmd, start_new_session=True)
    except OSError as exc:
        print("[guard] 启动失败：%s" % exc, file=sys.stderr)
        return 127
    try:
        rc = proc.wait(timeout=limit)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        print("[guard] ⏱ %s 超过 %g 秒 ⇒ 已强杀（rc=124）"
              % (_label(cmd), limit), file=sys.stderr)
        if record:
            _record_failure(124, cmd, time.time() - t0, timeout=True)
        return 124
    secs = time.time() - t0
    print("[guard] %s rc=%d %.1fs" % (_label(cmd), rc, secs))
    # 🔴 2026-11-03：**非 0 退出就记台账** ✓ —— 原来只打印一行 ✗
    #    而 `prices.csv` 断流 22 天正是「每天 rc≠0 但没人看」✗
    if rc != 0:
        if record:
            print("[guard] ⚠️ %s **失败** rc=%d（已记入 daily_failures.jsonl）"
                  % (_label(cmd), rc), file=sys.stderr)
            _record_failure(rc, cmd, secs)
        else:
            print("[guard] ⚠️ %s 失败 rc=%d（**将重试**，暂不记台账）"
                  % (_label(cmd), rc), file=sys.stderr)
    return rc


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    # 🔴 2026-11-30：**`--retry N`** ✓ —— 偶发失败重试，只在最终失败时记台账
    #   动机：`evolve_review.py` 11-29 那次 rc=1（180s，600s 超时内 ⇒ 脚本自己退）
    #     而 11-30 同样命令 rc=0（57.3s）⇒ **偶发**（走本地 hermes LLM）✗
    #   ⇒ 对这类「偶发」步骤给一次重试，避免每天一条假告警 ✓
    #   ⚠️ 只给**幂等**的步骤用 ✗ —— 有副作用的（抓取写盘）重试可能重复写 ✗
    _retry = 0
    if len(argv) > 3 and argv[1] == "--retry":
        try:
            _retry = max(int(argv[2]), 0)
        except ValueError:
            print("[guard] --retry 必须是整数：%r" % argv[2], file=sys.stderr)
            return 2
        argv = [argv[0]] + argv[3:]
    if len(argv) < 3:
        print("用法: run_guarded.py [--retry N] <秒> <命令> [参数...]",
              file=sys.stderr)
        return 2
    try:
        limit = float(argv[1])
    except ValueError:
        print("[guard] 超时必须是数字：%r" % argv[1], file=sys.stderr)
        return 2
    if limit <= 0:
        print("[guard] 超时必须 > 0：%r" % argv[1], file=sys.stderr)
        return 2
    rc = 1
    for _i in range(_retry + 1):
        rc = run(limit, argv[2:], record=(_i == _retry))
        if rc == 0:
            if _i:
                print("[guard] ✅ 第 %d 次重试成功 ✓" % _i)
            return 0
        if _i < _retry:
            print("[guard] 第 %d 次失败 ⇒ 10 秒后重试（还剩 %d 次）"
                  % (_i + 1, _retry - _i), file=sys.stderr)
            time.sleep(10)
    return rc


if __name__ == "__main__":
    sys.exit(main())
