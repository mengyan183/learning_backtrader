#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""诊断 Hermes 服务（8642）为什么**单次 >120s**（2026-12-02）。

【背景】
  `determinism_test.py` 实测：情绪面**两次都 `timed out`**（120s × 2）✗
  而 `max_tokens=800` 生成 300 字中文，正常应 <20s ✗
  ⇒ 说明不是「生成慢」，是**服务本身有问题** ✗

【查什么】
  ① 端口 8642 是否监听
  ② `/v1/models` 是否响应（多快）
  ③ 一次**最小** chat 请求（`max_tokens=10`）耗时
  ④ 一次**接近真实**的请求（`max_tokens=500`）耗时
  ⑤ 报告「哪一步开始慢」

【只读】只发测试请求，不改任何数据 ✓
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO))

import invest_research as ir          # noqa: E402


def _post(url, key, body, timeout=180):
    """返回 (耗时秒, 响应dict|None, 错误)"""
    t0 = time.time()
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer %s" % key,
                 "Content-Type": "application/json"},
        method="POST")
    try:
        raw = urllib.request.build_opener().open(req, timeout=timeout).read()
        return time.time() - t0, json.loads(raw), ""
    except Exception as e:                         # noqa: BLE001
        return time.time() - t0, None, "%s: %s" % (type(e).__name__, str(e)[:160])


def main():
    print("### 1. 配置")
    print("  HERMES_URL  = %s" % ir.HERMES_URL)
    print("  HERMES_ADDR = %s" % (ir.HERMES_ADDR,))
    print("  HERMES_MODEL= %s" % getattr(ir, "HERMES_MODEL", "?"))

    print("\n### 2. 端口探活")
    if ir.HERMES_ADDR:
        ok = ir._port_ok(*ir.HERMES_ADDR)
        print("  %s:%d ⇒ %s" % (ir.HERMES_ADDR[0], ir.HERMES_ADDR[1],
                                 "✅ 监听中" if ok else "❌ 不通"))
        if not ok:
            print("  ⇒ 服务没起 ⇒ 情绪面必然超时 ✓ 这就是根因")
            return 1
    else:
        print("  （未配置 HERMES_ADDR）")

    key = ir._read_hermes_key()
    print("  hermes_key：%s" % ("有" if key else "**无** ✗"))
    if not key:
        return 1

    print("\n### 3. 最小请求（max_tokens=10）")
    secs, resp, err = _post(ir.HERMES_URL, key,
                            {"model": getattr(ir, "HERMES_MODEL", ""),
                             "messages": [{"role": "user", "content": "说\"ok\""}],
                             "max_tokens": 10}, timeout=180)
    print("  耗时 %.1fs ⇒ %s" % (secs, "✅" if resp else "❌ " + err))
    if resp:
        try:
            print("  输出：%r" % (resp["choices"][0]["message"].get("content") or "")[:60])
        except (KeyError, IndexError, TypeError):
            print("  响应结构异常：%s" % list(resp.keys()))

    print("\n### 4. 接近真实（max_tokens=500 + 长 prompt）")
    long_user = "以下是市场快照：\n" + ("数据行\n" * 200) + "\n请输出情绪面分析。"
    secs2, resp2, err2 = _post(ir.HERMES_URL, key,
                               {"model": getattr(ir, "HERMES_MODEL", ""),
                                "messages": [{"role": "system", "content":
                                              "你是资深美股情绪分析师。"},
                                             {"role": "user", "content": long_user}],
                                "max_tokens": 500}, timeout=180)
    print("  耗时 %.1fs ⇒ %s" % (secs2, "✅" if resp2 else "❌ " + err2))

    print("\n### 5. 判定")
    if secs2 > 120:
        print("  ❌ 真实请求 %.0fs > 120s ⇒ **超时是真的**，不是偶发" % secs2)
        print("     ⇒ 修法：降 `timeout` 到 60s（快速失败）+ 加 `retries=0`")
        print("     或查 Hermes 后端（它可能把请求转给更慢的模型）")
    elif secs2 > 30:
        print("  ⚠️ %.0fs 偏慢但未超时 ⇒ 偶发超时可能是**排队**" % secs2)
    else:
        print("  ✅ %.1fs 正常 ⇒ 之前的超时是**偶发**（服务重启/排队）" % secs2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
