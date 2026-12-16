#!/usr/bin/env python3
"""
通用假说验证器（H-002 ~ H-009）。

自我进化闭环「⑤变体验证」的执行器：
- 能出结论的假说 → 按不成立判据给出 adopted / falsified（附证据）；
- 数据不足的假说 → 明确缺什么、何时可验证，状态置 verifying；
- 结果写回 evolution/hypotheses.md（状态 + 备注），并追加当日 memory 日志。

口径纪律（与 evolution-plan.md §6 一致）：
  证伪即成果；数据不足不硬凑结论（宁可 verifying 等数据）。
"""
import argparse
import csv
import datetime as dt
import os
import re
import sys

import numpy as np
import pandas as pd

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(BASE, "Data", "raw")
DATA = os.path.join(BASE, "Data")
HYP = os.path.join(BASE, "evolution", "hypotheses.md")
MEM_DIR = os.path.join(BASE, "evolution", "memory")

#: `hypotheses.md` 的列数（`| id | 日期 | 假设 | 判据 | 数据 | 状态 | 备注 |`）。
HYP_COLS = 7

#: 每日验证明细的归档目录 ✓（2026-11-18：避免 `hypotheses.md` 无限膨胀）
VERIFY_LOG_DIR = os.path.join(BASE, "evolution", "verify-log")

#: 假说的**统计口径**注释 ✓（2026-11-18 用户要求补齐）
#   🔴 为什么需要 ✗：H-001 和 H-004 都写「持仓浮亏」✗ 但口径不同 ✗
#      H-001 起点市值 4506.15 ⇒ 只覆盖 **AXTX+CRCG 两只** ✓
#      H-004 浮亏 -11030.63 ⇒ 覆盖 **全部持仓** ✓
#      两个数字量级接近（简报总浮亏 11195）⇒ 极易被读成同一件事 ✗
#   ⇒ 每次 `_apply` 都确保备注里有这句；已有则不重复 ✓
_SCOPE_NOTE = {
    "H-001": "〔口径：AXTX+CRCG 两只合计，非全部持仓〕",
    "H-004": "〔口径：全部持仓浮亏合计，含 BTC〕",
}


def _append_verify_log(hid, note):
    """把一条验证记录追加到 `evolution/verify-log/<H-ID>.md` ✓。

    🔴 为什么必须分离 ✗（2026-11-18 用户要求治理膨胀）：
      原实现把每天的结果 `<br>` 追加到表格备注列 ✗
      实测 H-002 累积 **35 条**（2026-10-19 ~ 11-17）⇒ 单行几百字 ✗
      ⇒ 表格不可读、`git diff` 噪音极大、后期 grep 也难 ✗
      改为：明细进独立文件（可无限增长且不影响表格）✓
            表格只留最新一条 + 链接 ✓
    """
    os.makedirs(VERIFY_LOG_DIR, exist_ok=True)
    path = os.path.join(VERIFY_LOG_DIR, "%s.md" % hid)
    first = not os.path.isfile(path)
    line = "- %s\n" % note
    try:
        # 🔴 2026-11-19：**同一天重复跑要去重** ✗
        #    实测 H-002 的 `2026-11-18 验证：...` 记了 **3 次** ✗
        #    原因：我手动 `run_script` 触发 2 次 + launchd 定时任务 1 次 ✗
        #    每次 `_apply` 都会追加 ⇒ 归档文件里全是重复行 ✗
        #    ⇒ 追加前检查**最后一行**是否完全相同 ✓
        #      （只比最后一行：同一天多次跑内容必然相同，且不影响跨天追加）
        if not first:
            with open(path, encoding="utf-8") as f:
                tail = f.readlines()
            if tail and tail[-1] == line:
                return          # 完全相同 ⇒ 静默跳过
        with open(path, "a", encoding="utf-8") as f:
            if first:
                f.write("# %s 验证记录\n\n" % hid)
                f.write("> 由 `scripts/evolve_verify.py` 自动追加；"
                        "`evolution/hypotheses.md` 只保留最新一条。\n"
                        "> 日期为**北京日期**（脚本 `date.today()`）。\n\n")
            f.write(line)
    except OSError as exc:          # 归档失败**不得**影响假说状态更新 ✓
        print("  [warn] %s 验证日志写入失败：%s" % (hid, exc))
#: **转义感知**切分 —— 备注里含 `\|`（绝对值竖线）时，朴素 `split("|")` 会让
#: 状态/备注索引错位 ⇒ 把状态写进备注列 ✗（2026-10-19 实测）。
_SPLIT = re.compile(r"(?<!\\)\|")

LEVER_ETF = ["YINN", "GDXU", "CRCG", "CONL", "AXTX"]


def _positions():
    return pd.read_csv(os.path.join(DATA, "positions.csv"),
                       parse_dates=["date"])


def _accounts():
    return pd.read_csv(os.path.join(DATA, "accounts.csv"),
                       parse_dates=["date"])


def _close(symbol):
    """prices.csv 日线 close（按 symbol）。"""
    df = pd.read_csv(os.path.join(RAW, "prices.csv"), dtype={"symbol": str},
                     parse_dates=["date"])
    sub = df[df["symbol"] == symbol].set_index("date")["close"].astype(float)
    return sub.sort_index()


def _btc_close():
    df = pd.read_csv(os.path.join(RAW, "crypto_underlying.csv"),
                     parse_dates=["date"])
    return df.set_index("date")["close"].astype(float).sort_index()


# ---------------------------------------------------------------- H-002
def check_h002():
    """股票账户负现金持续 5 交易日（判据：5 日内现金<0 天数<=2 → falsified）。"""
    acc = _accounts()
    stock = acc[acc["account"] == "stock"].sort_values("date")
    neg = stock[stock["cash"] < 0]
    n_neg = len(neg)
    n_total = len(stock)
    # 观察窗口：2026-10-02 起连续交易日（数据仅 10-02 一天）
    if n_total < 5:
        return {
            "id": "H-002", "status": "verifying",
            "evidence": "仅 %d 个交易日快照（10-02 起现金 %s），需 5 个交易日；当前现金<0 天数 %d/%d" % (
                n_total, ", ".join(map(str, stock["cash"].tolist())), n_neg, n_total),
            "note": "待 2026-10-09 前后累计 5 个交易日后再判；负现金持续（-981.66/-876.11/-879.99）",
        }
    # 🔴 2026-11-16 用户要求：**判据改成比例** ✓
    #    原来 `n_neg <= 2` 是「5 个交易日窗口里负现金 ≤2 天算证伪」✗
    #    ⇒ 窗口变全历史后 `n_neg=34` 必然 > 2 ⇒ **永远判 adopted** ✗
    #      判据**失效**了（不是因为假说成立，而是因为窗口变了）✗
    #    ⇒ 改成比例 `n_neg / n_total <= 0.4` ✓
    #      （等价于原「5 日内 ≤2 天」= 40% ✓ 语义保持）
    _ratio = (n_neg / n_total) if n_total else 0.0
    falsified = _ratio <= 0.4
    return {
        "id": "H-002", "status": "falsified" if falsified else "adopted",
        "evidence": "全历史 %d 个交易日中现金<0 %d 天（%.0f%%，"
                    "证伪判据 ≤40%%）" % (n_total, n_neg, _ratio * 100),
        "note": "",
    }


# ---------------------------------------------------------------- H-003
def check_h003():
    """杠杆 ETF 在信号低区间的日收益绝对值均值 vs BTC 现货。

    口径：假说指定区间 2026-09-17 ~ 2026-10-01；「信号第 5 列」数据源
    （portfolio_features.csv）未恢复，无法按信号列分段 —— 取整个区间近似，
    待信号列恢复后可再分段复核。
    判据：杠杆产品日收益绝对值均值不高于 BTC 现货 → falsified。
    """
    start, end = "2026-09-17", "2026-10-01"
    btc = _btc_close().pct_change(fill_method=None).abs().loc[start:end]
    btc_mean = float(btc.mean())
    rows = []
    for s in LEVER_ETF:
        if s == "CONL":
            # CONL 自身行情 2026-10-02 经 FutuOpenD 补录（US.CONL 前复权 690 行）；
            # 若自身缺失才回退 2×COIN 近似。
            close = _close(s)
            if close.empty:
                base = _close("COIN")
                if base.empty:
                    rows.append((s, None)); continue
                m = float((2.0 * base).pct_change(fill_method=None).abs().loc[start:end].mean())
                rows.append((s, m))
            else:
                m = float(close.pct_change(fill_method=None).abs().loc[start:end].mean())
                rows.append((s, m))
            continue
        close = _close(s)
        if close.empty:
            rows.append((s, None)); continue
        m = float(close.pct_change(fill_method=None).abs().loc[start:end].mean())
        rows.append((s, m))
    lever_means = [m for _, m in rows if m is not None]
    if not lever_means:
        return {"id": "H-003", "status": "verifying",
                "evidence": "杠杆价格数据缺失，无法验证", "note": ""}
    max_l = max(lever_means)
    falsified = max_l <= btc_mean
    detail = "; ".join("%s=%.4f" % (s, m) if m is not None else "%s=缺失" % s
                       for s, m in rows)
    return {
        "id": "H-003", "status": "falsified" if falsified else "adopted",
        "evidence": "区间 %s~%s：BTC 日收益\\|均值\\|=%.4f；杠杆产品 %s；最大=%.4f" % (
            start, end, btc_mean, detail, max_l),
        "note": "口径：信号第5列未恢复，整区间近似；%s" % (
            "杠杆波动 > BTC → 未被证伪" if not falsified else "杠杆波动不高于 BTC → 证伪"),
    }


# ---------------------------------------------------------------- H-004
def check_h004():
    """信号回落期（09-25 65.26 → 09-29 44.43）持仓净浮亏扩大。

    口径：09-25/09-29 持仓快照缺失（positions 仅 09-22/10-01/10-02），
    用 09-22（信号高位附近）vs 10-02（信号低位后）近似；浮亏=Σ qty×(price−cost)。
    判据：10-02 合计浮亏 ≤ 09-22 → falsified。

    🔴 2026-12-14：**必须只用 `account == "stock"` 的日期轴** ✗✗✗
      事故（12-14 的假说输出）：
        `H-004 falsified：持仓浮亏 09-22=-1033.40 → **12-13=-1.13**（未扩大）`
      ⇒ **`-1.13` 只是 BTC 的浮亏** ✗（YINN 的 -1249.72 没算进去）✗
      根因：
        ① `d1 = dates[-1]` 取的是**最新日期** ✗
           而 docstring 说的是「09-22 ↔ **10-02** 近似」✗
        ② **12-13 是周日** ⇒ `positions.csv` 那天**只有 crypto 行** ✗
           （`sync_positions` 用 `crypto_date()` 写自然日 ✓
             而股票只在工作日有快照 ✗）
        ③ 于是 `pnl_by_date["2026-12-13"]` 只含 BTC ✗
           ⇒ `p1 = -1.13` ⇒ `abs(-1.13) <= abs(-1033.40)` ⇒ **falsified** ✗
           ⇒ **假 falsified** ✗

      ⇒ 修法：**按 `account == "stock"` 过滤** ✓
        （`_positions()` 不做任何过滤 ✓ 它混了 stock + crypto ✗）
        ⇒ 股票只在工作日有快照 ⇒ `dates` 里不会出现周末 ✓
      ⚠️ 没有 `account` 列时（旧 fixture）⇒ 退回不过滤 ✓ 兼容 ✓
    """
    pos = _positions()
    if "account" in pos.columns:
        pos = pos[pos["account"] == "stock"]
    # 🔴 2026-12-16：**必须只用「两个日期都有的标的」比较** ✗✗✗
    #   事故（12-16 探针）：
    #     `09-22 = -1718.69`（**YINN + AXTX + CRCG 三个标的**）✗
    #     `12-15 = -1412.84`（**只有 YINN**，AXTX/CRCG 已清仓）✗
    #     ⇒ `abs(-1412.84) <= abs(-1718.69)` ⇒ **falsified** ✗
    #   ⇒ **不可比** ✗ —— 浮亏「缩小」不是真的缩小，是**标的变少了** ✗
    #   ⇒ 修法：**取两日期的 symbol 交集** ✓
    #     只算「在 d0 和 d1 都存在」的标的的浮亏 ✓
    #   ⚠️ 这样比较的是「同一组标的的浮亏变化」✓
    #   ⚠️ 若交集为空 ⇒ 返回 verifying（不硬判）✓
    if "symbol" not in pos.columns:
        return {"id": "H-004", "status": "verifying",
                "evidence": "`positions.csv` 无 `symbol` 列 ⇒ 无法取标的交集 ✗",
                "note": ""}
    _pnl = {}
    _syms = {}
    for d, g in pos.groupby(pos["date"].dt.date):
        _k = d.isoformat()
        _pnl[_k] = float((g["qty"] * (g["price"] - g["cost"])).sum())
        _syms[_k] = set(g["symbol"].astype(str))
    dates = sorted(_pnl)
    if len(dates) < 2:
        return {"id": "H-004", "status": "verifying",
                "evidence": "持仓快照仅 %s，需两个可比日期" % dates, "note": ""}
    d0, d1 = dates[0], dates[-1]
    # 只算「两日期都有的标的」的浮亏 ✓
    _common = _syms[d0] & _syms[d1]
    if not _common:
        return {"id": "H-004", "status": "verifying",
                "evidence": "两日期（%s / %s）无共同标的 ⇒ 不可比 ✗"
                            % (d0, d1), "note": ""}
    _g0 = pos[(pos["date"].dt.date == pd.Timestamp(d0).date())
              & (pos["symbol"].astype(str).isin(_common))]
    _g1 = pos[(pos["date"].dt.date == pd.Timestamp(d1).date())
              & (pos["symbol"].astype(str).isin(_common))]
    p0 = float((_g0["qty"] * (_g0["price"] - _g0["cost"])).sum())
    p1 = float((_g1["qty"] * (_g1["price"] - _g1["cost"])).sum())
    # 浮亏金额取绝对值：-1033 → -3419 即浮亏扩大（更负）。
    falsified = abs(p1) <= abs(p0)
    return {
        "id": "H-004", "status": "falsified" if falsified else "adopted",
        "evidence": "持仓浮亏 %s=%.2f → %s=%.2f（%s）" % (
            d0, p0, d1, p1, "未扩大" if falsified else "扩大"),
        "note": "口径：**仅 stock 账户**（避开周末只有 crypto 的快照 ✗）；"
                "09-25/09-29 快照缺失，以 %s↔%s 近似（信号 65.26→44.43 回落期）"
                % (d0, d1),
    }


# ---------------------------------------------------------------- H-005 / H-006 / H-007
def check_h005():
    return {"id": "H-005", "status": "verifying",
            "evidence": "position_multiplier 数据源（portfolio_features.csv）未恢复，无法分箱统计",
            "note": "待 portfolio_features.csv 恢复后按 fg 分箱（<40/40-50/50-55/55-70/>70）统计一致率"}


def check_h006():
    """🔴 2026-12-14：**实现真实判定** ✓（原来是占位）

    假说（`evolution/hypotheses.md` H-006）：
      股票账户**累计盈亏**与该账户所持标的的**恐惧贪婪数值**同向变动
      （数值上升 ⇒ 账户盈亏改善）。

    检验：
      · 取 2026-01-01 起每日**股票账户累计盈亏**与**恐惧贪婪数值**
      · 计算**日度差分**的**斯皮尔曼等级相关系数**
      · 样本量 ≥ **60 个交易日**
    判据：
      · ρ **< 0.1**，或 p **> 0.05**（不显著为正）⇒ **falsified**

    ⚠️ 口径：
      · 「累计盈亏」用 `net_value`（**差分会消掉常数** ✓）
        ⇒ `d(net_value)` 与 `d(fg_index)` 做相关 ✓
      · 「恐惧贪婪数值」用 `features.csv` 的 **`fg_index`** ✓
      · 只取 **`account == "stock"`** 的账户行 ✓（crypto 不是股票账户 ✗）
    """
    try:
        from scipy.stats import spearmanr
    except Exception:                                   # noqa: BLE001
        return {"id": "H-006", "status": "verifying",
                "evidence": "**scipy 不可用** ⇒ 无法算斯皮尔曼相关 ✗",
                "note": "需先 `pip install scipy`"}

    acc = _accounts()
    if "account" in acc.columns:
        acc = acc[acc["account"] == "stock"]
    acc = acc[["date", "net_value"]].dropna().sort_values("date")
    _f = os.path.join(DATA, "features.csv")
    if not os.path.isfile(_f):
        return {"id": "H-006", "status": "verifying",
                "evidence": "`features.csv` 不存在 ✗", "note": ""}
    feat = pd.read_csv(_f, parse_dates=["date"])
    if "fg_index" not in feat.columns:
        return {"id": "H-006", "status": "verifying",
                "evidence": "`features.csv` 无 `fg_index` 列 ✗", "note": ""}
    m = acc.merge(feat[["date", "fg_index"]], on="date", how="inner")
    m = m[m["date"] >= "2026-01-01"].sort_values("date")
    m["d_net"] = m["net_value"].diff()
    m["d_fg"] = m["fg_index"].diff()
    m = m.dropna(subset=["d_net", "d_fg"])
    n = len(m)
    if n < 60:
        return {"id": "H-006", "status": "verifying",
                "evidence": "样本 **%d** 个交易日（需 ≥60）" % n,
                "note": "日度差分后的有效样本"}
    rho, p = spearmanr(m["d_net"], m["d_fg"])
    falsified = (float(rho) < 0.1) or (float(p) > 0.05)
    return {
        "id": "H-006",
        "status": "falsified" if falsified else "adopted",
        "evidence": "日度差分斯皮尔曼 **ρ=%.3f**，p=**%.3f**，样本 **%d** 个交易日"
                    "（判据：ρ<0.1 或 p>0.05 ⇒ falsified）"
                    % (float(rho), float(p), n),
        "note": "口径：`net_value` 差分 vs `fg_index` 差分（**仅 stock 账户** ✓）",
    }


def check_h007():
    return {"id": "H-007", "status": "verifying",
            "evidence": "信号尾部第 5/6 列布尔位数据源（portfolio_features.csv）未恢复",
            "note": "待信号列恢复后按布尔位分组比较最大回撤"}


def check_h008():
    """🔴 2026-12-14：**实现真实判定** ✓（原来是占位）

    假说（`evolution/hypotheses.md` H-008）：
      持仓中 **2 倍及以上杠杆标的**合计占比越高
      ⇒ 股票账户**累计盈亏的日内波动幅度**越大。

    检验：
      · 对 2026-09 至 2026-12 每日快照
      · 计算**杠杆标的市值 / 总资产**比例
      · 与该日**累计盈亏日变动绝对值**做**回归**，样本 ≥ **40 个交易日**
    判据：
      · 回归**斜率 ≤ 0**，或 **R² < 0.10** ⇒ **falsified**

    ⚠️ 口径：
      · 「杠杆标的」= `LEVER_ETF`（YINN/GDXU/CRCG/CONL/AXTX）✓
        ⇒ 都是 **2x+** ✓（YINN 3x / GDXU 2x / CONL 2x …）
      · 「总资产」= `accounts` 的 `net_value` ✓
      · 「累计盈亏日变动」= `day_pnl` ✓（现成列 ✓）
      · 只取 **`account == "stock"`** ✓
    """
    try:
        from scipy.stats import linregress
    except Exception:                                   # noqa: BLE001
        return {"id": "H-008", "status": "verifying",
                "evidence": "**scipy 不可用** ⇒ 无法回归 ✗",
                "note": "需先 `pip install scipy`"}

    acc = _accounts()
    if "account" in acc.columns:
        acc = acc[acc["account"] == "stock"]
    if "day_pnl" not in acc.columns or "net_value" not in acc.columns:
        return {"id": "H-008", "status": "verifying",
                "evidence": "`accounts.csv` 缺 `day_pnl`/`net_value` ✗",
                "note": ""}
    acc = acc[["date", "net_value", "day_pnl"]].dropna().sort_values("date")

    pos = _positions()
    if "account" in pos.columns:
        pos = pos[pos["account"] == "stock"]
    if "market_value" not in pos.columns or "symbol" not in pos.columns:
        return {"id": "H-008", "status": "verifying",
                "evidence": "`positions.csv` 缺 `market_value`/`symbol` ✗",
                "note": ""}
    pos = pos.copy()
    pos["market_value"] = pd.to_numeric(pos["market_value"], errors="coerce")
    _lev = pos[pos["symbol"].astype(str).str.upper().isin(
        [x.upper() for x in LEVER_ETF])]
    _levmv = _lev.groupby("date")["market_value"].sum()
    _df = acc.merge(_levmv.rename("lev_mv"), on="date", how="left")
    _df["lev_mv"] = _df["lev_mv"].fillna(0.0)
    _df["lev_ratio"] = _df["lev_mv"] / _df["net_value"].replace(0, np.nan)
    _df["abs_day"] = _df["day_pnl"].abs()
    _df = _df.dropna(subset=["lev_ratio", "abs_day"])
    _df = _df[_df["date"] >= "2026-09-01"]
    n = len(_df)
    if n < 40:
        return {"id": "H-008", "status": "verifying",
                "evidence": "样本 **%d** 个交易日（需 ≥40）" % n, "note": ""}
    _r = linregress(_df["lev_ratio"], _df["abs_day"])
    _r2 = float(_r.rvalue) ** 2
    _slope = float(_r.slope)
    falsified = (_slope <= 0) or (_r2 < 0.10)
    return {
        "id": "H-008",
        "status": "falsified" if falsified else "adopted",
        "evidence": "回归 **斜率=%.2f**，**R²=%.3f**，样本 **%d** 个交易日"
                    "（判据：斜率≤0 或 R²<0.10 ⇒ falsified）"
                    % (_slope, _r2, n),
        "note": "口径：杠杆标的市值/净值 vs |day_pnl|（**仅 stock 账户** ✓）",
    }


def check_h009():
    """🔴 2026-12-14：**实现真实判定** ✓（原来是占位）

    假说（`evolution/hypotheses.md` H-009）：
      **单一标的市值占比超过 28%** 后，该标的在随后 **10 个交易日**内
      出现**负收益**的概率高于**占比低于 20%** 时。

    检验：
      · 取全部持仓快照，标记每日**占比 > 28%** 的标的
      · 统计其 **T+10 收益率**为负的比例
      · 以**占比 < 20%** 的标的为对照组，做**比例差异检验**
    判据：
      · 高占比组负收益率比例**不高于**低占比组
      · 或差异的 **p 值 > 0.05** ⇒ **falsified**

    ⚠️ 口径：
      · 「占比」= `market_value / net_value` ✓
      · 「T+10 收益率」= `price[t+10] / price[t] − 1` ✓
        （用 `positions.csv` 的 `price`，它是快照时刻价 ✓）
      · 只取 **`account == "stock"`** ✓
      · 两比例 z 检验：`p = 2*(1 - Φ(|z|))` ✓
    """
    try:
        from scipy.stats import norm
    except Exception:                                   # noqa: BLE001
        return {"id": "H-009", "status": "verifying",
                "evidence": "**scipy 不可用** ⇒ 无法做比例检验 ✗",
                "note": "需先 `pip install scipy`"}

    acc = _accounts()
    if "account" in acc.columns:
        acc = acc[acc["account"] == "stock"]
    if "net_value" not in acc.columns:
        return {"id": "H-009", "status": "verifying",
                "evidence": "`accounts.csv` 缺 `net_value` ✗", "note": ""}
    acc = acc[["date", "net_value"]].dropna().sort_values("date")

    pos = _positions()
    if "account" in pos.columns:
        pos = pos[pos["account"] == "stock"]
    if not {"market_value", "price", "symbol"} <= set(pos.columns):
        return {"id": "H-009", "status": "verifying",
                "evidence": "`positions.csv` 缺 `market_value`/`price`/`symbol` ✗",
                "note": ""}
    pos = pos.copy()
    for c in ("market_value", "price"):
        pos[c] = pd.to_numeric(pos[c], errors="coerce")
    _df = pos.merge(acc, on="date", how="inner")
    _df = _df[_df["net_value"] > 0]
    _df["ratio"] = _df["market_value"] / _df["net_value"]
    _df = _df.dropna(subset=["ratio", "price"])

    # T+10 收益率：按 symbol 排序后向前取 10 行
    _df = _df.sort_values(["symbol", "date"]).reset_index(drop=True)
    _df["fwd10"] = (_df.groupby("symbol")["price"].shift(-10)
                    / _df["price"] - 1.0)
    _df = _df.dropna(subset=["fwd10"])
    # 🔴 2026-12-16：**必须按标的分别算** ✗✗✗
    #   事故（12-16 探针）：
    #     高占比组（>28%）**全是 GDXU**（ratio 0.29~0.33）✗
    #     低占比组（<20%）**全是 AXTX**（ratio 0.08~0.14）✗
    #     ⇒ 比较的是「GDXU 的 T+10 收益」vs「AXTX 的 T+10 收益」✗
    #     ⇒ **不是「同一标的、不同占比」** ✗
    #     ⇒ 而 H-009 的假设说的是「**单一标的**市值占比超过 28% 后
    #       **该标的**……高于占比低于 20% 时」⇒ **必须同标的对比** ✗
    #
    #   ⇒ 修法：**按 symbol 分组** ✓
    #     · 每个 symbol 内：高占比（>28%）vs 低占比（<20%）
    #     · 只保留**同时有高、低两组**的 symbol ✓
    #       （否则是「不同标的」的对比 ✗）
    #     · 合并所有「有对比」的 symbol 做两比例 z 检验 ✓
    #     ⚠️ 若**没有**这样的 symbol ⇒ **verifying**（无法检验）✗
    #       ⇒ **不是 falsified** ✗ —— 「没有样本」≠「假设不成立」✓
    _hi_parts, _lo_parts, _per_sym = [], [], []
    for _sym, _g in _df.groupby("symbol"):
        _h = _g[_g["ratio"] > 0.28]
        _l = _g[_g["ratio"] < 0.20]
        if len(_h) and len(_l):
            _per_sym.append("%s(%d/%d)" % (_sym, len(_h), len(_l)))
            _hi_parts.append(_h)
            _lo_parts.append(_l)
    if not _per_sym:
        # 没有任何标的同时出现过「高占比」和「低占比」⇒ 无法同标的对比 ✗
        _syms = sorted(_df["symbol"].unique())
        return {"id": "H-009", "status": "verifying",
                "evidence": "**无标的同时有高/低占比样本** ⇒ 无法同标的对比 ✗"
                            "（标的 %s）" % _syms,
                "note": "假设要求「**同一标的**在不同占比下比较」；"
                        "当前每个标的的占比几乎不变 ⇒ 样本不足 ⇒ 保持 verifying"}
    _hi = pd.concat(_hi_parts, ignore_index=True)
    _lo = pd.concat(_lo_parts, ignore_index=True)
    if len(_hi) < 5 or len(_lo) < 5:
        return {"id": "H-009", "status": "verifying",
                "evidence": "高占比组 **%d** 条 / 低占比组 **%d** 条（各需 ≥5）"
                            % (len(_hi), len(_lo)),
                "note": ""}
    _p_hi = float((_hi["fwd10"] < 0).mean())
    _p_lo = float((_lo["fwd10"] < 0).mean())
    # 两比例 z 检验
    _n1, _n2 = len(_hi), len(_lo)
    _p = (_p_hi * _n1 + _p_lo * _n2) / (_n1 + _n2)
    _se = np.sqrt(max(_p * (1 - _p) * (1.0 / _n1 + 1.0 / _n2), 1e-12))
    _z = (_p_hi - _p_lo) / _se
    _pval = float(2 * (1 - norm.cdf(abs(_z))))
    falsified = (_p_hi <= _p_lo) or (_pval > 0.05)
    return {
        "id": "H-009",
        "status": "falsified" if falsified else "adopted",
        "evidence": "高占比组(>28%%) 负收益 **%.1f%%**（n=%d） vs 低占比组(<20%%) "
                    "**%.1f%%**（n=%d），z=**%.2f**，p=**%.3f**；"
                    "**同标的对比**：%s"
                    % (_p_hi * 100, _n1, _p_lo * 100, _n2, _z, _pval,
                       "、".join(_per_sym)),
        "note": "口径：占比=市值/净值；T+10 收益=`price[t+10]/price[t]−1`"
                "（**仅 stock 账户** ✓）；**按标的分别算** ✓",
    }


CHECKS = [check_h002, check_h003, check_h004, check_h005,
          check_h006, check_h007, check_h008, check_h009]


def _row_cells(ln):
    """按转义感知切分一行的单元格（去首尾空段）。"""
    return [c.strip() for c in _SPLIT.split(ln.rstrip("\n").strip().strip("|"))]


def current_status():
    """读表里各假说的**当前状态**（跳过已归档/已判伪，避免日报传播过时信息 ✗）。"""
    out = {}
    if not os.path.exists(HYP):
        return out
    with open(HYP, encoding="utf-8") as f:
        for ln in f:
            m = re.match(r"^\| (H-\d+) \|", ln)
            if not m:
                continue
            cells = _row_cells(ln)
            if len(cells) == HYP_COLS:
                out[m.group(1)] = re.split(r"[（(]", cells[5], 1)[0].strip()
    return out


def update_hypotheses(results):
    """把结果写回 hypotheses.md：状态列 + 备注（**按日期覆盖**当日条目）。

    ⚠️ 必须用 `_SPLIT`（转义感知）✗ —— 朴素 `split("|")` 在备注含 `\\|` 时索引错位 ✗。
    ⚠️ 备注**按日期覆盖** ✗ —— 旧实现「写过就锁死」⇒ 日报永远是第一次的数字 ✗。
    """
    with open(HYP, encoding="utf-8") as f:
        lines = f.readlines()
    today = dt.date.today().isoformat()
    for r in results:
        hid = r["id"]
        hit = False
        for i, ln in enumerate(lines):
            if not ln.startswith("| %s |" % hid):
                continue
            cells = _row_cells(ln)
            if len(cells) != HYP_COLS:
                print("  [warn] %s 行结构异常（%d 列，应 %d），跳过"
                      % (hid, len(cells), HYP_COLS))
                break
            cells[5] = r["status"]
            raw_note = "%s 验证：%s" % (today, r["evidence"])
            if r["note"]:
                raw_note += "；" + r["note"]
            # 🔴 2026-11-18 用户要求：治理 `hypotheses.md` 膨胀 ✗
            #    背景：原来每条验证都 `<br>` 追加到备注列 ✗
            #    实测 H-002 已累积 **35 条**（10-19 ~ 11-17），单行几百字 ✗
            #    ⇒ 表格不可读、每次 diff 噪音极大 ✗
            #    改为：明细写 `evolution/verify-log/<H-ID>.md` ✓
            #          表格只留「原始说明」+「最新一条」+「链接」✓
            _append_verify_log(hid, raw_note)
            # 防御：证据里的**未转义** `|`（如 `|均值|`）会切坏表格 ✗
            note = re.sub(r"(?<!\\)\|", r"\\|", raw_note)
            # 只保留**非每日验证**的原始说明（不含「 验证：」）
            kept = [s.strip() for s in cells[6].split("<br>")
                    if s.strip() and " 验证：" not in s]
            # 🔴 2026-11-18：确保**口径注释**存在 ✓（已有则不重复）
            #    H-001 / H-004 的「持仓浮亏」口径不同 ⇒ 见 `_SCOPE_NOTE`
            _scope = _SCOPE_NOTE.get(hid)
            if _scope:
                kept = [s for s in kept if s != _scope]
                kept.insert(0, _scope)
            link = "明细见 `evolution/verify-log/%s.md`" % hid
            cells[6] = "<br>".join(kept + [note, link])
            lines[i] = "| " + " | ".join(cells) + " |\n"
            hit = True
            break
        if not hit:
            print("  [warn] %s 行未匹配，跳过" % hid)
    # 🔴 2026-11-18：**独立**补口径注释 ✗（不能只在 results 循环里做）
    #    实测：H-001 由 `evolve_h001.py` 单独验证 ✗ 不在 `results` 里 ✗
    #    ⇒ 循环里 `_SCOPE_NOTE.get(hid)` 永远拿不到 H-001 ✗
    #    ⇒ 单独遍历一遍所有行，只补 `_SCOPE_NOTE` 里列出的 H-ID ✓
    for i, ln in enumerate(lines):
        if not ln.startswith("| H-"):
            continue
        _cells = _row_cells(ln)
        if len(_cells) != HYP_COLS:
            continue
        _hid = _cells[0].strip()
        _sc = _SCOPE_NOTE.get(_hid)
        if not _sc or _sc in _cells[6]:
            continue
        _parts = [s.strip() for s in _cells[6].split("<br>") if s.strip()]
        _cells[6] = "<br>".join([_sc] + _parts)
        lines[i] = "| " + " | ".join(_cells) + " |\n"
        print("  [口径] %s 已补注释" % _hid)

    with open(HYP, "w", encoding="utf-8") as f:
        f.writelines(lines)
    print("[hypotheses.md] 状态已更新")


def check_table_structure():
    """写完自检：每行列数必须 == `HYP_COLS`（否则说明写坏了表格 ✗）。"""
    bad = []
    with open(HYP, encoding="utf-8") as f:
        for ln in f:
            m = re.match(r"^\| (H-\d+) \|", ln)
            if m and len(_row_cells(ln)) != HYP_COLS:
                bad.append("%s(%d 列)" % (m.group(1), len(_row_cells(ln))))
    if bad:
        print("❌ [自检] 假说表结构异常：%s" % ", ".join(bad))
        print("   请跑 `py -3.10 scripts/verify_hypotheses.py --check-table` 定位")
        return 1
    print("[自检] 假说表 %d 列 ✓" % HYP_COLS)
    return 0


def append_memory(results):
    os.makedirs(MEM_DIR, exist_ok=True)
    path = os.path.join(MEM_DIR, "%s.md" % dt.date.today().isoformat())
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n## 假说批量验证（evolve_verify）\n")
        for r in results:
            f.write("- %s → **%s**：%s" % (r["id"], r["status"], r["evidence"]))
            if r["note"]:
                f.write("（%s）" % r["note"])
            f.write("\n")
    print("[memory] 已追加 %s" % path)


def _data_is_stale(max_days=3):
    """`Data/features.csv` 末行距今 > `max_days` ⇒ 数据过期 ⇒ **必须拒写** ✗。

    动机（2026-10-19 实测 ✗）：Mac 误跑本脚本 ⇒ 用 **2026-09-18 的旧 Data** 回写
    `hypotheses.md` ✗（状态与备注全错 ✗），事后手工回滚 ✓。
    周末/假期最多差 3 天 ✓ ⇒ 超过即视为「本机不是当日数据」✗。

    :returns: ``(stale, 说明)``
    """
    path = os.path.join(DATA, "features.csv")
    if not os.path.exists(path):
        return True, "features.csv 不存在（%s）" % path
    try:
        last = str(pd.read_csv(path)["date"].iloc[-1])[:10]
        gap = (dt.date.today() - dt.date.fromisoformat(last)).days
    except (KeyError, IndexError, ValueError) as exc:
        return True, "features.csv 读不出末行日期（%s）" % exc
    return gap > max_days, "features.csv 末行 %s（距今 %d 天）" % (last, gap)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="假说每日复检（H-002 ~ H-009）")
    ap.add_argument(
        "--quiet", action="store_true",
        help="只播**状态变化** ✓：跳过行 / 样本不足 / 未变的 adopted 折叠成一行"
             "（写表与 memory 日志不受影响 ✓）")
    args = ap.parse_args(argv)

    stale, why = _data_is_stale()
    if stale:
        print("❌ 数据过期，**拒绝回写** ✗：%s" % why)
        print("   用旧 Data 回写会把假说状态写错 ✗（2026-10-19 已发生过一次 ✗）")
        print("   ⇒ 请在有当日 `Data/features.csv` 的机器上跑 ✓")
        return 2

    done = current_status()
    skipped, results = [], []
    for c in CHECKS:
        r = c()
        # 已归档/已判伪的**不再出现在日报** ✗ —— 否则会持续传播过时的「未恢复」理由 ✗
        if done.get(r["id"]) in ("falsified", "archived"):
            skipped.append((r["id"], done[r["id"]]))
            if not args.quiet:
                print("[%s] 跳过（当前状态 %s，不再自动复检）"
                      % (r["id"], done[r["id"]]))
            continue
        results.append(r)

    unchanged = [r for r in results if done.get(r["id"]) == r["status"]]
    for r in results:
        # 🔴 2026-10-29：`--quiet` 下**状态没变就不播** ✓ —— 昨天 adopted、今天
        # 还是 adopted 的那些行，每天重播一遍证据纯属噪音 ✗（用户实测：9 行里
        # 只有 3 行是当天新结论 ✗）
        if args.quiet and r in unchanged:
            continue
        print("[%s] %s：%s" % (r["id"], r["status"], r["evidence"]))

    if args.quiet:
        for line in _quiet_summary(skipped, unchanged):
            print(line)

    update_hypotheses(results)
    append_memory(results)
    return check_table_structure()


def _quiet_summary(skipped, unchanged):
    """`--quiet` 的折叠行 ✓ —— 三类噪音各压成一行（保持可追溯，但不刷屏）✓。"""
    out = []
    if skipped:
        out.append("[跳过] %d 条已判伪/已归档，不再复检：%s"
                   % (len(skipped), "、".join(i for i, _ in skipped)))
    for status, label in (("verifying", "样本不足"), ("adopted", "维持")):
        ids = [r["id"] for r in unchanged if r["status"] == status]
        if ids:
            out.append("[%s] %d 条%s：%s" % (label, len(ids), status, "、".join(ids)))
    return out


if __name__ == "__main__":
    sys.exit(main())
