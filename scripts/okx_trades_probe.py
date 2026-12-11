#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 OKX 最新持仓 / 余额 / 成交明细，并补记 12-03 的 BTC 卖出（2026-12-04）。

【为什么需要】
  12-03 的 BTC 持仓消失，已确认是**真平仓**（`/account/positions` code=0 且 0 条）✗
  但 `trade_log.csv` **手工流水停在 2026-10-01** ⇒ 没有卖出记录 ✗
  ⇒ `merge_trades --audit` 永远 rc=1（快照能推到 12-03，流水只到 10-01）✗

【本脚本做三件事】
  ① `/api/v5/account/positions`  —— 最新持仓（确认无 BTC）
  ② `/api/v5/account/balance`    —— 余额（看借币是否还清）
  ③ `/api/v5/trade/fills-history` —— **成交明细**（含 12-03 的 BTC 卖出）
     ⇒ 有真实成交 ⇒ 打印候选；`--apply` 才写进 `trade_log.csv` ✓
     ⇒ **拿不到就不补**（绝不编价格 ✗ —— 编了会污染对账）

【为什么用 `fills-history` 而不是 `fills`】
  `/trade/fills` 只返回**最近 3 天** ✗；`fills-history` 返回**3 个月** ✓

【安全】
  · OKX 只调**只读**接口 ✓
  · 不打印密钥（只报 creds 键数）✓
  · `trade_log.csv` 只在 `--apply` 时**追加**，不重写 ✓
  · 已有同日同标的同方向的记录 ⇒ **跳过**（幂等）✓
"""
from __future__ import annotations

import argparse
import importlib.util as u
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
TRADE_LOG = REPO / "Data" / "trade_log.csv"
#: 只关心这个时点之后的成交 ✓（12-02 收盘后到 12-03）
SINCE = datetime(2026, 12, 2, tzinfo=timezone.utc)


def _load_sp():
    spec = u.spec_from_file_location(
        "sp", str(REPO / "scripts" / "sync_positions.py"))
    sp = u.module_from_spec(spec)
    spec.loader.exec_module(sp)
    return sp


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def s_positions(sp, creds):
    print("\n### ① 最新持仓")
    try:
        r = sp._okx_request(creds, "/api/v5/account/positions")
    except Exception as e:                       # noqa: BLE001
        print("  ❌ 接口异常：%s: %s" % (type(e).__name__, str(e)[:150]))
        return
    code, data = r.get("code"), r.get("data") or []
    print("  code=%s msg=%s | 条数 **%d**" % (code, r.get("msg"), len(data)))
    for p in data:
        print("     %-16s pos=%-12s avgPx=%-10s markPx=%s"
              % (p.get("instId"), p.get("pos"), p.get("avgPx"), p.get("markPx")))
    if code == "0" and not data:
        # 🔴 2026-12-07：**文案改掉** ✗
        #   原文写「**确认无持仓**（BTC 已平）」⇒ **误导** ✗
        #   `/account/positions` 只返回**杠杆/合约仓位**，
        #   **不含现货余额** ⇒ 返回 0 条**不等于**「没币」✗
        #   实测：这里 0 条，而 ② 的 `balance` 里有 `BTC 0.029976` ✓
        #   ⇒ 我就是被这句误导，一开始误判「BTC 被平仓」✗
        print("  ⇒ 无**杠杆/合约**仓位 ✓（现货余额见 ②；0 条≠没币 ✗）")


def s_balance(sp, creds):
    print("\n### ② 余额（看借币是否还清）")
    try:
        r = sp._okx_request(creds, "/api/v5/account/balance")
    except Exception as e:                       # noqa: BLE001
        print("  ❌ 接口异常：%s: %s" % (type(e).__name__, str(e)[:150]))
        return
    print("  code=%s" % r.get("code"))
    for acc in (r.get("data") or []):
        print("     totalEq=%s  isoEq=%s" % (acc.get("totalEq"), acc.get("isoEq")))
        for d in (acc.get("details") or []):
            if _num(d.get("eq")) in (0, None) and _num(d.get("cashBal")) in (0, None):
                continue
            print("     %-6s eq=%-14s cashBal=%-14s avail=%-14s upl=%s"
                  % (d.get("ccy"), d.get("eq"), d.get("cashBal"),
                     d.get("availBal"), d.get("upl")))


def s_fills(sp, creds):
    """返回 [(日期, 标的, side, 数量, 价格)] ✓ 只留 SINCE 之后的。

    🔴 2026-12-11：**不要按 `fillId` 去重** ✗✗✗（试过，已回滚）
      我一度以为 `trade_log` 的 `sell 0.059952` 是
      「`SPOT` + `MARGIN` 同一批成交被算两次」（`0.059952 = 2 × 0.02997601`）✗
      于是加了 `fillId` 去重 ✗

      **但实测证明这个推断是错的**（`probe_fillid.py`，2026-12-11）：
        SPOT   ordId：4153805706396790785 / 4153710675312865281 /
                      4153709109528850433 / 4153688208741593089 /
                      4153673259671711746（**5 个不同订单**）
        MARGIN ordId：4153665929034952707（**1 个订单**）
        ⇒ **ordId 交集 0 个** ⇒ **两批独立成交** ✓
        ⇒ `SPOT sell 0.02997601` + `MARGIN sell 0.02997600`
          = **0.05995201** ≈ 原值 `0.059952` ✓ **原值是对的** ✓

      旁证：
        · 卖价：`SPOT` `52939.8/53816.4` vs `MARGIN` `54293.8`
          ⇒ 差 2.6% ⇒ 同一批的话价格该相同 ✗
        · 净持仓：`0.045 − 0.05995201 = −0.01495201`
          ⇒ `0.029976 − 0.01495201 = 0.01502399`
          ⇒ 快照 `0.014988` ⇒ 差 `0.000036`（手续费）✓

      ⚠️ 而且 OKX **不返回 `fillId`**（实测全是 `None`）✗
        ⇒ 去重只能退回 `(instId, ts, fillSz, fillPx, side)` 组合键 ✗
        ⇒ 一旦某天 `ts` 相同就会**误删真实成交** ✗
      ⇒ **撤掉去重，恢复原样** ✓（`SPOT`/`MARGIN` 都要累加）
    """
    print("\n### ③ 成交明细（fills-history）")
    out = []
    for inst_type in ("SPOT", "MARGIN", "SWAP"):
        path = ("/api/v5/trade/fills-history?instType=%s&limit=50"
                % inst_type)
        try:
            r = sp._okx_request(creds, path)
        except Exception as e:                   # noqa: BLE001
            print("  %-6s ❌ %s: %s" % (inst_type, type(e).__name__,
                                        str(e)[:110]))
            continue
        code, data = r.get("code"), r.get("data") or []
        print("  %-6s code=%s | 条数 **%d**" % (inst_type, code, len(data)))
        for f in data:
            ts = _num(f.get("ts"))
            if not ts:
                continue
            dt = datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
            if dt < SINCE:
                continue
            qty, px = _num(f.get("fillSz")), _num(f.get("fillPx"))
            if qty is None or px is None:
                continue
            out.append((dt.astimezone(timezone(timedelta(hours=8))).date().isoformat(),
                        f.get("instId"), f.get("side"), qty, px))
    print("\n  ⇒ 12-02 之后的成交 **%d** 条" % len(out))
    for d, inst, side, qty, px in out:
        print("     %s %-16s %-4s qty=%-12g px=%g" % (d, inst, side, qty, px))
    return out


def s_apply(fills, apply):
    print("\n### ④ 补记到 trade_log.csv")
    btc = [f for f in fills if "BTC" in str(f[1]).upper()]
    if not btc:
        print("  ⚠️ **没有 BTC 成交记录** ⇒ **不补**（绝不编价格）✗")
        print("     ⇒ 可能是 OKX 只保留 3 个月、或该笔是**强平**（走"
              " `/trade/orders-history` 而非 fills）")
        return
    # 🔴 2026-12-04：**按方向聚合为净额，不照抄 8 条 fill** ✗
    #   实测 12-03 的 8 条 fill 里：
    #     · `sell 7.601e-05`（4.09 USDT）是**手续费扣币**，不是成交 ✗
    #     · 其余是**一笔大单的撮合碎片**，不是 8 次操作 ✗
    #   ⇒ 照抄会让「卖出总量」虚增、且 `merge_trades` 对账更难 ✗
    #   ⇒ **按方向聚合**：`derived` 反推的是**净数量变化**（-0.01495），
    #     2 条净额正好匹配 ✓
    #   ⚠️ `reason` 用 `okx_fills_agg`（自证是聚合的）—— `merge_trades`
    #     **不解析 `reason`**（已 grep 确认）⇒ 可自由取值 ✓
    # 🔴 2026-12-07：**必须按 (日期, 标的, 方向) 分组** ✗
    #   事故：原来只按 `side` 分组 ⇒ 12-03 和 12-05 两天的成交被
    #     **聚合成一条**（日期取 `grp[0][0]` = 12-03）✗
    #   实测（2026-12-07 探针）：12-03 有 8 笔、**12-05 还有 1 笔**
    #     `buy 0.015 @ 42000` ⇒ 若混在一起，12-05 那笔会被算进 12-03 ✗
    #   ⇒ 用 `(date, instId, side)` 作分组键 ✓
    exist = TRADE_LOG.read_text(encoding="utf-8").splitlines()
    rows = []
    _groups = {}
    for _f in btc:
        _groups.setdefault((_f[0], _f[1], _f[2]), []).append(_f)
    for (d, inst, side), grp in sorted(_groups.items()):
        q = sum(x[3] for x in grp)
        amt = sum(x[3] * x[4] for x in grp)
        if q <= 0:
            continue
        line = "%s,%s,%s,%g,%.2f,okx_fills_agg" % (d, inst, side, q, amt / q)
        dup = any((r.split(",")[:3] == line.split(",")[:3]) for r in exist)
        if dup:
            print("  ⏭ 已存在，跳过：%s" % line)
            continue
        rows.append(line)
        print("  %s %s  ← 聚合 %d 条"
              % ("✅ 待追加" if apply else "📝 dry-run", line, len(grp)))
    if not rows:
        print("  （无需追加）")
        return
    if not apply:
        print("\n  [dry-run] 加 `--apply` 才写入 ✓")
        return
    with TRADE_LOG.open("a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(r + "\n")
    print("\n  ✅ 已追加 %d 行到 %s" % (len(rows), TRADE_LOG.name))


def s_bills(sp, creds):
    """查**资金流水**（`/asset/bills`）—— 成交之外的钱去哪了 ✓。

    🔴 2026-12-11：**对账算不平的第三类原因：转账** ✗✗
      事故：12-03 的 BTC 数量对不上
        · 12-02 持仓          0.029976
        · 12-03 OKX 净成交    +0.01502399（buy 0.045 − sell 0.02997601）
        · ⇒ 12-03 应有        **0.04499999**
        · 而快照是            **0.014988**
        · ⇒ 差 **0.030012** ✗
      而 `fills-history` **只含成交，不含转账/提币** ✗
      ⇒ 必须查 `/asset/bills`（资金流水）才能看到那 0.03 BTC 去哪了 ✓

    `type` 字段（OKX 文档）：
      `1` 充值 / `2` 提币 / `3` 划转（母子账户）/ `4` 小额资产兑换 /
      `5` 交易 / `6` 闪兑 / `7` 大宗交易 / `8` 价差交易 / `9` 借币 /
      `10` 还币 / `11` 系统换币 / `12` 策略划拨 / `13` 大宗交易划拨 /
      `14` 跨币种保证金 / `15` 交割 / `16` 行权 / `17` 期权行权 /
      `18` 资金费 / `19` 自动换币 / `20` 自动借币 / `22` 手动换币 /
      `24` 跟单 / `25` 跟单划转
    ⚠️ **只打印，不写表** —— 转账是「账户间划转」，不是「交易」✗
       要进 `trade_log` 得先想清楚语义（本次不做）✓
    """
    print("\n### ⑤ 资金流水（`/asset/bills`）—— 查**转账/提币**")
    _TYPES = {1: "充值", 2: "提币", 3: "划转", 4: "小额兑换",
              5: "交易", 6: "闪兑", 9: "借币", 10: "还币",
              11: "系统换币", 14: "跨币种保证金", 22: "手动换币"}
    try:
        r = sp._okx_request(creds, "/api/v5/asset/bills?limit=100")
        rows = (r.get("data") or [])
        print("  code=%s | 条数 **%d**" % (r.get("code"), len(rows)))
        if not rows:
            print("  ⇒ **无资金流水** ✓")
            return
        _hit = []
        for x in rows:
            ts = _num(x.get("ts"))
            if not ts:
                continue
            dt = datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
            if dt < SINCE:
                continue
            _hit.append((dt, x))
        print("  ⇒ 12-02 之后 **%d** 条" % len(_hit))
        for dt, x in sorted(_hit, key=lambda y: y[0]):
            _t = _num(x.get("type"))
            _t_txt = _TYPES.get(int(_t) if _t is not None else -1,
                                "type=%s" % x.get("type"))
            _amt = _num(x.get("balChg")) or 0.0
            _bal = _num(x.get("bal"))
            _d8 = dt.astimezone(timezone(timedelta(hours=8))).date().isoformat()
            print("     %-12s %-6s %-12s balChg=%-16g bal=%s"
                  % (_d8, _t_txt, x.get("ccy"), _amt, _bal))
        # 只看「非交易」类的合计（转账/提币才是对账缺口的嫌疑）
        _non_trade = [(d, x) for d, x in _hit
                      if int(_num(x.get("type")) or 0) != 5]
        if _non_trade:
            print("\n  ⚠️ **非交易类流水 %d 条**（转账/提币/换币等）✗"
                  % len(_non_trade))
            print("     ⇒ 这些**不会出现在 `fills-history`** ⇒")
            print("       快照变化 ≠ 成交净额时，先看这里 ✓")
        else:
            print("\n  ⇒ 全部是交易类（`type=5`）⇒ 无转账 ✓")
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="把 OKX 真实成交追加到 trade_log.csv")
    args = ap.parse_args()

    sp = _load_sp()
    creds = sp._okx_creds()
    if not creds:
        print("❌ 凭据文件不存在（~/.okx_credentials.json）⇒ 无法查询")
        return 1
    print("✅ creds 已加载（%d 个键，**不打印内容**）" % len(creds))

    s_positions(sp, creds)
    s_balance(sp, creds)
    fills = s_fills(sp, creds)
    s_apply(fills, args.apply)
    # 🔴 2026-12-11：**查转账** —— `fills-history` 不含转账 ⇒
    #   快照变化 ≠ 成交净额时，答案常在这里 ✓
    s_bills(sp, creds)
    return 0


if __name__ == "__main__":
    sys.exit(main())
