#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探测 Ollama 与 `bge-m3` 是否可用（2026-12-01）。

【为什么】
  `yx_to_kb.py` 入库失败，栈底是 `httpx` 请求 ✗
  ⇒ 需确认：Ollama 服务在不在、`bge-m3` 模型在不在、能不能真出向量 ✓

【只读】只调 `/api/tags` 与一次 `/api/embed`，不写任何数据 ✓
"""
from __future__ import annotations

import json
import subprocess
import sys

URL = "http://127.0.0.1:11434"


def _curl(path, data=None, timeout=60):
    cmd = ["curl", "-sS", "-m", str(timeout), URL + path]
    if data is not None:
        cmd += ["-H", "Content-Type: application/json",
                "-d", json.dumps(data)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout + 5)
    except (subprocess.TimeoutExpired, OSError) as e:
        return None, "%s" % type(e).__name__
    if r.returncode != 0:
        return None, "curl rc=%d %s" % (r.returncode, (r.stderr or "")[:120])
    try:
        return json.loads(r.stdout), ""
    except ValueError:
        return None, "非 JSON：" + (r.stdout or "")[:120]


def main():
    print("### 1. 服务探活 /api/tags")
    j, err = _curl("/api/tags", timeout=15)
    if j is None:
        print("  ❌ %s" % err)
        print("  ⇒ Ollama 服务**没跑**或端口不通 ⇒ 入库必然失败 ✗")
        return 1
    models = [m.get("name") for m in (j.get("models") or [])]
    print("  ✅ 服务在跑，模型 %d 个：" % len(models))
    for m in models[:15]:
        print("     " + str(m))
    has = any("bge-m3" in str(m) for m in models)
    print("  bge-m3 存在：%s" % ("是 ✓" if has else "**否** ✗"))

    print("\n### 2. 试一次 embedding")
    j2, err2 = _curl("/api/embed", {"model": "bge-m3",
                                    "input": ["测试一下"]}, timeout=90)
    if j2 is None:
        print("  ❌ %s" % err2)
        return 1
    embs = j2.get("embeddings") or []
    print("  ✅ 返回 %d 条向量，维度 %d"
          % (len(embs), len(embs[0]) if embs else 0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
