"""特定分区域「重复娇喘」保守过滤（表番域完全不动）。

用户口径（2026-12-20 修正）：
- 正常说话口吻一律保留：`うん。` / `ああ。` / `うんうん。` / `あ、やば、また行く！` / `啊，原来是你` 等；
- 表番(normal)域不执行任何拟声删除/句首削减；
- 仅特定分区(hentai)域处理“连续重复的纯娇喘/呻吟”，例如：
  `ああああ…`、`んんんっ`、`はぁはぁはぁ`、`あ、あ、あ、あ`、`ああっ、ああっ、`
  这类达到 3 次以上重复的纯拟声；`うん。`、`ああ。`、`うんうん。` 等不算；
- 借鉴 faster_whisper_transwithai 的 segment_merge 思路：特定分区相邻且文本互相包含/相同的重复段合并，
  只做“去重复字幕”，不做“正常台词一刀切删除”。
"""
from __future__ import annotations

import os
import re
import unicodedata

# 仅特定分区重复娇喘判定字符：あ/う/ん/は/ふ/ひ/え/お/む 各大小写 + 小假名/促音/长音
# 刻意不含 い/イ（いく/イク）、く/ク、ら/ラ、よ/ヨ（よし/よっ）等，避免误删普通台词。
_FILLER_CHARS = set(
    "あぁアァうぅウゥんンムフふはハヒひヘヘホホむムえぇエェおぉオォ"
    "っッーｰ〜～…・、，,。．.！!？?「」『』（）() \t　"
)
_SMALL_KANA = str.maketrans({
    "ぁ": "あ", "ぃ": "い", "ぅ": "う", "ぇ": "え", "ぉ": "お",
    "ゃ": "や", "ゅ": "ゆ", "ょ": "よ", "ゎ": "わ",
    "ァ": "あ", "ィ": "い", "ゥ": "う", "ェ": "え", "ォ": "お",
    "ャ": "や", "ュ": "ゆ", "ョ": "よ", "ヮ": "わ",
})
# 片假名 -> 平假名（仅用于判定，不改写原文本）
_KATA_TO_HIRA = str.maketrans(
    "アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワヲンガギグゲゴザジズゼゾダヂヅデドバビブベボパピプペポ",
    "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをんがぎぐげござじずぜぞだぢづでどばびぶべぼぱぴぷぺぽ",
)
_DROP_FOR_JUDGE = set("っッーｰ〜～…・、，,。．.！!？?「」『』（）() \t　")
_REPEAT_RUN3 = re.compile(r"(.)\1{2,}")
_REPEAT_UNIT3 = re.compile(r"(.{1,2})\1{2,}")
_CLAUSE_SPLIT = re.compile(r"([、，,\s　]+)")
# 行首/行尾连续娇喘（无标点粘连，如「あっあっあっ何おっぱい...あっあっ」）
_MOAN_CHARS = "あぁアァうぅウゥんンムフふはハヒひヘヘホホむムえぇエェおぉオォっッーｰ〜～"
_LEAD_MOAN_RUN = re.compile(rf"^[{_MOAN_CHARS}]{{2,}}")
_TAIL_MOAN_RUN = re.compile(rf"[{_MOAN_CHARS}]{{2,}}$")


def _is_repeated_moan_run(run: str) -> bool:
    norm = _judge_norm(run)
    if not norm:
        return False
    # 3 次以上重复必删；「あっあっ」这种 2 次重复（raw≥3/norm≥2）贴句尾也删。
    # 单独的「ああ、そう」「あっ、やば」raw=2 不在此列，保留正常口吻。
    return _has_repeat3(norm) or (len(run) >= 3 and len(norm) >= 2)


def _strip_repeated_moan_edges(text: str) -> str:
    """去掉句首/句尾达到 3 次以上重复的连续娇喘，保留中间正常台词。
    单个「あっ」「ああ」「うん」不算（仍交给后续正常口吻保留规则）。"""
    s = str(text or "").strip()
    while True:
        m = _LEAD_MOAN_RUN.match(s)
        if not m or not _is_repeated_moan_run(m.group(0)):
            break
        s = s[m.end():].lstrip("、，, 　\t")
    while True:
        m = _TAIL_MOAN_RUN.search(s)
        if not m or not _is_repeated_moan_run(m.group(0)):
            break
        s = s[:m.start()].rstrip("、，,！!？? 　\t")
    return s


def active_domain() -> str:
    """读取当前域；未设置时按 normal（表番）处理，绝不误删正常台词。"""
    try:
        import style_memory as _SM
        d = (_SM.active_domain() or "").strip().lower()
    except Exception:
        d = os.environ.get("SUBAUTO_DOMAIN", "").strip().lower()
    return "hentai" if d in ("hentai", "特定分区", "成人") else "normal"


def _strip_punct(s: str) -> str:
    return (s or "").strip("。、，,.!?！？…・ー〜～「」『』\"'♪♫♬（）() \t　")


def _judge_norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).translate(_SMALL_KANA).translate(_KATA_TO_HIRA)
    return "".join(ch for ch in s if ch not in _DROP_FOR_JUDGE)


def _all_filler(s: str) -> bool:
    raw = str(s or "").strip()
    if not raw:
        return False
    return all(ch in _FILLER_CHARS for ch in raw)


def _has_repeat3(norm: str) -> bool:
    if len(norm) < 3:
        return False
    if _REPEAT_RUN3.search(norm):
        return True
    # はあはあはあ / あんあんあん 这类 1~2 字单元重复 >=3 次
    if len(norm) >= 4 and _REPEAT_UNIT3.search(norm):
        return True
    return False


def is_repeated_moan(text: str) -> bool:
    """整句是否「连续重复的纯娇喘/呻吟」。"""
    raw = str(text or "").strip()
    if not raw or not _all_filler(raw):
        return False
    norm = _judge_norm(raw)
    return bool(norm) and _has_repeat3(norm)


def is_pure_filler(text: str) -> bool:
    """兼容旧接口：现在只把达到重复门限的纯拟声视为可删。"""
    return is_repeated_moan(text)


def clean_text(text: str, domain: str | None = None) -> tuple[str, bool]:
    """返回 (清理后文本, 是否整句删除)。

    - normal（表番）：原样返回，不删也不削句首；
    - hentai（特定分区）：仅当句首有「连续重复的纯娇喘分句」时去掉这些分句；
      单个 `あ、` / `ああ、` / `うん、` 作为正常口吻保留。
    """
    s = str(text or "").strip()
    if not s:
        return s, False
    if (domain or active_domain()) != "hentai":
        return s, False
    if is_repeated_moan(s):
        return "", True

    # 先剥掉无标点粘连在句首/句尾的连续重复娇喘（如「あっあっあっ何...ウケるあっあっ」）
    edge_trimmed = _strip_repeated_moan_edges(s)
    if edge_trimmed != s:
        s = edge_trimmed
        if not s or is_repeated_moan(s):
            return "", True

    # 拆分保留分隔符：奇数位是分隔符
    parts = _CLAUSE_SPLIT.split(s)
    i = 0
    while i < len(parts):
        # 收集连续纯拟声分句（遇到非拟声分句停止）
        j = i
        filler_parts = []
        while j < len(parts):
            clause = parts[j].strip()
            if clause and _all_filler(clause):
                filler_parts.append(clause)
                j += 2
            else:
                break
        if not filler_parts:
            break
        joined_norm = _judge_norm("".join(filler_parts))
        drop = _has_repeat3(joined_norm) or (len(filler_parts) >= 3 and len(joined_norm) >= 3)
        if not drop:
            break
        i = j
    if i == 0:
        return s, False
    rest = "".join(parts[i:]).lstrip("、，, 　\t")
    if not rest:
        return "", True
    if is_repeated_moan(rest):
        return "", True
    return rest, False


def _norm_text(text: str) -> str:
    return re.sub(r"[\s　]+", "", str(text or "").strip())


def merge_adjacent_repeats(segs, max_gap: float = 2.0, max_duration: float = 20.0):
    """借鉴 faster_whisper_transwithai segment_merge：合并特定分区相邻重复/包含字幕段。"""
    out = []
    for s in sorted(segs or [], key=lambda x: float(x.get("start", 0.0))):
        if not out:
            out.append(s)
            continue
        last = out[-1]
        try:
            gap = float(s.get("start", 0.0)) - float(last.get("end", 0.0))
            dur = float(s.get("end", 0.0)) - float(last.get("start", 0.0))
        except Exception:
            out.append(s)
            continue
        if gap > max_gap or dur > max_duration:
            out.append(s)
            continue
        a, b = _norm_text(last.get("text")), _norm_text(s.get("text"))
        if not a or not b:
            out.append(s)
            continue
        if a == b or a.startswith(b) or b.startswith(a) or a.endswith(b) or b.endswith(a):
            # 保留更长文本；时间取并集
            keep_text = last.get("text") if len(a) >= len(b) else s.get("text")
            last["text"] = keep_text
            last["start"] = min(float(last.get("start", 0.0)), float(s.get("start", 0.0)))
            last["end"] = max(float(last.get("end", 0.0)), float(s.get("end", 0.0)))
            continue
        out.append(s)
    return out


def clean_segs(segs, log=None, domain: str | None = None):
    """特定分区域保守清理；表番域直接原样返回。"""
    dom = domain or active_domain()
    items = list(segs or [])
    if dom != "hentai":
        if log:
            log("      拟声过滤：表番域跳过（正常口吻/短应答全部保留）")
        return items

    out = []
    dropped = trimmed = 0
    for s in items:
        raw = str(s.get("text") or "")
        new, dead = clean_text(raw, domain="hentai")
        if dead:
            dropped += 1
            continue
        if new != raw:
            s["text"] = new
            trimmed += 1
        out.append(s)
    before_merge = len(out)
    out = merge_adjacent_repeats(out)
    merged = before_merge - len(out)
    if log and (dropped or trimmed or merged):
        log("      特定分区重复娇喘过滤：删除整句 %d 段，去句首重复娇喘 %d 段，合并重复段 %d 段" % (dropped, trimmed, merged))
    return out