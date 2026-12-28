# -*- coding: utf-8 -*-
"""全局唯一专名索引：跨作品只对应极少数番剧的人名/别名，用于：
1) 无番名路径（如 1\1.mp4）时，根据台词/字幕里的人名反推番剧；
2) 全局专名查询（人名库/术语库）。
"""
from __future__ import annotations
import json
import os
import re
import sqlite3
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "characters" / "anime_characters.sqlite"
OUT_PATH = HERE / "characters" / "global_unique_names.json"
MAX_SERIES = 3          # 同系列多季/续作/外传可共享同一个专名
MIN_LEN = 2


PLACE_COUNTRY_FALLBACK = {
    "日本": "日本", "東京": "东京", "京都": "京都", "大阪": "大阪", "北海道": "北海道",
    "沖縄": "冲绳", "横浜": "横滨", "名古屋": "名古屋", "神戸": "神户", "福岡": "福冈",
    "東大": "东大", "京大": "京大", "早稲田": "早稻田", "慶應": "庆应",
    "中国": "中国", "アメリカ": "美国", "アメリカ合衆国": "美国", "イギリス": "英国",
    "フランス": "法国", "ドイツ": "德国", "イタリア": "意大利", "スペイン": "西班牙",
    "ロシア": "俄罗斯", "韓国": "韩国", "北朝鮮": "朝鲜", "インド": "印度",
    "カナダ": "加拿大", "オーストラリア": "澳大利亚", "ブラジル": "巴西",
    "メキシコ": "墨西哥", "エジプト": "埃及", "トルコ": "土耳其", "ギリシャ": "希腊",
    "ローマ": "罗马", "パリ": "巴黎", "ロンドン": "伦敦", "ニューヨーク": "纽约",
    "ワシントン": "华盛顿", "モスクワ": "莫斯科", "北京": "北京", "上海": "上海",
    "香港": "香港", "台湾": "台湾",
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    s = re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)
    return s


def build(db_path: Path | None = None, out_path: Path | None = None) -> dict:
    db_path = Path(db_path or DB_PATH)
    out_path = Path(out_path or OUT_PATH)
    con = sqlite3.connect(str(db_path))
    series = {}
    for sid, canon, year, episodes, typ, chars in con.execute(
            "SELECT series_id, canonical, year, episodes, type, char_count FROM series"):
        def _i(v):
            try:
                return int(str(v).strip()[:4]) if v not in (None, "") else 0
            except Exception:
                return 0
        series[sid] = {"id": sid, "canonical": canon or sid, "year": _i(year),
                       "episodes": _i(episodes), "type": typ or "", "char_count": chars or 0}
    # 名字 -> {bangumi_character_id: {series_id: (ja, zh)}}
    owners = {}
    sid_key_cid = {}  # (series_id, norm_name) -> char_id

    def _add(raw, zh, cid, sid):
        raw = str(raw or "").strip()
        if len(raw) < MIN_LEN:
            return
        k = _norm(raw)
        if len(k) < MIN_LEN:
            return
        owners.setdefault(k, {}).setdefault(cid, {}).setdefault(sid, (raw, str(zh or raw)))
        sid_key_cid.setdefault((sid, k), cid)

    for sid, cid, name_ja, name_zh, ja_alt, romaji, name_en in con.execute(
            "SELECT series_id, bangumi_character_id, name_ja, name_zh, ja_alt, romaji, name_en FROM characters"):
        _add(name_ja, name_zh or name_ja, cid, sid)
        if name_zh and name_zh != name_ja:
            _add(name_zh, name_zh, cid, sid)
        for a in str(ja_alt or "").split("|"):
            a = a.strip()
            if not a:
                continue
            a = re.sub(r"[（(].*?[)）]", "", a).strip()
            if a:
                _add(a, name_zh or name_ja, cid, sid)
        for en in (romaji, name_en):
            if en and len(str(en)) >= 3:
                _add(str(en).strip(), name_zh or name_ja, cid, sid)
    # terms 里的别名：只接受能对应到本作品唯一角色 ID 的条目，避免把同名的不同角色混在一起
    try:
        for sid, ja, zh, kind in con.execute(
                "SELECT series_id, ja, zh, kind FROM terms WHERE kind IN ('name','given')"):
            k = _norm(ja)
            cid = sid_key_cid.get((sid, k))
            if cid is None:
                cid = sid_key_cid.get((sid, _norm(zh)))
            if cid is not None:
                _add(ja, zh or ja, cid, sid)
    except Exception:
        pass
    # 3) 地名/特殊名词/武器/组织：来自已有手工人名/术语表 + 内置国家城市表
    special = {}
    def _add_special(ja, zh, typ, sid=None):
        ja, zh = str(ja or "").strip(), str(zh or "").strip()
        if len(ja) < 2 or not zh or ja == zh and typ != "place":
            return
        k = _norm(ja)
        if len(k) < 2:
            return
        rec = special.setdefault(k, {"ja": ja, "zh": zh, "type": typ, "series_ids": set()})
        if sid:
            rec["series_ids"].add(sid)
    for k, zh in PLACE_COUNTRY_FALLBACK.items():
        _add_special(k, zh, "place", None)
    try:
        import glob as _glob
        from anime_title_lookup import TitleIndex as _TI
        _idx = _TI()
        _canon = {_norm(v.get("canonical") or ""): sid for sid, v in series.items()}
        for _fp in _glob.glob(str(HERE / "series" / "*" / "terms*.tsv")):
            _folder = Path(_fp).parent.name
            _sid = _canon.get(_norm(_folder))
            if not _sid:
                _c = _idx.lookup(_folder, 1)
                _sid = _c[0].get("id") if _c else None
            if not _sid or _sid not in series:
                continue
            try:
                for _ln in open(_fp, encoding="utf-8-sig", errors="ignore"):
                    _ln = _ln.strip()
                    if not _ln or _ln.startswith("#"):
                        continue
                    _p = _ln.split("\t")
                    if len(_p) < 2 or _p[0].lower() == "ja":
                        continue
                    _typ = _p[4].strip().lower() if len(_p) > 4 else ""
                    if _typ not in ("place", "term", "org", "weapon", "item", "cloth", "clothes"):
                        continue
                    _add_special(_p[0], _p[1], _typ, _sid)
            except Exception:
                pass
    except Exception:
        pass
    con.close()

    unique = {}
    for k, by_cid in owners.items():
        if len(by_cid) != 1:
            continue  # 有多个不同角色同名 -> 不是全局唯一
        cid, by_series = next(iter(by_cid.items()))
        if len(by_series) > 24:
            continue
        # 选最早的正统作品（外传/后续季通常年份更晚）作为主系列
        sid = sorted(by_series, key=lambda s: (series.get(s, {}).get("year") or 9999,
                                                -(series.get(s, {}).get("char_count") or 0),
                                                s))[0]
        ja, zh = by_series[sid]
        unique[k] = {"series_id": sid, "ja": ja, "zh": zh,
                     "char_id": cid,
                     "series_count": len(by_series),
                     "series": sorted(by_series.keys())}
    special_out = {}
    for k, rec in special.items():
        sids = sorted(rec.get("series_ids") or [])
        # 作品专属专名如果跨了多部无关作品就不再作为唯一标识
        if sids and len(sids) > 2:
            continue
        sid = None
        if sids:
            sid = sorted(sids, key=lambda x: (series.get(x, {}).get("year") or 9999,
                                              -(series.get(x, {}).get("char_count") or 0), x))[0]
        special_out[k] = {"ja": rec["ja"], "zh": rec["zh"], "type": rec["type"], "series_id": sid}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 3, "max_series": 24, "series": series, "names": unique, "special": special_out}
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out_path)
    return {"names": len(unique), "out": str(out_path), "bytes": out_path.stat().st_size}


_CACHE = None
_CACHE_MTIME = 0


def _load():
    global _CACHE, _CACHE_MTIME
    if not OUT_PATH.exists():
        return None
    m = OUT_PATH.stat().st_mtime
    if _CACHE is None or m != _CACHE_MTIME:
        _CACHE = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        _CACHE_MTIME = m
    return _CACHE


def infer_series_from_text(text: str, max_len: int = 12):
    """根据一段日文/中文字幕里出现的全局唯一专名，反推最可能的番剧条目。"""
    data = _load()
    if not data:
        return None
    names = data.get("names") or {}
    special = data.get("special") or {}
    if not names and not special:
        return None
    norm_text = _norm(text)
    if not norm_text:
        return None
    hits = {}
    L = len(norm_text)
    for n in range(2, max_len + 1):
        if n > L:
            break
        for i in range(0, L - n + 1):
            s = norm_text[i:i + n]
            rec = names.get(s) or special.get(s)
            if not rec:
                continue
            sid = rec.get("series_id")
            if not sid:
                continue
            h = hits.setdefault(sid, {"score": 0.0, "names": set()})
            if s not in h["names"]:
                h["names"].add(s)
                h["score"] += (n * n)
    if not hits:
        return None
    ranked = sorted(hits.items(), key=lambda kv: -kv[1]["score"])
    top_sid, top = ranked[0]
    if len(top["names"]) < 1 or top["score"] < 9:  # 至少 3 字人名或两个 2 字人名
        return None
    if len(ranked) > 1:
        second = ranked[1][1]["score"]
        # 单个常见名字命中时要求明显领先；多个人名命中时按总分取最高
        if len(top["names"]) == 1 and top["score"] < second * 2.0:
            return None
    meta = (data.get("series") or {}).get(top_sid) or {}
    entry = {
        "id": top_sid,
        "canonical": meta.get("canonical") or top_sid,
        "year": meta.get("year") or None,
        "episodes": meta.get("episodes") or None,
        "type": meta.get("type") or "",
        "_content_match": True,
        "_content_names": sorted(top["names"]),
    }
    return entry


if __name__ == "__main__":
    print(build())