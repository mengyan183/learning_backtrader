# -*- coding: utf-8 -*-
"""回归测试：分账户取最新日期（2026-12-21）。

事故（12-18 简报）：
  `🔻 BTC ... 现价 45557.3` + `🔻 BTC ... 现价 46344.9`
  `账户明细: ... 币2755 / 现金634 ｜ ⚠️ 未归因-1366（持仓缺行）`

根因：
  `_stock_latest` = 12-18（周五）、`_crypto_latest` = 12-20（周日）
  `pos[pos["date"].isin({12-18, 12-20})]` ⇒ 取**两个日期的所有行** ✗
    · 12-18 的 crypto 行（BTC 45557.3）✗ 不该要
    · 12-20 的 crypto 行（BTC 46344.9）✓
  ⇒ **BTC 出现两次** ✗

修法：`_latest_per_account(df)` —— 每个账户只取自己最新那天 ✓
"""
import os
import sys

import pandas as pd
import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "scripts"))

import invest_research as ir  # noqa: E402


def test_latest_per_account_picks_each_account_latest():
    """stock 只取 12-18、crypto 只取 12-20 ⇒ 2 行（无重复 BTC）✓"""
    df = pd.DataFrame([
        {"date": pd.Timestamp("2026-12-18"), "account": "stock",
         "symbol": "YINN", "price": 18.26},
        {"date": pd.Timestamp("2026-12-18"), "account": "crypto",
         "symbol": "BTC", "price": 45557.3},
        {"date": pd.Timestamp("2026-12-20"), "account": "crypto",
         "symbol": "BTC", "price": 46344.9},
    ])
    out = ir._latest_per_account(df)
    assert len(out) == 2, "应只剩 2 行（YINN + 12-20 的 BTC）✗ 实际 %d" % len(out)
    assert set(out["symbol"]) == {"YINN", "BTC"}
    _btc = out[out["symbol"] == "BTC"]
    assert len(_btc) == 1, "BTC 只能有 1 行 ✗"
    assert float(_btc["price"].iloc[0]) == pytest.approx(46344.9)


def test_latest_per_account_same_date_keeps_both():
    """两个账户同一天都有行 ⇒ 两行都要 ✓"""
    df = pd.DataFrame([
        {"date": pd.Timestamp("2026-12-18"), "account": "stock",
         "symbol": "YINN", "price": 18.26},
        {"date": pd.Timestamp("2026-12-18"), "account": "crypto",
         "symbol": "BTC", "price": 45557.3},
    ])
    out = ir._latest_per_account(df)
    assert len(out) == 2


def test_latest_per_account_no_account_col_falls_back_to_global_max():
    """没有 `account` 列（旧 fixture）⇒ 退回「全局最新日期」✓"""
    df = pd.DataFrame([
        {"date": pd.Timestamp("2026-12-18"), "symbol": "YINN", "price": 18.26},
        {"date": pd.Timestamp("2026-12-20"), "symbol": "BTC", "price": 46344.9},
    ])
    out = ir._latest_per_account(df)
    assert len(out) == 1
    assert out["symbol"].iloc[0] == "BTC"


def test_latest_per_account_accounts_net_value():
    """accounts 用同一 helper ⇒ crypto 取 12-20 的 2022.65（不是 12-18 的 1998.94）✓"""
    df = pd.DataFrame([
        {"date": pd.Timestamp("2026-12-18"), "account": "stock",
         "net_value": 5726.19},
        {"date": pd.Timestamp("2026-12-18"), "account": "crypto",
         "net_value": 1998.94},
        {"date": pd.Timestamp("2026-12-20"), "account": "crypto",
         "net_value": 2022.65},
    ])
    out = ir._latest_per_account(df)
    assert len(out) == 2
    _c = out[out["account"] == "crypto"]
    assert len(_c) == 1
    assert float(_c["net_value"].iloc[0]) == pytest.approx(2022.65)
