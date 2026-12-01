#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""删除 `yinxiang` 集合里**过短**的块（2026-12-01）。

【为什么】
  入库后发现 `全量正文长度：min 6`（有一条只有 6 字，如「银行卡卡号」）✗
  ⇒ 这种块在向量检索里只产生噪声（语义几乎为空）✗
  ⇒ 用户裁定：**排除** ✓

【为什么不重建集合】
  `--full` 重建要重算 320 块向量（约 5 分钟）✗
  ⇒ 只需 `col.delete(ids=[...])` ⇒ **秒级**，不动其他块 ✓
  （`yx_to_kb.py` 里的 `MIN_CHARS=20` 已改，**未来**入库不会再产生短块 ✓）

【用法】
  python3 yx_prune_short.py            # dry-run
  python3 yx_prune_short.py --apply    # 真删
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

DB_DIR = REPO / "Data" / "kb" / "chroma"
COLLECTION = "yinxiang"
OLLAMA_URL = "http://127.0.0.1:11434"
EMBED_MODEL = os.getenv("FG_EMBED_MODEL", "bge-m3")
MIN_CHARS = 20


def main():
    apply = "--apply" in sys.argv
    import chromadb
    from chromadb.utils.embedding_functions import OllamaEmbeddingFunction

    client = chromadb.PersistentClient(path=str(DB_DIR))
    emb = OllamaEmbeddingFunction(url=OLLAMA_URL, model_name=EMBED_MODEL)
    col = client.get_or_create_collection(COLLECTION, embedding_function=emb)
    n0 = col.count()
    print("集合 %s 共 %d 块" % (COLLECTION, n0))
    if not n0:
        return 1

    got = col.get(include=["documents", "metadatas"])
    ids, docs = got["ids"], got.get("documents") or []
    metas = got.get("metadatas") or []
    kill = []
    for i, d, m in zip(ids, docs, metas):
        if len(str(d or "").strip()) < MIN_CHARS:
            kill.append((i, len(str(d or "")), (m or {}).get("noteTitle", "")))

    print("待删（正文 < %d 字）：%d 块" % (MIN_CHARS, len(kill)))
    for i, ln, t in kill[:15]:
        print("   %-42s %d 字 | %s" % (i[:42], ln, str(t)[:30]))
    if len(kill) > 15:
        print("   …（还有 %d 块）" % (len(kill) - 15))

    if not kill:
        print("✅ 无需改动")
        return 0
    if not apply:
        print("\n[dry-run] 加 `--apply` 才删 ✓")
        return 0

    col.delete(ids=[i for i, _l, _t in kill])
    print("✅ 已删除 %d 块 ⇒ 集合现 %d 块" % (len(kill), col.count()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
