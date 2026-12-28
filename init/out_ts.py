# -*- coding: utf-8 -*-
"""输出文件名/分类目录的时间戳后缀（防止覆盖旧字幕）。

环境变量：
  SUBAUTO_TS=1        开启；其他值/未设置=关闭
  SUBAUTO_TS_STAMP    固定时间戳（父进程/GUI 设置一次，子进程共用）
"""
import os
import time

_DEFAULT_FMT = "%Y-%m-%d-%H-%M-%S"


def enabled():
    return str(os.environ.get("SUBAUTO_TS", "")).strip().lower() in ("1", "true", "yes", "on")


def reset_stamp():
    os.environ["SUBAUTO_TS_STAMP"] = time.strftime(_DEFAULT_FMT)


def stamp():
    s = str(os.environ.get("SUBAUTO_TS_STAMP", "")).strip()
    if not s:
        s = time.strftime(_DEFAULT_FMT)
        os.environ["SUBAUTO_TS_STAMP"] = s
    return s


def file_suffix():
    """普通字幕：<视频名>-2026-12-28-12-21-30.srt"""
    return ("-" + stamp()) if enabled() else ""


def folder_suffix():
    """分类目录：模型目录后追加 [2026-12-28-12-21-30]"""
    return ("[" + stamp() + "]") if enabled() else ""