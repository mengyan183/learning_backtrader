#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""11 条「已过期」adopted 假说的**逐条复检**（2026-12-02）。

【为什么下发】
  `Data/features.csv` / `positions.csv` / `accounts.csv` 均**未被 git 跟踪** ✗
  ⇒ Windows 侧是旧副本（`features.csv` 只到 2026-09-18）✗
  ⇒ 必须读 Mac 上的完整数据 ✓

【两类假说，复检方式不同】
  · **规律型**（H-010/013/014/015/019/021/045）⇒ 用**全部历史**重算
      ⇒ 仍成立 = `adopted` 维持；不成立 = `expired`
  · **事件型**（H-061/063/074）⇒ 只在**指定窗口**内验证
      ⇒ 它们是「那一天发生了什么」的记录，**不是可复用规律** ✗
      ⇒ 建议状态改 `observed`（一次性观察，不需定期复检）
  · **schema 依赖**（H-053）⇒ 依赖的 `threshold` 列**已不存在**
      ⇒ 无法复检 ⇒ 标 `expired`（列已废弃）

【只读】只读 CSV，不改任何文件 ✓
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import pandas as pd                 # noqa: E402

DATA = REPO / "Data"


def _f():
    return pd.read_csv(DATA / "features.csv", parse_dates=["date"])


def _p():
    return pd.read_csv(DATA / "positions.csv", parse_dates=["date"])


# ---------------------------------------------------------------- 规律型
def h010(f):
    """档位切换由 fg_index 穿越 [20,40,60,80] 驱动，相邻 zone 重叠率 ≤20%"""
    g = f.dropna(subset=["zone", "fg_index"]).groupby("zone")["fg_index"]
    rng = {z: (s.min(), s.max()) for z, s in g}
    zs = sorted(rng)
    worst, detail = 0.0, []
    for a, b in zip(zs, zs[1:]):
        lo = max(rng[a][0], rng[b][0])
        hi = min(rng[a][1], rng[b][1])
        if hi <= lo:
            detail.append("%.0f/%.0f 不重叠" % (a, b))
            continue
        # 重叠宽度 / 较窄区间宽度 ✓
        narrow = min(rng[a][1] - rng[a][0], rng[b][1] - rng[b][0]) or 1e-9
        ov = (hi - lo) / narrow
        worst = max(worst, ov)
        detail.append("%.0f/%.0f 重叠 %.0f%%" % (a, b, ov * 100))
    v = "维持" if worst <= 0.20 else "**expired**（重叠 %.0f%% > 20%%）" % (worst * 100)
    return v, "%d 档 | %s" % (len(zs), "; ".join(detail[:3]))


def h013(f):
    """恐惧贪婪滚动 10 日高低差：切换后（09-28）收窄 ✓

    🔴 2026-12-02：**必须用等长窗口** ✗
      事故：第一版用「切换前**全部** 1745 天 vs 切换后 46 天」⇒
        前 18.58 → 后 23.36 ⇒ 判 `expired` ✗
      但 **1745 天跨了 2016-2026 十几次档位切换** ⇒ 前面的均值被
        不同市场环境**稀释**了，和「切换后 46 天」**不可比** ✗
      ⇒ 改成：切换前只取**最近 len(post) 天**（等长）✓
      ⇒ 这才是假说本意「以切换点为界，前后两段比较」✓
    """
    s = f.dropna(subset=["fg_index"]).set_index("date")["fg_index"].sort_index()
    amp = (s.rolling(10).max() - s.rolling(10).min()).dropna()
    cut = pd.Timestamp("2026-09-28")
    pre_all, post = amp[amp.index < cut], amp[amp.index >= cut]
    if post.empty or pre_all.empty:
        return "?", "分段为空（前 %d / 后 %d）" % (len(pre_all), len(post))
    pre = pre_all.tail(len(post))          # **等长** ✓
    a, b = pre.mean(), post.mean()
    v = "维持" if b < a else "**expired**（后 %.2f ≥ 前 %.2f）" % (b, a)
    return v, "等长 n=%d | 切换前 %.2f → 切换后 %.2f（差 %+.2f）" % (
        len(post), a, b, b - a)


def h014(f):
    """zone=2 与 zone=3 的 fg_index 区间**不重叠**"""
    g = f.dropna(subset=["zone", "fg_index"]).groupby("zone")["fg_index"]
    if 2.0 not in g.groups or 3.0 not in g.groups:
        return "?", "缺 zone=2 或 3"
    a, b = g.get_group(2.0), g.get_group(3.0)
    ov = min(a.max(), b.max()) > max(a.min(), b.min())
    v = "**expired**（区间重叠）" if ov else "维持"
    return v, "z2[%.1f,%.1f] z3[%.1f,%.1f]" % (a.min(), a.max(), b.min(), b.max())


def h015(f):
    """zone 降档时 core_position 同向升高（反向绑定）"""
    d = f.dropna(subset=["zone", "core_position"]).sort_values("date")
    bad = 0
    tot = 0
    for i in range(1, len(d)):
        dz = d["zone"].iloc[i] - d["zone"].iloc[i - 1]
        dc = d["core_position"].iloc[i] - d["core_position"].iloc[i - 1]
        if dz == 0:
            continue
        tot += 1
        # zone 降 ⇒ core 应升（dc > 0）
        if dz < 0 and dc <= 0:
            bad += 1
        if dz > 0 and dc >= 0:
            bad += 1
    if not tot:
        return "?", "无档位切换"
    v = "维持" if bad == 0 else "**expired**（%d/%d 违反）" % (bad, tot)
    return v, "切换 %d 次，违反 %d 次" % (tot, bad)


def h019(f):
    """zone 与 fg_index 秩相关 |ρ| ≥ 0.5"""
    d = f.dropna(subset=["zone", "fg_index"])
    if len(d) < 5:
        return "?", "样本 %d" % len(d)
    rho = d["zone"].corr(d["fg_index"], method="spearman")
    v = "维持" if abs(rho) >= 0.5 else "**expired**（|ρ|=%.2f < 0.5）" % abs(rho)
    return v, "spearman ρ=%.3f（n=%d）" % (rho, len(d))


def h021(f):
    """zone=2 的行 fg_index 全部 < 相邻 zone=3 行"""
    d = f.dropna(subset=["zone", "fg_index"]).sort_values("date")
    z3 = d[d["zone"] == 3.0]["fg_index"]
    z2 = d[d["zone"] == 2.0]["fg_index"]
    if z3.empty or z2.empty:
        return "?", "缺 zone=2 或 3"
    bad = int((z2 >= z3.min()).sum())
    v = "维持" if bad == 0 else "**expired**（%d 行 z2 ≥ min(z3)）" % bad
    return v, "z2 %d 行 / z3 %d 行，违反 %d" % (len(z2), len(z3), bad)


def h045(p):
    """GDXU 占比 > 20% 且为最大敞口（10-11/10-13/10-20）"""
    out = []
    ok = True
    for ds in ("2026-10-11", "2026-10-13", "2026-10-20"):
        g = p[p["date"] == pd.Timestamp(ds)]
        if g.empty:
            out.append("%s 无快照" % ds[5:])
            continue
        tot = g["market_value"].sum()
        if not tot:
            continue
        sh = g.set_index("symbol")["market_value"] / tot
        if "GDXU" not in sh.index:
            out.append("%s 无 GDXU" % ds[5:])
            continue
        gd = sh["GDXU"]
        top = sh.idxmax()
        if gd <= 0.20 or top != "GDXU":
            ok = False
        out.append("%s GDXU %.1f%%%s" % (ds[5:], gd * 100,
                                         "★" if top == "GDXU" else "（top=%s）" % top))
    v = "维持" if ok else "**expired**（不再 >20% 或非最大）"
    return v, "; ".join(out)


# ---------------------------------------------------------------- 事件型
def h061(f):
    """zone 在 10-14 降至 1.0 后连续 ≥3 交易日"""
    d = f.dropna(subset=["zone"]).set_index("date")["zone"].sort_index()
    w = d[(d.index >= "2026-10-13") & (d.index <= "2026-10-22")]
    if w.empty:
        return "?", "窗口无数据"
    ones = int((w == 1.0).sum())
    v = ("当时成立" if ones >= 3 else "**expired**（仅 %d 天 =1.0）" % ones)
    return v, "10-13~10-22 zone 序列 %s" % [float(x) for x in w.values]


def h063(p):
    """AXTX 10-14→10-15 跌幅 14.16%，其他杠杆标的绝对值都更小"""
    g = p[p["date"].isin([pd.Timestamp("2026-10-14"),
                          pd.Timestamp("2026-10-15")])]
    if g["date"].nunique() < 2:
        return "?", "两日快照不全"
    piv = g.pivot_table(index="symbol", columns="date", values="price")
    if piv.shape[1] < 2:
        return "?", "两日快照不全"
    ret = (piv.iloc[:, 1] / piv.iloc[:, 0] - 1).dropna()
    if "AXTX" not in ret.index:
        return "?", "无 AXTX"
    a = abs(ret["AXTX"])
    others = ret.drop("AXTX").abs()
    bigger = others[others >= a]
    v = ("当时成立" if bigger.empty
         else "**expired**（%s 更大）" % ",".join(bigger.index[:3]))
    return v, "AXTX %.2f%% | 其他最大 %.2f%%" % (
        ret["AXTX"] * 100, others.max() * 100 if len(others) else 0)


def h074(f):
    """fg_index 由 ≥59 回落至 13 期间，circuit_breaker/extreme 全 False"""
    d = f.dropna(subset=["fg_index"]).set_index("date").sort_index()
    w = d[(d.index >= "2026-10-05") & (d.index <= "2026-10-16")]
    if w.empty:
        return "?", "窗口无数据"
    cols = [c for c in ("circuit_breaker", "extreme") if c in w.columns]
    if not cols:
        return "?", "缺布尔列"
    n_true = int((w[cols].astype(str).apply(
        lambda s: s.str.lower() == "true")).sum().sum())
    v = ("当时成立" if n_true == 0 else "**expired**（%d 个 True）" % n_true)
    return v, "10-05~10-16 %d 行，True %d 个" % (len(w), n_true)


# ---------------------------------------------------------------- schema 依赖
def h053(f):
    """zone ↔ threshold 一致率 100%"""
    if "threshold" not in f.columns:
        return "**expired**（`threshold` 列已不存在）", \
               "features.csv 无该列 ⇒ schema 已变更 ⇒ 无法复检"
    return "?", "该列存在，需人工确认口径"


def main():
    f, p = _f(), _p()
    print("features %d 行（%s→%s）| positions %d 行（%s→%s）\n"
          % (len(f), f["date"].min().date(), f["date"].max().date(),
             len(p), p["date"].min().date(), p["date"].max().date()))
    jobs = [
        ("H-010", "规律", lambda: h010(f)),
        ("H-013", "规律", lambda: h013(f)),
        ("H-014", "规律", lambda: h014(f)),
        ("H-015", "规律", lambda: h015(f)),
        ("H-019", "规律", lambda: h019(f)),
        ("H-021", "规律", lambda: h021(f)),
        ("H-045", "规律", lambda: h045(p)),
        ("H-053", "schema", lambda: h053(f)),
        ("H-061", "事件", lambda: h061(f)),
        ("H-063", "事件", lambda: h063(p)),
        ("H-074", "事件", lambda: h074(f)),
    ]
    n_keep = n_exp = 0
    for hid, kind, fn in jobs:
        try:
            verdict, ev = fn()
        except Exception as e:                      # noqa: BLE001
            verdict, ev = "?", "%s: %s" % (type(e).__name__, str(e)[:80])
        if "expired" in verdict:
            n_exp += 1
        elif "维持" in verdict or "成立" in verdict:
            n_keep += 1
        print("%s [%s] %s" % (hid, kind, verdict))
        print("      %s" % ev)
    print("\n" + "=" * 46)
    print("可维持 %d / 建议 expired %d / 未知 %d"
          % (n_keep, n_exp, len(jobs) - n_keep - n_exp))
    print("⚠️ 「事件型」是**一次性观察** ⇒ 建议状态改 `observed`（不需定期复检）✗")
    return 0


if __name__ == "__main__":
    sys.exit(main())
