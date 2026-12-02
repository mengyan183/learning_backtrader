# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/brief_rating_cmp.py` ✓。

为什么放行（2026-12-02）：`run_invest_research` 的回执**不含简报正文** ✗
需从 `Data/briefs/` 归档里提取两次的评级与关键数字，
验证 `temperature=0`（评级一致）与方案 A（数字一致）✓

⚠️ **只读** —— 只读本地 md 文件 + 正则提取 ✓
"""
