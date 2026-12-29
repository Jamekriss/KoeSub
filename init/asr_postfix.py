# -*- coding: utf-8 -*-
"""ASR 识别后处理：番剧术语 bad_ja + 短语修复记忆 + 非台词幻觉过滤。

独立模块，不改变旧流水线默认行为，由 full_moss.py 的
SUBAUTO_MOSS_ASR_FIX=1 开关或独立脚本调用。

规则目录：
  init/vocab/series/<canonical>/asr_fix.xlsx  两列：错句/词 -> 正确句/词（长优先）
  （terms.xlsx 只用于翻译层，不参与 ASR 日文纠错）
全局兜底：
  init/vocab/asr_fix_all.xlsx
（旧 .tsv 仍兼容读取，但界面与模板只生成 .xlsx）
"""
from __future__ import annotations

import os
import re
import sys
import json

HERE = os.path.dirname(os.path.abspath(__file__))
VOCAB = os.path.join(HERE, "vocab")
SERIES_DIR = os.path.join(VOCAB, "series")
GLOBAL_FIX = os.path.join(VOCAB, "asr_fix_all.xlsx")
GLOBAL_FIX_TSV = os.path.join(VOCAB, "asr_fix_all.tsv")
_HENTAI_FIX_NEW = os.path.join(VOCAB, "style", ".research", "hentai_asr_fix.tsv")
_HENTAI_FIX_OLD = os.path.join(VOCAB, "style", "hentai_asr_fix.tsv")
HENTAI_FIX = _HENTAI_FIX_NEW if os.path.isfile(_HENTAI_FIX_NEW) else _HENTAI_FIX_OLD

# 非台词/片尾署名/音乐标记等结构性幻觉
_JUNK_PATTERNS = [
    re.compile(r"^[【\[（(].{0,20}(音楽|音乐|BGM|字幕|提供|スポンサー).{0,20}[】\]）)]$", re.I),
    re.compile(r"(日本語字幕|字幕\s*(by|BY|制作|翻译))", re.I),
    re.compile(r"\b(by|By)\s*@?[A-Za-z0-9_.\-]+"),
    re.compile(r"^(サブタイトル|ご視聴ありがとう|チャンネル登録|高評価)"),
]


def _safe_name(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "_", s).strip()
    return s[:80] or "unknown"


def _series_names(src: str, explicit: str | None = None) -> list[str]:
    """尽量复用 series_terms 的番剧识别，返回候选目录名（不写全局状态）。"""
    names: list[str] = []
    try:
        if VOCAB not in sys.path:
            sys.path.insert(0, VOCAB)
        import series_terms
        if not explicit:
            hint = src + ".series.txt"
            if os.path.isfile(hint):
                try:
                    explicit = open(hint, encoding="utf-8-sig").read().strip().splitlines()[0].strip() or None
                except Exception:
                    explicit = None
        entry, _cands, _how = series_terms._find_entry(src, explicit)
        if entry:
            for k in ("canonical", "id"):
                v = entry.get(k)
                if v and _safe_name(str(v)) not in names:
                    names.append(_safe_name(str(v)))
    except Exception:
        pass
    if explicit:
        if _safe_name(str(explicit)) not in names:
            names.insert(0, _safe_name(str(explicit)))
    return names


def _table_rows(path: str) -> list[list[str]]:
    """读取 xlsx / tsv 表格行（xlsx 自动跳表头）。"""
    if not path or not os.path.exists(path):
        return []
    if str(path).lower().endswith(".xlsx"):
        try:
            if VOCAB not in sys.path:
                sys.path.insert(0, VOCAB)
            from xlsx_io import read_table
            return [[("" if v is None else str(v)).strip() for v in r] for r in read_table(path)]
        except Exception:
            return []
    out = []
    for line in open(path, encoding="utf-8-sig"):
        line = line.rstrip("\r\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        out.append([x.strip() for x in line.split("\t")])
    return out


def _pick_existing(folder: str, stem: str) -> str:
    x = os.path.join(folder, stem + ".xlsx")
    if os.path.isfile(x):
        return x
    t = os.path.join(folder, stem + ".tsv")
    return t if os.path.isfile(t) else ""


def _read_pairs(path: str) -> list[tuple[str, str]]:
    out = []
    for parts in _table_rows(path):
        if len(parts) < 2:
            continue
        if parts[0].strip().lower() in ("ja", "wrong") or parts[0].strip() in ("错听/错字", "错听", "错字"):
            continue
        a, b = parts[0].strip(), parts[1].strip()
        if a and b and (a != b):
            out.append((a, b))
    return out


def load_rules(src: str, explicit: str | None = None) -> list[tuple[str, str]]:
    """合并全局 + 当前番剧规则；按错串长度倒序。"""
    rules: list[tuple[str, str]] = []
    rules += _read_pairs(GLOBAL_FIX if os.path.isfile(GLOBAL_FIX) else GLOBAL_FIX_TSV)
    # 特定分区成人词错听修复（仅 hentai 域加载；表番不受影响，防止串词）
    try:
        import style_memory as _SM
        if _SM.active_domain() == "hentai":
            rules += _read_pairs(HENTAI_FIX)
    except Exception:
        pass
    sdirs = [os.path.join(SERIES_DIR, nm) for nm in _series_names(src, explicit)]
    # 未识别番名的兜底词库（series/_未识别/<文件夹>__<hash>/asr_fix.tsv）同样生效
    try:
        import series_terms as _ST
        _ud = str(_ST.unknown_series_dir(src))
        if os.path.isdir(_ud) and _ud not in sdirs:
            sdirs.append(_ud)
    except Exception:
        pass
    for sd in sdirs:
        # ASR 日文纠错只读 asr_fix.xlsx；terms.xlsx 只在翻译层生效，不碰日文原文
        rules += _read_pairs(_pick_existing(sd, "asr_fix"))
    # 去重（后者覆盖前者）
    d = {}
    for a, b in rules:
        d[a] = b
    return sorted(d.items(), key=lambda kv: (-len(kv[0]), kv[0]))


def derive_episode_rules(texts: list[str]) -> list[tuple[str, str]]:
    """同一集内自动对齐罕见片假名「ギルド」名：若某纯片假名 Xギルド只出现 1 次，
    而同一集里汉字 Yギルド 反复出现 >=3 次，则判为近音误听，Xギルド→Yギルド，
    并把同集残留的孤词 X→Y（如「ジューシーか」→「治癒士か」）。
    表番/特定分区通用；只在同集有强证据（>=3 次）时生效，不改正常术语。"""
    from collections import Counter
    cnt: Counter = Counter()
    for t in texts or []:
        for m in re.finditer(r"([\u4e00-\u9fff\u30a0-\u30ffー]{2,10})ギルド", str(t or "")):
            cnt[m.group(1)] += 1
    kanji = [(c, s) for s, c in cnt.items() if re.search(r"[\u4e00-\u9fff]", s)]
    if not kanji:
        return []
    freq, dom = max(kanji)
    if freq < 3:
        return []
    out: list[tuple[str, str]] = []
    for s, c in cnt.items():
        if s == dom or c > 1:
            continue
        if re.fullmatch(r"[\u30a0-\u30ffー]{2,}", s):
            out.append((s + "ギルド", dom + "ギルド"))
            out.append((s, dom))
    return out


_SPLIT_CLAUSE = ("けど", "けれど", "けれども", "から", "ので", "のに", "です", "ます")
_SPLIT_PARTICLES = ("が", "は", "を", "に", "て", "で", "し", "と", "も", "の", "ね", "よ", "か")


def _safe_split_point(txt: str, target: int = 27) -> int:
    """在自然语法边界选切点：优先标点/接续（けど・ので・から…），其次助词；绝不从词中间硬切。"""
    cands = []
    for m in re.finditer(r"[、，。！？!?…]", txt):
        pos = m.end()
        if 14 <= pos <= len(txt) - 4:
            cands.append((abs(pos - target), pos, 0))
    # 长标记优先，避免「です」里的「で」被当助词
    for w in _SPLIT_CLAUSE:
        for m in re.finditer(re.escape(w), txt):
            pos = m.end()
            if 14 <= pos <= len(txt) - 4:
                cands.append((abs(pos - target), pos, 0))
    for w in _SPLIT_PARTICLES:
        for m in re.finditer(re.escape(w), txt):
            pos = m.end()
            if 14 <= pos <= len(txt) - 4:
                # の 后接体言、を 后接谓语常不自然：加重惩罚
                pen = 14 + (8 if w == "の" else 0)
                cands.append((abs(pos - target) + pen, pos, pen))
    if not cands:
        return -1
    cands.sort(key=lambda x: (x[0], -x[1]))
    return cands[0][1]


def merge_broken_continuations(segs: list[dict]) -> tuple[list[dict], int]:
    """通读式回炉：上一句没说完（非句末标点），下一句以助词/接续/残片开头且停顿极小，
    合并为一句，防止「…の俺」「が本当に…」「ギル」「ドここから…」这种被 chunk/字数切断。"""
    if not segs:
        return segs, 0
    cont_head = ("が", "を", "に", "は", "で", "と", "も", "へ", "や", "の", "て", "ちゃ", "っ", "ゃ", "ゅ", "ょ", "ー")
    out = [dict(segs[0])]
    n = 0
    for s in segs[1:]:
        s = dict(s)
        p = out[-1]
        pt = str(p.get("text") or "").strip()
        st = str(s.get("text") or "").strip()
        p_end = p.get("end", p.get("end_s", 0)) or 0
        s_start = s.get("start", s.get("start_s", 0)) or 0
        gap = float(s_start) - float(p_end)
        ends_final = bool(re.search(r"[。！？!?…」』）)]$", pt))
        cont = bool(st) and (st.startswith(cont_head) or (re.match(r"^[\u30a0-\u30ff]", st) and re.search(r"[\u30a0-\u30ff]$", pt)))
        # 只合并 Cohere 字数上限造成的断词残句：前句接近 30 字且无句末标点，停顿 <=0.12s
        long_cut = len(pt) >= 24 and not pt.endswith(("、", "，"))
        # 短残片：上一句 1~4 字且以汉字/片假名结尾，下一句以汉字开头（如「もう一」+「度だけ」）
        short_frag = (0 < len(pt) <= 4 and bool(re.search(r"[\u4e00-\u9fff\u30a0-\u30ffー]$", pt))
                      and bool(re.match(r"^[\u4e00-\u9fff]", st)))
        dur_ok = (float(s.get("end", s.get("end_s", 0)) or 0) - float(p.get("start", p.get("start_s", 0)) or 0)) <= 9.5
        if st and (long_cut or short_frag) and not ends_final and cont and gap <= 0.12 and dur_ok:
            merged = pt + st
            n += 1
            # 合并后若超过单行上限，只在自然语法边界切成两行（仍不拆词）
            if len(merged) > 32:
                cut = _safe_split_point(merged, target=27)
                if 10 <= cut < len(merged) - 4:
                    a, b = merged[:cut].strip(), merged[cut:].strip()
                    t0 = float(p.get("start", p.get("start_s", 0)) or 0)
                    t1 = float(s.get("end", s.get("end_s", 0)) or 0)
                    tm = round(t0 + (t1 - t0) * (len(a) / max(1, len(merged))), 3)
                    q = dict(p); q["text"] = a
                    r = dict(s); r["text"] = b; r["start"] = tm; r["start_s"] = tm
                    if "end" in q: q["end"] = tm
                    if "end_s" in q: q["end_s"] = tm
                    out.pop()
                    out.append(q); out.append(r)
                    continue
            p["text"] = merged
            if "end" in p: p["end"] = s.get("end", p["end"])
            if "end_s" in p: p["end_s"] = s.get("end_s", p.get("end_s"))
            continue
        out.append(s)
    return out, n


def fix_text(text: str, rules: list[tuple[str, str]]) -> tuple[str, int]:
    """按规则替换。规则按错串长度倒序，但「A→B、B→C」这类链式修正在单遍里会漏掉
    （实测「くしとまない→腰、止まんない→イく、止まんない」），最多迭代 4 轮直到稳定。"""
    # Cohere 偶尔把日语词拆开输出空格（おちん ちん / たま たま / ピク ピク），
    # 先合并假名/汉字之间的空格，否则词库匹配不到、翻译也会错位。
    text = re.sub(r"(?<=[\u3040-\u30ff\u4e00-\u9fffー])[ \u3000]+(?=[\u3040-\u30ff\u4e00-\u9fffー])", "", text)
    # 兼容旧词库把锚定前缀 "=" 误写到替换值侧（如 `しい -> =新しい朝`）：
    # 替换值不能带语法前缀，剥掉它，避免把 "=" 写进字幕；真正锚定以 a.startswith("=") 为准。
    rules = [((a.strip()), (b.strip()[1:].strip() if b.strip().startswith("=") else b.strip())) for a, b in rules]
    n = 0
    applied = set()  # 同一规则最多用一次，防止「A→A+xx」类扩展规则在 4 轮里反复追加
    for _ in range(4):
        hit = 0
        for ri, (a, b) in enumerate(rules):
            if ri in applied:
                continue
            if a.startswith("="):
                # =整句 锚定：仅当整段文本完全相等时替换，避免短词在句中误伤
                if text.strip() == a[1:]:
                    text = b
                    applied.add(ri)
                    hit += 1
            elif a in text:
                text = text.replace(a, b)
                applied.add(ri)
                hit += 1
        if not hit:
            break
        n += hit
    return text, n


def is_onomatopoeia(text: str) -> bool:
    """纯拟声/音效：全假名且同一节拍重复 >=3 次（ゴネ ゴネ ゴネ / クニンクニンクニン / コリコリコリ）。
    正常台词、成人词、短语气词不会命中；表番正常对白不动。"""
    t = (text or "").strip()
    if not t:
        return False
    core = re.sub(r"[\s。、，,.!?！？…‥・\-ー〜~「」『』（）()]+", "", t)
    if not core or not re.fullmatch(r"[\u3040-\u30ffー]+", core):
        return False
    toks = re.findall(r"[\u3040-\u30ffー]+", t)
    if len(toks) >= 3 and len(set(toks)) == 1 and len(toks[0]) >= 2:
        return True
    n = len(core)
    if n >= 6:
        for p in range(2, n // 3 + 1):
            if n % p == 0:
                unit = core[:p]
                if len(unit) >= 2 and core == unit * (n // p):
                    return True
    return False


def is_non_dialogue(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return True
    for rx in _JUNK_PATTERNS:
        if rx.search(t):
            return True
    if is_onomatopoeia(t):
        return True
    return False


def timeline_override(src: str):
    """歌曲整段时间轴模板：MOSS 对长淡出/la la 尾奏会漏句或压成一大段，
    命中 songs_timeline.json 的曲名时返回逐句精确时间轴。"""
    path = os.path.join(VOCAB, "songs_timeline.json")
    if not os.path.isfile(path):
        return None
    try:
        data = json.load(open(path, encoding="utf-8"))
    except Exception:
        return None
    name = os.path.basename(src)
    for key in sorted(data, key=len, reverse=True):
        if key and key in name:
            return [dict(start=float(a), end=float(b), text=str(t)) for a, b, t in data[key]]
    return None