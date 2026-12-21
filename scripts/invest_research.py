#!/usr/bin/env python3
"""多智能体投研流水线原型 (E1)

三段 AI：**情绪面 → 深度归因 → 裁判裁决**，最后推送飞书。

🔴 2026-10-31：**通道全部改读环境变量** ✓ —— 不再硬编码供应商 ✗
   `FG_HERMES_URL` / `FG_HERMES_MODEL`（情绪面）
   `FG_LLM_URL`    / `FG_LLM_MODEL`   （归因 + 裁判，同通道）
   `FG_LLM_KEY`（不设则从 `~/.dsh/.credentials.yaml` 读，优先 `sk-` ✓）
   `FG_LLM_PROXY`（空串 = 直连 ✓）
   ⇒ 简报里的**小节标题也从运行时配置推导**（`_llm_tag`）✓ ——
     硬编码「Hermes(GLM)」「NVIDIA NIM」会过期 ✗（曾长期误导 ✗）。

BTC 持仓现价回退源：OKX REST(走 7890 代理)；FG_STATIC_ONLY=1 时跳过外部行情。

用法:
  .venv/bin/python scripts/invest_research.py          # 全流程 + 推送飞书
  .venv/bin/python scripts/invest_research.py --dry-run  # 只产出简报不推送
说明:
  - 密钥全部从本机配置文件/环境变量读取，源码树不出现任何密钥
  - 任一阶段失败自动降级：情绪面失败 → 跳过该节；归因失败 → 跳过该节；
    裁判失败 → 以归因/风控结论为准 ✓
"""
import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
# 🔴 2026-11-20：**仓库根也要进 `sys.path`** ✗ ——
#    本脚本是 `python scripts/invest_research.py` 跑的 ⇒ `sys.path[0]` 是
#    `scripts/`，**不是**仓库根 ✗ ⇒ 任何 `from fg_system import ...` 都会
#    `ModuleNotFoundError: No module named 'fg_system'` ✗
#    实测症状（每日链日志）：`[warn] 有效敞口计算失败：No module named
#    'fg_system'` ⇒ 简报里的「有效敞口」一直是**回退值**，没人发现 ✗
#    ⚠️ 顺序：先插 REPO 再插 scripts ⇒ scripts 仍在 index 0（同名时优先）✓
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))
DATA = REPO / "Data"

# ── LLM 通道（读配置 ✓；2026-11-09 主通道**切回 DeepSeek 云端** ✓）──────────
# 🔴 演进（三轮实测，别只看最后一条 ✗）：
#   ① 原默认 NVIDIA NIM ✗
#   ② 11-09 改 `api.deepseek.com` ⇒ **全 401** ✗ 因为 `_read_nim_key` 只读
#      `~/.dsh/.credentials.yaml`（里面没有 `sk-` ✗），key 其实在
#      `~/.hermes/.env`（`deepseek_key_hunt` 扫 17 个文件唯一命中 ✓）
#   ③ 补上 `.env` 来源后重测 ⇒ **200** ✓（`deepseek_probe` 11-09 21:53）
#   ⇒ 默认值定在云端；`_read_llm_key()` 按 URL 选 key（非本机 ⇒ `_read_nim_key`）✓
#
# 覆盖方式（不用改代码）：
#   export FG_LLM_URL="..."  FG_LLM_MODEL="..."  FG_LLM_KEY="sk-..."
#   export FG_LLM_PROXY="http://127.0.0.1:7890"   # 留空 = 直连
# 注：`PROXY` 同时被知识库（YouTube）抓取复用 ⇒ 默认仍走 7890。
HERMES_URL = os.environ.get(
    "FG_HERMES_URL", "http://127.0.0.1:8642/v1/chat/completions")
HERMES_MODEL = os.environ.get("FG_HERMES_MODEL", "hermes-agent")
NIM_URL = os.environ.get(
    "FG_LLM_URL", "https://api.deepseek.com/v1/chat/completions")
#: 🔴 模型名**实测**（2026-11-09 `deepseek_probe` 回执）：
#:   `deepseek/deepseek-flash` ⇒ **400**，服务端原文：
#:     "The supported API model names are **deepseek-flash**, **deepseek-v4-pro**,
#:      but you passed deepseek/deepseek-flash"
#:   `deepseek-chat` / `deepseek-reasoner` ⇒ 200（但响应 `model` 都是 `deepseek-flash`）
#: ⇒ 用服务端**明确支持**的 `deepseek-flash` ✓
NIM_MODEL = os.environ.get(
    "FG_LLM_MODEL", "deepseek-flash")

# ── 模块 → agent 通道 ✓（2026-11-09 用户要求：不同模块用不同 agent）──────
# 🔴 背景：Mac 上有 **openclaw / deepseek-harness(dsh) / hermes** 三个 agent ✗
#    而三节 AI 现在**全走同一条** ✗ ⇒ 需要按模块分流 ✓
# ⚠️ openclaw / dsh 的地址**尚未实测** ✗ ⇒ 默认值仍指向现状（hermes）✓
#    拿到实测地址后：只改这里的默认值，或用 `FG_AGENT_*_URL` 覆盖 ✓
#    调用点不用动 ✓
# 结构：模块 -> (url 环境变量, model 环境变量, 默认 url, 默认 model)
AGENT_ROUTES = {
    "sentiment": ("FG_AGENT_SENTIMENT_URL", "FG_AGENT_SENTIMENT_MODEL",
                  HERMES_URL, HERMES_MODEL),
    "attribution": ("FG_AGENT_ATTRIBUTION_URL", "FG_AGENT_ATTRIBUTION_MODEL",
                    NIM_URL, NIM_MODEL),
    "judge": ("FG_AGENT_JUDGE_URL", "FG_AGENT_JUDGE_MODEL",
              NIM_URL, NIM_MODEL),
}


def agent_route(module):
    """取模块对应的 `(url, model)` ✓（未配置则回落到现状）。"""
    url_env, model_env, url0, model0 = AGENT_ROUTES[module]
    return (os.environ.get(url_env) or url0,
            os.environ.get(model_env) or model0)


def _key_for(url):
    """按 **URL** 选 key ✓（本机 ⇒ Hermes 的 key，远端 ⇒ NIM 的 key）。"""
    u = str(url or "")
    if "127.0.0.1" in u or "localhost" in u:
        try:
            return _read_hermes_key()
        except Exception:            # noqa: BLE001 —— 读不到就回落
            pass
    return _read_nim_key()
#: LLM 调用走的本地代理（Mac 上是 Clash 默认端口）✓
#: 🔴 2026-10-29：原来**硬编码** ✗ —— Clash 换端口就得改代码 ✗；
#: 现在可用 `FG_LLM_PROXY` 覆盖（空串 = 不用代理）✓
PROXY = os.environ.get("FG_LLM_PROXY", "http://127.0.0.1:7890")

#: 标的 → 知识库检索词 ✓（2026-10-30：**按标的匹配**，不再用泛化主题 ✗）
#: 只用标的所属**行业/主题**，不写"outlook"这类空词（会被泛泛而谈命中 ✗）
KB_SYMBOL_TERMS = {
    "YINN": "china large cap stocks policy stimulus",
    "GDXU": "gold miners real rates",
    "CRCG": "circle stablecoin regulation",
    "CONL": "coinbase crypto exchange earnings",
    "AXTX": "semiconductor equipment orders",
    "TQQQ": "nasdaq 100 technology earnings",
    "SOXL": "semiconductor cycle",
    "UPRO": "s&p 500 breadth",
    "BTC": "bitcoin etf institutional flows",
}

#: 🔴 2026-12-02：**监控池分簇** ✗
#   实测（`Data/raw/prices.csv`，2016-09~2026-10，2524 个交易日）：
#     日收益相关 **|r|>0.7 连通分量** ⇒ 8 只其实只有 **3~4 个独立因子** ✗
#       · 美股多头簇：TQQQ(0.93 UPRO) / UPRO / SOXL(0.87 TQQQ) /
#                      TNA / FAS ⇒ 相关 **0.55~0.93**
#       · 黄金：GDXU（与所有 0.21~0.35 ⇒ **唯一真独立**）
#       · 中国：YINN（与所有 0.29~0.50 ⇒ 半独立）
#   ⇒ 简报原来把 8 只平铺成一行 ⇒ 读者以为「8 个独立信号都恐慌」✗
#     实际是**同一个美股多头因子**被数了 5 遍 ✗
#   ⚠️ `TMF` **不在 `prices.csv`** ⇒ 无法验证 ⇒ 按类别归「利率」独立 ✓
SHOUTU_CLUSTERS = (
    ("美股多头", ("TQQQ", "UPRO", "SOXL", "TNA", "FAS"),
     "内部相关 0.55~0.93 ⇒ **同一个因子**"),
    ("黄金", ("GDXU",), "与股票相关仅 0.21~0.35"),
    ("中国", ("YINN",), "与美股相关 0.40~0.55"),
    ("利率", ("TMF",), "⚠️ 本地无数据，按类别独立"),
)


def shoutu_grouped(sh):
    """守猪待兔按**簇分组**显示 + **池级按簇等权**合成 ✓

    返回 `(分组文本, (池级值, 8只简单均值))`；空输入返回 `("", None)`。
    ⚠️ 池级用「**先簇内均值、再簇间均值**」⇒ 美股多头簇只算 **1 票** ✓
       （简单平均会让 5 个同向标的占 5/8 权重 ⇒ 信号被放大 5 倍 ✗）
    """
    if not sh:
        return "", None
    lines, means, covered = [], [], set()
    for name, members, note in SHOUTU_CLUSTERS:
        vals = [(m, sh[m]) for m in members if m in sh]
        if not vals:
            continue
        covered |= {m for m, _ in vals}
        mu = sum(v for _, v in vals) / len(vals)
        means.append(mu)
        head = "  【%s】%d 只 · 均值 %+.1f" % (name, len(vals), mu)
        if note:
            head += "（%s）" % note
        lines.append(head)
        lines.append("     " + " / ".join("%s %+.1f" % (m, v) for m, v in vals))
    rest = [(k, v) for k, v in sh.items() if k not in covered]
    if rest:
        mu = sum(v for _, v in rest) / len(rest)
        means.append(mu)
        lines.append("  【其他】%d 只 · 均值 %+.1f" % (len(rest), mu))
        lines.append("     " + " / ".join("%s %+.1f" % (k, v) for k, v in rest))
    pool = sum(means) / len(means) if means else None
    naive = sum(sh.values()) / len(sh)
    return "\n".join(lines), (pool, naive)


#: 知识库佐证的最低相关度 ✓ —— 低于它的命中与当天持仓基本无关，宁缺毋滥 ✗
#: 2026-10-29 用户裁定 **0.7 → 0.6** ✓：0.7 把命中全过滤掉了，整节变成空占位 ✗
#: 知识库佐证最低相关度 ✓ —— 保持 **0.6** ✗（2026-10-29 用户裁定 0.7 太严：
#: 命中全被过滤 ⇒ 整节变空占位 ✗）。
#: 2026-10-31 起改用**实体词过滤**治噪音 ✓（见 `KB_QUERY_ENTITIES`）——
#: 光提阈值会把「相关但分数不高」的也砍掉 ✗，砍不到「分数高但跑题」的 ✗。
#: 🔴 2026-11-12 用户要求「再降」✓ —— 0.7 → 0.6 → **0.45**
#:    演进：0.7 时命中全被过滤（整节空占位）✗
#:          0.6 时**仍然全被过滤**（简报连续多期都是「本次无相关度 ≥ 0.6」）✗
#:    ⇒ 降到 **0.45**，与 `kb_evidence` 里第一道 `score<0.45` 门槛对齐 ✓
#:      即：**只要能过第一道筛、又命中持仓实体词，就展示** ✓
#:    ⚠️ 实体词过滤（`:2377-2381`）仍在，所以不会放进来泛泛的交易心理 ✗
KB_MIN_SCORE = 0.45

#: 检索词 → **片段里必须出现的实体词** ✓（2026-10-31）
#: 动机：0.602 的 RaynerTeo《Trading Results》讲比特币减半，
#: 分数过了 0.6 但与当天持仓无关 ✗ —— 问题是**语义相似 ≠ 讲的是同一个东西** ✗
#: ⇒ 片段必须提到该主题的核心实体，否则丢弃 ✓
KB_QUERY_ENTITIES = {
    "china large cap stocks policy stimulus": ("china", "chinese", "yuan", "beijing"),
    "gold miners real rates": ("gold", "miner", "bullion"),
    "circle stablecoin regulation": ("circle", "stablecoin", "usdc"),
    "coinbase crypto exchange earnings": ("coinbase", "crypto", "exchange"),
    "semiconductor equipment orders": ("semiconductor", "chip", "wafer", "axti"),
    "nasdaq 100 technology earnings": ("nasdaq", "tech", "earnings"),
    "semiconductor cycle": ("semiconductor", "chip", "cycle"),
    "s&p 500 breadth": ("s&p", "breadth", "500"),
    # 🔴 BTC 的检索词原来是 "bitcoin liquidity halving" ✗ ——
    # 「halving」是个**话题词**不是持仓逻辑，会命中一堆讲减半原理的科普 ✗
    # ⇒ 改成与「借 USDT 买入 BTC」这个仓位直接相关的：ETF 资金流 + 机构需求 ✓
    "bitcoin etf institutional flows": ("bitcoin", "etf", "institutional", "btc"),
}

#: 🔴 2026-12-01：**中文 query 表** ✗
#   事故：`KB_SYMBOL_TERMS` 的 query **全是英文** ✗
#     而印象笔记的 134 篇是**中文** ⇒ 跨语言检索天然吃亏 ✗
#     实测：简报佐证段「一条笔记都没有」，全是 `wechat_article`（含英文术语）✗
#   ⇒ 每个 symbol **配一个中文 query**，与英文版**各查一次**再合并 ✓
#   ⚠️ bge-m3 是多语言模型，中英混检**能工作**，但**同语言匹配分数更高** ✓
KB_SYMBOL_TERMS_ZH = {
    "YINN": "中国 大盘股 政策 刺激",
    "GDXU": "黄金 矿业 实际利率",
    "CRCG": "稳定币 监管",
    "CONL": "加密 交易所 财报",
    "AXTX": "半导体 设备 订单",
    "TQQQ": "纳斯达克 科技 财报",
    "SOXL": "半导体 周期",
    "UPRO": "标普 500 市场 广度",
    "BTC": "比特币 ETF 机构 资金",
}

#: 中文 query 的**实体词**（与 `KB_QUERY_ENTITIES` 同结构）✓
#   ⚠️ 中文不需要 `.lower()`（`str.lower()` 对汉字无影响）✓
KB_QUERY_ENTITIES_ZH = {
    "中国 大盘股 政策 刺激": ("中国", "政策", "A股", "人民币", "港股"),
    "黄金 矿业 实际利率": ("黄金", "矿业", "金价", "白银"),
    "稳定币 监管": ("稳定币", "监管", "USDC"),
    "加密 交易所 财报": ("加密", "交易所", "财报", "Coinbase"),
    "半导体 设备 订单": ("半导体", "设备", "订单", "芯片"),
    "纳斯达克 科技 财报": ("纳斯达克", "科技", "财报", "美股"),
    "半导体 周期": ("半导体", "周期", "芯片"),
    "标普 500 市场 广度": ("标普", "广度", "美股"),
    "比特币 ETF 机构 资金": ("比特币", "ETF", "机构", "资金"),
}

#: 阶段日志的写锁 ✓ —— 三个线程并发 append 在 Windows 上会偶发丢行 ✗
_LOG_LOCK = threading.Lock()


def _port_ok(host, port, timeout=1.5):
    """本地端口能不能连 ✓ —— 服务没起就**秒跳过**，别白等 240 秒阶段超时 ✗。

    2026-10-29 实测：代理恢复后 net_probe 全绿（200/641ms），但简报的两个阶段
    仍 240s 超时 ✗ ⇒ 说明「网络通」≠「服务在」✗。
    """
    import socket
    try:
        s = socket.create_connection((host, int(port)), timeout=timeout)
        s.close()
        return True
    except OSError:
        return False


def _url_addr(url):
    """`http://host:port/...` ⇒ `(host, port)` ✓；解析不了返回 None。"""
    if not url:
        return None
    import urllib.parse
    try:
        u = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    if not u.hostname:
        return None
    return (u.hostname, u.port or (443 if u.scheme == "https" else 80))


#: 三个 LLM 阶段各自的「本机入口」✓ —— 预检用
#:   Hermes        → 本地 127.0.0.1:8642（不走代理）✗
#:   deepseek 归因 → NVIDIA NIM，经本地代理（预检代理端口）✓
#:   OpenClaw 裁判 → 同 NIM 通道（同一代理）✓
HERMES_ADDR = _url_addr(HERMES_URL)
PROXY_ADDR = _url_addr(PROXY)
FEISHU_OPEN_ID = "ou_c4f5cd25e5001a853309524e899dd6d2"
OKX_TICKER_URL = "https://www.okx.com/api/v5/market/ticker?instId={sym}"
# 公司电脑只跑静态数据时置 1，禁止任何外部行情 API（富途/OKX）
STATIC_ONLY = os.environ.get("FG_STATIC_ONLY", "0") == "1"


# ---------------------------------------------------------------- 凭据读取
def _read_hermes_key():
    # 2026-10-30：优先环境变量 ✓（统一走 DeepSeek 后，两处可以用同一个 key ✓）
    if os.environ.get("FG_LLM_KEY"):
        return os.environ["FG_LLM_KEY"]
    import yaml
    cfg = yaml.safe_load(open(Path.home() / ".hermes" / "config.yaml"))
    return cfg.get("platforms", {}).get("api_server", {}).get("key")


#: `.env` 里的 key 形态（`sk-` = DeepSeek 官方 / `nvapi-` = NVIDIA）
_DOTENV_KEY_RE = re.compile(r"(sk-[A-Za-z0-9_\-]{16,}|nvapi-[A-Za-z0-9_\-]{16,})")


def _read_dotenv_key(path):
    """从 `.env` 里捞第一把 key ⇒ 没有返回 `None` ✓（2026-11-09）。

    🔴 实测：`deepseek_key_hunt` 扫 17 个文件，**唯一命中**是
       `~/.hermes/.env` 里的 `sk-…(35)` ✗ 而 `_read_nim_key` 只看
       `~/.dsh/.credentials.yaml` ⇒ 一直读不到 ⇒ 401 ✗
    """
    try:
        txt = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = _DOTENV_KEY_RE.search(txt)
    return m.group(1) if m else None


def _read_nim_key():
    # 2026-10-30：`FG_LLM_KEY` 优先 ✓ —— 换供应商时只改环境变量，不动代码 ✓
    if os.environ.get("FG_LLM_KEY"):
        return os.environ["FG_LLM_KEY"]
    # 2026-11-09：**先看 `~/.hermes/.env`** ✓ —— DeepSeek 的 key 实测在这里 ✗
    #             （`~/.dsh/.credentials.yaml` 里没有 `sk-` ✗）
    for rel in ((".hermes", ".env"), (".dsh", ".env")):
        got = _read_dotenv_key(Path.home() / rel[0] / rel[1])
        if got:
            return got
    import yaml
    cred = yaml.safe_load(open(Path.home() / ".dsh" / ".credentials.yaml"))
    # 2026-10-30：**优先 `sk-`（DeepSeek 官方）** ✓，其次 `nvapi-`（NVIDIA）✓
    # —— 原来只认 nvapi- ✗，切到 DeepSeek 后读不到 key ⇒ 401 Unauthorized ✗
    found = {"sk-": None, "nvapi-": None}

    def walk(d):
        if isinstance(d, dict):
            for v in d.values():
                if isinstance(v, str):
                    for pre in found:
                        if v.startswith(pre) and not found[pre]:
                            found[pre] = v
                walk(v)
        elif isinstance(d, list):
            for v in d:
                walk(v)

    walk(cred)
    return found["sk-"] or found["nvapi-"]


def _read_llm_key():
    """归因 / 裁判用的 key ✓ —— **按 URL 决定从哪读** ✗（2026-10-31）。

    🔴 实测教训：plist 里把 `FG_LLM_URL` 指到 `api.deepseek.com` 后，
    情绪面（本地 Hermes 8642）**从成功变成失败** ✗，归因/裁判仍是 401 ✗
    ⇒ **直连 DeepSeek 这条路在 Mac 上不通** ✗（key 不在 `~/.dsh`，或网络受限 ✗）。
    而本地 Hermes 服务**内部已经配好 DeepSeek** ✓（10:37 那次情绪面成功即为证 ✓）
    ⇒ 正确做法：**统一走本地 Hermes**，key 也用它自己的 ✓。
    """
    if os.environ.get("FG_LLM_KEY"):
        return os.environ["FG_LLM_KEY"]
    if "127.0.0.1" in str(NIM_URL) or "localhost" in str(NIM_URL):
        try:
            return _read_hermes_key()
        except Exception:                  # noqa: BLE001 —— 读不到就回落 ✓
            pass
    return _read_nim_key()


def _read_feishu_creds():
    cfg = json.load(open(Path.home() / ".openclaw" / "openclaw.json"))
    f = cfg.get("channels", {}).get("feishu", {})
    return f.get("appId"), f.get("appSecret")


def _okx_ticker(sym):
    """OKX 实时价回退源（BTC 无美股收盘价时用）。走 7890 代理；
    静态模式或调用失败返回 None（不阻塞简报）。"""
    if STATIC_ONLY:
        return None
    try:
        inst_id = sym if sym.endswith("-USDT") else f"{sym}-USDT"
        url = OKX_TICKER_URL.format(sym=inst_id)
        req = urllib.request.Request(url, headers={"User-Agent": "fg-brief/1.0"})
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
        d = json.loads(opener.open(req, timeout=15).read())
        data = (d.get("data") or [{}])[0]
        last = data.get("last")
        open24 = data.get("open24h")
        out = {"price": float(last)} if last else None
        if out and open24 and float(open24):
            out["day_chg_pct"] = round((float(last) / float(open24) - 1) * 100, 2)
        return out
    except Exception as e:
        # G-4（WT-12 审查）：降级设计保留（返回 None），但**不得静默** ——
        # "调用失败"与"合法空结果"压成同一个 None 会让排障无从下手。
        print("[okx_ticker] 取价失败（按无数据处理）: %s" % e, file=sys.stderr)
        return None


# ---------------------------------------------------------------- 数据快照
def _latest_per_account(df, acc_col="account", date_col="date"):
    """**每个账户只取该账户最新日期的行** ✓（2026-12-21 抽出，便于测试）。

    🔴 为什么不能用 `df[df[date_col].isin({stock_latest, crypto_latest})]` ✗
      事故（12-18 简报）：`_stock_latest`=12-18、`_crypto_latest`=12-20
      ⇒ `isin({12-18, 12-20})` 取到**两个日期的所有行** ✗
        · 12-18 的 crypto 行（BTC 45557.3）✗ 不该要
        · 12-20 的 crypto 行（BTC 46344.9）✓
      ⇒ **BTC 出现两次** ⇒ 币 2755 / 未归因 -1366 ✗
    ⇒ 按「账户 + 日期」过滤：每个账户只保留自己最新那天 ✓
    ⚠️ 没有 `account` 列时（旧 fixture）⇒ 退回「全局最新日期」✓
    """
    import pandas as pd          # 本模块风格：函数内 import（无模块级 pandas）✓
    if acc_col not in df.columns:
        return df[df[date_col] == df[date_col].max()]
    _m = pd.Series(False, index=df.index)
    for _acc in df[acc_col].dropna().unique():
        _sub = df[df[acc_col] == _acc]
        _m |= (df[acc_col] == _acc) & (df[date_col] == _sub[date_col].max())
    return df[_m]


def build_snapshot():
    import pandas as pd
    snap = {}

    # 持仓（**分账户各取最新日期**）
    # 🔴 2026-12-11：**不能再用单一 `latest`** ✗✗✗
    #   背景：`sync_positions` 改成「股票=美东交易日 / crypto=美东自然日」✓
    #   事故（若不改这里）：
    #     · 周六跑 ⇒ crypto 有 12-12 行、stock 只有 12-11 行
    #     · `latest = 12-12` ⇒ `pos_latest` **只有 crypto** ⇒ **股票整个消失** ✗
    #     · 简报会显示「持仓只有 BTC」⇒ 净值/敞口/风控全错 ✗
    #   ⇒ 股票取 stock 的 max、crypto 取 crypto 的 max，**各自独立** ✓
    #   ⚠️ `snap["date"]` 保持「**股票**快照日」语义 ✓
    #     （14 处引用它做标题/健康检查/前日对比 ⇒ 语义不变最安全）
    #   ⚠️ crypto 的日期单独放 `snap["crypto_date"]` ✓
    pos = pd.read_csv(DATA / "positions.csv", parse_dates=["date"])
    _pos_all_latest = pos["date"].max()
    _by_acc = {}
    if "account" in pos.columns:
        for _acc in ("stock", "crypto"):
            _sub = pos[pos["account"] == _acc]
            _by_acc[_acc] = _sub["date"].max() if len(_sub) else None
    _stock_latest = _by_acc.get("stock") or _pos_all_latest
    _crypto_latest = _by_acc.get("crypto") or _stock_latest
    # 🔴 2026-12-21：**必须按「账户 + 日期」过滤，不能只按 `date.isin`** ✗✗✗
    #   事故（12-18 简报）：
    #     `🔻 BTC ... 现价 **45557.3**（快照价）` + `🔻 BTC ... 现价 **46344.9**`
    #     `账户明细: ... **币2755** / 现金634 ｜ ⚠️ **未归因-1366**（持仓缺行）`
    #   根因：
    #     `_stock_latest` = **12-18**（周五）、`_crypto_latest` = **12-20**（周日）
    #     `_latest_set` = {12-18, 12-20}
    #     `pos[pos["date"].isin(_latest_set)]` ⇒ **这两个日期的所有行** ✗
    #       · 12-18 的 stock 行：YINN ✓
    #       · 12-18 的 crypto 行：BTC 45557.3 ✗（**不该要**）
    #       · 12-20 的 crypto 行：BTC 46344.9 ✓
    #     ⇒ **BTC 出现两次** ✗
    #     ⇒ 币 2755 = 1366 + 1389 ⇒ 未归因 -1366 ⇒ 敞口/指令/风控全错 ✗
    #   ⇒ 分账户：**stock 只取 `_stock_latest` 的 stock 行；
    #              crypto 只取 `_crypto_latest` 的 crypto 行** ✓
    #   ⚠️ 没有 `account` 列时（旧 fixture）⇒ 退回旧行为 ✓
    pos_latest = _latest_per_account(pos)
    latest = _stock_latest               # `snap["date"]` 用**股票**的 ✓
    # 🔴 2026-12-09：**`UNATTR` 在这里就分离出去** ✗✗
    #   事故（12-08 那份）：`UNATTR` 混进 `snap["positions"]` ⇒
    #     · 「持仓」段列出一行 `▪️ UNATTR 未归因市值 · 成本 0.0 · 浮盈亏 无行情` ✗
    #     · 「减仓操作」段列 `UNATTR 市值-104091（无上限）→ 持有观望` ✗
    #     · 「风控仓位」段算 `1/2 个标的超出上限` ⇒ **多算了一个标的** ✗
    #     · 「压力测试」把它的 mv 算进组合 ✗
    #   ⇒ 它是**占位行**（`qty=0`、`price=0`），**不是持仓** ⇒
    #     **不该出现在任何持仓/风控段** ✓
    #   ⇒ 只在两处用它：
    #     ① 「账户明细」的「币 X」合计（让净值等式成立）✓
    #     ② 「未归因」提示（明确标出有缺口）✓
    #   ⇒ 所以：**不进 `positions`**，单独存 `snap["unattr_mv"]` ✓
    rows = []
    _unattr_mv = 0.0
    for _, r in pos_latest.iterrows():
        if str(r["symbol"] or "").upper() == "UNATTR":
            _unattr_mv += float(r["market_value"] or 0)
            continue                       # **不进 positions** ✓
        rows.append({
            "symbol": r["symbol"], "name": r["name"], "account": r["account"],
            "qty": float(r["qty"]), "cost": float(r["cost"]), "price": float(r["price"]),
            "mv": float(r["market_value"]),
        })
    snap["date"] = str(latest.date())
    snap["positions"] = rows
    snap["unattr_mv"] = _unattr_mv         # 缺口金额（0 = 正常）✓

    # 统一价格源（修复"持仓段/归因段双价格"问题，2026-10-07）：
    #   优先级：① realtime_state.json 实时价（仅 BTC 使用，OKX 常驻更新）
    #           ② positions.csv 快照价（美股标的：05:30 实时快照，与 qty/cost 同源同刻）
    #           ③ prices.csv 最新收盘价（fallback）
    # 选定后 **mv / pnl / pnl_pct 全部按该价重算**，保证同一简报内自洽。
    rt_prices = {}
    rt_updated = ""
    try:
        with open(DATA / "realtime_state.json", encoding="utf-8") as _f:
            _rs = json.load(_f)
        rt_prices = _rs.get("prices") or {}
        rt_updated = str(_rs.get("updated") or "")
    except Exception:
        rt_prices = {}
        rt_updated = ""
    snap["_rt_updated"] = rt_updated

    px = pd.read_csv(DATA / "raw" / "prices.csv", parse_dates=["date"])
    last_px = px.sort_values("date").groupby("symbol").tail(1)
    price_map = dict(zip(last_px["symbol"], last_px["close"]))
    for r in rows:
        sym = r["symbol"].replace("-USDT", "")
        if sym == "BTC":
            # 🔴 2026-12-02：**方案 A —— 主口径统一用快照价** ✗
            #   事故：`crypto 净值` 来自 `accounts.csv`（12-01 收盘快照），
            #     而 `BTC 现价` 用 `realtime_state` 实时价 ✗
            #     ⇒ 同一份简报里**两个时间点** ⇒ 「杠杆倍数 1.35」是
            #       **用旧净值算的** ⇒ 若 BTC 跌了，倍数被低估 ✗
            #   实测（12-02 两份）：
            #     第一份 BTC 60799.4 → 第二份 59792.62（跌 1007）
            #     而净值都是 8180（快照不变）⇒ 敞口/浮亏变了、净值没变 ✗
            #   ⚠️ 更关键：**实时价破坏了 `temperature=0` 的确定性** ✗
            #     同一数据日重跑，浮亏每次不同 ⇒ 无法验证 AI 是否确定 ✗
            #   ⇒ **主口径（mv/pnl/敞口/杠杆倍数）全部用 `positions.csv` 快照价** ✓
            #     实时价保留为 `rt_ref`，仅作**参考**展示，**不参与计算** ✓
            _rt = rt_prices.get("BTC") or {}
            if r.get("price"):
                r["last_close"] = float(r["price"])
                r["px_source"] = "快照价"
            elif _rt.get("price"):
                # 没有快照价时才退回实时（极少数情况，明确标注）✓
                r["last_close"] = float(_rt["price"])
                r["px_source"] = "%s实时·⚠️无快照价" % (_rt.get("source") or "实时")
            # 实时价 → **参考字段**（不参与 mv/pnl）
            if _rt.get("price"):
                _src = str(_rt.get("source") or "实时")
                _ts = str(_rt.get("ts") or rt_updated or "")[:16].replace("T", " ")
                _age = _minutes_since(_ts)
                _stale = ("·⚠️旧值%.0f分钟" % _age) if (
                    _age is not None and _age > 30) else ""
                r["rt_ref"] = "%s %s（%s%s）" % (_src, _rt["price"], _ts or "?", _stale)
            else:
                r["rt_ref"] = None
        elif r["price"]:
            # 美股标的：positions 快照价（与 qty/cost 同源同刻，简报自洽优先）
            r["last_close"] = float(r["price"])
            r["px_source"] = "快照价"
        elif sym in price_map:
            r["last_close"] = float(price_map[sym])
            r["px_source"] = "prices.csv"
        else:
            r["last_close"] = None
            r["px_source"] = None
        # 🔴 2026-12-08：**`UNATTR` 占位行显式跳过重算** ✗
        #   它是 `sync_positions` 在「crypto 行缺失」时补的：
        #     `qty=0`、`price=0`、`mv=缺口金额`（如 1426）
        #   ⇒ `mv` **必须保留** `positions.csv` 的值（那是缺口金额）✓
        #   ⚠️ 原来的行为是「靠 `last_close=None` 侥幸兜住」✗
        #     `qty=0` ⇒ `0 × 任何价 = 0` ⇒ 一旦 `last_close` 有值，
        #     1426 就被抹成 0 ⇒ 兜底**静默失效** ✗
        #   ⇒ 显式跳过（不依赖 `last_close` 是否为 None）✓
        if sym == "UNATTR":
            r["last_close"] = None
            r["px_source"] = None
            r["pnl"] = None
            r["pnl_pct"] = None
            # `mv` 保持 `positions.csv` 的缺口金额 ⇒ **不重算** ✓
        else:
            # 统一口径：市值与浮盈按同一价格重算
            # （positions 原 market_value 不再混用）
            if r["last_close"]:
                r["mv"] = round(r["last_close"] * r["qty"], 2)
            r["pnl"] = (round((r["last_close"] - r["cost"]) * r["qty"], 2)
                        if r["last_close"] else None)
            r["pnl_pct"] = (round((r["last_close"] / r["cost"] - 1) * 100, 2)
                            if r["last_close"] else None)

    # 账户净值（最新）
    acc = pd.read_csv(DATA / "accounts.csv", parse_dates=["date"])
    # 🔴 2026-12-11：**`accounts` 也分账户取最新** ✗✗
    #   同 `positions` 的问题：周六时 crypto 有 12-12 行、stock 只有 12-11 行
    #   ⇒ 若取全局 `max()` ⇒ `acc_latest` **只有 crypto** ⇒ **股票净值丢失** ✗
    #   ⇒ 简报的「账户净值 stock」会缺 ⇒ 净值/敞口/压力测试全错 ✗
    # 🔴 2026-12-21：**同 positions：按「账户 + 日期」过滤** ✗✗✗
    #   原来 `acc[acc["date"].isin(_acc_latest_set)]` ⇒ 也含「12-18 的 crypto」✗
    #   ⇒ `snap["accounts"]` 的 dict 覆盖碰巧取到了 12-20 的 ✓
    #     但**顺序不定** ⇒ 若 12-18 在后 ⇒ 取到 **1998.94**（错）✗
    #   ⇒ 改成按账户过滤 ✓
    acc_latest = _latest_per_account(acc)
    snap["accounts"] = {r["account"]: float(r["net_value"]) for _, r in acc_latest.iterrows()}
    # 🔴 2026-10-31：**现金明细** ✗ —— 简报里「加密净值 2,742 vs BTC 市值 2,318，
    # 差 425」一直没人能解释（是闲置 USDT？还是借币利息？✗）
    # `accounts.csv` 本来就有 `securities_mv` / `cash` 两列 ✓ ⇒ 直接给出来 ✓
    detail = {}
    for _, r in acc_latest.iterrows():
        detail[str(r["account"])] = {
            "net_value": float(r["net_value"]),
            "securities_mv": float(r["securities_mv"]) if pd.notna(r.get("securities_mv")) else None,
            "cash": float(r["cash"]) if pd.notna(r.get("cash")) else None,
            "date": str(r["date"].date()),
            # 🔴 2026-12-04：**带上 `note`** ✗
            #   12-03 借币已还清，但简报硬编码「含借币负债」⇒ 说错 ✗
            #   `sync_positions.py` 已把负债状态写进 note（「无负债…」/
            #     「含借币负债…」）⇒ 这里透传，显示时照抄判断 ✓
            "note": str(r.get("note") or ""),
        }
    snap["accounts_detail"] = detail

    # 系统贪恐指数（features.csv 最新有效行）
    feat = pd.read_csv(DATA / "features.csv", parse_dates=["date"])
    valid = feat.dropna(subset=["fg_index"])
    if len(valid):
        row = valid.iloc[-1]
        # 🔴 2026-11-20：绝对水平（固定阈值口径）✓ —— 旧 features.csv 没这列，
        #    取不到就是 None（不猜、不崩）✓
        _abs = row.get("fg_index_abs")
        _abs = (round(float(_abs), 1)
                if _abs is not None and _abs == _abs else None)
        # 🔴 2026-11-30：先算出 target，并**记录是否走了回退** ✓
        if "target_position_raw" in row.index and pd.notna(
                row.get("target_position_raw")):
            _tp_val = row["target_position_raw"]
            _tp_fb = False
        else:
            _tp_val = row["target_position"]
            _tp_fb = True
            print("[warn] ⚠️ features.csv 缺 `target_position_raw` 列 ⇒ "
                  "目标仓位退回 **shift 后的旧口径**（会滞后 1 个交易日 ✗）"
                  "⇒ 请重跑 `run_pipeline` 生成该列 ✓", file=sys.stderr)
        snap["_tp_fallback"] = _tp_fb
        snap["fg"] = {
            "date": str(row["date"].date()), "fg_index": round(float(row["fg_index"]), 1),
            "fg_index_abs": _abs,
            "zone": row["zone"],
            # 🔴 2026-11-30：**展示用 `target_position_raw`** ✗
            #   `target_position` 已被 `pipeline` `shift(1)`（回测口径：
            #     T 日开盘执行 T-1 收盘信号）⇒ 展示端会继承 1 天时滞 ✗
            #   实测：`贪恐 26.7 [zone 1] · 目标仓位 51.7%` —— 51.7% 是
            #     `zone 0` 的 target（45% + 6.7% 弹药）⇒ 偏离被低估 11.2pp ✗
            #   ⇒ 优先读 raw；旧 features.csv 没这列时退回（不崩）✓
            # 🔴 2026-11-30 补：**回退必须可见** ✗
            #   问题：`row.get(raw, old)` 的回退是**静默**的 ⇒
            #     「修复没生效」与「新值恰好等于旧值」在输出上**长得一模一样** ✗
            #     （实测 51.7% 在 11-26 是**正确**的 —— 不能靠数字判断 ✗）
            #   ⇒ ① stderr 打警告（进 `/tmp/fg_daily.log`）✓
            #      ② `snap["_tp_fallback"]` 标记 ⇒ 脚注里显示 ✓
            "target_position": _tp_val,
            "drawdown": row["drawdown"], "circuit_breaker": bool(row["circuit_breaker"]),
            # 第 12.49 条：防抖要 `extreme`（极端规则豁免）⇒ 从 features 带出来 ✓
            "extreme": bool(row["extreme"]) if "extreme" in row.index else False,
        }
    else:
        snap["fg"] = None
    # 2026-10-29：指数数据日单独留一份 ✓ —— `snap["date"]` 是**持仓快照日**，
    # 两者不同源、经常差一天 ✗（持仓同步失败那天，指数已经算到新日期 ✗）
    snap["index_date"] = (snap["fg"] or {}).get("date")

    # 🔴 2026-10-31 用户裁定：**有效名义敞口进快照** ✓ ——
    # 名义仓位会被杠杆倍数掩盖 ✗：5 只 2~3 倍 ETF 的「市值 10,465」
    # 实际对应 **29,473** 的市场敞口（净值的 2.39 倍）✗
    # 而 AI 只能看到名义仓位 ⇒ 一直报「超配 1.8 倍」，低估了 2.8 倍 ✗
    # ⚠️ 必须在 `snap["fg"]` 之后算 ✗ —— 目标仓位来自那里 ✓
    try:
        from fg_system import position_plan as _pp
        _total_net = sum(float(v or 0) for v in snap["accounts"].values())
        _eff = sum(float(r.get("mv") or 0) * _pp.leverage_of(r.get("symbol"))
                   for r in rows)
        _tgt = (snap.get("fg") or {}).get("target_position")
        if _total_net > 0 and _eff > 0:
            snap["eff_exposure"] = (
                "%.0f（净值 %.0f 的 **%.2f 倍**）%s"
                % (_eff, _total_net, _eff / _total_net,
                   # 🔴 2026-11-30：**「超配 X 倍」改成直白说法** ✗
                   #   实测：`有效敞口 11190（净值 8230 的 1.36 倍）·
                   #     目标仓位 40.4% ⇒ 超配 3.4 倍` ✗
                   #   而 `3.4 = 1.36 / 0.404` ⇒ 是「敞口/目标」✗
                   #   读者容易读成「超出目标 3.4 倍」= 40.4% × 3.4 ✗
                   #     （数字巧合接近，但不是同一个含义 ✗）
                   #   真正的「超出多少」是 `当前 59.8% − 目标 40.4% = 19.4pp`
                   #     —— 那个数在「风控仓位」的指令行里 ✓
                   #   ⇒ 改成「敞口是目标的 X 倍」，去掉「超配」这个歧义词 ✓
                   ("· 目标仓位 %.1f%% ⇒ **敞口是目标的 %.1f 倍**"
                    % (float(_tgt) * 100, _eff / (_total_net * float(_tgt))))
                   if _tgt else ""))
    except Exception as _e:                # noqa: BLE001 —— 算不出就不给 ✓
        print("[warn] 有效敞口计算失败：%s" % _e)

    # 守猪待兔最新（各标的）
    st = pd.read_csv(DATA / "raw" / "shoutu_fng.csv", parse_dates=["date"])
    st_latest = st[st["date"] == st["date"].max()]
    snap["shoutu"] = {r["symbol"]: float(r["value"]) for _, r in st_latest.iterrows()}
    snap["shoutu_date"] = str(st_latest["date"].max().date()) if len(st_latest) else None

    # P1 风控仓位（1% 风险规则：建议市值上限 = 净值×1% / 2×ATR20。
    # 规则来源：知识库 RaynerTeo《The Math Behind Profitable Trading》）
    stock_net = snap["accounts"].get("stock")
    sys.path.insert(0, str(REPO))
    from fg_system import risk as risk_mod
    for r in rows:
        sym0 = r["symbol"].replace("-USDT", "")
        px_now = r.get("last_close")
        mv0 = r["mv"]
        if stock_net and px_now and mv0:
            # 2026-10-30：1% 规则改用**底层 ATR × 杠杆**（纪律 4C.4 ✓）——
            # 原来用杠杆 ETF 自身 ATR，含 vol decay/费用噪声 ✗
            atrp = risk_mod.atr_pct_effective(px, sym0, px_now)
            lim, _ratio = risk_mod.position_limit(stock_net, mv0, atrp)
            r["risk_limit"] = round(lim, 2) if lim else None
            r["atr_pct"] = atrp
            # 建仓间距要的是**正股** ATR（`position_plan` 自己再乘杠杆 ✓），
            # 不能传上面的有效值 —— 否则杠杆被乘两次 ✗
            r["atr_pct_und"] = risk_mod.atr_pct_underlying(px, sym0)
            r["risk_over"] = bool(lim and mv0 > lim)
        else:
            r["risk_limit"] = None
            r["risk_over"] = False

    # 系统个股系数（路径B：mom60/mom20/vol20 三因子；数据不足回退市场级）。
    # 供「减仓操作双引擎」使用：引擎A=价格风控、引擎B=贪恐系数方向信号。
    try:
        from fg_system.factors import symbol as sym_mod
        market_fg = (snap["fg"] or {}).get("fg_index")
        for r in rows:
            s = r["symbol"].replace("-USDT", "")
            s_fg = sym_mod.symbol_fg_index(s, prices=px)
            if s_fg is None or s_fg.dropna().empty:
                r["sys_fg"] = round(float(market_fg), 1) if market_fg else None
                r["sys_fg_note"] = "回退市场级"
            else:
                r["sys_fg"] = round(float(s_fg.dropna().iloc[-1]), 1)
                r["sys_fg_note"] = "个股级"
    except Exception:
        for r in rows:
            r["sys_fg"] = None
            r["sys_fg_note"] = "不可用"

    # 连亏 kill switch：当日亏损 ≥2% 净值 → 提示收工（知识库：Peter Brandt 风控）
    # 🔴 2026-11-20：**分母改「期初净值」** ✓（第 12.46 条）——
    #    原来用当日**收盘**净值 ⇒ 亏得越多分母越小 ⇒ 比率被系统性放大 ✗
    #    实测 11-19：-1072.79 / 5876.40 = -18.3%（旧）
    #                -1072.79 / 6949.19 = -15.4%（新）✗
    #    `day_pnl` 是净值差分 ⇒ 期初 = 期末 - day_pnl ✓（同源，不会对不上）
    # ⚠️ 分子按 **stock 账户**过滤（`_stock_day_pnl`）✗ —— 不许跨账户取尾行
    # 🔴 2026-12-12：**FIFO 口径的 crypto 总盈亏** ✗
    #   `positions.csv` 的 `cost` 是 OKX `accAvgPx`（当前持仓加权）
    #     ⇒ 混入了后来的买入 ⇒ 浮亏**严重低估** ✗
    #   ⇒ 另算一条 FIFO 口径（已实现 + 未实现），**不改 `cost`** ✓
    try:
        snap["crypto_fifo"] = _crypto_fifo(
            [r for r in rows if str(r.get("account")) == "crypto"])
    except Exception as _e:                               # noqa: BLE001
        snap["crypto_fifo"] = {}
        snap["_crypto_fifo_err"] = "%s: %s" % (type(_e).__name__, str(_e)[:80])
    snap["kill_switch"] = _kill_switch(acc_latest, acc, stock_net)
    return snap


#: 现货对后缀 ⇒ 归一化到币种（与 `merge_trades._base_symbol` 一致 ✓）
_QUOTE_SUFFIXES = ("-USDT", "-USDC", "-USD")


def _base_ccy(sym):
    """`BTC-USDT` ⇒ `BTC` ✓；`YINN` 原样 ✓。"""
    s = str(sym or "").upper()
    for _suf in _QUOTE_SUFFIXES:
        if s.endswith(_suf) and len(s) > len(_suf):
            return s[:-len(_suf)]
    return s


def _crypto_fifo(pos_rows):
    """算 crypto 的 **FIFO 已实现 + 未实现 + 总盈亏** ✓。

    🔴 2026-12-12 用户要求：简报要显示「BTC 总盈亏（FIFO 口径）」✗
      背景：`positions.csv` 的 `cost` 是 **OKX `accAvgPx`**
        ⇒ 那是「当前全部持仓」的加权成本，**混入了后来的买入** ✗
        ⇒ 用它算浮亏会**严重低估**（12-12 实测 `-1.71%`，而 FIFO 是 `-10.65%`）✗
      ⇒ 所以**不改 `cost`**（OKX 口径有用 ✓），而是**另算一条 FIFO 口径** ✓

    算法（FIFO，逐笔匹配）：
      · 按日期升序遍历 `trade_log.csv` 里该币的记录
      · `buy`  ⇒ 压入队列 `[[qty, price], ...]`
      · `sell` ⇒ 从队列**头部**扣减 ⇒ 累计 `(sell_px − buy_px) × matched`
      · 剩余队列 ⇒ **未实现** = `(现价 − 剩余均价) × 快照数量`
      · **总盈亏** = 已实现 + 未实现

    ⚠️ **不含手续费** ✗ —— `trade_log.csv` 没有 `fee` 列 ✓
      （`fills-history` 有，但那是在线查询 ⇒ 离线脚本拿不到 ✓）
      ⇒ 显示时**必须标注**「不含手续费」✓

    ⚠️ 卖超（流水比快照少）⇒ **不计**（不猜）✗
    ⚠️ 只处理传入的 `pos_rows`（调用方过滤 `account=="crypto"`）✓

    :returns: `{ccy: {realized, unrealized, total, qty, avg_cost, px}}`
              算不出来时返回 `{}` ✓
    """
    # 🔴 2026-12-12：**必须在本函数内 import pandas** ✗✗✗
    #   本模块的**风格是「每个函数内 `import pandas as pd`」**（403/2727/
    #     3167/3233/3689/3719 行都是这样）✗ —— **没有模块级 `import pandas`** ✗
    #   ⇒ 我第一版直接写 `pd.read_csv(...)` ⇒ `NameError` ✗
    #   ⇒ 而它被下面的 `except Exception: return {}` **静默吞掉** ✗
    #     ⇒ 表现是「函数返回空 dict」⇒ 简报少一行 ⇒ **完全看不出错** ✗
    #   ⚠️ 教训：`except Exception` 包住**首次使用**的依赖 ⇒ 报错被吞 ✗
    #     应当**先 import 再 try**（import 失败就该炸）✓
    import pandas as pd
    if not pos_rows:
        return {}
    _tl = DATA / "trade_log.csv"
    if not _tl.is_file():
        return {}
    try:
        _t = pd.read_csv(_tl, dtype={"symbol": str})
    except Exception:                                     # noqa: BLE001
        return {}
    if "date" not in _t.columns or "symbol" not in _t.columns:
        return {}
    _t["date"] = _t["date"].astype(str).str[:10]
    _t["_ccy"] = _t["symbol"].map(_base_ccy)
    for _c in ("quantity", "price"):
        if _c in _t.columns:
            _t[_c] = pd.to_numeric(_t[_c], errors="coerce")
    # 🔴 2026-12-14：**只要求 `quantity`，`price` 可以为空** ✗✗✗
    #   事故（12-14 实测）：`trade_log` 里
    #     `2026-10-01,BTC,sell,**0.0299**,,reconstructed`  ← **`price` 为空** ✗
    #   原写 `dropna(subset=["quantity","price"])` ⇒ **把这笔卖出丢掉** ✗
    #     ⇒ FIFO 队列**没扣减 0.0299** ⇒ 剩余队列 0.060024
    #     ⇒ 而实际持仓 **0.029976** ⇒ **多出一倍** ✗
    #     ⇒ 已实现被 `10-01 buy @83429.7` 的**高价**污染
    #       ⇒ `realized=-1159.39`（我手算 -247.96）✗
    #       ⇒ `avg_cost=50263.27`（我手算 47508.79）✗
    #   ⇒ **`sell` 无价时：扣数量、不计盈亏** ✓（数量对得上最重要 ✓）
    #   ⇒ **`buy` 无价时：跳过**（没成本价就没法算 ✓）
    _t = _t.dropna(subset=["quantity"])
    _t = _t[_t["quantity"] > 0]
    if "action" not in _t.columns:
        return {}
    _t["action"] = _t["action"].astype(str).str.lower()
    # 🔴 2026-12-14：**排除 `reason="reconstructed"` 的记录** ✗✗✗
    #   事故（12-14 实测）：真实 `trade_log` 里有
    #     `2026-10-01,BTC-USDT,buy,0.029976,**83429.7**,reconstructed` ✗
    #   ⇒ 那是**重建的假记录**（不是真实成交）✗
    #   ⇒ 混进 FIFO ⇒ 卖出时按 `83429.7` 的高成本扣减
    #     ⇒ `realized = **-876.32**`（真实约 -247.96）✗ 差 **628** ✗
    #   ⇒ **排除**它 ⇒ `realized` 回到 **-247.96** ✓
    #   ⚠️ 同一天还有 `2026-10-01,BTC,sell,0.0299,,reconstructed`（价格空）
    #     ⇒ 也一并排除 ✓（本来 `sell` 无价只扣数量，但既然同源就一起排 ✓）
    if "reason" in _t.columns:
        _bad = _t["reason"].astype(str).str.lower().str.contains(
            "reconstructed", na=False)
        if _bad.any():
            print("[fifo] ⚠️ 排除 %d 条 `reconstructed` 记录（重建的，非真实成交）✗"
                  % int(_bad.sum()))
            _t = _t[~_bad]

    out = {}
    for _r in pos_rows:
        _ccy = _base_ccy(str(_r.get("symbol") or ""))
        _px, _qty_now = _r.get("last_close"), _r.get("qty")
        if not _ccy or _px is None or _qty_now is None:
            continue
        try:
            _px, _qty_now = float(_px), float(_qty_now)
        except (TypeError, ValueError):
            continue
        if _qty_now <= 0:
            continue
        _rows = _t[_t["_ccy"] == _ccy].sort_values("date", kind="stable")
        if not len(_rows):
            continue
        _q, _realized = [], 0.0
        _no_px = []                     # 无价记录（供输出提示）✓
        for _, _x in _rows.iterrows():
            _qty = float(_x["quantity"])
            _p = _x["price"]
            _has_px = not pd.isna(_p)
            if _x["action"] == "buy":
                # 🔴 买入无价 ⇒ **跳过**（没成本价就没法算 ✓）
                if not _has_px:
                    _no_px.append(_x["date"])
                    continue
                _q.append([_qty, float(_p)])
                continue
            # sell ⇒ 扣队列；**无价时只扣数量、不计盈亏** ✓
            if not _has_px:
                _no_px.append(_x["date"])
            _left = _qty
            while _left > 1e-12 and _q:
                _lot = _q[0]
                _take = min(_left, _lot[0])
                if _has_px:
                    _realized += (float(_p) - _lot[1]) * _take
                _lot[0] -= _take
                _left -= _take
                if _lot[0] <= 1e-12:
                    _q.pop(0)
        _rest_q = sum(x[0] for x in _q)
        if _rest_q > 1e-12:
            _avg = sum(x[0] * x[1] for x in _q) / _rest_q
            _unreal = (_px - _avg) * _qty_now
        else:
            _avg, _unreal = None, None
        out[_ccy] = {
            "realized": _realized,
            "unrealized": _unreal,
            "total": (_realized + _unreal) if _unreal is not None else None,
            "qty": _qty_now,
            "avg_cost": _avg,
            "px": _px,
            # 无价记录（`sell` 只扣数量不计盈亏）⇒ 供渲染时提示 ✓
            "no_px_dates": sorted(set(_no_px)),
        }
    return out


def _kill_switch(acc_latest, acc, stock_net, thresh=0.02):
    """连亏保护判定 ✓ —— **期初净值**为分母（第 12.46 条）。

    返回 dict（触发）或 None（未触发 / 数据不足）。

    口径：
      · 分子 = **stock 账户**的 `day_pnl`（`_stock_day_pnl`，不许跨账户 ✗）
      · 分母 = **期初净值** = 当日净值 − `day_pnl` ✓
      · `day_pnl` 里含卖出滑点 ⇒ `sold=True` 时文案要标注 ✓
    """
    _day_pnl = _stock_day_pnl(acc_latest)
    if _day_pnl is None or not stock_net:
        return None
    _prev_net = float(stock_net) - _day_pnl
    if _prev_net <= 0 or _day_pnl > -thresh * _prev_net:
        return None
    _sold, _sell_ratio = _sell_slippage_hint(acc)
    return {
        "day_pnl": round(_day_pnl, 2),
        "pct": round(_day_pnl / _prev_net * 100.0, 2),
        "prev_net": round(_prev_net, 2),
        "sold": bool(_sold),
        "sell_ratio": (round(_sell_ratio, 4) if _sell_ratio is not None else None),
    }


def _sell_slippage_hint(acc, thresh=0.15):
    """当日是否有**大额减仓** ✓ —— 用 stock 的 `securities_mv` 降幅判断。

    返回 `(是否, 降幅占净值比例)`；数据不全返回 `(False, None)`。

    为什么需要（第 12.46 条）✗：`day_pnl` 里既有市场下跌，也有**卖出时的
    执行滑点**（一次性）✗ —— 实测 11-19 拆开是「-746.7 市场 + -326.1 滑点」，
    不标注的话读者会把一次性成本当成趋势 ✗

    阈值 15% 的依据：正常交易日证券市值随大盘波动一般 <5%；实测清仓日
    4072 / 5876 = **69%** ⇒ 15% 能稳稳区分两者 ✓
    """
    if "securities_mv" not in acc.columns or "account" not in acc.columns:
        return False, None
    s = acc[acc["account"] == "stock"].sort_values("date")
    if len(s) < 2:
        return False, None
    try:
        drop = float(s.iloc[-2]["securities_mv"]) - float(s.iloc[-1]["securities_mv"])
        nv = float(s.iloc[-1]["net_value"])
    except (TypeError, ValueError, KeyError):
        return False, None
    if nv <= 0 or drop <= 0:
        return False, None
    ratio = drop / nv
    return ratio >= thresh, ratio


def _stock_day_pnl(acc_latest):
    """取 **stock 账户**的 `day_pnl` 尾值 ✓；拿不到返回 None（不猜）。

    🔴 2026-11-20 实测 bug ✗：
       `acc_latest` 里同时有 `stock` 和 `crypto` 两行 ✗，
       原来直接 `.dropna().iloc[-1]` ⇒ 取到的是**排序最后那个账户**
       （本地实测是 **crypto** ✗），而分母用的是 `stock_net` ✗
       ⇒ **跨账户混算**：简报写「当日亏损 -1072.79 (-18.3% 股票净值)」，
         同一份简报里股票净值 6202.5 → 5876.4 却只差 **-326.1** ✗
         （-1072.79 / 5876.4 = -18.26% ⇒ 与显示的 -18.3% 完全吻合）
    """
    if acc_latest is None or not len(acc_latest):
        return None
    if "account" in acc_latest.columns:
        s = acc_latest.loc[acc_latest["account"] == "stock",
                           "day_pnl"].dropna()
    else:                                   # 老文件没有 account 列
        s = acc_latest["day_pnl"].dropna()
    return float(s.iloc[-1]) if len(s) else None


def snapshot_text(snap):
    # 2026-10-29：喂给 LLM 的日期也写双日 ✓ —— 只给持仓日会让模型把指数当成旧数据 ✗
    lines = [f"数据日期: {_date_label(snap)}"]
    # 🔴 2026-11-27：**在 prompt 首行下硬约束** ✗
    #   事故：只在「守猪待兔」数据行里标了「监控池·非持仓」，但裁判仍写
    #     「浮亏持仓按深度×杠杆排序为 SOXL(-100)、GDXU(-98)、TQQQ(-97)…
    #       八只杠杆ETF全线深亏」⇒ 把监控池当成了持仓 ✗
    #   ⇒ 数据行里的标注**不够**（模型会跳过），必须在**指令区**明确禁止 ✓
    #   ⚠️ 放 `snapshot_text` 首行 ⇒ 情绪面/归因/裁判**三个 prompt 全覆盖** ✓
    lines.append(
        "⚠️ **只把「持仓明细」里列出的标的当作持仓** ✗；"
        "「守猪待兔」是**监控池**，其中的标的**不是持仓**，"
        "**不得**据此提出减仓/加仓/排序建议 ✓")
    # 🔴 2026-11-30：**「当日」必须带日期** ✗
    #   实测：11-30（周一）生成的简报里，归因段写「YINN 当日反抽 6.51%」✗
    #     而数据日是 **11-27（上周五）** ⇒ 读者会以为「今天涨了 6.51%」✗
    #   ⇒ 在 prompt 里明确：**「当日」= 数据日，不是生成日** ✓
    _dd = str(snap.get("index_date") or snap.get("date") or "")[:10]
    lines.append(
        "⚠️ **「当日」= 上面那个数据日（%s），不是今天/生成日** ✗；"
        "凡提到「当日涨跌」必须写明日期（如「%s 当日」），"
        "**禁止**只写「当日/今天」让读者误以为是生成日 ✓" % (_dd, _dd))
    if snap.get("fg"):
        f = snap["fg"]
        lines.append(f"系统贪恐指数: {f['fg_index']} [{f['zone']}] 目标仓位: {f['target_position']} 回撤: {f['drawdown']} 熔断: {f['circuit_breaker']}")
    if snap.get("shoutu"):
        st = " ".join(f"{k}={v}" for k, v in snap["shoutu"].items())
        # 🔴 2026-11-26：**必须声明这是监控池，不是持仓** ✗
        #   事故：裁判裁决写「浮亏持仓按深度×杠杆由大到小为 SOXL(-100)、
        #   GDXU(-98)、TQQQ(-97)…八只杠杆ETF全负」✗
        #   —— 那 8 只是 `SHOUTU_SYMBOLS` 监控池，实际持仓只有 YINN + BTC ✗
        #   根因：喂给 AI 的这行只有「守猪待兔(日期): A=.. B=..」，
        #   模型无从判断哪些是持仓 ⇒ 把 8 只全当成了浮亏持仓 ✗
        #   ⇒ 显式标出「监控池·非持仓」+ 其中哪几只在持仓里 ✓
        _held = {str(r.get("symbol") or "").replace("-USDT", "")
                 for r in (snap.get("positions") or [])}
        _in_pos = [k for k in snap["shoutu"] if k in _held]
        # 🔴 2026-12-02：**喂给 AI 的也按簇分组** ✗
        #   原来平铺 8 个数字 ⇒ AI 以为 8 个独立信号 ✗
        #   分组后 AI 能看到「美股多头簇 5 只相关 0.55~0.93」⇒ 不再重复计数 ✓
        _grp_s, _agg_s = shoutu_grouped(snap["shoutu"])
        lines.append(
            "守猪待兔(%s)〔**监控池·非持仓**；%d 只里只有 %s 在持仓〕"
            % (snap.get("index_date") or snap.get("date"),
               len(snap["shoutu"]),
               " / ".join(_in_pos) if _in_pos else "**无**"))
        lines.append(_grp_s)
        if _agg_s:
            lines.append("  ⇒ 池级（按簇等权）%+.1f ｜ 8只简单平均 %+.1f"
                         % (_agg_s[0], _agg_s[1]))
    lines.append("持仓明细:")
    # 🔴 2026-11-13 用户要求：**补「当日涨跌」** ✓
    #    暴露过程：简报里 BTC 浮盈 +10.08%（**累计**），但当日实际跌 6% ✗
    #    而归因段写「BTC：币价反弹，放大上行收益」✗ —— 说的是**累计**却用
    #    「反弹」这种**当日方向词** ⇒ 读者会以为今天涨了 ✗
    #    根因：归因只喂「持仓 + 因子」，**没有当日涨跌** ⇒ 模型只能从累计浮盈
    #          反推方向 ⇒ 必然错 ✗
    #    ⇒ 用 `_prev_snapshot()`（前一轮为市值对照加的）算 `当日涨跌` ✓
    #      同一份数据，零额外读取 ✓
    _prev = _prev_snapshot(snap.get("date"))
    for r in snap["positions"]:
        pnl = f"浮盈亏{r['pnl']} ({r['pnl_pct']}%)" if r["pnl"] is not None else "无行情"
        _chg = ""
        _pv = _prev.get(r["symbol"])
        if _pv and _pv[1] and r.get("last_close"):
            try:
                _chg = " 当日涨跌=%+.2f%%" % (
                    (float(r["last_close"]) / float(_pv[1]) - 1) * 100)
            except (TypeError, ValueError, ZeroDivisionError):
                _chg = ""
        lines.append(f"  {r['symbol']} {r['name']} qty={r['qty']} 成本={r['cost']} 现价={r['last_close']} {pnl}{_chg} 市值={r['mv']}")
    # 🔴 2026-12-12：**FIFO 口径的 crypto 总盈亏** ✗
    #   为什么单独一行：`成本=` 用的是 OKX `accAvgPx`（当前持仓加权）
    #     ⇒ 混入了后来的买入 ⇒ 浮亏**严重低估** ✗
    #     （12-12 实测：`accAvgPx` 口径 -1.71%，FIFO 口径 -10.65%）✗
    #   ⇒ 单列一行 FIFO 口径（已实现 + 未实现），**不改 `成本=`** ✓
    #   ⚠️ **不含手续费** —— `trade_log.csv` 没有 `fee` 列 ✓
    #     必须在文案里写明，否则用户会拿它和 OKX 界面的「已实现盈亏」比 ✗
    _fifo = snap.get("crypto_fifo") or {}
    for _ccy, _v in sorted(_fifo.items()):
        _rz, _uz, _tt = _v.get("realized"), _v.get("unrealized"), _v.get("total")
        if _tt is None:
            lines.append(
                "· %s 总盈亏（FIFO 口径，**不含手续费**）："
                "已实现 %+.2f ｜ 未实现 **算不出**（流水不足）"
                % (_ccy, _rz or 0.0))
            continue
        _avg = _v.get("avg_cost")
        _avg_txt = ("（FIFO 均价 %.2f）" % _avg) if _avg else ""
        lines.append(
            "· %s 总盈亏（FIFO 口径，**不含手续费**）%s："
            "已实现 **%+.2f** + 未实现 **%+.2f** = **%+.2f**"
            % (_ccy, _avg_txt, _rz, _uz, _tt))
    lines.append(f"账户净值: {snap.get('accounts')}")
    # 🔴 2026-10-31：把**仓位口径**显式给出 ✗ —— 原来只给净值 dict ⇒
    # AI 自己挑分母 ✗ ⇒ 两份简报一个算 103.7%（股票净值做分母）、
    # 一个算 84.9%（总净值）✗ 同一持仓两个数 ✗
    acc = snap.get("accounts") or {}
    stock_net = float(acc.get("stock") or 0)
    total_net = sum(float(v or 0) for v in acc.values())
    stock_mv = sum(float(r.get("mv") or 0) for r in snap.get("positions", [])
                   if str(r.get("account")) == "stock")
    if total_net > 0:
        lines.append(
            "仓位口径（**直接引用，不要自己重算**）: "
            "名义仓位 %.1f%%（分母=总净值 %.0f）· "
            "股票端仓位 %.1f%%（分母=股票净值 %.0f）"
            % (stock_mv / total_net * 100, total_net,
               (stock_mv / stock_net * 100) if stock_net else 0.0, stock_net))
    # 现金明细（回答「净值比币值多出来的钱是什么」✗）
    ad = snap.get("accounts_detail") or {}
    if ad:
        lines.append("账户明细: " + " · ".join(
            "%s 净值%.0f（证券%.0f / 现金%.0f，%s）"
            % (k, v["net_value"], v["securities_mv"] or 0, v["cash"] or 0,
               v["date"]) for k, v in ad.items()))
    # 🔴 2026-10-31：**有效名义敞口**必须显式给出 ✗ ——
    # 名义仓位（84.9%）会被杠杆倍数掩盖 ✗，真实敞口是净值的 2.39 倍 ✓
    # 不给这个数，模型只会说「超配 1.8 倍」，低估 2.8 倍 ✗
    eff = snap.get("eff_exposure")
    if eff:
        lines.append("有效名义敞口（含杠杆倍数，**直接引用**）: %s" % eff)
    # 🔴 2026-11-10：**集中度占比必须代码算好** ✗ —— 情绪面已连续 4 次算错：
    #    11-09 16:54 说 YINN 41% / GDXU 38% / 合计 78%（实际 36.6 / 33.9 / 70.5）
    #    11-10 16:20 说 GDXU 40% / YINN 38% / 近八成（实际 36.3 / 34.6 / 70.9）
    #    而**深度归因每次都算对** ⇒ 不是数据问题，是情绪面那一段没拿到确切值 ✗
    #    ⇒ 直接给每个标的的「占证券市值」+ 前两大合计 ✓
    _pos = [r for r in snap.get("positions", [])
            if str(r.get("account")) == "stock"]
    if _pos and stock_mv > 0:
        _sorted = sorted(_pos, key=lambda x: -(float(x.get("mv") or 0)))
        _parts = ["%s %.1f%%" % (r.get("symbol"),
                                 float(r.get("mv") or 0) / stock_mv * 100)
                  for r in _sorted]
        lines.append("集中度（**直接引用，不要自己重算**；分母=证券市值 %.0f）: %s"
                     % (stock_mv, " · ".join(_parts)))
        _top2 = sum(float(r.get("mv") or 0) for r in _sorted[:2])
        lines.append("前两大合计 %.1f%%（分母同上，**直接引用**）"
                     % (_top2 / stock_mv * 100))
    # 无交易记录 ⇒ 禁止推断「是否减过仓」✗（2026-10-31 实测的错误归因）
    lines.append("持仓变动: 快照**只有当前持仓**，无买卖流水 ⇒ "
                 "**禁止推断某标的「是否减过仓/是残余仓位」** ✗")
    return "\n".join(lines)


# ---------------------------------------------------------------- LLM 调用
def _chat(url, key, model, system, user, max_tokens=1200, proxy=None,
          timeout=120, retries=2, reasoning_fallback=True, temperature=0,
          seed=42):
    """LLM 调用。

    🔴 2026-12-01：**`temperature=0`** ✗
      事故：同一份数据（11-30）连跑两次简报，
        裁判评级从「**强烈减仓**」变成「**减仓**」✗
        而持仓数字几乎没变（YINN −26.77% 一样，BTC −2.90% → −2.72%）✗
      ⇒ 这是 **LLM 非确定性**，不是市场变化 ✗
      ⇒ 三段 AI（情绪面/归因/裁判）都该**确定性输出** ✓
      ⚠️ 某些推理模型（`deepseek-reasoner`）**不支持** `temperature` ✗
        ⇒ 第 2 次重试起**自动去掉**该字段（见下方 `_b.pop`）✓
    """
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "max_tokens": max_tokens,
    }
    if temperature is not None:
        body["temperature"] = temperature
    # 🔴 2026-12-02：**加 `seed`** ✗ —— `temperature=0` **不够** ✗
    #   实测（`determinism_test.py` 回执）：同一 `snap`、同一 prompt、
    #     `temperature=0` 连跑两次：
    #       · 归因：199 字 vs 204 字，**完全不同**
    #       · 裁判：**「强烈减仓」vs「减仓」** ← 评级都变了 ✗
    #   根因：`deepseek-flash` 是**推理模型**（有 `reasoning_content`）✗
    #     ⇒ 推理模型的思维链采样**不受 `temperature` 控制** ✗
    #   ⇒ 加 `seed`（DeepSeek 支持，相同 seed + 相同 prompt ⇒ 尽量相同输出）✓
    #   ⚠️ DeepSeek 文档说 `seed` 是 **best effort**，不保证 100% 一致 ✗
    #      ⇒ 小差异（措辞）可能仍有，但**评级这种离散结论应该稳定** ✓
    if seed is not None:
        body["seed"] = seed
    if proxy:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    else:
        opener = urllib.request.build_opener()
    last = None
    for i in range(retries):
        # 🔴 2026-12-01：第 2 次起**不带 `temperature`** ✗
        #   防某些推理模型拒收该字段（400 invalid parameter）✗
        _b = dict(body)
        if i > 0:
            # 某些推理模型**同时拒收** `temperature` 和 `seed` ✗
            # ⇒ 第 2 次重试把两个都去掉（保证至少能出结果）✓
            _b.pop("temperature", None)
            _b.pop("seed", None)
        req = urllib.request.Request(
            url, data=json.dumps(_b).encode(),
            headers={"Authorization": f"Bearer {key}",
                     "Content-Type": "application/json"},
            method="POST",
        )
        try:
            resp = json.loads(opener.open(req, timeout=timeout).read())
            msg = resp["choices"][0]["message"]
            # 推理模型：content 为空时回退 reasoning_content
            # 🔴 2026-11-09 实测：`deepseek-flash` 是推理模型 ✗ —— 裁判段
            #    `max_tokens=400` 被**思维链**吃光 ⇒ `content` 为空 ⇒ 回退到
            #    `reasoning_content` ⇒ 简报里印出一大段「我需要按约束输出三行…」✗
            #    ⇒ 需要**确定格式**的调用方（裁判）显式关闭回退 ✓
            out = msg.get("content") or ""
            if not out.strip() and reasoning_fallback:
                out = msg.get("reasoning_content") or ""
            if out.strip():
                # 🔴 2026-11-10 实测：`explainer.file_mutation.header/entry`
                #    这类**伪键名**又出现了 ✗ —— 之前在 `build_brief_sections`
                #    里剥，但那只覆盖飞书富文本一条路径 ✗
                #    ⇒ 挪到 `_chat` 出口，所有调用方（含 markdown / 盘中归因）都干净 ✓
                return _strip_llm_artifacts(out)
            last = "空响应"
        except Exception as e:
            last = e
            if i < retries - 1:
                import time
                time.sleep(8)
    raise RuntimeError(f"调用失败({retries}次): {last}")


def stage_sentiment(hermes_key, snap):
    """Hermes(GLM) 情绪/新闻面分析"""
    # 🔴 2026-11-10 简报瘦身 P2：500 → **300 字** ✗
    #    实测 500 字那份里有大量重复（「名义86.2%对目标58.3%，缺口27.9点」出现三次）
    #    ⇒ 压到 300 字，并要求**不许复述**同一组数字 ✓
    system = ("你是资深美股情绪分析师。基于给定的市场数据快照，用中文输出"
              "**不超过 300 字**的情绪面分析（超了会被截断）："
              "① 情绪定性（1-2 句）② 仓位拥挤度（1-2 句）③ 催化方向（1 句）。"
              "只做分析，不给交易指令。"
              "【硬性约束】同一组数字**只许出现一次** ✗；"
              "禁止复述「目标仓位 vs 实际仓位」的缺口超过一次 ✗。"
              # 🔴 2026-11-10：占比**不许自己算** ✗ —— 已连续 4 次算错
              #    （41/38/78、40/38/近八成，实际 36.3/34.6/70.9）
              "【数字纪律】快照里标了「**直接引用**」的占比、敞口、集中度，"
              "**必须原样引用** ✗ 禁止自己乘除重算 ✗；"
              "若某个数字快照里没有，就**不写这个数字** ✓。"
              # 🔴 2026-12-01：**只准提持仓符号** ✗
              #   实测（11-30 那份）：情绪面写「半导体订单指引看 **SOXL**」
              #     「利率压制…**黄金矿业**」✗
              #   而 `SOXL` / `GDXU` 都在**监控池**，**不是持仓** ✗
              #   简报开头已明写「守猪待兔是**监控池·非持仓**」⇒ 情绪面违反 ✗
              #   根因：`snapshot_text` 里**确实有**守猪待兔段（含 8 个符号）
              #     ⇒ 模型读到就当成持仓在分析 ✗
              #   ⇒ 加**硬约束**：提到非持仓符号即判违规 ✓
              "【标的纪律】**只准提「持仓明细」里的符号** ✗；"
              "「守猪待兔 / 监控池」里的符号（如 SOXL、GDXU、TQQQ、"
              "UPRO、FAS、TMF、TNA 等）**一律不得在正文出现** ✗ ——"
              "它们**不是持仓**，据此谈催化/风险即**判违规** ✓；"
              "若某个催化只影响监控池标的，**直接不写** ✓。")
    user = f"以下是今日市场快照：\n{snapshot_text(snap)}\n\n请输出情绪面分析。"
    _u, _m = agent_route("sentiment")
    # 🔴 2026-12-02：`max_tokens` 800 → **500** ✗
    #   实测（`determinism_test.py`）：情绪面两次都 `timed out`（120s × 2）
    #     ⇒ 单次调用 >120s ⇒ 拖死整个测试（303s 里 240s 是它）✗
    #   `300 字`中文 ≈ 450 token ⇒ **500 够用**，且能减少生成时间 ✓
    return _chat(_u, hermes_key, _m, system, user,
                 max_tokens=500)


# ---------------------------------------------------------------- LLM 输出校验与降级（2026-10-07 修复）
# 背景：NIM 云端 deepseek 在长 prompt 下偶发「prompt 回显 / 思考过程当作正文」，
# 导致简报出现 "We need answer in Chinese..."、"Hmm if crypto NAV includes BTC?" 等脏内容。
# 修复策略：**校验失败即降级**，宁可显示"生成失败"也不污染简报。

_PREAMBLE_HITS = ["we need answer", "我们需要回答用户", "你的全部输出只能是",
                  "请直接输出", "以下是今日", "直接输出最终分析正文",
                  "你是量化交易系统", "你是投研裁判"]
_THINKING_HITS = ["need calculate", "hmm if", "let's sum", "need infer",
                  "need interpret", "maybe scores", "need attribute",
                  "need calculate exposures", "need not give instructions"]


def _clean_attribution(text):
    """归因输出清洗：命中 prompt 回显/思考特征 → 返回 None（降级）。"""
    if not text or len(text.strip()) < 80:
        return None
    t = text.strip()
    low = t.lower()
    if any(m in low for m in _PREAMBLE_HITS) or any(m in low for m in _THINKING_HITS):
        return None
    return t


def _validate_judge(text):
    """裁判输出校验：必须为三行格式（评级: …/理由: …/风险: …）。不匹配 → None。"""
    import re
    if not text:
        return None
    # 🔴 2026-11-09 实测（22:07 简报）：旧实现只查「文中出现过 评级/理由/风险」✗
    #    ⇒ 模型输出的**思维链**里恰好有「评级：强烈减仓？」「理由必须…」「风险1条」
    #    就被判为合格 ✗ ⇒ 简报印出一整段推理过程 ✗
    #    ⇒ 改为**逐行行首**匹配 + 评级值必须**恰好**是五个枚举之一 ✓
    got = {}
    for ln in str(text).splitlines():
        m = re.match(r"^\s*(评级|理由|风险)\s*[:：]\s*(.+?)\s*$", ln)
        if m and m.group(1) not in got:
            got[m.group(1)] = m.group(2)
    if set(got) != {"评级", "理由", "风险"}:
        return None
    if not re.match(r"^(强烈减仓|减仓|持有|加仓|强烈加仓)$", got["评级"]):
        return None
    return "评级: %s\n理由: %s\n风险: %s" % (got["评级"], got["理由"], got["风险"])


def _kb_context(query, n=3):
    """可选引用知识库观点（L3.5 闭环增强）：kb_search 结构化检索 → 观点参考文本。

    非 LLM 判决：仅作归因参考上下文，逐条标注来源（YouTube 知识库）；
    检索失败/库空返回空串，不阻塞主流程。
    """
    try:
        from scripts import kb_search
        rows = kb_search.search_results(query, n=n)
    except Exception as e:
        print("[kb_context] 知识库检索失败（按无引用处理）: %s" % e, file=sys.stderr)
        return ""
    if not rows:
        return ""
    lines = ["【知识库观点参考（YouTube 交易频道字幕，仅参考不构成信号）】"]
    for r in rows[:n]:
        lines.append("- 来源 %s《%s》（%s，相关度 %.3f）：%s"
                     % (r["channel"], r["title"], r["date"], r["score"],
                        r["snippet"][:200].replace("\n", " ")))
    return "\n".join(lines) + "\n\n"


def stage_attribution(nim_key, snap, kb=None):
    """Harness 后端模型(deepseek-v4.1-flash via NVIDIA NIM) 深度归因

    kb: 可选检索问题（L3.5）——注入知识库观点作参考上下文，不改判决链。
    """
    system = (
        # 🔴 2026-11-11 瘦身 P3（用户要求）：800 → 500 → **400 字** ✓
        #    三轮实测：800 字要求写出 1100+；500 字要求写出 750~1100 ✗
        #    原因：① 每只标的写成了「整句 + 因果链」✗
        #          ② 风险点写成 3 大段（每段 100+ 字）✗
        #          ③ 模型爱加 `**粗体**` 和「持仓归因分析（日期）」标题 ✗
        #    ⇒ 这次给**可执行的字数配额** ✓（总量拆到每个元素）
        "你是量化交易系统的深度归因分析师。基于持仓与盈亏数据，"
        "用中文输出结构化归因（**总长严格不超过 400 字** ✗）："
        "① 逐标的归因：每个标的**一行、不超过 40 字**，只写「什么驱动 + 杠杆放大」✗ "
        "不要因果链、不要复述成本价/浮亏比例（前文已有）✗"
        # 🔴 2026-11-13 用户要求：**区分「当日涨跌」与「累计浮盈亏」** ✓
        #    暴露过程：BTC 累计浮盈 +10.08%（正），但当日实际跌 6% ✗
        #    上一版归因写「BTC：币价反弹，放大上行收益」✗
        #    ⇒ 用「反弹」这种**当日方向词**描述**累计**结果 ⇒ 读者以为今天涨 ✗
        #    ⇒ 持仓明细里已给「当日涨跌=±X%」，**必须据此判断当日方向** ✓
        #      累计浮盈亏（浮盈亏字段）只用于描述「套牢深度」，不用于判断涨跌 ✓
        "**当日方向必须看「当日涨跌」字段** ✓ —— 该字段为负就说「当日下跌」，"
        "为正才说「当日上涨/反弹」✗ **禁止**用「反弹/回升/走强」这类当日方向词"
        "去描述「累计浮盈亏为正」这件事 ✗（两者是不同维度："
        "BTC 可以累计浮盈 +10% 而当日跌 6% ✗）"
        # 🔴 2026-11-12 用户要求：**风险点格式统一** ✓
        #    实测上一版输出 `风险点： 一、xxx` + 裸的 `二、` `三、`
        #    ⇒ 前缀只挂第一条，后两条裸编号 ⇒ 视觉割裂 ✗
        #    ⇒ 统一成：`风险点：` 单独一行，三条各以 `· ` 开头，**不写编号** ✓
        "② 组合风险点：`风险点：` **单独一行**，然后**最多 3 条**，"
        "每条以 `· ` 开头、**一句话**（≤50 字）✓ "
        "**禁止**用「一、二、三」「①②③」「1. 2. 3.」这类编号 ✗"
        "「仓位合理性」的结论**并入风险点**，不单独成节 ✗"
        "只做归因分析，不给交易指令。"
        "**禁止**：markdown 粗体 `**` ✗、小标题（如「持仓归因分析」）✗、"
        # 🔴 2026-11-12 用户要求：**删掉总述前言** ✓
        #    实测上一版开头多一句
        #    `亏损集中于个股类高杠杆ETF，唯一正贡献来自BTC现货杠杆。`
        #    紧接着每只标的又各说一遍 ⇒ 纯冗余（~25 字）✗
        #    ⇒ **直接从第一只标的开始**，不写任何总述/引言 ✓
        "**总述句/前言**（如「亏损集中于…」「组合整体…」）✗ —— "
        "**直接从第一只标的开始写** ✓、"
        "复述前文数字（目标仓位/名义仓位/回撤/贪恐指数/集中度）✗、"
        # 🔴 2026-11-12 实测：模型写 `有效名义敞口已近八成六` ✗
        #    这是把 85.8% 换成口语说法 ⇒ **仍然是在复述前文数字** ✗
        #    只是绕过了「禁止复述数字」的字面约束 ⇒ 必须显式封死 ✓
        "**口语化数字**（「近九成」「约七成」「八成六」「三分之二」等）✗ —— "
        "同样属于复述仓位，风险点只写**因果与结构**，不写比例 ✓。"
        "直接输出最终分析正文，不要输出思考过程。\n\n"
        # 🔴 2026-10-31 用户裁定：**禁止线性折算** ✗
        # 杠杆 ETF 的累计收益是**逐日复利**的：
        #   ETF累计 = ∏(1 + L×r_i)  ≠  1 + L×Σr_i
        # 震荡市里 ETF 跌幅 **大于** 标的跌幅×L（volatility decay）
        # ⇒ 用「ETF跌幅 ÷ 杠杆倍数」反推标的跌幅会**系统性低估** ✗
        # （实测：AXTX -82.75% 被折算成「标的仅跌41.4%」✗ 实际更深）
        # 🔴 2026-10-31 用户裁定：把「无流水不得推断减仓」写死 ✗
        # 实测错误：模型说「YINN 占股票端 33.7% 却只贡献 7.3% 亏损，
        # 说明它是**减仓后的残余仓位**」✗ —— 因果倒置 ✗
        # 真相：YINN 权重从成本口径 21.3% 涨到市值口径 33.7%，
        # 是因为它**跌得最少**（-16% vs AXTX -83%），不是被减过 ✗
        "【硬性约束】快照**只有当前持仓，没有买卖流水** ✗ ⇒ "
        "**禁止推断**某标的「是否减过仓 / 是减仓后的残余仓位 / 曾经加过仓」✗。"
        "权重占比的变化只能归因于**涨跌幅差异**（跌得少的标的占比自然上升）✓。\n"
        "【硬性约束】谈仓位超配时必须用「**有效名义敞口**」（已含杠杆倍数），"
        "不要只用名义仓位 —— 名义仓位会被 2~3 倍杠杆掩盖 ✗。\n"
        "【硬性约束】禁止用「ETF 跌幅 ÷ 杠杆倍数」反推标的跌幅 ✗。"
        "杠杆 ETF 是逐日复利，震荡市有 volatility decay ⇒ 该折算会"
        "**系统性低估**标的真实跌幅。需要描述标的时，只说"
        "「标的期间下跌，杠杆放大且叠加复利损耗」，**不要给出具体折算数字**。"
        "同理禁止把「ETF 累计涨幅 ÷ 杠杆」当作标的涨幅。"
    )
    kb_txt = _kb_context(kb) if kb else ""
    user = f"{kb_txt}以下是今日持仓快照：\n{snapshot_text(snap)}\n\n请输出深度归因分析。"
    try:
        _u, _m = agent_route("attribution")
        out = _chat(_u, nim_key, _m, system, user,
                    max_tokens=4096, proxy=PROXY, timeout=120, retries=2)
        clean = _clean_attribution(out)
        if clean is None:
            # 疑似 prompt 回显/思考 → 重试一次（NIM 偶发）
            _u, _m = agent_route("attribution")
            out = _chat(_u, nim_key, _m, system, user,
                        max_tokens=4096, proxy=PROXY, timeout=120, retries=1)
            clean = _clean_attribution(out)
        return clean
    except Exception as e:
        # G-4：LLM 失败与"输出被清洗判定为空"原本不可区分 ⇒ 记一行原因。
        print("[stage_attribution] 归因失败（按无数据处理）: %s" % e,
              file=sys.stderr)
        return None


def stage_judge(nim_key, snap, sentiment, attribution):
    """裁判汇总——NVIDIA NIM(deepseek-v4.1-flash) 云端裁决。
    历史教训：本地 qwen2.5-coder:3b 在裁判任务上倾向输出
    tool_call/sessions_yield 等 JSON 工具格式而非纯文本裁决，
    已弃用本地模型，统一走 NIM 云端（与深度归因同通道）。
    2026-10-07 加固：**校验三行格式，不匹配重试一次，仍失败则降级提示**。"""
    # 压缩快照：只保留关键行，控制输入长度
    lines = [f"系统贪恐指数 {snap['fg']['fg_index']} [{snap['fg']['zone']}] 目标仓位 {snap['fg']['target_position']} 回撤 {snap['fg']['drawdown']}"]
    # 🔴 2026-11-27：**裁判用的是这份 compact，不是 `snapshot_text`** ✗
    #   实测：在 `snapshot_text` 首行加的「只把持仓明细当持仓」约束
    #     **管不到裁判** ⇒ 裁判仍写「SOXL、GDXU、TQQQ…三倍杠杆ETF普遍深亏」✗
    #   根因：① 这里把「守猪待兔」和「持仓」混排、无标注 ✗
    #         ② system prompt 还要求「必须点名**全部浮亏持仓**」✗
    #         ⇒ 两者叠加 ⇒ AI 把 8 只监控池全当成了持仓 ✓
    _held = {str(r.get("symbol") or "").replace("-USDT", "")
             for r in (snap.get("positions") or [])}
    if snap.get("shoutu"):
        _in = [k for k in snap["shoutu"] if k in _held]
        # 🔴 2026-12-02：**裁判也按簇分组** ✗
        #   裁判 prompt 要求「点名全部浮亏持仓」⇒ 8 只平铺会被当成 8 个持仓 ✗
        #   分组 + 「池级按簇等权」⇒ 明确告诉它「这是一个因子的 5 个读数」✓
        _grp_c, _agg_c = shoutu_grouped(snap["shoutu"])
        lines.append(
            "守猪待兔（**监控池·非持仓**，%d 只里只有 %s 在持仓）"
            % (len(snap["shoutu"]),
               " / ".join(_in) if _in else "**无**"))
        lines.append(_grp_c)
        if _agg_c:
            lines.append("  ⇒ 池级（按簇等权）%+.1f ｜ 8只简单平均 %+.1f"
                         % (_agg_c[0], _agg_c[1]))
    lines.append("**持仓明细**（只有这些是持仓）:")
    for r in snap["positions"]:
        lines.append(f"  {r['symbol']} 盈亏{r['pnl_pct']}%")
    compact = "\n".join(lines)
    # 报告截断到各 600 字
    sent_short = (sentiment or "（无）")[:600]
    attr_short = (attribution or "（无）")[:600]
    system = ("你是投研裁判。你的全部输出只能是如下三行纯文本，"
              "禁止输出JSON、代码块、Markdown标记或任何工具调用格式：\n"
              "评级: (强烈减仓|减仓|持有|加仓|强烈加仓)\n"
              "理由: (1-2句)\n"
              "风险: (1条)\n"
              # 🔴 2026-11-02 实测：裁判说「优先砍 GDXU、CRCG 和 CONL」✗
              # 而 AXTX 浮亏 -82%、占亏损 40.5%、按「浮亏×杠杆」排第一 ✗
              # ⇒ 它因为「AXTX 权重已缩到 6%」就跳过了 ✗
              # ⇒ 强制覆盖全部浮亏持仓，按「浮亏深度 × 杠杆倍数」点名 ✓
              "【硬性约束】「理由」里**必须点名全部浮亏持仓**，"
              "按「浮亏深度 × 杠杆倍数」从大到小排列 ✗ "
              "**禁止**因「该标的权重已经很小 / 剩余市值不大」而跳过 ✗ "
              "（权重小恰恰是深亏的结果，不是可以忽略的理由 ✗）\n"
              # 🔴 2026-11-27 补：**必须界定「持仓」的范围** ✗
              #   上一条「全部浮亏持仓」被 AI 理解成「守猪待兔里的 8 只」✗
              #   ⇒ 明确：只算「**持仓明细**」段里的，监控池一律不算 ✓
              "【范围界定】「持仓」**只指「持仓明细」段里列出的标的** ✗；"
              "「守猪待兔」是**监控池**（情绪指标），**不是持仓** ⇒ "
              "**不得**把它们写进「理由」的排序里，也不得建议减仓 ✓")
    user = (f"数据:\n{compact}\n\n情绪分析:\n{sent_short}\n\n归因分析:\n{attr_short}\n\n"
            "请直接输出三行裁决文本。")
    try:
        _u, _m = agent_route("judge")
        # 🔴 `max_tokens=400` 实测不够 ✗ —— 推理模型先写思维链，正文还没开始
        #    就被截断 ⇒ 提到 2000，并**关闭 reasoning 回退**（宁可降级也不印思考过程）
        # 🔴 2026-11-11 实测（11-10 简报）：**2000 仍不够** ✗ —— 回执是
        #    `裁判调用失败（DeepSeek（deepseek-flash））：调用失败(1次): 空响应`
        #    原因是 `reasoning_fallback=False` + 思维链吃光 2000 个 token
        #    ⇒ `content` 为空且不许回退 ⇒ 直接报「空响应」✗
        #    ⇒ `max_tokens` 提到 **4000**（归因段 4096 一直够用 ✓）
        #    ⇒ `retries` 1 → **2**（第一次空响应后重试一次 ✓）
        _JUDGE_TOKENS = 4000
        out = _chat(_u, nim_key, _m, system, user,
                    max_tokens=_JUDGE_TOKENS, proxy=PROXY, timeout=120,
                    retries=2, reasoning_fallback=False)
        v = _validate_judge(out)
        if v is None:
            _u, _m = agent_route("judge")
            out = _chat(_u, nim_key, _m, system, user,
                        max_tokens=_JUDGE_TOKENS, proxy=PROXY, timeout=120,
                        retries=2, reasoning_fallback=False)
            v = _validate_judge(out)
        if v is None:
            return "（裁判未按三行格式输出，本次以归因/风控结论为准。）"
        return v
    except Exception as e:
        # 2026-10-31：不再硬编码「NIM」✗ —— 通道可能已换成 DeepSeek / 本地 ✓
        return (f"裁判调用失败（{_llm_tag(NIM_URL, NIM_MODEL)}）：{e}，"
                "本次以归因结论为准。")


# ---------------------------------------------------------------- 新闻抓取（Google News RSS，免 key）
def _rss_titles(url, limit, timeout=20):
    """拉取 RSS 返回标题列表；失败返回 []。"""
    import xml.etree.ElementTree as ET
    import html
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    opener.addheaders = [("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)")]
    try:
        data = opener.open(url, timeout=timeout).read().decode("utf-8", "ignore")
        root = ET.fromstring(data)
        titles = []
        for item in root.iter("item"):
            t = item.findtext("title")
            if t:
                t = html.unescape(t).strip()
                if t and t not in titles:
                    titles.append(t)
            if len(titles) >= limit:
                break
        return titles
    except Exception as e:
        # G-4：RSS 取不到标题是**可接受的降级**，但静默会让"源挂了"看起来
        # 像"今天没新闻"。
        print("[_rss_titles] 取标题失败（按空列表处理）: %s" % e, file=sys.stderr)
        return []


def _rss_sources(query, ticker=None):
    """按优先级给出**候选 RSS 地址** ✓（2026-11-09 用户要求加备用源）。

    🔴 背景：22:07 简报「市场快讯（新闻源不可用）」✗ ——
       主源是富途 OpenAPI（依赖 OpenD ✗ 当天 OpenD 挂了 ✗），
       兜底只有 Google News RSS 一家 ✗ ⇒ 两个都挂就全空 ✗
       ⇒ 加 Bing News + Yahoo Finance 两个免 key 源 ✓
    """
    q = urllib.parse.quote(query)
    urls = [
        "https://news.google.com/rss/search?q=%s&hl=en-US&gl=US&ceid=US:en" % q,
        "https://www.bing.com/news/search?q=%s&format=RSS&setlang=en" % q,
    ]
    if ticker:
        urls.append("https://feeds.finance.yahoo.com/rss/2.0/headline?s=%s"
                    "&region=US&lang=en-US" % urllib.parse.quote(ticker))
    return urls


def _rss_titles_any(urls, limit, timeout=15):
    """依次尝试多个源，**第一个有结果的**胜出 ⇒ 全失败返回 `[]` ✓。"""
    for u in urls:
        t = _rss_titles(u, limit, timeout=timeout)
        if t:
            return t
    return []


@contextmanager
def _alarm(seconds, msg="timeout"):
    """POSIX `SIGALRM` 硬超时 ⇒ 超时抛 `TimeoutError` ✓（2026-11-10）。

    🔴 为什么必须加：OpenD 进入**无限重连循环**时，futu 的
       `OpenQuoteContext()` / `get_search_news()` **永不返回** ✗
       实测 `rerun_brief` 因此 **超时 1200 秒** ✗（`t-20261110-094008`）
       ⇒ 整条 daily 链的新闻段被它拖死 ✗
    ⚠️ 只在主线程可用；非 POSIX（Windows）静默跳过 ✓
    """
    try:
        import signal
    except ImportError:                       # pragma: no cover
        yield
        return
    if not hasattr(signal, "SIGALRM"):
        yield
        return
    # 🔴 2026-11-11 真因（4 轮 BTC/GDXU/AXTX 新闻消失）：`fetch_news` 跑在
    #    `main()` 的 **daemon 线程**里（见 `_worker`），而 `signal.signal()`
    #    只能在主线程调用 ⇒ 这里抛 `ValueError: signal only works in main thread`
    #    ⇒ 富途段整个 `try` 被 `except Exception` 吞掉 ⇒ 富途结果**全丢** ✗
    #    ⇒ 只剩 gnews，而 gnews 对 BTC 常返回 Robinhood 预测市场（噪音）✗
    #    非主线程直接跳过超时机制 ✓（外层有 `STAGE_TIMEOUT` daemon 线程兜底）
    import threading
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def _h(signum, frame):
        raise TimeoutError(msg)

    old = signal.signal(signal.SIGALRM, _h)
    signal.alarm(int(seconds))
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


#: 🔴 2026-11-11 用户要求：**新闻相关性强校验** ✓
#: 实测事故（11-10 简报）：
#:   `YINN: Under a trading plan, Grab Holdings (GRAB) officer sells
#:    38,000 shares at $3.21 each. - Stock Titan` ✗
#:     —— Grab 是东南亚打车公司，与 YINN（富时中国 3×）**毫无关系** ✗
#:   `BTC: BTC price on Nov 11, 2026 at 4am EST Prediction Market - Robinhood` ✗
#:     —— 是预测市场页面，不是新闻 ✗
#: 根因：Google News / 富途都是**全文模糊匹配**（标题/正文里出现过该词就算命中 ✗）
#: ⇒ 判据改成「**标题**必须含标的词」✓
#:
#: 第二层（用户明确要求）：杠杆 ETF 还要认**正股** ✓
#:   YINN→FXI(富时中国)、CONL→COIN、CRCG→CRCL、AXTX→AXTI、GDXU→金矿
#:   ⇒ 正股新闻也算「相关」（读者关心的是底层标的发生了什么）✓
_NEWS_RELEVANCE = {
    "YINN": ("YINN", "FXI", "China", "Chinese", "中概", "中国", "富时"),
    "GDXU": ("GDXU", "GDX", "GDXJ", "gold miner", "gold", "金矿", "黄金"),
    "CRCG": ("CRCG", "CRCL", "Circle"),
    "CONL": ("CONL", "COIN", "Coinbase"),
    "AXTX": ("AXTX", "AXTI"),
    "BTC":  ("BTC", "Bitcoin", "比特币"),
    "ETH":  ("ETH", "Ethereum", "以太坊"),
}


def _news_terms(sym):
    """标的 → 相关性关键词元组 ✓（代码 + **正股** + 中英别名）。

    正股从 `fg_system.config.SIGNAL_UNDERLYING_MAP` 取 ✓（已有权威映射，不另写一份 ✗）
    ⚠️ `GDXU_UND` 这类**合成列**（GDX+GDXJ 加权指数）不是可检索代码 ⇒ 跳过 ✓
    """
    s = str(sym or "").replace("-USDT", "").upper()
    terms = list(_NEWS_RELEVANCE.get(s) or ())
    if not terms:
        terms = [s]
    try:
        from fg_system import config as _cfg
        und = _cfg.SIGNAL_UNDERLYING_MAP.get(s)
        if und and not str(und).endswith("_UND"):
            terms.append(str(und))
    except Exception:                     # noqa: BLE001
        pass
    return tuple(dict.fromkeys(x for x in terms if x))


def _news_relevant(sym, title):
    """标题是否**真的**与该标的有关 ✓（强校验，2026-11-11）。

    判据：标题必须含 `_news_terms(sym)` 里**至少一个**词 ✓
    ⚠️ ASCII 词用「两侧不是字母数字」当词边界（防 `CONL` 命中 `ONL`）✗
       —— 不能用 `\\b`：`「SOXS、CONL和NVDX」` 里 CONL 两侧都是中文，`\\b` 不成立 ✗
    ⚠️ 中文词不加边界（`\\b` 对 CJK 不生效）✓
    """
    t = str(title or "")
    if not t:
        return False
    for w in _news_terms(sym):
        if w.isascii():
            if re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(w),
                         t, re.I):
                return True
        elif w in t:
            return True
    return False


def _news_date_note(ntxt, data_date):
    """快讯标题的**日期口径**校验 ⇒ 返回要追加的脚注（无需追加时返回 ""）✓。

    🔴 2026-12-08 实测：简报数据日写 `2026-12-07（美东）`，
      而快讯标题是「**12月8日**收盘：美股三大股指收低」✗
      ⇒ 看着像矛盾，其实**不是** ✓
        富途 `GetSearchNews` 返回**北京当天**的新闻，
        而「12月8日收盘」讲的就是**美东 12-07 收盘**
        （北京 12-08 凌晨收盘）✓
      ⇒ 读者会以为是错 ⇒ **显式说明口径** ✓

    判据：
      · 标题里**没有**日期 ⇒ 不加（白占篇幅）✓
      · 标题日期 **> 北京今天** ⇒ **不可能**，判为异常并警告 ✗
      · 其余 ⇒ 加「口径说明」脚注 ✓
    """
    _nd = str(data_date or "")[:10]
    if not _nd or not ntxt:
        return ""
    _dm = re.findall(r"(\d{1,2})月(\d{1,2})日", ntxt)
    if not _dm:
        return ""
    try:
        import datetime as _dt              # 项目约定：函数内局部导入 ✓
        _bjt = (_dt.datetime.now(_dt.timezone.utc)
                + _dt.timedelta(hours=8)).date()
    except Exception:                       # noqa: BLE001
        return ""
    # ⚠️ **两类异常要分开报** ✗ —— 混在一起会给出**错误的原因** ✗
    #   实测：`13月40日` 被归进「晚于今天」⇒ 文案说错 ✗
    _bad_fmt = []                           # 日期**不合法**（如 13月40日）
    _bad_fut = []                           # 日期**晚于今天**（不可能）
    for _m, _d in set(_dm):
        try:
            _t = _dt.date(_bjt.year, int(_m), int(_d))
        except ValueError:
            _bad_fmt.append("%s月%s日" % (_m, _d))
            continue
        if _t > _bjt:
            _bad_fut.append("%s月%s日" % (_m, _d))
    if _bad_fmt or _bad_fut:
        _why = []
        if _bad_fmt:
            _why.append("%s **不是合法日期**" % "、".join(sorted(_bad_fmt)))
        if _bad_fut:
            _why.append("%s **晚于今天**（北京 %s）"
                        % ("、".join(sorted(_bad_fut)), _bjt.isoformat()))
        return ("\n\n⚠️ **快讯日期异常**：%s ⇒ 新闻源日期可能有误 ✗"
                % "；".join(_why))
    return ("\n\nℹ️ 快讯标题里的日期是**新闻源口径（北京）**；"
            "数据日 %s 是**美东收盘日** ⇒ 标题比它晚 1 天属**正常** ✓" % _nd)


def fetch_news(snap):
    """大盘 + 持仓标的相关新闻。
    主源: 富途 OpenAPI GetSearchNews(本地 OpenD, 中文资讯, 无需代理)
    兜底: Google News RSS(免 key, 走 7890 代理)。全部失败时为空 dict。"""
    out = {}
    # --- 富途主源（**只查有持仓的标的 + 并发**）---
    # 🔴 2026-11-11 用户要求：只查持仓 + 并发 ✓
    #    之前是 **7 次串行**调用（1 大盘 + 6 标的），45 秒不够 ✗
    #    ⇒ 超时 ⇒ 整个 try 块被 except 吞掉 ⇒ 富途结果**全丢** ✗
    #      （`news_diag` 证明富途对「比特币」能返回 6 条优质中文新闻 ✓）
    #    改动三点：
    #      ① 只查 `qty > 0` 的标的（空仓不查，省时间）✓
    #      ② 大盘 + 标的**并发**（线程池 4）✓
    #      ③ 整体 90 秒闸门保留，但**已完成的结果立即落 `out`** ⇒
    #         即使后面某只卡住，前面的也不会白跑 ✓
    #    ⚠️ futu SDK 的 `get_search_news` 是请求-响应（按 request id 配对），
    #       多线程共享同一个 `OpenQuoteContext` 是安全的 ✓
    try:
        from futu import OpenQuoteContext
        import concurrent.futures as _cf

        def _fetch_one(_q, _sym, _kw):
            """单个标的：查 → 相关性过滤 ⇒ `(sym, 标题列表, 失败原因)` ✓"""
            _ret, _data = _q.get_search_news(_kw, max_count=4)
            if _ret != 0 or not len(_data):
                return _sym, [], "ret=%s n=%s" % (
                    _ret, 0 if _data is None else len(_data))
            _all = [str(t).strip() for t in _data["title"].tolist()]
            # 🔴 2026-11-11 修回归：`_market` **不是标的**，不能走 `_news_relevant` ✗
            #    （`_news_terms("_market")` 只有 `_MARKET` 自己 ⇒ 全被滤掉 ✗）
            #    大盘的实体校验在外层用 `_MKT_ENTS` 做 ✓
            if _sym == "_market":
                return _sym, _all, "" if _all else "空"
            # 🔴 2026-11-12 `news_diag(CRCG)` 实测真因：富途段**只做相关性过滤、
            #    不做噪音过滤** ✗ ⇒ 富途返回「反向拆分期权代码：CRCG」这种公告时
            #    它通过了相关性（含 CRCG）⇒ `out["CRCG"]` 被占位 ✗
            #    ⇒ 下面 gnews 分支 `if sym in out: continue` **直接跳过** ✗
            #    ⇒ 真新闻（Seeking Alpha 那条）永远补不进来 ✗
            #    ⇒ 富途这里也过一遍 `_news_is_noise` ✓
            #      全被滤掉 ⇒ `out` 不设该标的 ⇒ gnews 正常兜底 ✓
            _kept = [t for t in _all
                     if not _news_is_noise(t) and _news_relevant(_sym, t)]
            if not _kept:
                return _sym, [], "全部不含标的词（原 %d 条）" % len(_data)
            return _sym, _kept[:2], ""

        with _alarm(90, "futu 新闻抓取超时（OpenD 疑似重连循环）"):
            q = OpenQuoteContext(host="127.0.0.1", port=11111)
            # ① 只取**有持仓**的标的 ✓
            _held = []
            for r in snap["positions"]:
                _s = str(r.get("symbol") or "").replace("-USDT", "")
                try:
                    _qty = float(r.get("qty") or 0)
                except (TypeError, ValueError):
                    _qty = 0.0
                if _s and _qty > 0:
                    _held.append(_s)
            print("[news] 富途并发查询 %d 个持仓标的：%s"
                  % (len(_held), "、".join(_held) or "(无)"))

            # ② 大盘 + 标的并发 ✓
            _jobs = [("_market", "美股")] + [
                (s, {"BTC": "比特币", "ETH": "以太坊"}.get(s, s)) for s in _held
            ]
            _pool = _cf.ThreadPoolExecutor(max_workers=4)
            _futs = {_pool.submit(_fetch_one, q, s, k): (s, k)
                     for s, k in _jobs}
            for _f in _cf.as_completed(_futs):
                _s, _k = _futs[_f]
                try:
                    _sym2, _titles, _why = _f.result(timeout=1)
                except Exception as _e2:      # noqa: BLE001
                    print("[news] 富途 %s 失败: %s" % (_s, str(_e2)[:100]))
                    continue
                if _s == "_market":
                    # 🔴 2026-11-02 实测：`"US stock market"` 返回的是**港股**新闻 ✗
                    # ⇒ 中文检索 + 实体过滤（标题须含美股相关词）✓
                    _MKT_ENTS = ("美股", "标普", "S&P", "纳斯达克", "纳指",
                                 "道指", "三大股", "费半", "美国", "美债")
                    _m = [t for t in _titles if any(e in t for e in _MKT_ENTS)]
                    if _m:
                        out["_market"] = _m[:3]
                    else:
                        print("[news] 富途大盘无有效标题（原 %d 条）"
                              % len(_titles))
                elif _titles:
                    out[_sym2] = _titles
                else:
                    # 🔴 富途返回空也要**留痕** ✗ —— 否则简报少几组没人知道为什么
                    print("[news] 富途无结果：%s（kw=%s, %s）"
                          % (_s, _k, _why))
            _pool.shutdown(wait=False)
            q.close()
    except Exception as e:
        print("富途新闻源不可用:", e)

    # --- Google News 兜底（补富途缺失的区） ---
    gnews = {}
    if not out.get("_market"):
        t = _rss_titles_any(_rss_sources("US stock market today", "^GSPC"), 4)
        # 🔴 2026-11-11：大盘也加**实体校验** ✓ —— 和富途分支同一套词表
        _MK = ("S&P", "SPX", "Nasdaq", "Dow", "stock market", "stocks",
               "美股", "标普", "纳指", "道指", "三大股", "费半", "美债", "CPI",
               "Fed", "inflation", "Wall Street")
        _m = [x for x in (t or [])
              if any(k.lower() in str(x).lower() for k in _MK)]
        if _m:
            gnews["_market"] = _m[:2]
    for r in snap["positions"]:
        sym = r["symbol"].replace("-USDT", "")
        if sym in out:
            continue
        # 🔴 2026-11-11 用户要求：**杠杆 ETF 的检索词要带正股** ✓
        #    `CONL` → `CONL COIN stock`、`YINN` → `YINN FXI stock`
        #    ⇒ Google News 同时返回 ETF 与底层个股的报道 ✓
        #    （读者关心的是「底层发生了什么」，而不只是 ETF 自己）
        _und = ""
        try:
            from fg_system import config as _cfg2
            _u2 = _cfg2.SIGNAL_UNDERLYING_MAP.get(sym)
            if _u2 and not str(_u2).endswith("_UND"):
                _und = str(_u2)
        except Exception:                 # noqa: BLE001
            _und = ""
        if sym in ("BTC", "ETH"):
            q = {"BTC": "bitcoin price", "ETH": "ethereum price"}[sym]
        elif _und:
            q = "%s %s stock" % (sym, _und)
        else:
            q = "%s stock" % sym
        # 加密标的用中文/英文查询词即可（Yahoo 的 `s=` 要股票代码，加密不传 ✓）
        tick = None if sym in ("BTC", "ETH") else sym
        # 多取几条（4）给过滤留余量 ✓ —— 强校验会淘汰一批 ✗
        t = _rss_titles_any(_rss_sources(q, tick), 4)
        # 🔴 2026-11-11 **强校验**：标题必须含标的词或正股词 ✗
        #    否则 `YINN → Grab Holdings`、`BTC → Robinhood 预测市场` 这类混进来 ✗
        _t = [x for x in (t or []) if _news_relevant(sym, x)]
        if _t:
            gnews[sym] = _t[:2]
        elif t:
            print("[news] gnews %s 检索结果全部无关，已过滤 ✗（原 %d 条：%s）"
                  % (sym, len(t), " | ".join(str(x)[:40] for x in t[:2])))
    # 富途完全失败时整体用 gnews；否则仅补缺失
    if not out:
        out = gnews
    else:
        for k, v in gnews.items():
            out.setdefault(k, v)
    # 🔴 2026-10-31 实测：某天简报的「市场快讯」从 6 组缩到 3 组 ✗
    # （CRCG/CONL/AXTX/BTC 全没了），但**没有任何提示** ✗
    # ⇒ 打一行覆盖情况 ✓ —— 让「缩水」在日志里可见，不用靠数行数发现 ✗
    want = [str(r.get("symbol") or "").replace("-USDT", "")
            for r in (snap.get("positions") or [])]
    miss = [s for s in want if s and s not in out]
    print("[news] 覆盖 %d/%d 标的%s；大盘%s"
          % (len(want) - len(miss), len(want),
             ("，缺 " + "、".join(miss)) if miss else "",
             "有" if out.get("_market") else "**无** ✗"))
    return out


#: 🔴 2026-11-11 瘦身 P3：**模板标题过滤器** ✓
#: 实测 11-10 简报的「市场快讯」7 条里有 5 条是纯噪音：
#:   `AXTX: Tradr 2X Long AXTI Daily ETF Latest Stock Price, Analysis, News...`
#:   `MicroSectors Gold Miners 3X Leveraged ETNs (GDXU) Stock Price, News, Quote & History`
#:   `CONL290119P00013000 Interactive Stock Chart | CONL Jan 2029 13.000 put Stock`
#:   `(GDXU) Long Term Investment Analysis (GDXU:CA)`
#:   `$Leverage Shares 2X Long CRCL Daily ETF (CRCG.US)$$Leverage Shares...$ - Moomoo`
#: ⇒ 这些是**行情页标题**，不是新闻 ✗ 零信息量 ✗
#: 判据：命中下列任一模式即视为噪音 ✓
_NEWS_NOISE_RE = re.compile(
    # ⚠️ 这里原来写 `r"(Stock Price,? News,? Quote"` —— 开头的 `(` 靠**末尾**那个
    #    `)` 闭合（2026-11-13 我删末尾 `)` 修 bug 时把它弄成落单括号 ⇒ re.error）✗
    #    ⇒ 改成**无分组**写法 ✓（不需要捕获，用非捕获组或直接去掉 `(`）
    r"Stock Price,? News,? Quote"           # Yahoo 行情页
    r"|Interactive Stock Chart"              # Yahoo 期权图表页
    r"|Long Term Investment Analysis"        # Stock Traders Daily 模板
    # 🔴 2026-11-11 补：`(GDXU) Trading Performance and Risk Management (GDXU:CA)`
    #    也是 Stock Traders Daily 的模板标题，上一版漏网 ✗
    r"|Trading Performance and Risk Management"
    r"|Latest Stock Price,? Analysis,? News"  # Stocktwits 行情页
    r"|Stock Price,? News,? Quote & History"
    # 🔴 2026-11-11 补：`BTC price on Nov 11, 2026 at 4am EST Prediction Market
    #    - Robinhood` ✗ —— 这是**预测市场页面**，不是新闻 ✗
    #    注意：它含 `BTC` ⇒ 相关性校验会放行 ⇒ 必须靠噪音表拦 ✓
    r"|Prediction Market"
    # 🔴 2026-11-12 用户要求：**丢弃「期权拆分代码变更」公告** ✗
    #    实测 `2倍做多AXTI ETF-Tradr：…——反向拆分 期权代码：AXTX 新代码：AXTX1`
    #    这类是**期权链代码调整**，不是标的新闻，还会让人误以为股票拆了 ✗
    r"|反向拆分|正向拆分|期权代码|新代码"
    # 🔴 2026-11-12 `news_diag(CRCG)` 实测：这两类**行情页标题**漏网 ✗
    #    `CRCG ETF Price and Chart — NASDAQ:CRCG - TradingView` ✗
    #    `CRCG 261120 14.00C (CRCG261120C14000) Stock Options Chain | Quotes` ✗
    #    ⇒ 它们含标的代码 ⇒ 相关性校验放行 ⇒ 必须靠噪音表拦 ✓
    r"|ETF Price and Chart|Options Chain|Stock Options"
    # 🔴 2026-11-13 修**真 bug**：原写法 `r"|^\$.*\$\$)"` 末尾多了个 `)` ✗
    #    实际正则是 `|^\$.*\$\$)` ⇒ 要求以 `)` 结尾 ✗
    #    ⇒ 实测 `$Leverage Shares 2X Long CRCL Daily ETF (CRCG.US)$ - Moomoo`
    #      **一直匹配不上** ✗（这轮简报里 CRCG 那条就是它漏的）
    #    ⇒ 改成两条：① `$...$ - Moomoo` ② 兜底「以 Moomoo 结尾」✓
    r"|^\$.*\$\s*-\s*Moomoo"
    r"|-\s*Moomoo\s*$"
    # 🔴 2026-11-13 用户要求：**过滤基金月报类公告** ✗
    #    实测 `BTC: MBC比特币,MBC比特币－U月报表开放式集体投资计划的每月变动确认 2026年10月` ✗
    #    这类是**基金定期披露**（月报/份额变动），不是市场新闻 ✗
    #    且标题常带重复的公司名（`MBC比特币,MBC比特币－U`）⇒ 可读性也差 ✗
    r"|月报表|每月变动确认|集体投资计划|份额变动"
    # 🔴 2026-12-02：**大盘快讯里的栏目型/排行榜型噪音** ✗
    #   实测（12-01 那份）4 条里 3 条与持仓无关：
    #     `美股ETF速递 | 2倍做多BE ETF-Tradr交投活跃，今日涨幅最高，上涨35.65%`
    #     `美股盘后追踪 | Gitlab现涨17%`
    #   根因：大盘过滤用 `_MKT_ENTS`（含「美股」）⇒ **任何「美股XXX」栏目都放行** ✗
    #   ⚠️ 不能直接去掉「美股」—— 那样「美股11月惨遭过山车式动荡」
    #     （**有价值**的大盘综述）也会被滤掉 ✗
    #   ⇒ 改用**噪音模式**精准拦截三类：
    #     ① 栏目型：`ETF速递` / `盘后追踪` / `盘中追踪`
    #     ② 排行榜型：`涨幅最高` / `领涨` / `领跌`
    #     ③ 个股行情型：`现涨17%` / `上涨35.65%`（纯涨跌幅播报）
    #   ⚠️ 第 ③ 类要求「数字 + %」⇒ 不会误伤「上涨空间」这类表述 ✓
    r"|ETF速递|盘后追踪|盘中追踪|ETF快讯"
    r"|涨幅最高|涨幅居前|领涨|领跌"
    # 🔴 2026-12-04：**补「大涨/暴涨 XX%」** ✗
    #   实测（12-03 那份）漏网：`美股收盘：三大股指涨跌不一 Quantum X大涨108%` ✗
    #   它不含「涨幅最高」「现涨」「上涨 X%」⇒ 原有 ③ 全部漏过 ✗
    #   ⇒ 补 `大涨|暴涨|飙升` + 数字 + `%` ✓
    #   ⚠️ **不加「大跌」** —— 暴跌类标题通常有实质信息（如「比特币一度重上6.1万」）✗
    r"|现涨\s*\d|上涨\s*\d+\.\d+\s*%|下跌\s*\d+\.\d+\s*%"
    r"|(?:大涨|暴涨|飙升)\s*\d+(?:\.\d+)?\s*%"
    , re.I)


#: 🔴 2026-11-12 用户要求：**剥掉媒体标签前缀** ✓
#: 实测 `· 原创 美股AI绝地反击，A股光模块逼空，反弹持续性如何？` ✗
#:   `原创` 是媒体（格隆汇/财联社等）的栏目标签，不是新闻内容 ✗
#: ⇒ 只剥**开头**的标签词 + 可选冒号/空格，不动正文 ✓
#: ⚠️ 保守起见只列**确定的栏目标签**，不含「快讯」（可能是正文一部分）✗
_NEWS_TAG_RE = re.compile(
    r"^\s*(?:原创|独家|重磅|突发|转载|编译)\s*[:：!！?？]?\s*")


def _news_is_noise(title):
    """模板标题 / 行情页标题 ⇒ True（简报里不该出现）✓"""
    t = str(title or "").strip()
    if not t:
        return True
    if _NEWS_NOISE_RE.search(t):
        return True
    # 纯符号/纯代码型（如 `CONL270115C00072000 Interactive Stock Chart`）
    if len(re.sub(r"[^A-Za-z\u4e00-\u9fff]", "", t)) < 8:
        return True
    return False


#: 🔴 2026-12-02：**快讯量化解读** ✗
#   起因：快讯「CoinShares 预测 2027 年 BTC 达 **$60,000-$90,000**」
#     而 BTC 成本 **62,500** ⇒ **预测下限低于成本 4%** ✗
#     简报只列出标题，**没算这个对比** ⇒ 读者看到 90k 只想到「有机会涨」✗
#   ⇒ 只对**持仓标的**的分区做，且只处理含「预测/目标」的标题 ✓
#     ⚠️ 大盘区**不做** —— 那里的数字（油价、点位）与持仓成本无关 ✗
_NEWS_TARGET_WORDS = ("预测", "目标", "将达", "上看", "看至", "有望", "预计")
#: 价格数字：含千分位逗号，或 4 位以上整数 ✓
#   ⚠️ 「2.4 亿」「180 万」这类**不带逗号且不足 4 位**的不会被抓 ⇒ 天然避开 ✓
_NEWS_PRICE_RE = re.compile(
    r"\$?\s*(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{4,}(?:\.\d+)?)")
#: 🔴 2026-12-02：**时间维度** ✗
#   事故：「CoinShares 预测 **2027 年** BTC 达 $60,000-$90,000」
#     简报只写 `相对成本 -4.0% ~ +44.0%` ⇒ **没有时间** ✗
#     读者按「一年」理解 `+44%`，实际要等到 2027 年（约 1 年+）✗
#   ⇒ 更极端的例子：若快讯说「2030 年达 90k」，同样写 `+44%`，
#     但**年化只有 9.5%** ⇒ 读者完全看不出来 ✗
#   ⇒ 从标题提取目标年份，补「年化」✓
_NEWS_YEAR_RE = re.compile(r"(20\d{2})\s*年")
_NEWS_REL_YEARS = (("明年", 1), ("后年", 2))


def _years_ahead(title):
    """从标题推断「目标年份距今几年」✓ 找不到返回 None（不猜）。"""
    import datetime as _dt
    now = _dt.date.today()
    t = str(title)
    m = _NEWS_YEAR_RE.search(t)
    if m:
        d = int(m.group(1)) - now.year
        return d if d > 0 else None
    for k, v in _NEWS_REL_YEARS:
        if k in t:
            return v
    return None


def news_insights(news, snap):
    """快讯**量化解读**：把新闻里的目标价与持仓成本对比 ✓ 返回行列表。"""
    if not news or not snap.get("positions"):
        return []
    cost, px = {}, {}
    for r in snap["positions"]:
        s = str(r.get("symbol") or "").replace("-USDT", "").upper()
        if r.get("cost"):
            cost[s] = float(r["cost"])
        if r.get("last_close"):
            px[s] = float(r["last_close"])
    out = []
    for sym, titles in (news or {}).items():
        if sym == "_market" or sym.upper() not in cost:
            continue
        s = sym.upper()
        c, p = cost[s], px.get(s)
        if not c or not p:
            continue
        for t in (titles or []):
            if not any(w in str(t) for w in _NEWS_TARGET_WORDS):
                continue
            nums = []
            for m in _NEWS_PRICE_RE.finditer(str(t)):
                try:
                    v = float(m.group(1).replace(",", ""))
                except ValueError:
                    continue
                # ⚠️ 量级过滤：只留 0.2x ~ 5x 现价的（防把「2.4 亿」「180 万」当价格）
                if 0.2 * p <= v <= 5 * p:
                    nums.append(v)
            if not nums:
                continue
            lo, hi = min(nums), max(nums)
            flag = "（**下限低于成本** ✗）" if lo < c else ""
            # 🔴 2026-12-02：**补年化** ✗ —— 见 `_NEWS_YEAR_RE` 的注释
            #   `(目标价/成本)^(1/年数) - 1` ⇒ 把「到 2027 年 +44%」
            #   换算成「年化 +44%」（1 年）或「年化 +9.5%」（4 年）✓
            _yrs = _years_ahead(t)
            _ann = ""
            if _yrs and _yrs >= 2:
                # ⚠️ 只在 **≥2 年**时显示年化 ✓
                #   1 年时「年化」等于「总收益」⇒ 显示是**冗余**（实测重复）✗
                _rl = (lo / c) ** (1.0 / _yrs) - 1
                _rh = (hi / c) ** (1.0 / _yrs) - 1
                _ann = ("｜**年化**（%d 年）%+.1f%% ~ %+.1f%%"
                        % (_yrs, _rl * 100, _rh * 100))
            elif not _yrs:
                _ann = "｜⚠️ 快讯未标时间 ⇒ **未年化**"
            # ⚠️ 单一目标价时**不写区间**（实测 `+44.0% ~ +44.0%` 冗余 ✗）
            if abs(hi - lo) < 1e-9:
                _rng = "**%+.1f%%**" % ((lo / c - 1) * 100)
                _px = format(lo, ",.0f")
            else:
                _rng = "**%+.1f%% ~ %+.1f%%**" % ((lo / c - 1) * 100,
                                                 (hi / c - 1) * 100)
                _px = "%s ~ %s" % (format(lo, ",.0f"), format(hi, ",.0f"))
            out.append("· %s：快讯提到 %s ⇒ 相对成本 %s %s%s%s"
                       % (s, _px, format(c, ",.0f"), _rng, _ann, flag))
    return out


def news_text(news):
    """简报用新闻文本：市场区 + 标的分区 ✓。

    🔴 2026-11-11 瘦身 P3（用户要求）：
       ① **过滤模板标题**（`_news_is_noise`）—— 7 条里 5 条是行情页 ✗
       ② **跨标的去重**（同一标题被多个标的分区抓到 ⇒ 只留一次）✓
       ③ 某标的**过滤后没剩** ⇒ **整行不输出**（不留空的 `SYM:` 头 ✗）
       预计省 300~400 字 ✓
    """
    if not news:
        return "（新闻源不可用或为空）"
    lines = []
    seen = set()
    dropped = 0

    def _key(t):
        """去重键：去掉标点/空白后的小写前 60 字 ✓"""
        return re.sub(r"\W+", "", str(t).lower())[:60]

    if news.get("_market"):
        kept_market = []
        for t in news["_market"]:
            if _news_is_noise(t):
                dropped += 1
                continue
            k = _key(t)
            if k in seen:
                continue
            seen.add(k)
            kept_market.append(t)
            if len(kept_market) >= 2:      # 大盘最多 2 条 ✓
                break
        if kept_market:
            lines.append("大盘快讯:")
            for t in kept_market:
                # 剥「原创」等媒体标签前缀 ✓（2026-11-12 用户要求）
                lines.append("· " + _NEWS_TAG_RE.sub("", t)[:150])

    for sym, titles in news.items():
        if sym == "_market":
            continue
        kept = []
        for t in titles:
            if _news_is_noise(t):
                dropped += 1
                continue
            # 🔴 2026-11-11 **展示层再校一次相关性** ✓（双保险）
            #    `fetch_news` 抓取时已过滤，但 `news` 可能来自缓存/旧数据 ✗
            #    实测：11-10 简报的 `YINN: Grab Holdings officer sells 38,000 shares`
            #    就是绕过了抓取层过滤直接进展示层的 ✗
            if not _news_relevant(sym, t):
                dropped += 1
                continue
            k = _key(t)
            if k in seen:
                continue
            seen.add(k)
            kept.append(t)
            break                          # 每标的只要 1 条 ✓
        if not kept:
            continue                       # ← 过滤后没剩 ⇒ 整行不输出 ✓
        lines.append(sym + ":")
        lines.append("· " + _NEWS_TAG_RE.sub("", kept[0])[:120])

    if dropped >= 3:                       # 过滤得多才提示（少量不占行 ✓）
        lines.append("（已过滤 %d 条行情页/模板标题）" % dropped)
    return "\n".join(lines) if lines else "（无有效新闻）"


# ---------------------------------------------------------------- 简报与推送
def _prev_snapshot(cur_date):
    """读 `positions.csv`，返回 `{symbol: (date, price, qty)}` —— 当前快照日**之前**最后一条 ✓

    🔴 2026-11-12 用户要求：**单日价格波动 >30% 时打印市值对照** ✓
       用途：区分「真实波动」和「拆分/合并」——
         拆分/合并 ⇒ 股数反向变、价格反向变、**市值不变** ✓
         真实波动   ⇒ 股数不变、市值同向同幅变 ✓
       （2026-11-12 我把 AXTX +42% 误判成反向拆分，用户用这个方法纠正）
    """
    import csv as _csv
    p = DATA / "positions.csv"
    if not p.exists():
        return {}
    best = {}
    try:
        with open(p, encoding="utf-8") as fh:
            for row in _csv.DictReader(fh):
                d = str(row.get("date") or "").strip()
                s = str(row.get("symbol") or "").strip()
                # 只要**严格早于**当前快照日的记录 ✓（同日多条取最后）
                if not d or not s or (cur_date and d >= str(cur_date)):
                    continue
                try:
                    px = float(row.get("price") or 0)
                    qty = float(row.get("qty") or 0)
                except (TypeError, ValueError):
                    continue
                if s not in best or d >= best[s][0]:
                    best[s] = (d, px, qty)
    except OSError:
        return {}
    return best


def build_snapshot_lines(snap):
    """简报用紧凑快照行（区别于喂给 LLM 的完整 snapshot_text）。"""
    out = []
    _prev = _prev_snapshot(snap.get("date"))
    if snap.get("fg"):
        f = snap["fg"]
        # 2026-10-29：目标仓位打**百分比** ✗ —— 原来直接打 float，
        # 简报里出现 `0.4708333333333333` ✗
        out.append(f"系统贪恐指数 {f['fg_index']} [{f['zone']}] · 目标仓位 {float(f['target_position']):.1%} · 回撤 {f['drawdown']:.2%} · 熔断{'已触发' if f['circuit_breaker'] else '未触发'}")
        # 🔴 2026-11-20：**绝对水平**与相对分位并列 ✓
        #    `fg_index` 只答「相对过去三年排第几」✗（滚动分位决定）
        #    ⇒ 补一条绝对口径，答「绝对风险高不高」✓
        if f.get("fg_index_abs") is not None:
            out.append(f"绝对水平 {f['fg_index_abs']}（固定阈值口径："
                       f"VIX/期限结构/广度，**不是**滚动分位）")
    if snap.get("shoutu"):
        # 全量展示（修复 2026-10-07 审查发现的 [:6] 静默截断：UPRO/YINN 被隐藏）
        items = list(snap["shoutu"].items())
        pairs = " / ".join(f"{k} {v}" for k, v in items[:8])
        if len(items) > 8:
            pairs += " …"  # 超过 8 个标的时显式标注省略
        # 🔴 2026-11-18 用户要求：加口径说明 ✓
        #    背景：`-99.0` 这种写法**极易被读成「跌了 99%」** ✗
        #    实际是守猪待兔系统的**贪恐系数**（-100~+100）✓
        #      负 = 恐慌（买入区，≤ buy_line）· 正 = 贪婪（卖出区，≥ sell_line）
        #      分界 ±60（见 `attribution_check.py` 的档位判断）
        # 🔴 2026-11-26：① **日期改成数据日** ✓ ② **声明监控池** ✓
        #   ① 原来写 `shoutu_date`（本地 06:30 抓取日，比数据日晚一天）✗
        #      ⇒ 简报里守猪待兔标 11-26、六因子标 11-25，读者以为前者更新 ✗
        #   ② 原来不说明「这 8 只是监控池」⇒ AI 把它当成了浮亏持仓 ✗
        _held2 = {str(r.get("symbol") or "").replace("-USDT", "")
                  for r in (snap.get("positions") or [])}
        _in2 = [k for k in snap["shoutu"] if k in _held2]
        # 🔴 2026-12-02：**按簇分组 + 池级按簇等权** ✗
        #   原来 8 只平铺一行 ⇒ 读者以为「8 个独立信号都恐慌」✗
        #   实测只有 3~4 个独立因子（美股多头簇 5 只相关 0.55~0.93）✗
        #   ⇒ 分组显示（不丢数值，且能看出簇内一致性）+ 池级合成 ✓
        _grp, _agg = shoutu_grouped(snap["shoutu"])
        out.append(
            "守猪待兔(%s)〔**监控池·非持仓**；%d 只里只有 %s 在持仓〕"
            % (snap.get("index_date") or snap.get("date"),
               len(snap["shoutu"]),
               " / ".join(_in2) if _in2 else "**无**"))
        out.append(_grp)
        if _agg:
            out.append(
                "  ⇒ 池级（**按簇等权**）**%+.1f** ｜ 若 8 只简单平均则 %+.1f"
                "（差值来自「美股多头」被数了 5 遍）"
                % (_agg[0], _agg[1]))
        out.append("（守猪待兔系数 -100~+100：负=恐慌/买入区，正=贪婪/卖出区，"
                   "**≠ 涨跌幅**）")
    out.append("持仓:")
    for r in snap["positions"]:
        # 2026-10-29：统一 2 位小数 ✗ —— 原来直接打 pandas float，
        # 同一列里 `-869.78` 和 `-1276.8` 混着出现 ✗
        pnl = ("%.2f (%.2f%%)" % (r["pnl"], r["pnl_pct"])
               if r["pnl"] is not None else "无行情")
        flag = "🔺" if (r["pnl"] or 0) > 0 else ("🔻" if (r["pnl"] or 0) < 0 else "▪️")
        # 🔴 2026-11-12：**单日价格波动 >30% ⇒ 加市值对照** ✓
        #    读者（和模型）看到「现价 +42%」会误判成反弹，也可能误判成拆分 ✗
        #    市值同向同幅 ⇒ 真实波动 ✓；市值不动而价格变 ⇒ 拆分/合并 ✓
        _note = ""
        _pv = _prev.get(r["symbol"])
        if _pv and _pv[1] and r.get("last_close"):
            _px_now = float(r["last_close"])
            _dpx = (_px_now / _pv[1] - 1) * 100
            if abs(_dpx) > 30:
                _mv_now = float(r.get("qty") or 0) * _px_now
                _mv_prev = _pv[2] * _pv[1]
                _dmv = ((_mv_now / _mv_prev - 1) * 100) if _mv_prev else 0.0
                _why = ("市值同步 ⇒ 真实波动" if abs(_dpx - _dmv) < 15
                        else "市值背离 ⇒ 拆分/合并")
                _note = ("\n  ↳ 较 %s 价格 %+.0f%%、市值 %+.0f%% ⇒ **%s**"
                         % (_pv[0], _dpx, _dmv, _why))
        # 🔴 2026-11-30：**必须标价格来源** ✗
        #   实测：11-29 与 11-30 两份简报，`YINN 现价 19.96` 两天一样、
        #     `BTC 现价 59236.75 → 59445.69` 却变了 ✗
        #   原因（`_build_rows` 注释）：**只有 BTC 走 `realtime_state` 实时价**，
        #     美股标的走 `positions.csv` 快照价 ✗
        #   ⇒ 口径不同是**有意设计**（OKX 有常驻服务、美股只在 05:30 快照）✓
        #   ⇒ 但 `px_source` 字段**算了 6 处却从没渲染** ✗ ⇒ 读者看不出差异 ✗
        #   ⇒ 在现价后标出来，让「实时 vs 快照」自证 ✓
        _psrc = r.get("px_source")
        _psrc_tag = ("（%s）" % _psrc) if _psrc else ""
        # 🔴 2026-12-02：**实时价只作参考** ✗
        #   方案 A 后主口径全用快照 ⇒ 实时价不参与 mv/pnl ✗
        #   但完全不给会丢信息 ⇒ 单独一行标「不参与计算」✓
        _rt_ref = r.get("rt_ref")
        _rt_note = ("\n  ↳ 实时参考 %s（**不参与计算**）" % _rt_ref) if _rt_ref else ""
        out.append(f"{flag} {r['symbol']} {r['name']} · 成本 {r['cost']} · 现价 {r['last_close'] or '—'}{_psrc_tag} · 浮盈亏 {pnl}{_note}{_rt_note}")
    # 🔴 2026-12-14：**FIFO 总盈亏必须也进正文** ✗✗✗
    #   事故：`fix_1211bj` 我只在 `snapshot_text`（**喂 LLM 的**）里加了 FIFO 行 ✗
    #     而正文走的是**本函数** `build_snapshot_lines` ✗
    #     ⇒ 12-14 的简报**看不到 FIFO 行** ✗（用户报的）
    #   ⚠️ 这**正是** 2026-10-31 用户裁定过的事（见下面 2234 行的注释）：
    #     「原来只在 `snapshot_text` 里给，正文看不到」✗
    #     ⇒ **同一个坑，我踩了第二次** ✗
    #   ⇒ 教训：`invest_research.py` 有**两个**渲染函数
    #     · `snapshot_text(snap)`（959 行）⇒ **只喂 AI**
    #     · **`build_snapshot_lines(snap)`（本函数）⇒ 飞书正文** ✓
    #     ⇒ 任何「要显示给用户」的改动**必须改本函数** ✗
    #   ⚠️ **不含手续费** —— `trade_log.csv` 没有 `fee` 列 ✓
    #     必须在文案里写明，否则会拿去和 OKX 界面的「已实现盈亏」比 ✗
    _fifo = snap.get("crypto_fifo") or {}
    for _ccy, _v in sorted(_fifo.items()):
        _rz, _uz, _tt = (_v.get("realized"), _v.get("unrealized"),
                         _v.get("total"))
        _avg = _v.get("avg_cost")
        _avg_txt = ("（FIFO 均价 %.2f）" % _avg) if _avg else ""
        if _tt is None:
            out.append(
                "· %s 总盈亏（FIFO 口径，**不含手续费**）："
                "已实现 %+.2f ｜ 未实现 **算不出**（流水不足）"
                % (_ccy, _rz or 0.0))
            continue
        out.append(
            "· %s 总盈亏（FIFO 口径，**不含手续费**）%s："
            "已实现 **%+.2f** + 未实现 **%+.2f** = **%+.2f**"
            % (_ccy, _avg_txt, _rz, _uz, _tt))
        _nopx = _v.get("no_px_dates") or []
        if _nopx:
            out.append("  ↳ 其中 %s 的记录**无成交价** ⇒ 只扣数量、不计盈亏"
                       % "、".join(_nopx))
    out.append(f"账户净值: " + " / ".join(f"{k} {v}" for k, v in (snap.get('accounts') or {}).items()))
    # 🔴 2026-10-31 用户裁定：**账户明细进简报正文** ✓ ——
    # 原来只在 `snapshot_text`（喂 LLM 的）里给，正文看不到 ✗
    # ⇒ 「加密净值 2,742 vs BTC 市值 2,318，差 425」一直没解释 ✗
    # 现在正文直接给「证券 / 现金」拆分，差额一眼可见 ✓
    ad = snap.get("accounts_detail") or {}
    if ad:
        parts = []
        for k, v in ad.items():
            seg = "%s 净值%.0f" % (k, v["net_value"])
            # 🔴 2026-11-02 实测：crypto 账户的 `securities_mv` 是**空** ✗
            # （`accounts.csv` 里该列留空，只有 `cash` 有值 ✗）
            # 原逻辑「securities_mv 非空才显示」⇒ **整段明细被跳过** ✗
            # （简报只出现 `crypto 净值2792`，看不到现金 ✗）
            # ⇒ 改成「任一项有值就显示」，缺的那项打 `—` ✓
            # 🔴 2026-11-02 用户裁定：**crypto 不显示「证券/现金」** ✗ ——
            # 「证券市值」对加密账户是**概念错配** ✗（只有币和负债 ✗）
            # 且 OKX 的 `details[]` 给净头寸，BTC 借 USDT 买的被负债抵消 ✗
            # ⇒ 改成一句「含借币负债」✓（比硬凑数字对 ✓）
            _mv, _cash = v.get("securities_mv"), v.get("cash")
            if k == "crypto":
                # 🔴 2026-12-04：**从 note 读负债状态** ✗
                #   原来硬编码「含借币负债，净值≈USDT 余额」⇒
                #     12-03 借币已还清（`isoEq=0`、USDT cashBal 为正），
                #     简报仍说「含借币负债」⇒ 读者以为还欠钱 ✗
                #   ⇒ `sync_positions.py` 改成条件文案后，这里**照抄**，
                #     不再自己猜 ✓（判据在数据源，不在显示层）
                _n = str(v.get("note") or "")
                if "含借币负债" in _n:
                    seg += "（**含借币负债**）"
                elif "无负债" in _n:
                    seg += "（**无负债**）"
                else:
                    # 旧快照没这句 ⇒ 不承诺有无负债 ✓
                    seg += "（负债状态见 note）"
                # 🔴 2026-12-07：**拆开「币 / 现金」** ✗
                #   事故（12-04 快照）：`crypto 净值1983（无负债，净值=各币种市值合计）`
                #     ⇒ 读者会以为 1983 **全是现金** ✗
                #     实际是 USDT 1264 + BTC 719（0.014988 个）✗
                #     ⇒ 「有效敞口 8572 / 杠杆 1.11」**少算了那 719** ✗
                #   根因：净值是「币市值 + 现金」的合计，但只报合计 ✗
                #   ⇒ 拆成「币 X / 现金 Y」，币再逐只列 **成本→现价** ✓
                # 🔴 2026-12-08：**`UNATTR` 占位行要分开处理** ✗
                #   `sync_positions.py` 在「crypto 行缺失」时会补一行
                #     `symbol=UNATTR`、`qty=0`、`mv=缺口`（防止净值等式断裂）✓
                #   ⚠️ 2026-12-09 更新：`UNATTR` **已在 `build_snapshot` 里
                #     分离出去**（不进 `snap["positions"]`）✓
                #     ⇒ 这里**不需要再过滤** ✓
                #     ⇒ 「币 X」合计 = 真实持仓 + `snap["unattr_mv"]` ✓
                _cp = [r for r in (snap.get("positions") or [])
                       if str(r.get("account")) == "crypto"]
                _cmv = sum(float(r.get("mv") or 0) for r in _cp)
                _unattr = float(snap.get("unattr_mv") or 0)
                _cmv_all = _cmv + _unattr
                _ccash = v.get("cash")
                seg += "；**币%.0f** / 现金%s" % (
                    _cmv_all, "—" if _ccash is None else "%.0f" % _ccash)
                # 🔴 2026-12-07：**标出「净值 ≠ 币 + 现金」的缺口** ✗
                #   事故（12-04 快照）：显示 `净值1983（无负债）；币0 / 现金1264`
                #     ⇒ **1983 ≠ 0 + 1264**，差 719 没着落 ✗
                #     而 719 正好是 BTC（0.014988 × ~47160）✗
                #   根因：`positions.csv` 那天**缺 BTC 行**
                #     （`sync_positions.py` 的提前 return bug，12-07 才修）
                #   ⇒ 缺口 > 净值 1% 时**显式标出** ⇒ 读者一眼看出「有仓位没归因」✓
                #   ⚠️ 不猜缺的是哪只 —— 只报金额 ✓
                #   ⚠️ **现金未知（None）时不校验** ✗ —— 实测会误报
                #     （`cash=None` 被当 0 ⇒ 缺口 = 净值 − 币 ⇒ 凭空多出 1276）✗
                _cnet = float(v.get("net_value") or 0)
                if _ccash is not None:
                    _cgap = _cnet - _cmv - float(_ccash)
                    if abs(_cgap) > max(1.0, 0.01 * abs(_cnet)):
                        seg += "｜⚠️ **未归因%.0f**（持仓缺行）" % _cgap
            elif _mv is not None or _cash is not None:
                seg += "（证券%s / 现金%s）" % (
                    "—" if _mv is None else "%.0f" % _mv,
                    "—" if _cash is None else "%.0f" % _cash)
            parts.append(seg)
        out.append("账户明细: " + " · ".join(parts))
        # 🔴 2026-12-07：**逐币明细单独一行** ✗
        #   上面是 `" · ".join(parts)` ⇒ 塞换行会破坏拼接 ✗
        #   ⇒ 单独一行，只列 crypto 的币，带 **成本→现价** ✓
        #   ⚠️ 现货余额的 `cost` 就是现价（`upl=0` 反推不出成本）
        #     ⇒ 显示 `成本=现价` 是**诚实的**（确实不知道）✓
        # 🔴 2026-12-08：**逐币列表排除 `UNATTR`** ✗
        #   `UNATTR` 是 `sync_positions` 补的占位行（`qty=0`、`price=0`）✓
        #   ⇒ 若列出来会显示 `UNATTR 0个 成本?→现价?（市值1426）` ✗ 难看且无用
        #   ⇒ 只列**真实币种** ✓
        #   ⚠️ 但「币 X」合计仍含 `UNATTR`（见上 `_cmv_all`）✓
        #      否则净值等式又对不上 ✗
        _cp_list = [r for r in (snap.get("positions") or [])
                    if str(r.get("account")) == "crypto"
                    and str(r.get("symbol") or "").upper() != "UNATTR"]
        if _cp_list:
            _bits = []
            for r in _cp_list:
                _c = r.get("cost")
                _p = r.get("last_close")
                _bits.append(
                    "%s %.6g个 成本%s→现价%s（市值%.0f）"
                    % (r.get("symbol"), float(r.get("qty") or 0),
                       "?" if not _c else "%.2f" % float(_c),
                       "?" if not _p else "%.2f" % float(_p),
                       float(r.get("mv") or 0)))
            out.append("  · crypto 持仓: " + " ｜ ".join(_bits))
    # 有效名义敞口（含杠杆）✓ —— 名义仓位会被杠杆倍数掩盖 ✗
    eff = snap.get("eff_exposure")
    if eff:
        out.append("有效敞口: %s" % eff)
    return "\n".join(out)


def _stress_section(snap):
    """🩺 压力测试节 —— 把「这个仓位能不能扛住 -50%」变成数字 ✓。

    🔴 2026-11-20 接线：`fg_system/risk_stress.py` 早就写好了
       （`stress_report` / `zero_out_answer`），但 **grep 不到任何调用** ✗
       ⇒ 用户只能看到「已经浮亏多少」，看不到「再跌会怎样」✗

    情景（全是**假设**，不是预测）：
      · 指数再跌 20% / 35% —— 按 `SHOUTU_API_PARAMS` 的 lever 传导（2x/3x）
      · 全部归零 —— 杠杆 ETF 在极端行情可归零，作为尾部上界
    预算取 **-50%**（用户 2026-11-20 明确问的那个数）。
    """
    try:
        if str(REPO) not in sys.path:
            sys.path.insert(0, str(REPO))
        from fg_system import config as _cfg
        from fg_system import risk_stress as _rs
    except Exception:                      # noqa: BLE001
        return ""
    pos = snap.get("positions") or []
    total = sum(float(v or 0) for v in (snap.get("accounts") or {}).values())
    if not pos or total <= 0:
        return ""

    holdings, lev, defaulted = {}, {}, []
    for r in pos:
        sym = str(r.get("symbol") or "")
        w = float(r.get("mv") or 0) / total
        if not sym or w <= 1e-6:
            continue
        holdings[sym] = holdings.get(sym, 0.0) + w
    for sym in holdings:
        prm = _cfg.SHOUTU_API_PARAMS.get(sym.upper())
        if prm:
            lev[sym] = float(prm[0])
        else:
            lev[sym] = 1.0
            defaulted.append(sym)

    budget = 0.50
    lines = []
    # 🔴 2026-11-20：**杠杆归零点** ✓ —— 这是比「损失百分比」更有用的信息 ✗
    #    N 倍杠杆 ETF 在标的跌 1/N 时**数学上归零**（3x ⇒ 33.3%，2x ⇒ 50%）✗
    #    原来的线性模型照算 -105%（3x × -35%）⇒ 单标的亏超 100%，
    #    物理上不可能（最多亏光）✗ ⇒ 下面用 max(shock, -1.0) 截断 ✓
    zeros = sorted((1.0 / lev[s], s) for s in holdings if lev.get(s, 1.0) > 1.0)
    if zeros:
        lines.append("· 杠杆归零点：%s" % " · ".join(
            "%s %gx ⇒ 指数跌 %.0f%% 归零"
            % (s, lev[s], p * 100) for p, s in zeros))
    for drop in (0.20, 0.35):
        rep = _rs.stress_report(
            holdings,
            shocks={s: max(-drop * lev[s], -1.0) for s in holdings},
            budget=budget)
        w = rep["by_scenario"][_rs.SCENARIO_WORST]
        if not w["symbols"]:
            continue
        # ⚠️ 字面量里的 `%` 必须写 `%%` ✗ —— 2026-11-20 实测：
        #    `"距 -50% 预算..."` 会让 `%` 后那个空格+汉字被当格式符 ⇒
        #    `ValueError: unsupported format character '?' (0x9884)` ✗
        #    （本地没发现是因为测试数据全部「击穿」，这条 else 分支没跑到 ✗）
        # ⚠️ 只有**走 `%` 运算的那一支**才需要 `%%` ✗ —— 前一分支是纯字符串，
        #    写成 `%%` 会原样输出两个百分号 ✗
        tail = ("**击穿 -50% 预算**" if w["breaches_budget"]
                else "距 -50%% 预算还有 %.0fpp"
                     % ((budget + w["total_loss"]) * 100))
        lines.append("· 指数再跌 %.0f%% ⇒ 组合净值 %.1f%%（%s）"
                     % (drop * 100, w["total_loss"] * 100, tail))
    z = _rs.stress_report(holdings, budget=budget)["by_scenario"][
        _rs.SCENARIO_ZERO]
    lines.append("· 全部归零（极端尾部）⇒ 组合净值 %.1f%%（%s）"
                 % (z["total_loss"] * 100,
                    "**击穿**" if z["breaches_budget"] else "未击穿"))
    if defaulted:
        lines.append("⚠️ 无杠杆映射、按 1x 计：%s" % " / ".join(sorted(defaulted)))
    lines.append("⚠️ 研究参考，不预测；杠杆取 `SHOUTU_API_PARAMS` 的 lever")
    return "\n".join(lines)


def risk_brief_text(snap):
    """P1 风控仓位节（简报）：逐标的风险上限 + 连亏 kill switch。

    1% 风险规则：建议市值上限 = 账户净值×1% / (2×ATR20)。
    知识库来源：RaynerTeo《Math Behind》/ Peter Brandt 风控。
    """
    lines = []
    # 2026-10-29：**只给汇总** ✓ —— 逐标的的「市值/上限」在下面「减仓操作」里
    # 已经逐条列过一次 ✗，两节重复同一批数字纯属噪音 ✗。
    pos = snap.get("positions", [])
    # 🔴 2026-11-09 用户裁定（第 4.6 条）：存量仓过渡期内**不计入** 1% 超限统计 ✗
    #    否则汇总里仍写「6/6 个标的超出上限（需减 9379）」⇒ 与减仓节自相矛盾 ✗
    legacy_syms = {r.get("symbol") for r in pos
                   if _is_legacy(r.get("symbol") or "")}
    over = [r for r in pos
            if r.get("risk_limit") and r["risk_over"]
            and r.get("symbol") not in legacy_syms]
    if over:
        lines.append("⚠ %d/%d 个标的超出 1%% 风险上限（合计需减 %.0f）—— 逐标的见「减仓操作」"
                     % (len(over), len(pos),
                        sum(r["mv"] - r["risk_limit"] for r in over)))
    elif pos and not legacy_syms:
        lines.append("✓ 全部标的未超 1%% 风险上限")
    # 🔴 2026-11-24：**显式写出三条上限的层级** ✓
    #   原来只报「超 1% 上限」，读者不知道还有「单标的 15%」「总敞口 20%」两条 ✗
    #   也不知道谁更紧 ⇒ 容易把「15%」当成实际约束 ✗
    lines.append("· 三条上限：**1% 规则**（单笔风险，最严）｜"
                 "**单标的 15%**（当前参数下永不 binding）｜"
                 "**杠杆总敞口 20%**（所有标的**合计**）")
    # 🔴 2026-11-25：**总敞口数字搬进风控段** ✓
    #   建仓计划段已整体废弃（`position_plan_brief` 恒返回 None）✗
    #   而「杠杆总敞口 $N / 上限 $M」这条原本**只在那一段出现** ✗
    #   ⇒ 不搬会随废弃段一起丢掉 ⇒ 读者看不到「超了几倍」✓
    try:
        from fg_system import position_plan as _pp
        _lev_total = sum(float(r.get("mv") or 0) for r in pos
                         if _pp.leverage_of(r.get("symbol")) > 1)
        _net = (snap.get("accounts") or {}).get("stock")
        if _net and _lev_total:
            _tcap = _net * _pp.PLAN["total_cap"]
            _x = _lev_total / _tcap if _tcap else 0
            lines.append("· 杠杆总敞口：$%.0f / 上限 $%.0f（%s）"
                         % (_lev_total, _tcap,
                            "**超 %.2f 倍** ✗" % _x if _x > 1.01
                            else "未超 ✓"))
    except Exception:                      # noqa: BLE001
        pass
    if legacy_syms:
        from fg_system import config as _cfg3
        lines.append("ℹ️ 存量仓过渡期（至 %s）：%d 个标的（%s）不适用 1%% 硬上限"
                     " ⇒ 只按贪恐系数减仓"
                     % (_cfg3.LEGACY_TRANSITION_UNTIL, len(legacy_syms),
                        "、".join(sorted(s for s in legacy_syms if s))))
    ks = snap.get("kill_switch")
    if ks:
        # 🔴 2026-11-11：**口径写清楚** ✗ —— 原来写「≥ 2%净值」，
        #    但 `pct` 的分母是 **stock_net**（股票净值），不是总净值 ✗
        #    实测 11-10：当日亏损 -1004.43 显示 -10.2%，
        #    而总净值口径是 -8.0%（12493）⇒ 读者会以为亏了 10% 总资产 ✗
        # 🔴 2026-11-11：**标注数据口径** ✗ —— 这个 `day_pnl` 来自
        #    `positions.csv` 的**当日盈亏列**，不随行情刷新 ✗
        #    实测：16:04 和 18:50 两次简报都是 `-1004.43` 一模一样 ✗
        #    读者会以为是「今天实时亏了 1004」⇒ 必须写明是快照日口径 ✓
        # `snap["date"]` 就是**持仓快照日** ✓（见上方 `2026-10-29` 那条注释）
        _pos_date = str(snap.get("date") or "").strip()
        # 🔴 2026-11-20（第 12.46 条）：分母改**期初净值** + 标注减仓滑点 ✗
        #    旧文案「(%.1f%% 股票净值)」用期末净值当分母 ⇒ 亏越多比率越被放大 ✗
        _sold = ("，**含当日减仓的执行滑点**" if ks.get("sold") else "")
        lines.append("🔴 连亏保护触发：当日亏损 %s = 期初净值 %.0f 的 **%.1f%%**%s"
                     " ≥ 2%% 阈值%s，建议停止开新仓/当日收工（Peter Brandt 风控）"
                     % (ks["day_pnl"], ks.get("prev_net") or 0, ks["pct"], _sold,
                        "（持仓快照 %s，非实时）" % _pos_date if _pos_date else ""))
    # 第 12.49 条：防抖结论（可操作 / 不可操作）—— 简报原来**看不到** ✗
    _ins = _instruction_line(snap)
    if _ins:
        lines.append(_ins)
    return "\n".join(lines) if lines else None


def _instruction_line(snap, state=None):
    """把 `throttle_ok()` 的结论搬进简报 ✓（第 12.49 条）。

    🔴 为什么需要 ✗：防抖三条（10pp 阈值 / 5 天冷却 / 单次 ≤30pp）只在
       `pipeline.instruction_card()` 里生效，而那个函数**只被 `cli.py` 调用** ✗
       ⇒ 简报展示的是**未防抖**的原始 `target_position` ✗
       ⇒ 读者会以为「目标 45%」就是今天该调到的仓位 ✗
       （实测：偏离 6pp 时策略说「不可操作」，而简报只写「目标 45%」✗）

    当前仓位 = `Σ持仓市值 / Σ账户净值`（与 `instruction_card` 同口径）✓
    拿不到 state / 仓位 / 目标 ⇒ 返回空串（不猜）✓
    """
    try:
        if str(REPO) not in sys.path:
            sys.path.insert(0, str(REPO))
        from fg_system import signal as _sig
        f = snap.get("fg") or {}
        tgt = f.get("target_position")
        total = sum(float(v or 0) for v in (snap.get("accounts") or {}).values())
        pos = snap.get("positions") or []
        if not pos or total <= 0 or tgt is None:
            return ""
        cur = sum(float(r.get("mv") or 0) for r in pos) / total
        st = state
        if st is None:
            with open(os.path.join(str(REPO), "Data", "state.json"),
                      encoding="utf-8") as fh:
                st_raw = json.load(fh)
            # `state.json` 两种形态（v1 扁平 / v2 嵌套）⇒ 统一成扁平再解析 ✓
            if "portfolio" in st_raw or "us_equity" in st_raw:
                st_raw = st_raw.get("us_equity") or st_raw.get("portfolio") or {}
            st = _sig.SignalState.from_dict(st_raw)
        ok, reason = _sig.throttle_ok(
            st, cur, float(tgt), str(f.get("date") or ""),
            extreme=bool(f.get("extreme")))
        if ok:
            adj = _sig.clip_adjustment(cur, float(tgt))
            act = "加仓" if adj > cur else "减仓"
            return ("· 指令：**可操作 → %s %.1fpp**"
                    "（当前 %.1f%% → 调整后 %.1f%%）"
                    % (act, abs(adj - cur) * 100, cur * 100, adj * 100))
        return ("· 指令：**不可操作** → %s（当前 %.1f%%，目标 %.1f%%）"
                % (reason, cur * 100, float(tgt) * 100))
    except Exception:                      # noqa: BLE001 —— 少一行比崩了强 ✓
        return ""


def _is_legacy(sym, today=None):
    """存量仓过渡期内 ⇒ True ✓（交易纪律第 4.6 条）。

    期内**跳过引擎 A**（1% 风险硬上限），只按贪恐系数决定减仓 ✗
    ⇒ 这批仓位建于系统之前，ATR 口径套不上（减完只剩 31.7% ✗）。
    """
    import datetime as _dt
    from fg_system import config as _cfg
    today = today or _dt.date.today()
    try:
        until = _dt.date.fromisoformat(_cfg.LEGACY_TRANSITION_UNTIL)
    except (TypeError, ValueError):
        return False
    return today <= until and sym in set(_cfg.LEGACY_POSITIONS or ())


def action_brief_text(snap):
    """📉 减仓操作双引擎（2026-10-07 落地，回答"按系数还是按价格减仓"）。

    - 引擎A · 价格风控（P1 1% 风险规则）：**硬敞口**。市值 > 1%风险上限
      ⇒ 必须减仓到上限（无论系数如何），保护单笔风险 ≤ 净值 1%。
    - 引擎B · 贪恐系数（系统个股系数 + 守猪待兔系数档位）：**方向信号**。
      决定买卖时机，不单独触发强制减仓。
    - 动作矩阵：
        A触发 & B贪婪(≥卖出线)   → 减仓（双触发，优先级最高）
        A触发 & B非贪婪           → 减仓至上限（仅降敞口，不追方向）
        A未触发 & B恐慌(≤买入线)  → 持有/可加（恐慌买入区且敞口合规）
        其余                      → 持有观望
    """
    from fg_system.config import shoutu_lines
    _ZONE_TXT = {0: "极恐", 1: "恐惧", 2: "中性", 3: "贪婪", 4: "极贪"}
    out = []
    for r in snap.get("positions", []):
        sym = r["symbol"]
        sym0 = sym.replace("-USDT", "")
        mv = r.get("mv"); lim = r.get("risk_limit")
        over = bool(r.get("risk_over"))
        # 守猪待兔系数与档位（引擎B 之一）
        st_val = (snap.get("shoutu") or {}).get(sym0)
        buy_line, sell_line = shoutu_lines(sym0)
        if st_val is None:
            st_desc = "守猪待兔:无系数"
        elif st_val <= buy_line:
            st_desc = "守猪待兔:%.0f 恐慌(买入区≤%.0f)" % (st_val, buy_line)
        elif st_val >= sell_line:
            st_desc = "守猪待兔:%.0f 贪婪(卖出线≥%.0f)" % (st_val, sell_line)
        else:
            st_desc = "守猪待兔:%.0f 中性" % st_val
        # 系统个股系数档位（引擎B 之二）
        sys_fg = r.get("sys_fg")
        if sys_fg is None:
            sys_desc = "系统:无系数"
        else:
            zi = _zone_int(sys_fg)
            sys_desc = "系统:%.1f %s(%s)" % (sys_fg, _ZONE_TXT.get(zi, "?"),
                                             r.get("sys_fg_note", ""))
        # 动作判定
        greedy = ((sys_fg is not None and sys_fg >= 60)
                  or (st_val is not None and st_val >= sell_line))
        fearful = (st_val is not None and st_val <= buy_line)
        legacy = _is_legacy(sym)
        if legacy:
            # 🔴 2026-11-09 用户裁定（第 4.6 条）：过渡期内**不适用引擎 A** ✗
            #    只按引擎 B（贪恐系数）定方向 ⇒ 不产生「减仓至上限」✓
            if greedy:
                act = "减仓（系数贪婪，存量仓过渡期）"
            elif fearful:
                # 🔴 2026-11-09 修正 ✗：**不能写「可加」** ✗
                #    非名单分支的「可加」前提是「敞口合规」（`over` 为假）✗
                #    而存量仓恰恰**敞口超标**（250% vs 目标 58.3%）✗
                #    ⇒ 写成「可加」会与同页「浮亏>60% 禁止加仓」直接打架 ✗
                #      （第 4.6.6 条明写「加仓侧不变」✓）
                act = "持有（恐慌买入区；加仓仍冻结）"
            else:
                act = "持有观望（存量仓过渡期）"
        elif over and greedy:
            act = "减仓（价格风控+贪婪双触发，优先级最高）"
        elif over:
            # 2026-10-29：后缀从**每条**挪到段首 ✗ —— 原来 6 条各带一遍
            # 「（仅价格风控，系数非贪婪；只降敞口不追方向）」✗
            act = "减仓至上限%.0f" % lim
        elif fearful:
            act = "持有/可加（恐慌买入区且敞口合规）"
        else:
            act = "持有观望"
        if lim is not None:
            out.append("· %s 市值%.0f/上限%.0f%s | %s | %s → %s"
                       % (sym, mv, lim,
                          "（存量仓，仅供参考）" if legacy else "",
                          sys_desc, st_desc, act))
        else:
            out.append("· %s 市值%.0f（无上限） | %s | %s → %s"
                       % (sym, mv, sys_desc, st_desc, act))
    if not out:
        return None
    # 🔴 2026-11-10 简报瘦身 P1：**没有任何标的触发减仓**时，逐标的 6 行
    #    全是「持有 / 持有观望」⇒ 纯冗余 ✗（实测占 ~660 字）⇒ 压成一行 ✓
    #    ⚠️ 判据用「行里有没有『减仓』」—— 任何超硬上限的非名单标的都会产生
    #    「减仓至上限」⇒ 有它就不折叠 ✓（不会把该减的藏起来 ✗）
    _any_reduce = any("减仓" in ln for ln in out)
    if not _any_reduce:
        _brief = []
        for _r in snap.get("positions", []):
            _s0 = str(_r.get("symbol") or "").replace("-USDT", "")
            _v = (snap.get("shoutu") or {}).get(_s0)
            _brief.append("%s(%s)" % (_s0, "—" if _v is None else "%.0f" % _v))
        out = ["· 全部**无减仓触发** ⇒ 持有观望：" + " ".join(_brief)
               # 🔴 2026-11-16 用户要求：加注「加仓线参考」✓
               #    原因：`-75` 是 `position_plan.entry_coef`（**建仓/加仓线**）✗
               #    但它在「📉 减仓操作」段里 ⇒ 读者以为「-75 是减仓阈值」✗
               #    实测 YINN 系数正好 -75.0 ⇒ 会被读成「刚好没触发减仓」✗
               #    实际减仓判断与它无关（过渡期内只看贪恐系数）✓
               + "（括号内为守猪待兔系数；-75 曾是**加仓线**，"
                 "**该规则已于 2026-11-24 废弃** ✗，且它不是减仓阈值 "
                 "—— 减仓只看价格风控 × 贪恐系数）\n"
               "· ⚠️ 名单内标的**加仓仍冻结**（第 4.6.6 条：豁免的是减仓，不是加仓）"]
    head = ("引擎A=价格风控(P1 1%规则)：市值超上限必须减到上限（硬敞口）；"
            "引擎B=贪恐系数：只定方向不动手；A+B 同时贪婪=最高减仓优先级。"
            "🟡 研究参考，实盘需人工确认。")
    # 2026-10-29：把「仅价格风控/只降敞口不追方向」的说明**提到段首说一次** ✗
    # —— 原来 6 条各带一遍同样的后缀 ✗
    if any("减仓至上限" in ln for ln in out):
        head += ("\n标注「减仓至上限」= 仅价格风控触发（系数非贪婪）⇒ 只降敞口、不追方向。")
        # 🔴 2026-11-30：**必须说明「本条金额 > 组合层调仓量」** ✗
        #   实测（11-30 简报）两个指令并存、金额差 956：
        #     · 风控段「可操作 → 减仓 19.4pp」⇒ 8230 × 19.4% = **$1597**
        #     · 本节「YINN 减仓至上限 581」⇒ 3134 − 581 = **$2553**
        #   读者按前者执行会**留下 956 的超限敞口**，而简报不再提示 ✗
        #   两个数字都对 ✗ 只是没说清「谁包含谁」✗
        #   ⇒ 显式说明：单标的硬上限更严 ⇒ **以本节为准** ✓
        head += ("\n⚠️ 本节金额**大于**「风控仓位」里的组合层调仓量"
                 "（单标的硬上限比组合阈值更严）⇒ **以本节的「减至上限」为准** ✓")
    # 🔴 2026-11-11 瘦身 P3：**本节不再重复过渡期定义** ✗（原 ~55 字 → 0）
    #    它已在【风控仓位】完整说过一次（名单 + 截止日期 + 口径）✓
    #    ⚠️ 逐标的行本身就带 `（存量仓，仅供参考）` 后缀 ✓
    #       （见上方 `out.append(... "（存量仓，仅供参考）" if legacy ...)`）
    #    ⇒ 标题行再说一遍是纯重复，删掉不丢信息 ✓
    # 🔴 2026-10-31 用户裁定：**减仓顺序要写进简报** ✗
    # 排序 = 浮亏深度 × 杠杆倍数（越大越先减）✓ 依据：
    #   ① 浮亏深 ⇒ 回本数学**指数级**恶化（-83% 要 +488%，几乎不可能）
    #   ② 杠杆高 ⇒ 日重置损耗更快（震荡市纯亏）
    #   ③ 盈利仓（BTC）⇒ 不减，不列入 ✓
    # ⚠️ 不排序的话，照「逐标的减到上限」平均减会先砍 YINN（方向最对、
    #    亏得最少）而留着 AXTX（已废）⇒ **减反了** ✗
    from fg_system import position_plan as _pp
    ranked = []
    for r in snap.get("positions", []):
        pnl = r.get("pnl_pct")
        if pnl is None or float(pnl) >= 0:
            continue
        lev = _pp.leverage_of(r.get("symbol"))
        ranked.append((abs(float(pnl)) * lev, str(r.get("symbol")),
                       float(pnl), lev))
    ranked.sort(reverse=True)
    # 🔴 2026-11-10 瘦身 P1：**没有任何标的要减**时，「减仓顺序」是纯噪音 ✗
    #    （写着「越大越先减」，而实际一个都不减 ⇒ 读者会困惑 ✗）
    if len(ranked) >= 2 and _any_reduce:
        head += ("\n**减仓顺序**（浮亏深度×杠杆倍数，越大越先减；"
                 "盈利仓不减）：%s"
                 % " > ".join("%s（%.0f%%×%dx）" % (s, p, l)
                              for _sc, s, p, l in ranked))
    # 🔴 2026-11-02 用户裁定：**ENE 超买减仓接进简报** ✓
    # 依据（`scripts/sweep_ene_ratio.py` + `backtest_ene_reduce.py`）：
    #   仓位 = 1 − pos × 0.8（ratio 扫描的「相对合适」值 ✓）
    #   ratio=0.8 是 Calmar **第一个转正**的点（+0.007）；
    #   比 1.0 好在「上涨段略胜」（2020 反弹 +199.93% vs +199.64%、
    #   2023-24 +39.26% vs +38.30%）且保留 63% 平均仓位 ✓
    # ⚠️ 只在**杠杆 ETF** 上有效 ✗ —— SPY 实测减仓是亏的
    #   （年化 13.76% → 7.46% ✗）⇒ 非杠杆标的**不参与** ✓
    # ⚠️ 只显示**触发中**的标的（pos>0.8 超买 / pos<0.2 超卖）✓
    #   中间区不显示，避免 6 行噪音 ✗
    # ⚠️ 必须放在**逐标的行之后** ✗ ——
    # 2026-11-02 实测：塞进 `head` 会让 ENE 段跑到逐标的行**前面** ✗
    # （`head + "\n" + out` 的顺序决定的 ✗）
    ene_line = _ene_reduce_line(snap)
    # 🔴 2026-11-09：ENE 只认价格通道，**不知道过渡期** ✗
    #    名单内标的动作是「持有观望」而 ENE 写「支持减仓」⇒ 同页自相矛盾 ✗
    if ene_line and any(_is_legacy(r.get("symbol") or "")
                        for r in snap.get("positions", [])):
        # 🔴 2026-11-11 瘦身 P3：压成一行（原 ~50 字 → ~28 字）✓
        ene_line += "\n⚠️ 过渡期内 ENE 仅供参考（只按系数，第 4.6 条）"
    tail = ("\n" + ene_line) if ene_line else ""
    return head + "\n" + "\n".join(out) + tail


#: ENE 减仓比例 ✓ —— **2026-11-02 用户裁定改为 1.0** ✓
#:
#: 🔴 演变过程（两轮证据，别只看第一轮 ✗）：
#:   ① 2026-11-02 首轮（`sweep_ene_ratio.py`，**平均 Calmar**）：
#:      0.8 是「平均 Calmar 第一个转正点」⇒ 定 0.8 ✓
#:   ② 同日 `factor_reduce_probe.py`（**逐标的 Calmar**，无趋势过滤）：
#:      | 标的 | B0 | r=0.7 | **r=1.0** |
#:      | SPY  | 0.40 | 0.34 | 0.30 |
#:      | YINN | -0.25 | -0.13 | **-0.11** |
#:      | GDXU | -0.15 | +0.04 | **+0.05** |
#:      | CONL | -0.41 | +0.04 | **+0.18** |
#:      | QQQ  | 0.57 | 0.61 | **0.65** |
#:      ⇒ **r=1.0 在 4/5 标的上最优且单调递增** ✓（SPY 例外，它长期上涨）
#:      ⇒ 用户裁定改 **1.0** ✓
#:   ③ 代价（已知并接受 ✗）：上涨标的少赚 —— SPY -6.3pp、QQQ -8.2pp；
#:      下跌标的大赚 —— YINN +14.9pp、GDXU +17.7pp、CONL **+54.2pp** ✓
#:      ⇒ 目标明确为「**优先降回撤**」而非「最大化收益」✓
ENE_RATIO = 1.0
#: 超买/超卖阈值 ✓（0.8 = 接近上轨；0.2 = 接近下轨）
ENE_HIGH, ENE_LOW = 0.8, 0.2


def _ene_reduce_line(snap):
    """ENE **减仓确认**提示 ✓（2026-11-02 改版）。

    🔴 为什么从「仓位建议」降级为「方向确认」✗：
      原实现给 `1 − pos×ratio` 的具体百分比，并同时显示超买/超卖两种
      状态 ✗ ⇒ 与 1% 风控**直接冲突**：
        · 1% 规则说「减仓至上限 338」（硬敞口约束）
        · ENE 说「超卖 ⇒ 可持有」（统计倾向）
      同一个标的两个相反结论 ✗ 而实测当前 5 个标的**全部超卖**
      ⇒ 整段都在劝「别减」✗ 最危险 ✗

    ⇒ 三条改法（用户裁定 2026-11-02）：
      ① **删掉「超卖 ⇒ 可持有」** —— 与风控相反且无增量信息 ✗
      ② **只留「超买 ⇒ 支持减仓」** —— 与风控**同向**，是加强信号 ✓
      ③ **不给具体仓位百分比** —— 避免和 1% 规则的限额打架 ✗

    ⚠️ 仅对**杠杆 ETF** 生效 ✗ —— SPY 等无杠杆标的实测减仓是负收益
       （年化 13.76% → 7.46% ✗），不进建议 ✓
    """
    try:
        import pandas as pd
        from fg_system.factors import ene as _ene
        from fg_system import position_plan as _pp
        p = pd.read_csv(DATA / "raw" / "prices.csv", parse_dates=["date"])
    except Exception:                     # noqa: BLE001 —— 缺数据不该拖死简报 ✓
        return None

    hits = []
    for r in snap.get("positions", []):
        sym = str(r.get("symbol") or "").replace("-USDT", "")
        if _pp.leverage_of(sym) <= 1:
            continue                      # 非杠杆 ⇒ 不参与 ✗
        try:
            pos = _ene.ene_pos(p, sym)
        except Exception:                 # noqa: BLE001
            continue
        if pos is None or pos.dropna().empty:
            continue
        v = float(pos.dropna().iloc[-1])
        if v >= ENE_HIGH:                 # 只留超买 ✓
            hits.append((sym, v))
    if not hits:
        return None
    # 全部超买 ⇒ 压成一行汇总 ✓（否则 5 行同义重复 ✗）
    # ⚠️ `1%%` 必须转义 ✗ —— 字面量 `1%` 后跟空格会被当成格式符 ✗
    # （2026-11-02 实测：`TypeError: not enough arguments for format string`）
    if len(hits) >= 3:
        body = "· %s 全部超买（%s）⇒ **支持减仓** ✓（与 1%% 规则同向）" % (
            " / ".join(s for s, _v in hits),
            " / ".join("%.2f" % v for _s, v in hits))
    else:
        body = "\n".join("· %s 通道位置 **%.2f 超买** ⇒ **支持减仓** ✓"
                         % (s, v) for s, v in hits)
    return ("**ENE 减仓确认**（仅杠杆 ETF ✓，与 1%% 规则同向）：\n%s" % body)


def position_plan_brief(snap):
    """📐 建仓/加仓计划 —— **已废弃，恒返回 None** ✓（2026-11-25 用户裁定）。

    🔴 废弃证据（`docs/rules-2026-11-20.md` 12.63 / 12.64）：
       · 回测 2024-04~2026-11、6 标的 ⇒ **样本外全部为负**（−0.88% ~ −2.75%）
       · **前后半段方向全部不一致**（前半正、后半负）
       · 平均持仓仅 **0.4~1.3%** ⇒ 收益来自「几乎空仓」，不是规则
       · 对照实验（`--source history` 排除口径混用）差异 **<0.2pp** ⇒ 非数据问题

    ⇒ 唯一仍有效的信息（杠杆总敞口 $N / 上限 $M）已搬到 `risk_brief_text` ✓
    ⇒ 保留**函数壳**（`build_brief` / `build_brief_sections` 仍在调它）✓
       但**函数体已删除**（2026-11-25 第一步清理，约 100 行死代码）✗
    ⚠️ `fg_system.position_plan.build_plan` / `brief_line` 仍在
       （第二步再删；当前只有 `tests/test_position_plan.py` 依赖）✓
    """
    return None


def _zone_int(fg):
    """fg_index → 档位整数 0极度恐惧~4极度贪婪（不依赖 features 的 zone 文本列）。"""
    if fg is None:
        return None
    edges = [20, 40, 60, 80]
    zi = 0
    for e in edges:
        if fg >= e:
            zi += 1
    return min(zi, 4)


def _drawdown_of(snap):
    """从 snap 取标的指数回撤（`snap["fg"]["drawdown"]`，唯一既有数据源）。

    形态兼容：`pipeline.drawdown_series()` 产出 `1 - basket/peak` ⇒ **正数形态**
    （0.0559 = 5.59% 回撤）；亦兼容负数（-0.0559）与百分数字面量（5.59）。
    取不到 ⇒ 返回 None（不猜、不崩）。
    """
    dd = (snap.get("fg") or {}).get("drawdown")
    if dd is None:
        return None
    try:
        dd = float(dd)
    except (TypeError, ValueError):
        return None
    if dd != dd:            # NaN
        return None
    if abs(dd) > 1:         # 百分数字面量 ⇒ 归一到小数
        dd = dd / 100.0
    return dd


# P0（2026-10-15 C-3 批准）：交易前检查单的「视角自问」两项。
# 视角 = 思维顾问 / 研究参考，**永不进信号、不改任何确定性规则**（nuwa 结合方案 §1 红线）。
# 确定性模板文案，**不调 LLM** ✗。
_PERSPECTIVE_PROMPTS = (
    "🟡 思维顾问自问（研究参考，非系统信号）\n"
    "☐ 🔍 芒格审视：这笔交易**反过来看**，最大的错误会是什么？"
    "（逆向思考 / 认知偏误自查）\n"
    "☐ 🛡 塔勒布审视：最坏情景发生，我的损失是否在可承受范围？"
    "（尾部风险 / skin in the game）"
)


def _ammo_line():
    """弹药池的**真实**状态 ✓ —— 读 `state.json`，不靠回撤推断 ✗。

    🔴 2026-11-20 实测（简报文案与实际状态不一致）：
       原文案「回撤未达首档 ⇒ 弹药还在，没提前打光」✗
       · 前半句没错：当日指数回撤 13.62% < 首档 20% ⇒ **今天**没有新触发 ✓
       · 但它把「今天没触发」说成了「弹药还在」✗
         实际 `state.json` = `ammo_released: [0, 1]` ⇒ **2/3 已释放**
         （已投 13.33%），只剩 1 批 6.67%，而且要 **-60% 回撤**才触发 ✗
       · 读者会以为「还有 20% 弹药可抄底」，据此加仓 ⇒ 与真实状态相反 ✗

    `ammo_released` 只增不减（无重置逻辑）⇒ 这个数字必须直接读盘，不能推。
    """
    try:
        # ⚠️ 不能指望调用方已经把 ROOT 塞进 sys.path ✗ —— 本函数可能在
        #    简报生成的很早阶段被调用（那时只有 `scripts/` 在 path 里）✗
        if str(REPO) not in sys.path:
            sys.path.insert(0, str(REPO))
        from fg_system import config as _cfg
        with open(os.path.join(str(REPO), "Data", "state.json"),
                  encoding="utf-8") as fh:
            st = json.load(fh)
        total = len(_cfg.DRAWDOWN_BATCHES)
        # 🔴 state.json 有**两种形态** ✗ —— 每日链里 `run()` 先写扁平形态，
        #    随后 `run_portfolio()` 用嵌套形态覆盖（后者是最后一次写入）✗
        #    ⇒ 只读 `st["ammo_released"]` 在 Mac 上会拿到 None ⇒ 误报「弹药池满」✗
        if "portfolio" in st or "us_equity" in st:        # v2 嵌套形态
            _src = st.get("us_equity") or st.get("portfolio") or {}
            released = sorted(_src.get("ammo_released") or [])
        else:                                             # v1 扁平形态
            released = sorted(st.get("ammo_released") or [])
        per = _cfg.AMMO_PER_BATCH * 100
        triggers = _cfg.DRAWDOWN_BATCHES
    except Exception:                      # noqa: BLE001 —— 少一行比整段崩了强 ✓
        return ""
    if not released:
        return "弹药池满（0/%d 已释放）⇒ %d 档回撤都有子弹" % (total, total)
    if len(released) >= total:
        return ("弹药池**已空**（%d/%d 已释放，共投 %.2f%%）⇒ 无子弹可用"
                % (len(released), total, len(released) * per))
    nxt = next(i for i in range(total) if i not in released)
    return ("弹药 %d/%d 已释放（已投 %.2f%%），剩 %d 批；"
            "下一批需回撤 ≥ -%.0f%%"
            % (len(released), total, len(released) * per,
               total - len(released), triggers[nxt] * 100))


def _conflict_note(snap, zi):
    """「恐惧档位 + 机械减仓」同时出现时，解释两者**不冲突** ✓。

    🔴 2026-11-23 事故：11-20~11-23 的简报同时写了
       「没恐慌割肉 ⇒ 不动是纪律允许的」（心理段）
       「减仓至上限 643」（执行段，YINN 2925 → 643，即卖 78%）
       ⇒ 读者只看到两个相反指令 ✗ 文案必须自己解释 ✗
       根因不是逻辑错：前者管**情绪**，后者管**敞口**（1% 硬上限）✓
    """
    if zi > 1:
        return ""
    try:
        act = action_brief_text(snap) or ""
    except Exception:                      # noqa: BLE001
        return ""
    if "减仓至上限" not in act:
        return ""
    # 🔴 2026-11-24：**两种「上面」都要覆盖** ✗
    #   ① 恐惧档 ⇒ 心理段说「不动是对的」
    #   ② 偏离未达阈值 ⇒ 风控段说「不可操作」
    #   原来只写 ① 的措辞，② 出现时读者会以为文案串了 ✗
    #
    # 🔴 2026-11-25 修正：**「不可操作」不在 `act` 里** ✗
    #   `act` = `action_brief_text`（减仓操作段）⇒ 只含「减仓至上限 $N」
    #   「不可操作」= `risk_brief_text`（风控仓位段）✗
    #   ⇒ 原来判 `"不可操作" in act` **恒为 False** ✗
    #   ⇒ 2026-11-25 简报仍显示「不动是对的」，与风控段的「不可操作」并列 ✗
    #   ⚠️ 当时的测试把 `action_brief_text` mock 成含「不可操作」⇒ **测试假通过** ✗
    try:
        _risk_txt = risk_brief_text(snap) or ""
    except Exception:                      # noqa: BLE001
        _risk_txt = ""
    if "不可操作" in _risk_txt:
        return ("\n🔎 上面说「不可操作」，下面却要求「减仓至上限」—— 两者**不冲突**：\n"
                "   前者 = **组合层面的调仓阈值**（偏离 < 10pp ⇒ 不整体动）；\n"
                "   后者 = **单标的的 1% 硬上限**（超了就必须减到上限）。\n"
                "   ⇒ 阈值管「要不要整体动」，硬上限管「单个标的最多能占多少」✓\n"
                "   ⚠️ **硬上限优先** ✗ —— 它不因「整体未达阈值」而失效；\n"
                "     反过来，「减到上限」也不等于「清仓」（只降敞口、不追方向）✓")
    return ("\n🔎 上面说「不动是对的」，下面却要求「减仓至上限」—— 两者**不冲突**：\n"
            "   前者 = **不要因为恐慌情绪卖出**（看的是「我难受」）；\n"
            "   后者 = **敞口超过 1% 硬上限**的机械约束（看的是「仓位超了」）。\n"
            "   ⇒ 判据不同：情绪卖出没有规则依据 ✗；机械减仓有明确数字 ✓\n"
            "   ⚠️ **同时存在时以机械约束为准** ✗ —— 1% 规则是硬上限，\n"
            "     情绪判断不能推翻它；反过来，机械约束也不构成「加仓」的理由 ✓")


def _psych_section(snap):
    """🧘 持仓心理状态（2026-11-17 用户要求：简报加心理按摩）

    🔴 用户原话：「虽然我可以严格按照规则执行，但是心理压力会很大」
       ⇒ 需求不是「告诉他怎么做」（他已经知道），而是「确认他做得对」✗

    设计原则（用户确认）：
      · ❌ 不说「会反弹」—— 虚假希望，破灭时更痛 ✗
      · ❌ 不说「亏损是市场的错」—— 推卸责任，反而削弱掌控感 ✗
      · ❌ 不提亏损金额 —— 他每天看得到，再提是强化负面 ✗
      · ✅ 说「操作符合纪律」—— 可验证的支撑 ✓
      · ✅ 说「可控 vs 不可控」—— 给掌控感 ✓
      · ✅ 「做得对的事」按档位/回撤**动态选** ✓

    位置：**数据源健康之后、市场快照之前**（用户要求「放最前面」）✓
    """
    fg = (snap.get("fg") or {}).get("fg_index")
    try:
        fgv = float(fg)
    except (TypeError, ValueError):
        return ""
    zi = _zone_int(fgv)
    zones = {0: "极度恐惧", 1: "恐惧", 2: "中性", 3: "贪婪",
             4: "极度贪婪"}
    dd = _drawdown_of(snap)
    dd_txt = ("%.2f%%" % (abs(dd) * 100)) if dd is not None else "—"

    good = []
    if zi <= 1:
        good.append("恐惧档位**没恐慌割肉** ⇒ 不动是纪律允许的，不是逃避")
    _ammo = _ammo_line()
    if _ammo:
        good.append(_ammo)
    if zi <= 2:
        good.append("**没在恐慌里加仓** ⇒ 避开了「越跌越买」的典型错误")
    if len(good) < 3:
        good.append("**严格按规则执行** ⇒ 这本身就是最难的部分")
    good = ["%s %s" % (chr(0x2460 + i), g) for i, g in enumerate(good[:3])]

    return ("处境：贪恐 %.1f（%s）· 回撤 %s\n"
            "你做得对的事：\n  %s\n"
            "可控 vs 不可控：\n"
            "  ✅ 仓位比例 · 杠杆倍数 · 是否加仓 · 何时重新评估\n"
            "  ❌ 金价 · 中概政策 · 美联储时点 · AI 泡沫何时破\n"
            "⚠️ 不是建议，不预测涨跌。你的操作符合纪律 ⇒ 不需要自责。\n"
            "   但「买杠杆 ETF」是主动决定，它是今天亏损的原因之一\n"
            "   —— 当时在信息约束下合理，现在也可以重新评估。"
            "%s"
            % (fgv, zones.get(zi, "?"), dd_txt, "\n  ".join(good),
               _conflict_note(snap, zi)))


def behavior_checklist(snap):
    """P2 极端档位 + 抄底三黑 行为检查清单（简报节）。

    知识库来源：Duomo 行为一致性 / ChatWithTraders Market Wizards
    （交易心理 57 条为最大主题簇，档位极端时最容易犯行为错误）。
    §4.5 抄底三黑：弹药释放按回撤（`DRAWDOWN_BATCHES`）触发 ⇒ 清单随之出现。
    """
    fg = (snap.get("fg") or {}).get("fg_index")
    zi = _zone_int(fg)
    if zi == 0:
        return ("极度恐惧档位 · 行为检查清单【研究参考】\n"
                "☐ 恐慌割肉检查：卖出理由是否来自基本面恶化，而非仅因系数低？\n"
                "☐ 抄底三黑①过早满仓：弹药按计划分批，「不一次打光」"
                "（此刻还有几批未释放？）\n"
                "☐ 抄底三黑②单一重仓：既不平均撒网（同时押注所有方向），"
                "也不把弹药砸在一个标的上\n"
                "☐ 抄底三黑③档差没拉开：三批对应 -20% / -40% / -60%，"
                "不挤在同一个小坑里打完\n"
                "（详见 trading-discipline.md §4.5）")
    dd = _drawdown_of(snap)          # 从 snap 取回撤（小数，负数或正数都兼容）
    if dd is not None and abs(dd) >= 0.20:      # 与 config.DRAWDOWN_BATCHES[0] 同源
        # 阈值故意写死 0.20：简报层不依赖 config 计算（避免耦合）；
        # 同源 = config.DRAWDOWN_BATCHES[0]，改 config 时此处须同步。
        return ("回撤已达首档（弹药开始释放）· 行为检查清单【研究参考】\n"
                "☐ 抄底三黑①过早满仓：弹药按计划分批，「不一次打光」"
                "（此刻还有几批未释放？）\n"
                "☐ 抄底三黑②单一重仓：既不平均撒网（同时押注所有方向），"
                "也不把弹药砸在一个标的上\n"
                "☐ 抄底三黑③档差没拉开：三批对应 -20% / -40% / -60%，"
                "不挤在同一个小坑里打完\n"
                "（详见 trading-discipline.md §4.5）")
    if zi == 4:
        return ("极度贪婪档位 · 行为检查清单【研究参考】\n"
                "☐ 追高检查：是否在贪婪区追入未持有的标的？等待信号回中性\n"
                "☐ 止盈纪律：盈利仓位分批落袋，不赌最后一段\n"
                "☐ 杠杆上限：杠杆标的（YINN/TQQQ 等）不加仓，警惕衰减与清算\n"
                "☐ 集中度检查：持仓是否过度分散（数不过来/说不清每只为什么在）？单标的风险占比是否超出预算？")
    return None


def _human30_brief():
    """🌱 Human 3.0 状态节（**v2 口径**：象限 Archetype/相位 + 核心问题；禁分数数字 ✗）。

    无记录返回 None（不输出空板块）。v1 的 `brief_line()` / `advice()` **不再使用** ✗
    （它们输出 `Level 2.0` / `均分 xx.x` ✗，与 §7.1 冲突；函数本体保留给旧调用点 ✓）。
    """
    import sys as _sys
    _sys.path.insert(0, str(REPO))
    from fg_system import human30 as _h30
    from fg_system.human30 import metatype as _mt
    from fg_system.human30 import render as _rd

    rec = _h30.latest()
    if not rec:
        return None
    levels = rec.get("levels") or {}
    phases = rec.get("phases") or {}
    gap = _h30.days_since_last()
    # 🔴 2026-11-11 瘦身 P3（用户要求）：**断档时压成 2 行** ✓
    #    原来断档状态下仍输出 5 行（四象限 4 行 + 核心问题 + 近7日 + AI复盘）✗
    #    而记录本身是 N 天前的 ⇒ 四象限展开、近7日、AI 复盘**都基于旧数据** ✗
    #    ⇒ 压成「断档天数 + 上次四象限（一行）」+ 打卡提示 ✓（省 ~250 字）
    #    ⚠️ 不能写「上次分数」✗ —— v2 口径（§8）**禁分数与 Level 数字** ✓
    #       ⇒ 用象限 Archetype 名称代替 ✓
    if gap is not None and gap >= 1:
        _short = []
        for _ln in _rd.quadrant_lines(levels, phases):
            _k, _, _v = str(_ln).partition("：")
            _v1 = (_v.split("·")[0] or "").strip()
            if _k.strip() and _v1:
                _short.append("%s %s" % (_k.strip(), _v1))
        _lines = ["· ⏰ 断档 **%d 天**未打卡（上次 %s）⇒ 极端档位归因缺样本"
                  % (gap, rec["date"])]
        if _short:                       # 象限读不出来就不硬拼空行 ✓
            _lines.append("· 上次四象限：%s" % " / ".join(_short))
        _lines.append("（自评打卡：页面表单 或 scripts/human30_cli.py --set "
                      "--mind .. --body .. --spirit .. --vocation ..）")
        return "\n".join(_lines)
    out = ["· " + ln for ln in _rd.quadrant_lines(levels, phases)]
    # 🔴 2026-10-31 精简：去掉重复的 `AI_PREFIX` ✗ ——
    # 下面 `_h30_review()` 自己已经带一次「AI 复盘（🟡 研究参考…）」✗
    # ⇒ 简报里出现两遍同样标记，用户实测觉得冗余 ✓
    out.append("· 核心问题：%s"
               % (_mt.deterministic_metatype(levels).get("metatype")
                  or "未判定"))
    w = _h30.window_stats(7)
    if not w["no_data"]:
        lv = w["level_counts"]
        lv_txt = " / ".join(_rd.level_word(k) for k in (1, 2, 3) if lv.get(k))
        out.append("近 7 日：意识层级以 %s 为主" % (lv_txt or "未判定"))
    # 🟡 AI 复盘（H-REV-001）：明标研究参考；内部失败已降级，不阻塞简报 ✓
    try:
        from human30_review import review as _h30_review
        # ⚠️ human30 建议同样要剥噪音（实测带「（48字）」后缀 ✗）
        out.append(_strip_llm_artifacts(_h30_review(days=7)))
    except Exception:
        pass
    out.append("（自评打卡：页面表单 或 scripts/human30_cli.py --set --mind .. "
               "--body .. --spirit .. --vocation ..）")
    return "\n".join(out)


#: 🔴 **美国股市休市日**（NYSE 全天闭市，2026-11-27 补）✓
#   为什么必须显式列出 ✗：
#     `_expected_index_date` 原来只跳周末 ✗
#     实测 2026-11-27（周五）：减 1 天 = 11-26（周四）⇒ 判为工作日
#     但 11-26 是**感恩节**，美股休市 ⇒ 简报误报「指数落后 1 个交易日」✗
#     ⇒ 每年 9~10 个休市日都会误报 ✓
#   ⚠️ 只覆盖已列年份；未覆盖的年份**退回「只跳周末」**（保持旧行为，不会更差）✓
_US_MARKET_HOLIDAYS = {
    # 2026（NYSE 日历）
    "2026-01-01",   # 元旦
    "2026-01-19",   # 马丁·路德·金日（1 月第 3 个周一）
    "2026-02-16",   # 总统日（2 月第 3 个周一）
    "2026-04-03",   # 耶稣受难日（Good Friday）
    "2026-05-25",   # 阵亡将士纪念日（5 月最后一个周一）
    "2026-06-19",   # 六月节
    "2026-07-03",   # 独立日（7/4 是周六 ⇒ 提前到 7/3）
    "2026-09-07",   # 劳动节（9 月第 1 个周一）
    "2026-11-26",   # 感恩节（11 月第 4 个周四）
    "2026-12-25",   # 圣诞节
}


def _expected_index_date(today=None):
    """简报 05:30 跑 ⇒ 应拿到**上一个交易日**的收盘数据（美股 T-1）✓。

    🔴 2026-11-27 修：**用真实 NYSE 日历**（`fg_system.trading_days`）✗
       原来只跳周末 ⇒ 感恩节（11-26）被当成交易日 ⇒ 误报「落后 1 个交易日」✗
       ⇒ 改用 `exchange_calendars` 的 XNYS（含休市日 + 半日市）✓
       ⚠️ 未装该库时自动退回「跳周末 + 硬编码 2026 休市日」✓
    """
    from fg_system import trading_days as _td
    return _td.expected_index_date(today)


def _index_lag_days(index_date, today=None):
    """指数数据日落后「应有数据日」几个**交易日** ✓（0 = 正常）。

    🔴 为什么不能用自然日（2026-11-23 事故）✗：
       周五的收盘数据在**周一早上**就是最新的 ✓
       而自然日差 3 天 ⇒ 每个周一都会误报「停更」✗
    """
    import datetime as _dt
    try:
        d = _dt.date.fromisoformat(str(index_date)[:10])
    except (TypeError, ValueError):
        return None
    exp = _expected_index_date(today)
    if d >= exp:
        return 0
    n, cur = 0, d
    while cur < exp:
        cur += _dt.timedelta(days=1)
        if cur.weekday() < 5:
            n += 1
    return n


def _freshness_block(snap=None):
    """数据新鲜度告警：**文件缺失**与**指数滞后**都必须显式说出来 ✓。

    🔴 2026-11-23 事故：11-20~11-23 四份简报**都没有**「数据新鲜度」段 ✗
       因为 `freshness_warning.txt` 当时不存在 ✗
       ⇒ **沉默被读成了"一切正常"** ✗
    ⇒ 现在：① 文件不在 ⇒ 明说「未知」；② 指数落后 ⇒ 用**交易日**算滞后 ✓
    """
    parts = []
    # ① 指数数据日 vs 应有数据日（交易日口径）
    idx = (snap or {}).get("index_date")
    lag = _index_lag_days(idx) if idx else None
    if lag:
        parts.append("⚠️ **指数数据日 %s 落后 %d 个交易日**（应有 %s）"
                     "⇒ 以下读数不是最新 ✗"
                     % (str(idx)[:10], lag, _expected_index_date()))
    # ② 护栏自身的产物（`check_freshness.py` 正常时写空行，异常时写告警）
    p = REPO / "Data" / "freshness_warning.txt"
    if not p.exists():
        parts.append("⚠️ **新鲜度未知**：`Data/freshness_warning.txt` 不存在 "
                     "⇒ `check_freshness.py` 未运行（沉默 ≠ 正常）✗")
    else:
        txt = p.read_text(encoding="utf-8").strip()
        if txt and not txt.startswith("数据新鲜"):
            parts.append(txt)
    return "\n".join(parts) if parts else None


def _major_contradiction():
    """毛选·矛盾分析法（确定性）：取 features.csv 尾行五因子，
    计算「权重 × 偏离中性50」的合成贡献，绝对值最大=主要矛盾，次大=对冲力量。

    返回结构行（无数据/计算失败返回 None，不编造）。
    """
    try:
        import os
        import pandas as pd
        from fg_system import config
        path = os.path.join(config.ROOT, "Data", "features.csv")
        row = pd.read_csv(path).tail(1).iloc[-1]
        names = {"vix": "VIX", "term": "TERM", "price": "PRICE",
                 "breadth": "BREADTH", "fed": "FED"}
        contrib = []
        for col, label in names.items():
            if pd.isna(row.get(col)):
                continue
            val = float(row[col])
            contrib.append((abs(config.WEIGHTS[col] * (val - 50.0)),
                            label, val, "贪婪向" if val > 50 else "恐惧向"))
        if len(contrib) < 2:
            return None
        contrib.sort(reverse=True, key=lambda t: t[0])
        m1 = contrib[0]
        m2 = contrib[1]
        date = row.get("date")
        return (f"主要矛盾：{m1[1]} 因子 {m1[2]:.1f}（{m1[3]}，贡献最大）"
                f"；对冲力量：{m2[1]} 因子 {m2[2]:.1f}（{m2[3]}，其次）"
                f"〔features.csv 数据日 {date}，权重×偏离中性50〕")
    except Exception:
        return None


def _futu_health_block():
    """（兼容保留）旧入口 —— 现在走 `_data_health_block` ✓。"""
    return _data_health_block({})


#: 裁判失败时 `stage_judge` 返回的是**带原因的文案**（保留原因给用户看 ✓），
#: 但健康块不能把这种文案当成「裁判可用」✗（2026-10-29 实测：简报里明明写着
#: 「裁判调用失败」，健康块却只报「缺 情绪、归因」✗）
_JUDGE_FAIL_PREFIXES = ("裁判调用失败", "（裁判未按三行格式")


def _judge_ok(judge):
    """裁判是否真的产出了三行裁决 ✓（失败文案不算 ✗）。"""
    return bool(judge) and not str(judge).startswith(_JUDGE_FAIL_PREFIXES)


def _prev_factor_value(df, col, max_lookback=10):
    """该因子列**最近一个非空值** ⇒ `(value, 差几天)` ✓；找不到返回 `(None, 0)`。

    2026-10-31：vix/term 缺失是**数据源时滞**（CBOE 的 T 日数据在 05:30 还没发布 ✗），
    ⇒ 简报回退显示 `T-n` 的值并明确标注 ✓ —— 比「数据缺失」有用且不编造 ✓。
    """
    if col not in df.columns:
        return (None, 0)
    s = df[col].tail(max_lookback + 1)
    if s.isna().all():
        return (None, 0)
    idx = s.last_valid_index()
    if idx is None:
        return (None, 0)
    lag = int(len(s) - list(s.index).index(idx) - 1)
    try:
        return (float(s.loc[idx]), lag)
    except (TypeError, ValueError):
        return (None, 0)


def _missing_factor_count():
    """六因子里有几个算不出来 ✓（读不到就返回 0，别让健康块自己崩 ✗）。"""
    try:
        import pandas as pd

        from fg_system import config
        from fg_system.index import factor_score_summary
        row = pd.read_csv(os.path.join(config.ROOT, "Data", "features.csv")).tail(1).iloc[-1]
        s = factor_score_summary(row) or {}
        return sum(1 for v in s.values() if v.get("score") is None)
    except Exception:                                  # noqa: BLE001
        return 0


#: 实时探测结果缓存（进程内）✓ —— 简报会调用 `_data_health_block` 两次
#: （markdown + 飞书富文本），缓存后只探一次 ✓
_FUTU_PROBE = {}


def _futu_probe_now(timeout=10):
    """**实时**探测富途 OpenD ⇒ `(ok, reason, at)` ✓（2026-11-23 用户要求）。

    🔴 原来读 `futu_health.read_status()` 的**状态文件** ✗
       它由 `futu_preflight` 在 **05:42** 写 ⇒ 13:48 的简报仍报「不可用」✗
       而 OpenD 在 10:16 就四层全过了 ⇒ 读者被误导 **3.5 小时** ✗
    ⇒ 改成现场探测：先 TCP 探端口（2s，最便宜的硬判据），通了再做一次短超时快照 ✓
    """
    if "r" in _FUTU_PROBE:
        return _FUTU_PROBE["r"]
    import datetime as _dt
    at = _dt.datetime.now().strftime("%H:%M")
    res = (False, "未知", at)
    try:
        import socket
        try:
            s = socket.create_connection(("127.0.0.1", 11111), timeout=2)
            s.close()
        except OSError as e:
            res = (False, "端口 11111 无响应（%s）" % type(e).__name__, at)
            _FUTU_PROBE["r"] = res
            return res
        from futu import OpenQuoteContext
        with _alarm(timeout, "快照超时"):
            ctx = OpenQuoteContext(host="127.0.0.1", port=11111)
            try:
                ret, df = ctx.get_market_snapshot(["US.SPY"])
            finally:
                try:
                    ctx.close()
                except Exception:              # noqa: BLE001
                    pass
        if ret == 0 and df is not None and len(df):
            res = (True, "", at)
        else:
            res = (False, "快照返回 ret=%s" % ret, at)
    except Exception as e:                     # noqa: BLE001
        res = (False, "%s: %s" % (type(e).__name__, str(e)[:80]), at)
    _FUTU_PROBE["r"] = res
    return res


def _data_health_block(snap, sentiment=None, attribution=None, judge=None):
    """🔌 数据源健康：富途 + AI 三阶段 + 因子完整性 ✓（2026-10-29 扩展）。

    原来只报富途 ✗ —— 那次 VIX/TERM 缺、NIM 超时，这一行却只写「富途正常」✗
    ⇒ 读者以为一切都好 ✗。**缺什么就在顶部说清楚** ✓。
    """
    lines = []
    _ok, _why, _at = _futu_probe_now()
    if _ok:
        lines.append("富途 OpenD：正常 ✓（%s **实时探测**）" % _at)
    else:
        lines.append("⚠️ 富途 OpenD：**不可用** —— %s（%s **实时探测**；"
                     "持仓/成交可能停留在上一交易日 ✗ 本简报已按现有数据生成 ✓）"
                     % (_why, _at))
    # 🔴 2026-11-10 实测：`futu_preflight` **只探端口**就把 `ok=True` 写进状态文件 ✗
    #    ⇒ 简报写「富途正常」而**持仓其实停在 4 天前** ✗（11-10 那份就是这样）✗
    #    ⇒ 健康块必须**独立核对持仓快照日期** ✓，不能只信状态文件 ✓
    _pos_date = str(snap.get("date") or "")[:10]
    if _pos_date:
        # 🔴 2026-11-16 用户反馈：**「3 天前」是假警报** ✗
        #    `positions.csv` 的 `date` 是**美东收盘日**（`sync_positions` 明说
        #    「美东交易日口径，16:00 ET 为收盘线」）✗
        #    旧逻辑用**北京 `date.today()`** 减它 ⇒ 时区错位 + 周末被算成「落后」✗
        #    实测 11-16（周一）快照 11-13（周五）⇒ 自然日差 3 ⇒ 误报「3 天前」✗
        #    而 11-13 **就是最近收盘日**，数据是正常的 ✓
        #    ⇒ ① 用**美东日期**（UTC-5 保守）当基准 ✓
        #       ② 用**工作日差**（跳周末）判落后，`>= 2` 才算真落后 ✓
        #       ③ 落后 1 个工作日 ⇒ 只是「最近收盘日」⇒ 用 ℹ️ 说明，不报警 ✓
        try:
            import datetime as _dt
            _pd = _dt.date.fromisoformat(_pos_date)
            _et = (_dt.datetime.now(_dt.timezone.utc)
                   - _dt.timedelta(hours=5)).date()
            _wd = 0
            _c = _pd
            while _c < _et:
                _c += _dt.timedelta(days=1)
                if _c.weekday() < 5:
                    _wd += 1
        except (TypeError, ValueError):
            _pd, _et, _wd = None, None, 0
        if _wd >= 2:
            lines.append("⚠️ 持仓快照 **%s**（落后 %d 个交易日）—— 数据可能未同步 ✗ "
                         "本简报的市值/浮亏/仓位比例均按该日数据 ✓"
                         % (_pos_date, _wd))
        elif _wd == 1:
            # ⚠️ 必须写「美东」✗ —— 这个日期是**美东收盘日**（`positions.csv`
            #    的 `date` 列口径），而读者在北京 ⇒ 北京日期比它晚 1 天
            #    （美东 11-13 16:00 收盘 = 北京 11-14 04:00）✗
            #    不加「美东」会被读成「北京 11-13」⇒ 以为落后 3 天 ✗
            lines.append("ℹ️ 持仓快照 **%s**（美东最近收盘日；美股盘中则为上一交易日）"
                         % _pos_date)
    # 🔴 2026-12-07：**「未归因」只保留一处** ✗
    #   原来健康块（顶部）和账户明细各报一次 ⇒ **重复** ✗
    #   用户裁定：**只留账户明细**（那里有「币 X / 现金 Y」的上下文，
    #     缺口金额一看就懂；顶部那条要读者自己找对照）✓
    #   判据与文案在 `build_snapshot_lines` 的 crypto 分支 ✓
    # 🔴 2026-11-10 用户反馈「BTC 价格不刷新」✗ ——
    #    `realtime_state` 停在 11-09 22:07，简报却把它当实时价 ✗
    #    ⇒ 顶部显式告警 ✓（单看持仓行里的时间戳容易被忽略 ✗）
    _rt_ts = str(snap.get("_rt_updated") or "")
    _rt_age = _minutes_since(_rt_ts)
    if _rt_age is not None and _rt_age > 30:
        lines.append("⚠️ 实时价 `realtime_state` 停在 **%s**（%.0f 分钟前）"
                     "—— 加密仓位现价可能是旧值 ✗"
                     % (_rt_ts[:16].replace("T", " "), _rt_age))
    miss = [n for n, ok in (("情绪", bool(sentiment)),
                            ("归因", bool(attribution)),
                            ("裁判", _judge_ok(judge))) if not ok]
    if miss:
        lines.append("AI 三阶段：**缺 %s** ✗（对应小节为占位）" % "、".join(miss))
    n_miss = _missing_factor_count()
    if n_miss:
        # 2026-10-31：缺失多半是**数据源时滞**（CBOE T 日数据 05:30 还没发布 ✗）
        # ⇒ 分项里会用 T-1 值并标注，这里说清「不是没有，是滞后」✓
        lines.append("六因子：**缺 %d 个**（源数据滞后，分项用 T-n 值 ✓）"
                     % n_miss)
    # 全都正常时压成**一行** ✓ —— 每天铺三行「正常」纯属占版面 ✗
    # 🔴 2026-11-27 修：**`ℹ️` 说明行不该破坏压缩** ✗
    #   实测：11-26 加了 `ℹ️ 持仓快照 ...（美东最近收盘日）` 后，
    #     `lines` 不再「全是富途正常」⇒ 压缩不触发 ⇒ 输出只有两行：
    #       `富途 OpenD：正常 ✓` + `ℹ️ 持仓快照 ...`
    #     ⇒ **「六因子」三个字消失了** ✗（读者以为六因子不再检查 ✗）
    #   ⇒ 压缩时把 `ℹ️` 行单独拎出来，附在压缩行之后 ✓
    _info = [ln for ln in lines if ln.startswith("ℹ️")]
    _rest = [ln for ln in lines if not ln.startswith("ℹ️")]
    if not _rest or all(ln.startswith("富途 OpenD：正常") for ln in _rest):
        return "\n".join(
            ["全部正常 ✓（富途 OpenD / AI 三阶段 / 六因子）"] + _info)
    return "\n".join(lines)


#: AI 段与「动作」段脱钩的说明 ✓（2026-11-09 用户要求）。
#: 🔴 背景：过渡期内名单内标的全是「持有/持有观望」✗ 而三节 AI 仍写
#:    「强烈减仓 / 结构性错配」✗ ⇒ 读者会以为简报自相矛盾 ✗
#:    ⇒ 每节 AI 顶部标明「动作由第 4.6 条决定，与本段无关」✓
_AI_ACTION_NOTE = ("⚠️ 本段是 AI 分析，**不产生动作**；当前动作由交易纪律"
                   "第 4.6 条（存量仓过渡期）决定，与本段建议无关。")

#: LLM 输出的**噪音行**形态 ✓（2026-11-09 用户要求剥离）
_ARTIFACT_RE = re.compile(r"^\s*[A-Za-z_]\w*(\.[A-Za-z_]\w*)+\s*$")
#: 🔴 2026-11-11 实测（11-10 简报情绪面第一行）：
#:    `296 字（去空白），三段如下：` ✗ —— 模型把**自检字数**当正文开头 ✗
#:    原来只认「已按去空白」✗ 而这里是「（去空白）」⇒ 漏网 ✗
#:    ⇒ 补 `去空白` / `三段如下` / `如下：` ✓
_SELFCHECK_RE = re.compile(
    r"(符合上限|核验|字数|去空白|三段如下|^如下[:：]|共\s*\d+\s*字"
    # 🔴 2026-11-12 实测情绪面末尾多一行 `（285字，未超300）` ✗
    #    模型自己加了字数自检 ⇒ 这是**伪元信息**，简报里不该出现 ✗
    #    上面 7 个模式都不匹配（没有「字数」也没有「共N字」）✗
    r"|未超|\d+\s*字\s*[，,）)])")


def _clip_at_sentence(text, limit):
    """在**句号处**收尾，不把话砍半句 ✓（2026-11-10 用户反馈「归因被截断」）。

    🔴 原来是裸 `text[:1200]` ✗ —— 断在「每日重置的复利损耗也会让组合持」这种
       半句上，读者以为是模型没写完 ✗（实际是代码切的 ✗）
    """
    s = str(text or "")
    if len(s) <= limit:
        return s
    cut = max(s.rfind("。", 0, limit), s.rfind("\n", 0, limit))
    if cut > limit * 0.6:                 # 收尾点足够靠后 ⇒ 用句号
        _r = s[:cut + 1].rstrip()
        # 🔴 2026-11-11 实测：截断点正好落在**小标题**后面 ⇒
        #    输出尾部是孤零零一行 `② 组合风险点`（有标题没正文）✗
        #    ⇒ 剥掉末尾的**编号 / 井号小标题行** ✓
        _ln = _r.splitlines()
        while _ln:
            _t = _ln[-1].strip()
            if not _t:
                _ln.pop()
                continue
            if (len(_t) <= 30
                    and re.match(r"^(?:[①②③④⑤⑥⑦⑧⑨⑩]|#{1,6}\s|\d+[、.．])",
                                 _t)):
                _ln.pop()
                continue
            break
        return "\n".join(_ln) if _ln else _r
    return s[:limit].rstrip() + "…"


def _strip_llm_artifacts(text):
    """剥掉 LLM 吐出来的**伪键名**与**字数自检**行 ✓。

    实测两类（2026-11-09 简报）：
      ① 伪键名占位符 —— `explainer.file_mutation.header`
         （代码里搜不到，是模型自己编的键名）
      ② 字数自检 —— `495字，符合上限。` / `（498字，已按去空白字符核验）`
         （模型把自我校验当正文输出）
    """
    if not text:
        return text
    keep = []
    for ln in str(text).splitlines():
        # 🔴 行尾的字数自检 `（48字）` ⇒ 只削后缀，不删整行 ✓
        #    （2026-11-09 18:49 简报：human30 建议末尾带「（48字）」✗）
        # 🔴 2026-11-10：模型会吐 `## 一、逐标的归因` ✗ —— 飞书富文本不解析
        #    markdown ⇒ 原样显示 `##` ✗ ⇒ 去掉行首 `#` ✓
        t = re.sub(r"^\s*#{1,6}\s*", "", ln.rstrip()).rstrip()
        # 🔴 2026-11-11 实测（19:03 简报深度归因）：模型写
        #    `**YINN（三倍做多富时中国）**：标的期间温和下跌…` ✗
        #    飞书富文本**不解析 markdown** ⇒ 原样显示星号 ✗
        #    ⇒ 行内 `**` 全部剥掉 ✓（`##` 已在上一行处理）
        t = t.replace("**", "")
        t = re.sub(r"[（(]\s*\d+\s*字\s*[)）]\s*$", "", t).rstrip()
        if _ARTIFACT_RE.match(t.strip()):
            continue
        if len(t.strip()) <= 30 and "字" in t and _SELFCHECK_RE.search(t):
            continue
        keep.append(t)
    # 🔴 2026-11-11 实测（11-10 简报情绪面）：模型把 `情绪定性:` 单独成行 ✗
    #    正文放下一行 ⇒ 白白多占 3 行 ✗
    #    （11-09 那份是「情绪定性：贪恐24.8在恐惧区…」同行的 ✓）
    #    判据：上一行 ≤12 字且以 `:`/`：` 结尾 ⇒ 与当前行合并 ✓
    merged = []
    for t in keep:
        if (merged and len(merged[-1].strip()) <= 12
                and merged[-1].rstrip().endswith((":", "："))):
            merged[-1] = merged[-1].rstrip() + " " + t.strip()
        else:
            merged.append(t)
    return "\n".join(merged).strip()


def _check_sentiment_facts(text, snap):
    """检查情绪面里的**监控池事实错误** ✓ 返回问题列表。

    🔴 2026-12-02 实测错误：「监控池除YINN外几乎全为深度负分」✗
      ⇒ 但 `YINN` 本身是 **-80**（也是负分）✗
      ⇒ 8 只**全部**是负分（-11 ~ -91）✗
      推测 AI 想说「YINN 是唯一在持仓的」，却写成「除 YINN 外」✗
    ⇒ 这类错误会误导读者以为「YINN 不恐慌」✗ ⇒ 显式标出 ✓
    """
    issues = []
    sh = snap.get("shoutu") or {}
    if not sh or not text:
        return issues
    # ① 「除 X 外…负分/恐慌」但 X 本身也是负分
    for m in re.finditer(r"除\s*([A-Z]{2,6})\s*外[^。；\n]{0,24}(负|恐慌|深)",
                         str(text)):
        sym = m.group(1)
        if sym in sh and float(sh[sym]) < 0:
            issues.append("「除 %s 外…负分」但 %s 本身是 **%+.0f**（也是负分）"
                          % (sym, sym, float(sh[sym])))
    # ② 「全部/所有/均…负」但存在非负标的
    pos = {k: float(v) for k, v in sh.items() if float(v) >= 0}
    # ⚠️ 若已有「除 X 外」且 X **确实非负** ⇒ 那是**正确**表述 ⇒ 跳过 ② ✓
    #   实测误报：「除 FAS 外几乎全为负分」（FAS=+25 时）本该通过 ✗
    #     因为正则 `(全为)` 匹配到了「几乎**全为**负分」✗
    _m_ex = re.search(r"除\s*([A-Z]{2,6})\s*外", str(text))
    if _m_ex and _m_ex.group(1) in pos:
        return issues
    if pos and re.search(r"(全部|所有|全为|全部为|均)[^。；\n]{0,10}(负|恐慌)",
                         str(text)):
        issues.append("说「全部负分」但有 %d 只非负：%s"
                      % (len(pos),
                         " / ".join("%s %+.0f" % (k, v) for k, v in pos.items())))
    return issues


def build_brief_sections(snap, sentiment, attribution, judge, news=None):
    """结构化简报（飞书富文本 post 用）：[ ("标题", "正文"), "hr", ... ]"""
    sentiment = _strip_llm_artifacts(sentiment)
    attribution = _strip_llm_artifacts(attribution)
    judge = _strip_llm_artifacts(judge)
    from fg_system import fed as _fed
    _fctx = _fed.fed_context()
    secs = []
    _warn = _freshness_block(snap)
    if _warn:
        secs.append(("⚠️ 数据新鲜度", _warn))
        secs.append("hr")
    _ds = _data_health_block(snap, sentiment, attribution, judge)
    if _ds:
        secs.append(("🔌 数据源健康", _ds))
        secs.append("hr")
    # 🧘 心理状态（2026-11-17 用户要求：**放最前面** ✓）
    #    位置：数据源健康之后、市场快照之前
    #    理由：数据健康是「这份简报可不可信」的前提，必须最先；
    #         心理状态是「今天该怎么看待自己」，放在所有数字之前 ✓
    _psych = _psych_section(snap)
    if _psych:
        secs.append(("🧘 持仓心理状态【不是建议，是镜子】", _psych))
        secs.append("hr")
    secs.append(("市场快照", build_snapshot_lines(snap)))
    secs.append("hr")
    _risk_sec = risk_brief_text(snap)
    if _risk_sec:
        secs.append(("🛡️ 风控仓位（1%风险规则）", _risk_sec))
        secs.append("hr")
    _stress_sec = _stress_section(snap)
    if _stress_sec:
        secs.append(("🩺 压力测试（能不能扛住 -50%）", _stress_sec))
        secs.append("hr")
    _act_sec = action_brief_text(snap)
    if _act_sec:
        secs.append(("📉 减仓操作（双引擎：价格风控 × 贪恐系数）", _act_sec))
        secs.append("hr")
    _plan_sec = position_plan_brief(snap)
    if _plan_sec:
        secs.append(("📐 建仓/加仓计划", _plan_sec))
        secs.append("hr")
    _bc = behavior_checklist(snap)
    if _bc:
        _bc = _bc + "\n" + _PERSPECTIVE_PROMPTS
        secs.append(("🧠 行为检查清单", _bc))
        secs.append("hr")
    _h30 = _human30_brief()
    if _h30:
        secs.append(("🌱 Human 3.0 状态【自评记录】", _h30))
        secs.append("hr")
    _fbreak = _factor_breakdown()
    if _fbreak:
        secs.append(("🧩 六因子独立分项【R1.3】", _fbreak))
        secs.append("hr")
    secs.append(("🏛️ 美联储动态", _fed.fed_brief_text(_fctx)))
    secs.append("hr")
    # 🔴 2026-12-02：**快讯量化解读** ✗
    #   快讯原文只「列出标题」⇒ 读者要自己把数字和成本连起来 ✗
    #   实测（12-02）：「CoinShares 预测 2027 年 BTC 达 $60,000-$90,000」
    #     而成本 62,500 ⇒ **下限低于成本 4%** ✗ 但简报没算 ✗
    #   ⇒ 追加「🔢 快讯解读」小节：把目标价 vs 成本算成百分比 ✓
    #     ⚠️ 只在**算出东西**时才加（否则不占篇幅）✓
    _ntxt = news_text(news) if news else "（新闻源不可用）"
    _nins = news_insights(news, snap)
    if _nins:
        _ntxt += "\n\n🔢 **快讯解读**（目标价 vs 你的成本）：\n" + "\n".join(_nins)
    _ntxt += _news_date_note(_ntxt, snap.get("date"))
    secs.append(("📰 市场快讯", _ntxt))
    secs.append("hr")
    # 2026-10-31：标题从**运行时配置**推导 ✓（硬编码会过期 ✗）
    _sent_tag = _llm_tag(HERMES_URL, HERMES_MODEL)
    _attr_tag = _llm_tag(NIM_URL, NIM_MODEL)
    # 🔴 2026-11-11：情绪面 prompt 要 300 字，实测写了 ~400 字 ✗
    #    原来展示层硬截 **1200** ⇒ 完全不设防 ✗
    #    ⇒ 改成 `_clip_at_sentence(..., 500)` ✓（300 × 1.6 缓冲，句号处收尾）
    # 🔴 2026-12-02：**附事实校验** ✗
    #   实测情绪面写「监控池除YINN外几乎全为深度负分」✗
    #     而 YINN 本身是 -80（也是负分）✗
    #   ⇒ 在段末追加「事实校验」，把矛盾点显式列出 ✓
    #     ⚠️ 不改原文（保留 AI 的完整表述，只在后面加注）✓
    _s_txt = _clip_at_sentence((sentiment or "（不可用）").strip(), 500)
    _s_iss = _check_sentiment_facts(sentiment or "", snap)
    if _s_iss:
        _s_txt += "\n⚠️ **事实校验**：" + "；".join(_s_iss)
    secs.append(("📰 情绪面 · %s" % _sent_tag,
                 _AI_ACTION_NOTE + "\n" + _s_txt))
    secs.append("hr")
    _mc = _major_contradiction()
    # 🔴 2026-10-31 精简：2600 → **1200** 字 ✗ ——
    # prompt 要求 ≤800 字，模型实际写 1500+ ✗ ⇒ 简报被归因吃掉 25 行 ✗
    # 截断后仍保留「逐标的 + 风险点 + 仓位合理性」三段主干 ✓
    # 🔴 2026-11-10：截断问题**不是 max_tokens**（已 4096）而是展示层硬切 ✗
    #    ⇒ 改用「**句号处收尾**」的软截断：既不半句断掉，也不让简报无限长 ✓
    # 🔴 2026-11-11 瘦身 P3：prompt 收到 400 字 ⇒ 展示层缓冲同步 **800 → 600** ✓
    #    实测 500 字要求时模型写 750~1100 ⇒ 只靠 prompt 约束不住 ✗
    #    600 = 400 × 1.5（超写 50% 才截），比 800 更硬 ✓
    _attr = (attribution or "（归因生成失败，已降级跳过）").strip()
    # 🔴 2026-11-12 实测：prompt 要求「每标的**一行、不超过 40 字**」✗
    #    模型为了压字数把**句号全省了** ✗ —— 6 行标的全以汉字结尾：
    #      `YINN：中国资产情绪转弱，三倍杠杆放大跌幅` ✗
    #    风险点 3 条也一样 ✗ ⇒ 读起来像断句、像没写完 ✗
    #    ⇒ **展示层补句号** ✓（prompt 约束不住，模型已两次为字数牺牲标点）
    #    ⚠️ 只补「内容行」：标题行（`风险点：`、`①②`）和已有标点的不动 ✓
    def _ensure_period(_txt):
        _o = []
        for _ln in str(_txt or "").splitlines():
            _t = _ln.rstrip()
            if (not _t or len(_t) <= 10
                    or _t.endswith(("。", "！", "？", ".", "!", "?",
                                    "：", ":", "·", "；", ";"))):
                _o.append(_t)
                continue
            _o.append(_t + "。")
        return "\n".join(_o)

    _attr = _ensure_period(_attr)
    # 🔴 2026-11-12 实测：prompt 要求「`风险点：` 单独一行」，模型仍写成
    #    `风险点： · 股票端有效名义敞口…` ✗ —— 第一条拼在了冒号后面 ✗
    #    （后两条倒是 `· ` 开头独立行 ⇒ 视觉割裂 ✗）
    #    ⇒ **展示层硬换行** ✓（比再调 prompt 可靠，模型已两次不遵守）
    _attr = re.sub(r"风险点\s*[:：]\s*[·•・]\s*", "风险点：\n· ", _attr)
    _attr = re.sub(r"风险点\s*[:：]\s*\n?\s*(?=[^\n·•・])", "风险点：\n", _attr)
    _attr_txt = ((_mc + "\n\n" if _mc else "")
                 + _clip_at_sentence(_attr, 600))
    secs.append(("🔍 深度归因 · %s" % _attr_tag, _AI_ACTION_NOTE + "\n" + _attr_txt))
    secs.append("hr")
    secs.append(("⚖️ 裁判裁决 · %s【研究参考】" % _attr_tag,
                 _AI_ACTION_NOTE + "\n"
                 + (judge or "（裁判未生成，已降级；以风控/归因结论为准）").strip()[:1200]))
    secs.append("hr")
    # 🔴 2026-12-01：标题回到「知识库观点佐证」，**不再承诺单一来源** ✗
    #   上一版写「字幕+印象笔记」但内容全是字幕 ⇒ **标题与内容不符** ✗
    #   现在正文分两小节（外部观点 / 自己的记录）⇒ 标题只说明「是佐证」✓
    secs.append(("🧠 知识库观点佐证【研究参考】",
                 _kb_brief_text(kb_evidence(snap))))
    secs.append("hr")
    secs.append(("📎 数据来源", _source_footnote(snap)))
    return secs


#: 因子 → **外部源**文件（只列有发布时滞的；price/breadth 由 features 自算 ✓）
_FACTOR_SOURCE = {
    "putcall": "Data/raw/putcall_daily_latest.csv",
    # 🔴 2026-12-18：**`vix` 的源文件是 `vix.csv`，不是 `vix_history.csv`** ✗✗✗
    #   事故（12-17 简报）：
    #     `VIX 41.4 中性(T-1)〔12-16〕`
    #   而 `vix.csv` 已有 12-17 的 20.38 ✓（VixFactor 用的就是它）
    #   ⇒ 简报的 `〔12-16〕` 是 **`vix_history.csv`** 的最后日期 ✗
    #   ⇒ 那是 `fetch_sentiment.py` 写的（**sentiment.csv 用**），
    #     与 VixFactor **无关** ✗
    #   ⇒ 读者会误以为「VIX 因子停在 12-16」✗
    #
    #   ⚠️ 两个文件不同源：
    #     · `vix.csv`         ← `update_indices()`（每日链步骤 6）
    #                           ⇒ pipeline.load_wide 读它 ✓
    #     · `vix_history.csv` ← `fetch_sentiment.py`（每日链步骤 26）
    #                           ⇒ 只进 sentiment.csv ✗
    #   ⇒ `_factor_source_dates` 应指向 **真正喂给因子的文件** ✓
    "vix": "Data/raw/vix.csv",
    # 🔴 2026-11-25：**去掉 `fed`** ✗
    #   ① `fed` 分数来自 `config.FED_POLICY_PERIODS`（**硬编码政策表**），
    #      不是时间序列 ⇒ 标「源文件日期」语义就是错的 ✗
    #   ② `fedwatch.csv` 的 `date` 列是**会议/事件日期**，不是数据抓取日 ✗
    #   ③ 后果：简报长期显示 `FED 23.0〔11-12〕` ⇒ 读者以为因子停在 11-12 ✗
    #      实际分数自 2026-09-16 起恒为 23.0（政策期未变）✓
    #   ⇒ 不标日期比标错日期好 ✓
}


def _putcall_ratio(main_date):
    """读 `putcall_daily_latest.csv` 的 `total_ratio`（**不晚于 `main_date`**）✓。

    🔴 2026-12-14：简报的 `PUT-CALL 38.0` 是**分位数**，不是原始比值 ✗
      ⇒ 读者看不出「分位在放大噪音」✗
      ⇒ 附上原始 `total_ratio` 让两者对照 ✓

    ⚠️ 必须过滤 `<= main_date` ✗ —— 源文件可能比主数据日**更新**
      （`_factor_source_dates` 的 docstring 里记过同样的坑 ✓）
    """
    try:
        import os

        import pandas as pd

        from fg_system import config
        _p = os.path.join(config.ROOT, "Data", "raw",
                          "putcall_daily_latest.csv")
        if not os.path.isfile(_p):
            return None
        d = pd.read_csv(_p)
        if "date" not in d.columns or "total_ratio" not in d.columns:
            return None
        d["date"] = d["date"].astype(str).str[:10]
        _m = str(main_date)[:10]
        d = d[d["date"] <= _m]
        if not len(d):
            return None
        d = d.sort_values("date")
        _v = d.iloc[-1]["total_ratio"]
        _f = float(_v)
        return _f if _f == _f else None       # NaN 检查 ✓
    except Exception:                         # noqa: BLE001
        return None


def _factor_source_dates(main_date):
    """各因子**源文件**中「**不晚于 `main_date`** 的最后日期」⇒ `{factor: 'YYYY-MM-DD'}` ✓

    🔴 2026-11-17 用户要求：简报的「数据日」要区分**因子实际数据日** ✗
       背景：`features.csv` 对缺失因子做 **forward fill**（容差 4 天）✗
       实测 2026-11-16 的简报写「数据日 2026-11-16」，但
       `PUT-CALL 64.4` 实际是 **2026-11-13** 的值（CBOE 还没发布 11-16）✗
       ⇒ 读者会以为 6 个因子都是 11-16 的 ⇒ 误判数据新鲜度 ✗

    ⚠️ 为什么必须过滤 `<= main_date` ✗（2026-11-17 实测发现）：
       `fedwatch.csv` 的最后一行是 **2026-11-17**（今天抓的）✗
       而 `features.csv` 的主数据日是 **2026-11-16** ✓
       ⇒ 直接取「文件最后日期」会标出 `〔11-17〕`（**比主数据日还新**）✗
       ⇒ 读者会问「数据日 11-16 怎么会有 11-17 的因子」✗
       真相：`features.csv` 的 11-16 行只用 ≤11-16 的数据 ✓

    ⚠️ 只查**外部源**（CBOE / VIX / CME）✗ —— `price` / `breadth` 由
       `features.csv` 自算，数据日必然等于主数据日 ✓ 不必查 ✓
    """
    import os
    import pandas as pd
    from fg_system import config
    _cap = str(main_date)[:10]
    out = {}
    for k, rel in _FACTOR_SOURCE.items():
        p = os.path.join(config.ROOT, rel.replace("/", os.sep))
        if not os.path.exists(p):
            continue
        try:
            df = pd.read_csv(p)
            s = df.iloc[:, 0].dropna().astype(str)
            # 只取「看起来是日期」且「<= 主数据日」的行 ✓
            cand = [v[:10] for v in s
                    if len(v) >= 10 and v[4] == "-" and v[7] == "-"
                    and v[:10] <= _cap]
            if cand:
                out[k] = max(cand)
        except Exception:                 # noqa: BLE001
            continue
    return out


def _factor_breakdown():
    """R1.3 六因子独立分项（确定性）：features.csv 尾行逐因子 分 + 档位 + 方向。

    每因子独立 0-100 档位判定（复用 config.ZONE_EDGES 边界），不参与合成即可独立
    诊断——让简报展示「哪个因子在拉/压指数」。无数据/计算失败返回 None，不编造。
    """
    try:
        import os
        import pandas as pd
        from fg_system import config
        from fg_system.index import factor_score_summary
        path = os.path.join(config.ROOT, "Data", "features.csv")
        row = pd.read_csv(path).tail(1).iloc[-1]
        summary = factor_score_summary(row)
        if not summary:
            return None
        labels = {"vix": "VIX", "term": "TERM", "price": "PRICE",
                  "breadth": "BREADTH", "fed": "FED", "putcall": "PUT-CALL"}
        date = row.get("date")
        # 🔴 2026-11-26 用户裁定方案 A：**窗口不动，但必须写出窗口** ✓
        #   实测：VIX 28.29 在 **756 日窗口**是 97.4% 分位（极度恐惧），
        #   但放全历史（1990-2026，含 2008/2020 的 VIX 82）只有约 70% ✗
        #   ⇒ 同一数值换窗口就换结论 ⇒ 读者必须知道「相对什么」✓
        #   ⚠️ 不改 756：它覆盖一个完整加息—降息小周期，且拉长会让
        #      极端值稀释 ⇒ 「极度恐惧」再也触发不了 ✗
        from fg_system import config as _cfg_rw   # 本模块无全局 config ✓
        _rw = _cfg_rw.RANK_WINDOW
        lines = [f"〔数据日 {date}；档位边界 20/40/60/80；"
                 f"**分位窗口 {_rw} 个交易日（≈{_rw / 252:.0f} 年）**；"
                 f"权重为合成权重〕"]
        # 🔴 2026-10-31 实测：vix/term 缺失多半是**数据源时滞** ✗ ——
        # CBOE 的 T 日数据在每日链 05:30 跑时还没发布；10:22 补抓就有 10-30 ✓
        # ⇒ 回退用**最近一个非空值**并标注 `T-n` ✓
        # 比「数据缺失」有用，且**不编造**（标了差几天 ✓）
        whole = pd.read_csv(path)
        # 🔴 2026-11-10 简报瘦身 P1：原来**每因子一行 + 权重 + 箭头** ✗
        #    6 行 ≈ 250 字，而权重/箭头对决策没有增量信息 ✗
        #    ⇒ 压成一行「VIX 32.6 恐惧 · TERM 6.8 极恐 · …」✓（约 110 字）
        # 🔴 2026-11-17 用户要求：标出**因子实际数据日**（与主数据日不同的才标）✓
        #    实测：主数据日 2026-11-16，但 PUT-CALL 实际是 2026-11-13 的值 ✗
        #    ⇒ 不标的话读者以为 6 个因子都是 11-16 ⇒ 误判新鲜度 ✗
        _main_date = str(date)[:10]
        _src_dates = _factor_source_dates(_main_date)
        toks = []
        # 🔴 2026-11-28：**forward fill 也要标 `(T-n)`** ✗
        #   实测：`PUT-CALL 18.2〔11-25〕` 落后 2 天，但**没有任何 T-n 标记** ✗
        #   根因：`(T-n)` 原来只在「**分数缺失**、回退前值」时标 ✗
        #     而 `features.csv` 已 forward fill ⇒ 分数**看起来存在**（值是旧的）✗
        #     ⇒ 同一个「数据滞后」现象，VIX 标 `(T-1)`、PUT-CALL 只标日期 ✗
        #     ⇒ 读者得自己算「11-27 − 11-25 = 2 天」✗
        #   ⇒ 统一：源日期落后 ≥1 个交易日就标 `(T-n)` ✓
        from fg_system import trading_days as _tdx
        for k, s in summary.items():
            _d = _src_dates.get(k)
            # 只标**与主数据日不同**的（相同不标，避免每项都带日期 ✓）
            _tag = ("〔%s〕" % _d[5:]) if (_d and _d != _main_date) else ""
            _slag = 0
            if _d and _d != _main_date:
                try:
                    _slag = _tdx.session_lag(_d, _main_date)
                except (TypeError, ValueError):
                    _slag = 0
            _lt = "(T-%d)" % _slag if _slag >= 1 else ""
            if s["score"] is None:
                prev, lag = _prev_factor_value(whole, k)
                if prev is None:
                    toks.append("%s —" % labels[k])
                else:
                    # 这条分支的 `(T-n)` 来自「回退了几行」，语义更准 ⇒ 用 `lag`
                    toks.append("%s %.1f(T-%d)%s"
                                % (labels[k], prev, lag, _tag))
                continue
            # 🔴 2026-12-14 用户要求：**PUT-CALL 附带原始 `total_ratio`** ✗
            #   动机：`putcall` 是**分位数**（0-100），而 `total_ratio`
            #     的**历史分布很窄**（约 0.75~1.05）✗
            #     ⇒ 比值微小变化 ⇒ 分位剧烈跳动 ✗
            #     实测（12-14 探针）：
            #       12-09  ratio 0.99 ⇒ 分位 **15.34**
            #       12-10  ratio 0.83 ⇒ 分位 **71.83**
            #       12-11  ratio 0.91 ⇒ 分位 **37.96**
            #     ⇒ 一天内从 15 跳到 72 再跳到 38 ✗
            #   用户裁定：**分位算法不动**（标准做法 ✓）
            #     但简报要**附带原始比值** ⇒ 读者能看出「分位在放大噪音」✓
            _extra = ""
            if k == "putcall":
                _r = _putcall_ratio(_main_date)
                if _r is not None:
                    _extra = "（ratio %.2f）" % _r
            toks.append("%s %.1f %s%s%s%s"
                        % (labels[k], s["score"], s["zone_name"],
                           _lt, _tag, _extra))
        # 有因子滞后时，在首行补一句说明（避免读者不知道〔MM-DD〕是什么意思）
        _lagged = [(labels[k], _src_dates[k]) for k in summary
                   if _src_dates.get(k) and _src_dates[k] != _main_date]
        if _lagged:
            _note = "；〔MM-DD〕= 该因子**源文件**最后日期（features 已 forward fill 到主数据日）"
            lines[0] = lines[0].rstrip("〕") + _note + "〕"
        return lines[0] + "\n" + " · ".join(toks)
    except Exception:
        return None


def _source_footnote(snap):
    """简报脚注：关键数字一律可指回来源文件与日期。"""
    fg_date = (snap.get("fg") or {}).get("date", "—")
    parts = [
        f"指数/因子: features.csv(数据日 {fg_date})",
        "熔断/弹药: state.json",
        f"持仓: positions.csv(快照 {snap.get('date', '—')})",
        "守猪待兔: shoutu_fng.csv",
        "美联储: federalreserve.gov + fedwatch.csv",
        "情绪: vix_history/funding_rate.csv",
    ]
    # 🔴 2026-11-30：**目标仓位走了回退 ⇒ 脚注必须说** ✗
    #   `target_position_raw` 缺失时会静默退回 shift 后的旧口径（滞后 1 天）✗
    #   而「回退生效」与「新值恰好等于旧值」在简报上**一模一样** ✗
    #   ⇒ 在脚注里显式标出来，让读者知道「这个目标仓位是旧口径」✓
    if snap.get("_tp_fallback"):
        parts.append("🔴 **目标仓位=旧口径**（features 缺 "
                     "`target_position_raw`，滞后 1 交易日）⇒ 偏离被低估 "
                     "⚠️ 重跑 `run_pipeline` 修复 ✓")
    # 🔴 2026-11-05 用户裁定（方案 B）：**统一在脚注说明时区** ✓
    #    为什么不全篇逐处标注 ✗：
    #      简报里 4 类日期混着两种时区 ✗ 逐处加会显著拉长文本 ✗
    #      - `features.csv` / `positions.csv` / 简报标题 ⇒ **美东**（美股收盘日 ✗）
    #      - `shoutu_fng.csv` 的抓取日 ⇒ **北京**（脚本 `date.today()` ✗）
    #      - FOMC / 纪要 / 宏观日历 ⇒ **美东**（官方日程 ✗）
    #    ⇒ 一行说明覆盖全部 ✓
    parts.append("⚠️ 时区：除标注「北京」外，日期均为美股收盘日（美东）")
    return " · ".join(parts)


# ---------------------------------------------------------------- 知识库观点佐证
_KB_THEMES = {
    "vix": "vix volatility fear option",
    "term": "yield curve term structure bond rates",
    "price": "price momentum trend following",
    "breadth": "market breadth internals sentiment indicators",
    "fed": "federal reserve monetary policy rate cuts inflation",
}


def kb_evidence(snap, n=2):
    """简报佐证：按当日档位/因子主题检索 YouTube 知识库，取 n 条最相关观点。
    返回 list[dict(channel,title,date,score,snippet)]，失败返回 None（不阻塞简报）。"""
    try:
        sys.path.insert(0, str(REPO / "scripts"))
        from kb_search import search_results
    except Exception as e:
        print(f"[kb] 导入失败: {e}")
        return None
    # 🔴 2026-10-30 用户裁定：**按标的匹配** ✓ —— 原来用泛化主题
    # （"market sentiment psychology" / "leveraged etf risk decay"）✗
    # ⇒ 命中的全是 RaynerTeo / ChatWithTraders 的泛泛交易心理 ✗，
    #   与当天持仓毫无关系 ✗（实测 0.607/0.644 两条纯噪音 ✗）。
    queries = []
    pos = [r for r in (snap.get("positions") or []) if r.get("mv")]
    for r in sorted(pos, key=lambda x: -(x.get("mv") or 0))[:3]:
        sym0 = str(r.get("symbol") or "").upper().replace("-USDT", "")
        term = KB_SYMBOL_TERMS.get(sym0)
        if term:
            # 🔴 2026-12-01：**带上中文版** ✗
            #   `queries` 从 `[str]` 改为 `[(sym, en, zh)]` ✗
            #   理由：笔记是中文，英文 query 跨语言匹配分数低（实测 < 0.576）✗
            queries.append((sym0, term, KB_SYMBOL_TERMS_ZH.get(sym0, "")))
    # 全都没命中 ⇒ 回退到「杠杆 ETF 风险」这一条（保底，仍与持仓相关 ✓）
    if not queries and pos:
        queries.append(("", "leveraged etf volatility decay risk", ""))
    seen, ext, own = set(), [], []
    skip_titles = ("react to", "tiktok", "challenge", "try not to")
    # 🔴 2026-12-01：**每个 symbol 中英各查一次** ✗
    #   实测：英文 query 下笔记 score < 0.576（挤不进前 4），
    #     而中文 query 能让中文笔记拿到高分 ✓
    #   ⚠️ 查询次数翻倍（3 symbol × 2 语言 = 6 次）⇒ 约 10s ✗
    #     但佐证段是「可选增强」，10s 可接受 ✓
    for _sym, _en, _zh in queries[:3]:
      for q in (_en, _zh):
        if not q:
            continue
        # 2026-10-31：片段必须提到该主题的**实体词** ✓
        # （0.602 的「比特币减半科普」语义相似但不是讲持仓逻辑 ✗）
        ents = (KB_QUERY_ENTITIES.get(q) or KB_QUERY_ENTITIES_ZH.get(q) or ())
        # 🔴 2026-12-01：**`source="all"`** —— 让印象笔记也进佐证 ✓
        #   印象笔记已入 ChromaDB 集合 `yinxiang`（320 块 / 134 篇）✗
        #   但 `kb_search` 默认只查 `yt_trading` ⇒ 笔记**永远不出现在简报里** ✗
        #   ⇒ 这里显式传 `all`（字幕 + 笔记合并按相关度排序）✓
        #   ⚠️ 只改**本段**（知识库观点佐证）✗
        #      `kb_context`（863）与告警复用函数（3190）保持 `yt` ✓
        #      理由：那两处是「给 AI 喂背景」，混入个人笔记会污染归因 ✗
        # 🔴 2026-12-01：`n=4` → **`n=6`** ✗
        #   现在要**分两桶**（ext / own）各取 n 条 ⇒ 每桶都要有候选 ✗
        #   若仍取 4，笔记被 `wechat_article` 挤到第 5-6 位就**永远进不了桶** ✗
        for r in search_results(q, n=6, source="all"):
            key = r["title"]
            if key in seen or r["score"] < 0.45:
                continue
            if any(s in key.lower() for s in skip_titles):
                continue
            if ents:
                blob = ((r.get("snippet") or "") + " "
                        + (r.get("title") or "")).lower()
                if not any(e in blob for e in ents):
                    continue
            seen.add(key)
            # 🔴 2026-12-01：**分两桶，不再合并排序** ✗
            #   事故：标题改成「字幕+印象笔记」后，佐证段**一条笔记都没有** ✗
            #   根因（查证后）：**不是权重问题，是语言不匹配** ✗
            #     `KB_SYMBOL_TERMS` 的 query **全是英文**
            #       （`"YINN": "china large cap stocks policy stimulus"`）
            #     而印象笔记 101 篇是**中文** ⇒ 跨语言检索天然吃亏 ✗
            #     而 `wechat_article` 那 7 篇是**人工提炼的中文要点**，
            #       含 `BTC/ETF/RWA` 等英文术语 ⇒ 跨语言匹配反而更好 ✗
            #   ⇒ 「加权 +0.05」补偿不了语言差异（实测笔记 score < 0.576）✗
            #   ⇒ **分开展示**：外部观点 / 自己的记录，各取 n 条 ✓
            #     好处：两边都看得到，且读者知道哪个是别人的、哪个是自己的 ✓
            (own if r.get("kind") == "yx" else ext).append(r)
    ext.sort(key=lambda x: -x["score"])
    own.sort(key=lambda x: -x["score"])
    if not ext and not own:
        return None
    return {"ext": ext[:n], "own": own[:n]}


def kb_note(query, n=1, max_len=100):
    """通用知识库观点提取：单主题查询取最高分观点，压缩 ≤max_len。
    返回单条文本（含来源与相关度），失败/无命中返回 ''。供异动告警等场景复用。"""
    import re as _re
    try:
        sys.path.insert(0, str(REPO / "scripts"))
        from kb_search import search_results
    except Exception:
        return ""
    skip = ("react to", "tiktok", "challenge", "try not to")
    for r in search_results(query, n=4):
        if r["score"] < 0.45:
            continue
        if any(s in (r["title"] or "").lower() for s in skip):
            continue
        snip = (r["snippet"] or "").replace("\n", " ").strip()
        snip = _re.sub(r"^[A-Za-z]{1,3}\s+", "", snip)
        if len(snip) > max_len:
            snip = snip[:max_len] + "…"
        return f"【{r['channel']}】《{r['title']}》相关度{r['score']}：{snip}"
    return ""


def _llm_tag(url, model):
    """把「URL + 模型」压成一句**人能读的通道名** ✓（2026-10-31）。

    🔴 硬编码标签会过期 ✗ —— 简报里曾长期写「Hermes(GLM)」
    「DeepSeek(NVIDIA NIM)」「OpenClaw云端(NVIDIA NIM)」，
    而实际三个通道**全部已切到 DeepSeek** ✗ ⇒ 标题误导读者 ✗。
    ⇒ 改成从**运行时配置**推导 ✓：换供应商只改环境变量，标题自动跟着变 ✓。
    """
    u = str(url or "")
    m = str(model or "")
    short = m.split("/")[-1] if m else "未知模型"
    if "deepseek.com" in u:
        return "DeepSeek（%s）" % short
    if "nvidia" in u.lower() or "nim" in u.lower():
        return "NVIDIA NIM（%s）" % short
    if "127.0.0.1" in u or "localhost" in u:
        return "本地（%s）" % short
    return short


def _kb_brief_text(ev):
    """佐证节正文（飞书富文本/Markdown 共用，压缩单条 ≤110 字）。

    🔴 2026-12-01：**分两小节**（`ev` 从 list 改为 dict）✗
      `{"ext": [...], "own": [...]}`
      · `ext` = 外部观点（YouTube 字幕 + `wechat_article` 手工要点）
      · `own` = 自己的记录（印象笔记）
      理由：`KB_SYMBOL_TERMS` 的 query 是**英文**，而笔记是**中文** ⇒
        跨语言检索天然吃亏（实测笔记 score < 0.576，挤不进前 4）✗
        「加权」补偿不了语言差异 ⇒ **分开展示**，各取 n 条 ✓
      ⚠️ 兼容旧调用：若 `ev` 是 list，当成纯 `ext` 处理（不崩）✓
    """
    if isinstance(ev, dict):
        ext = list(ev.get("ext") or [])
        own = list(ev.get("own") or [])
    else:
        ext, own = list(ev or []), []
    if not ext and not own:
        return "（知识库不可用或未命中）"
    import re
    # 2026-10-29：**相关度阈值 0.7** ✗ —— 实测 0.607/0.644 命中过两段泛泛的
    # 交易心理（RaynerTeo / ChatWithTraders），与当天持仓毫无关系 ✗ ⇒ 宁缺毋滥 ✓
    def _fmt(hs):
        """把一组命中格式化成行；分数不足的丢掉 ✓"""
        out = []
        for h in hs:
            if float(h.get("score") or 0) < KB_MIN_SCORE:
                continue
            snip = h["snippet"].replace("\n", " ").strip()
            # 去掉开头孤立截断词（VTT 切片常以 1-3 字母开头）
            # ⚠️ 只对 ASCII 开头生效 ⇒ 中文笔记不受影响 ✓
            snip = re.sub(r"^[A-Za-z]{1,3}\s+", "", snip)
            # 跳过寒暄，定位首个完整句子边界
            # ⚠️ 这是**英文**规则（`. ` + 大写字母）⇒ 中文笔记无匹配 ⇒ 原样保留 ✓
            m = re.search(r"[.!?]\s+[A-Z\"'“]", snip[40:])
            if m:
                snip = snip[40 + m.start():]
            if len(snip) > 110:
                snip = snip[:110] + "…"
            date = h["date"] if h["date"] and h["date"] != "NA" else "日期NA"
            # ⚠️ 笔记的 `date` 是**导入日**（API 无创建时间）⇒ 标「导入」
            _d = ("导入 %s" % date) if h.get("kind") == "yx" else date
            out.append(f"【{h['channel']}】《{h['title']}》"
                       f"（{_d}, 相关度{h['score']}）\n“{snip}”")
        return out

    ext_l, own_l = _fmt(ext), _fmt(own)
    if not ext_l and not own_l:
        return "（本次无相关度 ≥ %.1f 的知识库观点）" % KB_MIN_SCORE
    parts = []
    if ext_l:
        parts.append("**外部观点**（字幕 + 公众号要点）\n" + "\n".join(ext_l))
    if own_l:
        parts.append("**自己的记录**（印象笔记）\n" + "\n".join(own_l))
    return "\n\n".join(parts)


def _minutes_since(ts):
    """`YYYY-MM-DDTHH:MM[:SS]` 距今**多少分钟** ✓（解析失败返回 `None`）。

    用途：判断 `realtime_state.json` 里的价格是不是**旧值** ✓
    （2026-11-10：BTC 停在 11-09 22:07 的 83489.7 却当成实时价 ✗）
    """
    s = str(ts or "").strip()
    if not s:
        return None
    import datetime as _dt
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M"):
        try:
            t = _dt.datetime.strptime(s[:19], fmt)
            return (_dt.datetime.now() - t).total_seconds() / 60.0
        except ValueError:
            continue
    return None


def _date_label(snap):
    """标题日期：**指数日在前、持仓日在后** ✓（2026-10-29 用户裁定方案 ②）。

    原来只写 `snap["date"]`（持仓快照日）✗ —— 持仓同步失败那天，标题显示 10-26
    而正文的贪恐指数是 10-27 的 ✗（`verify_brief` 因此报「数据不同步」✗）。
    两个日期都写出来，谁也不冒充谁 ✓。

    指数日放**前**是有意的：`verify_brief` 取标题后第一个日期做比对 ✓
    ⇒ 现在取到的就是指数数据日，与 features 尾行一致，那条 WARN 自然消失 ✓。
    """
    idx = str(snap.get("index_date") or "")
    pos = str(snap.get("date") or "")
    if idx and pos and idx != pos:
        return "%s（指数）/ %s（持仓）" % (idx, pos[5:])
    return idx or pos


def _gen_suffix(snap):
    """生成日与数据日不同 ⇒ 标题补「（生成 MM-DD）」✓（2026-11-23 事故）。

    🔴 四份简报（11-20~11-23）标题全是「2026-11-20」✗
       读者在 11-23 打开会以为是最新读数 ✗
    ⚠️ 只加在**标题末尾** —— `verify_brief` 取标题里**第一个**日期做比对 ✓
    """
    import datetime as _dt
    idx = str(snap.get("index_date") or "")[:10]
    today = _dt.date.today().isoformat()
    if not idx or idx == today:
        return ""
    return "（生成 %s）" % today[5:]


def _brief_title(snap, cont=False):
    """简报标题正文（飞书 + markdown **共用**）✓。

    🔴 2026-11-23 事故：`_gen_suffix` 只加在 markdown 的 `build_brief` 上 ✗
       而飞书富文本是**另一处**拼标题（`📊 多智能体投研简报 …`）✗
       ⇒ 用户看到的推送里没有「（生成 MM-DD）」✗
       ⇒ 抽成共用函数，两条路径都走这里，避免再漏 ✓
    """
    return ("多智能体投研简报 %s%s%s"
            % (_date_label(snap), _gen_suffix(snap),
               "（续 · 分析参考）" if cont else ""))


def build_brief(snap, sentiment, attribution, judge, news=None):
    from fg_system import fed as _fed
    _fctx = _fed.fed_context()
    _warn = _freshness_block(snap)
    lines = [
        "# " + _brief_title(snap),
        "",
    ]
    if _warn:
        lines += ["## ⚠️ 数据新鲜度", _warn, "", "---", ""]
    # 2026-10-29：md 版也带上健康块 ✗ —— 原来只有飞书富文本有，
    # 归档的 .md 看不到「缺什么」✗
    lines += ["## 🔌 数据源健康",
              _data_health_block(snap, sentiment, attribution, judge), "", "---", ""]
    lines += [
        "## 市场快照",
        "```",
        build_snapshot_lines(snap),
        "```",
        "",
    ]
    _risk_sec = risk_brief_text(snap)
    if _risk_sec:
        lines += ["## 🛡️ 风控仓位（1%风险规则）", _risk_sec, ""]
    _stress_sec = _stress_section(snap)
    if _stress_sec:
        lines += ["## 🩺 压力测试（能不能扛住 -50%）【研究参考】", _stress_sec, ""]
    _act_sec = action_brief_text(snap)
    if _act_sec:
        lines += ["## 📉 减仓操作（双引擎：价格风控 × 贪恐系数）【研究参考】", _act_sec, ""]
    _plan_sec = position_plan_brief(snap)
    if _plan_sec:
        lines += ["## 📐 建仓/加仓计划【研究参考】", _plan_sec, ""]
    _bc = behavior_checklist(snap)
    if _bc:
        _bc = _bc + "\n" + _PERSPECTIVE_PROMPTS
        lines += ["## 🧠 行为检查清单【研究参考】", _bc, ""]
    lines += [
        "## 🏛️ 美联储动态",
        _fed.fed_brief_text(_fctx),
        "",
        "## 市场快讯",
        news_text(news) if news else "（新闻源不可用）",
        "",
        "## 情绪面分析（%s）" % _llm_tag(HERMES_URL, HERMES_MODEL),
        _AI_ACTION_NOTE + "\n"
        # 🔴 2026-11-11：同 `build_brief_sections`，情绪面收到 500 字 ✓
        + _clip_at_sentence(
            (sentiment or "（跳过：Hermes 不可用）").strip(), 500),
        "",
        "## 深度归因（%s）" % _llm_tag(NIM_URL, NIM_MODEL),
        _AI_ACTION_NOTE + "\n"
        + ((_major_contradiction() or "") + "\n\n" if _major_contradiction() else "")
        + (attribution or "（跳过：%s 不可用）"
           % _llm_tag(NIM_URL, NIM_MODEL)).strip()[:3000],
        "",
        "## 裁判裁决（%s）【研究参考，非实盘指令】"
        % _llm_tag(NIM_URL, NIM_MODEL),
        _AI_ACTION_NOTE + "\n"
        + (judge or "（跳过：裁判不可用）").strip()[:1200],
        "",
        "## 🧠 知识库观点佐证（YouTube 9频道）【研究参考，非实盘指令】",
        _kb_brief_text(kb_evidence(snap)),
        "",
        "## 📎 数据来源",
        _source_footnote(snap),
        "",
        "> 分级：🟢实盘动作=已采纳规则执行 · 🟡研究参考=模型分析不直接执行 · ⚪待验证=假说观察中",
        "> 由 scripts/invest_research.py 自动生成 · 仅供个人研究，不构成投资建议",
    ]
    return "\n".join(lines)


def push_feishu(text):
    return _send_feishu("text", {"text": text})


def push_feishu_rich(title, sections):
    """飞书富文本 post：标题 + 分区（加粗标题行 / 分隔行 / 正文行）。
    post 消息仅支持 text/a/at/img 元素（不支持 hr），用分隔文本行代替。"""
    content = []
    for sec in sections:
        if sec == "hr":
            content.append([{"tag": "text", "text": "——————" * 4}])
            continue
        head, body = sec
        content.append([{"tag": "text", "text": head, "style": ["bold"]}])
        for line in (body or "").splitlines():
            if line.strip():
                content.append([{"tag": "text", "text": line.strip()}])
    payload = {"post": {"zh_cn": {"title": title, "content": content}}}
    return _send_feishu("post", payload)


def _send_feishu(msg_type, content_obj):
    app_id, app_secret = _read_feishu_creds()
    token_req = urllib.request.Request(
        "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
        data=json.dumps({"app_id": app_id, "app_secret": app_secret}).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    token = json.loads(urllib.request.urlopen(token_req, timeout=15).read())["tenant_access_token"]
    msg_url = "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=open_id"
    body = {"receive_id": FEISHU_OPEN_ID, "msg_type": msg_type,
            "content": json.dumps(content_obj, ensure_ascii=False)}
    msg_req = urllib.request.Request(
        msg_url, data=json.dumps(body, ensure_ascii=False).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    resp = json.loads(urllib.request.urlopen(msg_req, timeout=15).read())
    return resp.get("code") == 0, resp.get("msg", resp)


#: 单个 AI 阶段的上限（秒）✓ —— 超了就**降级跳过**，不许拖死整条简报 ✗
#: 2026-10-29 实测：三个阶段并发仍突破 600 秒 ⇒ 说明有阶段会长时间挂住 ✗。
STAGE_TIMEOUT = 240


def _run_stages(snap, kb=None):
    """并发跑三个**互不依赖**的阶段：新闻 / Hermes 情绪 / NIM 归因 ✓。

    🔴 `stage_judge` **不能**并发 ✗ —— 它的入参就是 `sentiment` 与 `attribution`
    的产出（裁判要在两者之上做判断）⇒ 必须等它们回来 ✓。

    2026-10-29 实测：一次简报 **478 秒**，绝大部分耗在这三个串行等待上 ✗
    （每个阶段都是一次 2~3 分钟的 LLM 调用）。三个并行后只剩**最慢那个**的时长 ✓。

    每个阶段还有 **`STAGE_TIMEOUT` 上限** ✓ —— 超了就降级为 None（简报照发，
    写「（跳过：X 超时）」）✗ 而不是把整条链拖死 ✗（2026-10-29 实测并发版仍破 600s ✗）。

    失败语义与串行版完全一致 ✓：任何一个阶段抛错 ⇒ 只把该阶段置 None 并打一行日志，
    其余阶段照常 ✓（下游 `build_brief_sections` 会写「（跳过：X 不可用）」占位 ✓）。
    """
    def _log(line):
        """阶段级日志落盘 ✓ —— 被外层超时杀掉时**还能知道卡在哪一步** ✗。

        2026-10-29 实测：队列动作 600 秒超时，`subprocess` 杀进程 ⇒ stdout 全丢 ✗
        ⇒ 只知道「超时」，不知道卡在新闻还是 LLM ✗。

        🔴 必须**串行写** ✗ —— 三个线程同时 `open(..., "a")` 在 Windows 上会
        偶发 sharing violation（PermissionError）⇒ 被 `except OSError` 吞掉
        ⇒ 日志少一行 ✗（2026-10-29 测试实测：`done 新闻抓取` 时有时无 ✗）。
        """
        try:
            d = os.path.join(REPO, "Data", "health")
            os.makedirs(d, exist_ok=True)
            with _LOG_LOCK:
                with open(os.path.join(d, "invest_stages.log"), "a",
                          encoding="utf-8") as fh:
                    fh.write("%s %s\n" % (time.strftime("%H:%M:%S"), line))
        except OSError:
            pass

    def _guarded(label, fn):
        _log("start %s" % label)
        try:
            r = fn()
            _log("done  %s" % label)
            return r
        except Exception as exc:                       # noqa: BLE001
            _log("fail  %s: %s" % (label, exc))
            print("%s失败: %s" % (label, exc))
            return None

    jobs = {
        "news": ("新闻抓取", lambda: fetch_news(snap)),
        "sentiment": ("Hermes 阶段", lambda: stage_sentiment(_read_hermes_key(), snap)),
        "attribution": ("NIM 阶段",
                        lambda: stage_attribution(_read_llm_key(), snap, kb=kb)),
    }
    # 端口预检 ✓ —— 三个阶段各自的本机入口，服务没起就**秒跳过** ✗
    # （2026-10-29：代理恢复后仍 240s 超时 ⇒ 「网络通」不等于「服务在」✗）
    down = {}
    if HERMES_ADDR and not _port_ok(*HERMES_ADDR):
        down["sentiment"] = "Hermes %s:%d 未监听" % HERMES_ADDR
    if PROXY_ADDR and not _port_ok(*PROXY_ADDR):
        down["attribution"] = "代理 %s 未监听" % PROXY
    for _k, _why in down.items():
        _log("skip  %s: %s" % (_k, _why))
        print("[preflight] %s ⇒ %s，跳过（不耗阶段超时）" % (_k, _why))
    jobs = {k: v for k, v in jobs.items() if k not in down}

    # 🔴 2026-10-29 用户裁定：**单阶段卡住就降级跳过** ✗，不许拖死整条简报 ✗
    # 用 daemon 线程而不是 ThreadPoolExecutor ✗ —— 后者退出时会 join 所有
    # 未完成线程 ⇒ 一个挂死的 HTTP 调用照样把进程拖住 ✗（Python 无法杀线程 ✓，
    # 只能不 join + daemon，让进程能正常退 ✓）。
    # 记下这次用的代理 ✓ —— 下次再超时，一眼能看出是不是代理/端口的问题 ✗
    _log("proxy=%s stage_timeout=%ds" % (PROXY or "(none)", STAGE_TIMEOUT))
    out, timed_out = {}, set()

    def _worker(key, label, fn):
        out[key] = _guarded(label, fn)

    threads = []
    for key, (label, fn) in jobs.items():
        t = threading.Thread(target=_worker, args=(key, label, fn), daemon=True)
        t.start()
        threads.append((key, label, t))

    deadline = time.time() + STAGE_TIMEOUT
    for key, label, t in threads:
        t.join(max(0.0, deadline - time.time()))
        if t.is_alive():
            timed_out.add(key)
            _log("timeout %s (>%ds) ⇒ 降级跳过" % (label, STAGE_TIMEOUT))
            print("%s超时（>%ds）⇒ 降级跳过" % (label, STAGE_TIMEOUT))
    return tuple(None if k in timed_out else out.get(k)
                 for k in ("news", "sentiment", "attribution"))


#: 🔴 2026-12-02：**裁判多次采样** ✗
#   事故（`determinism_test.py` 实测，同一 `snap` 连跑两次）：
#     · `temperature=0` ⇒ 归因 190/198 字、裁判 247/184 字，**全不同**
#     · 再加 `seed=42` ⇒ **仍然不同**，评级「强烈减仓」vs「减仓」✗
#   根因：`deepseek-flash` 是**推理模型**（有 `reasoning_content`）
#     ⇒ 思维链采样**不受 `temperature` / `seed` 控制** ✗
#   ⇒ 用户裁定（方案 C）：**接受不确定，但显式暴露** ✓
#     即：跑 `JUDGE_VOTES` 次，取**多数**作正文，并标出**分布** ✓
#     · 全一致 ⇒ `✅ 采样一致（3/3）`
#     · 不一致 ⇒ `⚠️ 采样分布：强烈减仓×2 / 减仓×1（**结论不稳定**）`
#   ⚠️ 代价：多 2 次 LLM 调用（约 +10s）✗ 但比「假装确定」诚实 ✓
JUDGE_VOTES = 3
_RE_RATE = re.compile(r"评级[:：]\s*(\S+)")
#: 评级档位的**保守度顺序**（小=更保守）✓ 用于「区间」的两端 ✓
_RATE_ORDER = ("强烈减仓", "减仓", "持有", "加仓", "强烈加仓")


def stage_judge_vote(nim_key, snap, sentiment, attribution, votes=JUDGE_VOTES):
    """裁判**多次采样**：返回 `(正文, 分布说明)` ✓

    · 正文 = 评级为**多数**的那一份（没有多数则取第一份）✓
    · 分布说明 = `强烈减仓×2 / 减仓×1` 这样的字符串 ✓
    """
    outs = []
    for _i in range(max(votes, 1)):
        try:
            o = stage_judge(nim_key, snap, sentiment, attribution)
            if o and str(o).strip():
                outs.append(str(o))
        except Exception as e:                     # noqa: BLE001
            print("[judge] 第 %d 次采样失败：%s: %s"
                  % (_i + 1, type(e).__name__, str(e)[:120]), file=sys.stderr)
    if not outs:
        return None, ""

    counts = {}
    order = []
    for o in outs:
        m = _RE_RATE.search(o)
        k = m.group(1) if m else "?"
        counts[k] = counts.get(k, 0) + 1
        if k not in order:
            order.append(k)
    dist = " / ".join("%s×%d" % (k, counts[k]) for k in order)

    def _sev(k):
        """保守度序号（小=更保守）✓ 未知值排最后"""
        return _RATE_ORDER.index(k) if k in _RATE_ORDER else 99

    keys = sorted(counts, key=_sev)        # 保守 → 激进
    heavy = keys[0]                        # 最保守
    light = keys[-1]                       # 最激进
    # 🔴 2026-12-02：**改成输出「区间」** ✗
    #   事故（三次同数据跑，数字完全一样）：
    #     11:04 强烈减仓（2:1）→ 11:34 减仓（3:0）→ 15:07 强烈减仓（3:0）✗
    #   ⇒ 评级在**两个相邻档位之间摇摆**，两次都是「3/3 一致」但结论相反 ✗
    #   ⇒ 单值输出会假装确定 ⇒ **改成区间** ✓
    #     · 全一致 ⇒ 单值（如 `减仓`）
    #     · 不一致 ⇒ `减仓 ~ 强烈减仓`（**从轻到重**）✓
    #   ⚠️ 正文取**最保守**的那份（宁可严，不可松）✓
    if len(counts) == 1:
        rate_line = heavy
        body = outs[0]
        note = ("✅ 本次 %d 次一致（**仅同一时刻的 %d 次** ⇒ "
                "不代表跨时间稳定；实测同数据三次跑曾在"
                "「减仓」与「强烈减仓」间摇摆）" % (len(outs), votes))
    else:
        rate_line = "%s ~ %s" % (light, heavy)
        body = next((o for o in outs
                     if (_RE_RATE.search(o).group(1)
                         if _RE_RATE.search(o) else "?") == heavy), outs[0])
        # 🔴 2026-12-02：**另一份的理由也要给** ✗
        #   原来只给最保守那份 ⇒ 「减仓」那份的理由被**完全丢弃** ✗
        #   ⇒ 读者看到斩钉截铁的语气，会以为结论就是「强烈减仓」✗
        #   ⇒ 而区间明明承认了不确定 ⇒ **自相矛盾** ✗
        #   ⇒ 在 `⚠️ 区间` 行里附上另一份的**理由要点**（压缩到 80 字）✓
        _other = next((o for o in outs
                       if (_RE_RATE.search(o).group(1)
                           if _RE_RATE.search(o) else "?") == light), None)
        _or_txt = ""
        if _other:
            _m = re.search(r"理由[:：]\s*(.+?)(?:\n|$)", _other)
            if _m:
                _or_txt = _m.group(1).strip()[:80]
        note = ("⚠️ **区间**：%s（采样 %s，%d 次）\n"
                "   · 正文用**最保守**的「%s」（以风控数字为准）\n"
                "   · 另一份「%s」的理由：%s"
                % (rate_line, dist, len(outs), heavy, light,
                   _or_txt or "（未取到）"))
    # 把正文首行的 `评级: xxx` 换成区间（正文取的是最保守那份，首行会写成单值）
    # ⚠️ 本文件的 `_RE_RATE` 是 `(\S+)` ⇒ **不吃行尾换行** ⇒ 替换串**不要补 `\n`** ✗
    #   （补了会多一个空行：实测 body 变成 4 行而非 3 行）
    #   ⚠️ 诊断脚本里的 `_RE_RATE` 才是 `(.+?)(?:\n|$)`（为匹配区间而改的）✗
    #      两处正则**不同**，改动时别混淆 ✓
    body = _RE_RATE.sub("评级: " + rate_line, body, count=1)
    return body, note


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只产出简报不推送飞书")
    ap.add_argument("--kb", default=None, help="L3.5 可选引用知识库观点（如 '杠杆ETF 风险管理'；注入归因参考，不改判决）")
    args = ap.parse_args()

    snap = build_snapshot()
    # 文件名按**指数数据日** ✓（那才是这份简报在讲的那天）；
    # 持仓日落后时不再出现「10-27 的简报存成 10-26」✗
    # ⚠️ 括号不能省 ✗ —— `/` 与 `%` 同优先级且左结合 ⇒ `REPO / "…%s" % x`
    # 会先算 `(Path) % x`（TypeError: Path % str ✗）
    brief_path = REPO / "Data" / ("invest_brief_%s.md" % (
        snap.get("index_date") or snap["date"]))

    judge = None
    # 2026-10-29：三个独立阶段并发 ✓（串行时一次简报 478 秒 ✗）
    news, sentiment, attribution = _run_stages(snap, kb=args.kb)
    # 裁判也走 NIM 通道 ⇒ 代理端口没起就秒跳过 ✓（别白等 180 秒 ✗）
    if PROXY_ADDR and not _port_ok(*PROXY_ADDR):
        print("[preflight] 代理 %s 未监听 ⇒ 跳过裁判阶段" % PROXY)
    else:
        try:
            # 🔴 2026-12-02：**多次采样取多数 + 标出分布** ✗
            #   单次调用 ⇒ 评级随机（实测「强烈减仓」vs「减仓」）✗
            #   ⇒ `stage_judge_vote` 跑 3 次，多数作正文，
            #     并在正文末尾附「采样分布」说明 ✓
            judge, _jvote_note = stage_judge_vote(
                _read_llm_key(), snap,
                sentiment or "（无）", attribution or "（无）")
            if judge and _jvote_note:
                judge = str(judge).rstrip() + "\n" + _jvote_note
        except Exception as e:
            print("OpenClaw 阶段失败:", e)

    brief = build_brief(snap, sentiment, attribution, judge, news)
    brief_path.write_text(brief, encoding="utf-8")
    print(f"简报已写入: {brief_path}")

    # ---- Harness 模式落地 #1/#2/#6：外验证门（Policy-as-Code）----
    # 阻断级失败（结构缺失/数字不可追溯/无日期）→ 跳过推送，人工核查
    try:
        from verify_brief import verify_and_report
        blocked = verify_and_report(brief, snap)
    except Exception as e:
        print(f"[verify] 验证门异常（放行但记录）: {e}")
        blocked = False

    if args.dry_run:
        print(brief[:500])
        return

    # ---- #7 Agent-Maintained Memory：沉淀决策日志（人工门控）----
    try:
        from decision_log import append as _dl_append
        _dl_append(snap, judge)
    except Exception as e:
        print(f"[decision-log] 沉淀失败: {e}")

    # ---- #5 Lineage Compaction：简报轮转归档（保留 7 天）----
    try:
        from archive_briefs import archive as _archive
        _archive(keep_days=7)
    except Exception as e:
        print(f"[archive] 归档失败: {e}")

    if blocked:
        print("[verify] 简报存在阻断级问题，跳过飞书推送（请先核查 last_brief_check.json）")
        return 2
    # 🔴 2026-10-29：**任一阶段缺失也照发** ✓ —— `build_brief_sections` 早就给每个
    # 缺失阶段写了「（跳过：X 不可用）」占位 ✓，这里却把**整条简报**都扣下不发 ✗
    # ⇒ 用户连续两天收不到简报、且没有任何提示 ✗（与模块 docstring
    # 「任一阶段失败自动降级」自相矛盾 ✗）。只在**三个全缺**时留一行日志 ✓。
    if not (sentiment or attribution or judge):
        print("[degrade] 三个 AI 阶段全缺 ⇒ 仍按占位版本推送（不再静默不发）")
    # 🔴 2026-11-17 用户定方案 B：**按「决策 / 参考」切成 2 条** ✓
    #    第 1 条 = 决策相关（数据源健康 / 心理 / 市场快照 / 风控 / 减仓 /
    #              建仓 / Human3.0 / 六因子 / 美联储 / 新闻）✓
    #    第 2 条 = 分析参考（情绪面 / 归因 / 裁判 / 行为清单 / 知识库 / 来源）✓
    #    切分点：第一个「📰 情绪面」段之前 ✓
    #    理由：三段 AI 都标着「不产生动作」✗ 却占了 60% 篇幅 ⇒ 分开放 ✓
    _secs = build_brief_sections(snap, sentiment, attribution, judge, news)
    _title = "📊 " + _brief_title(snap)
    _split = len(_secs)
    for _i, _s in enumerate(_secs):
        if isinstance(_s, tuple) and _s[0].startswith("📰 情绪面"):
            _split = _i
            break
    if 0 < _split < len(_secs):
        _p1, _p2 = _secs[:_split], _secs[_split:]
        while _p1 and _p1[-1] == "hr":       # 第 1 条末尾不留悬空分隔线
            _p1.pop()
        ok1, msg1 = push_feishu_rich(_title, _p1)
        ok2, msg2 = push_feishu_rich("📊 " + _brief_title(snap, cont=True), _p2)
        ok, msg = (ok1 and ok2), (msg1 if not ok1 else msg2)
        print(f"飞书富文本推送: {'成功（2 条）' if ok else f'失败 {msg}'}")
    else:                                     # 找不到切分点 ⇒ 退回单条（不丢内容）
        ok, msg = push_feishu_rich(_title, _secs)
        print(f"飞书富文本推送: {'成功' if ok else f'失败 {msg}'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
