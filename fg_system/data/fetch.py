# -*- coding: utf-8 -*-
"""数据抓取：Nasdaq 官方 API（价格）+ CBOE cdn（VIX/VIX3M）。

数据源实测结论见设计文档 §4.1。请求逻辑可直接复用 scripts/fetch_market_data.py。
"""
import json
import os
import random
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd

from fg_system import config
from fg_system.data import splits

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

PRICE_COLUMNS = ["date", "symbol", "open", "high", "low", "close", "volume"]

#: **美国股市休市日**（不是联邦假日全集 ✗ —— 哥伦布日/退伍军人节照常开市）✓
#: 2026-11-23 加：假日的 `fromdate` 是**工作日**，`weekday()` 拦不住 ✗
#: ⇒ `fetch_symbol` 会对空表跑满 6 次重试（3 轮 × 2 assetclass）× 6 秒 ✗
#: ⚠️ **每年更新一次**：`tests/test_fetch_weekend_skip.py` 会断言「当年已配置」✓
US_MARKET_HOLIDAYS = frozenset({
    # ---- 2026 ----
    "2026-01-01",   # 元旦
    "2026-01-19",   # 马丁·路德·金日（1 月第 3 个周一）
    "2026-02-16",   # 总统日（2 月第 3 个周一）
    "2026-04-03",   # 耶稣受难日（复活节 4/5 前的周五）
    "2026-05-25",   # 阵亡将士纪念日（5 月最后一个周一）
    "2026-06-19",   # 六月节
    "2026-07-03",   # 独立日（7/4 是周六 ⇒ 提前到周五休市）
    "2026-09-07",   # 劳动节（9 月第 1 个周一）
    "2026-11-26",   # 感恩节（11 月第 4 个周四）
    "2026-12-25",   # 圣诞
    # ---- 2027 ----
    "2027-01-01",   # 元旦
    "2027-01-18",   # MLK
    "2027-02-15",   # 总统日
    "2027-03-26",   # 耶稣受难日（复活节 3/28）
    "2027-05-31",   # 阵亡将士
    "2027-06-18",   # 六月节（6/19 是周六 ⇒ 提前到周五）
    "2027-07-05",   # 独立日（7/4 是周日 ⇒ 顺延到周一）
    "2027-09-06",   # 劳动节
    "2027-11-25",   # 感恩节
    "2027-12-24",   # 圣诞（12/25 是周六 ⇒ 提前到周五）
})
INDEX_COLUMNS = ["date", "open", "high", "low", "close"]


_OPENER = {}           # {"direct": opener, "proxy": opener}
_LAST_CALL = [0.0]        # 上次请求时刻（单调时钟）；**模块级**，跨调用生效


def _opener(url=None):
    """复用同一个 opener（原实现每次请求都新建，含 SSL 上下文）。

    **按域名分流代理**（2026-10-06 修复数据停更）：config.PROXY 默认是
    **公司代理**（10.30.6.49:9090），家里 Mac 访问不到；nasdaq/cboe/
    alternative.me 国内**直连即可**。只有 `config.PROXY_HOSTS` 白名单内的
    域名（如 okx.com）才走代理，其余一律直连 —— 避免把「拉不到价格」的
    故障从一个网络环境带进另一个。
    """
    global _OPENER
    host = urllib.parse.urlparse(url).hostname if url else None
    use_proxy = bool(host and config.PROXY and any(
        h in host for h in config.PROXY_HOSTS))
    key = "proxy" if use_proxy else "direct"
    cached = _OPENER.get(key)
    if cached is None:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        # ProxyHandler({}) = 显式不用代理
        proxies = ({"http": config.PROXY, "https": config.PROXY} if use_proxy else {})
        cached = urllib.request.build_opener(
            urllib.request.ProxyHandler(proxies),
            urllib.request.HTTPSHandler(context=ctx),
        )
        _OPENER[key] = cached
    return cached


def _throttle(clock=None, sleep=None):
    """请求**前**强制最小间隔（第 12.14 条）。

    为什么必须节流：实测连续抓 12 个标的时从第 8 个起全部失败（**连 SPY 都失败**），
    是数据源**限流**而非无数据。原实现只在**失败后**固定 sleep 2 秒，对
    「成功但过于密集」的请求毫无作用——而限流恰恰由密集的**成功**请求触发。

    `clock` / `sleep` 可注入，便于测试（默认取 `time.monotonic` / `time.sleep`）。
    """
    clock = time.monotonic if clock is None else clock
    sleep = time.sleep if sleep is None else sleep
    wait = config.FETCH_MIN_INTERVAL - (clock() - _LAST_CALL[0])
    if wait > 0:
        sleep(wait)
    _LAST_CALL[0] = clock()


def _backoff(attempt, rng=None):
    """指数退避 + 抖动（第 12.14 条）。

    抖动取 **[50%, 100%]** 区间：避免多次重试/多个进程同时打过去（惊群）。
    """
    rng = random.random if rng is None else rng
    base = min(config.FETCH_BACKOFF_BASE * (2 ** attempt), config.FETCH_BACKOFF_MAX)
    return base * (0.5 + rng() * 0.5)


def _get(url, retries=None):
    """带**请求前节流**与**指数退避重试**的 GET。

    404 视为**永久失败**立即放弃（重试无意义，只会浪费限流额度）。

    **2026-10-09 反爬修复**：Nasdaq 的 Akamai CDN 对 nasdaq.com 域名的
    API 请求校验 `Referer`——不带浏览器式 Referer 的请求会被拒为
    `rCode=400 "Symbol not exists"`（伪装错误，实际是反爬），导致 TQQQ
    等标的批量抓取返回空表、行情停更。这里对 nasdaq.com 请求统一附加
    浏览器式 Referer（与 UA 同源，模拟从官网详情页发起）。
    """
    retries = config.FETCH_RETRIES if retries is None else retries
    last = None
    for i in range(retries):
        _throttle()
        try:
            headers = {"User-Agent": UA, "Accept": "*/*"}
            if "nasdaq.com" in url:
                # 反爬：必须带浏览器式 Referer，否则 rCode=400 "Symbol not exists"
                headers["Referer"] = "https://www.nasdaq.com/market-activity/"
                headers["Accept-Language"] = "en-US,en;q=0.9"
            req = urllib.request.Request(url, headers=headers)
            with _opener(url).open(req, timeout=35) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code == 404:
                break
            time.sleep(_backoff(i))
        except Exception as exc:      # 网络类异常统一重试
            last = exc
            time.sleep(_backoff(i))
    raise RuntimeError("请求失败 %s: %s" % (url, last))


# ================================================================ 守猪待兔 partner API
# 契约与参数见 config.SHOUTU_API_* 与 docs/trading-discipline.md 第 14.5 条。

def _post_form(url, fields, headers=None, retries=None):
    """带**请求前节流**与**指数退避重试**的 POST（`application/x-www-form-urlencoded`）。

    与 `_get` 的分工：守猪待兔 partner API 需要 body 与自定义 header（`X-Auth`）。
    实测确认 `urlencoded` 即可，**不需要 multipart/form-data**（文档写的是 "form-data"）。

    **报错信息绝不包含 headers** —— 里面是会员激活码。同 `shoutu.load_token` 的
    原则：否则密钥会随报错进入终端记录与日志（第 14.5 条）。
    """
    retries = config.FETCH_RETRIES if retries is None else retries
    body = urllib.parse.urlencode(fields).encode("utf-8")
    hdr = {"User-Agent": UA, "Accept": "*/*",
           "Content-Type": "application/x-www-form-urlencoded"}
    hdr.update(headers or {})
    last = None
    for i in range(retries):
        _throttle()
        try:
            req = urllib.request.Request(url, data=body, headers=hdr, method="POST")
            with _opener(url).open(req, timeout=35) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code == 404:
                break
            time.sleep(_backoff(i))
        except Exception as exc:      # 网络类异常统一重试
            last = exc
            time.sleep(_backoff(i))
    raise RuntimeError("POST 失败 %s: %s" % (url, last))


def fetch_shoutu_score(symbol, lever, emo_area):
    """调用守猪待兔 partner API 取**单标的**贪恐值，返回原始 payload dict。

    密钥经 `shoutu.load_token()`（环境变量 `SHOUTU_TOKEN` 优先）读取 ——
    **源码树中永不出现密钥**。

    **`emo_area` 必须逐标的对应**（`config.SHOUTU_API_PARAMS`）：它决定服务端
    用哪个贪恐模型，填错**不报错、只给错值**（第 14.5 条 §2）。
    """
    from fg_system.data import shoutu          # 局部导入避免循环依赖
    payload = _post_form(
        config.SHOUTU_API_URL,
        {"code": "US." + symbol, "lever": str(lever), "emo_area": emo_area},
        headers={"X-Auth": shoutu.load_token()},
    )
    return json.loads(payload.decode("utf-8"))


def _num(value):
    """剥离 Nasdaq 的 $ 与千分位后转 float。etf 与 stocks 两种格式通用。"""
    return float(str(value).replace(",", "").replace("$", ""))


def parse_nasdaq_rows(rows, symbol):
    """解析 Nasdaq tradesTable.rows。字段顺序：date,close,volume,open,high,low。

    注意：`assetclass=etf` 的价格不带 `$`，`assetclass=stocks` 的**所有价格字段都带 `$`**
    （实测 MSTR/COIN）。因此三个价格字段都必须剥离 `$`，否则 stocks 格式的每一行
    都会在 float() 处抛 ValueError 被静默 skip，返回空表。
    """
    recs = []
    for r in rows:
        try:
            recs.append({
                "date": pd.to_datetime(r["date"], format="%m/%d/%Y"),
                "symbol": symbol,
                "open": _num(r["open"]),
                "high": _num(r["high"]),
                "low": _num(r["low"]),
                "close": _num(r["close"]),
                "volume": float(str(r["volume"]).replace(",", "") or 0),
            })
        except (ValueError, KeyError, TypeError):
            continue
    if not recs:
        # 空数据必须返回带列名的空表。真实场景：本地数据已是最新时，Nasdaq 对未来
        # 日期返回 0 行；此时若无条件 sort_values("date") 会因无列而抛 KeyError。
        return pd.DataFrame(columns=PRICE_COLUMNS)
    return pd.DataFrame(recs).sort_values("date").reset_index(drop=True)






def fetch_symbol(symbol, limit=9999, fromdate="2010-01-01"):
    """抓取单标的日线。

    **`assetclass` 必须回退 etf → stocks**：Nasdaq 对 ETF 用 `assetclass=etf`，
    对**个股**用 `assetclass=stocks`。原实现硬编码 `etf`，导致个股（实测
    **AXTI / CRCL**）返回空表，被上层误判为「该标的无数据」。
    能抓到 MSTR / COIN 只是因为 Nasdaq 也把它们归在 etf 下，不具普遍性。

    回退是**严格改进**：`etf` 有数据时行为完全不变；只有 `etf` 返回空表时才多试一次。

    **2026-10-07 加固（批量空响应）**：Nasdaq 在密集批量请求下会返回
    **HTTP 200 但 tradesTable 为空**（瞬时限流特征，非标的无数据）。此时
    整体退避重试（最多 3 轮），避免 update_prices 批量跑时大面积「0 新增」。
    """
    for attempt in range(3):
        last_err = None
        for assetclass in ("etf", "stocks"):
            url = "%s?assetclass=%s&fromdate=%s&limit=%d" % (
                config.NASDAQ_API.format(symbol=urllib.parse.quote(symbol)),
                assetclass, fromdate, limit)
            try:
                data = json.loads(_get(url).decode("utf-8"))
            except RuntimeError as exc:
                last_err = exc
                continue
            rows = ((data.get("data") or {}).get("tradesTable") or {}).get("rows") or []
            df = parse_nasdaq_rows(rows, symbol)
            if not df.empty:
                return df
        # 两轮都空：可能是瞬时限流（200+空），退避后整体重试
        if last_err is not None:
            raise last_err
        if attempt < 2:
            time.sleep(2 * (attempt + 1))
    # 🔴 2026-11-04：**必须返回空表** ✗ —— 删 Stooq 兜底时误删了这行 ✗
    #    而 `update_prices` 依赖「空表」语义 ⇒ 返回 `None` 会让它崩 ✗
    #    （测试 `test_fetch_symbol_returns_empty_frame_when_both_empty` 抓住了 ✓）
    return pd.DataFrame(columns=PRICE_COLUMNS)


def fetch_cboe_index(name):
    """下载 CBOE 指数历史 CSV（VIX / VIX3M），返回 date,open,high,low,close。"""
    url = config.CBOE_CDN.format(name=name)
    text = _get(url).decode("utf-8", errors="replace")
    lines = [l for l in text.splitlines() if l.strip()]
    start = next((i for i, l in enumerate(lines) if l.upper().startswith("DATE,")), 0)
    rows = [l.split(",") for l in lines[start + 1:]]
    recs = []
    for r in rows:
        try:
            recs.append({
                "date": pd.to_datetime(r[0].strip(), format="%m/%d/%Y"),
                "open": float(r[1]), "high": float(r[2]),
                "low": float(r[3]), "close": float(r[4]),
            })
        except (ValueError, IndexError):
            continue
    if not recs:
        return pd.DataFrame(columns=INDEX_COLUMNS)
    return pd.DataFrame(recs).sort_values("date").reset_index(drop=True)


def missing_ranges(existing, symbol):
    """返回该标的需要抓取的起始日期（本地最大日期的下一天）。"""
    if existing is None or existing.empty:
        return None, None
    sub = existing[existing["symbol"] == symbol]
    if sub.empty:
        return None, None
    return sub["date"].max() + pd.Timedelta(days=1), None


def merge_incremental(old, new):
    """追加去重排序，保证幂等（§4.2）。"""
    if old is None or old.empty:
        return new.sort_values(["symbol", "date"]).reset_index(drop=True)
    if new is None or new.empty:
        return old.sort_values(["symbol", "date"]).reset_index(drop=True)
    merged = pd.concat([old, new], ignore_index=True)
    return (merged.drop_duplicates(subset=["symbol", "date"], keep="last")
            .sort_values(["symbol", "date"]).reset_index(drop=True))


def update_prices(path=None, symbols=None, sleep=1.0, max_fail=3,
                  deadline_s=180):
    """增量更新价格文件。返回 (合并后 DataFrame, 各标的本次新增行数)。

    🔴 2026-11-20 加固（每日链实测 1364s 才失败）✗：
       · `max_fail`：**连续**这么多个标的失败 ⇒ 熔断，不再逐个撞超时 ✓
       · `deadline_s`：整步总预算，到点就收 ✓
       · 两种提前结束都**先落盘已取到的数据**，再抛 `RuntimeError`
         ⇒ 数据不丢 + 每日链台账照记 rc=1 ✓（不静默成功 ✗）

    增量语义：本地已有该标的时，只请求 missing_ranges 给出的起始日期之后的数据
    （Nasdaq 的 fromdate 参数生效，见设计文档 §4.1）；本地没有该标的时从
    NDAQ_FROMDATE（2010-01-01）全量拉取。这样每日更新只需传输极少量数据。
    """
    path = path or os.path.join(config.RAW_DIR, "prices.csv")
    symbols = symbols or config.FETCH_SYMBOLS
    old = pd.DataFrame()
    if os.path.exists(path):
        old = pd.read_csv(path, dtype={"symbol": str}, parse_dates=["date"])

    before_counts = {sym: (len(old[old["symbol"] == sym]) if not old.empty else 0)
                     for sym in symbols}

    frames = []
    fails = 0
    skipped = []
    t0 = time.time()
    aborted = None
    for sym in symbols:
        # 🔴 2026-11-20 实测：网络断时 39 标的 × 5 次重试 × 35s 超时
        #    ⇒ 这一步跑了 **1364s** 才失败 ✗ 每日链白等 23 分钟 ✗
        #    ⇒ 连续失败熔断 + 总预算，两个都到就停 ✓
        if fails >= max_fail:
            aborted = "连续 %d 个标的抓取失败" % fails
            break
        if time.time() - t0 > deadline_s:
            aborted = "超过 %ds 预算" % deadline_s
            break
        start, _ = missing_ranges(old, sym)
        # 🔴 2026-11-23 事故：周一早上 `fromdate` = **周六**（本地已是周五收盘）✗
        #   Nasdaq 对周末区间返回 **HTTP 200 + 空表** ✗
        #   而 `fetch_symbol` 把「空表」当成**限流** ⇒ 3 轮 × 2 个 assetclass
        #   = **6 次请求 + 退避** ⇒ 实测 **36 秒/标的** ⇒ 39 只跑满 180s 预算后
        #   抛 RuntimeError ✗ ⇒ 每日链里紧跟的 `update_indices()`（写 vix.csv）
        #   **永远执行不到** ✗ ⇒ 简报连续报「六因子缺 2 个」✗
        #   ⇒ 周末起点直接跳过：这两天 Nasdaq **不可能**有新数据 ✓
        #   ⚠️ 法定假日也要跳（假日是**工作日**，weekday 判断拦不住）✗
        if start is not None and (start.weekday() >= 5
                                  or start.strftime("%Y-%m-%d") in US_MARKET_HOLIDAYS):
            skipped.append(sym)
            continue
        fromdate = start.strftime("%Y-%m-%d") if start is not None else "2010-01-01"
        try:
            frames.append(fetch_symbol(sym, fromdate=fromdate))
            fails = 0
        except Exception as exc:          # noqa: BLE001
            fails += 1
            print("[warn] %s 抓取失败（连续 %d/%d）：%s: %s"
                  % (sym, fails, max_fail, type(exc).__name__, exc))
        time.sleep(sleep)
    if skipped:
        print("[skip] %d 个标的的起点是周末（无新数据可抓）：%s"
              % (len(skipped), ", ".join(skipped[:6])
                 + (" …" if len(skipped) > 6 else "")))

    if aborted is None and fails >= max_fail:
        # 失败发生在**末尾**时循环是自然结束的 ⇒ 这里补一次判定 ✓
        aborted = "连续 %d 个标的抓取失败" % fails

    # ⚠️ 空 `frames` 必须带列名 ✗ —— `merge_incremental` 里要按
    #    `["symbol", "date"]` 排序，无列的 DataFrame 会抛 KeyError ✓
    fresh = (pd.concat(frames, ignore_index=True) if frames
             else pd.DataFrame(columns=PRICE_COLUMNS))
    merged = merge_incremental(old, fresh)
    # 拆股前复权（事件表 + 杠杆确认的自动识别，幂等）—— 未复权的拆股日会让
    # 下游看到 -71% 的假跌幅（2026-11-05 SOXX 1:3 实测）
    # ⚠️ 熔断路径下 `frames` 可能为空、`old` 也可能不存在 ⇒ merged 没有列 ✗
    #    ⇒ 先判列，别让 `merged["close"]` 抛 KeyError 盖住真正的失败原因 ✓
    if "close" in merged.columns:
        before = merged["close"].copy()
        merged = splits.apply(merged, splits.load())
        for sym in sorted(set(merged.loc[(before != merged["close"]).values,
                                         "symbol"])):
            print("[split] %s: 已按拆股比例前复权历史价格" % sym)
    if not merged.empty:                  # 熔断且本地无旧文件 ⇒ 别写出空表 ✗
        os.makedirs(os.path.dirname(path), exist_ok=True)
        merged.to_csv(path, index=False, encoding="utf-8")

    # added 必须按「合并后的实际新增行数」统计。注意 fresh 是**增量窗口**而非累计量，
    # 用 len(fresh) - before 在增量语义下会得到错误（甚至负数）的计数。
    added = {sym: len(merged[merged["symbol"] == sym]) - before_counts[sym] for sym in symbols}
    if aborted:
        # 已落盘 ⇒ 抛出去让每日链记 rc=1（静默成功会让「数据停更」查不出来 ✗）
        raise RuntimeError(
            "update_prices 提前结束（%s）：只更新了 %d/%d 个标的，"
            "其余保留本地旧数据" % (aborted, len(frames), len(symbols)))
    return merged, added


def update_prices_and_indices():
    """每日链 / 队列共用入口：两个抓取**互不牵连** ✓（2026-11-23）。

    🔴 事故：每日链与队列都用 `-c "fetch.update_prices(); fetch.update_indices()"` ✗
       `update_prices()` 超预算会 **raise RuntimeError** ✗
       ⇒ 同一行里的 `update_indices()`（写 `vix.csv` / `vix3m.csv`）**永远执行不到** ✗
       ⇒ `vix.csv` 卡在 11-18 ⇒ 简报连报「六因子缺 2 个」✗
    ⇒ 各自 try/except，一个失败不影响另一个 ✓
    ⇒ 返回 `{"prices": "ok" | "错误串", "indices": ...}`，便于回执判断 ✓
    """
    out = {}
    for name, fn in (("prices", update_prices), ("indices", update_indices)):
        try:
            fn()
            out[name] = "ok"
        except Exception as exc:              # noqa: BLE001
            out[name] = "%s: %s" % (type(exc).__name__, exc)
            print("[%s-FAILED] %s: %s" % (name, type(exc).__name__, exc))
    return out


def fetch_vix_live(days=10):
    """用 yfinance 取 `^VIX` / `^VIX3M` 的**最近几天** ✓（收盘即有，不等 CBOE ✗）。

    2026-10-30 用户裁定「换源」：实测每日链 05:30 跑时
    `raw/vix.csv` 停在 T-1、而 `raw/prices.csv` 已是 T ✓
    ⇒ features 尾行 `vix`/`term` 必然 NaN ✗。根因是 **CBOE 官方 CSV
    在美股收盘后数小时才更新** ✗，而 yfinance 收盘后 1~2 小时就有 ✓。

    返回 `{name: DataFrame(date, open, high, low, close)}`；
    yfinance 未安装 / 网络失败 ⇒ 返回 `{}`（**不抛错** ✓，调用方回落 CBOE ✓）。
    """
    try:
        import yfinance as yf
    except ImportError:
        # 🔴 2026-10-31 实测：这里原来**静默返回 {}** ✗ ⇒ 补数没生效也无人知 ✗
        # （`vix.csv` 仍停在 T-1，只能从 `factor_diag` 反推 ✗）
        print("[warn] yfinance 未安装 ⇒ 只能用 CBOE（可能停在 T-1）✗")
        return {}
    out = {}
    for name, tick in (("VIX", "^VIX"), ("VIX3M", "^VIX3M")):
        try:
            h = yf.Ticker(tick).history(period="%dd" % days, auto_adjust=False)
            if h is None or len(h) == 0:
                print("[warn] yfinance %s 返回空 ✗" % tick)
                continue
            idx = [d.tz_localize(None) if getattr(d, "tz", None) is not None else d
                   for d in h.index]
            out[name] = pd.DataFrame({
                "date": [d.normalize() for d in idx],
                "open": h["Open"].to_numpy(), "high": h["High"].to_numpy(),
                "low": h["Low"].to_numpy(), "close": h["Close"].to_numpy(),
            })
        except Exception as exc:               # noqa: BLE001 —— 换源失败不该拖死链 ✗
            print("[warn] yfinance %s 失败：%s: %s"
                  % (tick, type(exc).__name__, exc))
            continue
    if not out:
        print("[warn] yfinance 未取到任何 VIX 数据 ⇒ 只能用 CBOE ✗")
    return out


def update_indices(raw_dir=None):
    """增量更新 vix.csv / vix3m.csv（CBOE 历史 + yfinance 补最新 ✓）。"""
    raw_dir = raw_dir or config.RAW_DIR
    os.makedirs(raw_dir, exist_ok=True)
    live = fetch_vix_live()
    out = {}
    for name, fname in [("VIX", "vix.csv"), ("VIX3M", "vix3m.csv")]:
        path = os.path.join(raw_dir, fname)
        try:
            df = fetch_cboe_index(name)
        except Exception as exc:            # noqa: BLE001
            # 🔴 2026-10-31 实测风险：CBOE 抓取一失败就**整个函数抛错** ✗
            # ⇒ `fetch_vix_live()` 的补数也白搭 ✗ ⇒ vix.csv 停在旧日期 ✗
            # （这就是「VIX/TERM 缺失」反复复发的一个可能根因 ✓）
            # ⇒ 降级：用**本地已有文件** + live 补最新 ✓，别把整条链拖死 ✓
            print("[warn] CBOE %s 抓取失败（%s: %s）⇒ 用本地文件 + "
                  "yfinance 兜底" % (name, type(exc).__name__, exc))
            if os.path.exists(path):
                df = pd.read_csv(path, parse_dates=["date"])
            elif name in live:
                df = live[name]
            else:
                print("[warn] %s 既无本地文件也无 live 数据 ⇒ 跳过 ✗" % name)
                continue
        # 2026-10-30：CBOE 只有 T-1 时，用 yfinance 的 T 值补齐 ✓
        # 同一天以 **live 为准**（CBOE 后续修订会覆盖回去，无妨 ✓）
        add = live.get(name)
        if add is not None and len(add):
            df = (pd.concat([df, add], ignore_index=True)
                  .drop_duplicates(subset=["date"], keep="last")
                  .sort_values("date"))
        df.to_csv(os.path.join(raw_dir, fname), index=False, encoding="utf-8")
        out[name] = len(df)
        # 🔴 必须打出**尾行日期** ✓ —— 只有行数看不出是否停在 T-1 ✗
        try:
            tail = pd.to_datetime(df["date"]).max().date()
            print("[vix] %s → %d 行，尾行 %s（live 补 %s 行）"
                  % (fname, len(df), tail,
                     len(add) if add is not None else 0))
        except Exception:                       # noqa: BLE001
            pass
    return out


# ================================================================ v2 加密数据源

FNG_COLUMNS = ["date", "value", "classification"]
BTC_COLUMNS = ["date", "close"]


def fng_url(limit=0):
    """alternative.me 贪恐指数 URL。limit=0 表示全量（3151 条，2018-02-01 起）。"""
    return "%s?limit=%d&format=json" % (config.ALTERNATIVE_ME_API, limit)


def btc_spot_url(timespan="10years"):
    """blockchain.info BTC 现货 URL。

    **必须带 sampled=false**：默认 sampled=true 会降采样到 2-4 天间隔
    （timespan=10years 只剩 1826 点），CF2 的动量/RSI/波动率都依赖日度粒度。
    """
    return "%s?timespan=%s&sampled=false&format=json" % (config.BLOCKCHAIN_CHART_API, timespan)


def parse_fng_payload(payload):
    """解析 alternative.me 响应为 date,value,classification（升序）。"""
    recs = []
    for item in (payload or {}).get("data") or []:
        try:
            recs.append({
                "date": pd.to_datetime(int(item["timestamp"]), unit="s").normalize(),
                "value": float(item["value"]),
                "classification": str(item.get("value_classification") or ""),
            })
        except (ValueError, KeyError, TypeError):
            continue
    if not recs:
        return pd.DataFrame(columns=FNG_COLUMNS)
    return (pd.DataFrame(recs).drop_duplicates(subset=["date"], keep="last")
            .sort_values("date").reset_index(drop=True))


def parse_btc_payload(payload):
    """解析 blockchain.info 响应为 date,close（升序）。

    剔除 y=0.0 的记录：2009 年 BTC 尚无市场价格，blockchain.info 返回 0，
    保留会把「无价」误当成「价格为零」，使后续收益率计算产生 inf。
    """
    recs = []
    for item in (payload or {}).get("values") or []:
        try:
            price = float(item["y"])
            if price <= 0:
                continue
            recs.append({
                "date": pd.to_datetime(int(item["x"]), unit="s").normalize(),
                "close": price,
            })
        except (ValueError, KeyError, TypeError):
            continue
    if not recs:
        return pd.DataFrame(columns=BTC_COLUMNS)
    return (pd.DataFrame(recs).drop_duplicates(subset=["date"], keep="last")
            .sort_values("date").reset_index(drop=True))


def fetch_crypto_fng():
    """抓取加密贪恐指数全量历史。"""
    payload = json.loads(_get(fng_url()).decode("utf-8"))
    return parse_fng_payload(payload)


def fetch_btc_spot(timespan="10years"):
    """抓取 BTC 现货日度价格。"""
    payload = json.loads(_get(btc_spot_url(timespan)).decode("utf-8"))
    return parse_btc_payload(payload)


def fetch_crypto_symbol(symbol, limit=9999, fromdate="2010-01-01"):
    """抓取加密 ETF / 币股（走 Nasdaq，assetclass 自动判断）。

    Nasdaq 的 assetclass 参数对 ETF 与股票不同：加密 ETF（BITX/MSTX/CONL 等）
    用 etf，币股（MSTR/COIN）用 stocks。
    """
    assetclass = "etf" if symbol in config.CRYPTO_FETCH_SYMBOLS else "stocks"
    url = "%s?assetclass=%s&fromdate=%s&limit=%d" % (
        config.NASDAQ_API.format(symbol=urllib.parse.quote(symbol)), assetclass, fromdate, limit)
    data = json.loads(_get(url).decode("utf-8"))
    rows = ((data.get("data") or {}).get("tradesTable") or {}).get("rows") or []
    return parse_nasdaq_rows(rows, symbol)


def fetch_crypto_symbol_futu(symbol, fromdate="2020-01-01", max_count=1000):
    """用**富途 OpenD** 拉美股日线 —— **Nasdaq 的 fallback** ✓（2026-12-21）。

    🔴 为什么需要：
      2026-12-18 起 `api.nasdaq.com` 的 HTTPS 响应被掐断 ✗
        （DNS 通 / TCP 0.12s / 换 UA·Referer·HTTP1.1 / 走代理 / 强制 IPv4 都无效）
      ⇒ `update_crypto_prices` **7/7 超时** ✗
      ⇒ 实测富途 OpenD（127.0.0.1:11111）能拉 `US.BITX` 日线 ✓
         （ret=0，14 行，有 open/high/low/close/volume ✓）

    ⚠️ `request_history_kline` 返回 **3 个值** (ret, data, page_req_key) ✗
      ⇒ 按 2 个解包会 `ValueError` ✗
    ⚠️ `futu.RET_OK` 就是整数 **0** ✓（不能用字符串比较）
    """
    import futu

    ctx = None
    try:
        ctx = futu.OpenQuoteContext(host="127.0.0.1", port=11111)
        _r = ctx.request_history_kline(
            "US." + symbol, start=str(fromdate)[:10],
            ktype=futu.KLType.K_DAY, max_count=max_count)
        # 兼容 2/3 元组 ✓
        ret = _r[0] if isinstance(_r, tuple) and len(_r) else _r
        data = _r[1] if isinstance(_r, tuple) and len(_r) > 1 else None
    finally:
        if ctx is not None:
            try:
                ctx.close()
            except Exception:                         # noqa: BLE001
                pass

    if ret != 0 or data is None or not len(data):
        raise RuntimeError("富途 %s 无数据（ret=%r）" % (symbol, ret))

    recs = []
    for _, r in data.iterrows():
        try:
            recs.append({
                "date": pd.to_datetime(r["time_key"]),
                "symbol": symbol,
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "volume": float(r.get("volume") or 0),
            })
        except (ValueError, KeyError, TypeError):
            continue
    if not recs:
        return pd.DataFrame(columns=PRICE_COLUMNS)
    return pd.DataFrame(recs).sort_values("date").reset_index(drop=True)


def update_crypto_prices(path=None, sleep=1.0):
    """增量更新加密 ETF + 币股价格，返回 (合并后 DataFrame, 各标的本次新增行数)。"""
    path = path or config.CRYPTO_PRICES_PATH
    symbols = config.CRYPTO_FETCH_SYMBOLS + ["MSTR", "COIN"]
    old = pd.DataFrame()
    if os.path.exists(path):
        old = pd.read_csv(path, dtype={"symbol": str}, parse_dates=["date"])

    before = {s: (len(old[old["symbol"] == s]) if not old.empty else 0) for s in symbols}

    frames = []
    stale = []   # MT-46 连带修复：本轮「该有数据却抓到 0 行」的标的（此前静默容忍 ✗）
    # 🔴 2026-12-21：**Nasdaq 一次失败后，后面的标的直接走富途** ✗✗✗
    #   实测：Nasdaq 超时 1 个标的 = 5 次重试 × 35s + backoff ≈ **222s** ✗
    #     ⇒ 7 个 × 222s = **1554s ≈ 26 分钟** ✗
    #     ⇒ 而每日链是 `run_guarded 600` ⇒ 600s 只够 **~2.7 个标的** ✗
    #     ⇒ 剩下 4 个永远补不上 ✗
    #   ⇒ 短路：第一个 Nasdaq 失败后 `_nasdaq_down = True`
    #     ⇒ 后面的标的**不再试 Nasdaq**，直接 `fetch_crypto_symbol_futu` ✓
    _nasdaq_down = False
    for sym in symbols:
        start, _ = missing_ranges(old, sym)
        fromdate = start.strftime("%Y-%m-%d") if start is not None else "2010-01-01"
        new = pd.DataFrame()
        _err = None
        if not _nasdaq_down:
            try:
                new = fetch_crypto_symbol(sym, fromdate=fromdate)
            except Exception as e:
                # 单标的异常不再静默 ✗：打印并继续（旧数据保留），不打断整批
                print(f"  [crypto] {sym} 抓取异常：{type(e).__name__}: {e}")
                _err = e
                _nasdaq_down = True
        if _err is not None or _nasdaq_down:
            # 🔴 2026-12-21：Nasdaq 响应被掐断 ⇒ **富途 OpenD fallback** ✓
            try:
                new = fetch_crypto_symbol_futu(sym, fromdate=fromdate)
                if len(new):
                    print(f"  [crypto] {sym} ✅ 富途 fallback：{len(new)} 行"
                          f"（{new['date'].min().date()} → {new['date'].max().date()}）")
                else:
                    print(f"  [crypto] {sym} 富途 fallback：0 行 ✗")
            except Exception as e2:                   # noqa: BLE001
                print(f"  [crypto] {sym} 富途 fallback 也失败："
                      f"{type(e2).__name__}: {e2}")
                new = pd.DataFrame()
        # 空返回判定：fromdate 距今 >1 天仍 0 行 ⇒ 上游异常 ✗；
        # fromdate = 今天（old 已最新）⇒ 空返回是「无新数据」的正常情况 ✓
        if new.empty:
            gap_days = (pd.Timestamp.today().normalize() - pd.Timestamp(fromdate)).days
            if gap_days > 1:
                print(f"  [crypto] ⚠️ {sym} 抓到 0 行（fromdate={fromdate}，距今 {gap_days} 天）"
                      f" —— 上游可能限流/未发布，旧数据保留但可能滞后 ✗")
                stale.append(sym)
        frames.append(new)
        time.sleep(sleep)

    merged = merge_incremental(
        old, pd.concat(frames, ignore_index=True) if frames else pd.DataFrame())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    merged.to_csv(path, index=False, encoding="utf-8")
    added = {s: len(merged[merged["symbol"] == s]) - before[s] for s in symbols}
    if stale:
        print(f"  [crypto] ⚠️ 本轮 {len(stale)}/{len(symbols)} 个标的无新增数据："
              f"{', '.join(stale)} —— 请人工核查上游（Nasdaq 限流 / 周末 / 未发布）")
    return merged, added


def update_crypto_aux(raw_dir=None):
    """更新 crypto_fng.csv 与 crypto_underlying.csv（BTC 现货）。"""
    raw_dir = raw_dir or config.RAW_DIR
    os.makedirs(raw_dir, exist_ok=True)
    fng = fetch_crypto_fng()
    fng.to_csv(config.CRYPTO_FNG_PATH, index=False, encoding="utf-8")
    btc = fetch_btc_spot()
    btc.to_csv(config.CRYPTO_UNDERLYING_PATH, index=False, encoding="utf-8")
    return {"fng_rows": len(fng), "btc_rows": len(btc)}
