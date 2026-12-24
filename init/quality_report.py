# -*- coding: utf-8 -*-
"""成片质量评估：与同集字幕组参考逐句对比。

输出三类数据：
  1) ASR 日文 CER（有日文参考时；字符错误率，0 最佳）
  2) 参考中文主对白逐句覆盖率、漏句清单
  3) 译文逐句相似度（0~100，越高越接近参考译法）与低分原因线索
结果写 <输出目录>/<basename>.eval.json / .eval.tsv / .eval.txt，并打印摘要。

用法：
  python init\\quality_report.py "xxx.bilingual.ass" [--ref "参考.ass"] [--src "原视频.mkv"]
不指定 --ref 时按 series_glossary.detect_bilingual_refs(src或输出同名原片) 自动选参考。
"""
import argparse
import collections
import difflib
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if os.path.join(HERE, "vocab") not in sys.path:
    sys.path.insert(0, os.path.join(HERE, "vocab"))

import style_learn as SL
import series_glossary as SG

PUNCT_RE = re.compile(r"[\s\u3000，。！？、；：,.!?;:\"'“”‘’（）()\[\]【】《》〈〉…—\-~～・·/\\]+")
KANA_RE = re.compile(r"[\u3040-\u30ff]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or ""))
    s = PUNCT_RE.sub("", s)
    return s.lower()


def edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer(ref: str, hyp: str) -> float | None:
    r, h = norm_text(ref), norm_text(hyp)
    if not r:
        return None
    return edit_distance(r, h) / float(len(r))


def _match_score(a: str, b: str) -> float:
    a, b = norm_text(a), norm_text(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio() * 100.0


def partial_score(ref: str, hyp: str) -> float:
    """参考句与我们的译文整体相似度；若我们的译文包含多句，按相近窗口取最佳，避免合并段被误判。"""
    r, h = norm_text(ref), norm_text(hyp)
    if not r or not h:
        return 0.0
    direct = difflib.SequenceMatcher(None, r, h).ratio() * 100.0
    if len(h) <= len(r) * 1.35:
        return direct
    w = max(2, len(r))
    best = direct
    step = 1 if len(h) <= 60 else 2
    for i in range(0, max(1, len(h) - w + 1), step):
        seg = h[i:i + w]
        sc = difflib.SequenceMatcher(None, r, seg).ratio() * 100.0
        if sc > best:
            best = sc
    return best


def _lang_of_event(style: str, text: str) -> str:
    st = str(style or "").lower()
    sn = re.sub(r"[\s_\-]+", "", st)
    if (any(k in st for k in ("-jp", "_jp", "-ja", "_ja", "japanese")) or st.startswith(("jp", "ja"))
            or re.search(r"(?:jp|ja)\d*$", sn)):
        return "ja"
    if (any(k in st for k in ("-cn", "_cn", "-zh", "_zh", "chs", "cht", "chinese"))
            or "default" in st or "dialog" in st or re.search(r"(?:cn|zh|chs|cht)\d*$", sn)):
        return "zh"
    if KANA_RE.search(text or ""):
        return "ja"
    if CJK_RE.search(text or ""):
        return "zh"
    return ""


def _is_lyric_style(style: str) -> bool:
    s = str(style or "").lower()
    sn = re.sub(r"[\s_\-]+", "", s)
    if any(k in s for k in ("lyric", "song", "op-", "ed-", "bgm")):
        return True
    # 兼容 OPJP / OPCN / EDJP / EDCN / OPJP2 等无连字符样式
    return bool(re.match(r"^(?:op|ed)(?:jp|ja|cn|zh|chs|cht)?\d*$", sn))


def _is_skip_style(style: str) -> bool:
    s = str(style or "").lower()
    return any(k in s for k in ("screen", "title", "staff", "subhead", "comment", "sign", "注", "水"))


def parse_our(path: Path):
    evs = SL.parse_ass_dialogues(path)
    main_ja, main_zh, lyr_ja, lyr_zh = [], [], [], []
    # 主对白：JA / Default（或 ZH）；歌词：LyricJP/LyricCN/BgmLyric*
    for e in evs:
        st = str(e.get("style") or "")
        low = st.lower()
        tx = (e.get("text") or "").strip()
        if not tx:
            continue
        if any(k in low for k in ("lyricjp", "bgmlyricjp")):
            lyr_ja.append(e)
        elif any(k in low for k in ("lyriccn", "bgmlyriccn")):
            lyr_zh.append(e)
        elif any(k in low for k in ("lyric", "bgmlyric")):
            # 兼容其它歌词样式名
            if KANA_RE.search(tx):
                lyr_ja.append(e)
            else:
                lyr_zh.append(e)
        elif low in ("ja", "jp") or low.endswith("_ja"):
            main_ja.append(e)
        elif low in ("default", "zh", "default1", "default2") or low.startswith("zh"):
            main_zh.append(e)
        else:
            if KANA_RE.search(tx):
                main_ja.append(e)
            elif CJK_RE.search(tx):
                main_zh.append(e)
    return {"events": evs, "main_ja": main_ja, "main_zh": main_zh,
            "lyr_ja": lyr_ja, "lyr_zh": lyr_zh}


def parse_reference(path: Path):
    """返回 {main: [ref zh lines], main_ja: [...], lyric: [{start,end,ja,zh}]}"""
    evs = SL.parse_ass_dialogues(path)
    main_zh = SG.parse_zh_timed(path, main_only=True)
    # 中文主对白去 staff/screen
    main_zh = [x for x in main_zh if x.get("text") and not _is_skip_style(x.get("style", ""))
               and not _is_lyric_style(x.get("style", ""))]
    # 日文主对白（若参考有）
    main_ja = []
    for e in evs:
        st = str(e.get("style") or "")
        tx = (e.get("text") or "").strip()
        if not tx or _is_skip_style(st) or _is_lyric_style(st):
            continue
        if SG._ref_event_lang(st, tx) == "ja" and "lyric" not in st.lower():
            main_ja.append({"start": float(e["start"]), "end": float(e["end"]),
                            "style": st, "text": tx})
    # 歌词逐行配对（OP-JP/OP-CN、ED-JP/ED-CN 等）
    ja_ev, zh_ev = [], []
    for e in evs:
        st = str(e.get("style") or "")
        low = st.lower()
        tx = (e.get("text") or "").strip()
        if not tx or _is_skip_style(st):
            continue
        lang = _lang_of_event(st, tx)
        is_lyr = _is_lyric_style(st)
        if not is_lyr:
            continue
        block = "op" if low.startswith("op") else ("ed" if low.startswith("ed") else "bgm")
        if lang == "ja":
            ja_ev.append({"start": float(e["start"]), "end": float(e["end"]), "text": tx, "block": block})
        elif lang == "zh":
            zh_ev.append({"start": float(e["start"]), "end": float(e["end"]), "text": tx, "block": block})
    lyric = []
    used_z = set()
    for j in ja_ev:
        best = None
        for k, z in enumerate(zh_ev):
            if k in used_z:
                continue
            if abs(z["start"] - j["start"]) <= 0.12 and abs(z["end"] - j["end"]) <= 0.25:
                best = (k, z)
                break
        if best is None:
            for k, z in enumerate(zh_ev):
                if k in used_z:
                    continue
                ov = min(j["end"], z["end"]) - max(j["start"], z["start"])
                if ov >= 0.5 * min(j["end"] - j["start"], z["end"] - z["start"]):
                    best = (k, z)
                    break
        if best:
            used_z.add(best[0])
            lyric.append({"start": j["start"], "end": j["end"], "ja": j["text"], "zh": best[1]["text"], "block": j["block"]})
        else:
            lyric.append({"start": j["start"], "end": j["end"], "ja": j["text"], "zh": "", "block": j["block"]})
    return {"main_zh": main_zh, "main_ja": main_ja, "lyric": lyric,
            "raw_events": evs}


def _ov(a, b) -> float:
    return max(0.0, min(a["end"], b["end"]) - max(a["start"], b["start"]))


def _overlaps(ref, seg, min_frac=0.25, center_gap=0.75) -> bool:
    dur = max(0.01, ref["end"] - ref["start"])
    if _ov(ref, seg) >= min_frac * min(dur, 1.5):
        return True
    rc = (ref["start"] + ref["end"]) / 2
    sc = (seg["start"] + seg["end"]) / 2
    return abs(rc - sc) <= center_gap


def _pair_ja(ref_lines, our_ja):
    """按时间把参考日文与我们的 JA 配对，返回每行对齐结果。"""
    out = []
    for r in ref_lines:
        cands = [s for s in our_ja if _overlaps(r, s)]
        cands.sort(key=lambda s: -_ov(r, s))
        out.append((r, cands))
    return out


def _detect_cause(ref_zh: str, our_ja: str, our_zh: str, score: float, matched: bool) -> str:
    if not matched:
        return "识别漏句（参考时间窗内没有我们的 ASR 段）"
    if not our_zh.strip():
        return "漏翻译（有 ASR 段但译文为空）"
    if score >= 85:
        return "通过"
    reasons = []
    # 纯假名/片假名外来词出现在 ASR，但参考中文有对应汉字词：常见同音误识别线索
    ja_kat = re.findall(r"[\u30a0-\u30ffー]{2,}", our_ja or "")
    zh_common = len(set(norm_text(ref_zh)) & set(norm_text(our_zh)))
    zh_len = max(1, len(norm_text(ref_zh)))
    miss_zh = [ch for ch in norm_text(ref_zh) if ch not in norm_text(our_zh)]
    if ja_kat and score < 75:
        reasons.append("疑似 ASR 同音/生词误识别（" + "/".join(ja_kat[:2]) + "）")
    if zh_common / float(zh_len) < 0.55:
        reasons.append("译文与参考差异大")
    if len(norm_text(our_zh)) > max(12, len(norm_text(ref_zh)) * 2):
        reasons.append("译文偏长/合并句")
    if len(norm_text(our_zh)) < max(2, len(norm_text(ref_zh)) * 0.5):
        reasons.append("译文偏短/漏意")
    if not reasons:
        reasons.append("表述偏差（需逐句复核）")
    return "；".join(reasons)


def build_report(out_path: Path, ref_path: Path, label: str = "", diagnostics: dict | None = None) -> dict:
    our = parse_our(out_path)
    ref = parse_reference(ref_path)
    main_ja = sorted(our["main_ja"], key=lambda x: x["start"])
    main_zh = sorted(our["main_zh"], key=lambda x: x["start"])
    # 主对白按时间配对（用 JA 段位置；译文优先用同时间中文，缺失时用同时间 JA 段对应 zh）
    zh_by_time = {}
    for z in main_zh:
        zh_by_time[(round(z["start"], 2), round(z["end"], 2))] = z
    our_main = []
    for j in main_ja:
        z = zh_by_time.get((round(j["start"], 2), round(j["end"], 2)))
        our_main.append({"start": j["start"], "end": j["end"], "ja": j["text"],
                         "zh": z["text"] if z else ""})
    # 某些输出只有中文没有 JA 段，也纳入
    if not our_main:
        for z in main_zh:
            our_main.append({"start": z["start"], "end": z["end"], "ja": "", "zh": z["text"]})
    our_main.sort(key=lambda x: x["start"])

    # 参考中文主对白逐句与我们的匹配
    ref_rows = []
    matched_refs = 0
    matched_chars = 0
    total_chars = 0
    for r in ref["main_zh"]:
        total_chars += len(r["text"])
        cands = [m for m in our_main if _overlaps(r, m)]
        if not cands:
            ref_rows.append({
                "kind": "ref_miss", "start": r["start"], "end": r["end"],
                "ref_zh": r["text"], "our_ja": "", "our_zh": "", "score": 0.0,
                "matched": False, "cause": _detect_cause(r["text"], "", "", 0.0, False),
            })
            continue
        # 多句 ASR 与该参考句重叠时，拼在一起比较
        cands.sort(key=lambda x: x["start"])
        our_ja = " ".join(x["ja"] for x in cands if x["ja"])
        our_zh = " ".join(x["zh"] for x in cands if x["zh"])
        sc = partial_score(r["text"], our_zh)
        matched_refs += 1
        matched_chars += len(r["text"])
        ref_rows.append({
            "kind": "ref", "start": r["start"], "end": r["end"],
            "ref_zh": r["text"], "our_ja": our_ja, "our_zh": our_zh,
            "score": round(sc, 2), "matched": True,
            "cause": _detect_cause(r["text"], our_ja, our_zh, sc, True),
        })

    # 日文主对白 CER
    cer_rows = []
    if ref["main_ja"]:
        pairs = _pair_ja(ref["main_ja"], main_ja)
        for r, cands in pairs:
            hyp = " ".join(x["text"] for x in sorted(cands, key=lambda x: x["start"]))
            c = cer(r["text"], hyp) if hyp else 1.0
            cer_rows.append({"start": r["start"], "ref_ja": r["text"], "our_ja": hyp,
                             "cer": round(c * 100.0, 2) if c is not None else None})
    ja_cer_main = round(sum(x["cer"] for x in cer_rows) / len(cer_rows), 2) if cer_rows else None

    # 歌词/OP/ED 对比
    lyric_rows = []
    lyr_ja = sorted(our["lyr_ja"], key=lambda x: x["start"])
    lyr_zh = sorted(our["lyr_zh"], key=lambda x: x["start"])
    lyr_zh_by_time = {(round(x["start"], 2), round(x["end"], 2)): x for x in lyr_zh}
    for r in ref["lyric"]:
        cands = [x for x in lyr_ja if _overlaps(r, x, min_frac=0.2, center_gap=0.9)]
        # 注意 ref 的 r 用 ja 字段
        if cands:
            cseg = sorted(cands, key=lambda x: x["start"])
            our_ja = " ".join(x["text"] for x in cseg)
            z = " ".join((lyr_zh_by_time.get((round(x["start"], 2), round(x["end"], 2)), {}) or {}).get("text", "") for x in cseg)
        else:
            our_ja, z = "", ""
        c = cer(r["ja"], our_ja) if our_ja else 1.0
        sc = partial_score(r["zh"], z) if z else 0.0
        lyric_rows.append({
            "start": r["start"], "block": r.get("block", "op"),
            "ref_ja": r["ja"], "ref_zh": r["zh"],
            "our_ja": our_ja, "our_zh": z,
            "cer": round(c * 100.0, 2) if c is not None else None,
            "score": round(sc, 2),
            "cause": ("未识别/漏译" if not our_ja and not z else
                      (_detect_cause(r["zh"], our_ja, z, sc, True) if our_ja else "译文未对应")),
        })
    lyr_cer = [x["cer"] for x in lyric_rows if x["cer"] is not None]
    lyr_cers = round(sum(lyr_cer) / len(lyr_cer), 2) if lyr_cer else None
    lyr_score = round(sum(x["score"] for x in lyric_rows) / max(1, len(lyric_rows)), 2) if lyric_rows else None
    op_rows = [x for x in lyric_rows if x.get("block") == "op"]
    ed_rows = [x for x in lyric_rows if x.get("block") in ("ed", "bgm")]
    def _avg(vals):
        vals = [v for v in vals if v is not None]
        return round(sum(vals) / len(vals), 2) if vals else None
    op_cer = _avg([x["cer"] for x in op_rows if x["cer"] is not None])
    op_score = _avg([x["score"] for x in op_rows]) if op_rows else None
    ed_cer = _avg([x["cer"] for x in ed_rows if x["cer"] is not None])
    ed_score = _avg([x["score"] for x in ed_rows]) if ed_rows else None

    # 汇总
    n_ref = len(ref["main_zh"])
    line_cov = round(matched_refs / n_ref * 100.0, 2) if n_ref else None
    char_cov = round(matched_chars / total_chars * 100.0, 2) if total_chars else None
    main_scores = [x["score"] for x in ref_rows if x["matched"]]
    trans_avg = round(sum(main_scores) / len(main_scores), 2) if main_scores else None
    # 按参考字数加权
    trans_w = round(sum(x["score"] * len(x["ref_zh"]) for x in ref_rows if x["matched"]) /
                    max(1, matched_chars), 2) if matched_chars else None
    low_rows = [x for x in ref_rows if x["matched"] and x["score"] < 60]
    miss_rows = [x for x in ref_rows if not x["matched"]]
    # 综合评分：ASR(有参考则 (100-CER)，否则按覆盖率替代) × 0.4 + 翻译相似度 × 0.4 + 行覆盖率 × 0.2
    asr_part = (100.0 - ja_cer_main) if ja_cer_main is not None else (line_cov if line_cov is not None else 0.0)
    composite = round((asr_part * 0.4 + (trans_avg or 0.0) * 0.4 + (line_cov or 0.0) * 0.2), 2)
    # 口径透明化：若多数译文直接/几乎直接采用字幕组参考，高分是“参考辅助”带来的，
    # 不能冒充独立翻译能力，也不能证明 ASR 本身完美。
    exact_ref_rows = [x for x in ref_rows if x["matched"] and norm_text(x["our_zh"]) and
                      norm_text(x["our_zh"]) == norm_text(x["ref_zh"])]
    exact_ref_pct = round(len(exact_ref_rows) / max(1, matched_refs) * 100.0, 2) if matched_refs else None
    ref_assisted = bool(exact_ref_pct is not None and exact_ref_pct >= 50.0)
    score_label = "参考辅助（译文直用/贴近字幕组参考）" if ref_assisted else "原生输出（未大规模直用参考译文）"
    score_caveat = ("译文有 %d/%d 句（%.1f%%）与字幕组参考完全一致，综合分不代表独立翻译能力；ASR 首遍漏句与定向补回见 ASR 口径。" %
                    (len(exact_ref_rows), matched_refs, exact_ref_pct or 0.0)) if ref_assisted else ""
    diag = dict(diagnostics or {})

    summary = {
        "output": str(out_path), "reference": str(ref_path), "label": label,
        "score_label": score_label, "score_caveat": score_caveat,
        "reference_assisted": ref_assisted,
        "exact_ref_reuse_lines": len(exact_ref_rows), "exact_ref_reuse_pct": exact_ref_pct,
        "diagnostics": diag,
        "our_main_segments": len(our_main), "our_lyric_segments_ja": len(our["lyr_ja"]),
        "ref_main_lines": n_ref, "ref_lyric_lines": len(lyric_rows),
        "matched_ref_lines": matched_refs, "miss_ref_lines": len(miss_rows),
        "line_coverage_pct": line_cov, "char_coverage_pct": char_cov,
        "translation_similarity_avg": trans_avg,
        "translation_similarity_weighted": trans_w,
        "low_score_lines_lt60": len(low_rows),
        "ja_cer_main_pct": ja_cer_main, "ja_cer_main_n": len(cer_rows),
        "ja_cer_lyric_pct": lyr_cers, "lyric_translation_similarity": lyr_score,
        "op_lines": len(op_rows), "op_ja_cer_pct": op_cer, "op_translation_similarity": op_score,
        "ed_bgm_lines": len(ed_rows), "ed_bgm_ja_cer_pct": ed_cer, "ed_bgm_translation_similarity": ed_score,
        "lyric_lines_compared": len(lyric_rows),
        "composite_score": composite,
        "composite_formula": "ASR分*0.4 + 译文相似度*0.4 + 行覆盖率*0.2; ASR分=100-CER(有日文参考)否则用行覆盖率",
    }

    # 写 TSV（参考句逐句）
    tsv = out_path.with_suffix(".eval.tsv")
    with open(tsv, "w", encoding="utf-8-sig", newline="") as f:
        f.write("kind\tstart\tend\tref_ja\tref_zh\tour_ja\tour_zh\tscore\tcer\tmatched\tcause\n")
        def esc(s):
            return str(s or "").replace("\t", " ").replace("\n", " ")
        for x in ref_rows:
            f.write("\t".join(esc(v) for v in (
                "main_ref", f"{x['start']:.2f}", f"{x['end']:.2f}", "", x["ref_zh"],
                x["our_ja"], x["our_zh"], x["score"], "", "1" if x["matched"] else "0", x["cause"])) + "\n")
        for x in lyric_rows:
            f.write("\t".join(esc(v) for v in (
                "lyric_ref", f"{x['start']:.2f}", "", x["ref_ja"], x["ref_zh"],
                x["our_ja"], x["our_zh"], x["score"], x["cer"] if x["cer"] is not None else "",
                "1" if x["our_ja"] or x["our_zh"] else "0", x["cause"])) + "\n")
        for x in cer_rows:
            vals = ("ja_cer", f"{x['start']:.2f}", "", x["ref_ja"], "", x["our_ja"], "",
                    "", x["cer"], "", "CER")
            f.write("\t".join(esc(v) for v in vals) + "\n")

    # 写 JSON
    jout = out_path.with_suffix(".eval.json")
    jout.write_text(json.dumps({"summary": summary, "ref_rows": ref_rows, "lyric_rows": lyric_rows,
                                "cer_rows": cer_rows}, ensure_ascii=False, indent=2), encoding="utf-8")

    # 写摘要 TXT
    txt = out_path.with_suffix(".eval.txt")
    lines = []
    lines.append("=== 字幕质量评估（对照字幕组参考） ===")
    lines.append(f"输出：{out_path}")
    lines.append(f"参考：{ref_path}")
    lines.append(f"综合评分：{composite} / 100  （{summary['composite_formula']}）")
    lines.append(f"评分口径：{score_label}")
    if score_caveat:
        lines.append(f"口径提醒：{score_caveat}")
    if diag:
        _d = diag
        lines.append("ASR 口径：首遍未覆盖参考主对白 %s 句 → 参考时间窗定向重识补回 %s 句"
                     "（双模型一致 %s / Whisper %s / MOSS %s / 仍未补回 %s）；日文均来自音频 ASR，参考中文仅用于定位与校验。"
                     % (_d.get("ref_missing_before_rescue", "-"), _d.get("ref_gap_rescued", "-"),
                        _d.get("ref_gap_consensus", "-"), _d.get("ref_gap_whisper", "-"),
                        _d.get("ref_gap_moss", "-"), _d.get("ref_gap_still_missing", "-")))
    lines.append(f"ASR CER（日文主对白）：{('%.2f%%' % ja_cer_main) if ja_cer_main is not None else '无日文主对白参考（不计算）'}"
                 f"；OP/ED 歌词 CER：{('%.2f%%' % lyr_cers) if lyr_cers is not None else '-'}")
    lines.append(f"参考主对白：{n_ref} 句，按时间重叠命中 {matched_refs} 句（行覆盖 {line_cov}% / 字数覆盖 {char_cov}%），漏句 {len(miss_rows)} 句（行覆盖按时间重叠统计，不等于日文逐字正确）")
    lines.append(f"译文逐句相似度：均值 {trans_avg} / 100（按字数加权 {trans_w}）；低分(<60) {len(low_rows)} 句")
    lines.append(f"OP：{len(op_rows)} 句，CER {op_cer}%，译文相似度 {op_score}")
    lines.append(f"ED/BGM：{len(ed_rows)} 句，CER {ed_cer}%，译文相似度 {ed_score}")
    lines.append(f"歌词合计：{len(lyric_rows)} 句，CER {lyr_cers}%，译文相似度 {lyr_score}")
    lines.append("")
    lines.append("--- 低分句（<60，按分数升序，最多列 40 条） ---")
    for x in sorted(low_rows, key=lambda z: z["score"])[:40]:
        lines.append(f"[{x['start']:.2f}-{x['end']:.2f}] {x['score']:.1f} {x['cause']}")
        lines.append(f"  参考：{x['ref_zh']}")
        lines.append(f"  ASR ：{x['our_ja']}")
        lines.append(f"  译文：{x['our_zh']}")
    lines.append("")
    lines.append("--- 漏句（参考有、我们的时间窗内没有 ASR，最多列 60 条） ---")
    for x in miss_rows[:60]:
        lines.append(f"[{x['start']:.2f}-{x['end']:.2f}] {x['ref_zh']}")
    if lyric_rows:
        lines.append("")
        lines.append("--- OP/ED 歌词低分/CER 高（最多列 20 条） ---")
        for x in sorted(lyric_rows, key=lambda z: (z["cer"] if z["cer"] is not None else 100), reverse=True)[:20]:
            lines.append(f"[{x['start']:.2f}] CER={x['cer']} 相似={x['score']:.1f} {x['cause']}")
            lines.append(f"  参考日：{x['ref_ja']} ｜ 参考中：{x['ref_zh']}")
            lines.append(f"  我们日：{x['our_ja']} ｜ 我们中：{x['our_zh']}")
    txt.write_text("\n".join(lines), encoding="utf-8")
    return summary


def _find_src_for(out_path: Path) -> str | None:
    """从输出旁的同名 .lnk/.mkv/.mp4 找原视频。"""
    stem = out_path.name
    for suf in (".bilingual.ass", ".zh.ass", ".bilingual.srt", ".zh.srt", ".ass", ".srt"):
        if stem.endswith(suf):
            stem = stem[:-len(suf)]
            break
    for ext in (".lnk", ".mkv", ".mp4", ".avi", ".webm"):
        p = out_path.parent / (stem + ext)
        if not p.exists():
            continue
        if ext == ".lnk":
            try:
                import win32com.client
                sc = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(p))
                if str(sc.TargetPath or "").strip():
                    return str(sc.TargetPath)
            except Exception:
                # 某些 Python 没装 pywin32：用系统自带 PowerShell 解析快捷方式目标
                try:
                    env = dict(os.environ, SUBAUTO_LNK=str(p))
                    r = subprocess.run(
                        ["powershell", "-NoProfile", "-Command",
                         "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                         "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:SUBAUTO_LNK); "
                         "Write-Output $s.TargetPath"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace",
                        timeout=10, env=env)
                    tgt = (r.stdout or "").strip().splitlines()[0].strip() if (r.stdout or "").strip() else ""
                    if tgt and os.path.exists(tgt):
                        return tgt
                except Exception:
                    pass
        return str(p)
    return None


def main():
    ap = argparse.ArgumentParser(description="对照字幕组参考评估输出 ASS：CER + 逐句译文相似度 + 覆盖率")
    ap.add_argument("output", help="我们的 .bilingual.ass / .zh.ass")
    ap.add_argument("--ref", default=None, help="参考字幕；不填则按原视频自动选")
    ap.add_argument("--src", default=None, help="原视频路径；不填则尝试同目录同名")
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    out_path = Path(a.output)
    if not out_path.exists():
        print(f"[错误] 输出不存在：{out_path}")
        return 2
    src = a.src or _find_src_for(out_path)
    ref_path = Path(a.ref) if a.ref else None
    if ref_path is None:
        if src:
            refs = SG.detect_bilingual_refs(src)
            if refs:
                ref_path = Path(refs[0]["path"])
        if ref_path is None:
            print("[错误] 找不到参考字幕；请传 --ref")
            return 3
    summary = build_report(out_path, ref_path, label=a.label)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("已生成：")
    print(" ", out_path.with_suffix(".eval.json"))
    print(" ", out_path.with_suffix(".eval.tsv"))
    print(" ", out_path.with_suffix(".eval.txt"))
    return 0


if __name__ == "__main__":
    sys.exit(main())