#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐篇取印象笔记正文（N+1）→ `<笔记本>.full.jsonl`（2026-11-30）。

【为什么必须 N+1】
  实测（`yx_check_export.py` 回执）：
    · `content` **全空**（列表接口 `includeContent:false`）✗
    · `noteTitle` 中位 **10 字**（微信）/ **4 字**（投资）⇒ 只是标题 ✗
    · 两字段都 <60 字的：**100%** ✗
  ⇒ 139 条只有标题，对知识库无价值 ⇒ 必须逐篇取正文 ✓

【端点（实测确认）】
  POST https://app.yinxiang.com/third/ai-chat-note/grpc-api/search/getNoteDetail
  Header: `auth: <TOKEN>`
  Body:   {"guid":"<GUID>","source":"skill",
           "resultSpec":{"includeContent":true,"includeResources":false,...}}

【三条保护】
  ① **断点续传**：`<笔记本>.full.jsonl` 里已有的 GUID 跳过 ⇒ 中断不重来 ✓
  ② **限速**：每篇间隔 0.15s（139 篇约 21s，留足余量）✓
  ③ **单篇重试**：失败重试 2 次（间隔 1s/2s），仍失败则记 `_failed.jsonl` 并继续 ✓

【用法】
  python3 yx_fetch_detail.py --apply --notebook 微信
  python3 yx_fetch_detail.py --apply --notebook 投资
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

TOKEN_F = os.path.expanduser("~/.config/yinxiang-skill/token")
API = ("https://app.yinxiang.com/third/ai-chat-note/"
       "grpc-api/search/getNoteDetail")
D = "/Users/xingguo/learning_backtrader/Data/yinxiang"
SPEC = {"includeContent": True, "includeResources": False,
        "includeTags": True, "includeResourceContent": False}
SLEEP = 0.15


def _token():
    t = ""
    if os.path.isfile(TOKEN_F):
        t = open(TOKEN_F, encoding="utf-8").read().strip()
    return t or os.environ.get("YX_AUTH_TOKEN", "")


def _detail(guid):
    """取单篇详情；返回 (dict|None, err)"""
    try:
        r = subprocess.run(
            ["curl", "-s", "-X", "POST", API,
             "-H", "Content-Type: application/json",
             "-H", "auth: " + _token(),
             "-d", json.dumps({"guid": guid, "source": "skill",
                               "resultSpec": SPEC}, ensure_ascii=False)],
            capture_output=True, text=True, timeout=45)
    except (subprocess.TimeoutExpired, OSError) as e:
        return None, "%s" % type(e).__name__
    if r.returncode != 0:
        return None, "curl rc=%d" % r.returncode
    try:
        j = json.loads(r.stdout)
    except ValueError:
        return None, "非 JSON"
    st = j.get("status") or {}
    if st.get("code") not in (8200, 0):
        return None, "code=%s msg=%s" % (st.get("code"), str(st.get("msg"))[:60])
    return (j.get("data") or {}), ""


def main():
    if "--apply" not in sys.argv:
        print("[dry-run] 加 --apply 才真跑")
        return 0
    nb = None
    if "--notebook" in sys.argv:
        i = sys.argv.index("--notebook")
        if i + 1 < len(sys.argv):
            nb = sys.argv[i + 1]
    if not nb:
        print("用法：--apply --notebook <名字>")
        return 2

    src = os.path.join(D, "%s.jsonl" % nb)
    if not os.path.isfile(src):
        print("❌ 源文件不存在：%s" % src)
        return 1
    out = os.path.join(D, "%s.full.jsonl" % nb)
    failed = os.path.join(D, "%s._failed.jsonl" % nb)

    rows = [json.loads(ln) for ln in open(src, encoding="utf-8") if ln.strip()]
    done = set()
    if os.path.isfile(out):
        for ln in open(out, encoding="utf-8"):
            if ln.strip():
                try:
                    done.add(json.loads(ln)["noteGuid"])
                except (ValueError, KeyError):
                    pass
    todo = [r for r in rows if r.get("noteGuid") not in done]
    print("### %s：共 %d 条，已完成 %d，待取 %d"
          % (nb, len(rows), len(done), len(todo)))

    n_ok = n_fail = 0
    with open(out, "a", encoding="utf-8") as fo, \
            open(failed, "a", encoding="utf-8") as ff:
        for k, r in enumerate(todo, 1):
            guid = r["noteGuid"]
            d, err = None, ""
            for attempt in range(3):                 # ① 单篇重试
                d, err = _detail(guid)
                if d is not None:
                    break
                if attempt < 2:
                    time.sleep(1.0 * (attempt + 1))
            if d is None:
                n_fail += 1
                ff.write(json.dumps({"noteGuid": guid, "err": err},
                                    ensure_ascii=False) + "\n")
                print("  [%3d/%3d] ❌ %s（%s）" % (k, len(todo), guid[:8], err))
                continue
            rec = {
                "noteGuid": guid,
                "noteTitle": d.get("noteTitle") or r.get("noteTitle") or "",
                "content": d.get("content") or "",
                "tagList": d.get("tagList") or [],
                "notebook": nb,
            }
            fo.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fo.flush()
            n_ok += 1
            if k % 20 == 0 or k == len(todo):
                print("  [%3d/%3d] ✅ 累计成功 %d / 失败 %d"
                      % (k, len(todo), n_ok, n_fail))
            time.sleep(SLEEP)                        # ② 限速

    print("\n✅ %s：成功 %d / 失败 %d ⇒ %s"
          % (nb, n_ok, n_fail, out))
    if n_fail:
        print("   ⚠️ 失败清单：%s（重跑本脚本会自动重试这些 ✓）" % failed)
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
