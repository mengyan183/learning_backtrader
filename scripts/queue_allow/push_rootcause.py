# -*- coding: utf-8 -*-
"""`run_script` 白名单标记：允许跑 `scripts/push_rootcause.py` ✓。

为什么放行（2026-12-04）：定位「push 假警报」的**真正根因** ✓

已知矛盾：
  · `git push --dry-run` ⇒ rc=**128** + `gh: command not found`
  · **但** `git log origin/main..HEAD` = **0** ⇒ 远端有全部提交 ✗
⇒ 说明「报错」与「是否真推送成功」**不一致** ✗

四组对照（全部 `--dry-run`，**绝不真推**）：
  A. 现状                        ⇒ 复现基线
  B. `PATH` 加 `/usr/local/bin`   ⇒ 若 rc=0 ⇒ **PATH 是根因**（`gh` 在 `/usr/local/bin`）
  C. `-c credential.helper=osxkeychain` ⇒ 若 rc=0 ⇒ **helper 配置是根因**
  D. B + C                       ⇒ 若只 D 成功 ⇒ 两个都要修

⚠️ **不改任何配置** —— 用 `-c` 临时覆盖，不写文件 ✓
⚠️ **绝不真推** —— 全部 `--dry-run` ✓
⚠️ 不打印凭证 ✓
"""
