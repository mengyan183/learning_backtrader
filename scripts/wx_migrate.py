#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 `wechat_article` 从 `yt_trading` 迁到独立集合（2026-12-01）。

【为什么】
  7 篇公众号要点（UBS / 伯恩斯坦 等，**人工提炼**）
  被 `_kb_add_wechat*.py` 硬编码写进了 `yt_trading`（字幕集合）✗
  ⇒ 与 YouTube 字幕抢检索位，且 `--source yt` 会一起返回 ✗
  ⇒ 它们**不是字幕**、也**不是印象笔记原文** ⇒ 独立成第三个集合 ✓

【关键：复用 embedding，不重算】
  `col.get(include=["embeddings"])` 取出现成向量
  ⇒ `new_col.add(embeddings=...)` 直接写入 ⇒ **零 Ollama 调用** ✓
  ⚠️ 若重算，7 篇 × 每篇几十块 ⇒ 要几分钟 ✗

【安全】
  ⚠️ **先写新集合、再删旧块** —— 顺序反了会丢数据 ✗
  ⚠️ 默认 dry-run，`--apply` 才动手 ✓
  ⚠️ 只动 `channel == "wechat_article"` 的块，**不碰字幕** ✓

【用法】
  python3 wx_migrate.py            # dry-run
  python3 wx_migrate.py --apply    # 真迁
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

DB_DIR = REPO / "Data" / "kb" / "chroma"
SRC = "yt_trading"
DST = "wechat_article"
CHANNEL = "wechat_article"
OLLAMA_URL = "http://127.0.0.1:11434"
EMBED_MODEL = os.getenv("FG_EMBED_MODEL", "bge-m3")


def main():
    apply = "--apply" in sys.argv
    import chromadb
    from chromadb.utils.embedding_functions import OllamaEmbeddingFunction

    client = chromadb.PersistentClient(path=str(DB_DIR))
    emb = OllamaEmbeddingFunction(url=OLLAMA_URL, model_name=EMBED_MODEL)
    src = client.get_or_create_collection(SRC, embedding_function=emb)
    dst = client.get_or_create_collection(DST, embedding_function=emb)
    print("源 %s：%d 块 | 目标 %s：%d 块"
          % (SRC, src.count(), DST, dst.count()))

    # ① 取出 `channel == wechat_article` 的块（含向量）
    got = src.get(where={"channel": CHANNEL},
                  include=["documents", "metadatas", "embeddings"])
    ids = got.get("ids") or []
    docs = got.get("documents") or []
    metas = got.get("metadatas") or []
    embs = got.get("embeddings")
    print("待迁 %d 块" % len(ids))
    if not ids:
        print("✅ 无待迁块（可能已迁过）")
        return 0

    titles = sorted({(m or {}).get("title", "?") for m in metas})
    print("涉及 %d 篇：" % len(titles))
    for t in titles[:10]:
        print("   · " + str(t)[:60])

    if not apply:
        print("\n[dry-run] 加 `--apply` 才迁 ✓")
        return 0

    # ② **先写新集合**（复用 embedding，不重算）
    existing = set(dst.get()["ids"]) if dst.count() else set()
    add_ids, add_docs, add_metas, add_embs = [], [], [], []
    for i, d, m, e in zip(ids, docs, metas, embs):
        if i in existing:
            continue
        add_ids.append(i)
        add_docs.append(d)
        add_metas.append(m)
        add_embs.append(list(e) if e is not None else None)
    print("\n写入 %s：%d 块（复用向量）" % (DST, len(add_ids)))
    if add_ids:
        dst.add(ids=add_ids, documents=add_docs,
                metadatas=add_metas, embeddings=add_embs)
    print("   %s 现有 %d 块" % (DST, dst.count()))

    # ③ **确认写成功再删旧块**
    if dst.count() < len(add_ids):
        print("⛔ 目标集合块数不足 ⇒ **不删旧块**（防丢数据）✗")
        return 1
    print("\n删除 %s 里的 %d 块" % (SRC, len(ids)))
    src.delete(ids=ids)
    print("   %s 现有 %d 块" % (SRC, src.count()))

    # ④ 验证
    left = src.get(where={"channel": CHANNEL}, include=["metadatas"])
    print("\n✅ 完成：源剩余 %d 块（应为 0），目标 %d 块"
          % (len(left.get("ids") or []), dst.count()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
