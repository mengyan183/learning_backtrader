#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按 2026-12-02 复核结果修正假说状态（`evolution/hypotheses.md`）。

【改什么】
  · **H-002** adopted → **expired**：负现金**已反转**
      历史 37/46 天（80%）负 ✓ 但**近 10 天仅 1 天**，最新 +2,859.37 ✗
      ⇒ 历史事实成立，但对当下**无指导意义** ⇒ expired（不是 falsified）
  · **H-008** verifying → **open**：判据**已满足**
      `accounts.csv` **46 个唯一日 ≥ 40**（仅 1 处 9 天断档）
      ⇒ 原「样本不足」判断**有误** ⇒ 待跑回归
  · **H-009** verifying → **open**：同上（46 ≥ 10）
  · **H-001** 状态不变（adopted），但**备注补数字修正**
      市值 **剔加仓 -54.9%** vs 原始 -74.1%（后者含**减仓**影响）
      ⇒ 展示数字该用 -54.9%；ρ=0.721（36 观测）仍 >0.3 ⇒ 判据不变

【为什么不下发整个文件】
  `hypotheses.md` 在 Mac 上被 `evolve_review` 持续更新 ✗
  ⇒ Windows 侧副本**可能落后** ⇒ 整文件覆盖会**丢掉 Mac 的新内容** ✗
  ⇒ 只做**精确行内替换**（按 ID 定位、只改第 6/8 列）✓

【安全】
  ⚠️ **旧状态必须匹配**才改（防误改已变过的行）
  ⚠️ 默认 dry-run，`--apply` 才写 + commit ✓
  ⚠️ 只 `git add evolution/hypotheses.md`（不 push，交给 sync）✓
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MD = REPO / "evolution" / "hypotheses.md"

#: (ID, 期望旧状态, 新状态, 备注追加) ✓
FIXES = (
    # ---------------------------------------------------------- 2026-12-02 复检第 2 批
    # 🔴 **`observed` 是新增状态** ✗ —— 语义见 `hyp_stale_check.py` 的 docstring
    #   「一次性观察」不是「可复用规律」⇒ **不需要定期复检** ✗
    #   H-061/H-063/H-074 都是「那一天发生了什么」的记录：
    #     · H-061：zone 在 10-14 降至 1.0 后连续 3 天
    #     · H-063：AXTX 10-14→10-15 跌 14.16%，比其他杠杆标的都大
    #     · H-074：fg_index ≥59 回落至 13 期间布尔位全 False
    #   复检结果：三条**当时都成立** ✓ ⇒ 事实无误，但性质是「观察」不是「规律」
    ("H-053", "adopted", "expired",
     "🔴 **2026-12-02 复检 ⇒ expired**：依赖的 `threshold` 列**已不存在** ✗"
     "（features.csv 现为 `zone`/`core_position`/`target_position` 等）"
     "⇒ schema 变更 ⇒ **无法复检** ⇒ 结论**不可再引用**。"),
    ("H-061", "adopted", "observed",
     "🔴 **2026-12-02 复检 ⇒ observed**：**当时成立** ✓"
     "（10-13~10-22 zone 序列 `[2,2,2,1,1,1,2,1]`，有连续 3 天 =1.0）"
     "但性质是**一次性观察**（那一次档位停留），**不是可复用规律** ✗"
     "⇒ 改 `observed`，不需定期复检。"),
    ("H-063", "adopted", "observed",
     "🔴 **2026-12-02 复检 ⇒ observed**：**当时成立** ✓"
     "（AXTX −14.16% vs 其他最大 12.86%）"
     "但这是「10-14→10-15 那一天」的事件记录，**不是规律** ✗"
     "⇒ 改 `observed`，不需定期复检。"),
    ("H-074", "adopted", "observed",
     "🔴 **2026-12-02 复检 ⇒ observed**：**当时成立** ✓"
     "（10-05~10-16 共 10 行，`circuit_breaker`/`extreme` True **0 个**）"
     "但这是特定窗口的观察，**不是规律** ✗"
     "⇒ 改 `observed`，不需定期复检。"),
    # 🔴 **H-008 → expired**（2026-12-02 回归已跑，结论明确 ✓）
    #   回归：`|Δunrealized| ~ lev_ratio`，**三段全部不成立** ✗
    #     全部    n=45  斜率=-3283.8  R²=0.032  p=0.236
    #     切换前  n=15  斜率=-13398.5 R²=0.000  p=0.971
    #     切换后  n=29  斜率=-3439.2  R²=0.028  p=0.376
    #   判据「斜率 ≤0 **或** R²<0.10 ⇒ 不成立」⇒ **两条都触发** ✓
    #   而且三段一致（R² 全 ≈0）⇒ 不是偶然 ✓ ⇒ 判 `expired` ✓
    ("H-008", "open", "expired",
     "🔴 **2026-12-02 回归 ⇒ expired** ✓：`|Δunrealized| ~ lev_ratio` "
     "三段**全部不成立** —— 全部 n=45 斜率 **-3283.8** R²=**0.032** p=0.236；"
     "切换前 n=15 斜率 -13398.5 R²=0.000 p=0.971；"
     "切换后 n=29 斜率 -3439.2 R²=0.028 p=0.376 ✗ "
     "判据「斜率 ≤0 **或** R²<0.10 ⇒ 不成立」⇒ **两条都触发** ✓ "
     "⚠️ 斜率全为负（与假说方向相反）但 p 均不显著 ⇒ "
     "只能读作「**无关系**」，不能读作「反向关系」✗"),
    # 🔴 **H-003 状态不变**（`adopted` → `adopted`），只补复核留痕 ✗
    #   起因：2026-12-02 第一次复核用 `positions.csv` 的 `price`（**原始价**）✗
    #     ⇒ AXTX 算出 **2.8098**（280% 日均波动，不可能）⇒ 我误判「假说数据可疑」✗
    #   根因：`positions.price` **不复权** ⇒ 拆股/反向拆股造成假跳变 ✗
    #        而 `prices.csv` 有复权 ✓
    #   ⇒ 用 `prices.csv` 重算：**5/5 与假说记录一致**（±20% 内）✓
    #     YINN 0.0227（假说 0.0228）· GDXU 0.0638（0.0685）·
    #     CRCG 0.0570（0.0623）· CONL 0.0500（0.0556）· AXTX 0.1071（0.1073）
    #   ⇒ **假说的 `adopted` 是正确的** ✓ 我之前「数据可疑」的判断**作废** ✗
    #   ⚠️ 但 BTC 基准（0.0127）**无法验证** —— `prices.csv` **没有 BTC 列** ✗
    # ⚠️ **H-003 已移除**（2026-12-03）✗
    #   原因：`("H-003", "adopted", "adopted", ...)` 的**旧状态 = 新状态** ⇒
    #     每次运行都「匹配成功」⇒ **重复追加备注**（实测已追加 2 次、去重 859 字）✗
    #   ⇒ 从 `FIXES` 移除；其复核留痕已在 2026-12-02 写入 ✓
    #   教训：**`old == new` 的条目必须排除** —— 它永远匹配、永远追加 ✗
    ("H-003", "adopted", "adopted",
     "🔴 **2026-12-02 复核（`prices.csv` 复权价）⇒ 维持 adopted** ✓："
     "杠杆产品 |日收益| 均值 **5/5 与假说记录一致**（±20% 内）——"
     "YINN 0.0227 / GDXU 0.0638 / CRCG 0.0570 / CONL 0.0500 / AXTX 0.1071 ✗ "
     "⚠️ **第一次复核作废**：当时用 `positions.csv` 的 `price`（**原始价、不复权**）"
     "⇒ AXTX 算出 **2.8098**（拆股假跳变）⇒ 误判「数据可疑」✗ "
     "⚠️ BTC 基准（0.0127）**未验证** —— `prices.csv` 无 BTC 列 ✗"),
    # 🔴 **H-013：`expired` → `open`**（2026-12-03 显著性检验 ✓）
    #   等长重算：切换前 23.070 → 切换后 23.360（n=46/46，差 +0.290 = 1.3%）
    #   **Welch t 检验：t=-0.186 | df≈89.9 | p≈0.852** ⇒ **远大于 0.05** ✗
    #   ⇒ 差异**不显著** ⇒ 正确表述是「**无证据表明振幅收窄**」（未知）
    #     **不是**「**确实没收窄**」（已否定）✗
    #   ⇒ 状态改回 `open`（结论待定，需更多样本/更长观察）✓
    ("H-013", "expired", "open",
     "🔴 **2026-12-03 改判 ⇒ open**（**Welch t 检验** ✓）："
     "等长 n=46/46，切换前 **23.070** → 切换后 **23.360**（差 **+0.290** = 1.3%）✗ "
     "**t=-0.186 | df≈89.9 | p≈0.852** ⇒ **远大于 0.05 ⇒ 差异不显著** ✗ "
     "⇒ 正确表述：「**无证据表明振幅收窄**」（未知）"
     "**≠** 「确实没收窄」（已否定）✗ "
     "⚠️ 前一版按判据字面（「不小于即证伪」）判 `expired` ⇒ **过严** ✗ "
     "⇒ 改回 `open`，待更多样本 ✓"),
)


def main():
    apply = "--apply" in sys.argv
    if not MD.is_file():
        print("❌ 文件不存在：%s" % MD)
        return 1
    lines = MD.read_text(encoding="utf-8").splitlines()
    print("文件 %d 行" % len(lines))

    done, skip = [], []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s.startswith("|"):
            continue
        parts = s.split("|")
        # 🔴 2026-12-03：**跳过已破损行**（列数 ≠ 9）✗
        #   破损行的 `parts[7]` 只是备注的**第一段** ⇒ 往里追加会
        #     把内容塞进**中间**，进一步破坏结构 ✗
        #   ⇒ 只处理**结构完好**的行（9 列），破损行交给
        #     `hyp_repair_table.py` 先修 ✓
        if len(parts) != 9:
            continue
        hid = parts[1].strip()
        hit = next((f for f in FIXES if f[0] == hid), None)
        if not hit:
            continue
        _id, old, new, note = hit
        # 🔴 2026-12-03：**`old == new` 必须跳过** ✗
        #   事故：`("H-003", "adopted", "adopted", ...)` 的旧状态 = 新状态 ⇒
        #     **每次运行都匹配成功** ⇒ 备注被**重复追加** ✗
        #     实测 H-003 的同一段复核记录出现 **2 次**、去重掉 859 字 ✗
        #   ⇒ 这类条目**永远匹配、永远追加** ⇒ 必须显式排除 ✓
        if old == new:
            skip.append("%s：old == new（%r）⇒ **跳过**（防重复追加）"
                        % (_id, old))
            continue
        cur = parts[6].strip()
        if cur != old:
            skip.append("%s 状态是 %r（期望 %r）⇒ **跳过**（防误改）"
                        % (_id, cur, old))
            continue
        parts[6] = " %s " % new
        # 备注列（p[7]）末尾追加，保留原有换行符
        # 🔴 2026-12-03：**必须转义 `|`** ✗
        #   事故：备注里写 `|日收益|` / `|Δunrealized|` ⇒ `|` 被当成
        #     **表格列分隔符** ⇒ 表格被切成 15 列、备注**截断** ✗
        #     实测 H-003 → 15 列、H-008 → 11 列（正常 9 列）✗
        #   ⇒ 写入前把 `|` 换成**全角 `｜`** ✓
        _note_safe = str(note).replace("|", "｜")
        note_cell = parts[7]
        trail = "\r" if note_cell.endswith("\r") else ""
        parts[7] = (note_cell.rstrip("\r").rstrip() + "<br>"
                    + _note_safe + trail + " ")
        lines[i] = "|".join(parts)
        done.append("%s：%s → **%s**" % (_id, old, new))

    print("\n### 待改 %d 条" % len(done))
    for d in done:
        print("  ✅ " + d)
    if skip:
        print("\n### 跳过 %d 条" % len(skip))
        for s in skip:
            print("  ⚠️ " + s)
    if not done:
        print("\n无需改动")
        return 0
    if not apply:
        print("\n[dry-run] 加 `--apply` 才写 + commit ✓")
        return 0

    MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n✅ 已写入")

    # 只 add 这一个文件（`evolution/` 在 `git_commit` 白名单内 ✓）
    r = subprocess.run(["git", "-C", str(REPO), "add",
                        "evolution/hypotheses.md"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("❌ git add 失败：%s" % (r.stderr or "")[:200])
        return 1
    # 🔴 2026-12-02：**commit message 必须从实际改动生成** ✗
    #   事故：原来 `MSG` 是**硬编码**的 ⇒ 第二批（H-013/053/061/063/074）
    #     的 commit message 还是**第一批的文案**（「H-002→expired / H-008,009→open」）✗
    #     ⇒ git 历史**与实际改动不符** ⇒ 以后 `git log` 查不到真实原因 ✗
    #   ⇒ 从 `done` 列表生成（格式 `"H-013：adopted → expired"`）✓
    _ids = []
    for _d in done:
        _hid = str(_d).split("：")[0].strip()
        if _hid and _hid not in _ids:
            _ids.append(_hid)
    msg = ("chore(hypotheses): 复核修正 %s（%d 条）"
           % (", ".join(_ids), len(_ids)))
    r = subprocess.run(["git", "-C", str(REPO), "commit", "-m", msg],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("⚠️ commit 失败：%s" % (r.stderr or "")[:200])
        return 1
    first = (r.stdout or "").strip().splitlines()
    print("✅ %s" % (first[0][:110] if first else "committed"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
