#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 Mac 上 `sync_positions.py` 的 `eqUsd` 修复**是否真的生效**（2026-12-08）。

【为什么查】
  12-07 入库了 `fix_1207ae`（`eq` → `eqUsd` 门槛 + `accAvgPx` 成本）✓
  但 **12-07 的快照仍然没有 BTC 行** ✗：
    账户明细: crypto 净值2060（无负债）；**币0** / 现金634
              ｜⚠️ **未归因1426**（持仓缺行）
  ⇒ 1426 ≈ `0.029976 × 47570` ⇒ BTC **确实还在**，只是没进 `positions.csv` ✗
  ⇒ 按新代码逻辑，BTC 必然通过门槛（`eqUsd=1428 > 1`）⇒ **不该缺** ✗

【三种可能】
  ① Mac 上 `sync_positions.py` **还是旧版**（用 `eq` 而非 `eqUsd`）
  ② 12-07 快照是**修复前**生成的（时间顺序问题）
  ③ 新代码有 bug（比如 `_details` 在 `poss=None` 路径下为空）

【怎么查】
  · 读**部署在 Mac 上**的 `sync_positions.py` 源码，grep `eqUsd` / `accAvgPx`
  · 查 `positions.csv` 的 12-07 行（有没有 crypto）
  · 查 `accounts.csv` 的 12-07 行（`cash` 是 634 还是 1264）
  · **真跑** `sync_okx()`（不写文件）看输出有没有 BTC 行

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


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    # ---------- ① 部署的源码里有没有 eqUsd ----------
    print("=" * 60)
    print("### ① Mac 上 `sync_positions.py` 的源码检查")
    if not SP.is_file():
        print("  ❌ 文件不存在：%s" % SP)
        return 1
    src = SP.read_text(encoding="utf-8", errors="replace")
    print("  路径 %s" % SP)
    print("  大小 %d 字节 | 修改时间 %s"
          % (len(src.encode("utf-8")),
             __import__("datetime").datetime.fromtimestamp(
                 SP.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")))
    for key in ("eqUsd", "accAvgPx", 'get("eq")'):
        print("  %-14s 出现 **%d** 次" % (key, src.count(key)))
    _has_usd = src.count("eqUsd") > 0
    print("  ⇒ **是否已含 `eqUsd` 修复：%s** %s"
          % ("**是** ✓" if _has_usd else "**否** ✗",
             "" if _has_usd else "（Mac 上还是旧版 ✗ ⇒ 这就是 BTC 不显示的原因）"))

    # ---------- ② positions.csv 的 12-07 ----------
    print("\n### ② `positions.csv` 的 2026-12-07")
    p = DATA / "positions.csv"
    if not p.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(p)
        d["date"] = d["date"].astype(str).str[:10]
        print("  日期范围 %s → %s" % (d["date"].min(), d["date"].max()))
        cur = d[d["date"] == "2026-12-07"]
        print("  **2026-12-07 共 %d 行**：" % len(cur))
        for _, r in cur.iterrows():
            print("     %-8s %-30s qty=%-10g mv=%s"
                  % (r["account"], str(r["name"])[:30], float(r["qty"]),
                     r.get("market_value")))
        _btc = any("BTC" in str(x).upper() for x in cur["symbol"])
        print("  ⇒ 有没有 BTC 行：**%s**" % ("有 ✓" if _btc else "没有 ✗"))

    # ---------- ③ accounts.csv 的 12-07 ----------
    print("\n### ③ `accounts.csv` 的 2026-12-07")
    a = DATA / "accounts.csv"
    if not a.is_file():
        print("  ❌ 不存在")
    else:
        d = pd.read_csv(a)
        d["date"] = d["date"].astype(str).str[:10]
        for _, r in d[d["date"] == "2026-12-07"].iterrows():
            print("     %-8s 净值=%-10s cash=%-10s mv=%s"
                  % (r["account"], r["net_value"], r.get("cash"),
                     r.get("securities_mv")))

    # ---------- ③b CSV 的 mtime（判断快照何时生成）----------
    print("\n### ③b 快照文件的**生成时间**")
    for _f in ("positions.csv", "accounts.csv"):
        _p = DATA / _f
        if _p.is_file():
            print("  %-16s mtime **%s**"
                  % (_f, __import__("datetime").datetime.fromtimestamp(
                      _p.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")))
        else:
            print("  %-16s ❌ 不存在" % _f)

    # ---------- ③c `fg_sync_ingest.py` 是否最新 ----------
    print("\n### ③c `fg_sync_ingest.py`（Mac 上的同步编排脚本）")
    _gi = REPO / "scripts" / "fg_sync_ingest.py"
    if not _gi.is_file():
        print("  ❌ 不存在")
    else:
        import hashlib
        _raw = _gi.read_bytes()
        print("  mtime **%s** | %d 字节 | md5 `%s`"
              % (__import__("datetime").datetime.fromtimestamp(
                  _gi.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                 len(_raw), hashlib.md5(_raw).hexdigest()[:12]))
        _s = _raw.decode("utf-8", "replace")
        for _k in ("ALLOWED_DIRS", "_wide_env", "PROTECTED", "quick"):
            print("     %-16s %d 次" % (_k, _s.count(_k)))
        # 白名单里是否含 scripts（决定 sync_positions 能否落地）
        import re as _re
        _m = _re.search(r"ALLOWED_DIRS\s*=\s*\{([^}]*)\}", _s)
        if _m:
            _dirs = [x.strip().strip('"\'') for x in _m.group(1).split(",")
                     if x.strip()]
            print("     ALLOWED_DIRS = %s" % ", ".join(_dirs))
            print("     ⇒ `scripts/` 是否放行：**%s**"
                  % ("是 ✓" if "scripts" in _dirs else "否 ✗"))

    # ---------- ③d `/tmp/fg_daily.log` 的 `[okx]` 行 ----------
    print("\n### ③d `/tmp/fg_daily.log` 里的 `[okx]` 行")
    _log = Path("/tmp/fg_daily.log")
    if not _log.is_file():
        print("  ❌ 日志不存在")
    else:
        try:
            _txt = _log.read_text(encoding="utf-8", errors="replace")
        except Exception as e:                            # noqa: BLE001
            print("  ❌ 读取失败：%s" % str(e)[:80])
            _txt = ""
        _lines = [x for x in _txt.splitlines() if "[okx]" in x]
        print("  日志 %d 行 | 含 `[okx]` **%d** 行" % (len(_txt.splitlines()),
                                                      len(_lines)))
        for x in _lines[-12:]:
            print("     %s" % x[:150])
        if not _lines:
            print("     ⇒ **没有任何 `[okx]` 输出** ✗ "
                  "⇒ 可能 `sync_positions` 没跑，或输出被重定向到别处")

    # ---------- ④ 真跑 sync_okx（不写文件）----------
    print("\n### ④ 真跑 `sync_okx()`（**不写文件**）")
    try:
        spec = u.spec_from_file_location("sp", str(SP))
        sp = u.module_from_spec(spec)
        spec.loader.exec_module(sp)
        acc = pd.DataFrame(columns=sp.ACCOUNTS_HEADER)
        pos = pd.DataFrame(columns=sp.POSITIONS_HEADER)
        acc2, pos2 = sp.sync_okx(acc, pos, "2026-12-07")
        print("  accounts 行 **%d**：" % len(acc2))
        for _, r in acc2.iterrows():
            print("     %s | 净值 %s | cash=%s"
                  % (r["account"], r["net_value"], r.get("cash")))
        print("  positions 行 **%d**：" % len(pos2))
        for _, r in pos2.iterrows():
            print("     %-8s %-30s qty=%-10g px=%-10g cost=%-10g mv=%s"
                  % (r["account"], str(r["name"])[:30], float(r["qty"]),
                     float(r["price"]), float(r["cost"]),
                     r.get("market_value")))
        _ok = any("BTC" in str(x).upper() for x in pos2["symbol"])
        print("\n" + "=" * 60)
        if _ok:
            print("✅ **当前代码能产出 BTC 行** ⇒ 12-07 缺行是**历史时点问题**（② 或 ③）")
        else:
            print("❌ **当前代码仍产不出 BTC 行** ⇒ 修复**没生效**，需按 ① 查")
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:200]))
        import traceback
        traceback.print_exc()
    return 0


if __name__ == "__main__":
    sys.exit(main())
