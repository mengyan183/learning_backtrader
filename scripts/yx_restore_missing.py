#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""补回 `yinxiang` 集合里**缺失**的笔记块（2026-12-01）。

【为什么】
  `yx_prune_short.py` 按「正文 < 20 字 = 噪声」删了 10 块 ✗
  但实测那 10 条**全是「投资」笔记本的主题索引**：
    `教育`(12) / `美股`(7) / `债券`(6) / `数字货币`(15) / `A股高端制造40强`(9)
    `第三代半导体`(7) / `房地产`(19) / `长租公寓`(14) / `社会现实`(12) / `期货产品`(13)
  ⇒ 它们是「标签式笔记」，标题即内容，**不是噪声** ✗
  ⇒ 判据错了 ⇒ 补回 ✓

【怎么做】
  ① 读 `.full.jsonl` 全部 `noteGuid`
  ② 读集合里全部 `noteGuid`
  ③ **差集** = 缺的 ⇒ 按**整篇一块**入库（**绕过 `MIN_CHARS` 过滤**）✓
  ⇒ 不碰已有的块（不重算它们的向量）✓

【用法】
  python3 yx_restore_missing.py            # dry-run
  python3 yx_restore_missing.py --apply    # 真补
"""
from __future__ import annotations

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
BATCH = 8


def chunk_all(text, size=SIZE, overlap=OVERLAP):
    """**不过滤短块** —— 整篇 < size 就整篇一块 ✓"""
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    return [text[i:i + size].strip()
            for i in range(0, len(text), size - overlap)
            if text[i:i + size].strip()]


def main():
    apply = "--apply" in sys.argv
    import chromadb
    from chromadb.utils.embedding_functions import OllamaEmbeddingFunction

    client = chromadb.PersistentClient(path=str(DB_DIR))
    emb = OllamaEmbeddingFunction(url=OLLAMA_URL, model_name=EMBED_MODEL)
    col = client.get_or_create_collection(COLLECTION, embedding_function=emb)

    have = set()
    if col.count():
        got = col.get(include=["metadatas"])
        for m in (got.get("metadatas") or []):
            g = (m or {}).get("noteGuid")
            if g:
                have.add(g)
    print("集合现有 %d 块，覆盖 %d 篇" % (col.count(), len(have)))

    # ① 收集缺失的笔记
    missing = []
    for p in sorted(SRC_DIR.glob("*.full.jsonl")):
        nb = p.stem.replace(".full", "")
        ts = os.path.getmtime(p)
        import datetime as dt
        imp = dt.date.fromtimestamp(ts).isoformat()
        for ln in open(p, encoding="utf-8"):
            if not ln.strip():
                continue
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            g = r.get("noteGuid")
            if not g or g in have:
                continue
            ch = chunk_all(r.get("content") or "")
            if not ch:
                continue
            missing.append((nb, imp, r, ch))

    print("缺失 %d 篇" % len(missing))
    for nb, _imp, r, ch in missing[:20]:
        print("   %-8s %-24s %d 字 → %d 块"
              % (nb, str(r.get("noteTitle") or "")[:24],
                 len(str(r.get("content") or "")), len(ch)))
    if len(missing) > 20:
        print("   …（还有 %d 篇）" % (len(missing) - 20))

    if not missing:
        print("✅ 无缺失")
        return 0
    if not apply:
        print("\n[dry-run] 加 `--apply` 才补 ✓")
        return 0

    # ② 分批补
    added = 0
    for nb, imp, r, ch in missing:
        g = r["noteGuid"]
        ids = ["yx_%s_%d" % (g, i) for i in range(len(ch))]
        metas = [{"noteGuid": g,
                  "noteTitle": (r.get("noteTitle") or "")[:200],
                  "notebook": nb, "chunk": i,
                  "source": "yinxiang", "imported_at": imp}
                 for i in range(len(ch))]
        for i in range(0, len(ids), BATCH):
            col.add(ids=ids[i:i + BATCH], documents=ch[i:i + BATCH],
                    metadatas=metas[i:i + BATCH])
            added += min(BATCH, len(ids) - i)
    print("\n✅ 已补回 %d 块 ⇒ 集合现 %d 块" % (added, col.count()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
