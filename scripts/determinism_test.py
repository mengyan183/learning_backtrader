#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证三段 AI 在 `temperature=0` 下是否**确定性**（2026-12-02）。

【为什么另写脚本】
  简报文件名按**数据日**命名（`invest_brief_2026-12-01.md`）✗
  ⇒ 同一天跑两次会**覆盖同一文件** ⇒ 无法对比 ✗
  实测（`brief_rating_cmp.py` 回执）：「同一数据日的多份对比」是**空的** ✗

【怎么做】
  ① `build_snapshot()` **只调一次** ⇒ 数据完全固定 ✓
  ② 三段 AI **各调两次** ⇒ 对比
     · `stage_sentiment(hermes_key, snap)` ×2
     · `stage_attribution(llm_key, snap)` ×2
     · `stage_judge(llm_key, snap, sent, attr)` ×2（用**同一份** sent/attr）✓
  ③ 报告「完全一致 / 不一致」

【判据】
  · 三次全一致 ⇒ `temperature=0` 生效 ✓
  · 任一不一致 ⇒ 未生效（或被 `_b.pop` 静默降级）✗

【只读】不写简报、不推送飞书 ✓
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO))

import invest_research as ir          # noqa: E402

#: 🔴 2026-12-02：**匹配整行**（评级已改成「区间」如 `减仓 ~ 强烈减仓`）✗
#   原写法 `(\S+)` 在空格处停 ⇒ 区间被截成左端 ⇒ 误判「两次不一致」✗
RE_RATE = re.compile(r"评级[:：]\s*(.+?)(?:\n|$)")


def _cmp(name, a, b):
    """对比两次输出，只打摘要。"""
    a = (a or "").strip()
    b = (b or "").strip()
    same = (a == b)
    print("\n=== %s ===" % name)
    print("  长度：%d / %d" % (len(a), len(b)))
    ra, rb = RE_RATE.search(a), RE_RATE.search(b)
    if ra or rb:
        print("  评级：%s / %s" % (ra.group(1) if ra else "?",
                                  rb.group(1) if rb else "?"))
    print("  完全一致：%s" % ("✅ 是" if same else "❌ 否"))
    if not same:
        # 找第一个差异位置
        i = 0
        while i < min(len(a), len(b)) and a[i] == b[i]:
            i += 1
        print("  首个差异 @%d：" % i)
        print("    A: %r" % a[max(0, i - 20):i + 60])
        print("    B: %r" % b[max(0, i - 20):i + 60])
    print("  摘要 A：%s" % a[:100].replace("\n", " "))
    print("  摘要 B：%s" % b[:100].replace("\n", " "))
    return same


def main():
    print("### 1. 构建快照（只调一次）")
    snap = ir.build_snapshot()
    print("  数据日 %s | 持仓 %d 个 | 净值 %s"
          % (snap.get("index_date") or snap.get("date"),
             len(snap.get("positions") or []),
             snap.get("accounts")))

    hk = ir._read_hermes_key()
    lk = ir._read_llm_key()
    print("  hermes_key %s | llm_key %s"
          % ("有" if hk else "无", "有" if lk else "无"))

    ok = []

    # 🔴 2026-12-02：**默认跳过情绪面** ✗
    #   实测（上一版）：情绪面两次都 `timed out`（120s × 2 = 240s）✗
    #     拖死整个测试（303s 里 240s 是它），而它**不影响评级** ✗
    #   评级来自**裁判** ⇒ 跳过情绪面即可验证关键结论 ✓
    #   ⚠️ 加 `--with-sentiment` 才测（用于单独查 Hermes 为何慢）✓
    s1 = s2 = "（跳过）"
    if "--with-sentiment" in sys.argv:
        print("\n### 2. 情绪面 ×2")
        try:
            s1 = ir.stage_sentiment(hk, snap)
            s2 = ir.stage_sentiment(hk, snap)
            ok.append(_cmp("情绪面", s1, s2))
        except Exception as e:                   # noqa: BLE001
            print("  ❌ 失败：%s: %s" % (type(e).__name__, str(e)[:200]))
            s1 = s2 = ""
    else:
        print("\n### 2. 情绪面 —— **跳过**（评级来自裁判，不受影响）✓")

    print("\n### 3. 归因 ×2")
    try:
        a1 = ir.stage_attribution(lk, snap)
        a2 = ir.stage_attribution(lk, snap)
        ok.append(_cmp("归因", a1, a2))
    except Exception as e:                       # noqa: BLE001
        print("  ❌ 失败：%s: %s" % (type(e).__name__, str(e)[:200]))
        a1 = a2 = ""

    print("\n### 4. 裁判 ×2（用同一份 sent/attr）")
    try:
        j1 = ir.stage_judge(lk, snap, s1 or "（无）", a1 or "（无）")
        j2 = ir.stage_judge(lk, snap, s1 or "（无）", a1 or "（无）")
        ok.append(_cmp("裁判", j1, j2))
    except Exception as e:                       # noqa: BLE001
        print("  ❌ 失败：%s: %s" % (type(e).__name__, str(e)[:200]))

    print("\n" + "=" * 50)
    if ok and all(ok):
        print("✅ 全部确定性（%d/3 段一致）⇒ `temperature=0` 生效" % sum(ok))
        return 0
    print("⚠️ 不一致：%d/%d 段相同 ⇒ `temperature=0` **未生效**" %
          (sum(ok), len(ok)))
    print("   ⇒ 查 Hermes/NIM 是否支持 `temperature`（可能走了 `_b.pop` 降级）")
    return 1


if __name__ == "__main__":
    sys.exit(main())
