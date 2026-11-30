#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印 `getNoteDetail` 的**完整返回结构**（2026-11-30）。

【为什么】
  N+1 拿了 139 条，但 `content` 仍**全空** ✗
  ⇒ 正文一定在**别的字段**，而我的 `yx_fetch_detail.py` 只存了
    `noteTitle` / `content` / `tagList` ⇒ **把真正的正文字段丢了** ✗
  ⇒ 必须先看返回里到底有哪些 key ✓

【只读】只调一次 `getNoteDetail`（取第一条的 GUID），不写任何文件 ✓
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

TOKEN_F = os.path.expanduser("~/.config/yinxiang-skill/token")
API = ("https://app.yinxiang.com/third/ai-chat-note/"
       "grpc-api/search/getNoteDetail")
D = "/Users/xingguo/learning_backtrader/Data/yinxiang"


def _token():
    t = ""
    if os.path.isfile(TOKEN_F):
        t = open(TOKEN_F, encoding="utf-8").read().strip()
    return t or os.environ.get("YX_AUTH_TOKEN", "")


def _walk(obj, prefix="", depth=0, out=None):
    """递归列出所有 key + 类型 + 长度。"""
    if out is None:
        out = []
    if depth > 3:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = "%s.%s" % (prefix, k) if prefix else k
            if isinstance(v, (dict, list)):
                _walk(v, p, depth + 1, out)
            else:
                sv = str(v) if v is not None else ""
                out.append("%-40s %-8s len=%d  %s"
                           % (p, type(v).__name__, len(sv), sv[:60]))
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:3]):
            _walk(v, "%s[%d]" % (prefix, i), depth + 1, out)
    return out


def main():
    # 取第一条 GUID
    src = os.path.join(D, "微信.full.jsonl")
    if not os.path.isfile(src):
        src = os.path.join(D, "微信.jsonl")
    guid = None
    if os.path.isfile(src):
        for ln in open(src, encoding="utf-8"):
            if ln.strip():
                guid = json.loads(ln).get("noteGuid")
                break
    if not guid:
        print("❌ 拿不到 GUID")
        return 1
    print("GUID:", guid)

    r = subprocess.run(
        ["curl", "-s", "-X", "POST", API,
         "-H", "Content-Type: application/json",
         "-H", "auth: " + _token(),
         "-d", json.dumps({"guid": guid, "source": "skill",
                           "resultSpec": {"includeContent": True,
                                          "includeResources": False,
                                          "includeTags": True,
                                          "includeResourceContent": False}})],
        capture_output=True, text=True, timeout=45)
    print("curl rc=%d，响应 %d 字节" % (r.returncode, len(r.stdout or "")))
    if r.returncode != 0:
        print("stderr:", (r.stderr or "")[:300])
        return 1
    try:
        j = json.loads(r.stdout)
    except ValueError:
        print("非 JSON，前 400 字：")
        print((r.stdout or "")[:400])
        return 1

    print("\n=== 顶层 key ===")
    print(list(j.keys()))
    st = j.get("status") or {}
    print("status:", st)

    print("\n=== 全部字段（含嵌套，最多 3 层）===")
    for ln in _walk(j):
        print("  " + ln)

    print("\n=== 原始 JSON 前 1200 字 ===")
    print(r.stdout[:1200])
    return 0


if __name__ == "__main__":
    sys.exit(main())
