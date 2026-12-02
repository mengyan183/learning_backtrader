#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`adopted` 假说的**定期复检**检查（2026-12-02）。

【为什么需要】
  事故：H-002「负现金会持续」2026-10 标 `adopted`（历史 37/46 天为负 ✓）
  但 2026-12-02 复核发现**已反转**（近 10 天仅 1 天负，最新 +2,859）✗
  ⇒ `adopted` 是**永久状态**，没有时效 ⇒ 结论会**悄悄过期** ✗
  ⇒ 用户裁定：加定期复检机制 ✓

【怎么做（零维护）】
  **不改表格结构**（避免破坏 `hyp_fix_status.py` 的精确匹配）✗
  ⇒ 从**备注列**里提取「复核」附近的日期，取最大值当**最后复核日** ✓
  ⇒ 距今天数 > `STALE_DAYS` ⇒ 报「需复检」✓
  ⚠️ 只匹配「复核」前后 40 字内的日期 —— 避免把「源自 2026-10-01 LLM 体检」
    这类**登记日期**误当成复核日 ✓

【只读】只读 `hypotheses.md`，不写任何文件 ✓

【状态语义（2026-12-02 新增 `observed`）】
  · `adopted`   —— **结构性规律** ⇒ **需定期复检** ✓
  · `observed`  —— **一次性观察**（如「AXTX 那天跌了 14%」）⇒ **不复检** ✗
      理由：它描述的是「某天发生了什么」，不是「可复用规律」✗
      「定期复检」对它毫无意义（复检那一天的事能得出什么？）✗
  · `expired`   —— 已失效（结论过时或依赖的列已废弃）⇒ 不复检 ✓
  · `open` / `verifying` —— 待验证 ⇒ 也检查（可能被遗忘）✓
  ⇒ 本脚本只查 `adopted` / `open` / `verifying` 三类 ✓
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MD = REPO / "evolution" / "hypotheses.md"

#: 超过这个天数未复核 ⇒ 报 stale ✓
#   ⚠️ 30 天：`adopted` 的结论通常与「当前市况」相关，一个月足够变天 ✗
STALE_DAYS = 30
#: 🔴 2026-12-02：**复核动作的同义词** ✗
#   事故：只匹配「复核」二字 ⇒ 23 条 adopted **全部报「无复核记录」** ✗
#   实测（H-010/H-045/H-077 的备注）实际用的词是：
#     「**实测**」「**口径更正**」「**口径修订**」「**处置**」「**重判**」
#   ⇒ 这些都是「复核动作」的同义表达 ✓
#   ⚠️ **不含「登记」** —— 那是首次登记（`evolve_review` 自动写），不是复核 ✗
#   ⚠️ 也不含「验证」 —— 太宽，会匹配到「待验证」这类未来时态 ✗
REVIEW_WORDS = ("复核", "实测", "口径更正", "口径修订", "处置", "重判")


def _review_dates(note):
    """从备注里取**复核动作**附近的日期集合 ✓"""
    out = set()
    s = str(note or "")
    for w in REVIEW_WORDS:
        for m in re.finditer(re.escape(w), s):
            seg = s[max(0, m.start() - 40): m.start() + 60]
            for d in re.findall(r"(20\d{2}-\d{2}-\d{2})", seg):
                out.add(d)
    return out


def main():
    import datetime as dt
    today = dt.date.today()
    if not MD.is_file():
        print("❌ 文件不存在：%s" % MD)
        return 1
    rows = []
    for ln in MD.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if not s.startswith("|"):
            continue
        p = s.split("|")
        if len(p) < 9:
            continue
        hid = p[1].strip()
        if not re.match(r"^H-\d+$", hid):
            continue
        status = p[6].strip()
        dates = _review_dates(p[7])
        last = max(dates) if dates else ""
        age = None
        if last:
            try:
                age = (today - dt.date.fromisoformat(last)).days
            except ValueError:
                age = None
        rows.append((hid, status, last, age))

    adopted = [r for r in rows if r[1] == "adopted"]
    print("### 假说总数 %d（adopted %d）" % (len(rows), len(adopted)))
    print("复检阈值：**%d 天**\n" % STALE_DAYS)

    print("| ID | 状态 | 最后复核 | 天数 | 判定 |")
    print("|---|---|---|---|---|")
    stale = []
    for hid, status, last, age in rows:
        if status not in ("adopted", "open", "verifying"):
            continue
        if not last:
            mark = "⚠️ **无复核记录**"
            if status == "adopted":
                stale.append(hid)
        elif age is not None and age > STALE_DAYS:
            mark = "❌ **stale（需复检）**"
            stale.append(hid)
        else:
            mark = "✅ 新鲜"
        print("| %s | %s | %s | %s | %s |"
              % (hid, status, last or "—",
                 ("%d" % age) if age is not None else "—", mark))

    print()
    # 🔴 2026-12-02：**「从未复核」与「已过期」分开** ✗
    #   两者问题不同：
    #     · 已过期 ⇒ **结论可能已失效** ⇒ 必须复检（返回 1，阻断）✗
    #     · 从未复核 ⇒ 缺记录，但可能刚登记不久 ⇒ 只提示（返回 0）✓
    #   若混在一起报，23 条全 stale ⇒ 噪音太大，没人会看 ✓
    never = [h for h, st, last, _a in rows
             if st in ("adopted", "open", "verifying") and not last]
    over = [h for h, st, last, a in rows
            if st in ("adopted", "open", "verifying")
            and last and a is not None and a > STALE_DAYS]
    if over:
        print("❌ **%d 条已过期**（超 %d 天未复核）：%s"
              % (len(over), STALE_DAYS, ", ".join(over)))
        print("   ⇒ 复检后请在下表备注里追加「YYYY-MM-DD 复核：结论」✓")
        print("   ⇒ 若已失效 ⇒ 状态改 `expired`（不是 falsified ✗）")
    if never:
        print("⚠️ **%d 条无复核记录**（可能刚登记）：%s"
              % (len(never), ", ".join(never)))
        print("   ⇒ 不阻断；首次复检后补记日期即可 ✓")
    if over:
        return 1
    if never:
        print("\n（无「已过期」项 ⇒ 不算失败 ✓）")
        return 0
    print("✅ 全部新鲜（无超期项）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
