#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""找印象笔记的「创建时间」字段名（2026-12-01）。

【为什么】
  入库时元数据只有 `noteGuid` / `noteTitle` / `notebook` / `chunk` ✗
  ⇒ `kb_search --since` 对笔记**完全无效**（`date` 恒为空）✗
  而 `getNoteDetail` 的实测返回只有 4 个字段：
    `userId` / `noteGuid` / `noteTitle` / `content`
  ⇒ **没有 `created`** ⇒ 要另找：可能在 `searchNotesByFilter` 里，
    或需要 `resultSpec` 里加某个开关 ✓

【做什么】
  ① 完整 dump `searchNotesByFilter` 的**单条字段**（不截断）
  ② 在 `references/api-commands.md` 里 grep `creat` / `time` / `date` 相关行
  ③ 报告结论：能不能拿到创建时间 ✓

【只读】两次 GET/POST 查询，不写数据 ✓
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

TOKEN_F = os.path.expanduser("~/.config/yinxiang-skill/token")
BASE = os.path.expanduser("~/.openclaw/skills/yinxiang-skill")
LIST_API = ("https://app.yinxiang.com/third/ai-chat-note/"
            "grpc-api/search/searchNotesByFilter")
DETAIL_API = ("https://app.yinxiang.com/third/ai-chat-note/"
              "grpc-api/search/getNoteDetail")


def _token():
    t = ""
    if os.path.isfile(TOKEN_F):
        t = open(TOKEN_F, encoding="utf-8").read().strip()
    return t or os.environ.get("YX_AUTH_TOKEN", "")


def _post(url, body):
    r = subprocess.run(
        ["curl", "-s", "-X", "POST", url,
         "-H", "Content-Type: application/json",
         "-H", "auth: " + _token(),
         "-d", json.dumps(body, ensure_ascii=False)],
        capture_output=True, text=True, timeout=45)
    if r.returncode != 0:
        return None, "curl rc=%d" % r.returncode
    try:
        return json.loads(r.stdout), ""
    except ValueError:
        return None, "非 JSON"


def main():
    print("### 1. searchNotesByFilter 单条**全部字段**")
    j, err = _post(LIST_API, {
        "source": "skill",
        "resultSpec": {"includeContent": False, "includeResources": False,
                       "includeTags": True, "includeResourceContent": False},
        "offset": "0", "limit": "1"})
    if j is None:
        print("  ❌ " + err)
        return 1
    data = j.get("data") or {}
    lst = data.get("noteDetailList") or []
    if not lst:
        print("  （空列表）")
    else:
        for k, v in lst[0].items():
            sv = str(v) if v is not None else ""
            print("  %-22s %-8s len=%-5d %s"
                  % (k, type(v).__name__, len(sv), sv[:60]))
        print("  ⇒ 单条字段名：%s" % list(lst[0].keys()))

    print("\n### 2. getNoteDetail 单条**全部字段**")
    guid = lst[0].get("noteGuid") if lst else None
    if guid:
        j2, err2 = _post(DETAIL_API, {
            "guid": guid, "source": "skill",
            "resultSpec": {"includeContent": True, "includeResources": False,
                           "includeTags": True,
                           "includeResourceContent": False}})
        if j2 is None:
            print("  ❌ " + err2)
        else:
            det = (j2.get("data") or {}).get("dataDetail") or {}
            for k, v in det.items():
                sv = str(v) if v is not None else ""
                print("  %-22s %-8s len=%-5d %s"
                      % (k, type(v).__name__, len(sv), sv[:60]))
            print("  ⇒ 单条字段名：%s" % list(det.keys()))

    print("\n### 3. api-commands.md 里跟时间有关的行")
    ac = os.path.join(BASE, "references", "api-commands.md")
    if os.path.isfile(ac):
        txt = open(ac, encoding="utf-8", errors="replace").read()
        pat = re.compile(r"(creat|update|time|date|sort)", re.I)
        n = 0
        for ln in txt.splitlines():
            if pat.search(ln) and ("note" in ln.lower() or "filter" in ln.lower()
                                   or "sort" in ln.lower()):
                print("  " + ln.strip()[:130])
                n += 1
                if n >= 18:
                    print("  …（截断）")
                    break
        if not n:
            print("  （没有匹配行）")
    else:
        print("  （无 api-commands.md）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
