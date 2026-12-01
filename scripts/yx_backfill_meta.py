#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 `yinxiang` 集合回填 `imported_at` 元数据（2026-12-01）。

【为什么】
  实测两个接口都**没有创建时间** ✗
    `searchNotesByFilter` / `getNoteDetail` 都只返回 6 个字段：
    `userId` / `noteGuid` / `noteTitle` / `content` / `tagList` / `resourceList`
  ⇒ `kb_search --since` 对笔记**永久无效**（`date` 恒空）✗
  ⇒ 用户裁定：**用导入时间当近似**，并在输出里标注清楚 ✓

【`imported_at` 取值】
  用 **`.full.jsonl` 的文件 mtime**（= 导出/落盘那天）✓
  ⚠️ 不用「今天」—— 重跑脚本时不该把日期往前推 ✗
  ⚠️ 不用「笔记创建日」—— API 拿不到 ✗

【只改 metadata，不重算 embedding】
  `col.update(ids=..., metadatas=...)` 只覆盖元数据 ✓
  ⚠️ **不能** 用 `col.add` —— 那会重算向量（320 块 × 17 秒/批 ≈ 5 分钟）✗

【用法】
  python3 yx_backfill_meta.py            # dry-run，只报告
  python3 yx_backfill_meta.py --apply    # 真写
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

DB_DIR = REPO / "Data" / "kb" / "chroma"
SRC_DIR = REPO / "Data" / "yinxiang"
COLLECTION = "yinxiang"
OLLAMA_URL = "http://127.0.0.1:11434"
EMBED_MODEL = os.getenv("FG_EMBED_MODEL", "bge-m3")


def main():
    apply = "--apply" in sys.argv

    # ① 每个笔记本的导入日期（取文件 mtime）
    nb_date = {}
    for p in sorted(SRC_DIR.glob("*.full.jsonl")):
        nb = p.stem.replace(".full", "")
        ts = os.path.getmtime(p)
        nb_date[nb] = dt.date.fromtimestamp(ts).isoformat()
        print("  %-12s 导入日 %s（%s）" % (nb, nb_date[nb], p.name))
    if not nb_date:
        print("❌ 没有 .full.jsonl")
        return 1

    import chromadb
    from chromadb.utils.embedding_functions import OllamaEmbeddingFunction
    client = chromadb.PersistentClient(path=str(DB_DIR))
    emb = OllamaEmbeddingFunction(url=OLLAMA_URL, model_name=EMBED_MODEL)
    col = client.get_or_create_collection(COLLECTION, embedding_function=emb)
    n_all = col.count()
    print("\n集合 %s 共 %d 块" % (COLLECTION, n_all))
    if not n_all:
        return 1

    got = col.get(include=["metadatas"])
    ids = got["ids"]
    metas = got["metadatas"]

    # ② 按 `notebook` 回填 `imported_at`
    new_metas, n_upd, n_skip = [], 0, 0
    for i, m in zip(ids, metas):
        m = dict(m or {})
        nb = m.get("notebook", "")
        d = nb_date.get(nb)
        if not d:
            n_skip += 1
            new_metas.append(m)
            continue
        if m.get("imported_at") == d:
            n_skip += 1
            new_metas.append(m)
            continue
        m["imported_at"] = d
        new_metas.append(m)
        n_upd += 1

    print("需更新 %d 块，跳过 %d 块" % (n_upd, n_skip))
    if not apply:
        print("\n[dry-run] 加 `--apply` 才写 ✓")
        return 0
    if not n_upd:
        print("✅ 无需改动")
        return 0

    # ③ 分批 update（只改 metadata ⇒ 不重算向量）
    BATCH = 100
    for i in range(0, len(ids), BATCH):
        col.update(ids=ids[i:i + BATCH], metadatas=new_metas[i:i + BATCH])
    print("✅ 已更新 %d 块（未重算 embedding）" % n_upd)

    # ④ 抽验
    chk = col.get(ids=ids[:1], include=["metadatas"])
    print("   抽验首条 metadata：%s" % (chk["metadatas"][0] if chk["metadatas"]
                                       else "?"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
