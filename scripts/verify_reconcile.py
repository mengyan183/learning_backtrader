#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跑 `derive_trades --write` + `merge_trades --audit`，验证告警是否消失。

【为什么需要这个包装】
  `merge_trades --audit` **只读** `Data/trade_log_derived.csv` ✗
  它**不重新生成**那个文件 ✗（每日链里由前一步 `derive_trades --write` 生成）
  ⇒ 补完 `positions.csv` 后，必须先重跑 `derive_trades` ✗
    否则 `merge_trades` 看到的还是**旧的**反推结果 ✗
  （2026-12-11 实测：补完快照只跑 `merge_trades --audit`
    ⇒ 仍报 `2026-12-09|BTC|buy` ✗ 就是这个原因）

【做什么】
  ① 跑 `derive_trades.py --write`（重生成 `trade_log_derived.csv`）
  ② 跑 `merge_trades.py --audit`（对账）
  ③ 报告两者的 rc + 关键输出

⚠️ 会写 `Data/trade_log_derived.csv`（派生文件，可重生成 ✓）
⚠️ 不改 `trade_log.csv` / `positions.csv` ✓
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _run(py, script, *args, timeout=300):
    print("\n### 跑 `%s %s`" % (script, " ".join(args)))
    try:
        r = subprocess.run([py, "scripts/%s" % script, *args], cwd=str(REPO),
                           capture_output=True, text=True, timeout=timeout)
        out = (r.stdout or "") + (r.stderr or "")
        print("  rc=%s" % r.returncode)
        for ln in out.splitlines()[-40:]:
            print("     %s" % ln[:170])
        if not out.strip():
            print("     （无输出）")
        return r.returncode, out
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))
        return -1, ""


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    py = str(REPO / ".venv" / "bin" / "python")
    py = py if os.path.isfile(py) else sys.executable

    print("=" * 60)
    print("### ① 重生成反推（`derive_trades --write`）")
    rc1, _ = _run(py, "derive_trades.py", "--write")

    print("\n" + "=" * 60)
    print("### ② 对账（`merge_trades --audit`）")
    rc2, out2 = _run(py, "merge_trades.py", "--audit")

    print("\n" + "=" * 60)
    print("### ③ 结论")
    print("  derive rc=%s | merge rc=%s" % (rc1, rc2))
    _miss = [ln for ln in out2.splitlines()
             if "反推有、合并无" in ln or "待查" in ln or "|BTC|" in ln]
    if _miss:
        print("  ⇒ 对账相关行：")
        for ln in _miss[:8]:
            print("     %s" % ln.strip()[:160])
    if rc2 == 0:
        print("\n✅ **对账通过（rc=0）⇒ 告警应消失** ✓")
    else:
        print("\n❌ **对账仍失败（rc=%s）** ✗" % rc2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
