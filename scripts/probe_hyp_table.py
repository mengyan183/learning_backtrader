#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""查 Mac 上 `evolution/hypotheses.md` 的表结构（2026-12-09）。

【为什么查】
  Mac 上 `evolve_review` 报：
    `❌ [自检] 假说表结构异常：H-064 (5 列), H-065 (5 列),
      H-085 (5 列), H-087 (5 列)`
  而**仓库里这 4 行都是 7 列**（用 `verify_hypotheses.py` 的同一正则
    `(?<!\\\\)\\|` 数的 ✓）⇒ 表头也是 7 列 ✓
  ⇒ 说明 **Mac 上的文件与仓库不同** ✗
  ⇒ 最可能：`evolve_review.py` **自动改写** `hypotheses.md` 时
    **没转义单元格里的 `|`** ⇒ 列数崩了 ✗
    （输出里那句「[hypotheses.md] 状态已更新」就是它干的）

【查什么】
  ① Mac 上 `hypotheses.md` 的 mtime / 大小 / md5（与仓库对比）
  ② 那 4 行的**真实列数**（用同一正则 `(?<!\\\\)\\|`）
  ③ 那 4 行的**原始文本**（前 240 字符，看 `\\|` 是否被写成裸 `|`）
  ④ 表头行 + 列数
  ⑤ 直接跑 `verify_hypotheses.py --check-table` 看它的原始报错
  ⑥ 统计整个文件里「列数 ≠ 表头列数」的行

⚠️ **只读** —— 不改任何文件 ✓
"""
from __future__ import annotations

import hashlib
import io
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HYP = REPO / "evolution" / "hypotheses.md"
PY = REPO / ".venv" / "bin" / "python"

TAGS = ("H-064", "H-065", "H-085", "H-087")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                     # noqa: BLE001
        pass

    if not HYP.is_file():
        print("❌ 不存在：%s" % HYP)
        return 1

    raw = HYP.read_bytes()
    txt = raw.decode("utf-8", "replace")
    lines = txt.splitlines()
    print("=" * 60)
    print("### ① Mac 上 `hypotheses.md` 基本信息")
    print("  路径 %s" % HYP)
    print("  大小 **%d 字节** | md5 **%s**"
          % (len(raw), hashlib.md5(raw).hexdigest()))
    import datetime
    print("  mtime **%s**"
          % datetime.datetime.fromtimestamp(
              HYP.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"))
    print("  总行数 %d" % len(lines))

    split = re.compile(r"(?<!\\)\|")      # 与 verify_hypotheses 一致 ✓

    # ---------- ④ 表头 ----------
    hdr_idx, hdr_n = None, None
    for i, ln in enumerate(lines):
        if ln.strip().startswith("|") and ("假说" in ln or "编号" in ln):
            hdr_idx = i
            hdr_n = len(split.split(ln.strip().strip("|")))
            print("\n### ④ 表头（行 %d）：**%d 列**" % (i + 1, hdr_n))
            print("  %s" % ln.strip()[:200])
            break

    # ---------- ② ③ 那 4 行 ----------
    print("\n### ②③ 四条异常行（用 `(?<!\\\\)\\|` 数）")
    for tag in TAGS:
        hit = None
        for i, ln in enumerate(lines):
            if ln.strip().startswith("|") and ("| %s |" % tag) in ln:
                hit = (i, ln)
                break
        if hit is None:
            print("\n  **%s 未找到** ✗" % tag)
            continue
        i, ln = hit
        cells = [c.strip() for c in split.split(ln.strip().strip("|"))]
        n_esc = ln.count("\\|")
        n_bare = len(re.findall(r"(?<!\\)\|", ln))
        print("\n  **%s**（行 %d）：**%d 列** | 转义 `\\|` **%d** 个 | "
              "裸 `|` **%d** 个" % (tag, i + 1, len(cells), n_esc, n_bare))
        print("     原文前 240：%s" % ln[:240])
        if len(cells) != hdr_n and hdr_n:
            print("     ⇒ **与表头 %d 列不符** ✗" % hdr_n)

    # ---------- ⑥ 全表列数分布 ----------
    print("\n### ⑥ 全表列数分布（只统计以 `| H-` 开头的行）")
    from collections import Counter
    cnt = Counter()
    bad = []
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s.startswith("| H-"):
            continue
        n = len(split.split(s.strip("|")))
        cnt[n] += 1
        if hdr_n and n != hdr_n:
            bad.append((i + 1, s.split("|")[1].strip(), n))
    print("  分布：%s" % dict(sorted(cnt.items())))
    if bad:
        print("  ⇒ **列数异常 %d 行**：" % len(bad))
        for lineno, hid, n in bad[:20]:
            print("     行 %d  %s  **%d 列**" % (lineno, hid, n))
    else:
        print("  ⇒ 全部与表头一致 ✓")

    # ---------- ⑤ 跑 --check-table ----------
    print("\n### ⑤ `verify_hypotheses.py --check-table` 原始输出")
    py = str(PY) if PY.is_file() else sys.executable
    try:
        r = subprocess.run([py, "scripts/verify_hypotheses.py", "--check-table"],
                           cwd=str(REPO), capture_output=True, text=True,
                           timeout=120)
        out = (r.stdout or "") + (r.stderr or "")
        print("  rc=%s" % r.returncode)
        for ln in out.splitlines()[-25:]:
            print("     %s" % ln[:160])
        if not out.strip():
            print("     （无输出）")
    except Exception as e:                                # noqa: BLE001
        print("  ❌ %s: %s" % (type(e).__name__, str(e)[:150]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
