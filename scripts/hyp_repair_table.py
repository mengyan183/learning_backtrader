#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修复 `hypotheses.md` 里被 `|` 破坏的表格行（2026-12-03）。

【事故】
  `hyp_fix_status.py` 追加备注时**没转义 `|`** ✗
  ⇒ 备注里的 `|日收益|` / `|Δunrealized|` 被当成**表格列分隔符** ✗
  ⇒ 表格被切成多列，备注**截断**，后续内容跑到别的列 ✗
  实测：H-003 → **15 列**、H-008 → **11 列**（正常应为 **9 列**）✗

【还发现：这是历史遗留问题】
  不只我造成 —— H-017/064/065/076/077/085/087 **也是异常列数**
  （11/13/15 列）⇒ 说明**之前也有类似操作**没转义 ✓
  ⇒ 本脚本一并修 ✓

【怎么修】
  ① 把 `p[7:-1]` 合并回**备注列**（它们是被 `|` 切开的同一段文字）
  ② 把备注里的 `|` 全部替换成**全角 `｜`**（不再被解析为分隔符）
  ③ **去掉重复的复核记录**（同一段文字出现多次 ⇒ 只留最后一次）
  ④ 校验修复后**列数 = 9** ✓

【安全】
  ⚠️ 默认 dry-run，`--apply` 才写 + commit ✓
  ⚠️ 只 `git add evolution/hypotheses.md`（不 push）✓
  ⚠️ 修复后若列数仍异常 ⇒ **不提交**（宁可不动）✓
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MD = REPO / "evolution" / "hypotheses.md"

#: 只修这几条（我造成的 + 历史遗留）✓
WANT = ("H-003", "H-008", "H-017", "H-064", "H-065",
        "H-076", "H-077", "H-085", "H-087")
#: 正常列数（首尾空 + 7 列）✓
NCOL = 9


def _dedupe(note):
    """去掉**重复的复核记录** ✓

    实测：H-003 的「🔴 2026-12-02 复核（prices.csv 复权价）⇒ 维持 adopted」
    出现 **2 次** ⇒ 因为 `hyp_fix_status.py` 的 `("H-003","adopted","adopted",...)`
    在两次运行中都匹配成功（旧状态 = 期望状态）⇒ 追加了两次 ✗
    """
    parts = str(note).split("<br>")
    seen, out = set(), []
    for p in parts:
        key = re.sub(r"\s+", "", p)[:120]      # 归一化后比前 120 字 ✓
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        out.append(p)
    return "<br>".join(out)


def repair(line):
    """修复单行 ⇒ (新行, 是否改动, 说明)"""
    p = line.split("|")
    if len(p) <= NCOL:
        return line, False, ""
    hid = p[1].strip() if len(p) > 1 else "?"
    # ① 把 p[7:-1] 合并回备注（尾部空段保留）
    note = "|".join(p[7:-1])
    # ② 转义 `|` ⇒ 全角 `｜`
    n_bar = note.count("|")
    note = note.replace("|", "｜")
    # ③ 去重
    before_len = len(note)
    note = _dedupe(note)
    new = "|".join(p[:7] + [note, p[-1]])
    ok = len(new.split("|")) == NCOL
    desc = ("%s: %d→%d 列 | 转义 %d 个 `|` | 去重 %d 字"
            % (hid, len(p), len(new.split("|")), n_bar,
               before_len - len(note)))
    if not ok:
        desc += " ⚠️ **修复后仍异常**"
    return new, True, desc


def main():
    apply = "--apply" in sys.argv
    if not MD.is_file():
        print("❌ 文件不存在：%s" % MD)
        return 1
    lines = MD.read_text(encoding="utf-8").splitlines()
    print("文件 %d 行" % len(lines))

    changed, skipped = [], []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s.startswith("|"):
            continue
        p = s.split("|")
        if len(p) < 3 or p[1].strip() not in WANT:
            continue
        new, did, desc = repair(ln)
        if not did:
            skipped.append("%s: 已是 %d 列 ✓" % (p[1].strip(), len(p)))
            continue
        lines[i] = new
        changed.append(desc)

    print("\n### 待修 %d 条" % len(changed))
    for d in changed:
        print("  ✅ " + d)
    if skipped:
        print("\n### 跳过 %d 条" % len(skipped))
        for s in skipped:
            print("  · " + s)
    if not changed:
        print("\n无需修复")
        return 0
    bad = [d for d in changed if "仍异常" in d]
    if bad:
        print("\n⛔ **%d 条修复后仍异常 ⇒ 不提交**（防进一步破坏）" % len(bad))
        return 1
    if not apply:
        print("\n[dry-run] 加 `--apply` 才写 + commit ✓")
        return 0

    MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n✅ 已写入")
    r = subprocess.run(["git", "-C", str(REPO), "add",
                        "evolution/hypotheses.md"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("❌ git add 失败：%s" % (r.stderr or "")[:200])
        return 1
    msg = ("fix(hypotheses): 修复备注里 `|` 破坏的表格行（%d 条）"
           % len(changed))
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
