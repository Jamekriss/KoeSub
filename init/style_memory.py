# -*- coding: utf-8 -*-
"""本地翻译风格记忆（字幕组学习成果）——供翻译模型在运行时读取。

这不是模型微调，而是把「推荐字幕组」的优点沉淀成本地可读、可编辑、可累积的资料：
  1. 风格规则（prompt-ready，追加到翻译 system prompt）：
       init/vocab/style/global_style.md          全局通用（所有片生效）
       init/vocab/series/<番名>/style.md         本片专用（识别到番名时生效）
  2. 参照语料（检索式少样本，本地 TSV，自动随每次对比增长）：
       init/vocab/style/reference_pairs.tsv
       init/vocab/series/<番名>/reference_pairs.tsv   列：ja <TAB> zh <TAB> note
     翻译每一批/每一句时，从当前番剧语料里检索最相似的 1~2 条字幕组原译，
     作为「语气/用词参考」附在用户消息里，不改变模型主流程。

开关：SUBAUTO_STYLE_MEMORY=0 关闭全部风格记忆（用于 A/B 对比）；默认开启。
       SUBAUTO_STYLE_HINTS=0 只停用相似句检索（保留风格规则提示），用于单独评估规则泛化。
"""
from __future__ import annotations

import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
VOCAB = HERE / "vocab"
STYLE_DIR = VOCAB / "style"
SERIES_DIR = VOCAB / "series"

_MAX_PROMPT_CHARS = int(os.environ.get("SUBAUTO_STYLE_PROMPT_MAX", "4200") or 4200)
_MAX_HINT_CHARS = 900

_ACTIVE_ENV = "SUBAUTO_SERIES_ACTIVE"
_DOMAIN_ENV = "SUBAUTO_DOMAIN"


def set_active_domain(domain: str | None):
    """normal / hentai；只有 hentai 才加载成人向专用风格，防止表番被污染。"""
    try:
        d = str(domain or "").strip().lower()
        if d in ("normal", "表番", "一般"):
            os.environ[_DOMAIN_ENV] = "normal"
        elif d in ("hentai", "特定分区", "成人"):
            os.environ[_DOMAIN_ENV] = "hentai"
        else:
            os.environ.pop(_DOMAIN_ENV, None)
    except Exception:
        pass


def active_domain() -> str:
    return os.environ.get(_DOMAIN_ENV, "").strip().lower()


# 特定分区域名库：来源路径/输出目录通常带“特定分区/里_/R18/hentai”，但少数独立文件夹
# 或原始路径不含这些字样；把明确属于特定分区的番名放这里，避免表里风格与术语串味。
# 成人向研究预设统一放在隐藏目录 .research，默认不展示也不加载；兼容旧版散放路径。
_RESEARCH_DIR = STYLE_DIR / ".research"
_HENTAI_TITLES_FILE = _RESEARCH_DIR / "hentai_titles.txt"


def _research_file(name: str) -> Path:
    """读取隐藏研究预设；旧版未迁移时回退到 style 根目录。"""
    p = _RESEARCH_DIR / name
    return p if p.is_file() else STYLE_DIR / name


def detect_domain(*parts: str | None) -> str:
    """按显式环境变量 > 路径关键词 > 特定分区番名表 判定 normal/hentai。"""
    env = os.environ.get(_DOMAIN_ENV, "").strip().lower()
    if env in ("normal", "表番", "一般"):
        return "normal"
    if env in ("hentai", "特定分区", "成人"):
        return "hentai"
    text = " | ".join(str(p or "") for p in parts if p)
    if not text:
        return "normal"
    low = text.lower()
    if re.search(r"特定分区|里番|hentai|成人向|r18|18禁", low) or re.search(r"(^|[\\/])(out_)?里_", text):
        return "hentai"
    try:
        tf = _research_file("hentai_titles.txt")
        if tf.is_file():
            for line in tf.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
                name = line.strip()
                if name and not name.startswith("#") and name.lower() in low:
                    return "hentai"
    except Exception:
        pass
    return "normal"


def enabled() -> bool:
    return os.environ.get("SUBAUTO_STYLE_MEMORY", "1").strip().lower() not in ("0", "false", "off", "no")


def set_active_series(name: str | None):
    try:
        if name:
            os.environ[_ACTIVE_ENV] = str(name).strip()
        else:
            os.environ.pop(_ACTIVE_ENV, None)
    except Exception:
        pass


def active_series(series: str | None = None) -> str:
    s = (series if series is not None else os.environ.get(_ACTIVE_ENV, "")).strip()
    return s


def _safe(name: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "_", str(name or "")).strip()
    return s[:80]


def _read_text(path: Path) -> str:
    try:
        if path.is_file():
            return path.read_text(encoding="utf-8-sig", errors="ignore").strip()
    except Exception:
        pass
    return ""


def style_files(series: str | None = None) -> list[Path]:
    out = [STYLE_DIR / "global_style.md"]
    if active_domain() == "hentai":
        out.append(_research_file("hentai_style.md"))
    s = active_series(series)
    if s:
        out.append(SERIES_DIR / _safe(s) / "style.md")
    # 可选轻口吻层（敬称/俏皮尾音/极少量颜文字）：默认关闭，按需 SUBAUTO_TONE_STYLE=1 开启
    if str(os.environ.get("SUBAUTO_TONE_STYLE", "") or "").strip().lower() not in ("", "0", "false", "off", "no"):
        out.append(STYLE_DIR / "tone_style.md")
    return out


def prompt_suffix(series: str | None = None) -> str:
    """返回追加到 system prompt 的风格记忆块；没有本地文件时返回空串。"""
    if not enabled():
        return ""
    parts = []
    for p in style_files(series):
        txt = _read_text(p)
        if txt:
            parts.append(txt)
    if active_domain() == "hentai":
        _gl = _read_text(_research_file("personal_hentai_glossary.tsv"))
        if _gl:
            parts.append("### 特定分区固定译法词库（表番禁载；优先遵循）\n" + _gl)
    if os.environ.get("SUBAUTO_LEXICON_HINTS", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            import lexicon_gate as _LG
            hint = _LG.prompt_hints(36)
            if hint:
                parts.append(hint)
        except Exception:
            pass
    if not parts:
        return ""
    body = "\n\n".join(parts).strip()
    if len(body) > _MAX_PROMPT_CHARS:
        body = body[:_MAX_PROMPT_CHARS].rstrip() + "\n…"
    return ("### 本地字幕组风格记忆（从推荐字幕组对比沉淀，必须遵循）\n"
            + body)


def style_summary(series: str | None = None) -> str:
    files = [p for p in style_files(series) if p.is_file()]
    if not files:
        return "无"
    return "、".join(str(p.relative_to(HERE)) for p in files)


def lyric_prompt_suffix() -> str:
    """歌词/OP/ED 专用翻译规则块（仅在检测为歌词批次或 --song 时注入）。"""
    if not enabled():
        return ""
    if os.environ.get("SUBAUTO_LYRIC_STYLE", "1").strip().lower() in ("0", "false", "off", "no"):
        return ""
    txt = _read_text(STYLE_DIR / "lyrics_style.md")
    if not txt:
        return ""
    return ("### 歌词翻译专用规则（必须遵循；先通读整段，再逐句译成自然有画面感的中文歌词）\n"
            + txt)


def lyric_style_summary() -> str:
    p = STYLE_DIR / "lyrics_style.md"
    return str(p.relative_to(HERE)) if p.is_file() else "无"


def _pairs_paths(series: str | None = None) -> list[Path]:
    out = [STYLE_DIR / "reference_pairs.tsv"]
    s = active_series(series)
    if s:
        out.append(SERIES_DIR / _safe(s) / "reference_pairs.tsv")
    return out


def load_pairs(series: str | None = None, limit: int = 5000) -> list[tuple[str, str]]:
    """读取本地字幕组参照语料（全局 + 当前番剧），返回 [(ja, zh)]。"""
    if not enabled():
        return []
    pairs, seen = [], set()
    for p in _pairs_paths(series):
        try:
            if not p.is_file():
                continue
            lines = p.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
        except Exception:
            continue
        for ln in lines:
            if not ln.strip() or ln.lstrip().startswith("#"):
                continue
            parts = ln.split("\t")
            if len(parts) < 2:
                continue
            ja, zh = parts[0].strip(), parts[1].strip()
            if not ja or not zh or (ja.lower() == "ja" and zh.lower() == "zh"):
                continue
            key = (_norm(ja), _norm(zh))
            if key in seen:
                continue
            seen.add(key)
            pairs.append((ja, zh))
            if len(pairs) >= limit:
                return pairs
    return pairs


def _norm(t: str) -> str:
    return re.sub(r"[\s。、，,.!?！？…・ー〜~「」『』（）()\"'：:;；]", "", str(t or ""))


def _similarity(a: str, b: str) -> float:
    """0~100 相似度；优先 rapidfuzz，无则标准库 SequenceMatcher。"""
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return 0.0
    try:
        from rapidfuzz import fuzz
        return float(fuzz.ratio(na, nb))
    except Exception:
        from difflib import SequenceMatcher
        return SequenceMatcher(None, na, nb).ratio() * 100.0


def retrieve_examples(texts: list[str], series: str | None = None,
                      top_k: int = 2, min_score: float = 62.0) -> list[tuple[str, str, float]]:
    """按当前批次日文句子，从本地语料检索最相似的字幕组原译。"""
    if not enabled() or not texts:
        return []
    if os.environ.get("SUBAUTO_STYLE_HINTS", "1").strip().lower() in ("0", "false", "off", "no"):
        return []
    pairs = load_pairs(series)
    if not pairs:
        return []
    # 只对足够长的句子做检索，过短句容易随机撞句
    q = [t.strip() for t in texts if t and len(_norm(t)) >= 3]
    if not q:
        return []
    scored = []
    seen = set()
    for src in q:
        best = None
        for ja, zh in pairs:
            if abs(len(_norm(ja)) - len(_norm(src))) > max(4, int(len(_norm(src)) * 0.6)):
                continue
            sc = _similarity(src, ja)
            if best is None or sc > best[2]:
                best = (ja, zh, sc)
        if not best:
            continue
        # 短句门槛更高，避免「はい/うん」这类常见语气词乱配
        need = max(min_score, 86.0 if len(_norm(src)) <= 5 else 68.0)
        if best[2] < need:
            continue
        key = (_norm(best[0]), _norm(best[1]))
        if key in seen:
            continue
        seen.add(key)
        scored.append(best)
    scored.sort(key=lambda x: x[2], reverse=True)
    out = []
    used = 0
    for ja, zh, sc in scored:
        line_len = len(ja) + len(zh) + 6
        if out and used + line_len > _MAX_HINT_CHARS:
            break
        out.append((ja, zh, sc))
        used += line_len
        if len(out) >= top_k:
            break
    return out


def hint_block(texts: list[str], series: str | None = None, top_k: int = 2) -> str:
    """生成附在用户消息前的参考译法块；没有合适参考返回空串。"""
    ex = retrieve_examples(texts, series=series, top_k=top_k)
    if not ex:
        return ""
    lines = ["【本片字幕组参考用语（只学语气与用词，不要照抄无关内容）】"]
    for ja, zh, _sc in ex:
        lines.append("「%s」→「%s」" % (ja.strip()[:80], zh.strip()[:80]))
    return "\n".join(lines) + "\n\n"


def has_memory(series: str | None = None) -> bool:
    return bool(prompt_suffix(series) or load_pairs(series))