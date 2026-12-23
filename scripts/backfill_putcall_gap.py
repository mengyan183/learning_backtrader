#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""回填 putcall 空洞：**2019-10-07 → 2023-12-29**（1066 个交易日）✓

【背景】
  `putcall.csv` 2006-11-01 → 2019-10-04，然后**空到 2024-01-02**（1066 天）✗
  ⇒ `PutCallFactor.raw()` 的 `s.ffill()` 把空洞填成常量 1.05
  ⇒ 756 日滚动分位在空洞期退化成「极度恐惧」（score 0~21）
  ⇒ 2024-2026 的窗口里仍残留常量值 ⇒ score 被抬高（最多 +60 分）

【数据源】
  CBOE `daily_options` JSON：
    https://cdn.cboe.com/data/us/options/market_statistics/daily/{date}_daily_options
  2026-12-23 探针实测：2019-10-07 / 2020-01-02 / 2021-06-01 / 2022-06-01 /
  2023-12-29 都能拿到 ✓

【⚠️ 节流（不要被 CBOE 限流/封）】
  · 每请求后 `time.sleep(--sleep)`（默认 **0.5s**）
  · 单次运行预算 `--max-seconds`（默认 **1200s**）⇒ 到点保存并退出 ✓
  · 单次最多 `--limit` 天（默认 0 = 不限）
  · 失败重试：退避 2s / 4s / 8s / 16s（连续失败 ≥ `--max-fail` 就中止）
  · 可续跑：`--out` 里已有的日期跳过 ✓

【输出】
  `Data/raw/putcall_daily_gap.csv`（**新文件**）
  ⇒ `build_putcall.py` 的 `glob(putcall_daily*.csv)` 会读到它 ✓
  ⇒ `fetch_putcall.py` 读的是 `latest` ⇒ **不受影响** ✓

【用法】
  .venv/bin/python scripts/backfill_putcall_gap.py
  .venv/bin/python scripts/backfill_putcall_gap.py --limit 300 --max-seconds 900
  .venv/bin/python scripts/backfill_putcall_gap.py --build   # 顺带 build_putcall + build_sentiment
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fetch_putcall as fp  # noqa: E402

# 直连（ProxyHandler({}) 显式不走代理，与 fetch_putcall 一致 ✓）
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _fetch_one(d, timeout=20):
    """→ ("row", dict) | ("empty", None) | ("err", exc)

    ⚠️ 不走 `fetch_putcall.fetch()` —— 它会对 **404 也重试 3 次**
      （2s+4s sleep）✗ ⇒ 39 个假期 × 10s = 400s 浪费 ✗
    ⇒ 自己发请求：**403/404 直接判「非交易日」** ✓
    """
    url = fp.BASE.format(d=d.isoformat())
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            text = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            return "empty", None          # 非交易日（CBOE 无该日文件）✓
        return "err", e
    except Exception as e:                # noqa: BLE001
        return "err", e
    try:
        body = json.loads(text)
    except Exception as e:                # noqa: BLE001
        return "err", e
    if not isinstance(body, dict) or "ratios" not in body:
        return "empty", None
    row = fp.parse_row(d, body)
    if row is None:
        return "empty", None
    return "row", row


def _save(out, new_rows):
    import pandas as pd

    old = pd.read_csv(out) if out.exists() else None
    df = pd.DataFrame(new_rows)
    if old is not None and len(old):
        df = pd.concat([old, df], ignore_index=True)
    df = df.drop_duplicates(subset=["date"], keep="last").sort_values("date")
    df.to_csv(out, index=False)
    return len(df)


def main() -> int:
    ap = argparse.ArgumentParser(description="回填 putcall 空洞（CBOE daily_options）")
    ap.add_argument("--start", default="2019-10-07")
    ap.add_argument("--end", default="2023-12-29")
    ap.add_argument("--out", default=str(fp.RAW / "putcall_daily_gap.csv"))
    ap.add_argument("--sleep", type=float, default=0.5, help="每请求后等待秒数")
    ap.add_argument("--max-seconds", type=float, default=1200,
                    help="单次运行时间预算（秒），到点保存并退出")
    ap.add_argument("--limit", type=int, default=0, help="单次最多补多少天（0=不限）")
    ap.add_argument("--max-fail", type=int, default=8, help="连续失败多少次中止")
    ap.add_argument("--build", action="store_true",
                    help="补完后跑 build_putcall.py + build_sentiment()")
    args = ap.parse_args()

    import pandas as pd

    out = Path(args.out)
    existing = set()
    if out.exists():
        existing = set(pd.read_csv(out)["date"].astype(str))

    todo = []
    d = date.fromisoformat(args.start)
    _end = date.fromisoformat(args.end)
    while d <= _end:
        if d.weekday() < 5 and d.isoformat() not in existing:
            todo.append(d)
        d += timedelta(days=1)
    print("回填 %s → %s：待补 **%d** 个工作日（已存在 %d）"
          % (args.start, args.end, len(todo), len(existing)))

    t0 = time.time()
    new_rows = []
    n_row = n_empty = n_err = 0
    consec_fail = 0
    stopped = None
    for i, d in enumerate(todo):
        if args.limit and i >= args.limit:
            stopped = "limit=%d" % args.limit
            break
        if time.time() - t0 >= args.max_seconds:
            stopped = "max-seconds=%.0f" % args.max_seconds
            break
        kind, payload = _fetch_one(d)
        if kind == "err":
            n_err += 1
            consec_fail += 1
            print("  ⚠️ %s 请求失败（%s）连续 %d 次"
                  % (d, type(payload).__name__, consec_fail))
            if consec_fail >= args.max_fail:
                stopped = "连续失败 %d 次" % consec_fail
                break
            time.sleep(min(30, 2 ** min(consec_fail + 1, 4)))   # 4/8/16/16s
            continue
        consec_fail = 0
        if kind == "row":
            new_rows.append(payload)
            n_row += 1
        else:
            n_empty += 1
        time.sleep(args.sleep)
        if n_row and n_row % 50 == 0:
            _save(out, new_rows)
            new_rows = []
            print("  … 已落盘 %d 行（到 %s）" % (n_row, d))

    if new_rows:
        _save(out, new_rows)
    n_total = len(pd.read_csv(out)) if out.exists() else 0
    print("完成：新增 **%d** 行，空响应 %d，错误 %d%s；%s 现含 **%d** 行"
          % (n_row, n_empty, n_err,
             ("（中止原因：%s）" % stopped) if stopped else "",
             out.name, n_total))
    if stopped:
        print("⚠️ 未跑完 ⇒ 再跑一次会**自动续**（已存在的日期跳过）✓")

    if args.build:
        import subprocess
        subprocess.run([sys.executable, "scripts/build_putcall.py"],
                       cwd=str(REPO), check=False)
        from fetch_sentiment import build_sentiment
        build_sentiment()
        print("已重建 putcall.csv 并并入 sentiment.csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
