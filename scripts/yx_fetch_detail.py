#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐篇取印象笔记正文（N+1）→ `<笔记本>.full.jsonl`（2026-11-30）。

【端点与字段（**实测确认**，2026-11-30 转储）】
  POST https://app.yinxiang.com/third/ai-chat-note/grpc-api/search/getNoteDetail
  Header: `auth: <TOKEN>`
  Body:   {"guid":"<GUID>","source":"skill","resultSpec":{"includeContent":true,...}}
  返回：  `data.dataDetail.{noteGuid,noteTitle,content}`  ← **正文在 dataDetail 里** ✓
          ⚠️ 不是 `data.content`（那层是空的 ✗ —— 上一版就是这么错的 ✗）

【三道保护】
  ① **断点续传**：`<笔记本>.full.jsonl` 里 **content 非空**的 GUID 才跳过 ✓
     ⚠️ 上一版只按 GUID 判「已完成」⇒ 139 条空 content 被当成「已完成」✗
        重跑会秒完成、什么都没做 ✗
     ⇒ 现在改成「content 非空才算完成」⇒ 空的自动重取 ✓
  ② **限速**：每篇间隔 0.15s ✓
  ③ **单篇重试**：失败重试 2 次（1s/2s），仍失败记 `._failed.jsonl` 并继续 ✓

【用法】
  python3 yx_fetch_detail.py --apply --notebook 微信 --limit 1    ← **先测 1 篇** ✓
  python3 yx_fetch_detail.py --apply --notebook 微信              ← 全量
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
    """取单篇详情；返回 (dataDetail|None, err)"""
    try:
        r = subprocess.run(
            ["curl", "-s", "-X", "POST", API,
             "-H", "Content-Type: application/json",
             "-H", "auth: " + _token(),
             "-d", json.dumps({"guid": guid, "source": "skill",
                               "resultSpec": SPEC}, ensure_ascii=False)],
            capture_output=True, text=True, timeout=45)
    except (subprocess.TimeoutExpired, OSError) as e:
        return None, type(e).__name__
    if r.returncode != 0:
        return None, "curl rc=%d" % r.returncode
    try:
        j = json.loads(r.stdout)
    except ValueError:
        return None, "非 JSON"
    st = j.get("status") or {}
    if st.get("code") not in (8200, 0):
        return None, "code=%s msg=%s" % (st.get("code"), str(st.get("msg"))[:60])
    data = j.get("data") or {}
    # 🔴 正文在 `dataDetail` 里（实测）✓ 兼容两种位置，防以后再变 ✓
    det = data.get("dataDetail") or data
    return det, ""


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
        print("用法：--apply --notebook <名字> [--limit N]")
        return 2
    limit = 0
    if "--limit" in sys.argv:
        i = sys.argv.index("--limit")
        if i + 1 < len(sys.argv):
            limit = max(int(sys.argv[i + 1]), 0)

    src = os.path.join(D, "%s.jsonl" % nb)
    if not os.path.isfile(src):
        print("❌ 源文件不存在：%s" % src)
        return 1
    out = os.path.join(D, "%s.full.jsonl" % nb)
    failed = os.path.join(D, "%s._failed.jsonl" % nb)

    rows = [json.loads(ln) for ln in open(src, encoding="utf-8") if ln.strip()]

    # ① 断点续传：**content 非空**才算完成 ✓
    done = set()
    if os.path.isfile(out):
        for ln in open(out, encoding="utf-8"):
            if not ln.strip():
                continue
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if rec.get("content"):           # 空的 ⇒ 视为未完成 ⇒ 重取 ✓
                done.add(rec.get("noteGuid"))
    todo = [r for r in rows if r.get("noteGuid") not in done]
    if limit:
        todo = todo[:limit]
    print("### %s：共 %d 条，已完成 %d，本次待取 %d%s"
          % (nb, len(rows), len(done), len(todo),
             "（--limit %d）" % limit if limit else ""))

    n_ok = n_fail = 0
    with open(out, "a", encoding="utf-8") as fo, \
            open(failed, "a", encoding="utf-8") as ff:
        for k, r in enumerate(todo, 1):
            guid = r["noteGuid"]
            det, err = None, ""
            for attempt in range(3):                 # ③ 单篇重试
                det, err = _detail(guid)
                if det is not None:
                    break
                if attempt < 2:
                    time.sleep(1.0 * (attempt + 1))
            if det is None:
                n_fail += 1
                ff.write(json.dumps({"noteGuid": guid, "err": err},
                                    ensure_ascii=False) + "\n")
                print("  [%3d/%3d] ❌ %s（%s）" % (k, len(todo), guid[:8], err))
                continue
            rec = {
                "noteGuid": guid,
                "noteTitle": det.get("noteTitle") or r.get("noteTitle") or "",
                "content": det.get("content") or "",
                "tagList": det.get("tagList") or [],
                "notebook": nb,
            }
            fo.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fo.flush()
            n_ok += 1
            if limit or k % 20 == 0 or k == len(todo):
                print("  [%3d/%3d] ✅ content %d 字 | title %r"
                      % (k, len(todo), len(rec["content"]),
                         rec["noteTitle"][:24]))
            time.sleep(SLEEP)                        # ② 限速

    # 🔴 2026-11-30：**跑完 compact** ✗
    #   旧 `.full.jsonl` 里有 139 条 **content 为空**的记录（上一版字段读错）✗
    #   新判据会重取它们 ⇒ 文件里同一 GUID 出现**两条**（一条空、一条有正文）✗
    #   若入库脚本按行读、不去重 ⇒ 空记录也会进 ChromaDB ✗
    #   ⇒ 按 GUID 去重，**优先保留 content 非空的那条** ✓
    _compact(out)

    print("\n✅ %s：成功 %d / 失败 %d ⇒ %s"
          % (nb, n_ok, n_fail, out))
    if n_fail:
        print("   ⚠️ 失败清单：%s（重跑会自动重试 ✓）" % failed)
    return 0 if n_fail == 0 else 1


def _compact(path):
    """按 `noteGuid` 去重，保留 content 最长的那条 ✓"""
    if not os.path.isfile(path):
        return
    best = {}
    n_raw = 0
    for ln in open(path, encoding="utf-8"):
        if not ln.strip():
            continue
        n_raw += 1
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        g = r.get("noteGuid")
        if not g:
            continue
        if g not in best or len(str(r.get("content") or "")) > \
                len(str(best[g].get("content") or "")):
            best[g] = r
    if n_raw == len(best):
        return
    with open(path, "w", encoding="utf-8") as f:
        for g in sorted(best):
            f.write(json.dumps(best[g], ensure_ascii=False) + "\n")
    print("  🧹 去重：%d 行 → %d 条（保留 content 最长的）"
          % (n_raw, len(best)))


if __name__ == "__main__":
    sys.exit(main())
