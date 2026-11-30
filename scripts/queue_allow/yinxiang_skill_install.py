# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/yinxiang_skill_install.py` ✓。

为什么放行（2026-11-30）：印象笔记 Skill 只能装在 **Mac** 上
（Windows 侧没有 openclaw CLI）✗

⚠️ 本脚本会**下载并安装第三方代码** ✗ —— 但边界明确：
   ① 默认 dry-run，`--apply` 才动手 ✓
   ② 下载只接受 `https` + `*.yinxiang.com` 域名（防镜像投毒）✓
   ③ 装到 `~/.openclaw/skills/`，**不进仓库** ✓
   ④ **不碰 AuthToken** —— 需用户本人在官方页面生成后手工授权 ✓
"""
