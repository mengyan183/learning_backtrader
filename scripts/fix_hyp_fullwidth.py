#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修 `evolution/hypotheses.md` 里的**全角竖线 `｜`**（2026-12-09）。

【为什么】
  Mac 上 `verify_hypotheses.py --check-table` 报：
    ❌ H-064 列数 = 5（应为 7）⇒ 疑似**裸 `|` 未转义**
  而**真实原因是全角竖线** ✗：
    `... 假设不成立 ｜ falsified ｜ **两套 horizon ...`
      ⇒ `｜`（U+FF5C）不是 Markdown 分隔符 ⇒
        状态/备注两列被并进上一列 ⇒ 5 列 ✗
  ⚠️ 仓库版本是**好的**（7 列，无全角 `｜`）✓
    ⇒ 是 Mac 上被写坏的 ✗（最可能：LLM 生成的备注里带了全角 `｜`）

【规则】只处理以 `| H-` 开头的行：
  ① `\\｜`（反斜杠 + 全角）⇒ 去掉反斜杠 ⇒ 变裸 `｜`
     理由：**全角不需要转义** ✗（`\\｜` 是多此一举，且看着像「已转义」✗）
     例：`\\｜累计盈亏_t\\｜` ⇒ `｜累计盈亏_t｜`（数学绝对值，**内容**✓）
  ② 裸 `｜` ⇒ 换成半角 `|`（**分隔符** ✓）
     ⚠️ 这一步会让 `①` 的结果也被换成 `|` ⇒ 变成 `|累计盈亏_t|`
        —— 那会被当成**分隔符** ⇒ 列数又崩 ✗
        ⇒ 所以 ① 的结果要**再转义**成 `\\|` ✓
        ⇒ 最终：`\\｜累计盈亏_t\\｜` ⇒ `\\|累计盈亏_t\\|` ✓

【安全性】
  · **只动那 4 行**（`H-064`/`H-065`/`H-085`/`H-087`）⇒ 不碰其他 81 行 ✓
  · 先备份 `.bak` ✓
  · 改完**自动跑** `verify_hypotheses.py --check-table` 验证 ✓
  · `--dry-run` 只看不改 ✓

用法：
    py -3.10 scripts/fix_hyp_fullwidth.py --dry-run
    py -3.10 scripts/fix_hyp_fullwidth.py --apply
"""
from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HYP = os.path.join(REPO, "evolution", "hypotheses.md")
TARGETS = ("H-064", "H-065", "H-085", "H-087")
FW = "\uff5c"          # ｜ 全角竖线


def fix_line(ln):
    """把一行里的全角 `｜` 规范化 ⇒ 返回 (新行, 改动数) ✓。"""
    n = 0
    # ① `\｜` ⇒ 先记下，避免被 ② 换成裸 `|`
    #    用占位符，最后统一还原成 `\|`（半角 + 转义）✓
    ph = "\x00FW\x00"
    out = ln.replace("\\" + FW, ph)
    n += ln.count("\\" + FW)
    # ② 裸 `｜` ⇒ 半角 `|`（分隔符）
    n += out.count(FW)
    out = out.replace(FW, "|")
    # ③ 占位符 ⇒ `\|`（半角 + 转义 ⇒ 是**内容**，不是分隔符）✓
    out = out.replace(ph, "\\|")
    return out, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真写回（默认 dry-run）")
    ap.add_argument("--dry-run", action="store_true", help="只看不改")
    args = ap.parse_args()
    apply = args.apply and not args.dry_run

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    if not os.path.isfile(HYP):
        print("❌ 不存在：%s" % HYP)
        return 1

    lines = io.open(HYP, encoding="utf-8").read().splitlines(keepends=True)
    print("=" * 60)
    print("### 修全角竖线 `%s`（%s）" % (FW, "APPLY" if apply else "dry-run"))
    print("  文件 %s（%d 行）" % (HYP, len(lines)))

    hit = 0
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s.startswith("| H-"):
            continue
        hid = s.split("|")[1].strip()
        if hid not in TARGETS:
            continue
        new, n = fix_line(ln)
        if n == 0:
            print("  %s 行 %d：无全角竖线 ✓" % (hid, i + 1))
            continue
        hit += 1
        print("  %s 行 %d：**%d 处**全角 ⇒ 半角" % (hid, i + 1, n))
        print("     改前 %s" % ln.strip()[:110])
        print("     改后 %s" % new.strip()[:110])
        if apply:
            lines[i] = new

    if hit == 0:
        print("\n⇒ 没有需要修的（可能已修好）✓")
        return 0
    if not apply:
        print("\n[dry-run] 加 `--apply` 才写回 ✓")
        return 0

    bak = HYP + ".bak"
    shutil.copy2(HYP, bak)
    print("\n  备份 ⇒ %s" % bak)
    io.open(HYP, "w", encoding="utf-8").write("".join(lines))
    print("  ✅ 已写回")

    # ---------- 自动验证 ----------
    print("\n### 验证 `--check-table`")
    py = os.path.join(REPO, ".venv", "bin", "python")
    py = py if os.path.isfile(py) else sys.executable
    r = subprocess.run([py, "scripts/verify_hypotheses.py", "--check-table"],
                       cwd=REPO, capture_output=True, text=True, timeout=120)
    out = (r.stdout or "") + (r.stderr or "")
    print("  rc=%s" % r.returncode)
    for ln in out.splitlines()[-12:]:
        print("     %s" % ln[:150])
    if r.returncode == 0:
        print("\n✅ **自检通过** ✓")
    else:
        print("\n❌ 仍有错误 ⇒ 备份在 %s，可手动回滚 ✗" % bak)
    return 0 if r.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
