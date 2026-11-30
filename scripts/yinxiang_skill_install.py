#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""安装印象笔记 Skill（YINXIANG-SKILL）—— 探测 + 安装（2026-11-30）。

【来源】https://guide.yinxiang.com/docs/yxai/skill.html
  官方给的两种装法：
    ① 让 Agent 下载 https://cdn.yinxiang.com/ai/yinxiang-skill-v1.0.4.zip
    ② `openclaw skills install @yinxiang-team/yinxiang-skill`

【本脚本】
  ① 探测：`openclaw` 在不在、版本、`skills` 子命令支持什么
  ② 探测：已装了哪些 skill（看目录）
  ③ `--apply` 才真装：
     · 优先 `openclaw skills install @yinxiang-team/yinxiang-skill` ✓
     · 失败则退回「下载 zip + 解压到 skill 目录」✓

【安全边界】
  · 默认 **dry-run**，`--apply` 才动手 ✓
  · 下载只接受 **https + *.yinxiang.com** 域名 ✗（防镜像投毒）
  · 不解压到仓库目录，装到 `~/.openclaw/skills/` 这类用户目录 ✓
  · **不碰 AuthToken** —— 那需要你本人在官方页面生成后手工填 ✓

【退出码】
  0 = 成功（含 dry-run）；1 = 失败
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

ZIP_URL = "https://cdn.yinxiang.com/ai/yinxiang-skill-v1.0.4.zip"
PKG = "@yinxiang-team/yinxiang-skill"

#: 常见的 skill 目录（按可能性排序）✓
SKILL_DIRS = [
    os.path.expanduser("~/.openclaw/skills"),
    os.path.expanduser("~/.openclaw/skill"),
    os.path.expanduser("~/.config/openclaw/skills"),
]


def _run(cmd, timeout=120):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", "命令不存在"
    except subprocess.TimeoutExpired:
        return -1, "", "超时"


def probe():
    print("=== ① openclaw CLI ===")
    exe = shutil.which("openclaw")
    print("  路径:", exe or "**未找到**")
    if exe:
        rc, out, err = _run([exe, "--version"], 30)
        print("  版本:", (out or err or "?")[:120])
        rc, out, err = _run([exe, "skills", "--help"], 60)
        print("  `skills` 子命令:", "支持 ✓" if rc == 0 else "不支持 ✗")
        if out:
            for ln in out.splitlines()[:12]:
                print("    " + ln[:110])

    print("\n=== ② 现有 skill 目录 ===")
    for d in SKILL_DIRS:
        if os.path.isdir(d):
            items = sorted(os.listdir(d))[:20]
            print("  ✅ %s（%d 项）" % (d, len(items)))
            for it in items:
                print("      " + it)
        else:
            print("  ✗ %s（不存在）" % d)

    print("\n=== ③ 三个 agent 是否在位 ===")
    for name in ("openclaw", "hermes", "dsh"):
        print("  %-10s %s" % (name, shutil.which(name) or "**未找到**"))
    return exe


def install_cli(exe):
    print("\n=== ④ openclaw skills install ===")
    print("  命令：%s skills install %s" % (exe, PKG))
    rc, out, err = _run([exe, "skills", "install", PKG], 300)
    print("  rc=%d" % rc)
    if out:
        print("  stdout:", out[:600])
    if err:
        print("  stderr:", err[:400])
    return rc == 0


def install_zip():
    print("\n=== ⑤ 退回：下载 zip ===")
    u = urllib.parse.urlparse(ZIP_URL)
    if u.scheme != "https" or not u.hostname.endswith(".yinxiang.com"):
        print("  ⛔ 拒绝下载：URL 不是 https + *.yinxiang.com ⇒ %r" % ZIP_URL)
        return False
    target = SKILL_DIRS[0]
    os.makedirs(target, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="yxskill_")
    zp = os.path.join(tmp, "yinxiang.zip")
    try:
        print("  下载:", ZIP_URL)
        urllib.request.urlretrieve(ZIP_URL, zp)
        print("  大小: %d 字节" % os.path.getsize(zp))
        print("  解压到:", target)
        shutil.unpack_archive(zp, target)
        print("  ✅ 完成；目录内容：")
        for it in sorted(os.listdir(target))[:20]:
            print("      " + it)
        return True
    except Exception as e:                      # noqa: BLE001
        print("  ❌ 失败：%s: %s" % (type(e).__name__, str(e)[:200]))
        return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    apply = "--apply" in sys.argv
    exe = probe()

    print("\n" + "=" * 60)
    if not apply:
        print("[dry-run] 探测完成 ✓ 加 `--apply` 才会真装 ✓")
        print("  ⚠️ 装完还需要你本人在印象笔记官方页面生成 **AuthToken**，")
        print("     该 token 会授权该 skill **读写你全部笔记数据** ✓")
        return 0

    ok = install_cli(exe) if exe else False
    if not ok:
        print("\n  CLI 装法失败/不可用 ⇒ 退回 zip 下载")
        ok = install_zip()

    if ok:
        print("\n✅ 安装完成")
        print("  下一步：到印象笔记官方页面生成 AuthToken ⇒ 发给 Agent 完成授权")
        return 0
    print("\n❌ 安装失败（两种方式都没成）")
    return 1


if __name__ == "__main__":
    sys.exit(main())
