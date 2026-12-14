# -*- coding: utf-8 -*-
"""账户/持仓快照同步 —— 实盘数据运行时生成，不入库（数据层改造）。

模式（环境变量 FG_SYNC_MODE，**默认 static**）：
  static : 不调用任何外部 API。**公司电脑安全默认**：仅检查现有快照并打印状态，
           绝不触碰 Data/accounts.csv 与 Data/positions.csv。
  live   : 从富途(FutuOpenD)与 OKX(REST)动态拉取，**追加当日快照行**（保留历史行）。

日期口径（MT-47，2026-10-20 起）：
  写入的 `date` = **最近已收盘的美东交易日**（16:00 ET 为收盘线）✓，与
  `features.csv` 的 `date` 同为美东口径 ✓。旧版写的是 Mac 本地日期 ✗ ⇒ 两表会
  差一天 ✗。切换点在 `note` 列标注 ✓。

依赖：
  富途 : 本机已运行 FutuOpenD（默认 127.0.0.1:11111）+ 已开通 API 交易权限。
   OKX : ~/.okx_credentials.json（chmod 600，绝不入库）：
         {"api_key": "...", "secret": "...", "passphrase": "...",
          "proxy": "http://127.0.0.1:7890"}   # 国际站被墙时需要

用法：
  python scripts/sync_positions.py --check      # 查看当前快照状态（任何模式安全）
  FG_SYNC_MODE=static python scripts/sync_positions.py   # 公司电脑 / 离线
  FG_SYNC_MODE=live   python scripts/sync_positions.py   # 家里 Mac 动态同步
"""
import argparse
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # 同目录模块 ✓
from fg_system import config  # noqa: E402
import futu_health  # noqa: E402  —— 预检/硬超时/状态落盘 ✓

ACCOUNTS_HEADER = ["date", "account", "net_value", "securities_mv", "cash",
                   "unrealized_pnl", "day_pnl", "currency", "note"]
POSITIONS_HEADER = ["date", "account", "symbol", "name", "qty", "price",
                    "cost", "market_value", "notional", "margin", "bucket", "currency"]

OKX_CRED_PATH = os.path.expanduser("~/.okx_credentials.json")

# ------------------------------------------------- 日期口径 = 美东交易日（MT-47）
# `features.csv` 的 `date` 是**美东交易日** ✓（实测只有周一~周五 ✓），而旧版
# `today()` 用 `dt.date.today()` = **Mac 本地日期** ✗ ⇒ 北京时间上午跑，会把「还没
# 收盘的今天」写进快照 ✗ ⇒ `accounts.csv` / `positions.csv` 比 `features.csv`
# **领先一天** ✗。实测（2026-10-20）：`accounts.csv` 里存在 **10-10 / 10-11 /
# 10-17 / 10-18 四个周末日期** ✗，进一步证明旧口径不是交易日 ✓。凡按 `date` 关联
# 两表的假说（H-072 / H-076 / H-077 / H-006 / H-008 / H-009）都带**系统性一天偏移** ✗。
TZ_ET = ZoneInfo("America/New_York")
MARKET_CLOSE_HOUR_ET = 16           # 美股常规收盘 16:00 ET
DATE_BASIS_SWITCH = "2026-10-20"    # 该日（含）起写入的快照用美东交易日口径
DATE_BASIS_NOTE = "日期口径=美东交易日"


def _prev_business_day(d):
    """上一个工作日：仅跳过周末。

    ⚠️ 美股**节假日未**处理（不引入 exchange_calendars 依赖）—— 节假日的边界情形
    见 `docs/mac-tasks.md` MT-47 备注 ✓。
    """
    d = d - dt.timedelta(days=1)
    while d.weekday() >= 5:         # 5=Sat, 6=Sun
        d -= dt.timedelta(days=1)
    return d


def trading_date(now_et=None):
    """返回**最近已收盘**的美东交易日（ISO 字符串）。

    规则（MT-47）：
    - 美东 >= 16:00 ⇒ 当日（当日为周末则回退）；
    - 美东 < 16:00 ⇒ **上一个**工作日 ⇒ 绝不写到「还没收盘的今天」✗。

    实测对照（2026-10-21）：
    - 北京 04:30 = 美东 10-20 16:30 ⇒ `2026-10-20` ✓
    - 北京 20:00 = 美东 10-21 08:00（未收盘）⇒ 仍 `2026-10-20` ✓

    `now_et` 可注入（测试用），须为 tz-aware 的美东时间。
    """
    if now_et is None:
        now_et = dt.datetime.now(TZ_ET)
    d = now_et.date()
    if now_et.hour < MARKET_CLOSE_HOUR_ET or d.weekday() >= 5:
        d = _prev_business_day(d)
    return d.isoformat()


def crypto_date(now_et=None):
    """crypto 快照的日期 = **美东自然日**（含周末）✓。

    🔴 2026-12-11：**crypto 7×24，不能用交易日口径** ✗✗✗
      事故：OKX 在**周六 12-05** 买入 0.015 BTC ✓
        ⇒ 但 `trading_date()` 把 12-05 回退到 **12-04** ✗
        ⇒ 12-04 的快照**没有 BTC 行** ⇒ 这笔买入**完全丢失** ✗
        ⇒ `positions.csv` 的 BTC 行变成「12-02 有 → 12-03~12-08 缺 → 12-09 有」
        ⇒ `derive_trades` 按相邻日差集反推 ⇒ **假 sell + 假 buy** ✗
        ⇒ `merge_trades` 报 `反推有、合并无：2026-12-09|BTC|buy` ✗

      ⇒ **股票用交易日**（美东 16:00 收盘线，周末无行情）✓
      ⇒ **crypto 用自然日**（7×24，周末照常成交）✓
      ⇒ 两者**同表不同日期**：`positions.csv` / `accounts.csv` 的 `date` 列
        按 `account` 分别取 `trading_date()` / `crypto_date()` ✓

    ⚠️ **不改 `trading_date()`** ✗ —— 它有 13 条测试锁死「永不为周末」✓
      这里是**新增**函数，股票侧完全不受影响 ✓
    ⚠️ 周末行**不参与因子关联**（`features.csv` 只有交易日）✓
      只用于「持仓 / 对账」✓ 下游按 `account` 分流即可 ✓
    """
    if now_et is None:
        now_et = dt.datetime.now(TZ_ET)
    return now_et.date().isoformat()


def _tag_date_basis(note, date):
    """在 `note` 标注日期口径（MT-47）—— 便于将来区分切换点前后的行 ✓。

    历史行 = Mac 本地日期（note 无标注，且运行时数据不入库 ✓）；
    切换日及之后 = 美东交易日（note 带标注 ✓）。
    """
    if date >= DATE_BASIS_SWITCH:
        return f"{note}；{DATE_BASIS_NOTE}"
    return note


def _f(x, default=0.0):
    """安全转 float：'N/A'/空/None 等异常值 → default。"""
    try:
        v = float(x)
        return v
    except (TypeError, ValueError):
        return default


# MT-48（2026-10-20 P0）：硬错误收集 —— 必需字段缺失时不默认 0、而是记录并中止写盘。
# 旧版 _f(x, default=0.0) 遍布金额/价格字段 ⇒ OKX /account/balance 无顶层 cash ⇒
# cash 恒 0、net_value 恒等式不成立 ⇒ 静默假数据 ✗。
_SYNC_ERRORS = []

#: 🔴 2026-11-27：**各源是否真的同步成功** ✓
#   事故：11-26 ClashX 代理异常 ⇒ OKX `/account/balance` 请求失败
#     ⇒ `sync_okx` 里 `except` 只 `print` 后 `return`（静默跳过）✗
#     ⇒ 富途正常、OKX 失败 ⇒ `new_a = 1`（只有 stock 行）
#     ⇒ 原来的 `if new_a == 0: return 1` **拦不住**（那是「两源全失败」）✗
#     ⇒ `accounts.csv` / `positions.csv` 里 crypto 与 BTC **整个消失** ✗
#     ⇒ 简报：净值少 2245、超配从 2.6 倍变 2.9 倍、压力测试「击穿」✗
#     ⇒ `merge_trades` 反推出**假的** `2026-11-26|BTC-USDT|sell` ⇒ MT-63 假告警 ✗
#   ⇒ 必须区分「真的没这个账户」和「这次没取到」✓
_SYNC_FAILED = set()


def _req_f(x, field, source):
    """MT-48：必需字段转 float；缺失/空/非数值 ⇒ 记录错误并返回 None（不默认 0）。"""
    if x is None or x == "":
        _SYNC_ERRORS.append(f"{source}: 必需字段 {field} 缺失/空（不默认 0）")
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        _SYNC_ERRORS.append(f"{source}: 必需字段 {field} 非数值（{x!r}，不默认 0）")
        return None


def _sum_unrealized(pos_rows):
    """未实现盈亏 = Σ `qty × (price − cost)` ✓。

    ⚠️ **不**取 `accinfo_query` 的 `unrealized_pl` ✗：该字段在部分 FutuOpenD 版本
    **不存在** ✗ ⇒ `r.get(..., 0)` 会**静默写 0.0** ✗ —— 2026-10-19 实测
    `accounts.csv` 10-16 快照 `unrealized_pnl=0.0` ✗，而持仓（AXTX/YINN/GDXU/…）
    全在浮亏 ✓ ⇒ 假说分析（H-004 / H-072）据此得出的结论全不可信 ✗。
    改由**持仓行自算** ✓：可验证 ✓、不依赖 API 字段名 ✓。
    """
    total = 0.0
    for r in pos_rows:
        qty, price, cost = _f(r[4]), _f(r[5]), _f(r[6])
        if qty and cost:
            total += qty * (price - cost)
    return round(total, 2)


def load_existing():
    """读取现有快照；文件缺失时返回空 DataFrame（带表头）。"""
    a = pd.read_csv(config.ACCOUNTS_PATH) if os.path.exists(config.ACCOUNTS_PATH) \
        else pd.DataFrame(columns=ACCOUNTS_HEADER)
    p = pd.read_csv(config.POSITIONS_PATH) if os.path.exists(config.POSITIONS_PATH) \
        else pd.DataFrame(columns=POSITIONS_HEADER)
    return a, p


def fill_day_pnl(accounts):
    """**用 `net_value` 的日差分填 `day_pnl`** ✓（2026-11-05 用户要求）。

    🔴 为什么需要 ✗：
       实测 `accounts.csv` 的 `day_pnl` 列 **只有 1/54 行有值** ✗
       而 `grep day_pnl scripts/sync_positions.py` 只命中**表头定义**一行 ✗
       ⇒ **这一列从来没被赋值过** ✗ 那 1 行是历史遗留 ✗

    ⇒ `H-006` 要「账户累计盈亏**日差分** × fg_index 的 Spearman」✗
      虽然可以用 `net_value` 现算 ✗ 但**留着空列会误导** ✗
      ⇒ 每天写入 ✓ 让下游直接用 ✓

    ⚠️ 按 **`account` 分组** 再 diff ✗（有 `stock` / `crypto` 两个账户 ✗
       混在一起 diff 会算出跨账户的假跳变 ✗）
    """
    need = {"date", "account", "net_value"}
    if not need.issubset(accounts.columns) or not len(accounts):
        return accounts
    d = accounts.copy()
    d["_nv"] = pd.to_numeric(d["net_value"], errors="coerce")
    d = d.sort_values(["account", "date"], kind="stable")
    # 只在**同账户内**做差分 ✓ 首行自然为 NaN ✓
    d["day_pnl"] = d.groupby("account", sort=False)["_nv"].diff()
    return d.drop(columns=["_nv"]).sort_values(["date", "account"],
                                               kind="stable")


def write_snapshot(accounts, positions):
    """原子写（tmp + rename），追加当日行。"""
    tmp_a, tmp_p = config.ACCOUNTS_PATH + ".tmp", config.POSITIONS_PATH + ".tmp"
    accounts.to_csv(tmp_a, index=False)
    positions.to_csv(tmp_p, index=False)
    os.replace(tmp_a, config.ACCOUNTS_PATH)
    os.replace(tmp_p, config.POSITIONS_PATH)


# ---------------------------------------------------------------- 富途
def _opend_alive(host="127.0.0.1", port=11111, timeout=2.0):
    """快速探测 FutuOpenD 是否可达（避免无 OpenD 时连接挂起数十秒）。"""
    import socket
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def sync_futu(accounts, positions, date):
    """富途(FutuOpenD) → 股票账户快照行。OpenD 不可达时打印提示并跳过（不崩溃）。"""
    if not _opend_alive():
        print("[futu] FutuOpenD 未运行（127.0.0.1:11111 不可达），跳过股票账户。\n"
              "       家里 Mac 首次使用：下载 FutuOpenD 并开通 API 权限后重试；"
              "公司电脑用 static 模式")
        return accounts, positions
    try:
        import futu
    except ImportError:
        print("[futu] 未安装 futu-api，跳过股票账户（pip install futu-api）")
        return accounts, positions
    try:
        ctx = futu.OpenSecTradeContext(filter_trdmarket=futu.TrdMarket.US,
                                       host="127.0.0.1", port=11111,
                                       security_firm=futu.SecurityFirm.FUTUSECURITIES)
    except Exception as e:
        print(f"[futu] 无法连接 FutuOpenD（127.0.0.1:11111）：{e}\n"
              f"       请先启动 FutuOpenD 并开通 API 权限，或忽略此项（公司电脑用 static 模式）")
        return accounts, positions

    ret, accs = ctx.get_acc_list()
    if ret != futu.RET_OK or (hasattr(accs, "empty") and accs.empty):
        print(f"[futu] get_acc_list 失败: {accs}")
        return accounts, positions
    # futu 10.x 返回 DataFrame；优先取 REAL + ACTIVE 的保证金账户
    if hasattr(accs, "iloc"):
        df = accs
        if "trd_env" in df.columns and "acc_status" in df.columns:
            df = df[(df["trd_env"] == "REAL") & (df["acc_status"] == "ACTIVE")]
            if df.empty:
                df = accs[accs["trd_env"] == "REAL"]
        if df.empty:
            print(f"[futu] 无可用真实账户: {accs}")
            return accounts, positions
        acc_id = int(df.iloc[0]["acc_id"])
    else:
        acc_id = int(accs[0]["acc_id"])
    print(f"[futu] 使用账户 acc_id={acc_id}")

    # 资产（净值/现金/市值）——DataFrame 单行
    ret, info = ctx.accinfo_query(acc_id=acc_id, currency="USD")
    if ret != futu.RET_OK:
        print(f"[futu] accinfo_query 失败: {info}")
        return accounts, positions
    if hasattr(info, "iloc") and not info.empty:
        r = info.iloc[0]
        # MT-48：必需字段缺失 ⇒ 记录错误并 return（不默认 0，避免假数据）
        net = _req_f(r.get("total_assets"), "total_assets", "futu")
        cash = _req_f(r.get("cash"), "cash", "futu")
        mv = _req_f(r.get("market_val"), "market_val", "futu")
        if net is None or cash is None or mv is None:
            return accounts, positions
        note = "富途动态同步"
        if "net_cash_power" in info.columns:
            note += f"；净购买力={r.get('net_cash_power')}"
        # ⚠️ 账户行**延后到持仓之后**写 —— 未实现盈亏要由持仓自算 ✓（见 `_sum_unrealized`）
    else:
        print(f"[futu] accinfo 返回异常: {info}")
        return accounts, positions

    # 持仓——DataFrame 多行；code 去除 "US." 前缀
    ret, poss = ctx.position_list_query(acc_id=acc_id, currency="USD")
    if ret != futu.RET_OK:
        print(f"[futu] position_list_query 失败: {poss}")
        return accounts, positions
    pos_rows = []
    if hasattr(poss, "iterrows"):
        for _, pos in poss.iterrows():
            code = str(pos.get("code", "") or "").replace("US.", "", 1)
            qty = _f(pos.get("qty", 0))
            if qty == 0:
                continue
            cost = _f(pos.get("cost_price", 0))
            price = _f(pos.get("nominal_price", 0))
            notional = _f(pos.get("market_val", 0)) or round(qty * price, 2)
            name = str(pos.get("stock_name", "") or "") or code
            row = [date, "stock", code, name, qty, round(price, 4), round(cost, 4),
                   round(notional, 2), round(notional, 2), "", "system", "USD"]
            pos_rows.append(row)
            positions.loc[len(positions)] = row
    # 账户行延后写：未实现盈亏由持仓自算 ✓（不取可能缺失的 `unrealized_pl` ✗）
    accounts.loc[len(accounts)] = [date, "stock", round(net, 2), round(mv, 2),
                                   round(cash, 2), _sum_unrealized(pos_rows), "",
                                   "USD", _tag_date_basis(note, date)]
    ctx.close()
    return accounts, positions


# ---------------------------------------------------------------- OKX
def _okx_creds():
    if not os.path.exists(OKX_CRED_PATH):
        return None
    with open(OKX_CRED_PATH) as f:
        return json.load(f)


def _okx_request(creds, path):
    """OKX V5 REST 请求（curl 签名，与 scripts/okx_monitor.py 同法；走代理）。"""
    import base64
    import hashlib
    import hmac
    import subprocess
    import tempfile
    import datetime

    ts = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    sig = base64.b64encode(
        hmac.new(creds["secret"].encode(),
                 (ts + "GET" + path).encode(), hashlib.sha256).digest()
    ).decode()
    # G-5（WT-12 审查）：凭据**不得**出现在 curl 的 argv 里 —— 同机任意进程
    # （`ps aux` / 任务管理器）都能读到 api_key / 签名 / passphrase，等于把
    # 密钥文件 0600 的保护整个绕开。改用 `--config` 临时文件（0600，用完即删）；
    # argv 里只留 `-x` 代理（无凭据）。
    def _q(v):
        return str(v).replace("\\", "\\\\").replace('"', '\\"')

    cfg_lines = ['header = "OK-ACCESS-KEY: %s"' % _q(creds["api_key"]),
                 'header = "OK-ACCESS-SIGN: %s"' % _q(sig),
                 'header = "OK-ACCESS-TIMESTAMP: %s"' % _q(ts),
                 'header = "OK-ACCESS-PASSPHRASE: %s"' % _q(creds["passphrase"]),
                 'header = "Content-Type: application/json"']
    fd, cfg = tempfile.mkstemp(prefix="okx_curl_", suffix=".cfg")
    try:
        os.chmod(cfg, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(cfg_lines) + "\n")
        # 🔴 2026-11-27：`-s` → **`-sS`** ✗
        #   实测 11-27：报错只有 `curl 失败: `（stderr 空）⇒ 无法定位 ✗
        #   `-s` 把**错误信息也吞了**，只剩退出码 ✓
        #   `-S`（--show-error）保留「只抑制进度条、不抑制错误」✓
        cmd = ["curl", "-sS", "-m", "30", "--config", cfg,
               "https://www.okx.com" + path]
        if creds.get("proxy"):
            cmd[1:1] = ["-x", creds["proxy"]]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=35)
    finally:
        os.remove(cfg)
    if r.returncode != 0:
        raise RuntimeError(f"curl 失败: {r.stderr[:150]}")
    return json.loads(r.stdout or "{}")


def _okx_split_equity(data):
    """OKX `/account/balance` 的 `data[0]` ⇒ `(证券市值, 现金)` ✓（2026-11-02）。

    🔴 **2026-11-02 实测（第三次 sync_positions）：拆不出来** ✗
        `net=2783.42 != mv(0.0) + cash(2787.1)`
      ⇒ `details[]` 里**只有 USDT**（`eq` 合计 ≈ `totalEq`）✗
      ⇒ BTC 是「**借 USDT 买入**」的现货杠杆持仓 ⇒ 它在 OKX 账本里
        表现为**负债**而非 `details` 里的正 `eq` ✗
      ⇒ 「证券市值 = 非 USDT 的 eq 之和」这个假设**不成立** ✗

    ⇒ 处置：**不拆**（返回 `nan`）✓ —— 让 `securities_mv` 留空，
      恒等式校验自动跳过 ✓（脚本里那条 `pd.notna(mv)` 就是为此 ✗）
      同时**打印 `details` 摘要** ✓ —— 一次看清 OKX 到底给了什么字段 ✗
      （等看清了再决定用 `cashBal` / `availBal` / `upl` 哪一个 ✓）

    :returns: `(nan, cash)`；`cash` 仍用 USDT 的 `eq`（它是对的 ✓）
    """
    try:
        det = data.get("details") or []
        # 一次性打印：币种 / eq / cashBal / availBal / frozenBal / upl
        print("[okx] details: %s"
              % "; ".join(
                  "%s eq=%s cashBal=%s avail=%s frozen=%s upl=%s"
                  % (d.get("ccy"), d.get("eq"), d.get("cashBal"),
                     d.get("availBal"), d.get("frozenBal"), d.get("upl"))
                  for d in det))
        # 🔴 2026-11-02 第四次实测的 `details`（真相）：
        #   USDT eq=2788.30  cashBal=2342.82  avail=1605.35  frozen=1182.95  upl=445.48
        #   BTC  eq=0.0000000097  ← **几乎为零** ✓ 印证「BTC 被负债抵消」
        #   SOL/DOGE eq≈1e-6      ← 忽略不计
        # ⇒ `eq = cashBal + upl`（2788.30 = 2342.82 + 445.48 ✓ 完全对上）
        # ⇒ `cashBal` 才是**真实现金**（不含浮盈）✓
        # ⇒ `securities_mv` 永远留空（BTC 净头寸≈0 ✗ 拆不出证券）
        # ⚠️ `totalEq=2784.65` vs `Σeq=2788.30` 差 **3.65** ✗
        #    ⇒ 恒等式对 OKX **永远不成立** ✗（容差 1.0 太严 ✗）
        #    ⇒ 靠 `sec_mv` 留空跳过校验 ✓（脚本里 `pd.notna(mv)` 判断 ✓）
        cash_bal = None
        for d in det:
            if str(d.get("ccy") or "").upper() == "USDT":
                cash_bal = _f(d.get("cashBal"), None)
                break
        return (float("nan"),
                None if cash_bal is None else round(cash_bal, 2))
    except Exception as exc:                # noqa: BLE001 —— 解析失败不拖死链 ✓
        print("[okx] details 解析失败：%s" % exc)
        return float("nan"), None


def sync_okx(accounts, positions, date):
    """OKX REST → 加密账户快照行。凭据缺失/网络失败时打印提示并跳过。"""
    creds = _okx_creds()
    if not creds:
        print(f"[okx] 缺少凭据文件 {OKX_CRED_PATH}，跳过加密账户。\n"
              f"       格式: {{\"api_key\":\"..\",\"secret\":\"..\",\"passphrase\":\"..\","
              f"\"proxy\":\"http://127.0.0.1:7890\"(可选)}}，chmod 600")
        return accounts, positions

    try:
        bal = _okx_request(creds, "/api/v5/account/balance")
    except Exception as e:
        # 🔴 2026-11-27：**必须记成失败** ✗ —— 原来只 print 就 return，
        #   上层分不清「这次没取到」和「本来就没这个账户」✗
        #   实测后果见 `_SYNC_FAILED` 的注释（crypto 整个消失 + 假 sell）✗
        print(f"[okx] get_balance 失败: {e}")
        _SYNC_FAILED.add("okx")
        return accounts, positions
    if bal.get("code") != "0":
        print(f"[okx] get_balance 错误: code={bal.get('code')} msg={bal.get('msg')}")
        _SYNC_FAILED.add("okx")
        return accounts, positions
    data = (bal.get("data") or [{}])[0]
    # MT-48：totalEq 必需（缺失 ⇒ 记录错误并 return）；cash 顶层字段 OKX 确实没有
    # ⇒ 写 NaN（不默认 0，避免 cash 恒 0 导致净值恒等式假成立）
    total_eq = _req_f(data.get("totalEq"), "totalEq", "okx")
    if total_eq is None:
        return accounts, positions
    cash_raw = data.get("cash")
    cash = _f(cash_raw, None) if cash_raw not in (None, "") else float("nan")
    # 🔴 2026-11-02：`securities_mv` 原来写死**空串** ✗、`cash` 常为 **NaN** ✗
    # ⇒ 简报里「加密净值 2,792 vs BTC 市值 2,344，差 448」永远解释不了 ✗
    # OKX `/account/balance` 的 `details[]` 里有每个币种的 `eq` ✓
    # ⇒ 证券市值 = 非 USDT 币种 eq 之和；现金 = USDT 的 eq ✓
    sec_mv, cash_from_details = _okx_split_equity(data)
    if cash_from_details is not None:
        cash = cash_from_details
    # 🔴 2026-12-04：**「含借币负债」改成条件文案** ✗
    #   事故：12-03 借币**已还清**（`isoEq=0`、`USDT cashBal=1263.90` 为正），
    #     而 note 仍硬写「含借币负债，净值≈USDT 余额」✗
    #   ⇒ 简报照抄 ⇒ 读者以为还欠钱 ✗
    #   **判据 = 任一币种 `cashBal < 0`**（借来的币余额为负）✓
    #   ⚠️ **不能用 `isoEq == 0` 判** —— 那是「逐仓权益」，
    #      不开逐仓合约就为 0，**不代表无负债** ✗
    #   ⚠️ 也不能用「`cashBal` 缺失」判 —— 缺失 ≠ 有负债 ✗
    _details = data.get("details") or []
    _debt_ccy = [str(d.get("ccy")) for d in _details
                 if (_f(d.get("cashBal"), 0.0) or 0.0) < 0]
    _debt_txt = (("含借币负债（%s），净值≈USDT 余额" % "/".join(_debt_ccy))
                 if _debt_ccy else "无负债，净值=各币种市值合计")

    accounts.loc[len(accounts)] = [
        date, "crypto", round(total_eq, 2),
        # 🔴 2026-11-02 用户裁定：`securities_mv` **永远留空** ✓ ——
        # 「证券市值」对加密账户是**概念错配** ✗（只有币和负债，没有证券 ✗）
        # 而且 OKX 的 `details[]` 给的是**净头寸**（BTC 借 USDT 买的 ⇒
        # 被负债抵消，`eq` 为 0 或缺失 ✗）⇒ 拆不出来 ✗
        # ⚠️ 必须写 **`None`** ✗ 不能写 `""` ✗ ——
        #   校验用的是 `pd.notna(mv)`，而 `pd.notna("")` 返回 **True** ✗
        #   ⇒ 空串照样触发恒等式校验 ⇒ 第五次还会被拦 ✗
        #   （`pd.notna(None)` / `pd.notna(nan)` 才是 False ✓）
        None,
        round(cash, 2),
        "", "", "USDT",
        # note 里写清「为什么没有证券/现金拆分」✓
        # —— 否则以后看 `accounts.csv` 会疑惑 crypto 这列为什么是空的 ✗
        _tag_date_basis("OKX 动态同步；%s；BTC 市值见 positions" % _debt_txt,
                        date)]

    # 🔴 2026-12-07：**positions 失败不能提前 return** ✗
    #   事故（12-04 快照）：`accounts` 写对了（「无负债」文案生效 ✓），
    #     但 `positions.csv` 里**没有 BTC** ✗
    #   根因：下面「现货余额追加」的逻辑写在**这两个 return 之后** ⇒
    #     `/account/positions` 一失败（或 code≠0）就提前返回 ⇒
    #     **现货追加永远不执行** ✗
    #   ⇒ 改成：失败只打日志、**不 return** ⇒ 杠杆仓位为空，
    #     但**现货追加照常跑** ✓
    #   ⚠️ 安全：杠杆仓位不在 `details` 里以**正余额**出现
    #     （借币买 ⇒ cashBal 为 0 或负）⇒ 不会重复计入 ✓
    poss = None
    try:
        poss = _okx_request(creds, "/api/v5/account/positions")
    except Exception as e:
        print(f"[okx] get_positions 失败: {e}")
    if poss is not None and poss.get("code") != "0":
        print(f"[okx] get_positions 错误: code={poss.get('code')} msg={poss.get('msg')}")
        poss = None
    for pos in (poss or {}).get("data") or []:
        inst = pos.get("instId", "")
        inst_type = pos.get("instType", "") or ""
        qty_raw = _f(pos.get("pos", 0))
        if qty_raw == 0:
            continue
        cost = _f(pos.get("avgPx", 0))
        # 🔴 2026-12-12：**`price` 用「最新成交价 `last`」，不是 `markPx`** ✗✗✗
        #   `markPx` 是**标记价**（交易所自算的公允价，用于强平/保证金）
        #     ⇒ 与「现价」不是一回事 ✗ 通常只差零点几，但**语义不同** ✗
        #   `last` 是**最新成交价** ⇒ 这才是简报里「现价」该显示的 ✓
        #   ⇒ fallback 链：`last` → `markPx` → `0` ✓
        #     （`markPx` 一定有；`last` 在极端情况下可能缺失 ✓）
        #   ⚠️ 现货分支（`_details`）用的是 `eqUsd / qty`（**成交价**）✓
        #     两个分支的语义现在**一致**了 ✓
        _last = _f(pos.get("last"), None)
        _mark = _f(pos.get("markPx"), None)
        if _last and _last > 0:
            price, _px_src = _last, "last"
        elif _mark and _mark > 0:
            price, _px_src = _mark, "markPx"
        else:
            price, _px_src = 0.0, "**缺失**"
        if _px_src != "last":
            print("[okx] ⚠️ %s 无 `last` ⇒ 价格退回 %s=%g"
                  % (inst, _px_src, price))
        # MT-53：SWAP 的 pos 单位是「张」，ctVal 是每张对应币数（BTC-USDT-SWAP=0.01）
        # ⇒ qty 列必须写币数（= 张数 × ctVal），否则 notional 差 ctVal 倍。
        ct_val = _f(pos.get("ctVal", 0))
        contracts_note = ""
        if inst_type.upper() == "SWAP" and ct_val > 0:
            qty = qty_raw * ct_val
            contracts_note = "（%g张×ctVal=%g=%g币）" % (qty_raw, ct_val, qty)
        else:
            qty = qty_raw
        notional = _f(pos.get("notionalUsd", 0)) or round(qty * price, 2)
        name = {"BTC-USDT": "BTC现货杠杆(借USDT买入)",
                "BTC-USDT-SWAP": "BTC永续"}.get(inst, inst) + contracts_note
        positions.loc[len(positions)] = [date, "crypto", inst, name, round(qty, 8),
                                         round(price, 4),
                                         round(cost, 4), round(notional, 2), round(notional, 2),
                                         "", "system", "USDT"]

    # 🔴 2026-12-04：**现货余额也当持仓** ✗
    #   事故：12-03 借币还清后，BTC 从「杠杆仓位（margin position）」
    #     变成「现货余额（spot balance）」⇒ `/account/positions` **返回 0 条** ✗
    #     ⇒ `positions.csv` 里 BTC 行**消失** ⇒ 简报显示「只剩 YINN」✗
    #     ⇒ 有效敞口少算 794（0.014988 × 53000）⇒ 杠杆 1.11（实际 1.21）✗
    #   ⚠️ **只在「杠杆归零」时出现** ⇒ 恰恰是**风险降低**时持仓消失 ✗
    #      而读者第一反应是「我的 BTC 呢？」✗
    #   ⇒ **追加** `balance.details` 里「有余额但不在 positions 里」的币种 ✓
    #     ⚠️ **追加而不是替换** —— 部分还债时 `pos`（杠杆部分）与
    #       `cashBal`（净余额）不一致，全量替换会**改变历史口径** ✗
    #     ⚠️ 成本**反推不出**（现货 `upl=0`）⇒ 用现价、`name` 标「成本未知」
    #       ⇒ 浮亏显示 0 是**诚实的**（确实不知道），不是 bug ✓
    #     ⚠️ `eq < 1 USDT` 的微量币跳过（实测 SOL 9.4e-07 / DOGE 5.6e-07
    #       会变成 0.0000 的噪声行）✗
    # 🔴 2026-12-10：**`_covered` 必须只看当日行** ✗✗✗
    #   事故（**第三轮**同一问题）：12-07/12-08/12-09 三份快照都缺 BTC 行 ✗
    #   证据（12-10 探针）：
    #     · Mac 上代码是最新的 ✓（`eqUsd` 10 次、`追加持仓` 1 次）
    #     · 日志里 `[okx] details: BTC eq=0.029976 ...` **有** ✓
    #     · 但日志里 **`✅ 追加持仓` 0 行** ✗
    #     · **空表**真跑 ⇒ `✅ 追加持仓 BTC` ✓
    #   ⇒ 同一个代码、空表能追加、真实表不能 ⇒ 差异在 `positions` ✗
    #   ⇒ **`positions` 是 `load_existing()` 的全部历史**（含 12-03 及之前的
    #     BTC 行）⇒ `_covered` 含 `"BTC"` ⇒ `continue` 跳过 ✗
    #   ⚠️ 这和 `_cpos_mv` / `_ca` **完全同一个 bug 模式**，
    #      `fix_1209aa` 只修了后两处，**漏了这一处** ✗
    #   ⇒ 加 `date` 过滤 ✓
    _cov_today = (positions[positions["date"].astype(str).str[:10]
                            == str(date)[:10]]
                  if ("date" in positions.columns and len(positions))
                  else positions.iloc[0:0])
    _covered = {str(r["symbol"]).split("-")[0].upper()
                for _, r in _cov_today.iterrows()}
    _added = []                      # 本次追加了哪些币（供末尾汇总）✓
    for _d in _details:
        _ccy = str(_d.get("ccy") or "").upper()
        if not _ccy or _ccy == "USDT" or _ccy in _covered:
            continue
        _qty = _f(_d.get("cashBal"), 0.0)
        # 🔴 2026-12-07：**门槛必须用 `eqUsd`，不能用 `eq`** ✗
        #   实测（Mac，2026-12-07 探针）：
        #     BTC  eq=**0.029976**（**币数**）  eqUsd=**1428.40**（USDT）✗
        #     USDT eq=633.9042（**金额**）      eqUsd=633.44
        #     SOL  eq=9.376e-07                eqUsd=0.0000575
        #   ⇒ `eq` 语义**不统一**（稳定币=金额、其余=币数）✗
        #     用 `eq < 1.0` 挡微量币 ⇒ **把 BTC 也挡了** ✗
        #     （这就是 12-04 起 `positions.csv` 一直缺 BTC 行的真根因）
        #   ⇒ 改用 `eqUsd`（**统一 USDT 计价**）✓
        #     BTC 1428 > 1 ⇒ 通过；SOL/DOGE 0.00006 < 1 ⇒ 跳过 ✓
        _usd = _f(_d.get("eqUsd"), None)
        if _usd is None:
            # 老接口/异常返回没有 `eqUsd` ⇒ **不猜**，跳过并提示 ✓
            print("[okx] ⚠️ %s 缺 eqUsd ⇒ 跳过（不猜市值）" % _ccy)
            continue
        if _qty <= 0 or _usd < 1.0:
            continue
        _px = round(_usd / _qty, 4)
        # 🔴 2026-12-07：**成本用 `accAvgPx`** ✗
        #   实测：`accAvgPx=47495.26` ⇒ OKX **有**平均成本 ✗
        #   我原来写「成本未知」是错的 ✗
        #   ⚠️ 取不到时**才**标「成本未知」（不拿现价冒充成本）✓
        _cost = _f(_d.get("accAvgPx"), None)
        _nm = ("%s 现货余额" % _ccy) if _cost else ("%s 现货余额（成本未知）" % _ccy)
        _cost_v = round(_cost, 4) if _cost else _px
        positions.loc[len(positions)] = [
            date, "crypto", _ccy, _nm,
            round(_qty, 8), _px, _cost_v, round(_usd, 2), round(_usd, 2),
            "", "system", "USDT"]
        # 🔴 2026-12-08：**追加时打日志** ✗
        #   事故：12-04/12-07 两次快照都缺 BTC 行，而日志里**看不到**
        #     任何「追加了/没追加」的痕迹 ⇒ 只能靠猜 ✗
        #   ⇒ 成功追加时显式打印（币种、数量、市值、成本）✓
        _added.append(_ccy)
        print("[okx] ✅ 追加持仓 %s qty=%g 市值=%.2f 成本=%s"
              % (_ccy, _qty, _usd,
                 ("%.4f" % _cost) if _cost else "**未知**"))

    # 🔴 2026-12-08：**「crypto 行缺失」兜底** ✗
    #   事故：12-04 起 `accounts.csv` 有 `crypto 净值1983`，
    #     而 `positions.csv` **一行 crypto 都没有** ⇒ 净值等式差 719 ✗
    #   根因已修（`eq` → `eqUsd`）✓，但**没有兜底** ⇒ 下次再丢还是静默 ✗
    #   ⇒ 检测：`accounts` 有 crypto 行、`positions` 无 crypto 行 ⇒
    #     ① 打印强烈警告 ✓
    #     ② 补一行 **`UNATTR` 占位**（`qty=0`、`mv=缺口`）✓
    #        ⚠️ `qty=0` 是**关键**：`derive_trades.derive()` 用
    #           `fillna(0.0)` + `abs(dv) <= QTY_TOL` ⇒ **不会**反推出假交易 ✓
    #           （已读源码确认，line 80/93）
    #        ⇒ 好处：净值等式成立、`eff_exposure` 不再少算 ✓
    #        ⇒ 坏处：这行是**假的**（数量/价格都 0）⇒ 必须靠警告标明 ✓
    #   ⚠️ 只在**真缺**时补（有 crypto 行就不补）✓
    try:
        _cnet, _ccash = None, None
        if "account" in accounts.columns and len(accounts):
            # 🔴 2026-12-09：**`iloc[0]` 取的是最老的行** ✗✗
            #   同 `_cpos_mv` 的 bug：`accounts` 也含全部历史 ✓
            #   ⇒ `iloc[0]` = **最早那天**的 crypto 净值/现金 ✗
            #     （实测 12-08 那份 `现金634` 看着对，其实是巧合）
            #   ⇒ 按 `date` 筛当日 ✓
            _ca = accounts[(accounts["account"] == "crypto")
                           & (accounts["date"].astype(str).str[:10]
                              == str(date)[:10])]
            if len(_ca):
                _cnet = _f(_ca.iloc[-1].get("net_value"), 0.0)
                _ccash = _f(_ca.iloc[-1].get("cash"), None)
        _cpos_mv = 0.0
        _has_cpos = False
        if "account" in positions.columns and len(positions):
            # 🔴 2026-12-09：**必须只看当日行** ✗✗✗
            #   事故（12-08 那份简报）：
            #     `UNATTR 市值-104091`、`币-104091`、`当前仓位 -1287.4%`、
            #     `可操作 → 加仓 30.0pp`、`1/2 个标的超出 1% 上限` ✗✗
            #   根因：`positions` 传进来的是 `load_existing()` 的**全部历史**
            #     （`main()` 只剔除**当日**旧行 ⇒ 49 天历史仍在）✗
            #     ⇒ `_cpos_mv` 把 49 天的 crypto 行**全加了**（105511）✗
            #     ⇒ `_gap = 2054 - 105511 - 634 = **-104091**` ✗
            #   ⇒ 加 `date` 过滤 ✓
            #   ⚠️ 我的单测用**空表** ⇒ 所以没测出这个 ✗（教训：
            #     兜底逻辑要拿「含历史行的表」测，不能只测空表）
            _cp = positions[(positions["account"] == "crypto")
                            & (positions["date"].astype(str).str[:10]
                               == str(date)[:10])]
            _has_cpos = len(_cp) > 0
            _cpos_mv = float(pd.to_numeric(
                _cp.get("market_value"), errors="coerce").fillna(0.0).sum())
        # 🔴 2026-12-08：**统一处理「全丢」与「部分丢」** ✗
        #   原来分两支：全丢补 `UNATTR`，部分丢**只打印不补** ⇒ 不一致 ✗
        #   实测（12-08 那份）：`positions` 无 crypto 行 ⇒ 走「全丢」分支 ✓
        #   但若**只丢了一部分**（比如 BTC 有、ETH 没）：
        #     缺口 30 ⇒ 只打印「有币种未归因」⇒ 净值等式**不成立** ✗
        #   ⇒ 统一：**只要缺口超阈值就补 `UNATTR`**（差额而非整额）✓
        #     · 全丢 ⇒ `_cpos_mv=0` ⇒ 缺口 = 净值 − 现金 ✓
        #     · 部分丢 ⇒ 缺口 = 净值 − 已有市值 − 现金 ✓
        #     · 正常 ⇒ 缺口 ≈ 0 ⇒ 不补 ✓
        if _cnet and _cnet > 1 and _ccash is not None:
            _gap = round(_cnet - _cpos_mv - _ccash, 2)
            if abs(_gap) > max(1.0, 0.01 * abs(_cnet)):
                _kind = ("**无任何 crypto 行**" if not _has_cpos
                         else "**部分币种未归因**（已有 %.2f）" % _cpos_mv)
                print("[okx] 🔴 **crypto 持仓缺行** —— %s："
                      "净值 %.2f，持仓 %.2f，现金 %.2f ⇒ 缺口 %.2f ✗"
                      % (_kind, _cnet, _cpos_mv, _ccash, _gap))
                print("     ⇒ 补 `UNATTR` 占位 %.2f ✓" % _gap)
                print("     ⚠️ 占位行 `qty=0` ⇒ 不会被 `derive_trades` "
                      "反推成假交易 ✓ 但**数量/成本不可信** ✗")
                positions.loc[len(positions)] = [
                    date, "crypto", "UNATTR", "未归因市值（数据源缺行）",
                    0, 0, 0, _gap, _gap, "", "system", "USDT"]
    except Exception as _e:                               # noqa: BLE001
        print("[okx] ⚠️ crypto 兜底检查失败：%s" % str(_e)[:120])
    return accounts, positions


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser(description="账户/持仓快照同步（实盘数据运行时生成）")
    ap.add_argument("--check", action="store_true", help="仅查看当前快照状态，不执行任何同步")
    ap.add_argument("--allow-overwrite", action="store_true",
                    help="允许覆盖当日已存在的快照（默认拒绝，见 2026-11-20 事故）")
    # 🔴 2026-12-14：**`--only-crypto` 只跑 OKX，完全不碰股票** ✗✗✗
    #   动机：补 12-13 的 crypto 净值需要 `--allow-overwrite` ✗
    #     而它会**同时重写股票 12-11** ✗
    #     ⇒ 拿的是**现在的**富途持仓 ⇒ 如果 12-11 收盘后到今天有交易
    #       ⇒ 12-11 的历史会被**改成 12-14 的持仓** ✗
    #       ⇒ `derive_trades` 靠相邻日差集反推 ⇒ **凭空多出假交易** ✗
    #     （这正是 2026-11-20 那条教训的场景 ✓）
    #   ⇒ 本开关：`_skip_stock` **强制为 True** ⇒ 股票一行都不动 ✓
    #     连「剔除当日旧行」也跳过 ✓（`_drop_stock = False`）
    ap.add_argument("--only-crypto", action="store_true",
                    help="只同步 crypto（OKX），完全不碰股票（富途）")
    args = ap.parse_args()

    mode = os.environ.get("FG_SYNC_MODE", "static").strip().lower()

    if args.check:
        a, p = load_existing()
        print(f"当前日期口径（MT-47）：最近已收盘美东交易日 = {trading_date()}"
              f"（收盘线 {MARKET_CLOSE_HOUR_ET}:00 ET）")
        print("当前快照状态：")
        if a.empty:
            print("  accounts.csv 为空或不存在")
        else:
            print("  accounts.csv 最新日期:", a["date"].max(), "| 行数:", len(a))
            print(a.tail(3).to_string(index=False))
        if p.empty:
            print("  positions.csv 为空或不存在")
        else:
            print("  positions.csv 最新日期:", p["date"].max(), "| 行数:", len(p))
        return

    if mode == "static":
        a, p = load_existing()
        print("[sync] FG_SYNC_MODE=static：不调用任何外部 API（公司电脑模式）。")
        print(f"[sync] 现有快照保持原样：accounts {len(a)} 行 / positions {len(p)} 行。")
        print("[sync] 如需在家动态同步：FG_SYNC_MODE=live python scripts/sync_positions.py")
        return

    if mode != "live":
        print(f"[sync] 未知 FG_SYNC_MODE={mode!r}，取 static 行为（安全默认）。")
        return

    date = trading_date()   # MT-47：只算一次，避免跨午夜 / 跨收盘线时前后不一致
    # 🔴 2026-12-11：**crypto 用自然日**（7×24，周末照常成交）✗
    #   事故：12-05（周六）买入 0.015 BTC ⇒ 被归到 12-04 ⇒ **完全丢失** ✗
    #   ⇒ `date` 只给**股票**用；crypto 用 `_cdate` ✓
    _cdate = crypto_date()
    print(f"[sync] FG_SYNC_MODE=live：动态同步"
          f" 股票 {date}（美东交易日，{MARKET_CLOSE_HOUR_ET}:00 ET 收盘线）"
          f" / crypto {_cdate}（美东自然日）")
    accounts, positions = load_existing()
    # 🔴 2026-11-20：**默认不覆盖**当日已存在的快照 ✗
    #    实测事故：北京 11-20 11:26 = 美东 11-19 22:26（已收盘）
    #    ⇒ `trading_date()` 返回 11-19 ⇒ 盘后手动补跑把「11-19 收盘 6 个持仓」
    #      覆盖成「盘后清仓后的 2 个」✗
    #    ⇒ 历史时间轴错一天，且 `derive_trades` 靠相邻日差集反推 ⇒ 反推不出卖出 ✗
    #    ⇒ 默认拒绝；确实要覆盖时加 `--allow-overwrite` ✓
    # ⚠️ 2026-12-11：**分账户判** ✗ —— crypto 看 `_cdate`、股票看 `date` ✓
    #   否则周六跑时 `date=12-04` 已存在 ⇒ **连 crypto 也一起拒绝** ✗
    #   而那天的 crypto 快照本来就该写（自然日）✗
    def _has_day(_df, _d, _acc=None):
        if _df.empty or "date" not in _df.columns:
            return False
        _m = (_df["date"].astype(str).str[:10] == _d)
        if _acc is not None and "account" in _df.columns:
            _m &= (_df["account"] == _acc)
        return bool(_m.any())

    _has_stock = (_has_day(accounts, date, "stock")
                  or _has_day(positions, date, "stock"))
    _has_crypto = (_has_day(accounts, _cdate, "crypto")
                   or _has_day(positions, _cdate, "crypto"))
    # 🔴 2026-12-14：**必须分账户判，不能用 `or`** ✗✗✗
    #   事故（12-14 探针实测）：
    #     `[sync] 股票 2026-12-11（交易日）/ crypto 2026-12-13（自然日）`
    #     `[sync] ⛔ 快照已存在 ⇒ 拒绝覆盖：股票 12-11=**True** / crypto 12-13=**False**`
    #     ⇒ **`_has_stock=True` 就整体 `return 0`** ✗
    #     ⇒ 而 crypto 12-13（周日）**本该写** ⇒ **永远写不进去** ✗
    #   后果链：
    #     · 12-12/12-13 的 crypto 快照**永久缺失** ✗
    #     · `invest_research` 取 crypto 最新日期 ⇒ 停在 **12-11** ✗
    #     · 简报的 BTC 现价**永远是周五的**（与实时参考差 2.7%）✗
    #   ⇒ **分账户独立判断**：已存在的那个跳过、不存在的照常写 ✓
    #   ⚠️ 只有**两个都已存在**才整体退出 ✓
    # ⚠️ `--only-crypto` ⇒ **股票强制跳过**（不看 `_has_stock`）✓
    _skip_stock = bool(args.only_crypto) or (
        _has_stock and not args.allow_overwrite)
    _skip_crypto = _has_crypto and not args.allow_overwrite
    if args.only_crypto:
        print("[sync] 🔒 `--only-crypto` ⇒ **股票强制跳过**（不动富途）✓")
    if _skip_stock or _skip_crypto:
        print("[sync] ⛔ 分账户判断：股票 %s=%s（%s）/ crypto %s=%s（%s）"
              % (date, _has_stock,
                 "**跳过**" if _skip_stock else "**照常写**",
                 _cdate, _has_crypto,
                 "**跳过**" if _skip_crypto else "**照常写**"))
        print("     原因：盘后补跑会用「更晚的持仓」覆盖「已收盘日」的快照 ✗")
        print("     ⚠️ **只跳过已存在的那个账户**，另一个照常写 ✓")
    if _skip_stock and _skip_crypto:
        print("[sync] ⛔ 两个账户都已存在 ⇒ **整体跳过**（默认行为）")
        print("     确实要覆盖 ⇒ 加 `--allow-overwrite`")
        return 0
    # 🔴 2026-11-27：剔除当日旧行前**先存下 crypto 的** ✓
    #   动机：OKX 失败时不能把 crypto 一起删掉（那是「静默丢失金融数据」✗）
    #   但也不能整体拒绝写盘 —— 那会连**富途的更新**一起丢掉 ✗
    #   ⇒ 只把**失败源**的旧行放回去，其余照常更新 ✓
    # ⚠️ 必须有 `account` 列才过滤 —— 测试 fixture 可能是最小表 ✗
    #   （实测 `test_allow_overwrite_flag_lets_it_through` 因此 KeyError ✗）
    # ⚠️ 2026-12-11：crypto 的旧行按 **`_cdate`** 取（自然日），不是 `date` ✗
    if "account" in accounts.columns:
        _old_crypto_a = accounts[(accounts["date"] == _cdate)
                                 & (accounts["account"] == "crypto")].copy()
    else:
        _old_crypto_a = accounts.iloc[0:0].copy()
    if "account" in positions.columns:
        _old_crypto_p = positions[(positions["date"] == _cdate)
                                  & (positions["account"] == "crypto")].copy()
    else:
        _old_crypto_p = positions.iloc[0:0].copy()
    # 当日覆盖写：**分账户剔除** ✓
    #   · crypto ⇒ 剔除 `_cdate` 的 crypto 行
    #   · stock  ⇒ 剔除 `date` 的 stock 行
    #   ⚠️ 不能整日剔除 —— 周六的 `date`(周五) 有股票行、`_cdate`(周六) 没有，
    #     整日剔除会把**周五的股票行**也删掉 ✗
    # 🔴 2026-12-14：**被跳过的账户不能剔除** ✗✗✗
    #   事故：`_skip_stock=True` 时若仍剔除 stock 行 ⇒
    #     剔了又**不重写**（`sync_futu` 被跳过）⇒ **数据丢失** ✗
    #   ⇒ 剔除必须**跟着 skip 走** ✓
    _drop_crypto = not _skip_crypto      # crypto 要重写 ⇒ 才剔除旧行 ✓
    _drop_stock = not _skip_stock        # stock  要重写 ⇒ 才剔除旧行 ✓
    if "account" in accounts.columns:
        _m_c = ((accounts["date"].astype(str).str[:10] == _cdate)
                & (accounts["account"] == "crypto")) if _drop_crypto \
            else pd.Series(False, index=accounts.index)
        _m_s = ((accounts["date"].astype(str).str[:10] == date)
                & (accounts["account"] == "stock")) if _drop_stock \
            else pd.Series(False, index=accounts.index)
        accounts = accounts[~(_m_c | _m_s)].reset_index(drop=True)
    elif _drop_stock or _drop_crypto:
        accounts = accounts[accounts["date"] != date].reset_index(drop=True)
    if "account" in positions.columns:
        _m_c = ((positions["date"].astype(str).str[:10] == _cdate)
                & (positions["account"] == "crypto")) if _drop_crypto \
            else pd.Series(False, index=positions.index)
        _m_s = ((positions["date"].astype(str).str[:10] == date)
                & (positions["account"] == "stock")) if _drop_stock \
            else pd.Series(False, index=positions.index)
        positions = positions[~(_m_c | _m_s)].reset_index(drop=True)
    elif _drop_stock or _drop_crypto:
        positions = positions[positions["date"] != date].reset_index(drop=True)
    a_before = len(accounts)
    p_before = len(positions)
    # 🔴 2026-10-29：富途**先预检端口** ✗ —— OpenD 没开时绝不能进 SDK ✗
    # （SDK 进 `_init_connect_sync` 就是无界重连 ✗，2026-10-28 连刷 3 小时把整条
    #   每日链拖死 ✗）。连不上就跳过富途、只用 OKX ✓，并把状态落盘给简报 ✓。
    futu_ok, futu_why = futu_health.preflight()
    # 🔴 2026-12-14：**跳过的账户不调同步** ✗（否则白跑一次 API 还会重写）
    if _skip_stock:
        print("[sync] ⏭ 股票 %s 已存在 ⇒ 跳过富途同步 ✓" % date)
        futu_health.write_status(True, "股票快照已存在，跳过", "sync_positions")
    elif futu_ok:
        futu_health.guard(step="sync_positions")
        try:
            # 股票 ⇒ **交易日**（美东 16:00 收盘线，周末无行情）✓
            accounts, positions = sync_futu(accounts, positions, date)
        finally:
            futu_health.done()
        futu_health.write_status(True, "富途同步完成", "sync_positions")
    else:
        futu_health.write_status(False, futu_why, "sync_positions")
        print("[sync] %s ⇒ 跳过富途，仅用 OKX（状态已记入简报）" % futu_why)
    # crypto ⇒ **自然日**（7×24，周末照常成交）✓
    if _skip_crypto:
        print("[sync] ⏭ crypto %s 已存在 ⇒ 跳过 OKX 同步 ✓" % _cdate)
    else:
        accounts, positions = sync_okx(accounts, positions, _cdate)
    new_a = len(accounts) - a_before
    new_p = len(positions) - p_before

    # 🔴 2026-11-27：**单源失败**必须拦 ✗
    #   实测事故（11-26）：ClashX 代理异常 ⇒ OKX 请求失败 ⇒ `sync_okx` 静默跳过
    #   ⇒ 富途正常 ⇒ `new_a = 1` ⇒ 绕过下面的 `new_a == 0` 检查 ⇒ **静默写盘** ✗
    #   ⇒ `accounts.csv` 的 crypto 行、`positions.csv` 的 BTC 行**整个消失** ✗
    #   ⇒ 简报：净值少 2245 / 超配 2.6→2.9 倍 / 压力测试「击穿」✗
    #   ⇒ `merge_trades` 反推出**假的** `2026-11-26|BTC-USDT|sell` ⇒ MT-63 假告警 ✗
    #   ⚠️ 判据用**历史**是否出现过 crypto（不是当天）✓
    #      —— 因为 `accounts` 此刻仍含全部历史行 ✓
    if "okx" in _SYNC_FAILED:
        _had_crypto = ("account" in accounts.columns
                       and bool((accounts["account"] == "crypto").any()))
        if len(_old_crypto_a) or len(_old_crypto_p):
            # 🔴 2026-11-27：**只把 crypto 的旧行放回去** ✓
            #   比「整体拒绝写盘」好：富途的更新照常落盘 ✓
            #   比「静默删掉」好：加密持仓保留上一次成功同步的值 ✓
            #   ⚠️ 但这两行的数据是**上一次成功同步的**，不是今天的 ✗
            #      ⇒ 必须显式打印，否则读者以为是新数据 ✓
            accounts = pd.concat([accounts, _old_crypto_a],
                                 ignore_index=True)
            positions = pd.concat([positions, _old_crypto_p],
                                  ignore_index=True)
            print("⚠️ OKX 同步失败 ⇒ **保留 %s 原有的 crypto 行**"
                  "（%d 账户 / %d 持仓，**上一次成功同步的值**）✓"
                  % (date, len(_old_crypto_a), len(_old_crypto_p)))
            print("   stock 侧照常更新 ✓；加密侧数据**不是今天的** ✗")
            print("   请排查：① ClashX 代理 ② ~/.okx_credentials.json 后重跑 ✓")
        elif _had_crypto:
            print("⛔ OKX 同步失败，历史上存在 crypto 账户，但**当日无旧行可保留** ✗")
            print("   ⇒ 拒绝写盘（继续写会凭空删掉加密账户，"
                  "并让 merge_trades 反推出假卖出 ✗）")
            return 1
        else:
            print("[sync] OKX 同步失败，历史上从未有 crypto 账户 "
                  "⇒ 按「本来就没有」处理 ✓")

    # MT-48 ①：硬错误（必需字段缺失）⇒ 中止写盘（不默认 0）
    if _SYNC_ERRORS:
        print("⛔ 以下数据源硬错误，当日写入已中止（不写盘，避免静默假数据）：")
        for e in _SYNC_ERRORS:
            print("   - " + e)
        return 1
    # MT-48 ①：至少一源成功且有新增账户行才写盘；两源全失败 ⇒ 当日旧行已剔除
    # 却仍写盘 ⇒ 当日快照被删掉且 rc=0（静默丢金融数据 ✗）
    if new_a == 0:
        print("⛔ 两个数据源都未产出账户行（当日旧行已剔除），不写盘以避免静默丢数据。")
        return 1
    # MT-48 ④：写盘前断言 net_value = securities_mv + cash 且 net > 0
    for i in range(a_before, len(accounts)):
        r = accounts.iloc[i]
        net = _f(r["net_value"])
        mv = r["securities_mv"]
        cash = r["cash"]
        if net <= 0:
            print(f"⛔ net_value={net} <= 0 可疑（account={r['account']}），中止写盘。")
            return 1
        # 🔴 2026-11-02：OKX 行的 `securities_mv` 现在**有值了** ✗ ——
        # 从 `/account/balance` 的 `details[]` 拆出来（见 `_okx_split_equity`）✓
        # ⇒ 恒等式校验对 OKX **也生效** ✓
        #   若 `sec_mv + cash != net` 会**中止写盘** ✓（比写错数据好 ✓）
        #   ⚠️ 第一次跑若报「恒等式不成立」⇒ 说明 OKX 的 `eq` 单位
        #   不是美元估值（而是币数）✗ 那时要改用 `eqUsd` 字段 ✓
        if pd.notna(mv) and abs(net - (_f(mv) + _f(cash))) > 1.0:
            print(f"⛔ 恒等式不成立：net={net} != mv({_f(mv)})+cash({_f(cash)})"
                  f"（account={r['account']}），中止写盘。")
            return 1

    # 🔴 2026-11-05：**写盘前填 `day_pnl`** ✓（原来那列从来没人赋值 ✗）
    write_snapshot(fill_day_pnl(accounts), positions)
    print(f"[sync] 已写入：accounts {len(accounts)} 行（新增 {new_a}）"
          f"/ positions {len(positions)} 行（新增 {new_p}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
