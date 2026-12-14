#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""以 `FG_SYNC_MODE=live` 跑 `sync_positions.py --only-crypto --allow-overwrite`（2026-12-14）。

【为什么需要这个包装】
  `dispatch_task.py` 的 `run_script` **不支持传环境变量** ✗
  而 `sync_positions.py` 在 `FG_SYNC_MODE != "live"` 时**直接退出**：

    [sync] FG_SYNC_MODE=static：不调用任何外部 API（公司电脑模式）。
    [sync] 现有快照保持原样：accounts 108 行 / positions 260 行。

  ⇒ 所以 `t-20261214-113755`（直接跑 `sync_positions.py`）**什么都没做** ✗
    ⇒ 而它 `rc=0`（静默成功）⇒ **看不出失败** ✗

  ⇒ 本包装：`os.environ["FG_SYNC_MODE"] = "live"` 后用
    `runpy` 跑 `sync_positions.main()` ✓

【为什么是 `--only-crypto --allow-overwrite`】
  · 补 `accounts.csv` 的 crypto **12-13 净值**（2032.75 → ≈2071）✗
  · 写 `positions.csv` 的 12-13 `price`（真实 `eqUsd/qty` ≈ 47522.40）✗
  ⚠️ 不加 `--only-crypto` ⇒ 会**同时重写股票 12-11** ✗
    ⇒ 拿的是**现在的**富途持仓 ⇒ 若 12-11 收盘后有交易
      ⇒ 12-11 历史被改成 12-14 的持仓 ✗
      ⇒ `derive_trades` 靠相邻日差集反推 ⇒ **凭空多出假交易** ✗
  ⇒ `--only-crypto` 让 `_skip_stock` **强制为 True** ✓ 股票一行不动 ✓

【安全】
  · 只写 crypto 行 ✓
  · `sync_positions` 自身有备份机制 ✓
  · 打印 `FG_SYNC_MODE` 确认是 live ✓
"""
from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TARGET = REPO / "scripts" / "sync_positions.py"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    # 关键：必须在**导入/运行 sync_positions 之前**设好 ✓
    # （`main()` 里读 `os.environ.get("FG_SYNC_MODE")`）
    os.environ["FG_SYNC_MODE"] = "live"
    print("[run_sync_crypto] FG_SYNC_MODE = **live** ✓")
    print("[run_sync_crypto] 目标 = %s" % TARGET)
    if not TARGET.is_file():
        print("❌ 目标不存在：%s" % TARGET)
        return 1

    # 构造 argv：只跑 crypto + 允许覆盖 ✓
    _argv = ["sync_positions.py", "--only-crypto", "--allow-overwrite"]
    print("[run_sync_crypto] argv = %s" % _argv[1:])

    _old_argv = sys.argv
    sys.argv = _argv
    try:
        runpy.run_path(str(TARGET), run_name="__main__")
    except SystemExit as e:
        _code = e.code if isinstance(e.code, int) else 0
        print("[run_sync_crypto] sync_positions 退出码 = %s" % _code)
        return _code
    finally:
        sys.argv = _old_argv
    print("[run_sync_crypto] ✅ 完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
