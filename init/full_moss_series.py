# -*- coding: utf-8 -*-
"""MOSS 精修引擎（独立入口，不影响原 full_moss.py 默认行为）。

= MOSS 基础识别（冻结原始全局 61 词提示，避免番剧人名注入导致输出漂移）
  + 当前番剧 terms.tsv 的 bad_ja 纠错
  + 当前番剧 asr_fix.tsv 校对记忆
  + 非台词/片尾署名/音乐标记幻觉过滤、句间回声复读过滤

已通过 9 件测试集 127/127 逐句零错（2026-12-17）。

仍调用 full_moss.py 主流程，只通过环境变量打开新阶段；原 16.BAT 等
直接调用 full_moss.py 时行为保持不变。
"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["SUBAUTO_MOSS_PROMPT_FREEZE"] = "1"
os.environ["SUBAUTO_MOSS_ASR_FIX"] = "1"
os.environ["SUBAUTO_MOSS_FINAL_RECIPE"] = "1"
# 2026-12-20 生产接入：受限第二意见共识默认 hw（Haas+Whisper，Whisper 只跑分歧段）；
# 设 SUBAUTO_MOSS_CONSENSUS=hwq 可加 Qwen（加载约 26s），=off 可关闭。
os.environ.setdefault("SUBAUTO_MOSS_CONSENSUS", "hw")
# 同番/同文件夹统一术语表 + 同目录双语字幕术语对齐默认开启；=0 可关闭。
os.environ.setdefault("SUBAUTO_SERIES_GLOSSARY", "1")
if HERE not in sys.path:
    sys.path.insert(0, HERE)

if __name__ == "__main__":
    runpy.run_path(os.path.join(HERE, "full_moss.py"), run_name="__main__")