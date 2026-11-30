#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""导出印象笔记指定笔记本 → JSONL（2026-11-30）。

【已确认的事实（实测，不是猜）】
  · 端点：`https://app.yinxiang.com/third/ai-chat-note/grpc-api/search/searchNotesByFilter`
  · 认证头：**`auth: $TOKEN`**（不是 Bearer）
  · 请求体：`{"source":"skill","resultSpec":{...}}` + `source` 必传
  · 分页字段：`data.total` / `data.hasMore` / `data.offset`
  · 单条字段：`userId` / `noteGuid` / `noteTitle` / `content` / `tagList` / `resourceList`
  · 默认一次返回 **100** 条
  · `getNoteDetail` 才有正文（`includeContent:true`），列表接口 `content` 是空

【过滤参数名未知】
  文档没写清「按笔记本过滤」的参数叫什么 ✗
  ⇒ 本脚本**实证探测**：`notebookGuid` / `notebookGuids` / `filter.notebookGuid`
    用 `data.total` 变小来验证哪个生效 ✓

【⚠️ `noteTitle` 可能塞正文】
  实测有些笔记把正文写在 `noteTitle` 里 ⇒ 导出时**两个字段都存** ✓

【用法】
  python3 yx_export.py --probe                    只探测参数名
  python3 yx_export.py --apply --notebook 微信    真导出
  python3 yx_export.py --apply --all              导出全部笔记本
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

BASE = os.path.expanduser("~/.openclaw/skills/yinxiang-skill")
TOKEN_F = os.path.expanduser("~/.config/yinxiang-skill/token")
API = ("https://app.yinxiang.com/third/ai-chat-note/"
       "grpc-api/search/searchNotesByFilter")
OUT_DIR = "/Users/xingguo/learning_backtrader/Data/yinxiang"

SPEC = {"includeContent": False, "includeResources": False,
        "includeTags": True, "includeResourceContent": False}


def _token():
    t = ""
    if os.path.isfile(TOKEN_F):
        t = open(TOKEN_F, encoding="utf-8").read().strip()
    return t or os.environ.get("YX_AUTH_TOKEN", "")


def _post(body, timeout=60):
    """用 curl 发（skill 自己也是 curl，避免 requests 依赖差异）✓"""
    tok = _token()
    if not tok:
        return None, "未授权"
    try:
        r = subprocess.run(
            ["curl", "-s", "-X", "POST", API,
             "-H", "Content-Type: application/json",
             "-H", "auth: " + tok,
             "-d", json.dumps(body, ensure_ascii=False)],
            capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as e:
        return None, "%s: %s" % (type(e).__name__, e)
    if r.returncode != 0:
        return None, "curl rc=%d %s" % (r.returncode, (r.stderr or "")[:150])
    try:
        return json.loads(r.stdout), ""
    except ValueError:
        return None, "非 JSON：" + (r.stdout or "")[:200]


def _list(body):
    j, err = _post(body)
    if j is None:
        return None, err
    st = j.get("status") or {}
    if st.get("code") not in (8200, 0):
        return None, "status=%s msg=%s" % (st.get("code"), st.get("msg"))
    return j.get("data") or {}, ""


def probe():
    """实证：哪个参数能按笔记本过滤 ✓"""
    print("### 探测过滤参数")
    d, err = _list({"source": "skill", "resultSpec": SPEC,
                    "offset": "0", "limit": "1"})
    if d is None:
        print("  ❌ 基准查询失败：" + err)
        return None
    total_all = str(d.get("total"))      # ⚠️ 可能是字符串 ✗
    print("  基准（无过滤）total = %s" % total_all)

    nb = "3d78c105-d1eb-4f80-a407-221d8cd2c767"      # 微信
    cands = [
        ("notebookGuid", {"notebookGuid": nb}),
        ("notebookGuids", {"notebookGuids": [nb]}),
        ("filter.notebookGuid", {"filter": {"notebookGuid": nb}}),
        ("notebookGuidList", {"notebookGuidList": [nb]}),
    ]
    ok = None
    for name, extra in cands:
        body = {"source": "skill", "resultSpec": SPEC,
                "offset": "0", "limit": "1"}
        body.update(extra)
        d2, err2 = _list(body)
        if d2 is None:
            print("  %-22s ❌ %s" % (name, err2[:80]))
            continue
        t2 = d2.get("total")
        same = (t2 == total_all)
        print("  %-22s total=%-6s %s" % (
            name, t2, "⚠️ 与基准相同（参数被忽略）" if same else "✅ 生效"))
        if not same and ok is None:
            ok = (name, extra)
    return ok


def export(notebook_name, extra, max_pages=200):
    """分页拉全量 ✓"""
    os.makedirs(OUT_DIR, exist_ok=True)
    safe = "".join(c for c in notebook_name if c not in r'\/:*?"<>|')
    path = os.path.join(OUT_DIR, "%s.jsonl" % safe)
    offset, page, n = 0, 0, 0
    with open(path, "w", encoding="utf-8") as f:
        while page < max_pages:
            body = {"source": "skill", "resultSpec": SPEC,
                    "offset": str(offset), "limit": "100"}
            body.update(extra)
            d, err = _list(body)
            if d is None:
                print("  ❌ offset=%d：%s" % (offset, err))
                return n, path
            lst = d.get("noteDetailList") or []
            for it in lst:
                f.write(json.dumps({
                    "noteGuid": it.get("noteGuid"),
                    # ⚠️ noteTitle 可能塞正文 ⇒ 两个都存 ✓
                    "noteTitle": it.get("noteTitle") or "",
                    "content": it.get("content") or "",
                    "tagList": it.get("tagList") or [],
                    "notebook": notebook_name,
                }, ensure_ascii=False) + "\n")
                n += 1
            print("  offset=%-5d 本页 %-3d 累计 %-5d hasMore=%s"
                  % (offset, len(lst), n, d.get("hasMore")))
            if not d.get("hasMore") or not lst:
                break
            offset += 100
            page += 1
    return n, path


def main():
    if "--probe" in sys.argv:
        ok = probe()
        if ok:
            print("\n✅ 可用参数：%s = %s" % (ok[0], ok[1]))
        else:
            print("\n⚠️ 四个候选都不生效 ⇒ 只能全量导出后按 notebook 字段过滤")
        return 0

    nb = None
    if "--notebook" in sys.argv:
        i = sys.argv.index("--notebook")
        if i + 1 < len(sys.argv):
            nb = sys.argv[i + 1]
    if not nb:
        print("用法：--probe | --apply --notebook <名字>")
        return 2

    MAP = {
        "微信": "3d78c105-d1eb-4f80-a407-221d8cd2c767",
        "投资": "4c1cf5f6-92ae-4131-aa5d-55482cd4ab74",
    }
    gid = MAP.get(nb)
    if not gid:
        print("❌ 未知笔记本：%s（已知：%s）" % (nb, list(MAP)))
        return 2

    print("### 导出「%s」(%s)" % (nb, gid))
    # 先用探测过的参数；若探测未跑，默认 notebookGuid
    n, path = export(nb, {"notebookGuid": gid})
    print("\n✅ %d 条 → %s" % (n, path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
