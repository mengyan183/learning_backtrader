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
#: 每批 add 的块数（8 块 ≈ 14400 字 ⇒ 单次 embed 请求不会超时）✓
BATCH = 8


#: 🔴 2026-12-01：**判据改成「正文非空即收」** ✗
#   事故：原来用 `MIN_CHARS=20`（按长度判噪声）⇒ 删掉了 10 条
#     「投资」笔记本的**主题索引**笔记（「教育」12 字 /「美股」7 字 /
#     「债券」6 字 /「期货产品」13 字…）✗
#   那 10 条**标题即内容**，是标签式笔记，不是噪声 ✗
#   ⇒ **长度不是噪声的判据** —— 空才是 ✓
#   ⚠️ 与 `kb_build.py` 的 `> 60` 不同：那个会把「投资」中位 29 字的笔记全丢 ✗
#   ⚠️ 副作用：正文只有 1-2 个字的块也会进库（实测没有这种）✓
def chunk_text(text, size=SIZE, overlap=OVERLAP):
    """与 `kb_build.py` 同参数；但**只丢空块**（不按长度过滤）✓"""
    text = (text or "").strip()
    if not text:
        return []                          # 空 ⇒ 丢 ✓
    if len(text) <= size:
        return [text]                      # 短篇整篇一块 ✓
    out = []
    for i in range(0, len(text), size - overlap):
        c = text[i:i + size].strip()
        if c:                              # **非空即收** ✓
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
    _added_before = 0
    n_batch_fail = 0
    err_samples = []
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
            # 🔴 2026-12-01：**分批 add + 单批失败继续** ✗
            #   实测失败：微信有一条 `content` 79354 字 ⇒ 分块约 50 块 ⇒
            #     `col.add` 一次性把它们全发给 Ollama ⇒ httpx 层报错 ✗
            #     （`kb_build.py` 按 VTT 文件 add，每篇只有几块 ⇒ 从没触发）
            #   ⇒ 每批 8 块（≈14400 字/请求）✓
            #   ⚠️ **必须打印异常类型** —— 否则「失败继续」会把
            #      ConnectError（url 配错）和 ReadTimeout（批太大）混为一谈 ✗
            for _i in range(0, len(ids), BATCH):
                try:
                    col.add(ids=ids[_i:_i + BATCH],
                            documents=docs[_i:_i + BATCH],
                            metadatas=metas[_i:_i + BATCH])
                    added += min(BATCH, len(ids) - _i)
                except Exception as e:                    # noqa: BLE001
                    n_batch_fail += 1
                    _msg = "%s: %s" % (type(e).__name__, str(e)[:160])
                    print("    ❌ 批次 %d~%d 失败 → %s"
                          % (_i, min(_i + BATCH, len(ids)), _msg))
                    if n_batch_fail <= 3:
                        err_samples.append(_msg)
            n_doc += 1
        # 🔴 2026-12-01：**打印本笔记本的新增数，不是全局累计** ✗
        #   原来打的是全局 `added` ⇒ 「投资 158 块」实际是「微信 125 + 投资 33」
        #   ⇒ 看着像投资有 158 块，严重误导 ✗
        print("  %-12s %d 篇 → %d 块（累计 %d）"
              % (nb, n_doc, added - _added_before, added))
        _added_before = added

    print("\n✅ 入库完成：新增 %d 块，跳过 %d 篇（无正文），集合共 %d 块"
          % (added, skipped, col.count()))
    # 🔴 2026-12-01：**失败批次必须显式报告** ✗
    #   「单批失败继续」的代价是：跑完看起来成功，实际少了数据 ✗
    #   ⇒ 打印批次数 + 前 3 个异常样本（区分 ConnectError / ReadTimeout）✓
    if n_batch_fail:
        print("⚠️ **%d 个批次失败**（数据不完整）✗" % n_batch_fail)
        for s in err_samples:
            print("   · " + s)
        print("   ⇒ 若是 `ConnectError`：`OllamaEmbeddingFunction` 的 url 没生效 ✗")
        print("   ⇒ 若是 `ReadTimeout`：批还是太大 ⇒ 把 `BATCH` 降到 4 ✓")
        print("   ⇒ 重跑本脚本会**只补缺失的 id**（增量）✓")
        return 1
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="重建集合")
    build(full=ap.parse_args().full)
