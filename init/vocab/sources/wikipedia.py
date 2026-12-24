# -*- coding: utf-8 -*-
"""Wikipedia 数据源：角色名、日文假名读法、中文译名。

只用 MediaWiki API 的 search + parse(wikitext)：
  https://zh.wikipedia.org/w/api.php
  https://ja.wikipedia.org/w/api.php

不保存整页正文，只提取「登场人物」段落里的名字与括号内别名。
"""
from __future__ import annotations

import html
import re
import urllib.parse

from .http import get_json

API = "https://{lang}.wikipedia.org/w/api.php"
CHAR_HEAD = re.compile(r"登場人物|登场人物|主要人物|人物列表|角色列表|人物介绍|角色介绍|人物")
HEADING = re.compile(r"^(={2,6})\s*(.*?)\s*\1\s*$")


def _t2s(s: str) -> str:
    try:
        import opencc
        return opencc.OpenCC("t2s").convert(str(s or ""))
    except Exception:
        return str(s or "")


def _norm(s: str) -> str:
    return re.sub(r"[\s\W_]+", "", _t2s(s).lower(), flags=re.UNICODE)


def search_page(lang: str, query: str, limit: int = 5) -> dict | None:
    data = get_json(API.format(lang=lang), params={
        "action": "query", "list": "search", "srsearch": query,
        "srlimit": str(limit), "format": "json", "utf8": "1",
    })
    hits = (((data or {}).get("query") or {}).get("search") or [])
    return hits[0] if hits else None


def page_wikitext(lang: str, title: str) -> tuple[str, str]:
    data = get_json(API.format(lang=lang), params={
        "action": "parse", "page": title, "prop": "wikitext",
        "format": "json", "utf8": "1", "redirects": "1",
    })
    p = (data or {}).get("parse") or {}
    return p.get("title") or title, ((p.get("wikitext") or {}).get("*") or "")


def _section(text: str) -> str:
    lines = text.splitlines()
    best = None
    for i, line in enumerate(lines):
        m = HEADING.match(line.strip())
        if not m:
            continue
        if CHAR_HEAD.search(m.group(2)):
            best = (i, len(m.group(1)))
            break
    if best is None:
        return ""
    start, level = best
    out = []
    for line in lines[start + 1:]:
        m = HEADING.match(line.strip())
        if m and len(m.group(1)) <= level:
            break
        out.append(line)
        if len(out) > 800:
            break
    return "\n".join(out)


def _strip_markup(s: str) -> str:
    s = re.sub(r"<ref[^>]*?/>", "", s, flags=re.I)
    s = re.sub(r"<ref[^>]*?>.*?</ref>", "", s, flags=re.I | re.S)
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"-\{([^{}]*)\}-", r"\1", s)
    s = re.sub(r"\{\{Anchors\|[^}]*\}\}", "", s, flags=re.I)
    s = re.sub(r"\{\{ruby\|([^|}]+)\|[^}]*\}\}", r"\1", s, flags=re.I)
    s = re.sub(r"\[\[(?:[^|\]]+\|)?([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"\[https?://[^\s\]]+\s*([^\]]*)\]", r"\1", s)
    s = re.sub(r"'''?", "", s)
    s = html.unescape(s)
    return s.strip()


def _template_params(s: str, name: str = "nihongo") -> list[str] | None:
    """取 {{Nihongo|...}} 的顶层参数；支持嵌套模板。"""
    m = re.search(r"\{\{\s*" + re.escape(name) + r"\s*\|", s, re.I)
    if not m:
        return None
    i = m.start()
    depth = 0
    end = None
    for j in range(i, len(s) - 1):
        if s[j:j + 2] == "{{":
            depth += 1
        elif s[j:j + 2] == "}}":
            depth -= 1
            if depth == 0:
                end = j + 2
                break
    if end is None:
        return None
    body = s[i + 2:end - 2]
    parts, cur, depth = [], [], 0
    for ch in body:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        if ch == "|" and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    # parts[0] 是模板名
    return [p.strip() for p in parts[1:]]


def _valid_name(s: str) -> bool:
    s = s.strip(" 　:：;；*#|")
    if not (1 <= len(s) <= 25):
        return False
    if not re.search(r"[\u3040-\u30ff\u3400-\u9fff]", s):
        return False
    if re.search(r"CV|声优|聲優|配音|ISBN|http|www\.|引用|注釈|参考|製作|制作|監督|导演|角色设计", s, re.I):
        return False
    if re.search(r"[。！？!?]", s):
        return False
    return True


def _aliases_from_text(s: str) -> list[str]:
    out = []
    s = _strip_markup(s)
    for m in re.finditer(r"[（(]([^）)]*)[）)]", s):
        for a in re.split(r"[、,，・/／]", m.group(1)):
            a = _strip_markup(a).strip()
            if a and not re.search(r"CV|声优|聲優|配音", a, re.I) and _valid_name(a):
                out.append(a)
    # 括号外的日文/英文写法也保留
    s2 = re.sub(r"[（(][^）)]*[）)]", "", s)
    for a in re.split(r"[、,，・/／]", s2):
        a = _strip_markup(a).strip()
        if a and a not in out and _valid_name(a):
            out.append(a)
    return out


def _split_top(s: str, seps: str) -> list[str]:
    out, cur, depth = [], [], 0
    for ch in s:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        if ch in seps and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return [x.strip() for x in out if x.strip()]


def _one_name(display: str, second: str = "") -> tuple[str, list[str]]:
    display = _strip_markup(display).strip()
    second = _strip_markup(second).strip()
    display = re.sub(r"-\{([^{}]*)\}-", r"\1", display).strip()
    name = re.sub(r"[（(][^）)]*[）)]", "", display).strip()
    aliases = []
    if second:
        base = re.sub(r"[（(][^）)]*[）)]", "", second).strip()
        if base and base != name and _valid_name(base):
            aliases.append(base)
        aliases += _aliases_from_text(second)
    aliases += _aliases_from_text(display)
    name = re.sub(r"^[\*;:#\s]+|[\*;:#\s]+$", "", name).strip()
    if not _valid_name(name):
        return "", []
    seen, cleaned = set(), []
    for a in aliases:
        a = re.sub(r"^[\*;:#\s]+|[\*;:#\s]+$", "", a).strip()
        if a and a != name and _valid_name(a) and a not in seen:
            seen.add(a)
            cleaned.append(a)
    return name, cleaned


def _split_name_aliases(line: str) -> list[tuple[str, list[str]]]:
    raw = line.strip()
    # 人物条目在维基里以 ; 开头；:; 是子人物。跳过 : 开头的正文。
    if not re.match(r"^[:\s]*;", raw):
        return []
    body = re.sub(r"^[:\s]*;\s*", "", raw)
    params = _template_params(body, "nihongo")
    if params:
        display = params[0]
        second = params[1] if len(params) > 1 else ""
    else:
        display = _strip_markup(body)
        if display.startswith("|"):
            display = display.lstrip("|").split("||")[0].split("!!")[0].strip()
        display = re.split(r"[：:]", display, maxsplit=1)[0].strip()
        second = ""
    # 一行里可能并列多个角色：白羽（ハクウ）、黒羽（コクウ）、赤羽（セキウ）
    dparts = _split_top(display, "、,，/／・")
    sparts = _split_top(second, "、,，/／・") if second else []
    out = []
    for i, d in enumerate(dparts):
        sec = sparts[i] if i < len(sparts) else (second if len(dparts) == 1 else "")
        n, a = _one_name(d, sec)
        if n:
            out.append((n, a))
    return out


def extract_entries(wikitext: str) -> list[dict]:
    sec = _section(wikitext)
    if not sec:
        return []
    out = []
    seen = set()
    for line in sec.splitlines():
        for name, aliases in _split_name_aliases(line):
            if not name:
                continue
            key = _norm(name)
            if not key or key in seen:
                continue
            seen.add(key)
            out.append({"name": name, "aliases": aliases})
    return out


def build_wikipedia(title_zh: str, title_ja: str | None = None) -> dict:
    """分别抓中文/日文维基，返回可合并的角色条目。"""
    pages = []
    entries = []
    for lang, q in (("zh", title_zh), ("ja", title_ja)):
        if not q:
            continue
        hit = search_page(lang, q)
        if not hit:
            continue
        title = hit.get("title") or q
        try:
            real_title, wt = page_wikitext(lang, title)
        except Exception as e:
            pages.append({"lang": lang, "title": title, "error": str(e)})
            continue
        es = extract_entries(wt)
        for e in es:
            e["lang"] = lang
            e["page"] = real_title
            e["url"] = f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(real_title.replace(' ', '_'))}"
        entries.extend(es)
        pages.append({"lang": lang, "title": real_title, "count": len(es),
                      "url": f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(real_title.replace(' ', '_'))}"})
    return {"source": "wikipedia", "pages": pages, "characters": entries}
