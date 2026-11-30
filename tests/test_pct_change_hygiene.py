# -*- coding: utf-8 -*-
"""`pct_change` 必须显式传 `fill_method` —— **棘轮守卫**（2026-11-30）。

【为什么需要】
  pandas 2.3 起 `Series.pct_change` 废弃「`fill_method` 非 None」**本身** ✗
    （不只是「默认值将改」—— 显式写 `fill_method="pad"` **照样警告**）
  pandas 3.0 会把默认改成 `None` ⇒ **有 NaN 的序列结果会变** ✗
    （`prices.csv` 的停牌日就是真实 NaN）

【正确写法】
  ✅ `s.ffill().pct_change(fill_method=None)`   ← 与旧 `pct_change()` 等价
  ❌ `s.pct_change()`                           ← 未来行为会变
  ❌ `s.pct_change(fill_method="pad")`          ← 仍警告

【本测试做什么】
  **棘轮**：债务只能减少，不能增加 ✓
  · 某文件出现**比清单更多**的未修调用 ⇒ **失败**（新代码引入了）
  · 某文件**少于**清单 ⇒ 通过（提示可以更新清单）
  · 出现**新文件** ⇒ 失败

⚠️ 为什么用棘轮而不是「全部修完再开测试」✗：
   90 处跨 38 文件，一次改不完 ✗ 但**不设守卫就永远改不完**
   （新代码会持续引入，修的速度追不上新增的速度）✗
   ⇒ 先把现状钉住，再按优先级分批减少 ✓
"""
import io
import os
import re

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN_DIRS = ("fg_system", "scripts")
PAT = re.compile(r"pct_change\(([^)]*)\)")

#: 🔴 **已知债务清单**（2026-11-30 基线）✓
#: 批 1 已清 `fg_system/factors/*` 5 个文件（11 处）⇒ 现 79 处 / 33 文件 ✓
#: 只允许**减少**；减少后请同步下调本表（不要留着占位）✓
KNOWN_DEBT = {
    "fg_system/backtest/attribution.py": 2,
    "fg_system/backtest/crypto_runner.py": 6,
    "fg_system/backtest/runner.py": 3,
    "fg_system/cli.py": 2,
    "fg_system/dashboard/report.py": 2,
    "fg_system/data/loader.py": 2,
    "fg_system/data/splits.py": 1,
    "fg_system/data/synthetic.py": 2,
    "fg_system/leverage.py": 2,
    "fg_system/shoutu_analysis.py": 2,
    "scripts/analyze_shoutu_greed.py": 3,
    "scripts/backtest_ene_reduce.py": 1,
    "scripts/crude_factor_check.py": 2,
    "scripts/drift_monitor.py": 2,
    "scripts/eval_f012_f008.py": 1,
    "scripts/eval_f020.py": 2,
    "scripts/eval_gold_ratio_retest.py": 1,
    "scripts/evolve_baseline.py": 2,
    "scripts/evolve_crypto_cost.py": 2,
    "scripts/factor_backtest_probe.py": 1,
    "scripts/factor_reduce_probe.py": 1,
    "scripts/factor_screen_extend.py": 2,
    "scripts/fetch_market_data.py": 4,
    "scripts/fetch_sentiment.py": 1,
    "scripts/putcall_factor_check.py": 1,
    "scripts/queue_actions/data.py": 1,
    "scripts/queue_actions/research.py": 1,
    "scripts/screen_factors.py": 7,
    "scripts/sweep_ene_ratio.py": 1,
    "scripts/vector_scan_bench.py": 1,
    "scripts/verify_hypotheses.py": 13,
    "scripts/vix_factor_diag.py": 1,
    "scripts/yinn_cost_after.py": 2,
}


def _scan():
    """返回 {相对路径: 未传 fill_method 的处数}（**排除注释行**）✓"""
    found = {}
    for d in SCAN_DIRS:
        for dirpath, _dirs, files in os.walk(os.path.join(REPO, d)):
            if "__pycache__" in dirpath:
                continue
            for f in files:
                if not f.endswith(".py"):
                    continue
                p = os.path.join(dirpath, f)
                try:
                    lines = io.open(p, encoding="utf-8",
                                    errors="replace").read().splitlines()
                except OSError:
                    continue
                n = 0
                in_str = None                    # 当前是否在三引号字符串里
                for ln in lines:
                    code = ln.split("#", 1)[0]      # 去掉行尾注释
                    if not code.strip():
                        continue
                    # 🔴 跳过 **docstring** ✗ —— 实测 `crude.py:18` 的
                    #   `` `pct_change().rolling(20).std()` `` 是**说明文字**，
                    #   不是调用 ✗ 统计进去会让「已修完」的文件永远显示欠债 ✗
                    for q in ('"""', "'''"):
                        c = code.count(q)
                        if c:
                            if in_str is None:
                                in_str = q if c % 2 else None
                            elif in_str == q:
                                in_str = None if c % 2 else in_str
                    if in_str is not None or code.count('"""') or \
                            code.count("'''"):
                        # 整行都是字符串（含开头/结尾引号）⇒ 不统计
                        # ⚠️ 行内既有代码又有引号的情况极少，宁可漏计 ✓
                        continue
                    for m in PAT.finditer(code):
                        if "fill_method" not in m.group(1):
                            n += 1
                if n:
                    rel = os.path.relpath(p, REPO).replace("\\", "/")
                    found[rel] = n
    return found


def test_no_new_pct_change_without_fill_method():
    """**新代码不得引入**未传 `fill_method` 的 `pct_change` ✓（棘轮）。"""
    found = _scan()

    # ① 出现新文件 ⇒ 失败
    new_files = sorted(set(found) - set(KNOWN_DEBT))
    assert not new_files, (
        "❌ 以下文件**新增了**未传 `fill_method` 的 `pct_change` ✗\n"
        "   正确写法：`s.ffill().pct_change(fill_method=None)` ✓\n"
        "   （⚠️ 不要写 `fill_method=\"pad\"` —— pandas 2.3 照样警告 ✗）\n"
        + "\n".join("   · %s（%d 处）" % (f, found[f]) for f in new_files))

    # ② 某文件处数**变多** ⇒ 失败
    grown = [(f, KNOWN_DEBT[f], found[f]) for f in KNOWN_DEBT
             if found.get(f, 0) > KNOWN_DEBT[f]]
    assert not grown, (
        "❌ 以下文件的未修 `pct_change` **变多了** ✗\n"
        + "\n".join("   · %s：%d → %d" % (f, a, b) for f, a, b in grown))


def test_debt_allowlist_is_not_stale():
    """清单里若某文件**已经修完**（计数降为 0 或变少）⇒ 提示更新 ✓。

    ⚠️ 这条**不失败**，只在 pytest 输出里给提示 ——
       因为「债务减少」是好事，不该因为「忘了更新清单」而报红 ✗
    """
    found = _scan()
    shrunk = [(f, KNOWN_DEBT[f], found.get(f, 0)) for f in KNOWN_DEBT
              if found.get(f, 0) < KNOWN_DEBT[f]]
    if shrunk:
        msg = ("\n📉 **债务已减少**（可以下调 `KNOWN_DEBT`）：\n"
               + "\n".join("   · %s：%d → %d" % (f, a, b)
                           for f, a, b in shrunk))
        print(msg)
        pytest.skip(msg)
