#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 `positions.csv` **每日持仓快照**反推成交流水，并与 `trade_log.csv` 对账。

【为什么需要】
`Data/trade_log.csv` 是**手工维护**的 ✗ —— 实测 2026-10-23：
- 26 笔**全是 `buy`** ✓，`sell` 记录 **0** 笔 ✗
- 但 `DPST` / `RKLX` / `SOXL` / `TQQQ` **买过却不在持仓** ✗ ⇒ **卖过，但没记** ✗

⇒ 于是「当时为什么卖、卖了多少、`fg_index` 多少」**全部丢失** ✗
⇒ 卖出这件事**没有可复盘的素材** ✗ ⇒ 这正是「学不会卖」的**结构性原因** ✗。

【原理】
`positions.csv` 每天记录当时持仓 ✓ ⇒ 按 `symbol` 逐日比 `qty` ✗：

    今日 qty − 昨日 qty > 0  ⇒ buy（增量 ✓）
    今日 qty − 昨日 qty < 0  ⇒ sell（减量 ✓）
    昨日有、今日无            ⇒ sell（全量清仓 ✓，qty 记为昨日持仓 ✓）

⚠️ **盲区**（必须知道 ✗）：若某天**同时买 A 又卖 A** ✓，净变化为 0 ✗
⇒ **反推不出来** ✗ ⇒ 这类只能靠 `trade_log` 手工补 ✓。

【用法】
    py -3.10 scripts/derive_trades.py                 # 打印反推流水
    py -3.10 scripts/derive_trades.py --audit         # 与 trade_log 对账 ✗
    py -3.10 scripts/derive_trades.py --write         # 写 Data/trade_log_derived.csv
    py -3.10 scripts/derive_trades.py --json          # 机器可读
"""
import argparse
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd                                        # noqa: E402

from fg_system import config                               # noqa: E402

#: 反推所需列 ✓
REQUIRED = ("date", "symbol", "qty")

#: 数量容差 ✓（浮点与碎股 ✓）
#: ⚠️ **绝对下限** —— 只挡纯浮点误差 ✓
QTY_TOL = 1e-9

#: 🔴 2026-12-11：**相对容差**（`|Δqty| / 前值` 小于此比例 ⇒ 视为**无交易**）✗
#:   事故：`positions.csv` 的 BTC 行在 10-01 那天有浮点精度差 ⇒
#:     反推出 `2026-10-01|BTC|buy **7.6e-05**`（约 3.6 美元的假交易）✗
#:     ⇒ `QTY_TOL=1e-9` **只挡得住 1e-9** ⇒ 7.6e-05 远大于它 ✗
#:   ⇒ 加相对容差：`7.6e-05 / 0.029976 = 0.25%` ⇒ 0.5% 阈值能挡住 ✓
#:   ⚠️ **不能太大** —— 会掩盖真实的小额调仓 ✗
#:     0.5% 意味着「持仓 1 个币，调仓 0.005 个以下不算」✓
#:     对 crypto 现货（最小下单量通常远大于 0.5%）足够 ✓
#:   ⚠️ 前值为 0 时（首次持有）⇒ 退回绝对容差 ✓
QTY_REL_TOL = 0.005


def _load(name):
    p = os.path.join(config.DATA_DIR, name)
    if not os.path.exists(p):
        return None
    return pd.read_csv(p, dtype={"symbol": str})


_OUT_COLS = ["date", "symbol", "action", "quantity", "price"]


def _derive_one(d):
    """**单个账户**的日期序列上逐日比 `qty` ⇒ 反推成交流水 ✓。

    ⚠️ 只在**该账户自己的**日期序列上比 ✗ —— 这是 2026-12-11 分账户改造的
       核心：股票只在工作日有快照、crypto 每天都有 ✓
    """
    # 同一天同标的可能多行 ⇒ 先按日汇总 ✓
    agg = d.groupby(["date", "symbol"], as_index=False).agg(
        qty=("qty", "sum"),
        price=("price", "last") if "price" in d.columns else ("qty", "size"))

    dates = sorted(agg["date"].unique())
    syms = sorted(agg["symbol"].unique())
    # 🔴 2026-12-11：**这里**不能**改成 `ffill`** ✗（试过，回滚）
    #   事故：`merge_trades` 报 `反推有、合并无 1 笔：2026-12-09|BTC|buy` ✗
    #   我一度以为是 `fillna(0)` 的语义错，改成 `.ffill()` ✗
    #   ⇒ **立刻被 `test_vanished_symbol_is_full_sell` 打回** ✗
    #     那个测试的语义是对的：**标的不再出现在快照里 = 清仓** ✓
    #   ⇒ 真正的根因是**日期轴混用**（股票工作日 / crypto 自然日）✗
    #     而不是「缺失该怎么解读」✗
    #   ⇒ 修法：**分账户各自比**（见 `derive`）✓
    #   ⚠️ 教训：`fillna(0)` 的语义依赖「该账户快照完整」这个**前提**
    #     ⇒ 前提不成立时，该修**前提**，不是改**解读** ✗
    wide = (agg.pivot(index="date", columns="symbol", values="qty")
            .reindex(index=dates, columns=syms).fillna(0.0))   # 缺失 = 无持仓 ✓
    px = (agg.pivot(index="date", columns="symbol", values="price")
          .reindex(index=dates, columns=syms)) if "price" in agg.columns else None

    rows = []
    # 🔴 **首日只作基准** ✗（2026-10-23 实测：本地只有 1 天快照 ✓，
    # 若把首日持仓当成「首次买入」✗ ⇒ 会报出大量**假成交** ✗）
    prev = wide.loc[dates[0]].copy()
    for dt in dates[1:]:
        cur = wide.loc[dt]
        delta = cur - prev
        for sym in syms:
            dv = float(delta.get(sym, 0.0))
            # 🔴 2026-12-11：**绝对 + 相对双容差** ✗
            #   只判绝对 ⇒ `7.6e-05` 的浮点噪音会被当成真交易 ✗
            #   ⇒ 相对前值 0.5% 以内视为「无变化」✓
            #   ⚠️ 前值为 0（首次持有）⇒ 退回绝对容差 ✓
            _base_qty = abs(float(prev.get(sym, 0.0)))
            _tol = max(QTY_TOL, QTY_REL_TOL * _base_qty)
            if abs(dv) <= _tol:
                continue
            rows.append({
                "date": dt,
                "symbol": sym,
                "action": "buy" if dv > 0 else "sell",
                "quantity": round(abs(dv), 8),
                # 🔴 清仓当日快照里已没有该标的 ⇒ 价格记为 `None` ✗
                # （**不要**用昨日价冒充成交价 ✓ —— 那会造出一个不存在的数字 ✗）
                "price": (float(px.loc[dt, sym])
                          if px is not None and pd.notna(px.loc[dt, sym])
                          else None),
            })
        prev = cur
    return pd.DataFrame(rows, columns=_OUT_COLS)


def derive(positions):
    """按 `symbol` 逐日比 `qty` 反推成交流水 ✓（**分账户各自比** ✗）。

    🔴 2026-12-11：**必须分账户** ✗✗✗
      背景：`sync_positions` 改成「股票 = 美东**交易日** / crypto = 美东**自然日**」✓
        ⇒ `positions.csv` 会出现「**只有 crypto** 的日期」（周六/周日）✗
      事故（未分账户时）：补了 12-05/06 的 BTC 行 ⇒
        · 12-04 有 YINN 157、12-05 没有（美股周六不交易）
        · 旧逻辑用**单一日期轴** ⇒ 认为 YINN 在 12-05 **清仓** ✗
        · 12-07 又有 157 ⇒ 认为**重新买入** ✗
        ⇒ 凭空产生 `12-05|YINN|sell` + `12-07|YINN|buy` 两笔假交易 ✗
      ⇒ 修法：**每个账户只在它自己的日期序列上比** ✓
        · 股票：12-04 → 12-07（跳过周末）✓
        · crypto：12-04 → 12-05 → 12-06 → 12-07（逐日）✓
      ⚠️ 单账户（或没有 `account` 列）⇒ 走原逻辑 ✓（兼容旧测试 fixture）

    :returns: `DataFrame[date, symbol, action, quantity, price]` ✓（按日期升序 ✓）
    """
    if positions is None or positions.empty:
        return pd.DataFrame(columns=_OUT_COLS)
    missing = set(REQUIRED) - set(positions.columns)
    if missing:
        raise ValueError("positions 缺少列：%s" % missing)

    d = positions.copy()
    d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
    d["qty"] = pd.to_numeric(d["qty"], errors="coerce").fillna(0.0)

    # 分账户：**各自在各自的日期序列上比** ✓
    if "account" in d.columns and d["account"].nunique(dropna=True) > 1:
        parts = []
        for _acc, _sub in d.groupby("account", sort=True):
            _r = _derive_one(_sub)
            if len(_r):
                parts.append(_r)
        if not parts:
            return pd.DataFrame(columns=_OUT_COLS)
        out = pd.concat(parts, ignore_index=True)
        return (out.sort_values(["date", "symbol"], kind="stable")
                .reset_index(drop=True))
    return _derive_one(d)


def audit(derived, logged, tol=1e-6):
    """与 `trade_log` 对账 ✓：找出「有成交但没记录」与「有记录但没成交」✗。

    :returns: `(unlogged, unmatched)` ✓
              `unlogged` = 反推出但 `trade_log` 无对应行 ✗
              `unmatched` = `trade_log` 有但反推不出 ✗（多为「同日买卖相抵」✓）
    """
    if logged is None or logged.empty:
        return derived.copy(), pd.DataFrame()
    lg = logged.copy()
    lg["date"] = pd.to_datetime(lg["date"]).dt.strftime("%Y-%m-%d")
    lg["key"] = lg["date"] + "|" + lg["symbol"].str.upper() + "|" + lg["action"]
    dr = derived.copy()
    dr["key"] = dr["date"] + "|" + dr["symbol"].str.upper() + "|" + dr["action"]
    unlogged = dr[~dr["key"].isin(set(lg["key"]))].drop(columns=["key"])
    unmatched = lg[~lg["key"].isin(set(dr["key"]))].drop(columns=["key"])
    return unlogged.reset_index(drop=True), unmatched.reset_index(drop=True)


def reconcile(derived=None):
    """MT-72②：反推 vs **权威合并视图**(futu>manual，derived 不参与) 双向比对 ✓。

    只打印差异清单（标的/日期/数量），**不写入、不自动补、不发告警** ✗。
    - 反推有、合并无 ⇒ 经 `merge_trades.classify_miss` 分 exempt/advisory/pending
      （verified=1 公司行动豁免 / verified=0 未核实提示 / 无匹配=疑似漏单待人工）✓
    - 合并有、反推无 ⇒ 正常（快照盲区/同日买卖相抵）✓，仅计数不列全 ✓
    """
    import importlib.util
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location(
        "merge_trades", os.path.join(here, "scripts", "merge_trades.py"))
    mt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mt)

    futu = _load("trade_log_futu.csv")
    manual = _load("trade_log.csv")
    merged = mt.merge(futu, manual)

    dr = derived if derived is not None else pd.DataFrame(
        columns=["date", "symbol", "action", "quantity", "price"])
    mkey = set(merged["date"] + "|" + merged["symbol"].str.upper()
               + "|" + merged["action"])
    d = dr.copy()
    d["key"] = (pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d") + "|"
                + d["symbol"].str.upper() + "|" + d["action"])
    der_keys = set(d["key"])
    miss = sorted(der_keys - mkey)
    extra = sorted(mkey - der_keys)
    exempt, advisory, pending = mt.classify_miss(miss)

    print("=== MT-72 reconcile：反推 vs 权威合并(futu>manual) ===")
    print("  合并 %d 笔 ｜ 反推 %d 笔" % (len(merged), len(dr)))
    print("  🟡 反推有、合并无：%d（豁免 %d / 未核实提示 %d / 待人工 %d）"
          % (len(miss), len(exempt), len(advisory), len(pending)))
    for k in exempt:
        print("     ✓ 已豁免(verified=1 公司行动) %s" % k)
    for k in advisory:
        print("     🟠 未核实(verified=0 仅提示) %s" % k)
    for k in pending:
        row = d[d["key"] == k].iloc[0]
        print("     ✗ 待人工确认 %s 数量=%s（不自动补 ✗）" % (k, row.get("quantity")))
    print("  🔵 合并有、反推无：%d 笔（正常：快照盲区/同日相抵 ✓，不列全）" % len(extra))
    return pending


def main(argv=None):
    ap = argparse.ArgumentParser(description="从持仓快照反推成交流水（不依赖手工记录 ✓）")
    ap.add_argument("--audit", action="store_true", help="与 trade_log 对账 ✗")
    ap.add_argument("--reconcile", action="store_true",
                    help="MT-72②：与**权威合并视图**(futu>manual)双向比对，输出差异"
                         "清单，只告警不写入 ✗")
    ap.add_argument("--write", action="store_true",
                    help="写 Data/trade_log_derived.csv（不覆盖 trade_log ✓）")
    ap.add_argument("--json", action="store_true", help="JSON 输出")
    args = ap.parse_args(argv)

    # MT-72② reconcile 独立分支：只对权威合并视图出差异清单，不依赖快照非空 ✓
    if args.reconcile:
        pos = _load("positions.csv")
        dr = derive(pos) if pos is not None and not pos.empty else None
        reconcile(dr)
        return 0

    pos = _load("positions.csv")
    if pos is None or pos.empty:
        sys.exit("❌ Data/positions.csv 不存在或为空 ✗（本机可能是旧快照 ✓）")

    dr = derive(pos)
    n_days = pos["date"].nunique()
    if dr.empty:
        print("⚠️ 反推出 0 笔成交 ✓")
        print("   快照天数 = %d ⇒ %s"
              % (n_days, "**只有 1 天，无从比较** ✗（首日只作基准 ✓）"
                 if n_days <= 1 else "持仓全程未变 ✓（这本身是个结论 ✓）"))
        return 0

    if args.json:
        print(json.dumps(dr.to_dict("records"), ensure_ascii=False, default=str))
        return 0

    print("反推成交 %d 笔（%s → %s）"
          % (len(dr), dr["date"].min(), dr["date"].max()))
    print("%-12s %-8s %-5s %12s" % ("日期", "标的", "方向", "数量"))
    for _, r in dr.iterrows():
        print("%-12s %-8s %-5s %12.6g"
              % (r["date"], r["symbol"], r["action"], r["quantity"]))

    if args.audit:
        logged = _load("trade_log.csv")
        unlogged, unmatched = audit(dr, logged)
        print("\n=== 与 trade_log 对账 ===")
        print("  trade_log 记录 %d 笔"
              % (0 if logged is None else len(logged)))
        print("  🔴 有成交但**没记录**：%d 笔 ✗" % len(unlogged))
        for _, r in unlogged.iterrows():
            print("     %-12s %-8s %-5s %12.6g"
                  % (r["date"], r["symbol"], r["action"], r["quantity"]))
        print("  🟡 有记录但反推不出：%d 笔（多为同日买卖相抵 ✓）"
              % len(unmatched))
        for _, r in unmatched.iterrows():
            print("     %-12s %-8s %-5s"
                  % (r["date"], r["symbol"], r.get("action", "")))

    if args.write:
        out = os.path.join(config.DATA_DIR, "trade_log_derived.csv")
        dr.to_csv(out, index=False, encoding="utf-8")
        print("\n✅ 已写 %s（**不覆盖** trade_log.csv ✓）" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
