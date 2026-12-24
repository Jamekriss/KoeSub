# -*- coding: utf-8 -*-
"""严格“刀闸”词库门闸（SOP）。

原则：
1. 全局直替换只允许“整句级、跨作品共识”的常量；绝不拿词片段做全局替换。
2. 表番(normal) / 里番(hentai) 词库物理分文件、按作用域加载；domain 不匹配时完全不读对方文件。
3. 系列规则只在当前番作用域内生效；其他番不加载。
4. 识别纠错(asr_fixes) 必须带 scope；禁改短于 2 字或边界不安全的片段。
5. 所有命中都写入 audit，便于回归时追责：哪条规则、哪个作用域、把什么改成了什么。
"""
from __future__ import annotations

import csv
import os
import re
import unicodedata
from pathlib import Path

_HERE = Path(__file__).resolve().parent
LEX_DIR = Path(os.environ.get("SUBAUTO_LEX_DIR") or (_HERE / "lexicon"))

_PUNCT = re.compile(r"[\s。、，,.!?！？…・〜~「」『』\"'“”‘’（）()\[\]【】<>《》:：;；\-—–_/\\♡♥]+")
_KANA_ONLY = re.compile(r"^[\u3040-\u30ffー]+$")
_KANA = r"\u3040-\u30ff"

_STATE = {
    "domain": "normal",
    "series_names": set(),
    "series_keys": set(),
    "source": "",
}
_AUDIT = []


def norm_key(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or ""))
    return _PUNCT.sub("", s)


def _clean_name(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    for ch in "■□◆◇★☆●○【】[]（）()「」『』_ -—~～·":
        s = s.replace(ch, "")
    return s


def _read_tsv(path: Path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        if not rd.fieldnames:
            return []
        return [dict(r) for r in rd if any((v or "").strip() for v in r.values())]


def _load():
    """按作用域物理分离：normal/hentai 各自只读自己的文件。"""
    global _GLOBAL, _CURATED, _DOMAIN, _SERIES, _ASR, _VARS, _TOKEN_PREFS, _LOADED
    if _LOADED:
        return
    domain = active_domain()

    _CURATED = {}
    for r in _read_tsv(LEX_DIR / "curated_line_constants.tsv"):
        ja, zh = (r.get("ja") or "").strip(), (r.get("zh") or "").strip()
        if ja and zh:
            _CURATED[norm_key(ja)] = zh

    _GLOBAL = {}
    for r in _read_tsv(LEX_DIR / "global_line_constants.tsv"):
        if (r.get("mode") or r.get("status") or "") != "direct_line":
            continue
        ja, zh = (r.get("ja") or r.get("ja_display") or "").strip(), (r.get("zh") or "").strip()
        if ja and zh:
            _GLOBAL[norm_key(ja)] = zh

    _DOMAIN = {}
    if domain in ("normal", "hentai"):
        for r in _read_tsv(LEX_DIR / f"domain_terms_{domain}.tsv"):
            if (r.get("mode") or "") != "direct_line":
                continue
            ja, zh = (r.get("ja") or r.get("ja_display") or "").strip(), (r.get("zh") or "").strip()
            if ja and zh:
                _DOMAIN[norm_key(ja)] = zh

    _SERIES = []
    for r in _read_tsv(LEX_DIR / "series_constants.tsv"):
        if (r.get("mode") or "") not in ("direct_line", "consensus"):
            continue
        rdom = (r.get("domain") or "").strip()
        if rdom and rdom != domain:
            continue
        ja, zh = (r.get("ja") or r.get("ja_display") or "").strip(), (r.get("zh") or "").strip()
        skey = (r.get("series_key") or "").strip()
        if ja and zh and skey:
            _SERIES.append((skey, norm_key(ja), zh))

    _ASR = []
    for r in _read_tsv(LEX_DIR / "asr_fixes.tsv"):
        bad, good = (r.get("bad") or "").strip(), (r.get("good") or "").strip()
        if not bad or not good or bad == good:
            continue
        _ASR.append({
            "bad": bad, "good": good,
            "scope_type": (r.get("scope_type") or "global").strip(),
            "scope_value": (r.get("scope_value") or "").strip(),
            "source": (r.get("source") or "").strip(),
        })
    _ASR.sort(key=lambda x: (-len(x["bad"]), x["bad"]))

    _VARS = []
    for r in _read_tsv(LEX_DIR / "variable_phrases.tsv"):
        ja = (r.get("ja") or "").strip()
        if ja:
            _VARS.append(r)

    _TOKEN_PREFS = {}
    # 表里分域：里番专用词库只在 hentai 域读取，normal 域绝不加载，避免污染表番。
    if domain == "hentai":
        for r in _read_tsv(LEX_DIR / "domain_token_prefs_hentai.tsv"):
            ja, zh = (r.get("ja") or "").strip(), (r.get("zh") or "").strip()
            if ja and zh:
                _TOKEN_PREFS[ja] = zh
    for r in _read_tsv(LEX_DIR / "curated_token_prefs.tsv"):
        ja, zh = (r.get("ja") or "").strip(), (r.get("zh") or "").strip()
        if ja and zh and ja not in _TOKEN_PREFS:
            _TOKEN_PREFS[ja] = zh
    _LOADED = True


_GLOBAL, _CURATED, _DOMAIN, _SERIES, _ASR, _VARS, _TOKEN_PREFS = {}, {}, {}, [], [], [], {}
_LOADED = False


def active_domain() -> str:
    d = os.environ.get("SUBAUTO_DOMAIN", "").strip().lower()
    if d in ("normal", "hentai"):
        return d
    return _STATE.get("domain") or "normal"


def configure(domain=None, series_names=(), series_keys=(), source=None):
    """每集/每个源文件开始前设置枪口朝向：domain + 当前番名/作品键。"""
    global _LOADED
    if domain:
        d = str(domain).strip().lower()
        if d not in ("normal", "hentai"):
            d = "normal"
        _STATE["domain"] = d
        os.environ["SUBAUTO_DOMAIN"] = d
    _STATE["series_names"] = {_clean_name(x) for x in (series_names or ()) if str(x).strip()}
    _STATE["series_keys"] = {str(x).strip() for x in (series_keys or ()) if str(x).strip()}
    if source:
        _STATE["source"] = str(source)
    # 作用域变化后重新按新 domain 装载（绝不复用另一域缓存）
    _LOADED = False
    _AUDIT.clear()


def _series_match(skey: str) -> bool:
    if not skey:
        return False
    if skey in _STATE["series_keys"]:
        return True
    ck = _clean_name(skey)
    for n in _STATE["series_names"]:
        if n and len(n) >= 2 and (n in ck or ck in n):
            return True
    return False


def asr_fix(text: str) -> str:
    """ASR 同音误听修正。只应用作用域匹配且边界安全的规则。"""
    if not text:
        return text
    _load()
    out = text
    dom = active_domain()
    for r in _ASR:
        bad, good = r["bad"], r["good"]
        st, sv = r["scope_type"], r["scope_value"]
        if st == "domain":
            if sv != dom:
                continue
        elif st == "series":
            if not _series_match(sv):
                continue
        elif st == "global":
            pass
        else:
            continue
        if bad not in out:
            continue
        if len(bad) <= 3 and _KANA_ONLY.match(bad):
            pat = re.compile(rf"(?<![{_KANA}]){re.escape(bad)}")
            new = pat.sub(good, out)
        else:
            new = out.replace(bad, good)
        if new != out:
            _AUDIT.append({"type": "asr_fix", "scope": st, "rule": f"{bad}→{good}", "source": r.get("source", "")})
            out = new
    return out


def line_constants_for_scope() -> dict:
    """返回当前作用域可用的整句常量 {norm_key: zh}；优先级 series > domain > curated > global。"""
    _load()
    out = {}
    out.update(_GLOBAL)
    out.update(_CURATED)
    out.update(_DOMAIN)
    for skey, key, zh in _SERIES:
        if _series_match(skey):
            out[key] = zh
    return out


def lookup_line(ja: str):
    """整句精确查表；只整句匹配，不做任何子串替换。返回 (zh|None, scope)。"""
    _load()
    key = norm_key(ja)
    if not key:
        return None, None
    for skey, jkey, zh in _SERIES:
        if jkey == key and _series_match(skey):
            return zh, f"series:{skey}"
    if key in _DOMAIN:
        return _DOMAIN[key], f"domain:{active_domain()}"
    if key in _CURATED:
        return _CURATED[key], "curated"
    if key in _GLOBAL:
        return _GLOBAL[key], "global"
    return None, None


def token_prefs_for_scope() -> dict:
    """术语偏好（非直替换），只作为提示/校验参考。"""
    _load()
    return dict(_TOKEN_PREFS)


def prompt_hints(max_items: int = 40) -> str:
    """给翻译提示的严格域内词汇提示；仅偏好，不作硬替换。"""
    _load()
    lines = []
    if active_domain() == "hentai":
        lines.append("【里番域固定译法（仅当前域，直译优先）】")
    else:
        lines.append("【一般番剧用词偏好（按当前人物口气与上下文选择）】")
    for ja, zh in list(_TOKEN_PREFS.items())[:max_items]:
        lines.append(f"- {ja} → {zh}")
    return "\n".join(lines)


def audit_log():
    return list(_AUDIT)


def scope_info():
    return {
        "domain": active_domain(),
        "series_names": sorted(_STATE["series_names"]),
        "series_keys": sorted(_STATE["series_keys"]),
        "source": _STATE.get("source", ""),
    }


def stats():
    _load()
    return {
        "domain": active_domain(),
        "global_auto": len(_GLOBAL),
        "curated": len(_CURATED),
        "domain_direct": len(_DOMAIN),
        "series_constants": len(_SERIES),
        "asr_fixes_total": len(_ASR),
        "variables": len(_VARS),
    }