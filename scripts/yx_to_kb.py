#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""印象笔记 → ChromaDB 集合 `yinxiang`（2026-12-01）。

【为什么】
  139 条笔记已取到正文（`Data/yinxiang/*.full.jsonl`）✓
  ⇒ 要纳入现有知识库，供检索复用 ✓

【沿用 `kb_build.py` 的同一套配置】—— 不新增依赖、不换模型 ✓
  · 向量库：`Data/kb/chroma`（**同一个** PersistentClient）
  · Embedding：Ollama `bge-m3` @ `127.0.0.1:11434`
  · 分块：1800 字 / 200 重叠（与字幕一致）

【与字幕集合的区别】
  · 集合名：**`yinxiang`**（不混进 `yt_trading`）✓
    理由：检索意图不同（字幕=「某人说过什么」，笔记=「我记过什么」），
          且元数据 schema 不同（字幕有 `video_id`/`channel`，笔记没有）✗
  · 元数据：`noteGuid` / `noteTitle` / `notebook` / `chunk`
  · **短正文不丢**：字幕那边 `len(c) > 60` 会过滤掉短块 ✗
    但笔记里有 `content` 只有 29 字的（「投资」中位 29 字）✗
    ⇒ 若整篇 < 60 字，**整篇作为一个 chunk** 入库 ✓（用户已定「短正文也收」）

【用法】
  python3 yx_to_kb.py            # 增量
  python3 yx_to_kb.py --full     # 重建集合
"""
from __future__ import annotations

import argparse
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
SIZE, OVERLAP = 1800, 200


def chunk_text(text, size=SIZE, overlap=OVERLAP):
    """与 `kb_build.py` 同参数；但**短文本保留**（不按 60 字过滤）✓"""
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]                      # 短篇整篇一块 ✓
    out = []
    for i in range(0, len(text), size - overlap):
        c = text[i:i + size].strip()
        if len(c) > 60:
            out.append(c)
    return out


def build(full=False):
    import chromadb
    from chromadb.utils.embedding_functions import OllamaEmbeddingFunction

    client = chromadb.PersistentClient(path=str(DB_DIR))
    if full and COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)
        print("已删除旧集合 %s" % COLLECTION)
    emb = OllamaEmbeddingFunction(url=OLLAMA_URL, model_name=EMBED_MODEL)
    col = client.get_or_create_collection(COLLECTION, embedding_function=emb)
    existing = set(col.get()["ids"]) if col.count() else set()
    print("集合 %s 现有 %d 块" % (COLLECTION, len(existing)))

    added = skipped = 0
    for p in sorted(SRC_DIR.glob("*.full.jsonl")):
        nb = p.stem.replace(".full", "")
        n_doc = 0
        for ln in open(p, encoding="utf-8"):
            if not ln.strip():
                continue
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            guid = r.get("noteGuid")
            if not guid:
                continue
            chunks = chunk_text(r.get("content") or "")
            if not chunks:
                skipped += 1
                continue
            ids, docs, metas = [], [], []
            for i, ch in enumerate(chunks):
                _id = "yx_%s_%d" % (guid, i)
                if _id in existing:
                    continue
                ids.append(_id)
                docs.append(ch)
                metas.append({
                    "noteGuid": guid,
                    "noteTitle": (r.get("noteTitle") or "")[:200],
                    "notebook": nb,
                    "chunk": i,
                    "source": "yinxiang",
                })
            if not ids:
                continue
            col.add(ids=ids, documents=docs, metadatas=metas)
            added += len(ids)
            n_doc += 1
        print("  %-12s %d 篇 → %d 块" % (nb, n_doc, added))

    print("\n✅ 入库完成：新增 %d 块，跳过 %d 篇（无正文），集合共 %d 块"
          % (added, skipped, col.count()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="重建集合")
    build(full=ap.parse_args().full)
