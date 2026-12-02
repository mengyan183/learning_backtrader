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
    ("H-002", "adopted", "expired",
     "🔴 **2026-12-02 复核 ⇒ expired**：负现金**已反转** —— "
     "历史 37/46 天（80%）为负 ✓ 但**近 10 天仅 1 天**，"
     "最新（12-01）cash = **+2,859.37** ⇒ 历史成立但**对当下无指导意义**。"),
    ("H-008", "verifying", "open",
     "🔴 **2026-12-02 复核 ⇒ 判据已满足**：`accounts.csv` **46 个唯一日 ≥ 40**"
     "（仅 1 处 9 天断档）⇒ 原「样本不足」判断**有误** ✗ ⇒ 待跑回归。"),
    ("H-009", "verifying", "open",
     "🔴 **2026-12-02 复核 ⇒ 判据已满足**：`positions.csv` **46 个唯一日 ≥ 10**"
     "（仅 1 处 9 天断档）⇒ 原「样本不足」判断**有误** ✗ ⇒ 待跑 T+10 前瞻。"),
    ("H-001", "adopted", "adopted",
     "🔴 **2026-12-02 复核（数字修正）**：市值 **剔加仓后 -54.9%**"
     "（原始 -74.1% **含减仓影响** ✗）⇒ 展示数字应改用 **-54.9%**；"
     "ρ = **0.721**（36 个观测）仍 > 0.3 ⇒ 判据不变、状态不变。"),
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
        if len(parts) < 9:
            continue
        hid = parts[1].strip()
        hit = next((f for f in FIXES if f[0] == hid), None)
        if not hit:
            continue
        _id, old, new, note = hit
        cur = parts[6].strip()
        if cur != old:
            skip.append("%s 状态是 %r（期望 %r）⇒ **跳过**（防误改）"
                        % (_id, cur, old))
            continue
        parts[6] = " %s " % new
        # 备注列（p[7]）末尾追加，保留原有换行符
        note_cell = parts[7]
        trail = "\r" if note_cell.endswith("\r") else ""
        parts[7] = note_cell.rstrip("\r").rstrip() + "<br>" + note + trail + " "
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
    msg = ("chore(hypotheses): 复核修正 H-002→expired / H-008,009→open / "
           "H-001 补剔加仓 -54.9%")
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
