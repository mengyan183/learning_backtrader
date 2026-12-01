#!/usr/bin/env python3
"""知识库检索：语义查询 YouTube 交易知识库（ChromaDB）。
用法: .venv/bin/python scripts/kb_search.py "止盈策略"
      .venv/bin/python scripts/kb_search.py "risk management" -n 5
      .venv/bin/python scripts/kb_search.py "宏观" --since 90    只看近90天观点优先
      .venv/bin/python scripts/kb_search.py "factor investing" --channel BenFelix,QuantPy
      .venv/bin/python scripts/kb_search.py --top 只打印来源标题
"""
import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
DB_DIR = REPO / "Data" / "kb" / "chroma"
COLLECTION = "yt_trading"
#: 🔴 2026-12-01：印象笔记集合（`scripts/yx_to_kb.py` 写入）✓
#   为什么不混进 `yt_trading`：检索意图不同（字幕=「某人说过什么」，
#   笔记=「我记过什么」），且元数据 schema 不同（字幕有 video_id/channel，
#   笔记只有 noteGuid/noteTitle/notebook）✗
COLLECTION_YX = "yinxiang"
#: 🔴 2026-12-01：**公众号要点独立集合** ✗
#   原来 7 篇 `wechat_article`（UBS/伯恩斯坦 等**人工提炼的要点**）
#   混在 `yt_trading` 里 ✗ ⇒ 和 YouTube 字幕抢位置，且 `--source yt` 会一起返回 ✗
#   它们**不是字幕**、也**不是印象笔记原文** ⇒ 独立成第三个集合 ✓
#   ⚠️ 元数据结构与 `yt_trading` 相同（`video_id`/`channel`/`title`/`date`）✓
COLLECTION_WX = "wechat_article"
#: `--source` 的取值 → 要查的集合列表 ✓
SOURCES = {
    "yt": [COLLECTION],
    "yinxiang": [COLLECTION_YX],
    "wechat": [COLLECTION_WX],
    "all": [COLLECTION, COLLECTION_WX, COLLECTION_YX],
}
OLLAMA_URL = "http://127.0.0.1:11434"
EMBED_MODEL = "bge-m3"


def search_results(query, n=4, since=None, channel=None, source=None):
    """结构化检索：返回 list[dict(channel,title,date,score,snippet)]。库接口，供其他脚本 import。
    since: 近 N 天观点优先（有日期且在 N 天内者前置，NA/超期者排后，不排除）。
           ⚠️ **只对 `yt` 有效** —— 笔记集合没有 `date` 元数据 ✗
    channel: 逗号分隔频道名过滤（如 'BenFelix,QuantPy'）。⚠️ 只对 `yt` 有效。
    source: `yt`（默认）/ `yinxiang` / `all`。`all` 时两集合分别查后按 score 合并 ✓
    """
    import datetime
    import chromadb
    from chromadb.utils.embedding_functions import OllamaEmbeddingFunction
    client = chromadb.PersistentClient(path=str(DB_DIR))
    emb = OllamaEmbeddingFunction(url=OLLAMA_URL, model_name=EMBED_MODEL)
    src = (source or "yt").lower()
    names = SOURCES.get(src)
    if not names:
        raise ValueError("source 只能是 %s，收到 %r" % (list(SOURCES), source))
    # 🔴 2026-12-01：**`--since` 对笔记是「导入日」近似** ✗
    #   API 不返回创建时间 ⇒ 只能按 `imported_at` 过滤 ✗
    #   若不提示，用户会以为「最近 30 天写的笔记」，实际是「最近 30 天导入的」✗
    if since and COLLECTION_YX in names:
        print("[warn] 笔记无「创建时间」⇒ `--since` 对笔记按**导入日**近似，"
              "不是「最近写的」✓", file=sys.stderr)
    out = []
    for name in names:
        col = client.get_or_create_collection(name, embedding_function=emb)
        if col.count() == 0:
            continue
        where = None
        # `channel` 只存在于字幕集合的元数据里 ✓
        if channel and name == COLLECTION:
            chs = [c.strip() for c in channel.split(",") if c.strip()]
            if len(chs) == 1:
                where = {"channel": chs[0]}
            elif len(chs) > 1:
                where = {"channel": {"$in": chs}}
        res = col.query(query_texts=[query],
                        n_results=n * 2 if (since or src == "all") else n,
                        where=where)
        for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0],
                                   res["distances"][0]):
            if name == COLLECTION_YX:
                # 笔记：`notebook` 当 channel 位、`noteTitle` 当 title 位、
                # **date 留空**（入库时没存创建时间）✓
                # 🔴 2026-12-01：`date` 用 **`imported_at`**（导入日）✗
                #   印象笔记 API **不返回创建时间**（两个接口都只有 6 字段）✗
                #   ⇒ 用户裁定：用「导入日」当近似，并在输出里**标注「导入」** ✓
                #   ⚠️ 不能让它长得像「发布日期」—— 那会误导 ✗
                out.append({
                    "channel": "印象笔记/" + str(meta.get("notebook", "?")),
                    "title": meta.get("noteTitle", "?"),
                    "date": str(meta.get("imported_at") or "").replace("-", ""),
                    "kind": "yx",
                    "score": round(1 - dist, 3),
                    "snippet": doc.strip(),
                })
            else:
                out.append({
                    "channel": meta.get("channel", "?"),
                    "title": meta.get("title", "?"),
                    "date": meta.get("date", "?"),
                    "kind": "yt",
                    "score": round(1 - dist, 3),
                    "snippet": doc.strip(),
                })
    if src == "all":
        out.sort(key=lambda r: -r["score"])
        out = out[:n]
    if since:
        cutoff = (datetime.date.today() - datetime.timedelta(days=since)).strftime("%Y%m%d")

        def _rank(it):
            d = it["date"]
            recent = bool(d and d != "NA" and d >= cutoff)
            return (0 if recent else 1, -it["score"])

        out.sort(key=_rank)
        out = out[:n]
    return out


def search(query, n=4, top_only=False, since=None, channel=None,
           source=None):
    for r in search_results(query, n=n, since=since, channel=channel,
                            source=source):
        tag = ""
        if since:
            d = r["date"]
            if d and d != "NA":
                recent = d >= (__import__("datetime").date.today() -
                               __import__("datetime").timedelta(days=since)).strftime("%Y%m%d")
                tag = " 近" if recent else " 旧"
            else:
                tag = " 日期NA"
        # 🔴 2026-12-01：**笔记要标「导入」** ✗
        #   笔记的 `date` 是**导入日**，不是发布日（API 拿不到创建时间）✗
        #   若和字幕一样只打 `（20261130）`，读者会当成发布日 ✗
        _dt = ("导入 %s" % r["date"]) if r.get("kind") == "yx" and r["date"] \
            else r["date"]
        if top_only:
            print(f"▶ [{r['channel']}] {r['title']} ({_dt}){tag}")
        else:
            print(f"【{r['channel']}】{r['title']}（{_dt}） 相关度 {r['score']:.3f}{tag}")
            print(r["snippet"][:600])
            print("-" * 60)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("query", help="检索问题")
    ap.add_argument("-n", type=int, default=4)
    ap.add_argument("--top", action="store_true")
    ap.add_argument("--since", type=int, default=None,
                    help="近 N 天观点优先（如 30/90），NA 日期排后不排除")
    ap.add_argument("--channel", default=None,
                    help="按频道过滤，逗号分隔（如 BenFelix,QuantPy）"
                         "；⚠️ 只对 yt 有效")
    # 🔴 2026-12-01：**`--source`** ✓
    #   印象笔记已入 ChromaDB 集合 `yinxiang`（320 块 / 134 篇）✗
    #   但 `kb_search` 原来硬编码 `yt_trading` ⇒ 新集合**检索不到** ✗
    #   ⇒ 加 `--source yt|yinxiang|all`，默认 `yt`（**保持旧行为**）✓
    ap.add_argument("--source", default="yt",
                    choices=["yt", "yinxiang", "wechat", "all"],
                    help="yt=YouTube 字幕（默认）/ yinxiang=印象笔记 / "
                         "all=两者合并按相关度排序")
    args = ap.parse_args()
    search(args.query, n=args.n, top_only=args.top,
           since=args.since, channel=args.channel, source=args.source)
