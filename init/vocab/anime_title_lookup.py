# -*- coding: utf-8 -*-
"""片名/文件名 -> 番剧条目的反查。

用法：
  python init/vocab/anime_title_lookup.py "视频文件名.mkv"
  python init/vocab/anime_title_lookup.py --json "视频文件名.mkv"

匹配原则：
  - 别名做 NFKC、去符号、简繁统一后，按“最长命中”优先；
  - 同长度再用年份/集数做弱排序；
  - 不保证绝对唯一：季、剧场版、OVA 可能共享别名，返回候选供上层用目录/年份消歧。
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TITLES = ROOT / "vocab" / "titles"
SERIES_PATH = TITLES / "anime_series.json"
INDEX_PATH = TITLES / "alias_index.json"
EXTRA_ENTRIES_PATH = TITLES / "extra_title_entries.json"
EXTRA_INDEX_PATH = TITLES / "extra_alias_index.json"

try:
    import opencc
    _T2S = opencc.OpenCC("t2s")
except Exception:
    _T2S = None


# 通用词别名（尤其英文 MOVIE/OVA/PV 等）容易在文件名里误命中：
# 例如「... PLAY MOVIE - [720P].mp4」会被别名 movie 误配成另一部 2019 年的剧场版。
_GENERIC_ALIASES = {
    "movie", "movies", "ova", "oad", "tv", "the", "part", "special",
    "special", "pv", "cm", "op", "ed", "season", "vol", "anime", "play",
    "video", "bd", "dvd", "rip", "webrip", "bdrip", "1080p", "720p", "4k",
    "full", "episode", "ep", "trailer", "teaser", "music", "live",
}


def norm(s):
    s = unicodedata.normalize("NFKC", str(s)).lower()
    s = re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)
    if _T2S:
        s = _T2S.convert(s)
    return s


_BRACKET_RE = re.compile(r"\[([^\[\]]*)\]|【([^【】]*)】|\(([^()]*)\)|（([^（）]*)）|\{([^{}]*)\}|｛([^｛｝]*｝?)")
_DECOR_RE = re.compile(r"[●■★☆◆◇▲△▼▽※•·♡♥🖤❤♠♣♦✦✧✪✿❀]+")
_EP_CUT_RE = re.compile(
    r"(?:"
    r"第\s*[0-9０-９一二三四五六七八九十百]+\s*(?:[话話集章回卷編编])"
    r"|(?:^|[\s._\-\[\(【])(?:ep?|episode|vol|volume)\.?\s*\d{1,3}"
    r"|(?i:\bs\d{1,2}\s*e\d{1,3}\b)"
    r"|(?i:x\s*\d{1,3}(?=\s|$|[._\-\]\)）]))"
    r"|(?:^|[\s._\-])\d{1,3}\s*(?:[集话話章回])(?=\s|$|[._\-\]\)）])"
    r"|\d{1,3}\s*(?:[集话話章回])"
    r"|(?i:\b(?:2160|1080|720|480)[pi]\b)"
    r"|(?i:\b(?:web[- .]?rip|web[- .]?dl|bd[- .]?rip|bluray|blu-ray|hdtv|dvdrip)\b)"
    r")"
)
_EP_LEAD_RE = re.compile(
    r"^\s*(?:第\s*\d+\s*[话話集章回]|\[\s*\d{1,3}\s*\]|(?:ep?|episode)\.?\s*\d{1,3})\s*[\s._\-:：]*",
    re.I,
)
_META_RE = re.compile(
    r"(?i)^(?:"
    r"web.?rip|web.?dl|bd.?rip|blu.?ray|hdtv|dvdrip|tvrip|remux|"
    r"2160p|1080p|720p|480p|4k|8k|fhd|uhd|hd|sd|hevc|avc|x264|x265|h\.?264|h\.?265|"
    r"10bit|8bit|hi10p|flac|aac|ac3|dts|2ch|5\.1|mp3|opus|vfr|cvfr|"
    r"chs|cht|gb|big5|gbk|sc|tc|jp|jpn|eng|en|zh|简|繁|简中|繁中|简体|繁体|简体中文|繁体中文|"
    r"中字|中文|日字|中日|日中|双语|多语|内封|内嵌|外挂|无字幕|生肉|熟肉|字幕|字幕组|字幕組|"
    r"全集|合集|完结|完結|无修|無修|高清|附|特典|pv|cm|sp|ova|oad|ncop|nced|menu|"
    r"mp4|mkv|avi|wmv|mov|flv|m4v|webm|rmvb|ass|ssa|srt|vtt|lrc|"
    r"\d{4}[-./年]?\d{0,2}[-./月]?\d{0,2}日?"
    r")$"
)
_TAIL_META_RE = re.compile(
    r"(?i)(?:[\s._\-]*(?:全集|合集|完结|完結|无修|無修|高清|中字|双语|简体|繁体|简中|繁中|"
    r"bd|bdrip|webrip|全\d+[集话話]))+\s*$"
)
_SEASON_TAIL_RE = re.compile(
    r"(?i)(?:[\s._\-]*(?:season\s*\d+|s\d{1,2}|第[一二三四五六七八九十\d]+(?:季|期|部)))+\s*$"
)


def _is_meta(tok: str) -> bool:
    t = tok.strip().strip("[]()【】（）.!！?？_ -")
    if not t:
        return True
    if _META_RE.match(t):
        return True
    # 纯数字/日期/集数/分辨率/时长（只用于切片，不能据此丢掉整个原始文件名）
    if re.fullmatch(r"(?:x\s*)?\d{1,4}|[\d\s._\-:：]+", t, re.I):
        return True
    return False


def _add_cand(out, text, priority):
    t = re.sub(r"\s+", " ", str(text or "")).strip(" \t\r\n._-~～|｜")
    if t and len(norm(t)) >= 1:
        out.append((t, priority))


def _strip_tail_meta(s: str) -> str:
    """从末尾反复剥掉画质/字幕/集数/合集等元数据词，保留标题本体。"""
    cur = str(s or "").strip(" \t\r\n._-~～|｜")
    for _ in range(8):
        before = cur
        cur = _TAIL_META_RE.sub("", cur).strip(" \t\r\n._-~～|｜")
        # 仅剥用空格/连接符分开的尾部元数据 token；纯数字、x1 交给后面的集数规则处理，
# 不能误删本身以数字结尾的标题（如「乳霜柠檬 第五集 亚美 2」的 2）。
        toks = [t for t in re.split(r"[\s._|｜~～]+|(?<!\d)-|-(?!\d)", cur) if t]
        while len(toks) > 1 and _is_meta(toks[-1]) and not re.fullmatch(
                r"(?:x\s*)?\d{1,8}[!！?？]*|[\(（](?:19|20)\d{2}[\)）]|\d{4}\s*[-–~～]\s*\d{4}|(?i:ova|oad|sp|special|pv|番外|特别篇|特別篇|特典|剧场版|劇場版|tv|cm|movie)",
                toks[-1], re.I):
            # 不拆括号内部：如 Fantastic Four (Season 2) 的末尾 token "2)" 属于前面括号
            if any(toks[-1].count(c) != toks[-1].count(o) for o, c in (("(", ")"), ("（", "）"), ("[", "]"), ("【", "】"))):
                break
            toks.pop()
        cur = " ".join(toks).strip(" \t\r\n._-~～|｜")
        # 只剥后缀连接符分隔的 x01 / 01集；不剥「第01话/第2章」——那可能是标题本身的一部分
        # （如「暗杀教室 第0话」「人造人009 CALL OF JUSTICE 第2章」），集数截断由外层单独生成候选。
        cur = re.sub(r"(?i)(?:[\s._]+|(?<!\d)[\-])(?:ep?\.?\s*\d{1,3}|\d{1,3}\s*[集话話章回])\s*$", "", cur).strip(" \t\r\n._-~～|｜")
        if cur == before:
            break
    return cur


_MEDIA_EXT_RE = re.compile(r"(?i)\.(?:mp4|mkv|avi|wmv|mov|flv|m4v|ts|webm|rmvb|mpg|mpeg|m2ts|ass|ssa|srt|vtt|lrc)$")


_PAIR_MAP = {"[": "]", "(": ")", "【": "】", "（": "）", "{": "}", "｛": "｝"}


def _top_brackets(s: str):
    """返回所有顶层括号片段 (start, end, inner)，支持标题括号内再嵌套 [前篇]/[新篇]。"""
    spans = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        close = _PAIR_MAP.get(ch)
        if not close:
            i += 1
            continue
        depth = 0
        j = i
        while j < n:
            if s[j] == ch:
                depth += 1
            elif s[j] == close:
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if j < n:
            spans.append((i, j + 1, s[i + 1:j]))
            i = j + 1
        else:
            i += 1
    return spans


def _remove_spans(s: str, spans, keep=lambda inner: False) -> str:
    out = []
    last = 0
    for a, b, inner in spans:
        out.append(s[last:a])
        if keep(inner):
            out.append(s[a:b])
        else:
            out.append(" ")
        last = b
    out.append(s[last:])
    return "".join(out)


def _is_meta_bracket(inner: str) -> bool:
    t = str(inner or "").strip()
    if not t:
        return True
    # 年份括号可能是番名本身的一部分（蝙蝠侠 (1992)、粉红豹（1993）），保留
    if re.fullmatch(r"(?:19|20)\d{2}(?:年)?", t):
        return False
    if re.search(r"(?i)(?:字幕组|字幕組|汉化组|漢化組|压制|壓制|字幕社|发布组|發布組|字幕屋|简介|簡介)", t):
        return True
    if re.fullmatch(r"(?i)(?:第\s*\d+\s*[话話集章回]|x\s*\d{1,3}|v\d|part\s*\d+)", t):
        return True
    if _META_RE.match(t):
        return True
    return False


_HARD_META_BRACKET_RE = re.compile(
    r"(?i)(?:web[- .]?rip|web[- .]?dl|bd[- .]?rip|blu[- .]?ray|hdtv|dvdrip|remux|"
    r"2160p|1080p|720p|480p|hevc|avc|x264|x265|10bit|8bit|flac|aac|ac3|dts|mp3|"
    r"gb|big5|chs|cht|字幕组|字幕組|汉化组|漢化組|压制|发布组|"
    r"第\s*\d+\s*[话話集章回]|x\s*\d{1,3}|\bep?\s*\d{1,3}\b|^\d{2,3}$|全集|合集|完结)"
)


def _is_hard_meta_bracket(inner: str) -> bool:
    """明确是字幕组/画质/编码/集数的括号，可在原始候选里剥掉；
    (OAD)/(OVA)/(Part 2)/(2)/(1992)/[前篇] 及带标题内容的长括号保留。"""
    t = str(inner or "").strip()
    if not t:
        return True
    if len(t) > 12:
        return False
    return bool(_HARD_META_BRACKET_RE.search(t))


def _drop_ext(s: str) -> str:
    return _MEDIA_EXT_RE.sub("", str(s or "").strip())


def _add_trimmed(out, base: str, pri: int = 7):
    """对候选本体生成：去尾部元数据、去连写集数后缀、去季/部后缀、按集数/画质截断。"""
    base = str(base or "").strip(" \t\r\n-_~～|｜.·")
    if not base:
        return
    # 先只去掉末尾「 01集」，不做其他尾部清洗：部分番名本身以数字/括号/集数样式的词结尾
    # （Isuca ep 11、Hidamari Sketch x 365、第14.5章、Nyaruko (2)），避免被后续规则截断。
    base_ep = re.sub(r"(?i)[\s._]+\d{1,3}\s*[集话話章回]\s*$", "", base).strip(" \t\r\n-_~～|｜.·")
    if base_ep and base_ep != base:
        _add_cand(out, base_ep, pri)
    core = _strip_tail_meta(base)
    _add_cand(out, core, pri)
    # 文件名末尾追加的上映年份：(2024) / （1993）；去掉年份再试一次（标题本身含年份时原候选仍优先）
    core_noyear = re.sub(r"\s*[\(（](?:19|20)\d{2}[\)）]\s*$", "", core).strip(" \t\r\n-_~～|｜.·")
    if core_noyear and core_noyear != core:
        _add_cand(out, core_noyear, pri)
    # 标题后直接连写 x01 / 01集（无空格）：鲁邦三世 第三期x01、乳霜柠檬 第一集 亚美 1x01
    core_ep = re.sub(
        r"(?i)(?:x\s*\d{1,3}|ep?\.?\s*\d{1,3}|\d{1,3}\s*[集话話章回]|第\s*\d+\s*[集话話章回])\s*$",
        "", core).strip(" \t\r\n._-~～|｜")
    if core_ep and core_ep != core:
        _add_cand(out, core_ep, pri - 1)
    season_trimmed = _SEASON_TAIL_RE.sub("", core).strip(" \t\r\n._-~～|｜")
    if season_trimmed and season_trimmed != core:
        _add_cand(out, season_trimmed, pri - 1)
    # 在第一个集数/画质/压制标记处截断：标题 x01 / 标题 第01话 / 标题 01集 / 标题 [1080p]
    m = _EP_CUT_RE.search(core)
    if m and m.start() >= 1:
        head = core[:m.start()].strip(" \t\r\n-_~～|｜.·")
        _add_cand(out, head, pri - 1)
        _add_cand(out, _strip_tail_meta(head), pri - 1)


def _title_candidates(name: str):
    """把一个任意格式的文件/文件夹名拆成番名候选（高优先级优先）。
    规则：括号/装饰符/字幕组/画质/集数标记都先作为元数据剥离，再保留正文标题本体；
    标题自身带 [前篇]/[新篇]/(1992)/数字等括号时保留原样，确保原文能完整命中。"""
    raw = _drop_ext(name)
    out = []
    spans = _top_brackets(raw)
    # 0) 保留原始文件名（仅去装饰符）作为低优先级兜底：
    # 有些番名本身以数字/括号/季数/集数样式的词结尾（Top o Nerae 2!、Hidamari Sketch x 365、
    # School Rumble: Third Semester(OAD)、第14.5章、d_164239），预先清洗反而会把标题截断。
    raw_keep = _remove_spans(raw, spans, keep=lambda inner: not _is_hard_meta_bracket(inner))
    raw_c = re.sub(r"\s+", " ", _DECOR_RE.sub(" ", raw_keep)).strip(" \t-_~～|｜.·")
    if raw_c:
        _add_cand(out, raw_c, 6)
        raw_ep = re.sub(r"(?i)(?:[\s._]+|(?<!\d)[\-])\d{1,3}\s*[集话話章回]\s*$", "", raw_c).strip(" \t-_~～|｜.·")
        if raw_ep and raw_ep != raw_c:
            _add_cand(out, raw_ep, 6)
    # 1) 顶层括号内容也可能是番名（[犬夜叉][01][1080p]；支持嵌套 [剧场版 … [新篇] …]）
    for _a, _b, inner in spans:
        if inner and len(norm(inner)) >= 1 and not _is_meta_bracket(inner):
            _add_cand(out, inner, 2)
    # 2) 去掉所有括号/装饰符后的正文（主候选）
    cleaned = _remove_spans(raw, spans)
    cleaned = _DECOR_RE.sub(" ", cleaned)
    cleaned = re.sub(r"[_]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" \t-_~～|｜.·")
    cleaned2 = _EP_LEAD_RE.sub("", cleaned).strip(" \t-_~～|｜.·")
    _add_trimmed(out, cleaned2 or cleaned, 7)
    # 3) 保留非元数据括号（标题本身可能带 [前篇]/[新篇]/(1992)），去掉字体/字幕组/画质括号
    keep = _remove_spans(raw, spans, keep=lambda inner: not _is_meta_bracket(inner))
    keep = _DECOR_RE.sub(" ", keep)
    keep = re.sub(r"\s+", " ", keep).strip(" \t-_~～|｜.·")
    _add_trimmed(out, keep, 7)
    # 去掉开头集数标记后再保留括号（第1话_标题）
    keep_lead = _EP_LEAD_RE.sub("", keep).strip(" \t-_~～|｜.·")
    if keep_lead != keep:
        _add_trimmed(out, keep_lead, 7)
    # 嵌套外层括号去掉外壳再试一次（[剧场版 … [新篇] …]）
    for _a, _b, inner in spans:
        if inner and not _is_meta_bracket(inner) and ("[" in inner or "【" in inner):
            _add_cand(out, _strip_tail_meta(_DECOR_RE.sub(" ", inner)), 6)
    # 4) 按空格/连接符/符号切成独立标题块（去掉开头集数/画质块）
    for tok in re.split(r"[\s|｜/／\\\-_~～·•:：,，;；!！?？]+", cleaned2 or cleaned):
        tok = tok.strip(" \t._-~～|｜()[]【】")
        if len(norm(tok)) >= 2 and not _is_meta(tok):
            _add_cand(out, tok, 3)
    # 极少数番名本身就是常见编码器词（如 opus）：只有当整串里再没有其它有效标题块时才当作番名
    if not any(p != 6 and len(norm(t)) >= 3 and not _is_meta(t) for t, p in out):
        _ascii_tags = {"webrip", "webdl", "bdrip", "bluray", "hdtv", "dvdrip", "1080p",
                       "720p", "480p", "2160p", "hevc", "avc", "x264", "x265", "flac",
                       "aac", "ac3", "dts", "gb", "big5", "chs", "cht", "eng", "mp3",
                       "mp4", "mkv", "ass", "ssa", "srt", "vtt"}
        for _a, _b, inner in spans:
            t = (inner or "").strip()
            if not t:
                continue
            if t.lower() == "opus" or t.isdigit():
                _add_cand(out, t, 2)
            elif re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{1,12}", t) and t.lower() not in _ascii_tags:
                _add_cand(out, t, 2)
    # 去重（保留最高优先级）
    dedup = {}
    for t, p in out:
        k = norm(t)
        if k and (k not in dedup or p > dedup[k][1]):
            dedup[k] = (t, p)
    return sorted(dedup.values(), key=lambda x: (-x[1], -len(norm(x[0]))))


class TitleIndex:
    def __init__(self):
        self.series = json.loads(SERIES_PATH.read_text(encoding="utf-8"))
        self.by_id = {e["id"]: e for e in self.series}
        # 正式条目的 1~2 字 canonical 允许在长文件名里命中（如「某作品 上巻」）；
        # 任意短别名仍只允许整名相等，避免「背德」误配。
        self._short_canonical = {norm(e.get("canonical", "")) for e in self.series}
        self._short_canonical = {x for x in self._short_canonical if 1 <= len(x) <= 2}
        self.index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        # 合并 TXT 里 `/` 格式的中日英多译名参考（x开头 id），单独存放，不污染正式番剧表
        self.extra_count = 0
        if EXTRA_ENTRIES_PATH.exists() and EXTRA_INDEX_PATH.exists():
            try:
                extra_series = json.loads(EXTRA_ENTRIES_PATH.read_text(encoding="utf-8"))
                extra_index = json.loads(EXTRA_INDEX_PATH.read_text(encoding="utf-8"))
                for e in extra_series:
                    if e.get("id") and e["id"] not in self.by_id:
                        self.by_id[e["id"]] = e
                        self.extra_count += 1
                for a, ids in extra_index.items():
                    if not isinstance(ids, list):
                        continue
                    cur = self.index.setdefault(a, [])
                    for sid in ids:
                        if sid not in cur:
                            cur.append(sid)
            except Exception as ex:
                print(f"[TitleIndex] extra title index load failed: {ex}", file=sys.stderr)
        # 只补 canonical 漏项（如 R15），不额外引入 titles 里的短别名（如 Uba 会误配 SubAuto）
        for e in self.series:
            sid = e.get("id")
            text = e.get("canonical")
            if not sid or not text:
                continue
            a = norm(str(text))
            if not a or a in _GENERIC_ALIASES:
                continue
            cur = self.index.setdefault(a, [])
            if sid not in cur:
                cur.append(sid)
        # 合并全部官方别名（titles）：中日英别名都要能命中；3 字以内的非 canonical 短别名
        # 记为弱别名，只允许整名相等或独立词边界，避免「Uba」误配 SubAuto 这类误伤。
        self._weak_aliases = set()
        for e in self.series:
            sid = e.get("id")
            if not sid:
                continue
            canon = norm(str(e.get("canonical") or ""))
            for t in (e.get("titles") or []):
                text = t.get("text") if isinstance(t, dict) else t
                a = norm(str(text or ""))
                if not a or a in _GENERIC_ALIASES:
                    continue
                cur = self.index.setdefault(a, [])
                if sid not in cur:
                    cur.append(sid)
                if a != canon and len(a) <= 3:
                    self._weak_aliases.add(a)
        # 最长别名先查；短的只作为兜底
        self.aliases = sorted(self.index, key=len, reverse=True)
        self.max_alias_len = len(self.aliases[0]) if self.aliases else 0
        self._by_prefix2 = {}
        for a in self.aliases:
            if len(a) >= 2:
                self._by_prefix2.setdefault(a[:2], []).append(a)

    @staticmethod
    def _short_ok_n(n: str, a: str, allow_short_inside: bool) -> bool:
        """在去空白/标点后的串 n 里检查 1~2 字短别名边界。
        允许后接数字（火影01/火影x01 去标点后为 火影01/x01）、前接集章话回等集数标记；
        不允许嵌在连续汉字/假名/英文单词中间（超越时代 ≠ 超越）。"""
        if allow_short_inside:
            return True
        if len(a) < 2:
            return n == a
        start = 0
        while True:
            i = n.find(a, start)
            if i < 0:
                return False
            j = i + len(a)
            before = n[i - 1:i] if i > 0 else ""
            after = n[j:j + 1] if j < len(n) else ""
            left_ok = (not before) or (not before.isalpha())
            if not left_ok and before in "话集章回":
                prev = n[i - 2:i - 1] if i >= 2 else ""
                left_ok = (not prev) or prev.isdigit() or prev in "第xX×"
            right_ok = (not after) or (not after.isalpha())
            if left_ok and right_ok:
                return True
            start = i + 1

    @staticmethod
    def _sort_key(x):
        def _int(v):
            try:
                if v is None or v == "":
                    return 0
                return int(float(str(v).strip()))
            except Exception:
                return 0
        y = _int(x.get("year"))
        return (bool(x.get("extra")), bool(x.get("nsfw")), y <= 0, -_int(x.get("episodes")), y)

    @staticmethod
    def _short_alias_bounded(raw: str, alias: str) -> bool:
        """1~2 字短别名必须独立出现（两侧是空格/标点/边界），避免「超越时代」误配「超越」。"""
        if not alias:
            return False
        start = 0
        while True:
            i = raw.find(alias, start)
            if i < 0:
                return False
            before = raw[i - 1] if i > 0 else ""
            after = raw[i + len(alias)] if i + len(alias) < len(raw) else ""
            if (not before or not before.isalnum()) and (not after or not after.isalnum()):
                return True
            start = i + 1

    def lookup(self, filename, limit=5, allow_short_inside=False):
        raw_in = _drop_ext(filename)
        n = norm(raw_in)
        if not n or n in _GENERIC_ALIASES:
            return []
        if len(n) > 400:
            n = n[:400]
        best_len = 0
        ids = []
        matched = []
        # 直接在规范化文本上枚举子串（最长优先），不再遍历 10 万别名；
        # 查表 O(len(n)^2)，对长文件名也只需毫秒级。
        max_l = min(self.max_alias_len, len(n))
        for L in range(max_l, 0, -1):
            hit = False
            for i in range(0, len(n) - L + 1):
                a = n[i:i + L]
                if a in _GENERIC_ALIASES:
                    continue
                if a not in self.index:
                    continue
                # 数字边界：别名结尾/开头的数字不能是更长数字的一部分
                # （避免 超时空要塞0 命中 超时空要塞01集、明日之丈2 命中 明日之丈2024）
                if a[-1].isdigit():
                    j = i + L
                    if j < len(n) and n[j].isdigit():
                        continue
                # 别名末尾的 x 若紧接数字，多半把「x01」的集数标记吃进标题了（无人岛物语Xx01 ≠ XX）
                if a[-1] == "x" and i + L < len(n) and n[i + L].isdigit():
                    continue
                if a[0].isdigit() and i > 0 and n[i - 1].isdigit():
                    continue
                # 1~2 字短别名：路径整体相等，或作为独立词出现才允许命中；
                # 长文件名里的连续子串（如「超越时代」里的「超越」）不能当作番名。
                if n != a and (L < 3 or a in getattr(self, "_weak_aliases", ())):
                    if L < 2:
                        continue
                    if not self._short_ok_n(n, a, allow_short_inside):
                        continue
                hit = True
                best_len = L
                for sid in self.index[a]:
                    if sid not in ids:
                        ids.append(sid)
                if a not in matched:
                    matched.append(a)
            if hit:
                break
        # 去重
        seen = set()
        cands = []
        for sid in ids:
            if sid in seen:
                continue
            seen.add(sid)
            e = self.by_id.get(sid)
            if not e:
                continue
            # 年份/集数只做弱排序；不要让没有年份的条目压过有年份的
            e = dict(e)
            e["_match_len"] = best_len
            e["_matched_alias"] = matched[0] if matched else ""
            cands.append(e)
        cands.sort(key=self._sort_key)
        if cands or len(n) < 4:
            return cands[:limit]
        # 用户只输入了长别名/长标题的前半段（如 Nidome no Yuusha）：
        # 允许「查询串是某个长别名/标题的前缀」，按别名由短到长排序减少误配。
        pref = []
        pbest = 0
        for a in self._by_prefix2.get(n[:2], ()):
            if a in _GENERIC_ALIASES or len(a) <= len(n) or not a.startswith(n):
                continue
            if len(a) > len(n) * 3 + 12:
                continue
            if pbest and len(a) > pbest:
                continue
            pbest = len(a)
            for sid in self.index[a]:
                e = self.by_id.get(sid)
                if not e:
                    continue
                e = dict(e)
                e["_match_len"] = len(n)
                e["_matched_alias"] = a
                pref.append(e)
        seen = set()
        out = []
        for e in pref:
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            out.append(e)
        out.sort(key=self._sort_key)
        return out[:limit]

    def lookup_title(self, name, limit=5):
        """统一文件名/文件夹名提取：清掉字幕组/画质/集数标记后匹配番名。
        支持 [] () 【】 ｜ ●■、x01/x1/第01话/01集/01章、WebRip/1080p 等任意组合。"""
        if not name:
            return []
        best = None
        best_key = None
        best_norm = ""
        seen_c = set()
        high_exact = []
        results = []
        for cand, priority in _title_candidates(str(name)):
            key_c = (cand, priority)
            if key_c in seen_c:
                continue
            seen_c.add(key_c)
            c = self.lookup(cand, limit=limit)
            if not c:
                continue
            # 分数优先级：整名相等 > 命中别名长度 > 候选来源（正文 > 括号/切片）。
            # 候选提取阶段已经把括号/集数/画质清干净；整名相等可避免
            # 「无人岛物语Xx01」被误配更长别名「无人岛物语XX」。
            exact = 1 if norm(cand) in self.index else 0
            if exact and priority >= 7:
                high_exact.append(c)
            results.append((norm(cand), c))
            # 只有正文级候选（正文/保留括号原文，priority>=6）的整名相等才享有最高权重；
            # 从正文里切出来的短词（如 "JoJo's"、括号 Tag）精确命中一个短别名，
            # 不能压过更长的完整标题/别名命中（如 "... STONE OCEAN (Part 2) x01"）。
            exact_main = 1 if (exact and priority >= 6) else 0
            score = (exact_main, int(c[0].get("_match_len") or 0), priority, exact)
            if best_key is None or score > best_key:
                best_key = score
                best = c
                best_norm = norm(cand)
        if best is not None:
            # 原始/保留括号候选可能命中比「截短精确候选」更完整的同一番名
            # （Top o Nerae 2!、Hidamari Sketch x 365、School Rumble...(OAD)）：
            # 仅当命中别名是在当前整名候选基础上向后延伸时才采纳，
            # 避免把 (2024) 的年份别名误当番名扩展。
            ext_c = None
            ext_len = len(best_norm)
            for cn, c in results:
                ma = str(c[0].get("_matched_alias") or "")
                if best_norm and ma.startswith(best_norm) and len(ma) > ext_len:
                    ext_c = c
                    ext_len = len(ma)
            if ext_c is not None:
                best = ext_c
        if best and len(high_exact) > 1:
            # 文件名里带年份/季数时可能同时精确命中「本体」和「2024特别篇」两个条目：
            # 最长/最具体的排前面，其余同优先级精确候选合并到后面备选，避免丢掉本体。
            # 最长/最具体的当前最佳必须排第一，其余精确候选合并到后面备选。
            merged = []
            seen_ids = set()
            first_lists = [best] + [lst for lst in high_exact if lst is not best]
            for lst in first_lists:
                for e in lst:
                    sid = e.get("id")
                    if sid in seen_ids:
                        continue
                    seen_ids.add(sid)
                    merged.append(e)
            if merged:
                best = merged[:max(limit, len(best))]
        return best or []

    def best(self, filename):
        c = self.lookup_title(filename, 1)
        return c[0] if c else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("filename", nargs="+")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    idx = TitleIndex()
    out = []
    for fn in args.filename:
        c = idx.lookup(fn)
        if args.json:
            out.append({"file": fn, "candidates": c})
        else:
            print(fn)
            if not c:
                print("  -> 未命中")
            for e in c:
                print(f"  -> {e['id']} {e['canonical']} | {e.get('year') or '?'} | {e.get('episodes') or '?'}集 | {e.get('_matched_alias')}")
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
