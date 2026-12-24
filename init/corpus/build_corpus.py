# -*- coding: utf-8 -*-
"""统一样式/语言识别的 ASS/SRT 双语语料构建器。

原则：
  - 不假设字幕组好坏，全部字幕都解析进库，用 group_class/domain 标签分层，后续按质量权重使用。
  - 只做日语→中文句对；过滤 Screen/屏字/Title/Staff、ASS 绘图命令（{\\p1}m ...）、纯罗马字行。
  - 同目录多字幕共享 series_key，便于后续统一专名/术语。
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
ROOT_DEFAULT = "."

TAG_RE = re.compile(r"\{[^}]*\}")
DRAW_RE = re.compile(r"\\p[1-9]")
KANA_RE = re.compile(r"[\u3040-\u30ff]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
HANGUL_RE = re.compile(r"[\uac00-\ud7af]")
LATIN_RE = re.compile(r"[A-Za-z]")

SKIP_STYLE_RE = re.compile(
    r"(screen|屏字|屏幕|sign|title|staff|note|comment|subhead|opening|ending|credit|logo|"
    r"字幕|标题|制作|片头字|片尾字|特效字|注|说明|ktv|karaoke)", re.I)
LYRIC_STYLE_RE = re.compile(
    r"(^|[-_ ])(op|ed|lyric|song|mv)([-_ 0-9]|$)|歌|"
    r"^(?:op|ed|lyric|song)(?:jp|ja|jpn|japanese|cn|ch|chs|cht|zh|sc|tc|chinese)?\d*$", re.I)

def is_lyric_style(style: str) -> bool:
    st = (style or "").strip()
    if not st:
        return False
    if LYRIC_STYLE_RE.search(st):
        return True
    compact = re.sub(r"[^a-z0-9]", "", st.lower())
    return bool(re.fullmatch(r"(?:op|ed)(?:jp|ja|jpn|cn|ch|chs|cht|zh|sc|tc|chinese)?\d*", compact))
JA_STYLE_RE = re.compile(r"(^|[^a-z])(ja|jp|jpn|japanese|jap|日文|日语)([^a-z]|$)", re.I)
ZH_STYLE_RE = re.compile(r"(^|[^a-z])(cn|ch|zh|chs|cht|sc|tc|gb|big5|chinese|中文|简体|繁体|繁中|简中)([^a-z]|$)", re.I)

# 组名/来源识别（仅分类标签，不作为入库门槛）
GROUP_KEYWORDS = [
    ("personal_high", ("种族骑士团", "黑鬼杀手", "anti-dei", "evemeaqua", "tsukigakirei")),
    ("high_normal", ("悠哈璃羽", "悠哈", "千夏字幕组", "千夏", "樱都字幕组", "桜都字幕组", "sakurato", "樱都", "桜都", "北宇治", "星空字幕组", "绿茶字幕组", "喵萌奶茶屋", "喵萌", "sweetsub", "拨雪寻春")),
    ("high_hentai", ("魔穗字幕组", "魔穗", "maho.sub", "宵夜字幕组", "宵夜", "夜樱字幕组", "夜樱", "脸肿字幕组", "脸肿")),
    ("low_or_unknown", ("荻原", "萩原", "未知字幕组", "字幕提取", "提取字幕", "ocr", "机翻", "文言v2", "迅雷", "lolihouse", "netflix", "奈飞")),
]

DOMAIN_HENTAI_KEYS = ("里番", "里番动漫", "成人动漫", "工口", "18禁", "h动漫")


def decode_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "utf-16", "gb18030", "cp932", "big5"):
        try:
            t = raw.decode(enc)
            if t.count("\ufffd") < 5:
                return t
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def classify_domain(rel_path: str) -> str:
    low = rel_path.lower()
    for k in DOMAIN_HENTAI_KEYS:
        if k in low:
            return "hentai"
    return "normal"


def classify_group(path: str) -> tuple[str, str]:
    low = path.lower()
    # 先匹配明确低质，避免被未知词吞掉
    for cls, kws in GROUP_KEYWORDS:
        for kw in kws:
            if kw.lower() in low:
                return cls, kw
    # 从 [..] 【..】 里取一个原始组名标签
    m = re.search(r"[\[【]([^\]】]{1,40})[\]】]", os.path.basename(path))
    raw = m.group(1) if m else "unknown"
    return "unknown", raw


_CATEGORY_DIRS = ("【已看动漫分类】", "【已看动漫BT分类】", "【已看动漫国产分类】",
                  "【已看动漫国产BT分类】", "【已看里番动漫分类】", "【已看里番BT动漫分类】",
                  "🖤🖤🖤没看里番🖤🖤🖤")
_AUX_DIR_RE = re.compile(
    r"^(简体|繁体|简中|繁中|简体中文|繁体中文|简|繁|chs|cht|sc|tc|cn|jp|ja|"
    r"外挂|外挂字幕|字幕|fonts?|字体|改字体|.*更改.*字体.*|@my.*|.*字幕组.*|"
    r".*字幕.*|.*翻译.*|.*rip.*|.*web.*|.*bd.*)$", re.I)
_SEASON_RE = re.compile(r"^(\d{1,2}\..+|第[0-9一二三四五六七八九十]+季|S\d+.*|Season\s*\d.*)$", re.I)


def series_key_of(path: str, root: str) -> str:
    """把同番的不同字幕组/简繁/季目录归到同一作品键，避免同番被算成几十部。"""
    rel = os.path.relpath(path, root)
    parts = rel.split(os.sep)
    dirs = parts[:-1]
    for i, d in enumerate(dirs):
        if d in _CATEGORY_DIRS or d.lower() in ("【已看里番动漫分类】", "【已看里番bt动漫分类】"):
            cat = d
            after = dirs[i + 1:]
            # 跳过 【A】 这样的首字母索引
            if after and re.fullmatch(r"【[A-Za-z0-9#]+】", after[0]):
                letter = after[0]
                rest = after[1:]
                if rest:
                    title = rest[0]
                    key = f"{cat}\\{letter}\\{title}"
                    # 季目录：01.光之美少女 / 第2季 / S02
                    if len(rest) >= 2 and _SEASON_RE.match(rest[1]):
                        key += f"\\{rest[1]}"
                    return key
            # 合集式目录：去掉尾部 简体/繁体/字幕组/外挂 等辅助目录，保留作品目录
            kept = list(after)
            while kept and _AUX_DIR_RE.match(kept[-1]):
                kept.pop()
            if kept:
                # 对 1969-2022合集\2012\... 取最后两级中的作品目录
                if "合集" in cat or any("合集" in x for x in kept):
                    return f"{cat}\\" + "\\".join(kept[-2:])
                return f"{cat}\\" + "\\".join(kept)
            return cat
    # 其他目录：LF Final 这类合集按「厂牌\作品名（去集数）」细分，避免整个合集共用作品键
    if dirs and dirs[0].lower() == "lf final":
        base = os.path.splitext(parts[-1])[0]
        base = re.sub(
            r"[\s　]*(?:#?\d+|第[0-9一二三四五六七八九十]+[话話集]|Vol\.?\s*\d+|EP\.?\s*\d+|"
            r"(?:EX|Premium|Complete)\b.*)$", "", base, flags=re.I).strip()
        studio = dirs[2] if len(dirs) >= 3 else dirs[-1]
        return f"{dirs[0]}\\{studio}\\{base[:28]}"
    kept = [d for d in dirs if not _AUX_DIR_RE.match(d)]
    if kept:
        return kept[0] if len(kept) == 1 else kept[0]
    return os.path.splitext(parts[-1])[0]


def clean_ass_text(s: str) -> tuple[str, bool]:
    if DRAW_RE.search(s or ""):
        return "", True
    s = TAG_RE.sub("", s or "")
    s = s.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
    # 少量残留 ASS 转义
    s = s.replace("\\,", ",").replace("\\{", "{").replace("\\}", "}")
    lines = [re.sub(r"\s+", " ", x).strip() for x in s.split("\n")]
    return " ".join(x for x in lines if x), False


def _tsec(x: str) -> float:
    h, m, s = x.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _lang_of_piece(style: str, text: str) -> str:
    st = style or ""
    kana = len(KANA_RE.findall(text))
    cjk = len(CJK_RE.findall(text))
    hangul = len(HANGUL_RE.findall(text))
    latin = len(LATIN_RE.findall(text))
    if hangul and hangul >= max(kana, cjk):
        return "ko"
    if kana >= 1 and kana * 2 >= max(1, cjk):
        return "ja"
    if JA_STYLE_RE.search(st):
        if cjk >= 1 and kana == 0:
            # 样式明确 JP 的全汉字日文（如 無理）允许，但必须不是长中文
            if len(text) <= 12:
                return "ja"
        if kana >= 1:
            return "ja"
    if cjk >= 1 and kana == 0:
        return "zh"
    if ZH_STYLE_RE.search(st) and kana == 0 and cjk >= 1:
        return "zh"
    if kana >= 1:
        return "ja"
    if cjk >= 1:
        return "zh"
    if latin >= 2 and not kana and not cjk:
        return "en"
    return "none"


def _script_of_zh(zh: str) -> str:
    return "t" if _t2s(zh) != zh else "s"


_T2S = None
def _t2s(s: str) -> str:
    global _T2S
    if _T2S is None:
        try:
            import opencc
            _T2S = opencc.OpenCC("t2s").convert
        except Exception:
            trad = set("這個們來時說會為對後裡麼樣種現開關點還進發經體實無與從頭聽寫學問間見話語車門東書長國愛戀聲樂風雲夢")
            _T2S = lambda x: "".join(ch for ch in x if ch not in trad)
    return _T2S(s)


def _norm_key(t: str) -> str:
    t = re.sub(r"\s+", "", str(t or ""))
    return t


def _valid_pair(ja: str, zh: str) -> bool:
    if not ja or not zh:
        return False
    if len(ja) < 1 or len(zh) < 1 or len(ja) > 140 or len(zh) > 140:
        return False
    kana = len(KANA_RE.findall(ja))
    cjk_j = len(CJK_RE.findall(ja))
    cjk_z = len(CJK_RE.findall(zh))
    if kana == 0:
        # 无假名的日文只可能是样式明确的短全汉字句；过短/全汉字易与中文混淆，保守丢弃
        return False
    if cjk_z < 1:
        return False
    if KANA_RE.search(zh):
        return False
    if _norm_key(ja) == _norm_key(zh):
        return False
    # 过滤绘图路径/代码/纯数字
    if re.search(r"(?:\bm\s+-?\d+\s+-?\d+\s+[lc]|\bl\s+-?\d+|\bc\s+\d|\bval\b|\\[A-Za-z]+$)", ja, re.I):
        return False
    if sum(ch.isdigit() for ch in ja) > len(ja) * 0.6 and kana < 2:
        return False
    # 中文里拉丁字母占比过高（纯英文残留/罗马字）
    latin_z = len(LATIN_RE.findall(zh))
    if latin_z > cjk_z * 3 and latin_z > 6:
        return False
    return True


def _pair_events(events: list[dict], kind_default: str):
    """events: start,end,text,style,kind,lang,inline? 返回 pair dict list + counts."""
    # 先做时间桶精确配对
    buckets = collections.defaultdict(lambda: {"ja": [], "zh": []})
    for e in events:
        if e["lang"] not in ("ja", "zh"):
            continue
        key = (round(e["start"], 3), round(e["end"], 3))
        buckets[key][e["lang"]].append(e["text"])
    pairs = []
    used_events = set()
    for (st, en), g in sorted(buckets.items()):
        if g["ja"] and g["zh"]:
            ja = " ".join(g["ja"]).strip()
            zh = " ".join(g["zh"]).strip()
            if _valid_pair(ja, zh):
                # kind：本桶里任一事件标 lyric 则视为 lyric
                # 这里用默认 kind，歌曲由文件级/样式级决定；稍后在文件级覆盖
                pairs.append({"start": st, "end": en, "ja": ja, "zh": zh, "match": "exact",
                              "kind": kind_default})
    if pairs:
        return pairs

    # 兜底：仅当文件没有任何精确配对时，按时间重叠贪心配对（处理时轴略有出入的双语字幕）
    ja_ev = sorted([e for e in events if e["lang"] == "ja"], key=lambda x: x["start"])
    zh_ev = sorted([e for e in events if e["lang"] == "zh"], key=lambda x: x["start"])
    if not ja_ev or not zh_ev:
        return []
    j = 0
    used_z = set()
    for a in ja_ev:
        while j < len(zh_ev) and zh_ev[j]["end"] <= a["start"] - 0.8:
            j += 1
        best_i, best_ov = -1, 0.0
        k = j
        while k < len(zh_ev) and zh_ev[k]["start"] < a["end"] + 0.8 and k < j + 8:
            if k not in used_z:
                ov = min(a["end"], zh_ev[k]["end"]) - max(a["start"], zh_ev[k]["start"])
                if ov > best_ov:
                    best_ov, best_i = ov, k
            k += 1
        if best_i >= 0:
            dur = max(0.2, min(a["end"] - a["start"], zh_ev[best_i]["end"] - zh_ev[best_i]["start"]))
            if best_ov / dur >= 0.35 and _valid_pair(a["text"], zh_ev[best_i]["text"]):
                used_z.add(best_i)
                pairs.append({"start": a["start"], "end": a["end"], "ja": a["text"],
                              "zh": zh_ev[best_i]["text"], "match": "overlap", "kind": kind_default})
    return pairs


def parse_ass(raw_text: str) -> tuple[list[dict], int]:
    events = []
    section = ""
    fields = None
    n_dialog = 0
    for line in raw_text.splitlines():
        s = line.strip("\ufeff\r\n ")
        if not s:
            continue
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1].strip().lower()
            fields = None
            continue
        if section != "events":
            continue
        if s.lower().startswith("format:"):
            fields = [x.strip().lower() for x in s.split(":", 1)[1].split(",")]
            continue
        if not s.startswith("Dialogue:"):
            continue
        n_dialog += 1
        body = s[len("Dialogue:"):]
        # 逗号分隔：最后字段是 Text，含逗号也不拆；但 Format 列可能不是 10 个，按 Format 定位
        if fields:
            parts = body.split(",", len(fields) - 1)
            if len(parts) < len(fields):
                continue
            d = dict(zip(fields, parts))
            style = d.get("style", "").strip()
            st_s, en_s, text = d.get("start", ""), d.get("end", ""), d.get("text", "")
        else:
            parts = body.split(",", 9)
            if len(parts) < 10:
                continue
            style, st_s, en_s, text = parts[3].strip(), parts[1], parts[2], parts[9]
        try:
            st, en = _tsec(st_s), _tsec(en_s)
        except Exception:
            continue
        if en <= st:
            continue
        cleaned, is_draw = clean_ass_text(text)
        if is_draw or not cleaned:
            continue
        if SKIP_STYLE_RE.search(style):
            # 歌曲样式即使在 OP/ED 里也保留；只有明确的屏幕字/制作/注释才跳过
            if not (is_lyric_style(style) and not re.search(r"(screen|屏字|屏幕|title|staff|note|comment)", style, re.I)):
                continue
        kind = "lyric" if is_lyric_style(style) else "dialogue"
        # 一条事件内可能 \N 分隔日/中两行：clean 后可能仍带换行；逐行分类后再合并
        sublines = [x.strip() for x in re.split(r"\n+", clean_ass_text(text)[0]) if x.strip()] if "\n" in text else [cleaned]
        # 上面 clean_ass_text 已把换行变空格，这里改从原始 text 拆行以保留行级语言
        raw_lines = re.split(r"\\N|\\n|\r?\n", TAG_RE.sub("", text))
        raw_lines = [re.sub(r"\s+", " ", re.sub(r"\\h", " ", x)).strip() for x in raw_lines]
        raw_lines = [x for x in raw_lines if x]
        if len(raw_lines) >= 2:
            grouped = collections.defaultdict(list)
            for ln in raw_lines:
                lg = _lang_of_piece(style, ln)
                if lg in ("ja", "zh"):
                    grouped[lg].append(ln)
            if grouped.get("ja") and grouped.get("zh"):
                ja = " ".join(grouped["ja"]); zh = " ".join(grouped["zh"])
                if _valid_pair(ja, zh):
                    events.append({"start": st, "end": en, "style": style, "kind": kind,
                                   "lang": "ja", "text": ja})
                    events.append({"start": st, "end": en, "style": style, "kind": kind,
                                   "lang": "zh", "text": zh})
                    continue
        for ln in (raw_lines or [cleaned]):
            lg = _lang_of_piece(style, ln)
            if lg in ("ja", "zh"):
                events.append({"start": st, "end": en, "style": style, "kind": kind,
                               "lang": lg, "text": ln})
    return events, n_dialog


def _srt_time(s: str) -> float:
    s = s.strip().replace(".", ",")
    hms, ms = s.split(",")
    h, m, sec = hms.split(":")
    return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000.0


def parse_srt(raw_text: str) -> tuple[list[dict], int]:
    lines = raw_text.replace("\ufeff", "").splitlines()
    events = []
    n_blocks = 0
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1; continue
        # 可选序号行
        j = i
        if s.isdigit() and j + 1 < len(lines) and "-->" in lines[j + 1]:
            j += 1
        if j >= len(lines) or "-->" not in lines[j]:
            i += 1; continue
        try:
            left, right = lines[j].split("-->", 1)
            st = _srt_time(left.strip())
            en = _srt_time(right.strip().split()[0])
        except Exception:
            i = j + 1; continue
        k = j + 1
        text_lines = []
        while k < len(lines) and lines[k].strip():
            text_lines.append(TAG_RE.sub("", lines[k]).strip())
            k += 1
        n_blocks += 1
        if en > st and text_lines:
            # 块内双语：逐行分类；若无假名但有中文+英文，只取中文
            grouped = collections.defaultdict(list)
            for ln in text_lines:
                lg = _lang_of_piece("", ln)
                if lg in ("ja", "zh"):
                    grouped[lg].append(ln)
            if grouped.get("ja") and grouped.get("zh"):
                ja, zh = " ".join(grouped["ja"]), " ".join(grouped["zh"])
                if _valid_pair(ja, zh):
                    events.append({"start": st, "end": en, "style": "", "kind": "dialogue",
                                   "lang": "ja", "text": ja})
                    events.append({"start": st, "end": en, "style": "", "kind": "dialogue",
                                   "lang": "zh", "text": zh})
            else:
                for ln in text_lines:
                    lg = _lang_of_piece("", ln)
                    if lg in ("ja", "zh"):
                        events.append({"start": st, "end": en, "style": "", "kind": "dialogue",
                                       "lang": lg, "text": ln})
        i = k
    return events, n_blocks


def parse_file(path: str) -> dict:
    raw = open(path, "rb").read()
    txt = decode_bytes(raw)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".ass":
        events, n_raw = parse_ass(txt)
    else:
        events, n_raw = parse_srt(txt)
    # 全文件按 kind 分组配对；同文件内如果大部分 events 是 lyric，文件级 kind 由事件决定
    kinds = collections.Counter(e["kind"] for e in events)
    kind_default = "lyric" if kinds and kinds["lyric"] > kinds["dialogue"] else "dialogue"
    # 分 lyric / dialogue 配对，避免对白与歌词跨组误配
    pairs = []
    for kd in ("dialogue", "lyric"):
        evs = [e for e in events if e["kind"] == kd]
        if not evs:
            continue
        for p in _pair_events(evs, kd):
            p["kind"] = kd
            # 去重同文件完全相同的句对（同一句可能多行重复）
            pairs.append(p)
    # 同文件去重
    seen = set(); uniq = []
    for p in pairs:
        key = (_norm_key(p["ja"]), _norm_key(p["zh"]))
        if key in seen:
            continue
        seen.add(key); uniq.append(p)
    return {"events": events, "pairs": uniq, "n_raw": n_raw,
            "n_ja": sum(1 for e in events if e["lang"] == "ja"),
            "n_zh": sum(1 for e in events if e["lang"] == "zh")}


def init_db(conn: sqlite3.Connection):
    conn.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=NORMAL;
    CREATE TABLE IF NOT EXISTS files (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      path TEXT UNIQUE, size INTEGER, mtime INTEGER, ext TEXT,
      domain TEXT, group_class TEXT, group_raw TEXT, series_key TEXT,
      status TEXT, n_raw INTEGER DEFAULT 0, n_ja INTEGER DEFAULT 0, n_zh INTEGER DEFAULT 0,
      n_pairs INTEGER DEFAULT 0, error TEXT, scanned_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS pairs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      file_id INTEGER, series_key TEXT, domain TEXT, group_class TEXT, kind TEXT,
      match_type TEXT, seq INTEGER, t_start REAL, t_end REAL,
      ja TEXT, zh TEXT, zh_s TEXT, script_zh TEXT,
      ja_len INTEGER, zh_len INTEGER
    );
    CREATE INDEX IF NOT EXISTS idx_pairs_series ON pairs(series_key);
    CREATE INDEX IF NOT EXISTS idx_pairs_group ON pairs(group_class, domain);
    CREATE INDEX IF NOT EXISTS idx_pairs_ja ON pairs(ja);
    CREATE INDEX IF NOT EXISTS idx_pairs_zh_s ON pairs(zh_s);
    """)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT_DEFAULT)
    ap.add_argument("--list", default=str(BASE / "data" / "corpus" / "library_subtitles.tsv"))
    ap.add_argument("--db", default=str(BASE / "data" / "corpus" / "subtitle_corpus.sqlite"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--min-size", type=int, default=16)
    ap.add_argument("--max-size", type=int, default=20_000_000)
    a = ap.parse_args(argv)
    root = Path(a.root)
    rows = []
    for ln in open(a.list, encoding="utf-8", errors="ignore"):
        parts = ln.rstrip("\n").split("\t")
        if len(parts) < 4:
            continue
        p, size, mtime, ext = parts[0], int(parts[1]), int(parts[2]), parts[3]
        if size < a.min_size or size > a.max_size:
            continue
        if not os.path.exists(p):
            continue
        rows.append((p, size, mtime, ext))
    if a.limit:
        rows = rows[:a.limit]
    Path(a.db).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(a.db)
    init_db(conn)
    done = {r[0] for r in conn.execute("SELECT path FROM files WHERE status IN ('ok','empty')")}
    rows = [r for r in rows if r[0] not in done]
    print(f"待解析 {len(rows)} 个字幕文件（已解析 {len(done)}） → {a.db}", flush=True)
    t0 = time.time()
    n_ok = n_pairs = 0
    batch = 0
    for idx, (path, size, mtime, ext) in enumerate(rows, 1):
        rel = os.path.relpath(path, root)
        domain = classify_domain(rel)
        gclass, graw = classify_group(path)
        series_key = series_key_of(path, str(root))
        try:
            res = parse_file(path)
            pairs = res["pairs"]
            status = "ok" if pairs else "empty"
            err = ""
        except Exception as e:
            res = {"pairs": [], "n_raw": 0, "n_ja": 0, "n_zh": 0}
            pairs = []
            status = "error"; err = str(e)[:300]
        cur = conn.cursor()
        cur.execute(
            "INSERT OR REPLACE INTO files(path,size,mtime,ext,domain,group_class,group_raw,series_key,status,"
            "n_raw,n_ja,n_zh,n_pairs,error,scanned_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (path, size, mtime, ext, domain, gclass, graw, series_key, status,
             res.get("n_raw", 0), res.get("n_ja", 0), res.get("n_zh", 0), len(pairs), err, int(time.time())))
        fid = cur.lastrowid
        if pairs:
            vals = []
            for seq, p in enumerate(pairs, 1):
                zh = p["zh"].strip()
                zh_s = _t2s(zh)
                script_zh = "t" if zh_s != zh else "s"
                vals.append((fid, series_key, domain, gclass, p.get("kind", "dialogue"),
                             p.get("match", "exact"), seq, p["start"], p["end"],
                             p["ja"].strip(), zh, zh_s, script_zh, len(p["ja"]), len(zh)))
            conn.executemany(
                "INSERT INTO pairs(file_id,series_key,domain,group_class,kind,match_type,seq,t_start,t_end,"
                "ja,zh,zh_s,script_zh,ja_len,zh_len) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals)
            n_pairs += len(vals)
        n_ok += 1
        batch += 1
        if batch >= 100:
            conn.commit(); batch = 0
            el = time.time() - t0
            print(f"[{el:.0f}s] {idx}/{len(rows)} 文件={n_ok} 句对={n_pairs} 速度={idx/max(1,el):.1f} 文件/s", flush=True)
    conn.commit()
    print(f"完成：文件 {n_ok}，句对 {n_pairs}，耗时 {time.time()-t0:.1f}s → {a.db}", flush=True)
    conn.close()


if __name__ == "__main__":
    main()