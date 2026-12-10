#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查「为什么 12-09 快照仍无 BTC 行」（2026-12-10）。

【现象】
  12-09 简报：
    `crypto 净值2139（无负债）；**币1505** / 现金634｜⚠️ **未归因1505**（持仓缺行）`
  ⇒ `币1505` = `_cmv(0) + unattr_mv(1505)` ⇒ **`positions.csv` 仍无 BTC 行** ✗
  ⇒ 但 `UNATTR` 兜底**生效了** ✓（`fix_1209ac` 的部分丢失补齐）
  ⇒ 而「持仓」段**已无 `UNATTR`** ✓（`fix_1209ab` 的分离生效）

【关键矛盾】
  12-09 是**新日期** ⇒ `_has_today=False` ⇒ 会写 ✓
  `fix_1209ae`（`eqUsd`）12-07 就入库 ⇒ 12-10 早上跑时应该已落地 ✓
  ⇒ 所以要么「代码没落地」要么「BTC 又被挡了」✗

【查什么】
  ① Mac 上 `sync_positions.py` 的**源码**：`eqUsd`/`accAvgPx` 出现次数 + mtime
  ② `positions.csv` 的 **12-09 行**（有哪些 crypto 行）
  ③ `accounts.csv` 的 **12-09 行**
  ④ `positions.csv` / `accounts.csv` 的 **mtime**
  ⑤ `/tmp/fg_daily.log` 里**最近**的 `[okx]` 行（关键：
     看有没有 `✅ 追加持仓 BTC` 或 `⚠️ BTC 缺 eqUsd`）
  ⑥ **真跑** `sync_okx()`（不写文件）看当前代码能否产出 BTC

⚠️ **只读** —— 不改任何文件 ✓
⚠️ 不打印密钥 ✓
"""
from __future__ import annotations

import importlib.util as u
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import pandas as pd                                       # noqa: E402

SP = REPO / "scripts" / "sync_positions.py"
DATA = REPO / "Data"
D = "2026-12-09"


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass
    import datetime

    # ---------- ① 源码 ----------
    print("=" * 60)
    print("### ① Mac 上 `sync_positions.py` 源码")
    if not SP.is_file():
        print("  ❌ 不存在")
        return 1
    src = SP.read_text(encoding="utf-8", errors="replace")
    print("  mtime **%s** | %d 字节"
          % (datetime.datetime.fromtimestamp(SP.stat().st_mtime)
             .strftime("%Y-%m-%d %H:%M:%S"), len(src.encode("utf-8"))))
    for k in ("eqUsd", "accAvgPx", "UNATTR", "部分币种未归因", "追加持仓"):
        print("  %-16s **%d** 次" % (k, src.count(k)))
    _ok = src.count("eqUsd") > 0
    print("  ⇒ `eqUsd` 修复是否在：**%s**" % ("是 ✓" if _ok else "**否** ✗"))

    # ---------- ②③ positions / accounts 的 12-09 ----------
    print("\n### ② `positions.csv` 的 %s" % D)
    p = DATA / "positions.csv"
    if not p.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(p)
        d["date"] = d["date"].astype(str).str[:10]
        print("  日期范围 %s → %s" % (d["date"].min(), d["date"].max()))
        cur = d[d["date"] == D]
        print("  **%s 共 %d 行**：" % (D, len(cur)))
        for _, r in cur.iterrows():
            print("     %-8s %-28s qty=%-10g mv=%s"
                  % (r["account"], str(r["name"])[:28], float(r["qty"]),
                     r.get("market_value")))
        _btc = any("BTC" in str(x).upper() for x in cur["symbol"])
        _una = any(str(x).upper() == "UNATTR" for x in cur["symbol"])
        print("  ⇒ BTC 行：**%s** ｜ UNATTR 行：**%s**"
              % ("有 ✓" if _btc else "**没有** ✗",
                 "有 ✓" if _una else "没有"))

    print("\n### ③ `accounts.csv` 的 %s" % D)
    a = DATA / "accounts.csv"
    if a.is_file():
        d = pd.read_csv(a)
        d["date"] = d["date"].astype(str).str[:10]
        for _, r in d[d["date"] == D].iterrows():
            print("     %-8s 净值=%-10s cash=%-10s mv=%s"
                  % (r["account"], r["net_value"], r.get("cash"),
                     r.get("securities_mv")))
    else:
        print("  ❌ 不存在")

    # ---------- ④ mtime ----------
    print("\n### ④ 快照文件 mtime")
    for f in ("positions.csv", "accounts.csv"):
        fp = DATA / f
        if fp.is_file():
            print("  %-16s **%s**"
                  % (f, datetime.datetime.fromtimestamp(fp.stat().st_mtime)
                     .strftime("%Y-%m-%d %H:%M:%S")))

    # ---------- ⑤ 日志 ----------
    print("\n### ⑤ `/tmp/fg_daily.log` 最近的 `[okx]` 行")
    log = Path("/tmp/fg_daily.log")
    if not log.is_file():
        print("  ❌ 不存在")
    else:
        txt = log.read_text(encoding="utf-8", errors="replace")
        lines = [x for x in txt.splitlines() if "[okx]" in x]
        print("  总行 %d | 含 `[okx]` **%d** 行" % (len(txt.splitlines()),
                                                   len(lines)))
        for x in lines[-8:]:
            print("     %s" % x[:170])
        # 关键判据
        _add = [x for x in lines if "追加持仓" in x]
        _miss = [x for x in lines if "缺 eqUsd" in x]
        _unattr = [x for x in lines if "UNATTR" in x or "持仓缺行" in x]
        print("\n  ⇒ 含「追加持仓」**%d** 行 ｜ 含「缺 eqUsd」**%d** 行 ｜ "
              "含「UNATTR/缺行」**%d** 行" % (len(_add), len(_miss), len(_unattr)))
        if _add:
            print("     **最后一条追加**：%s" % _add[-1][:150])
        if _miss:
            print("     **最后一条缺 eqUsd**：%s" % _miss[-1][:150])
        if not _add and not _miss:
            print("     ⚠️ **既没追加也没报缺 eqUsd** ⇒ 可能 `sync_okx` "
                  "根本没走到追加逻辑 ✗（比如 `_details` 为空）")

    # ---------- ⑥ 真跑 ----------
    print("\n### ⑥ 真跑 `sync_okx()`（**不写文件**）")
    try:
        spec = u.spec_from_file_location("sp", str(SP))
        sp = u.module_from_spec(spec)
        spec.loader.exec_module(sp)
        acc = pd.DataFrame(columns=sp.ACCOUNTS_HEADER)
        pos = pd.DataFrame(columns=sp.POSITIONS_HEADER)
        acc2, pos2 = sp.sync_okx(acc, pos, D)
        print("  accounts %d 行 | positions **%d** 行" % (len(acc2), len(pos2)))
        for _, r in pos2.iterrows():
            print("     %-8s %-28s qty=%-10g mv=%s"
                  % (r["account"], str(r["name"])[:28], float(r["qty"]),
                     r.get("market_value")))
        _btc = any("BTC" in str(x).upper() for x in pos2["symbol"])
        print("\n" + "=" * 60)
        if _btc:
            print("✅ **当前代码能产出 BTC 行** ⇒ 12-09 缺行是**当时代码旧** ✗")
        else:
            print("❌ **当前代码也产不出** ⇒ 修复**没生效**，按 ① 查源码 ✗")
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))
        import traceback
        traceback.print_exc()
    return 0


if __name__ == "__main__":
    sys.exit(main())
