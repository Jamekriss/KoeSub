# -*- coding: utf-8 -*-
"""按番剧收集人物、地点和专名的外部数据源。

设计原则：
- 只把“名字/别名/关系”落盘，不保存大段受版权保护的正文；
- 所有请求带缓存，首次慢，后续离线可用；
- 单个源失败不影响主流程，最后由 series_terms 决定是否使用。
"""
from .bangumi import build_bangumi
from .wikipedia import build_wikipedia
from .moegirl import build_moegirl

__all__ = ["build_bangumi", "build_wikipedia", "build_moegirl"]
