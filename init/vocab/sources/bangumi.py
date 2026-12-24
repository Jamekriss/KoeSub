# -*- coding: utf-8 -*-
"""Bangumi 数据源：中文番名 + 角色名 + 关系。

使用公开 API：
  /search/subject/{keyword}?type=2
  /v0/subjects/{id}
  /v0/subjects/{id}/characters

Bangumi 的角色 name 是日文/汉字写法，中文名用 OpenCC t2s 得到；
假名读法由 Wikipedia 的「猫猫（マオマオ）」这类条目补充。
"""
from __future__ import annotations

import os
import re
import urllib.parse

from .http import get_json

# 可用环境变量 SUBAUTO_BGM_API 指向可用镜像（例如 https://xxx/https%3A%2F%2Fapi.bgm.tv）
API = (os.environ.get("SUBAUTO_BGM_API") or "https://api.bgm.tv").rstrip("/")


def _norm(s: str) -> str:
    s = str(s or "").lower()
    return re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)


def _t2s(s: str) -> str:
    try:
        import opencc
        return opencc.OpenCC("t2s").convert(str(s or ""))
    except Exception:
        return str(s or "")


def search(title: str, limit: int = 10) -> list[dict]:
    url = API + "/search/subject/" + urllib.parse.quote(str(title))
    data = get_json(url, params={"type": "2", "responseGroup": "small", "max_results": str(limit)})
    if isinstance(data, dict):
        return list(data.get("list") or [])
    return []


def _score(item: dict, query: str, year: int | None, episodes: int | None) -> float:
    nq = _norm(query)
    names = [_norm(item.get("name")), _norm(item.get("name_cn"))]
    s = 0.0
    if nq and nq in names:
        s += 100
    elif nq and any(nq in n or n in nq for n in names if n):
        s += 35
    if year and str(item.get("air_date") or "").startswith(str(year)):
        s += 25
    if episodes and int(item.get("eps") or item.get("eps_count") or 0) == int(episodes):
        s += 10
    if str(item.get("platform") or "").lower() == "tv":
        s += 5
    # 搜索词不含“季/期”时，避免先选中第二季、第三季
    if not re.search(r"第\s*[二三四五六七八九十\d]+\s*[季期]|season\s*\d", query, re.I):
        if re.search(r"第\s*[二三四五六七八九十\d]+\s*[季期]|season\s*\d", str(item.get("name_cn") or item.get("name") or ""), re.I):
            s -= 12
    return s


def pick_subject(cands: list[dict], query: str, year: int | None = None,
                 episodes: int | None = None) -> dict | None:
    if not cands:
        return None
    return max(cands, key=lambda x: _score(x, query, year, episodes))


def clean_name(name: str) -> str:
    s = re.sub(r"\s+", " ", str(name or "")).strip()
    s = re.sub(r"[（(].*?[）)]", "", s).strip()
    return s


def _infobox_entries(infobox: list | None, key: str) -> list[tuple[str | None, str]]:
    """兼容两种 infobox：详情接口 {key, value} 与 subjects/characters 接口 {key, values:[{k,v}]}。"""
    out: list[tuple[str | None, str]] = []
    for it in infobox or []:
        if not isinstance(it, dict) or str(it.get("key") or "").strip() != key:
            continue
        raw = it.get("value")
        if raw in (None, ""):
            raw = it.get("values")
        if isinstance(raw, dict):
            raw = [raw]
        if isinstance(raw, list):
            for x in raw:
                if isinstance(x, dict):
                    v = str(x.get("v") or x.get("value") or "").strip()
                    if v:
                        out.append((str(x.get("k") or "").strip() or None, v))
                elif x:
                    out.append((None, str(x).strip()))
        elif raw:
            out.append((None, str(raw).strip()))
    return out


def _pick_cn(infobox: list | None) -> str:
    vals = _infobox_entries(infobox, "简体中文名")
    return vals[0][1] if vals else ""


def _pick_jp(infobox: list | None, fallback: str) -> str:
    for key in ("别名", "别名（别名）"):
        for k, v in _infobox_entries(infobox, key):
            if k in ("日文名", "日文原名"):
                return v
    return fallback


def _pick_romaji(infobox: list | None) -> str:
    for key in ("别名", "别名（别名）"):
        for k, v in _infobox_entries(infobox, key):
            if k in ("罗马字", "罗马音", "罗马字名"):
                return v
    return ""


def fetch(subject_id: int | str) -> dict:
    subject = get_json(f"{API}/v0/subjects/{subject_id}")
    chars = get_json(f"{API}/v0/subjects/{subject_id}/characters")
    if not isinstance(chars, list):
        chars = []
    out = []
    for c in chars:
        raw_name = clean_name(c.get("name"))
        if not raw_name:
            continue
        infobox = c.get("infobox") or []
        name = clean_name(_pick_jp(infobox, raw_name))
        if not name:
            continue
        # 中文译名优先取 Bangumi infobox「简体中文名」，没有才退回字形转换
        zh = _t2s(_pick_cn(infobox) or c.get("name_zh") or name).strip()
        if not zh:
            continue
        actors = [a.get("name") for a in (c.get("actors") or []) if a.get("name")]
        aliases = []
        if raw_name and raw_name != name:
            aliases.append(raw_name)
        out.append({
            "name": name,
            "name_zh": zh,
            "romaji": _pick_romaji(infobox),
            "summary": str(c.get("summary") or "").strip(),
            "relation": c.get("relation") or "",
            "actors": actors,
            "id": c.get("id"),
            "aliases": aliases,
        })
    return {
        "source": "bangumi",
        "subject": {
            "id": subject.get("id"),
            "name": subject.get("name"),
            "name_cn": subject.get("name_cn"),
            "date": subject.get("date"),
            "platform": subject.get("platform"),
            "url": f"https://bgm.tv/subject/{subject.get('id')}",
        },
        "characters": out,
    }


def build_bangumi(title: str, year: int | None = None, episodes: int | None = None,
                  title_ja: str | None = None) -> dict:
    """按番名抓 Bangumi。title 可以是中文或日文。"""
    queries = []
    for q in (title, title_ja):
        if q and q not in queries:
            queries.append(q)
    cands: list[dict] = []
    seen = set()
    for q in queries:
        for c in search(q):
            sid = c.get("id")
            if sid in seen:
                continue
            seen.add(sid)
            cands.append(c)
    chosen = pick_subject(cands, title, year, episodes)
    if not chosen:
        raise RuntimeError(f"Bangumi 未搜索到：{title}")
    data = fetch(chosen["id"])
    data["query"] = title
    data["candidates"] = [{"id": c.get("id"), "name": c.get("name"),
                            "name_cn": c.get("name_cn"), "air_date": c.get("air_date")}
                           for c in cands[:8]]
    return data
