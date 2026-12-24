# -*- coding: utf-8 -*-
"""萌娘百科数据源（中文角色名/译名）。

萌娘百科对脚本直连返回 403，因此：
1. 先尝试官方页面；
2. 失败时走 r.jina.ai 的只读镜像读取 Markdown；
3. 只提取「登场人物」段落的角色名，不落盘正文。
"""
from __future__ import annotations

import html
import re
import urllib.parse

from .http import get_text

BASE = "https://zh.moegirl.org.cn/"
JINA = "https://r.jina.ai/http://zh.moegirl.org.cn/"
HEAD = re.compile(r"^(#{2,4})\s*(登场人物|登場人物|人物|角色)\s*$")
HEAD_HTML = re.compile(r"<h([2-4])[^>]*>(?:\s*<span[^>]*>.*?</span>)?\s*(?:登场人物|登場人物)\s*</h\1>", re.I | re.S)


def _fetch_markdown(title: str) -> str:
    page = BASE + urllib.parse.quote(title.replace(" ", "_"))
    try:
        return get_text(page, headers={"User-Agent": "Mozilla/5.0"}, timeout=15, ttl=7 * 86400)
    except Exception:
        pass
    return get_text(JINA + urllib.parse.quote(title.replace(" ", "_")),
                    headers={"User-Agent": "Mozilla/5.0"}, timeout=45, ttl=7 * 86400)


def _clean_line(s: str) -> str:
    s = s.strip()
    # Markdown 链接只保留文字
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("**", "").replace("__", "")
    return s.strip()


def _clean_text(s: str) -> str:
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def extract_names_html(markup: str) -> list[str]:
    m = HEAD_HTML.search(markup)
    if not m:
        return []
    start = m.end()
    nxt = re.search(r"<h[1-4][^>]*>", markup[start:], re.I)
    section = markup[start:start + nxt.start()] if nxt else markup[start:start + 30000]
    out, seen = [], set()
    for chunk in re.findall(r"<dt[^>]*>(.*?)</dt>", section, re.I | re.S):
        text = _clean_text(chunk)
        # 一个 dt 里可能并列多个角色
        for s in re.split(r"[、,，/／・]", text):
            s = re.split(r"[：:]", s, maxsplit=1)[0].strip()
            s = re.sub(r"[（(].*?[）)]", "", s).strip()
            if not (2 <= len(s) <= 20):
                continue
            if not re.search(r"[\u3400-\u9fff]", s):
                continue
            if re.search(r"ISBN|http|www\.|引用|参考|制作|監督|导演|角色设计|声优|CV", s, re.I):
                continue
            if s not in seen:
                seen.add(s)
                out.append(s)
    return out


def extract_names(markdown: str) -> list[str]:
    lines = markdown.splitlines()
    start = level = None
    for i, line in enumerate(lines):
        m = HEAD.match(line.strip())
        if m:
            start, level = i, len(m.group(1))
            break
    if start is None:
        return []
    out, seen = [], set()
    for line in lines[start + 1:]:
        m = HEAD.match(line.strip())
        if m and len(m.group(1)) <= level:
            break
        raw = line.strip()
        if not raw or raw.startswith(("###", "##", "#", "| ---", "|}")):
            continue
        # 只接受列表项或表格第一格，避免正文段落里的普通词
        if raw.startswith(("* ", "- ", "|")):
            s = _clean_line(raw)
            if s.startswith("|"):
                s = s.lstrip("|").split("|")[0].strip()
            s = re.sub(r"^[\*\-]\s*", "", s).strip()
        else:
            continue
        # 去掉 CV/声优/介绍
        s = re.split(r"CV[：:]|声优[：:]|聲優[：:]|配音[：:]", s)[0].strip()
        s = re.split(r"[：:]", s, maxsplit=1)[0].strip()
        s = re.sub(r"[（(].*?[）)]", "", s).strip()
        if not (1 <= len(s) <= 20):
            continue
        if not re.search(r"[\u3400-\u9fff]", s):
            continue
        if re.search(r"ISBN|http|www\.|引用|参考|制作|監督|导演|角色设计|声优", s, re.I):
            continue
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def build_moegirl(title: str) -> dict:
    text = _fetch_markdown(title)
    if "<dt" in text or "<h3" in text:
        names = extract_names_html(text)
    else:
        names = extract_names(text)
    return {
        "source": "moegirl",
        "page": title,
        "url": BASE + urllib.parse.quote(title.replace(" ", "_")),
        "characters": [{"name": n, "aliases": []} for n in names],
    }
