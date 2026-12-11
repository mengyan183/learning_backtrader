#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查「快照缺行」的**完整范围** + Mac 上 ClashX 状态（2026-12-11）。

【为什么要查】
  `merge_trades` 报：`反推有、合并无 1 笔：2026-12-09|BTC|buy` ✗
  根因：`positions.csv` 的 BTC 行**不连续** ⇒ `derive_trades` 反推出假交易 ✗
  但要**准确补**，必须先知道：
    ① 哪几天**有** BTC 行、哪几天**没有**
    ② 12-03 有没有（决定 12-04 的差集方向）
  ⚠️ 我上一条只是**推断**「12-04 应该有假 sell」，但 `merge_trades` 只报了
     12-09 的 buy ⇒ 说明 12-04 的差集可能是 0 ⇒ **12-03 可能也没有 BTC 行** ✗
     这个必须查实，否则补错位置 ✗

【另外查】
  ③ Mac 上 **ClashX 是否在跑**（`fetch_fred` 的 `PROXY=127.0.0.1:7890` 依赖它）
  ④ `127.0.0.1:7890` 是否监听
  ⑤ `fetch_fred` 在日志里的报错原文

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import socket
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

import pandas as pd                                       # noqa: E402

DATA = REPO / "Data"
#: 要查的日期（12-03 是 12-04 的前一天，必须查）
DATES = ("2026-12-03", "2026-12-04", "2026-12-07",
         "2026-12-08", "2026-12-09", "2026-12-10")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    # ---------- ① 逐日 crypto 行 ----------
    print("=" * 60)
    print("### ① `positions.csv` 逐日的 crypto 行")
    p = DATA / "positions.csv"
    if not p.is_file():
        print("  ❌ 不存在")
        return 1
    d = pd.read_csv(p)
    d["date"] = d["date"].astype(str).str[:10]
    print("  总 %d 行 | 日期 %s → %s | 唯一日 %d"
          % (len(d), d["date"].min(), d["date"].max(), d["date"].nunique()))
    print("\n  %-12s %-6s %s" % ("日期", "行数", "crypto 行的 symbol"))
    _gap = []
    for dt in DATES:
        cur = d[d["date"] == dt]
        cps = cur[cur["account"] == "crypto"]
        syms = list(cps["symbol"]) if len(cps) else []
        mark = ""
        if not syms:
            mark = "  ← **无 crypto 行** ✗"
            _gap.append(dt)
        elif any(str(x).upper() == "UNATTR" for x in syms):
            mark = "  ← **只有 UNATTR** ✗"
            _gap.append(dt)
        print("  %-12s %-6d %s%s"
              % (dt, len(cur), ", ".join(str(x) for x in syms) or "（空）", mark))
    print("\n  ⇒ 缺行/仅占位的日期：**%s**" % (", ".join(_gap) or "无"))

    # ---------- ② 全表 BTC 行分布 ----------
    print("\n### ② 全表 BTC 行分布（找连续段）")
    _btc_days = sorted(set(
        d[d["symbol"].astype(str).str.upper().str.startswith("BTC")]["date"]))
    print("  有 BTC 行的日期（%d 天）：%s"
          % (len(_btc_days), ", ".join(_btc_days[-12:])))
    _all_days = sorted(set(d["date"]))
    print("  全部快照日期（%d 天）：%s"
          % (len(_all_days), ", ".join(_all_days[-12:])))
    _missing = [x for x in _all_days if x >= "2026-11-25" and x not in _btc_days]
    print("  ⇒ **11-25 之后缺 BTC 行的日期**：%s"
          % (", ".join(_missing) or "无 ✓"))

    # ---------- ③ ClashX ----------
    print("\n### ③ Mac 上 ClashX 是否在跑")
    try:
        r = subprocess.run(["ps", "aux"], capture_output=True, text=True,
                           timeout=30)
        hits = [ln for ln in (r.stdout or "").splitlines()
                if ("lash" in ln or "mihomo" in ln or "ClashX" in ln)
                and "grep" not in ln]
        if hits:
            print("  ✅ 找到 %d 个进程：" % len(hits))
            for ln in hits[:4]:
                print("     %s" % ln[:150])
        else:
            print("  ❌ **没找到 ClashX / mihomo 进程** ✗")
    except Exception as e:                                # noqa: BLE001
        print("  ⚠️ ps 失败：%s" % str(e)[:100])

    # ---------- ④ 7890 监听 ----------
    print("\n### ④ `127.0.0.1:7890` 是否监听")
    for port in (7890, 7891, 9090):
        s = socket.socket()
        s.settimeout(2)
        try:
            s.connect(("127.0.0.1", port))
            print("  端口 %-6d **通** ✓" % port)
        except Exception as e:                            # noqa: BLE001
            print("  端口 %-6d 不通（%s）" % (port, type(e).__name__))
        finally:
            s.close()

    # ---------- ⑤ fetch_fred 日志 ----------
    print("\n### ⑤ `/tmp/fg_daily.log` 里 FRED 相关行")
    log = Path("/tmp/fg_daily.log")
    if log.is_file():
        txt = log.read_text(encoding="utf-8", errors="replace")
        hits = [x for x in txt.splitlines()
                if "fred" in x.lower() or "FRED" in x]
        print("  共 **%d** 行" % len(hits))
        for x in hits[-8:]:
            print("     %s" % x[:170])
        if not hits:
            print("     （无 FRED 相关行）")
    else:
        print("  （无日志）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
