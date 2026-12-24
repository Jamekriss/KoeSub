# -*- coding: utf-8 -*-
"""Cohere Transcribe 2.0 高速识别入口（独立 PY，不影响 MOSS 默认行为）。

= Cohere Transcribe 2.0（env_cohere 隔离环境，bf16，8G 显存）
  + 参考字幕漏句定向重识（MOSS/Whisper 真实音频 ASR 补漏）
  + 番剧术语/人名/Bangumi 对齐
  + GalTransl 预设 11 翻译
  + ASS/SRT 双语、日志与 trace 时间轴
"""
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["SUBAUTO_ASR_BACKEND"] = "cohere"
if HERE not in sys.path:
    sys.path.insert(0, HERE)

if __name__ == "__main__":
    runpy.run_path(os.path.join(HERE, "full_moss_series.py"), run_name="__main__")