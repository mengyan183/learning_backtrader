# -*- coding: utf-8 -*-
"""`invest_research.py` 的**降级契约**（2026-10-29）。

【背景】2026-10-27/28 连续两天收不到「多智能体投研简报」✗。
根因之一：`main()` 里

    if not (sentiment and attribution and judge):
        return                       # 整条简报扣下不发 ✗

—— 任一 AI 阶段缺失就**整条不发** ✗，而模块 docstring 写的是「任一阶段失败自动降级」，
`build_brief_sections()` 也早就给缺失阶段写好了「（跳过：X 不可用）」占位 ✓。
守卫把已有的降级能力废掉了 ✗，而且只 print 一行到日志 ⇒ 用户完全无感 ✗。
"""
import importlib.util
import io
import os
import sys
import types

import pytest

from fg_system import config

_SPEC = os.path.join(config.ROOT, "scripts", "invest_research.py")


def _src():
    """读 `scripts/invest_research.py` 源码 ✓（断言文案/分支用）。"""
    return io.open(os.path.join(config.ROOT, "scripts", "invest_research.py"),
                   encoding="utf-8").read()


def _load():
    spec = importlib.util.spec_from_file_location("invest_research", _SPEC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_date_label_shows_both_dates_when_out_of_sync():
    """**守卫**：指数日与持仓日不一致时**两个都写** ✓（2026-10-29 裁定方案 ②）。

    原来只写 `snap["date"]`（持仓快照日）✗ —— 持仓同步失败那天，标题显示 10-26
    而正文指数是 10-27 的 ✗，`verify_brief` 报「数据不同步」✗。
    """
    m = _load()
    assert m._date_label({"date": "2026-10-26",
                          "index_date": "2026-10-27"}) == \
        "2026-10-27（指数）/ 10-26（持仓）"
    # 一致时只写一个 ✓（别啰嗦）
    assert m._date_label({"date": "2026-10-27",
                          "index_date": "2026-10-27"}) == "2026-10-27"
    # 缺 index_date（老快照/异常）⇒ 退回持仓日 ✓ 不能崩 ✗
    assert m._date_label({"date": "2026-10-26"}) == "2026-10-26"


def test_title_first_date_is_index_date():
    """标题后**第一个**日期必须是指数日 ✓ —— `verify_brief` 就取它做比对 ✓。

    取错的话会拿持仓日去比 features 尾行 ⇒ 又报「数据不同步」✗。
    """
    import re

    m = _load()
    label = m._date_label({"date": "2026-10-26", "index_date": "2026-10-27"})
    got = re.search(r"多智能体投研简报\s*(20\d{2}-\d{2}-\d{2})",
                    "# 多智能体投研简报 " + label).group(1)
    assert got == "2026-10-27", "verify_brief 会取到持仓日 ⇒ 又报数据不同步 ✗"


def test_stages_run_concurrently(monkeypatch):
    """三个**互不依赖**的阶段必须并发 ✓。

    2026-10-29 实测：串行跑一次简报 **478 秒** ✗ —— 新闻 / Hermes / NIM 是三个
    2~3 分钟的 LLM 调用，排队等 ✗。并发后只等最慢那个 ✓。

    ⚠️ `stage_judge` **不在**并发之列 ✗ —— 它的入参就是 sentiment 与 attribution
    的产出，必须等它们回来 ✓。
    """
    import threading
    import time

    m = _load()
    _no_preflight(m, monkeypatch)
    peak = {"now": 0, "max": 0}
    lock = threading.Lock()

    def slow(tag):
        with lock:
            peak["now"] += 1
            peak["max"] = max(peak["max"], peak["now"])
        time.sleep(0.25)
        with lock:
            peak["now"] -= 1
        return tag

    monkeypatch.setattr(m, "fetch_news", lambda snap: slow("news"))
    monkeypatch.setattr(m, "_read_hermes_key", lambda: "k")
    monkeypatch.setattr(m, "_read_nim_key", lambda: "k")
    monkeypatch.setattr(m, "stage_sentiment", lambda k, snap: slow("sent"))
    monkeypatch.setattr(m, "stage_attribution",
                        lambda k, snap, kb=None: slow("attr"))

    news, sent, attr = m._run_stages({"date": "2026-10-29"})

    assert (news, sent, attr) == ("news", "sent", "attr")
    # 只看**并发峰值**，不看墙钟 ✗ —— 墙钟断言（took<0.6）在负载高的机器上会假红，
    # 而「峰值==3」已经能确定性证明三个线程同时在跑 ✓
    assert peak["max"] == 3, "三个阶段没有真正并发（峰值 %d）✗" % peak["max"]


def _no_preflight(m, monkeypatch):
    """关掉端口预检 ✓ —— 测试机没有 Hermes/代理，否则阶段会被秒跳过 ✗。"""
    monkeypatch.setattr(m, "HERMES_ADDR", None)
    monkeypatch.setattr(m, "PROXY_ADDR", None)


def test_preflight_skips_dead_stage(monkeypatch):
    """服务端口不通 ⇒ **秒跳过**，不白等阶段超时 ✓（2026-10-29 实测教训）。

    代理恢复后 net_probe 全绿，但简报两个阶段仍 240s 超时 ✗
    ⇒ 「网络通」≠「服务在」✗ ⇒ 必须探端口。
    """
    import time as _t

    m = _load()
    monkeypatch.setattr(m, "HERMES_ADDR", ("127.0.0.1", 1))   # 必然连不上
    monkeypatch.setattr(m, "PROXY_ADDR", None)
    called = []
    monkeypatch.setattr(m, "fetch_news", lambda snap: "n")
    monkeypatch.setattr(m, "_read_hermes_key", lambda: "k")
    monkeypatch.setattr(m, "_read_nim_key", lambda: "k")
    monkeypatch.setattr(m, "stage_sentiment",
                        lambda k, snap: called.append(1) or "s")
    monkeypatch.setattr(m, "stage_attribution", lambda k, snap, kb=None: "a")

    t0 = _t.time()
    news, sent, attr = m._run_stages({"date": "2026-10-29"})
    took = _t.time() - t0

    assert not called, "端口不通却还去调 Hermes ✗"
    assert sent is None, "跳过的阶段应返回 None ✗"
    assert news == "n" and attr == "a", "正常阶段被连累了 ✗"
    assert took < 3, "预检没起作用（%.1fs）✗" % took


def test_llm_endpoints_are_env_configurable(monkeypatch):
    """LLM 地址 / 模型 / key 必须能从环境变量覆盖 ✓。

    2026-10-30：Mac 上三个 agent 已统一走 DeepSeek，而脚本里还硬编码 NIM ✗
    ⇒ 换供应商要改代码 ✗ ⇒ 改成读配置，且**不设 env 时行为不变** ✓。
    """
    monkeypatch.setenv("FG_LLM_URL", "https://api.deepseek.com/v1/chat/completions")
    monkeypatch.setenv("FG_LLM_MODEL", "deepseek/deepseek-flash")
    monkeypatch.setenv("FG_LLM_KEY", "sk-unit-test")

    m = _load()

    assert m.NIM_URL == "https://api.deepseek.com/v1/chat/completions"
    assert m.NIM_MODEL == "deepseek/deepseek-flash"
    assert m._read_nim_key() == "sk-unit-test", "FG_LLM_KEY 没被优先采用 ✗"
    assert m._read_hermes_key() == "sk-unit-test"


def test_llm_defaults_unchanged_without_env(monkeypatch):
    """不设环境变量时**行为完全不变** ✓ —— 不能静默改掉生产链路 ✗。"""
    for k in ("FG_LLM_URL", "FG_LLM_MODEL", "FG_LLM_KEY",
              "FG_HERMES_URL", "FG_HERMES_MODEL"):
        monkeypatch.delenv(k, raising=False)

    m = _load()

    # 2026-11-09 用户裁定：主通道**切回 DeepSeek 云端** ✓
    # （NVIDIA NIM → 试云端但缺 key 401 → 临时回 Hermes → 补上 .env key 后 200）
    assert "api.deepseek.com" in m.NIM_URL
    assert m.NIM_MODEL == "deepseek-flash"
    assert "127.0.0.1:8642" in m.HERMES_URL


def test_kb_threshold_is_045():
    """知识库相关度阈值 = **0.45** ✓（2026-11-23 用户裁定：以 0.45 为准）。

    演进：0.7（2026-10-29 前）→ 0.6（10-29 裁定）→ **0.45**（11-23 确认）。
    0.6 时实测当天命中**仍被全过滤** ⇒ 简报连续多期「本次无相关度 ≥ 0.6」✗
    ⇒ 降到 0.45，与 `kb_evidence` 第一道 `score<0.45` 门槛对齐 ✓
    ⚠️ 实体词过滤仍在（泛泛的交易心理进不来）✓
    """
    m = _load()
    assert m.KB_MIN_SCORE == 0.45

    def _hit(score):
        return {"channel": "C%d" % int(score * 100), "title": "t", "date": "NA",
                "score": score, "snippet": "x" * 60}

    txt = m._kb_brief_text([_hit(0.40), _hit(0.50)])
    assert "C50" in txt, "0.50 应该保留 ✓"
    assert "C40" not in txt, "0.40 应该被过滤 ✗"


def test_snapshot_lines_format_numbers():
    """简报里的数字必须**可读** ✓（2026-10-29 用户实测）。

    - 目标仓位原来直接打 float ⇒ 出现 `0.4708333333333333` ✗
    - 浮盈亏同一列里 1 位 / 2 位小数混用（`-1276.8` vs `-869.78`）✗
    """
    m = _load()
    snap = {
        "fg": {"fg_index": 36.4, "zone": "1.0",
               "target_position": 0.4708333333333333,
               "drawdown": 0.0633, "circuit_breaker": False},
        "shoutu": {}, "shoutu_date": "2026-10-29",
        "positions": [{"symbol": "YINN", "name": "x", "cost": 26.82,
                       "last_close": 21.28, "pnl": -1276.8, "pnl_pct": -27.34}],
        "accounts": {"stock": 11017.4},
    }
    txt = m.build_snapshot_lines(snap)

    assert "目标仓位 47.1%" in txt, txt
    assert "0.4708333333333333" not in txt, "目标仓位又打全精度了 ✗"
    assert "-1276.80 (-27.34%)" in txt, "浮盈亏没统一 2 位小数 ✗"


def test_reduce_suffix_is_stated_once():
    """「仅价格风控 / 只降敞口不追方向」只在**段首**说一次 ✓。

    2026-10-29 实测：6 条减仓各带一遍同样的后缀 ✗。
    """
    m = _load()
    # ⚠️ 2026-11-09：改用**非存量仓**标的 —— YINN/GDXU 已进过渡期名单
    #    （第 4.6 条）⇒ 不再产生「减仓至上限」，本条守卫就测不到后缀 ✗
    snap = {"positions": [
        {"symbol": "SOXL", "mv": 3341, "risk_limit": 1255, "risk_over": True,
         "sys_fg": 25.9, "sys_fg_note": "个股级"},
        {"symbol": "TQQQ", "mv": 3393, "risk_limit": 487, "risk_over": True,
         "sys_fg": 32.8, "sys_fg_note": "个股级"},
    ], "shoutu": {}}

    txt = m.action_brief_text(snap)

    assert txt is not None
    assert txt.count("只降敞口") == 1, "后缀又被逐条重复了 ✗"


def test_hung_stage_degrades_instead_of_blocking(monkeypatch):
    """单阶段卡住必须**降级跳过** ✓ —— 不许拖死整条简报 ✗。

    2026-10-29 用户裁定：并发版仍破 600 秒 ⇒ 说明有阶段会长时间挂住 ✗
    ⇒ 每个阶段加 `STAGE_TIMEOUT`，超了就 None（简报照发 + 写「跳过：超时」）✓。
    """
    import time as _t

    m = _load()
    _no_preflight(m, monkeypatch)
    monkeypatch.setattr(m, "STAGE_TIMEOUT", 0.4)
    monkeypatch.setattr(m, "fetch_news", lambda snap: "news")
    monkeypatch.setattr(m, "_read_hermes_key", lambda: "k")
    monkeypatch.setattr(m, "_read_nim_key", lambda: "k")
    monkeypatch.setattr(m, "stage_sentiment", lambda k, snap: _t.sleep(30))
    monkeypatch.setattr(m, "stage_attribution", lambda k, snap, kb=None: "attr")

    t0 = _t.time()
    news, sent, attr = m._run_stages({"date": "2026-10-29"})
    took = _t.time() - t0

    assert took < 5, "卡住的阶段把整条简报拖住了（%.1fs）✗" % took
    assert sent is None, "卡住的阶段应降级为 None ✗"
    assert news == "news" and attr == "attr", "正常阶段被连累了 ✗"


def test_stage_progress_is_logged(tmp_path, monkeypatch):
    """阶段级进度必须**落盘** ✓。

    2026-10-29 实测：队列动作 600 秒超时，`subprocess` 杀掉进程 ⇒ stdout 全丢 ✗
    ⇒ 只知道「超时」，不知道卡在新闻还是某个 LLM 阶段 ✗。
    """
    m = _load()
    _no_preflight(m, monkeypatch)
    monkeypatch.setattr(m, "REPO", str(tmp_path))
    monkeypatch.setattr(m, "fetch_news", lambda snap: "n")
    monkeypatch.setattr(m, "_read_hermes_key", lambda: "k")
    monkeypatch.setattr(m, "_read_nim_key", lambda: "k")
    monkeypatch.setattr(m, "stage_sentiment", lambda k, snap: "s")
    monkeypatch.setattr(m, "stage_attribution", lambda k, snap, kb=None: "a")

    m._run_stages({"date": "2026-10-29"})

    txt = (tmp_path / "Data" / "health" / "invest_stages.log").read_text(
        encoding="utf-8")
    assert txt.count("start") == 3, "三个阶段都该有 start 记录 ✗"
    assert "done  新闻抓取" in txt
    assert "done  Hermes 阶段" in txt


def test_one_stage_failure_does_not_kill_others(monkeypatch):
    """一个阶段挂了只影响它自己 ✓ —— 与串行版的降级语义一致 ✓。"""
    m = _load()
    _no_preflight(m, monkeypatch)

    def boom(*a, **k):
        raise RuntimeError("hermes down")

    monkeypatch.setattr(m, "fetch_news", lambda snap: "news")
    monkeypatch.setattr(m, "_read_hermes_key", lambda: "k")
    monkeypatch.setattr(m, "_read_nim_key", lambda: "k")
    monkeypatch.setattr(m, "stage_sentiment", boom)
    monkeypatch.setattr(m, "stage_attribution", lambda *a, **k: "attr")

    news, sent, attr = m._run_stages({"date": "2026-10-29"})
    assert news == "news" and attr == "attr", "一个阶段挂了连累了别的 ✗"
    assert sent is None, "挂掉的阶段应为 None（下游写「跳过：X 不可用」）✗"


def test_brief_is_pushed_even_when_a_stage_fails(monkeypatch, tmp_path):
    """**守卫**：任一 AI 阶段缺失也必须推送 ✓（用户要的是「每天收到」✗）。"""
    m = _load()
    (tmp_path / "Data").mkdir()
    sent = []

    # 三个内部依赖都是 `main()` 里现 import 的 ⇒ 塞假模块，别碰真实文件
    for name, attrs in (("verify_brief", {"verify_and_report": lambda b, s: False}),
                        ("decision_log", {"append": lambda s, j: None}),
                        ("archive_briefs", {"archive": lambda keep_days=7: None})):
        fake = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(fake, k, v)
        monkeypatch.setitem(sys.modules, name, fake)

    monkeypatch.setattr(m, "REPO", tmp_path)
    monkeypatch.setattr(m, "build_snapshot", lambda: {"date": "2026-10-29"})
    monkeypatch.setattr(m, "fetch_news", lambda snap: None)
    monkeypatch.setattr(m, "stage_sentiment", lambda *a: None)      # ← 情绪阶段挂掉
    monkeypatch.setattr(m, "stage_attribution", lambda *a: "归因")
    monkeypatch.setattr(m, "stage_judge", lambda *a: "裁判")
    monkeypatch.setattr(m, "build_brief", lambda *a: "# 简报\n")
    monkeypatch.setattr(m, "build_brief_sections", lambda *a: [("t", "b")])
    monkeypatch.setattr(m, "push_feishu_rich",
                        lambda t, s: sent.append(t) or (True, "ok"))
    monkeypatch.setattr(sys, "argv", ["invest_research.py"])

    m.main()

    assert sent, "某阶段缺失时又把整条简报扣下了 ✗（用户会再次静默收不到）"
    assert "2026-10-29" in sent[0], "推送标题里必须带简报日期 ✗"


def test_prev_factor_value_falls_back_to_last_valid():
    """vix/term 缺失时回退到**最近一个非空值**并给出 T-n ✓。

    2026-10-31 实测：VIX 缺失是**数据源时滞**（CBOE 的 T 日数据在每日链
    05:30 跑时还没发布 ✗，10:22 补抓就有 ✓）
    ⇒ 简报显示 `T-1` 的值并标注，比「数据缺失」有用且不编造 ✓。
    """
    import pandas as pd

    m = _load()
    df = pd.DataFrame({
        "date": ["2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30"],
        "vix": [40.0, 42.0, 41.0, None],
        "term": [None, None, None, None],
    })

    assert m._prev_factor_value(df, "vix") == (41.0, 1)
    assert m._prev_factor_value(df, "term") == (None, 0), \
        "全空时不能瞎给值 ✗"
    assert m._prev_factor_value(df, "不存在") == (None, 0)


def test_every_symbol_term_has_entity_filter():
    """每个标的检索词都必须配**实体词** ✓。

    2026-10-31 实测：0.602 的 RaynerTeo《Trading Results》讲比特币减半，
    分数过了 0.6 但与当天持仓无关 ✗ —— 语义相似 ≠ 讲的是同一个东西 ✗
    ⇒ 靠 `KB_QUERY_ENTITIES` 要求片段提到核心实体 ✓。
    漏配的检索词会**静默不过滤** ✗ ⇒ 这里锁住覆盖完整 ✓。
    """
    m = _load()
    missing = [t for t in m.KB_SYMBOL_TERMS.values()
               if t not in m.KB_QUERY_ENTITIES]
    assert not missing, "这些检索词没配实体词 ✗：%s" % missing
    for term, ents in m.KB_QUERY_ENTITIES.items():
        assert ents, "%r 的实体词列表为空 ✗" % term


def test_btc_term_is_thesis_specific():
    """BTC 的检索词不能是「halving」这种话题词 ✗。

    「比特币减半」是科普话题，会命中一堆讲原理的视频 ✗；
    仓位逻辑是「借 USDT 买入」⇒ 该看 ETF 资金流 / 机构需求 ✓。
    """
    m = _load()
    t = m.KB_SYMBOL_TERMS["BTC"]
    assert "halving" not in t, "又退回话题词了 ✗"
    assert "etf" in t or "institutional" in t


def test_llm_tag_follows_runtime_config():
    """简报小节标题必须**跟着运行时配置走** ✓ —— 硬编码会过期 ✗。

    2026-10-31 实测：三个通道全部切到 DeepSeek 后，简报标题仍写着
    「Hermes(GLM)」「DeepSeek(NVIDIA NIM)」「OpenClaw云端(NVIDIA NIM)」✗
    ⇒ 读者会以为还在用 GLM / NIM ✗。
    """
    m = _load()

    assert "DeepSeek" in m._llm_tag(
        "https://api.deepseek.com/v1/chat/completions", "deepseek/deepseek-flash")
    assert "deepseek-flash" in m._llm_tag(
        "https://api.deepseek.com/v1/chat/completions", "deepseek/deepseek-flash")
    assert "NVIDIA" in m._llm_tag(
        "https://integrate.api.nvidia.com/v1/chat/completions",
        "deepseek-ai/deepseek-v4.1-flash")
    assert "本地" in m._llm_tag("http://127.0.0.1:8642/v1/chat/completions",
                                "hermes-agent")
    assert m._llm_tag("", "") == "未知模型"


def test_no_hardcoded_vendor_labels_left():
    """源码里不能再有硬编码的供应商标题 ✗（会随切换过期 ✗）。"""
    import io
    import os

    from fg_system import config
    p = os.path.join(config.ROOT, "scripts", "invest_research.py")
    src = io.open(p, encoding="utf-8").read()
    # 只查**会被渲染出去**的完整标签 ✗ —— 别误伤解释性注释 ✓
    for bad in ('("📰 情绪面 · Hermes(GLM)"',
                '("🔍 深度归因 · DeepSeek(NVIDIA NIM)"',
                '"## 情绪面分析（Hermes / GLM）"',
                '"## 深度归因（Harness 后端'):
        assert bad not in src, "硬编码标题又回来了 ✗：%r" % bad


def test_llm_key_follows_url_not_vendor(monkeypatch):
    """归因/裁判的 key 按 **URL** 选，不是按供应商 ✗（2026-10-31）。

    实测教训：plist 把 URL 指到 `api.deepseek.com` 后，
    情绪面（本地 Hermes）**从成功变失败** ✗、归因/裁判 401 ✗
    ⇒ 本地 Hermes 内部已配好 DeepSeek，脚本不该自己拿 key 直连 ✗
    ⇒ URL 是本机时用 Hermes 的 key ✓。
    """
    m = _load()
    monkeypatch.delenv("FG_LLM_KEY", raising=False)
    monkeypatch.setattr(m, "_read_hermes_key", lambda: "hermes-key")
    monkeypatch.setattr(m, "_read_nim_key", lambda: "nim-key")

    monkeypatch.setattr(m, "NIM_URL", "http://127.0.0.1:8642/v1/chat/completions")
    assert m._read_llm_key() == "hermes-key", "本地 URL 应该用 Hermes 的 key ✗"

    monkeypatch.setattr(m, "NIM_URL",
                        "https://integrate.api.nvidia.com/v1/chat/completions")
    assert m._read_llm_key() == "nim-key", "远端 URL 应该用 NIM 的 key ✗"

    monkeypatch.setenv("FG_LLM_KEY", "explicit-key")
    assert m._read_llm_key() == "explicit-key", "显式环境变量优先级最高 ✗"


def test_judge_error_message_is_not_hardcoded():
    """裁判失败文案不能写死「NIM」✗（通道可能已换 ✗）。"""
    import io
    import os

    from fg_system import config
    src = io.open(os.path.join(config.ROOT, "scripts", "invest_research.py"),
                  encoding="utf-8").read()
    assert "裁判调用失败（NIM）" not in src
    assert "（跳过：NIM 不可用）" not in src


def test_reduce_order_is_written(monkeypatch):
    """「减仓操作」必须给出**减仓顺序** ✓（2026-10-31 用户裁定）。

    ⚠️ 2026-11-10：本测试的标的（YINN/GDXU/…）已全部进**存量仓名单**
    ⇒ 过渡期内不产生减仓 ⇒ 「减仓顺序」按设计**不再输出** ✗
    ⇒ 这里显式模拟「过渡期外」，保住原判据 ✓
    """
    m = _load()
    monkeypatch.setattr(m, "_is_legacy", lambda s, t=None: False)
    snap = {
        "accounts": {"stock": 9584.6},
        "positions": [
            {"symbol": "YINN", "mv": 3531, "pnl_pct": -16.14,
             "risk_limit": 1065, "risk_over": True},
            {"symbol": "GDXU", "mv": 2692, "pnl_pct": -42.35,
             "risk_limit": 315, "risk_over": True},
            {"symbol": "CRCG", "mv": 1570, "pnl_pct": -53.67,
             "risk_limit": 331, "risk_over": True},
            {"symbol": "CONL", "mv": 1939, "pnl_pct": -40.78,
             "risk_limit": 350, "risk_over": True},
            {"symbol": "AXTX", "mv": 733, "pnl_pct": -82.75,
             "risk_limit": 209, "risk_over": True},
            {"symbol": "BTC-USDT", "mv": 2319, "pnl_pct": 23.78,
             "risk_limit": 1597, "risk_over": True},
        ],
        "shoutu": {"YINN": -81, "GDXU": -100, "CRCG": -96,
                   "CONL": -89, "AXTX": -90},
    }

    txt = m.action_brief_text(snap)

    assert "减仓顺序" in txt, "没写减仓顺序 ✗"
    # AXTX（83%×2x=166）必须排第一；YINN（16%×3x=48）排最后
    order_line = [ln for ln in txt.splitlines() if "减仓顺序" in ln][0]
    assert order_line.index("AXTX") < order_line.index("YINN"), \
        "AXTX 应该排在 YINN 前面 ✗（实际顺序反了）"
    assert "BTC" not in order_line, "盈利仓不该进减仓顺序 ✗"


def test_snapshot_gives_explicit_position_ratio():
    """快照必须**显式给出仓位口径** ✓ —— 否则 AI 自己挑分母 ✗。

    2026-10-31 实测：同一份持仓，两份简报一个算「名义仓位 103.7%」
    （分母=股票净值）、一个算「84.9%」（分母=总净值）✗ 数字对不上 ✗
    """
    m = _load()
    snap = {
        "positions": [
            {"symbol": "YINN", "account": "stock", "mv": 3531.0,
             "name": "x", "qty": 1, "cost": 26.82, "last_close": 22.49,
             "pnl": -679.81, "pnl_pct": -16.14},
        ],
        "accounts": {"stock": 9584.6, "crypto": 2742.3},
    }

    txt = m.snapshot_text(snap)

    assert "仓位口径" in txt, "没给仓位口径 ✗"
    # 名义仓位 = 3531 / (9584.6+2742.3) = 28.6%
    assert "28.6%" in txt, txt
    # 股票端 = 3531 / 9584.6 = 36.8%
    assert "36.8%" in txt, txt


def test_snapshot_shows_cash_detail():
    """快照要给出**现金明细** ✓ —— 解释「净值比币值多出来的钱」✗。

    2026-10-31：加密净值 2,742 vs BTC 市值 2,318，差 425 一直没人能解释 ✗
    `accounts.csv` 本来就有 `securities_mv` / `cash` 两列 ✓。
    """
    m = _load()
    snap = {
        "positions": [],
        "accounts": {"stock": 9584.6, "crypto": 2742.3},
        "accounts_detail": {
            "crypto": {"net_value": 2742.3, "securities_mv": 2318.0,
                       "cash": 424.3, "date": "2026-10-30"},
        },
    }

    txt = m.snapshot_text(snap)

    assert "账户明细" in txt
    assert "现金424" in txt, txt
    assert "证券2318" in txt, txt


def test_attribution_prompt_forbids_linear_scaling():
    """归因 prompt 必须**禁止线性折算** ✓（2026-10-31 用户裁定）。

    杠杆 ETF 是逐日复利：ETF累计 = ∏(1+L×r_i) ≠ 1 + L×Σr_i
    震荡市有 volatility decay ⇒ 「ETF跌幅÷杠杆」会**系统性低估**标的跌幅 ✗
    （实测：AXTX -82.75% 被折算成「标的仅跌41.4%」✗）
    """
    import io
    import os

    from fg_system import config
    src = io.open(os.path.join(config.ROOT, "scripts", "invest_research.py"),
                  encoding="utf-8").read()
    assert "禁止用「ETF 跌幅 ÷ 杠杆倍数」反推标的跌幅" in src
    assert "系统性低估" in src


def test_brief_body_shows_account_detail():
    """简报**正文**要给出「证券 / 现金」拆分 ✓（2026-10-31 用户裁定）。

    原来只在 `snapshot_text`（喂 LLM 的）里给，正文看不到 ✗
    ⇒「加密净值 2,742 vs BTC 市值 2,318，差 425」一直没解释 ✗
    """
    m = _load()
    snap = {
        "date": "2026-10-30", "positions": [], "accounts": {
            "stock": 9584.6, "crypto": 2742.3},
        "accounts_detail": {
            "stock": {"net_value": 9584.6, "securities_mv": 10465.0,
                      "cash": -880.4, "date": "2026-10-30"},
            # 🔴 2026-12-11：**fixture 必须带 `note`** ✗
            #   `sync_positions` 会写 `note`（「含借币负债」/「无负债」）✓
            #   而显示层**照抄 note**（判据在数据源，不在显示层 ✓）
            #   ⇒ 这个 fixture 原来**没有 `note`** ⇒ 显示「负债状态见 note」✗
            #     ⇒ 断言「含借币负债」失败 ✗
            #   ⚠️ 不是代码 bug —— 是 fixture 与真实数据结构不一致 ✗
            "crypto": {"net_value": 2742.3, "securities_mv": 2318.0,
                       "cash": 424.3, "date": "2026-10-30",
                       "note": "OKX 动态同步；含借币负债，净值≈USDT 余额；"
                               "日期口径=美东交易日"},
        },
    }

    txt = m.build_snapshot_lines(snap)

    assert "账户明细" in txt, txt
    # 🔴 2026-11-02 用户裁定：crypto **不显示「证券/现金」** ✗ ——
    # 「证券市值」对加密账户是概念错配 ✗（只有币和负债 ✗）
    # 且 OKX 的 details[] 给净头寸，BTC 借 USDT 买的被负债抵消 ✗
    # ⇒ 改成一句「含借币负债」✓
    assert "含借币负债" in txt, "crypto 没标「含借币负债」✗：%s" % txt
    assert "现金-880" in txt, "股票融资没露出来 ✗"


def test_brief_body_shows_effective_exposure():
    """正文要给**有效名义敞口** ✓ —— 名义仓位会被杠杆掩盖 ✗。"""
    m = _load()
    snap = {
        "date": "2026-10-30", "positions": [],
        "accounts": {"stock": 9584.6},
        "eff_exposure": "29473（净值 12327 的 **2.39 倍**）",
    }
    txt = m.build_snapshot_lines(snap)
    assert "有效敞口" in txt and "2.39" in txt, txt


def test_prompt_forbids_inferring_reductions():
    """prompt 必须禁止「推断是否减过仓」✗（2026-10-31 实测的因果倒置）。

    模型说「YINN 占 33.7% 却只贡献 7.3% 亏损 ⇒ 是减仓后的残余仓位」✗
    真相：权重从成本口径 21.3% 涨到市值口径 33.7%，因为它**跌得最少** ✓
    """
    import io
    import os

    from fg_system import config
    src = io.open(os.path.join(config.ROOT, "scripts", "invest_research.py"),
                  encoding="utf-8").read()
    assert "禁止推断" in src and "残余仓位" in src
    assert "没有买卖流水" in src
    # 必须要求用有效敞口，不是只报名义仓位
    assert "有效名义敞口" in src


def test_snapshot_text_carries_no_trade_disclaimer():
    """喂 LLM 的快照里要写明「无买卖流水」✗ —— 否则模型会硬猜。"""
    m = _load()
    snap = {"positions": [], "accounts": {"stock": 1000.0}}
    txt = m.snapshot_text(snap)
    assert "禁止推断" in txt, txt


def test_ene_ratio_is_10():
    """ENE 减仓比例必须是 **1.0** ✓（2026-11-02 用户裁定）。

    🔴 两轮证据，别只看第一轮 ✗：
      ① `sweep_ene_ratio.py`（**平均 Calmar**）：0.8 是第一个转正点 ⇒ 曾定 0.8 ✗
      ② `factor_reduce_probe.py`（**逐标的 Calmar**）：
         | 标的 | B0 | r=0.7 | r=1.0 |
         | SPY  | 0.40 | 0.34 | 0.30 |
         | YINN | -0.25 | -0.13 | **-0.11** |
         | GDXU | -0.15 | +0.04 | **+0.05** |
         | CONL | -0.41 | +0.04 | **+0.18** |
         | QQQ  | 0.57 | 0.61 | **0.65** |
         ⇒ **r=1.0 在 4/5 标的上最优且单调递增** ✓ ⇒ 改 1.0 ✓
      ③ 代价（已接受 ✗）：SPY -6.3pp、QQQ -8.2pp 少赚；
         换来 YINN +14.9pp、GDXU +17.7pp、CONL **+54.2pp** ✓
         ⇒ 目标是「**优先降回撤**」而非「最大化收益」✓
    """
    m = _load()
    assert m.ENE_RATIO == 1.0
    assert m.ENE_HIGH == 0.8 and m.ENE_LOW == 0.2


def test_ene_reduce_line_skips_non_leveraged(monkeypatch):
    """非杠杆标的（SPY/BTC）**不得**进 ENE 减仓建议 ✗。

    实测（2026-10-31）：SPY 减仓是负收益（年化 13.76% → 7.46% ✗）
    ⇒ 无杠杆标的参与只会误导 ✓。
    """
    m = _load()
    snap = {"positions": [{"symbol": "SPY"}, {"symbol": "BTC-USDT"}]}
    assert m._ene_reduce_line(snap) is None, "非杠杆标的被误纳入了 ✗"


def test_ene_line_only_shows_overbought():
    """ENE 段**只显示超买** ✓，超卖一律不显示 ✗（2026-11-02 用户裁定）。

    原因：超卖时的「可持有」与 1% 风控「减仓至上限」**直接相反** ✗
    且无增量信息 ⇒ 整段会变成「劝你别减」✗ 最危险 ✗
    """
    m = _load()
    assert m.ENE_HIGH == 0.8
    assert "超卖 ⇒ 均值回归视角可持有" not in _src(), \
        "「超卖可持有」分支又回来了 ✗（会与 1% 风控打架）"


def test_ene_line_has_no_position_percent():
    """ENE 段**不给具体仓位百分比** ✓（2026-11-02 用户裁定）。

    原来给「建议减至 32% 仓位」，与 1% 规则的「减至上限 338」是两个不同的
    数 ✗ 放一起让人不知道听谁 ✗ ⇒ 改成只给方向 ✓
    """
    src = _src()
    assert "建议减至" not in src, "又给出具体仓位百分比了 ✗"
    assert "支持减仓" in src, "缺少「支持减仓」的方向提示 ✗"


def test_ene_line_summarizes_when_all_overbought():
    """3 个及以上超买 ⇒ **压成一行汇总** ✓（2026-11-02 用户裁定）。

    否则 5 个标的全超买会变成 5 行同义重复 ✗
    """
    assert "全部超买" in _src(), "缺少全超买汇总分支 ✗"


def test_ene_line_is_after_per_symbol_rows():
    """ENE 段必须在**逐标的行之后** ✓（2026-11-02 实测的显示顺序问题）。

    原实现把 `ene_line` 拼进 `head`，而返回是 `head + "\n" + out`
    ⇒ ENE 段跑到逐标的行**前面** ✗ —— 读起来像「ENE 结论 → 逐标的」✗
    正确顺序：说明 → 逐标的 → 减仓顺序 → **ENE 触发** ✓
    """
    m = _load()
    snap = {
        "accounts": {"stock": 9584.6},
        "positions": [{"symbol": "CONL", "mv": 1939, "pnl_pct": -40.78,
                       "risk_limit": 350, "risk_over": True}],
        "shoutu": {"CONL": -89},
    }
    txt = m.action_brief_text(snap) or ""
    if "ENE 减仓触发" not in txt:
        pytest.skip("当前数据下 CONL 未触发 ENE（pos 在中间区）")

    i_ene = txt.index("ENE 减仓触发")
    i_row = txt.index("· CONL 市值")
    assert i_row < i_ene, "ENE 段跑到了逐标的行前面 ✗"


def test_ene_line_behaviour(monkeypatch):
    """ENE 段三种场景（2026-11-02 用户裁定）✓：

    ① 3+ 超买 ⇒ **压成一行汇总**（否则 5 行同义重复 ✗）
    ② 1~2 超买 ⇒ 逐条
    ③ 0 超买 ⇒ **整段不显示**（超卖一律不提 ✗ 会与 1% 风控打架）
    """
    import pandas as pd

    from fg_system.factors import ene as real_ene

    m = _load()
    pos = {}

    def _fake(_p, sym, **_kw):
        return pd.Series([pos.get(sym, 0.5)] * 5,
                         index=pd.date_range("2026-01-01", periods=5))

    monkeypatch.setattr(real_ene, "ene_pos", _fake)
    snap = {"positions": [{"symbol": s} for s in
                          ("YINN", "GDXU", "CRCG", "CONL", "AXTX")]}

    # ① 3 个超买 ⇒ 汇总
    pos.update({"YINN": 0.91, "GDXU": 0.88, "CRCG": 0.95,
                "CONL": 0.1, "AXTX": 0.1})
    txt = m._ene_reduce_line(snap) or ""
    assert "全部超买" in txt, txt
    assert txt.count("支持减仓") == 1, "汇总行里出现了多次「支持减仓」✗"

    # ② 1 个超买 ⇒ 逐条
    pos.update({"YINN": 0.85, "GDXU": 0.1, "CRCG": 0.1})
    txt = m._ene_reduce_line(snap) or ""
    assert "全部超买" not in txt and "YINN 通道位置" in txt, txt

    # ③ 0 个超买 ⇒ 不显示
    pos.update({"YINN": 0.1})
    assert m._ene_reduce_line(snap) is None, "没有超买却显示了 ENE 段 ✗"


def test_ene_line_escapes_percent_literal():
    """`1% 规则` 里的 `%` 必须转义 ✓ —— 否则 `%` 格式化直接抛 TypeError ✗。

    2026-11-02 实测：`TypeError: not enough arguments for format string`
    """
    assert "1%% 规则" in _src(), "字面量 `1%` 没转义 ✗"


def test_news_entity_filter_handles_cjk():
    r"""新闻实体过滤必须同时处理**中文别名**和**中文包围** ✓。

    两个实测坑（2026-11-02）：
      ① BTC 用中文检索「比特币」，标题里不写 BTC ⇒ 全被滤掉 ✗
         （`\b` 对中文不生效 ✗ —— 中文字符算 `\w`）
      ② CONL 在「SOXS、CONL和NVDX」里两侧都是中文 ⇒ `\b` 不成立
         ⇒ **正样本被误杀** ✗
    ⇒ ASCII 别名用「两侧不是 ASCII 字母数字」，中文别名不加边界 ✓
    """
    import re

    src = _src()
    assert "比特币" in src, "缺 BTC 中文别名 ✗"
    assert "(?<![A-Za-z0-9])" in src, "ASCII 别名没用「两侧非字母数字」✗"
    assert r"\b(?:%s)\b" not in src, "还在用对中文无效的 `\b` ✗"

    # 行为校验：复刻同一套规则
    def mk(alias):
        asc = [a for a in alias if a.isascii()]
        cjk = [a for a in alias if not a.isascii()]
        parts = [r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(a)
                 for a in asc]
        if cjk:
            parts.append("|".join(re.escape(a) for a in cjk))
        return re.compile("|".join(parts), re.I)

    btc = mk(("BTC", "比特币", "bitcoin"))
    assert btc.search("Michael Saylor 发布比特币 Tracker")
    assert btc.search("BTC price falls")
    assert not btc.search("美股收盘：三大股指低收")

    conl = mk(("CONL",))
    assert not conl.search("猎户座办公 REIT 亏损 ONL"), "ONL 被误匹配 ✗"
    assert conl.search("每周ETF变动者中有SOXS、CONL和NVDX"), "正样本被误杀 ✗"


def test_judge_must_cover_all_losers():
    """裁判 prompt 必须要求**点名全部浮亏持仓** ✓（2026-11-02 实测）。

    问题：裁判说「优先砍 GDXU、CRCG 和 CONL」✗
    而 AXTX 浮亏 -82%、占亏损 40.5%、按「浮亏×杠杆」排第一 ✗
    ⇒ 它因为「AXTX 权重已缩到 6%」就跳过了 ✗

    ⇒ prompt 必须禁止「因权重小跳过」✗
    """
    src = _src()
    assert "必须点名全部浮亏持仓" in src
    assert "禁止" in src and "权重已经很小" in src
    # 必须说明「权重小是深亏的结果」
    assert "权重小恰恰是深亏的结果" in src


def test_validate_judge_rejects_reasoning_text():
    """思维链里恰好含「评级/理由/风险」三词，**不得**被判为合格。

    2026-11-09 22:07 实测：裁判段 `max_tokens=400` 被思维链吃光，
    `content` 为空 ⇒ 回退到 `reasoning_content` ⇒ 简报印出整段推理 ✗
    而旧的 `_validate_judge` 只查「文中出现过三个词」⇒ 判为合格 ✗
    """
    m = _load()
    reasoning = (
        "我需要按约束输出三行。评级要判断。系统贪恐14.2恐惧，目标仓位0.583。\n"
        "应减仓/强烈减仓？考虑恐惧区、仓位远超目标。评级强烈减仓或减仓。\n"
        "理由必须点名全部浮亏持仓，按浮亏深度×杠杆倍数从大到小排列。\n"
        "风险1条。评级：强烈减仓？ 目标仓位0.583 实际86%，杠杆252%。\n")
    assert m._validate_judge(reasoning) is None


def test_validate_judge_accepts_three_clean_lines():
    """标准三行输出必须通过，且归一化成固定格式。"""
    m = _load()
    ok = ("评级: 强烈减仓\n"
          "理由: AXTX 亏 92.5%，杠杆放大。\n"
          "风险: 恐惧转恐慌，同向因子同步回撤。")
    out = m._validate_judge(ok)
    assert out.startswith("评级: 强烈减仓")
    assert "\n理由: " in out and "\n风险: " in out


def test_rss_sources_has_multiple_fallbacks():
    """必须给出**多个**候选源（2026-11-09 用户要求加备用源）。"""
    m = _load()
    urls = m._rss_sources("US stock market today", "^GSPC")
    assert len(urls) >= 3
    assert any("news.google.com" in u for u in urls)
    assert any("bing.com" in u for u in urls)
    assert any("yahoo.com" in u for u in urls)


def test_rss_titles_any_falls_back_to_next_source(monkeypatch):
    """第一个源返回空 ⇒ 自动试下一个 ✓（22:07 简报「新闻源不可用」的修复）。"""
    m = _load()
    calls = []

    def fake(url, limit, timeout=15):
        calls.append(url)
        return ["ok"] if "bing.com" in url else []

    monkeypatch.setattr(m, "_rss_titles", fake)
    got = m._rss_titles_any(m._rss_sources("x", None), 3)
    assert got == ["ok"]
    assert len(calls) >= 2, "没有尝试备用源"


def test_rss_titles_any_all_fail_returns_empty(monkeypatch):
    m = _load()
    monkeypatch.setattr(m, "_rss_titles", lambda *a, **kw: [])
    assert m._rss_titles_any(["a", "b"], 3) == []
