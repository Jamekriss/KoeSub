# -*- coding: utf-8 -*-
"""全量番剧角色/人名索引构建器。

数据源（优先级从高到低）：
  1. Bangumi 官方 Archive：character.jsonlines + subject-characters.jsonlines
     - 每行一个 JSON，角色 infobox 里有「简体中文名 / 纯假名 / 罗马字 / 别名」
     - subject-characters 里有主角/配角/客串和排序
  2. aninames SQLite：只作为“番名 -> Bangumi subject id”的跨语言别名桥
     - 不拿它当角色主数据，避免角色中文名缺失
  3. 本地 anime_series.json：14 年番剧总表解析产物

产出：
  init/vocab/characters/anime_characters.sqlite
  init/vocab/characters/series_characters.tsv
  init/vocab/characters/series_terms.tsv
  init/vocab/characters/unmatched.tsv
  init/vocab/characters/build_report.txt

用法：
  .\\env\\Scripts\\python.exe init\\vocab\\build_character_index.py
  .\\env\\Scripts\\python.exe init\\vocab\\build_character_index.py --limit 50 --no-write
"""
from __future__ import annotations

import argparse
import collections
from functools import lru_cache
import json
import os
import re
import sqlite3
import sys
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VOCAB = ROOT / "init" / "vocab"
TITLES = VOCAB / "titles" / "anime_series.json"
ANINAMES = VOCAB / "cache" / "aninames" / "unlicensed.sqlite"
ARCHIVE = VOCAB / "cache" / "bangumi_archive" / "extract"
OUTDIR = VOCAB / "characters"

try:
    import opencc
    _CC = opencc.OpenCC("t2s")
except Exception:
    _CC = None


# ---------------------------------------------------------------------------
# 文本归一化：尽量复刻 aninames 的 flat()
# ---------------------------------------------------------------------------
@lru_cache(maxsize=400000)
def _t2s(text: str) -> str:
    return _CC.convert(str(text or "")) if _CC else str(text or "")


def _fold_latin(text: str) -> str:
    s = unicodedata.normalize("NFKD", str(text or "")).lower()
    s = re.sub(r"([aeiou])[\u0304\u0302]", r"\1\1", s)
    s = re.sub(r"(?<=[a-z])[\u0300-\u036f]+", "", s)
    return unicodedata.normalize("NFC", s)


def flat(text: str) -> str:
    """NFKC + 大小写/长音/标点折叠 + 片假名转平假名。"""
    s = _fold_latin(unicodedata.normalize("NFKC", str(text or "")))
    out = []
    for ch in s:
        code = ord(ch)
        if 0x30A1 <= code <= 0x30F6:
            ch = chr(code - 0x60)
        if ch.isalnum():
            out.append(ch)
    return "".join(out)


def flat_variants(text: str) -> set[str]:
    """原文 + 简体中文转换后两套 key。"""
    out = set()
    for t in (text, _t2s(text)):
        f = flat(t)
        if f:
            out.add(f)
    return out


def clean(value: str) -> str:
    s = str(value or "").replace("\u3000", " ").strip()
    s = re.sub(r"\s+", " ", s)
    s = s.strip(" -—－")
    if s in {"", "-", "—", "－", "无", "未知", "不详"}:
        return ""
    return s


def has_han(s: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", s or ""))


def has_kana(s: str) -> bool:
    return bool(re.search(r"[\u3040-\u30ffー]", s or ""))


def is_generic_zh(s: str) -> bool:
    s = clean(s)
    if not s:
        return True
    generic = {
        "旁白", "解说", "叙述者", "ナレーション", "narrator",
        "路人", "群众", "村民", "市民", "士兵", "兵士", "兵队", "兵隊",
        "侍女", "女仆", "女僕", "管家", "母亲", "母亲大人", "父亲", "父亲大人",
        "儿子", "女儿", "男孩", "女孩", "少年", "少女", "男人", "女人",
        "店主", "老板", "客人", "观众", "店员", "医生", "护士", "教师",
        "学生", "国王", "女王", "皇帝", "王妃", "王子", "公主", "婴儿",
        "小孩", "大人", "老人", "大叔", "阿姨", "哥哥", "姐姐",
        "モブ", "村人", "市民", "兵士", "兵隊", "メイド", "執事",
        "母親", "父親", "息子", "娘", "男", "女", "少年", "少女",
        "店主", "客", "観客", "店員", "医者", "看護師", "教師",
        "生徒", "学生", "王", "女王", "皇帝", "王妃", "王子", "王女",
        "赤ん坊", "赤ちゃん", "子供", "大人", "老人",
        "长男", "次男", "三男", "末子", "末っ子", "长子", "次子",
        "哥哥", "姐姐", "弟弟", "妹妹", "祖父", "祖母",
        "お父さん", "お母さん", "お兄さん", "お姉さん", "弟", "妹",
        "父", "母", "兄", "姉",
    }
    if s in generic:
        return True
    # “梨花妃的侍女”“某某的部下”这类不是专名
    if re.search(r"(的|の)(侍女|部下|手下|随从|随從|士兵|兵士|路人|群众|群眾|母亲|父亲|儿子|女儿|哥哥|姐姐|弟弟|妹妹|爸爸|妈妈|祖父|祖母)$", s):
        return True
    # “羅漢 父”“某某 母”这类是关系说明，不是角色主名
    if re.search(r"(^|\s)(父|母|兄|弟|姉|妹|长男|次男|末っ子|末子)$", s):
        return True
    return False


# ---------------------------------------------------------------------------
# 本地番剧
# ---------------------------------------------------------------------------
def load_series(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for item in data:
        titles = []
        for t in item.get("titles") or []:
            txt = clean(t.get("text"))
            if txt:
                titles.append({"text": txt, "lang": t.get("lang") or ""})
        canon = clean(item.get("canonical")) or (titles[0]["text"] if titles else "")
        if canon and not any(t["text"] == canon for t in titles):
            titles.insert(0, {"text": canon, "lang": "han" if has_han(canon) else ""})
        if not titles:
            continue
        out.append({
            "id": item["id"],
            "canonical": canon,
            "titles": titles,
            "year": int(item["year"]) if item.get("year") else None,
            "episodes": int(item["episodes"]) if item.get("episodes") else None,
            "type": item.get("type") or "",
        })
    return out


# ---------------------------------------------------------------------------
# aninames：番名 -> subject id
# ---------------------------------------------------------------------------
def load_aninames(path: Path):
    con = sqlite3.connect(str(path))
    con.row_factory = sqlite3.Row
    return con


def load_aninames_char_names(con, char_ids: set[int]) -> dict[int, list[dict]]:
    """按官方角色 id 取 aninames 的角色别名，补纯假名/日文别名。"""
    out: dict[int, list[dict]] = collections.defaultdict(list)
    ids = list(char_ids)
    cur = con.cursor()
    for i in range(0, len(ids), 400):
        batch = [f"c/bangumi:{x}" for x in ids[i:i + 400]]
        q = (
            "SELECT entity,text,lang,kind,source,pref "
            "FROM names WHERE ekind='character' AND entity IN ("
            + ",".join("?" * len(batch)) + ")"
        )
        for row in cur.execute(q, batch):
            try:
                cid = int(str(row["entity"]).split(":", 1)[1])
            except Exception:
                continue
            out[cid].append(dict(row))
    return out


def merge_aninames_names(chars: dict[int, dict], extra: dict[int, list[dict]]) -> None:
    def add_pipe(ch: dict, field: str, value: str):
        value = clean(value)
        if not value:
            return
        old = clean(ch.get(field, ""))
        parts = [x.strip() for x in old.split("|") if x.strip()] if old else []
        if value not in parts:
            parts.append(value)
        ch[field] = "|".join(parts)

    for cid, ch in chars.items():
        for nm in extra.get(cid, []):
            text = clean(nm.get("text"))
            if not text:
                continue
            lang = (nm.get("lang") or "").strip()
            kind = (nm.get("kind") or "").strip()
            source = (nm.get("source") or "").strip()
            if lang == "ja" and kind == "reading":
                add_pipe(ch, "reading", text)
            elif lang == "ja":
                add_pipe(ch, "ja_alt", text)
            elif lang.startswith("zh") and not ch.get("zh") and source in ("bangumi", "wikidata", "anidb"):
                ch["zh"] = clean(_t2s(text))
            elif lang == "ja-Latn" and not ch.get("romaji"):
                ch["romaji"] = text
            elif lang == "en" and not ch.get("en"):
                ch["en"] = text



def query_work_candidates(con, alias_map: dict[str, set[str]]) -> dict[str, set[str]]:
    """flat alias -> set(work entity id)。只查动画作品。"""
    keys = list(alias_map)
    found: dict[str, set[str]] = collections.defaultdict(set)
    cur = con.cursor()
    for i in range(0, len(keys), 400):
        batch = keys[i:i + 400]
        sql = (
            "SELECT DISTINCT n.flat, n.entity "
            "FROM names n JOIN entities e ON e.id = n.entity "
            "WHERE n.ekind='work' AND e.medium='anime' "
            "AND n.flat IN (" + ",".join("?" * len(batch)) + ")"
        )
        for row in cur.execute(sql, batch):
            found[row["flat"]].add(row["entity"])
    return found


def load_work_meta(con, work_ids: set[str]):
    meta = {}
    names = collections.defaultdict(list)
    ids = list(work_ids)
    cur = con.cursor()
    for i in range(0, len(ids), 400):
        batch = ids[i:i + 400]
        q = "SELECT * FROM entities WHERE id IN (" + ",".join("?" * len(batch)) + ")"
        for row in cur.execute(q, batch):
            meta[row["id"]] = dict(row)
        q = (
            "SELECT entity,text,lang,kind,source,pref,flat "
            "FROM names WHERE ekind='work' AND entity IN ("
            + ",".join("?" * len(batch)) + ")"
        )
        for row in cur.execute(q, batch):
            names[row["entity"]].append(dict(row))
    ranks = {}
    for i in range(0, len(ids), 400):
        batch = ids[i:i + 400]
        q = "SELECT entity,rank FROM ranks WHERE entity IN (" + ",".join("?" * len(batch)) + ")"
        for row in cur.execute(q, batch):
            ranks[row["entity"]] = row["rank"]
    return meta, names, ranks


# ---------------------------------------------------------------------------
# 官方 Bangumi 角色
# ---------------------------------------------------------------------------
def parse_infobox(raw: str) -> tuple[dict, dict]:
    fields: dict[str, str] = {}
    aliases: dict[str, str] = {}
    in_alias = False
    for line in str(raw or "").replace("\r", "").split("\n"):
        line = line.strip()
        if not line:
            continue
        if line.startswith("|别名"):
            in_alias = True
            rest = line.split("=", 1)[1].strip() if "=" in line else ""
            if rest and rest not in {"{", "}"}:
                m = re.match(r"\[([^|\]]+)\|([^\]]*)\]", rest)
                if m:
                    aliases[m.group(1).strip()] = m.group(2).strip()
            continue
        if in_alias:
            if line.startswith("}"):
                in_alias = False
                continue
            m = re.match(r"\[([^|\]]+)\|([^\]]*)\]", line)
            if m:
                aliases[m.group(1).strip()] = m.group(2).strip()
            continue
        m = re.match(r"\|([^=]+?)\s*=\s*(.*)$", line)
        if m:
            key, value = m.group(1).strip(), m.group(2).strip()
            if key:
                fields[key] = value
    return fields, aliases


def load_official(archive: Path):
    sc_path = archive / "subject-characters.jsonlines"
    ch_path = archive / "character.jsonlines"
    if not sc_path.exists() or not ch_path.exists():
        raise FileNotFoundError(f"缺少官方归档：{sc_path} / {ch_path}")

    subject_map: dict[int, list[dict]] = collections.defaultdict(list)
    needed: set[int] = set()
    with sc_path.open(encoding="utf-8") as f:
        for line in f:
            try:
                o = json.loads(line)
            except Exception:
                continue
            typ = int(o.get("type") or 0)
            if typ not in (1, 2, 3, 4):
                continue
            sid = int(o.get("subject_id") or 0)
            cid = int(o.get("character_id") or 0)
            if not sid or not cid:
                continue
            subject_map[sid].append({
                "character_id": cid,
                "type": typ,
                "order": int(o.get("order") or 0),
            })
            needed.add(cid)

    for sid in subject_map:
        subject_map[sid].sort(key=lambda x: (x["type"], x["order"], x["character_id"]))

    chars: dict[int, dict] = {}
    with ch_path.open(encoding="utf-8") as f:
        for line in f:
            try:
                o = json.loads(line)
            except Exception:
                continue
            cid = int(o.get("id") or 0)
            if cid not in needed:
                continue
            if int(o.get("role") or 0) != 1:  # 只保留“角色”，排除机体/组织
                continue
            fields, aliases = parse_infobox(o.get("infobox") or "")
            name = clean(o.get("name"))
            zh = (clean(fields.get("简体中文名"))
                  or clean(aliases.get("第二中文名"))
                  or clean(aliases.get("中文名"))
                  or clean(aliases.get("简体中文名")))
            if not zh and has_han(name):
                zh = clean(_t2s(name))
            reading = (clean(fields.get("纯假名"))
                       or clean(aliases.get("纯假名"))
                       or clean(fields.get("假名"))
                       or clean(aliases.get("假名")))
            ja_alt = (clean(fields.get("日文名"))
                      or clean(aliases.get("日文名")))
            romaji = (clean(fields.get("罗马字"))
                      or clean(aliases.get("罗马字")))
            en = (clean(fields.get("英文名"))
                  or clean(aliases.get("英文名")))
            chars[cid] = {
                "id": cid,
                "name": name,
                "zh": clean(_t2s(zh)) if zh else "",
                "reading": reading,
                "ja_alt": ja_alt,
                "romaji": romaji,
                "en": en,
                "fields": fields,
                "aliases": aliases,
                "collects": int(o.get("collects") or 0),
            }
    return subject_map, chars


# ---------------------------------------------------------------------------
# 匹配
# ---------------------------------------------------------------------------
def name_score(alias: dict, nm: dict) -> float:
    alang = alias.get("lang") or ("han" if has_han(alias.get("text")) else "")
    nlang = nm.get("lang") or ""
    text = alias.get("text") or ""
    ntext = nm.get("text") or ""

    if alang == "han":
        if nlang.startswith("zh"):
            v = 14.0
        elif nlang == "ja" and has_han(ntext):
            v = 10.0
        elif nlang == "ja":
            v = 7.0
        elif nlang in ("ja-Latn", "en", "latin"):
            v = 6.0
        else:
            v = 6.5
    elif alang == "ja":
        if nlang == "ja":
            v = 13.0
        elif nlang.startswith("zh"):
            v = 11.0
        elif nlang in ("ja-Latn", "en"):
            v = 8.0
        else:
            v = 6.5
    elif alang in ("latin", "en"):
        if nlang in ("ja-Latn", "en"):
            v = 11.0
        elif nlang == "ja":
            v = 7.0
        elif nlang.startswith("zh"):
            v = 6.0
        else:
            v = 5.5
    else:
        v = 6.0

    kind = nm.get("kind") or ""
    if kind in ("official", "main"):
        v += 2.0
    elif kind == "synonym":
        v += 0.5
    if nm.get("source") == "bangumi":
        v += 2.0
    if nm.get("pref") == 1:
        v += 1.0
    return v


def score_candidate(s: dict, wid: str, meta: dict, names: list[dict],
                    rank: float | None, subject_count: int) -> float | None:
    best = 0.0
    for alias in s["titles"]:
        for f in flat_variants(alias["text"]):
            for nm in names:
                if nm.get("flat") == f:
                    best = max(best, name_score(alias, nm))
    if best <= 0:
        return None
    score = best

    ny = meta.get("year")
    if s.get("year") and ny:
        d = abs(int(s["year"]) - int(ny))
        if d == 0:
            score += 12
        elif d == 1:
            score += 6
        elif d == 2:
            score += 1
        else:
            score -= 8

    st = (s.get("type") or "").upper()
    ct = (meta.get("type") or "").upper()
    local_ova = ("OVA" in st or "剧场版" in st or "MOVIE" in st)
    cand_movie = ct in ("MOVIE", "OVA", "ONA", "SPECIAL")
    if local_ova and cand_movie:
        score += 4
    elif not local_ova and ct == "TV":
        score += 3
    elif local_ova and ct == "TV":
        score -= 3
    elif not local_ova and cand_movie:
        score -= 2

    if meta.get("origin") == "JP":
        score += 1.0
    if subject_count:
        score += min(subject_count / 20.0, 3.0)
    if rank is not None:
        try:
            score += max(0.0, 1.0 - float(rank)) * 1.5
        except Exception:
            pass
    return score


def pick_candidate(s: dict, cand_ids: set[str], meta: dict, names: dict,
                   ranks: dict, subject_counts: dict):
    scored = []
    for wid in cand_ids:
        m = meta.get(wid)
        if not m:
            continue
        try:
            sid = int(wid.split(":", 1)[1])
        except Exception:
            continue
        sc = score_candidate(s, wid, m, names.get(wid, []), ranks.get(wid), subject_counts.get(sid, 0))
        if sc is None:
            continue
        scored.append((sc, wid, sid))
    if not scored:
        return None
    scored.sort(key=lambda x: (-x[0], x[1]))
    best = scored[0]
    second = scored[1] if len(scored) > 1 else None
    margin = best[0] - second[0] if second else 999
    method = "exact"
    if len(scored) > 1:
        method = "exact-ambiguous" if margin < 1.0 else "exact-multi"
    return {
        "score": best[0],
        "wid": best[1],
        "sid": best[2],
        "method": method,
        "margin": margin,
        "candidates": scored[:6],
    }


# ---------------------------------------------------------------------------
# 术语
# ---------------------------------------------------------------------------
def term_priority(rel_type: int, kind: str, collects: int) -> tuple:
    # 越小越优先：主角 > 配角 > 客串；名字 > 读音；收藏高优先
    return (rel_type if rel_type in (1, 2, 3, 4) else 9, 0 if kind == "name" else 1, -collects)


def build_terms_for_subject(sid: int, subject_map: dict, chars: dict,
                            title_flats: set[str] | None = None):
    title_flats = title_flats or set()
    terms: dict[str, dict] = {}
    conflicts = []
    for rel in subject_map.get(sid, []):
        cid = rel["character_id"]
        ch = chars.get(cid)
        if not ch:
            continue
        zh = clean(ch.get("zh"))
        if not zh or is_generic_zh(zh):
            continue
        if zh in {"音响师", "录音师", "制作人", "导演", "经纪人", "店长", "主持人", "解说", "旁白"}:
            continue
        # 角色主名、日文别名、纯假名都作为日文侧候选
        ja_candidates = []
        for field in ("name", "ja_alt", "reading"):
            raw = ch.get(field) or ""
            for v in str(raw).split("|"):
                v = clean(v)
                if not v or v == zh:
                    continue
                # 去掉 “角色名(作品名)” 这种 Danbooru 消歧后缀
                base = re.sub(r"[\s]*[\(（].*?[\)）][\s]*$", "", v).strip()
                if base:
                    v = base
                if not v or v == zh:
                    continue
                if not (has_han(v) or has_kana(v)):
                    continue
                if len(v) < 2 and not has_kana(v):
                    continue
                if flat(v) in title_flats:
                    continue
                if v in {"おやじ", "おやじさん", "やぶ医者", "医者", "先生",
                         "母さん", "父さん", "兄さん", "姉さん", "お前", "俺", "私"}:
                    continue
                ja_candidates.append(v)

        # 关键：中文名本身如果是日文汉字，也允许做“中文写法”
        for ja in dict.fromkeys(ja_candidates):
            prio = term_priority(rel["type"], "name", ch.get("collects", 0))
            reading_set = {clean(x) for x in str(ch.get("reading") or "").split("|") if clean(x)}
            kind = "reading" if ja in reading_set else "name"
            old = terms.get(ja)
            if old is None or prio < old["prio"]:
                if old and old["zh"] != zh:
                    conflicts.append((ja, old["zh"], zh))
                terms[ja] = {
                    "ja": ja,
                    "zh": zh,
                    "kind": kind,
                    "prio": prio,
                }
    # 同一部番里共享姓氏的角色，自动补“只叫名字”的术语：
    # 例如 秋月愛莉/秋月孝三/秋月真理奈 → 愛莉→爱莉、愛莉（中文写法）→爱莉、真理奈→真理奈。
    # 用户明确要求无字幕组里番也要能对上「爱莉」这种简称。
    name_pairs = []
    for rel in subject_map.get(sid, []):
        ch = chars.get(rel["character_id"])
        if not ch:
            continue
        zh = clean(ch.get("zh"))
        ja = clean(ch.get("name"))
        reading = clean(ch.get("reading"))
        collects = int(ch.get("collects") or 0)
        if zh and ja and len(zh) >= 4 and len(ja) >= 4:
            name_pairs.append((ja, zh, reading, collects))
    def _cplen(a: str, b: str) -> int:
        k = 0
        for x, y in zip(a, b):
            if x != y:
                break
            k += 1
        return k
    def _kata(s: str) -> str:
        return "".join(chr(ord(c) + 0x60) if 0x3041 <= ord(c) <= 0x3096 else c for c in s)
    def _add_var(key: str, val: str, prio):
        if not key or (key == val and key in terms):
            return
        old = terms.get(key)
        if old is None or (old["zh"] != val and prio < old["prio"]):
            terms[key] = {"ja": key, "zh": val, "kind": "given", "prio": prio}
    prio_given = term_priority(2, "name", 0)
    for i, (ja, zh, reading, collects) in enumerate(name_pairs):
        k = 0
        for j, (ja2, zh2, _r2, _c2) in enumerate(name_pairs):
            if i == j:
                continue
            k = max(k, min(_cplen(zh, zh2), _cplen(ja, ja2)))
        rparts = [x for x in re.split(r"[\s　]+", reading) if x]
        shared = (k >= 2 and len(zh) - k >= 2 and len(ja) - k >= 2 and zh[:k] == ja[:k])
        if shared:
            surname_ja, surname_zh = ja[:k], zh[:k]
            short_ja, short_zh = ja[k:], zh[k:]
            _add_var(short_ja, short_zh, prio_given)
            _add_var(short_zh, short_zh, prio_given)
            # 老师称呼：秋月先生 -> 秋月老师（不把「秋月」单独映射到某个角色）
            _add_var(surname_ja + "先生", surname_zh + "老师", prio_given)
            if len(rparts) >= 2:
                giv_kata = _kata(rparts[-1])
                _add_var(giv_kata, short_zh, prio_given)
                for suf in ("ちゃん", "たん", "さん", "くん"):
                    _add_var(giv_kata + suf, short_zh, prio_given)
                # 「もうアイリったら」这类口语前接假名，短名边界规则会漏，整段收掉
                _add_var(giv_kata + "ったら", short_zh, prio_given)
                _add_var("".join(rparts[-1:]) + "たん", short_zh, prio_given)
                _add_var(_kata("".join(rparts)), zh, prio_given)
                _add_var(_kata(rparts[0]), surname_zh, prio_given)
        elif collects >= 10 and len(zh) == 4 and len(ja) == 4 and len(rparts) == 2:
            # 高频 4 字名（2 字姓 + 2 字名）：倉中紗奈/くらなか さな → サナ→纱奈
            # 低频/一次性角色不扩散片假名别名，避免大量常见读音误配。
            surname_zh, short_zh = zh[:2], zh[2:]
            giv_kata = _kata(rparts[-1])
            _add_var(giv_kata, short_zh, prio_given)
            _add_var(_kata("".join(rparts)), zh, prio_given)
            _add_var(_kata(rparts[0]), surname_zh, prio_given)

    # 只保留确有汉字/假名的条目；去掉纯英文
    out = []
    for t in terms.values():
        if not (has_han(t["ja"]) or has_kana(t["ja"])):
            continue
        out.append(t)
    out.sort(key=lambda x: (x["prio"], x["ja"]))
    return out, conflicts


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", default=str(TITLES))
    ap.add_argument("--aninames", default=str(ANINAMES))
    ap.add_argument("--archive", default=str(ARCHIVE))
    ap.add_argument("--outdir", default=str(OUTDIR))
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 部，调试用")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--min-score", type=float, default=6.0)
    args = ap.parse_args()

    t0 = time.time()
    series = load_series(Path(args.series))
    if args.limit:
        series = series[:args.limit]
    print(f"[1/6] 本地番剧：{len(series)}", flush=True)

    alias_owner: dict[str, set[str]] = collections.defaultdict(set)
    for s in series:
        for t in s["titles"]:
            for f in flat_variants(t["text"]):
                alias_owner[f].add(s["id"])
    print(f"      唯一别名 key：{len(alias_owner)}", flush=True)

    con = load_aninames(Path(args.aninames))
    found = query_work_candidates(con, alias_owner)
    series_candidates: dict[str, set[str]] = collections.defaultdict(set)
    for f, owners in alias_owner.items():
        for wid in found.get(f, ()):
            for sid in owners:
                series_candidates[sid].add(wid)
    print(f"[2/6] 精确命中番剧：{len(series_candidates)} / {len(series)}", flush=True)

    all_wids = set()
    for ids in series_candidates.values():
        all_wids |= ids
    meta, work_names, ranks = load_work_meta(con, all_wids)
    print(f"      候选作品：{len(all_wids)}", flush=True)

    subject_map, chars = load_official(Path(args.archive))
    extra_names = load_aninames_char_names(con, set(chars))
    merge_aninames_names(chars, extra_names)
    subject_counts = {sid: len(rows) for sid, rows in subject_map.items()}
    print(f"[3/6] 官方角色：{len(chars)}；作品关联：{sum(subject_counts.values())}；条目：{len(subject_counts)}", flush=True)

    matched = {}
    unmatched = []
    for idx, s in enumerate(series, 1):
        cand_ids = series_candidates.get(s["id"], set())
        direct_sid = s.get("bangumi_id")
        if direct_sid and int(direct_sid) in subject_map:
            picked = {"score": 999.0, "wid": None, "sid": int(direct_sid),
                      "method": "bangumi_id", "margin": 1.0, "candidates": []}
        else:
            picked = pick_candidate(s, cand_ids, meta, work_names, ranks, subject_counts) if cand_ids else None
        # 若首选条目没有官方角色，尝试同分候选里第一个有角色的
        if picked and picked["sid"] not in subject_map:
            alt = None
            for sc, wid, sid in picked["candidates"]:
                if sid in subject_map:
                    alt = {"score": sc, "wid": wid, "sid": sid,
                           "method": picked["method"] + "-chars", "margin": picked["margin"],
                           "candidates": picked["candidates"]}
                    break
            if alt:
                picked = alt
        if picked and picked["score"] >= args.min_score and picked["sid"] in subject_map:
            matched[s["id"]] = picked
        else:
            unmatched.append(s)
        if idx % 500 == 0:
            print(f"      匹配 {idx}/{len(series)}，已定 {len(matched)}", flush=True)

    print(f"[4/6] 可生成角色表的番剧：{len(matched)} / {len(series)}", flush=True)

    # 生成角色 + 术语
    recs = []
    term_rows = []
    conflicts = []
    for s in series:
        p = matched.get(s["id"])
        if not p:
            continue
        sid = p["sid"]
        for rel in subject_map.get(sid, []):
            cid = rel["character_id"]
            ch = chars.get(cid)
            if not ch:
                continue
            recs.append({
                "series_id": s["id"],
                "canonical": s["canonical"],
                "subject_id": sid,
                "character_id": cid,
                "rel_type": rel["type"],
                "order": rel["order"],
                "name_ja": ch.get("name") or "",
                "name_zh": ch.get("zh") or "",
                "reading_ja": ch.get("reading") or "",
                "ja_alt": ch.get("ja_alt") or "",
                "romaji": ch.get("romaji") or "",
                "name_en": ch.get("en") or "",
                "collects": ch.get("collects", 0),
            })
        terms, cf = build_terms_for_subject(
            sid, subject_map, chars,
            {x for t in s["titles"] for x in flat_variants(t["text"])},
        )
        for t in terms:
            term_rows.append({
                "series_id": s["id"],
                "canonical": s["canonical"],
                "subject_id": sid,
                "ja": t["ja"],
                "zh": t["zh"],
                "kind": t["kind"],
                "priority": t["prio"][0] * 10 + t["prio"][1],
            })
        conflicts.extend(cf)

    print(f"[5/6] 角色行：{len(recs)}；术语行：{len(term_rows)}", flush=True)

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    if args.no_write:
        print("[6/6] --no-write，未写文件")
        return 0

    final_db_path = outdir / "anime_characters.sqlite"
    db_path = outdir / "anime_characters.new.sqlite"
    try:
        if db_path.exists():
            db_path.unlink()
    except Exception:
        pass
    db = sqlite3.connect(str(db_path))
    db.execute("PRAGMA journal_mode=OFF")
    db.execute("PRAGMA synchronous=OFF")
    db.executescript("""
    CREATE TABLE series (
        series_id TEXT PRIMARY KEY,
        canonical TEXT NOT NULL,
        year INTEGER,
        episodes INTEGER,
        type TEXT,
        bangumi_subject_id INTEGER,
        match_score REAL,
        match_method TEXT,
        match_margin REAL,
        char_count INTEGER,
        term_count INTEGER,
        zh_count INTEGER
    );
    CREATE TABLE characters (
        series_id TEXT NOT NULL,
        bangumi_subject_id INTEGER NOT NULL,
        bangumi_character_id INTEGER NOT NULL,
        rel_type INTEGER NOT NULL,
        sort_order INTEGER NOT NULL,
        name_ja TEXT,
        name_zh TEXT,
        reading_ja TEXT,
        ja_alt TEXT,
        romaji TEXT,
        name_en TEXT,
        collects INTEGER,
        PRIMARY KEY (series_id, bangumi_character_id)
    );
    CREATE TABLE terms (
        series_id TEXT NOT NULL,
        ja TEXT NOT NULL,
        zh TEXT NOT NULL,
        kind TEXT NOT NULL,
        priority INTEGER NOT NULL,
        PRIMARY KEY (series_id, ja)
    );
    CREATE INDEX idx_characters_series ON characters(series_id);
    CREATE INDEX idx_terms_series ON terms(series_id);
    """)

    rec_by_series = collections.defaultdict(list)
    for r in recs:
        rec_by_series[r["series_id"]].append(r)
    term_by_series = collections.defaultdict(list)
    for r in term_rows:
        term_by_series[r["series_id"]].append(r)

    for s in series:
        p = matched.get(s["id"])
        rr = rec_by_series.get(s["id"], [])
        tt = term_by_series.get(s["id"], [])
        db.execute(
            "INSERT INTO series VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                s["id"], s["canonical"], s.get("year"), s.get("episodes"), s.get("type"),
                p["sid"] if p else None, p["score"] if p else None,
                p["method"] if p else "", p["margin"] if p else None,
                len(rr), len(tt), sum(1 for x in rr if x["name_zh"]),
            ),
        )
        db.executemany(
            "INSERT OR REPLACE INTO characters VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [(r["series_id"], r["subject_id"], r["character_id"], r["rel_type"], r["order"],
              r["name_ja"], r["name_zh"], r["reading_ja"], r["ja_alt"], r["romaji"],
              r["name_en"], r["collects"]) for r in rr],
        )
        db.executemany(
            "INSERT OR REPLACE INTO terms VALUES (?,?,?,?,?)",
            [(r["series_id"], r["ja"], r["zh"], r["kind"], r["priority"]) for r in tt],
        )
    db.commit()
    db.close()

    # TSV
    with (outdir / "series_characters.tsv").open("w", encoding="utf-8-sig", newline="") as f:
        f.write("series_id\tcanonical\tsubject_id\tcharacter_id\ttype\torder\tname_ja\tname_zh\treading_ja\tja_alt\tromaji\tname_en\tcollects\n")
        for r in recs:
            f.write("\t".join(str(r[k]) for k in (
                "series_id", "canonical", "subject_id", "character_id", "rel_type", "order",
                "name_ja", "name_zh", "reading_ja", "ja_alt", "romaji", "name_en", "collects")) + "\n")
    with (outdir / "series_terms.tsv").open("w", encoding="utf-8-sig", newline="") as f:
        f.write("series_id\tcanonical\tsubject_id\tja\tzh\tkind\tpriority\n")
        for r in term_rows:
            f.write("\t".join(str(r[k]) for k in (
                "series_id", "canonical", "subject_id", "ja", "zh", "kind", "priority")) + "\n")

    with (outdir / "anime_characters.jsonl").open("w", encoding="utf-8") as f:
        for r in recs:
            obj = {
                "series_id": r["series_id"],
                "series": r["canonical"],
                "bangumi_subject_id": r["subject_id"],
                "character_id": r["character_id"],
                "role": r["rel_type"],
                "order": r["order"],
                "name_ja": r["name_ja"],
                "name_zh": r["name_zh"],
                "reading_ja": [x for x in str(r["reading_ja"]).split("|") if x],
                "aliases_ja": [x for x in str(r["ja_alt"]).split("|") if x],
                "romaji": r["romaji"],
                "name_en": r["name_en"],
            }
            f.write(json.dumps(obj, ensure_ascii=False) + "\n")

    with (outdir / "anime_terms.jsonl").open("w", encoding="utf-8") as f:
        for r in term_rows:
            f.write(json.dumps({
                "series_id": r["series_id"],
                "series": r["canonical"],
                "bangumi_subject_id": r["subject_id"],
                "ja": r["ja"],
                "zh": r["zh"],
                "kind": r["kind"],
                "priority": r["priority"],
            }, ensure_ascii=False) + "\n")

    with (outdir / "unmatched.tsv").open("w", encoding="utf-8-sig", newline="") as f:
        f.write("series_id\tcanonical\tyear\tepisodes\ttype\n")
        for s in unmatched:
            f.write("\t".join(str(x or "") for x in (
                s["id"], s["canonical"], s.get("year"), s.get("episodes"), s.get("type"))) + "\n")

    report = []
    report.append(f"构建时间：{time.strftime('%Y-%m-%d %H:%M:%S')}")
    report.append(f"本地番剧：{len(series)}")
    report.append(f"精确命中候选：{len(series_candidates)}")
    report.append(f"可生成角色表：{len(matched)}")
    report.append(f"未匹配：{len(unmatched)}")
    report.append(f"角色行：{len(recs)}")
    report.append(f"术语行：{len(term_rows)}")
    report.append(f"术语冲突：{len(conflicts)}")
    report.append("")
    report.append("匹配分布：")
    for k, v in collections.Counter(p["method"] for p in matched.values()).most_common():
        report.append(f"  {k}: {v}")
    report.append("")
    report.append("角色类型分布：")
    for k, v in collections.Counter(r["rel_type"] for r in recs).most_common():
        report.append(f"  type {k}: {v}")
    report.append("")
    report.append("未匹配样例：")
    for s in unmatched[:50]:
        report.append(f"  {s['id']}\t{s['canonical']}\t{s.get('year') or '?'}")
    (outdir / "build_report.txt").write_text("\n".join(report), encoding="utf-8")

    # 原子替换正式数据库；若字幕任务正占用旧库，保留 .new.sqlite，下次点 BAT 再替换
    replaced = False
    for attempt in range(4):
        try:
            os.replace(str(db_path), str(final_db_path))
            replaced = True
            break
        except PermissionError:
            time.sleep(1.0)
        except Exception as e:
            print(f"[警告] 数据库替换失败：{e}")
            break
    if not replaced:
        print(f"[警告] 角色数据库正被字幕任务占用：新库暂存为 {db_path}；关闭正在跑的任务后再点一次 BAT 即可自动替换")
    print(f"[6/6] 输出：{final_db_path if replaced else db_path}")
    print(f"      {outdir / 'series_characters.tsv'}")
    print(f"      {outdir / 'series_terms.tsv'}")
    print(f"      {outdir / 'build_report.txt'}")
    print(f"      用时 {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
