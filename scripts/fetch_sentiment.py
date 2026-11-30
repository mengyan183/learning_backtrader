#!/usr/bin/env python3
"""情绪子信号数据接入（E1）：VIX 情绪代理 + 加密资金费率 + Put-Call 期权情绪（B-6 已解锁）

数据源（可用性已探明，2026-10）：
- CBOE VIX 历史 CSV（cdn.cboe.com，1990 起全历史，国内直连可用）→ 同步 Data/raw/vix_history.csv
- OKX 资金费率（www.okx.com，国内直连 307/超时，走本地代理 7890）→ Data/raw/funding_rate.csv
- Put-Call 比率（B-6 免 key 解锁）：CBOE Daily Market Statistics 官方页面逐日抓取
  （scripts/fetch_putcall.py → Data/raw/putcall.csv），total/equity 比率并入 sentiment.csv
- 新闻情绪：免费源需 API key，暂缓

产物：Data/raw/sentiment.csv（date, vix, vix_chg, funding_btc, funding_eth, putcall_total, putcall_equity, putcall_vix）
用法：.venv/bin/python scripts/fetch_sentiment.py
"""
import os
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
RAW = DATA / "raw"
PROXY = "http://127.0.0.1:7890"

VIX_URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
OKX_URLS = {
    "funding_btc": "https://www.okx.com/api/v5/public/funding-rate?instId=BTC-USDT-SWAP",
    "funding_eth": "https://www.okx.com/api/v5/public/funding-rate?instId=ETH-USDT-SWAP",
}


def fetch(url: str, proxy: bool = False, timeout: int = 15,
          retries: int = 3) -> str:
    """下载文本；proxy=True 走本地代理（海外端点）。

    🔴 2026-11-20 加**重试** ✗ —— 实测 CBOE CDN 偶发
       `TimeoutError: The read operation timed out`，一次失败就让整条
       `fetch_sentiment.py` rc=1 ⇒ `vix.csv` 停在 T-1 ⇒ features 的
       `vix`/`term` 为 NaN ✗
    """
    last = None
    for i in range(retries):
        handler = (urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})
                   if proxy else urllib.request.ProxyHandler({}))
        opener = urllib.request.build_opener(handler)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with opener.open(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as exc:              # noqa: BLE001
            last = exc
            if i + 1 < retries:
                wait = 2 * (i + 1)
                print("  [retry] %s 第 %d/%d 次失败（%s），%ds 后重试"
                      % (url.split("/")[-1], i + 1, retries,
                         type(exc).__name__, wait))
                time.sleep(wait)
    raise last


def sync_vix():
    """CBOE VIX 全历史 → vix_history.csv（并打印最新值）。"""
    import pandas as pd
    text = fetch(VIX_URL)
    df = pd.read_csv(__import__("io").StringIO(text))
    df["date"] = pd.to_datetime(df["DATE"], format="%m/%d/%Y").dt.date
    df = df[["date", "CLOSE"]].rename(columns={"CLOSE": "vix"}).dropna().sort_values("date")
    df.to_csv(RAW / "vix_history.csv", index=False)
    print(f"VIX 同步: {df['date'].min()} → {df['date'].max()}，{len(df)} 行，最新 {df['vix'].iloc[-1]:.2f}")


def sync_funding(proxy: bool = True):
    """OKX 最新资金费率（8h 周期×3=日频近似）。代理不通则跳过并提示。"""
    import json
    import pandas as pd
    rows = {}
    ok = False
    for col, url in OKX_URLS.items():
        try:
            body = json.loads(fetch(url, proxy=proxy))
            if body.get("code") == "0" and body["data"]:
                rows[col] = float(body["data"][0]["fundingRate"]) * 100  # 转 %
                ok = True
        except Exception as e:
            print(f"  {col}: 失败 {type(e).__name__}: {e}")
    if not ok:
        print("资金费率获取失败：若为网络原因，检查本地代理 7890 是否运行")
        return
    today = pd.Timestamp.today().date()
    hist = pd.read_csv(RAW / "funding_rate.csv", parse_dates=["date"]) if (RAW / "funding_rate.csv").exists() else pd.DataFrame(columns=["date", "funding_btc", "funding_eth"])
    for col in ("funding_btc", "funding_eth"):
        hist.loc[hist["date"].astype(str) == str(today), col] = rows.get(col)
    new = pd.DataFrame({"date": [pd.Timestamp(today)], **{c: [rows.get(c)] for c in rows}})
    # 统一 date 为 date 对象再排序，避免 Timestamp 与 datetime.date 混合比较崩溃
    # （2026-10-02 起 TypeError: Cannot compare Timestamp with datetime.date）
    hist = pd.concat([hist, new]).drop_duplicates(subset=["date"], keep="last")
    hist["date"] = pd.to_datetime(hist["date"]).dt.date
    hist = hist.sort_values("date")
    hist.to_csv(RAW / "funding_rate.csv", index=False)
    print(f"资金费率更新: {today} BTC {rows.get('funding_btc')}% ETH {rows.get('funding_eth')}%")


def build_sentiment():
    """合并 vix_history + funding_rate + putcall → Data/raw/sentiment.csv（日频）"""
    import pandas as pd
    vix = pd.read_csv(RAW / "vix_history.csv", parse_dates=["date"])
    vix["date"] = vix["date"].dt.date  # 统一 date 对象（与 funding/putcall 对齐）
    vix["vix_chg"] = (
        vix["vix"].ffill().pct_change(fill_method=None) * 100)
    fr = pd.read_csv(RAW / "funding_rate.csv", parse_dates=["date"]) if (RAW / "funding_rate.csv").exists() else None
    if fr is not None:
        fr["date"] = fr["date"].dt.date
    out = vix
    if fr is not None:
        out = out.merge(fr, on="date", how="left")
    pc = pd.read_csv(RAW / "putcall.csv", parse_dates=["date"]) if (RAW / "putcall.csv").exists() else None
    if pc is not None:
        pc["date"] = pc["date"].dt.date
        pc = pc.rename(columns={
            "total_ratio": "putcall_total",
            "equity_ratio": "putcall_equity",
            "vix_ratio": "putcall_vix",
        })[["date", "putcall_total", "putcall_equity", "putcall_vix"]]
        out = out.merge(pc, on="date", how="left")
    out.to_csv(RAW / "sentiment.csv", index=False)
    cols = len(out.columns)
    print(f"sentiment.csv: {len(out)} 行 ({out['date'].min()} → {out['date'].max()})，{cols} 列")
    if pc is not None and "putcall_total" in out.columns:
        last = out.dropna(subset=["putcall_total"]).iloc[-1]
        print(f"  Put-Call 最新 {last['date']}: total={last['putcall_total']:.2f} equity={last['putcall_equity']:.2f}")


if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    # 🔴 2026-11-20：VIX 失败**不再**中断后面两步 ✗ —— 原来一挂全挂，
    #   资金费率/PutCall 明明能拿到也白丢 ✓；退出码仍非 0（台账要记）✓
    vix_ok = True
    try:
        sync_vix()
    except Exception as exc:                  # noqa: BLE001
        vix_ok = False
        print("[warn] VIX 同步失败（%s: %s）⇒ 继续跑资金费率 / PutCall"
              % (type(exc).__name__, exc))
    sync_funding()
    build_sentiment()
    if not vix_ok:
        sys.exit(1)
