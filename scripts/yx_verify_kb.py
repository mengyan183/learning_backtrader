#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证 `yinxiang` 集合：**正文没被 `col.update` 清空**（2026-12-01）。

【为什么必须验】
  `yx_backfill_meta.py` 用 `col.update(ids=..., metadatas=...)` 只传了元数据 ✗
  ChromaDB 的 `update` 是**全量替换语义**（某些版本会把没传的 `documents` 清空）✗
  若真清空 ⇒ `col.count()` 仍是 320 ⇒ **看起来正常但内容没了** ✗
  ⇒ 必须查 `documents` 实际长度 ✓

【同时验】
  ① `col.get(include=["documents","metadatas"])` 前 3 条的正文长度
  ② `kb_search.search_results(..., source="yinxiang")` 的 snippet 是否非空
  ③ `source="all"` 能否同时返回两类
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

DB_DIR = REPO / "Data" / "kb" / "chroma"
COLLECTION = "yinxiang"
OLLAMA_URL = "http://127.0.0.1:11434"
EMBED_MODEL = os.getenv("FG_EMBED_MODEL", "bge-m3")


def main():
    import chromadb
    from chromadb.utils.embedding_functions import OllamaEmbeddingFunction

    client = chromadb.PersistentClient(path=str(DB_DIR))
    emb = OllamaEmbeddingFunction(url=OLLAMA_URL, model_name=EMBED_MODEL)
    col = client.get_or_create_collection(COLLECTION, embedding_function=emb)
    n = col.count()
    print("### 1. 集合 %s 共 %d 块" % (COLLECTION, n))

    got = col.get(limit=3, include=["documents", "metadatas"])
    docs = got.get("documents") or []
    print("  前 3 条正文长度：%s" % [len(str(d or "")) for d in docs])
    empty = sum(1 for d in docs if not str(d or "").strip())
    print("  其中空正文：%d 条 %s" % (empty, "✗ **被清空了**" if empty else "✓"))
    if docs and docs[0]:
        print("  样例：%s" % str(docs[0])[:120].replace("\n", " "))

    # 全量统计正文长度
    allg = col.get(include=["documents"])
    alld = [len(str(d or "")) for d in (allg.get("documents") or [])]
    if alld:
        s = sorted(alld)
        print("  全量正文长度：min %d / 中位 %d / max %d / 空 %d 条"
              % (s[0], s[len(s) // 2], s[-1],
                 sum(1 for x in alld if x == 0)))

    print("\n### 2. kb_search 实测")
    try:
        import kb_search
    except Exception as e:                          # noqa: BLE001
        print("  ❌ import 失败：%s: %s" % (type(e).__name__, e))
        return 1
    for src in ("yinxiang", "all"):
        rows = kb_search.search_results("止盈 卖出 策略", n=3, source=src)
        print("  source=%-9s 命中 %d 条" % (src, len(rows)))
        for r in rows[:3]:
            print("     [%s] %s（%s）score %.3f | snippet %d 字"
                  % (r.get("channel", "?")[:20], r.get("title", "?")[:26],
                     r.get("date", "?"), r.get("score", 0),
                     len(r.get("snippet") or "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
