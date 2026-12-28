# -*- coding: utf-8 -*-
"""Galgame / 动态漫画 双通道字幕流水线：画面文字 OCR + 语音 ASR（MOSS 或 C2）。

用法：
  python galgame_combo.py "视频.mp4" --backend moss
  python galgame_combo.py "视频.mp4" --backend cohere
  python galgame_combo.py "视频.mp4" --backend moss --no-translate
  python galgame_combo.py "视频.mp4" --backend cohere --ocr-dir <已有OCR目录> --asr-dir <已有ASR目录>
  python galgame_combo.py "视频.mp4" --backend moss --mode dual   # 双轨对比，不互补择优

模式：
  --mode fuse（默认，已有 22/23 号 BAT）：
    1) OCR：调用 flow_ocr.py --no-translate，拿画面上的日文对话框/旁白（无语音也保留）
    2) ASR：调用 full_moss_series.py 或 full_cohere.py（--no-tr --mo 5），拿语音识别日文
    3) 融合：同一时间窗内 OCR 与 ASR 重叠时比较信息量/长度，选更完整的一边
    4) 翻译：GalTransl（默认 gal37vk / 预设 11），输出简日双语 SRT + ASS
  --mode dual（24/25 号 BAT 与 GUI 双轨对比，双轨同时保留、不比较、不丢弃）：
    1) OCR 原样独立成轨（日文识别 + GalTransl 中文）
    2) ASR 原样独立成轨（MOSS/C2 日文识别 + GalTransl 中文）
    3) 合并为一个 ASS：最多 4 行——顶部 ASR 日文/中文（DefaultTop/Default），底部 OCR 日文/中文（Default2/Default1）；
       每轨都是日文在上、中文在下；中文对照模式只写 2 行中文（ASR 顶部、OCR Default1 底部）。
       OCR 行超过 30 字自动插入 \\N（按用户提供的 PS1 规则）。
    4) 另存 asr/ocr 各自的日文、中文 SRT 和 dual.json 审计。

说明：
  - OCR 优先读取 FlowOCR 的 screen-tracks.json，按事件级过滤「含假名」的日文行，
    这样同屏有中文硬字幕时不会把中文行混进日文原文。
  - fuse 模式保留 source 字段：ocr_only / asr_only / ocr_over_asr / asr_over_ocr，
    并在 <base>.fusion.json / .fusion.txt 中列出每次重叠取舍的依据。
  - 最终字幕按媒体库分类规范写入视频同目录（subtitle_export.py）：
      KoeSub AI翻译[百度飞桨PP-OCRv6识别+MOSS-...识别+翻译模型全名翻译][SRT]\\{简体,繁体,简日双语,繁日双语}\\<视频名>.srt
      ...同模型链[ASS]\\...\\<视频名>.ass
    同时把简体 ASS 复制为视频同目录 <视频名>.ass，方便直接观看。
    双轨模式 ASS 简体/繁体为 4 行双语对比（ASR 顶部 DefaultTop/Default、OCR 底部 Default2/Default1，每轨日文在上中文在下）；
    SRT 与简日/繁日双语以 ASR 语音轨为主（OCR 独立轨仍存工作目录）。
    --outdir 仅存放工作缓存与审计文件（BAT 里为「字幕输出」）。
"""
from __future__ import annotations

import argparse
import hashlib
import difflib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from subtitle_export import (
    wrap_ass_line, write_dual_ass,
    publish_single_track, publish_dual_track,
    OCR_MODEL_LABEL, ASR_MODEL_LABELS, mt_label, make_model_tag,
)

try:
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
except Exception:
    pass

KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
JA_TEXT_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff々〆ヵヶA-Za-z0-9]")
# 仅放「简体中文专用/日文通常不写」的字，避免把日文里的 着/会/里/与/没 误当中文截断
SIMP_ZH_HINTS = set("她们这说时吗为还么发长见样听觉让给关实现话题请谢欢爱头东车门间问闻风险书汉语认识该应该无专业两严个后每你过呢吧嘛")

TITLE_JUNK_RE = re.compile(
    r"(モーションコミック版|モーションアニメ|The\s*Motion\s*Anime|IPPA|Hanime|Google|"
    r"販売|有料配信|違法|アップロード|無断転載|著作権|公式サイト|チャンネル登録|高評価|再生リスト)",
    re.IGNORECASE,
)


def log(msg: str) -> None:
    print(msg, flush=True)


def clean_ocr_text(t: str) -> str:
    t = str(t or "").replace("\r", " ").replace("\n", " ")
    t = re.sub(r"[`^~]+", "", t)
    t = re.sub(r"[ \t\u3000]+", " ", t).strip()
    return t


def meaningful_len(t: str) -> int:
    return len(JA_TEXT_RE.findall(str(t or "")))


NORM_SKIP_RE = re.compile(r"[\s。、，,.!?！？…「」『』（）()・\-—~〜♪♫♡♥\"'“”‘’]")


def _norm_with_map(t: str):
    chars, idx = [], []
    for i, ch in enumerate(str(t or "").replace("\\N", " ").replace("\n", " ")):
        if NORM_SKIP_RE.match(ch):
            continue
        chars.append(ch.lower())
        idx.append(i)
    return "".join(chars), idx


def norm_compare(t: str) -> str:
    return _norm_with_map(t)[0]


def _correct_asr_with_overlay(asr_text: str, ov_text: str):
    """用高置信画面短标题片段纠正 ASR-only 里的同音/错字（如 落ち→堕ち）。"""
    an, amap = _norm_with_map(asr_text)
    on = norm_compare(ov_text)
    if len(on) < 3 or len(an) < len(on):
        return None
    best_sim, best_k = 0.0, 0
    for k in range(0, len(an) - len(on) + 1):
        sim = difflib.SequenceMatcher(None, an[k:k + len(on)], on).ratio()
        if sim > best_sim:
            best_sim, best_k = sim, k
    if best_sim < 0.65:
        return None
    s = amap[best_k]
    e = amap[best_k + len(on) - 1] + 1
    new = asr_text[:s] + ov_text + asr_text[e:]
    return new if new != asr_text else None


def split_mixed_ocr(t: str) -> str:
    """OCR 把日文原文和中文硬字幕识别成同一行时，截出前面的日文部分。"""
    t = clean_ocr_text(t)
    if not KANA_RE.search(t):
        return t
    first_hint = None
    for i, ch in enumerate(t):
        if i >= 3 and ch in SIMP_ZH_HINTS:
            first_hint = i
            break
    if first_hint is None:
        return t
    prefix = t[:first_hint]
    last_kana = None
    for i, ch in enumerate(prefix):
        if KANA_RE.match(ch):
            last_kana = i
    if last_kana is None or last_kana < 2:
        return t
    cut = last_kana + 1
    while cut < len(prefix) and prefix[cut] in "」』）)!！？…。、":
        cut += 1
    out = prefix[:cut].strip()
    return out if out else t


def is_ocr_junk(t: str) -> bool:
    t = str(t or "").strip()
    if not t:
        return True
    if TITLE_JUNK_RE.search(t):
        return True
    if not KANA_RE.search(t):
        return True
    if meaningful_len(t) < 2:
        return True
    if re.fullmatch(r"[\s「」『』（）()\[\]【】<>《》!！?？.。、,，…・\-—~〜♪♫♡♥`^\"'“”‘’]+", t):
        return True
    return False


def parse_srt(path: Path):
    raw = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    out = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = [x.strip() for x in block.split("\n") if x.strip() != ""]
        if len(lines) < 2:
            continue
        ti = None
        for i, ln in enumerate(lines):
            if "-->" in ln:
                ti = i
                break
        if ti is None:
            continue
        m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", lines[ti].replace(" ", ""))
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        st = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
        en = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
        txt = " ".join(lines[ti + 1:]).replace("\\N", " ").strip()
        if txt and en > st:
            out.append({"start": round(st, 3), "end": round(en, 3), "text": txt})
    return out


def _dedupe_ocr(items):
    items = sorted(items, key=lambda x: (x["start"], -(x["end"] - x["start"]), -x.get("conf", 0.0)))
    kept = []
    for it in items:
        dup = False
        for k in kept:
            ov = min(it["end"], k["end"]) - max(it["start"], k["start"])
            if ov <= 0:
                continue
            shorter = max(0.05, min(it["end"] - it["start"], k["end"] - k["start"]))
            if ov / shorter >= 0.45:
                a, b = norm_compare(it["text"]), norm_compare(k["text"])
                if a and b and difflib.SequenceMatcher(None, a, b).ratio() >= 0.72:
                    dup = True
                    break
        if not dup:
            kept.append(it)
    return kept


def load_ocr_segments(ocr_dir: Path, stem: str):
    # 优先用 flow_ocr.py 导出的主轨 SRT：它已把逐字打字机/换行重建为完整台词；
    # 原始 screen-tracks 里的单帧事件常是未打完的半句，只作 SRT 缺失时的兜底。
    items = []
    for cand in (ocr_dir / f"{stem}.ja.srt", ocr_dir / f"{stem}.srt"):
        if cand.exists() and cand.stat().st_size > 0:
            for s in parse_srt(cand):
                txt = split_mixed_ocr(s["text"])
                if not is_ocr_junk(txt):
                    items.append({"start": s["start"], "end": s["end"], "text": txt,
                                  "conf": 0.85, "track": "srt"})
            if items:
                break
    if not items:
        raw = ocr_dir / "_raw" / "screen-tracks.json"
        if raw.exists():
            try:
                data = json.loads(raw.read_text(encoding="utf-8"))
                events = {e.get("id"): e for e in data.get("events", []) if isinstance(e, dict)}
                for tr in data.get("tracks", []):
                    tid = tr.get("id"); label = tr.get("label")
                    if tid == "main":
                        continue  # main 是合并轨，避免与 region 轨重复
                    for cue in tr.get("cues", []) or []:
                        evs = [events.get(i) for i in (cue.get("events") or []) if i in events]
                        cands = []
                        for e in evs:
                            txt = split_mixed_ocr(e.get("text", ""))
                            if is_ocr_junk(txt):
                                continue
                            score = meaningful_len(txt) + (0.4 if float(e.get("conf", 0) or 0) >= 0.9 else 0.0)
                            cands.append((score, txt, e))
                        if not cands:
                            continue
                        _, txt, e = max(cands, key=lambda x: x[0])
                        try:
                            st = float(cue.get("t_start", 0)) / 1e6
                            en = float(cue.get("t_end", 0)) / 1e6
                        except Exception:
                            continue
                        if en <= st or en - st < 0.15:
                            continue
                        items.append({
                            "start": round(st, 3), "end": round(en, 3), "text": txt,
                            "conf": float(e.get("conf", 0) or 0), "track": tid, "label": label,
                        })
            except Exception as exc:
                log(f"[融合] 读取 OCR tracks 失败：{exc}")
    items = _dedupe_ocr(items)
    items.sort(key=lambda x: (x["start"], x["end"]))
    merged = []
    for it in items:
        if merged:
            p = merged[-1]
            if norm_compare(p["text"]) == norm_compare(it["text"]) and it["start"] - p["end"] <= 0.65:
                p["end"] = max(p["end"], it["end"])
                continue
        merged.append(it)
    return merged


def load_ocr_overlays(ocr_dir: Path):
    """读取未进入主轨 SRT 的高置信画面文字（片名/说明/标题等），用于纠正 ASR-only 句。"""
    raw = ocr_dir / "_raw" / "screen-tracks.json"
    out = []
    if not raw.exists():
        return out
    try:
        data = json.loads(raw.read_text(encoding="utf-8"))
        for e in data.get("events", []) or []:
            txt = clean_ocr_text(e.get("text", ""))
            if not txt or not KANA_RE.search(txt):
                continue
            if TITLE_JUNK_RE.search(txt) or "WARNING" in txt.upper() or "IPPA" in txt.upper():
                continue
            if meaningful_len(txt) < 3:
                continue
            if re.search(r"犯罪行為|法律により|マネしないで|違法|アップロード|販売", txt):
                continue
            try:
                st = float(e.get("t_start", 0)) / 1e6
                en = float(e.get("t_end", 0)) / 1e6
            except Exception:
                continue
            if en <= st:
                continue
            out.append({"start": round(st, 3), "end": round(en, 3), "text": txt,
                        "conf": float(e.get("conf", 0) or 0), "region": e.get("region")})
    except Exception as exc:
        log(f"[融合] 读取 OCR overlay 失败：{exc}")
    # 按文本/时间粗去重
    uniq = []
    for it in sorted(out, key=lambda x: (x["start"], -x["conf"])):
        if any(abs(it["start"] - k["start"]) < 1.0 and norm_compare(it["text"]) == norm_compare(k["text"]) for k in uniq):
            continue
        uniq.append(it)
    return uniq


def load_asr_segments(asr_dir: Path, stem: str, allow_fallback: bool = False):
    cands = [asr_dir / f"{stem}.ja.srt", asr_dir / f"{stem}.srt"]
    if allow_fallback:
        cands += sorted(asr_dir.glob("*.ja.srt")) + sorted(asr_dir.glob("*.srt"))
    path = next((p for p in cands if p.exists() and p.stat().st_size > 0), None)
    if path is None:
        return [], None
    out = []
    for s in parse_srt(path):
        txt = re.sub(r"\s+", " ", s["text"]).strip()
        if txt and meaningful_len(txt) >= 1:
            out.append({"start": s["start"], "end": s["end"], "text": txt})
    return out, path


def _merge_asr_fragments(segs):
    """C2 会把一句切成碎片；只对无标点结尾、间隔很小的连续 ASR-only 片段做合并。"""
    if not segs:
        return []
    segs = sorted(segs, key=lambda x: x["start"])
    out = [dict(segs[0])]
    for s in segs[1:]:
        p = out[-1]
        gap = s["start"] - p["end"]
        if (gap <= 0.45 and not re.search(r"[。！？!?」』]$", p["text"].strip())
                and meaningful_len(p["text"]) + meaningful_len(s["text"]) <= 60
                and s["end"] - p["start"] <= 9.0):
            p["text"] = p["text"].rstrip() + s["text"].lstrip()
            p["end"] = s["end"]
        else:
            out.append(dict(s))
    return out


def fuse_segments(ocr, asr, backend: str, overlays=None):
    """融合：OCR 独有全保留；ASR 独有保留；时间重叠时选信息更完整的一边。"""
    overlays = overlays or []
    ocr = [dict(x) for x in sorted(ocr, key=lambda x: x["start"])]
    asr = [dict(x) for x in sorted(asr, key=lambda x: x["start"])]
    groups = [[] for _ in ocr]
    consumed = set()
    for j, a in enumerate(asr):
        adur = max(0.05, a["end"] - a["start"])
        best_i, best_ov = None, 0.0
        for i, o in enumerate(ocr):
            if o["end"] <= a["start"] or a["end"] <= o["start"]:
                continue
            ov = min(o["end"], a["end"]) - max(o["start"], a["start"])
            if ov > best_ov:
                best_i, best_ov = i, ov
        if best_i is not None:
            odur = max(0.05, ocr[best_i]["end"] - ocr[best_i]["start"])
            ratio = best_ov / adur
            if ratio >= 0.35 or best_ov / min(adur, odur) >= 0.45:
                groups[best_i].append(j)
                consumed.add(j)

    audit = []
    fused = []
    for i, o in enumerate(ocr):
        g = groups[i]
        a_txts = [asr[j]["text"] for j in g]
        a_join = " ".join(a_txts).strip()
        a_span = None
        if g:
            a_span = (min(asr[j]["start"] for j in g), max(asr[j]["end"] for j in g))
        if not g:
            item = dict(o)
            item["source"] = "ocr_only"
            fused.append(item)
            audit.append({"start": o["start"], "end": o["end"], "winner": "ocr_only",
                          "ocr": o["text"], "asr": "", "reason": "ASR 无重叠：保留画面文字"})
            continue

        o_n, a_n = norm_compare(o["text"]), norm_compare(a_join)
        lo, la = len(o_n), len(a_n)
        sim = difflib.SequenceMatcher(None, o_n, a_n).ratio() if (o_n and a_n) else 0.0
        if o_n and a_n and (o_n in a_n or a_n in o_n):
            contained = True
        else:
            contained = False

        if lo >= la * 0.85 and (sim >= 0.45 or contained):
            winner = "ocr"
            reason = f"重叠：OCR {lo} 字 ≥ ASR {la} 字×0.85，相似 {sim:.2f}，取更全的 OCR"
        elif la > lo * 1.15 and sim >= 0.45:
            winner = "asr"
            reason = f"重叠：ASR {la} 字 > OCR {lo} 字×1.15，相似 {sim:.2f}，取更全的 ASR"
        elif sim < 0.45:
            if la > lo * 1.10:
                winner, reason = "asr", f"重叠：内容差异大(相似 {sim:.2f})，ASR 更长 {la}>{lo}，取 ASR"
            else:
                winner, reason = "ocr", f"重叠：内容差异大(相似 {sim:.2f})，OCR {lo}≥ASR {la}，取 OCR"
        else:
            winner = "ocr"
            reason = f"重叠：长度接近(OCR {lo}/ASR {la})，相似 {sim:.2f}，默认取画面 OCR"

        if winner == "ocr":
            item = dict(o)
            item["source"] = "ocr_over_asr"
            item["dropped_asr"] = a_txts
            item["start"], item["end"] = o["start"], o["end"]
            fused.append(item)
            audit.append({"start": o["start"], "end": o["end"], "winner": "ocr_over_asr",
                          "ocr": o["text"], "asr": a_join, "reason": reason})
        else:
            st = min(o["start"], a_span[0])
            en = max(o["end"], a_span[1])
            item = {"start": round(st, 3), "end": round(en, 3), "text": a_join,
                    "conf": 0.0, "source": "asr_over_ocr", "dropped_ocr": o["text"]}
            fused.append(item)
            audit.append({"start": round(st, 3), "end": round(en, 3), "winner": "asr_over_ocr",
                          "ocr": o["text"], "asr": a_join, "reason": reason})

    asr_only = []
    for j, a in enumerate(asr):
        if j in consumed:
            continue
        t = a["text"].strip()
        if not t or not JA_TEXT_RE.search(t):
            continue
        if TITLE_JUNK_RE.search(t):
            continue
        asr_only.append({"start": a["start"], "end": a["end"], "text": t, "source": "asr_only"})
    if backend == "cohere":
        asr_only = _merge_asr_fragments(asr_only)
    used_overlay = set()
    for a in asr_only:
        # 没进主轨 SRT 的片名/标题屏 OCR 也参与：与 ASR-only 高相似时用画面文字纠正语音错字
        a_n = norm_compare(a["text"])
        best = None
        for oi, ov in enumerate(overlays):
            if oi in used_overlay:
                continue
            inter = min(a["end"], ov["end"]) - max(a["start"], ov["start"])
            if inter <= 0.25:
                continue
            o_n = norm_compare(ov["text"])
            if not a_n or not o_n:
                continue
            sim = difflib.SequenceMatcher(None, o_n, a_n).ratio()
            if sim >= 0.55 and len(o_n) >= len(a_n) * 0.55:
                if best is None or sim > best[0]:
                    best = (sim, oi, ov)
        if best is not None:
            sim, oi, ov = best
            used_overlay.add(oi)
            orig = a["text"]
            a["text"] = ov["text"]
            a["source"] = "ocr_overlay_over_asr"
            a["asr_orig"] = orig
            fused.append(a)
            audit.append({"start": a["start"], "end": a["end"], "winner": "ocr_overlay_over_asr",
                          "ocr": ov["text"], "asr": orig,
                          "reason": f"标题/非主轨画面 OCR 与 ASR 重叠，相似 {sim:.2f}，取更可靠的画面文字"})
            continue
        # 整句相似不够高时，允许用画面短标题片段做局部错字校正
        fix_best = None
        for oi, ov in enumerate(overlays):
            if oi in used_overlay:
                continue
            inter = min(a["end"], ov["end"]) - max(a["start"], ov["start"])
            if inter <= 0.25:
                continue
            fixed = _correct_asr_with_overlay(a["text"], ov["text"])
            if fixed:
                o_n = norm_compare(ov["text"])
                sim = difflib.SequenceMatcher(None, o_n, norm_compare(a["text"])[:len(o_n)]).ratio()
                if fix_best is None or len(o_n) > fix_best[0]:
                    fix_best = (len(o_n), oi, ov, fixed)
        if fix_best is not None:
            _, oi, ov, fixed = fix_best
            used_overlay.add(oi)
            orig = a["text"]
            a["text"] = fixed
            a["source"] = "ocr_overlay_fix"
            a["asr_orig"] = orig
            fused.append(a)
            audit.append({"start": a["start"], "end": a["end"], "winner": "ocr_overlay_fix",
                          "ocr": ov["text"], "asr": orig,
                          "reason": f"标题/非主轨画面 OCR 局部校正 ASR：{orig} → {fixed}"})
            continue
        a["source"] = "asr_only"
        fused.append(a)
        audit.append({"start": a["start"], "end": a["end"], "winner": "asr_only",
                      "ocr": "", "asr": a["text"], "reason": "OCR 无对应文字：保留语音"})

    fused.sort(key=lambda x: (x["start"], x["end"]))
    # 收口重叠：保留先出现的句子，轻微重叠取中点；差太远的重叠也截短到不重叠
    clean = []
    for it in fused:
        if not it.get("text"):
            continue
        if clean:
            p = clean[-1]
            if it["start"] < p["end"]:
                ov = p["end"] - it["start"]
                if ov > 0 and p["end"] - p["start"] > 0.8 and it["end"] - it["start"] > 0.8:
                    mid = (p["end"] + it["start"]) / 2.0
                    p["end"] = round(mid, 3)
                    it["start"] = round(mid + 0.01, 3)
        if it["end"] - it["start"] < 0.12:
            continue
        clean.append(it)
    return clean, audit


def _load_series_terms_for(video: Path):
    """翻译前加载当前番剧术语（与 flow_ocr/full_moss 一致）；失败不阻塞。"""
    try:
        vdir = str(HERE / "vocab")
        if vdir not in sys.path:
            sys.path.insert(0, vdir)
        import series_terms
        series_terms.load_for_source(str(video))
    except Exception as exc:
        log(f"[词库] 跳过（{exc}）")


def _translate_track(name, segs, tr, batch, S, cc=None):
    if not segs:
        return []
    log(f"      {name} 翻译 {len(segs)} 句 …")
    zh = S.translate_segs(segs, tr, batch=batch)
    out = []
    for i, z in enumerate(zh):
        z["start"], z["end"] = segs[i]["start"], segs[i]["end"]
        z["text"] = S.respace_zh(z.get("text") or "")
        if cc is not None:
            z["text"] = cc.convert(z.get("text") or "")
        out.append(z)
    return out


def _run(cmd, what):
    log(f"\n[融合] {what}：{' '.join(str(x) for x in cmd)}")
    t0 = time.time()
    env = dict(os.environ)
    env["SUBAUTO_TS"] = "0"      # 内部缓存/临时识别文件不套时间戳，最终成品由 base 统一加
    rc = subprocess.call([str(x) for x in cmd], cwd=str(ROOT), env=env)
    if rc != 0:
        raise RuntimeError(f"{what} 失败，退出码 {rc}")
    log(f"[融合] {what} 完成 {time.time() - t0:.1f}s")


def _find_asr_srt(asr_dir: Path, stem: str, allow_fallback: bool = False):
    for p in (asr_dir / f"{stem}.ja.srt", asr_dir / f"{stem}.srt"):
        if p.exists() and p.stat().st_size > 0:
            return p
    if allow_fallback:
        cands = sorted(asr_dir.glob("*.srt"), key=lambda p: p.stat().st_mtime, reverse=True)
        if cands:
            return cands[0]
    return None


def _catalog_model_tag(a):
    return make_model_tag(
        ocr=OCR_MODEL_LABEL,
        asr=ASR_MODEL_LABELS.get("moss" if a.backend == "moss" else "cohere"),
        mt=mt_label(a.mt),
    )


def _asr_model_tag(a):
    """纯 ASR 分类标签（不写 OCR）：MOSS/Cohere 识别 + 翻译模型。"""
    return make_model_tag(
        asr=ASR_MODEL_LABELS.get("moss" if a.backend == "moss" else "cohere"),
        mt=mt_label(a.mt),
    )


def _run_dual_mode(video, outdir, base, ocr_dir, asr_dir, ocr_segs, asr_segs, a, t_all):
    """双轨模式：OCR 与 ASR 各自独立翻译并同时写入一个 ASS，不做互补择优。"""
    engine = "MOSS精修" if a.backend == "moss" else "C2 (Cohere2.0)"
    layout = str(getattr(a, "dual_layout", "auto") or "auto").strip().lower()
    if a.no_translate or layout == "source":
        translated = False
        layout = "source"
    else:
        translated = True
        if layout not in ("bi", "zh", "zh_bottom"):
            layout = "bi"
    layout_label = {
        "bi": "双语四行（每轨日文在上、中文在下）",
        "zh": "中文对照两行（ASR 顶部、OCR 底部）",
        "zh_bottom": "中文对照两行（底部：Default=ASR、Default1=OCR）",
        "source": "原文两行（不翻译）",
    }[layout]
    log(f"[3/4] 双轨模式：不互补、不择优；OCR {len(ocr_segs)} 句 + {engine} {len(asr_segs)} 句 全部保留")
    log(f"      排版 = {layout_label}；顶部 ASR 日文/中文（DefaultTop/Default），"
        f"底部 OCR 日文/中文（Default2/Default1，沿用原样式）；"
        f"OCR 超长按 {a.linebreak} 字自动换行")

    if not translated:
        log("[4/4] 已跳过翻译（--no-translate / --dual-layout source），双轨输出日文原文")
        asr_final = [dict(x) for x in asr_segs]
        ocr_final = [dict(x) for x in ocr_segs]
        import sub as S
    else:
        log(f"[4/4] GalTransl 翻译（{a.mt} / 预设 {a.preset} / 批量 {a.batch}）；OCR、ASR 分别独立翻译")
        t_tr = time.time()
        _load_series_terms_for(video)
        try:
            import style_memory as SM
            dom = SM.detect_domain(str(video), str(outdir))
            SM.set_active_domain(dom)
        except Exception:
            dom = "normal"
        import sub as S
        cc = None
        try:
            import opencc
            cc = opencc.OpenCC("t2s")
        except Exception:
            cc = None
        tr = S.Translator(a.mt, preset=a.preset)
        try:
            asr_final = _translate_track(engine, asr_segs, tr, a.batch, S, cc)
            ocr_final = _translate_track("OCR画面文字", ocr_segs, tr, a.batch, S, cc)
        finally:
            try:
                tr.close()
            except Exception:
                pass
        log(f"[4/4] 双轨翻译完成 {time.time() - t_tr:.1f}s")

    ass_path = Path(str(base) + ".bilingual.ass")
    n_events = write_dual_ass(asr_final, ocr_final, ass_path, title=base.name + ".dual",
                              ocr_max_len=a.linebreak,
                              asr_ja=asr_segs, ocr_ja=ocr_segs, layout=layout)
    S.write_srt(asr_segs, Path(str(base) + ".asr.ja.srt"))
    S.write_srt(ocr_segs, Path(str(base) + ".ocr.ja.srt"))
    if translated:
        S.write_srt(asr_final, Path(str(base) + ".asr.zh.srt"))
        S.write_srt(ocr_final, Path(str(base) + ".ocr.zh.srt"))
    meta = {
        "video": str(video), "mode": "dual", "backend": a.backend, "engine": engine,
        "dual_layout": layout,
        "ocr_count": len(ocr_segs), "asr_count": len(asr_segs),
        "dialogue_count": n_events, "translated": translated,
        "styles": {
            "ASR 日文": "DefaultTop（顶部第一行，原样式）",
            "ASR 中文": "Default + 行内 \\an8（顶部第二行，原样式仅顶部对齐）",
            "OCR 日文": "Default2（底部倒数第二行，原样式）",
            "OCR 中文": "Default1（底部最下，用户原有粉色/描边样式）",
        },
        "ocr_linebreak_max_chars": a.linebreak,
        "ass": str(ass_path),
        "ocr_segments": [{"i": i + 1, "start": x["start"], "end": x["end"], "text": x["text"]}
                         for i, x in enumerate(ocr_final)],
        "asr_segments": [{"i": i + 1, "start": x["start"], "end": x["end"], "text": x["text"]}
                         for i, x in enumerate(asr_final)],
    }
    Path(str(base) + ".dual.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                             encoding="utf-8")
    log(f"[3/4] 双轨合并完成：{n_events} 条 Dialogue（layout={layout}，ASR {len(asr_segs)} 句，OCR {len(ocr_segs)} 句）")
    if translated:
        publish_dual_track(video, asr_final, ocr_final, asr_segs,
                           ocr_ja=ocr_segs, ocr_max_len=a.linebreak, layout=layout, log_fn=log,
                           model_tag=_catalog_model_tag(a),
                           asr_model_tag=_asr_model_tag(a))
    else:
        log("[分类输出] --no-translate / 原文模式未翻译，跳过 KoeSub AI翻译[模型][SRT]/[ASS] 分类目录")
    log(f"[4/4] 完成；总耗时 {time.time() - t_all:.1f}s")
    log("工作/审计产物：")
    suffixes = [".bilingual.ass", ".asr.ja.srt", ".ocr.ja.srt"]
    if translated:
        suffixes += [".asr.zh.srt", ".ocr.zh.srt"]
    suffixes.append(".dual.json")
    for suf in suffixes:
        log(f"  {base}{suf}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Galgame OCR + ASR 字幕（融合 / 双轨对比）")
    ap.add_argument("video")
    try:
        import settings as _CFG
        _def_mt, _def_preset, _def_batch = _CFG.default("translate_model", "gal37vk"), str(_CFG.default("translate_preset", "11")), int(_CFG.default("batch", 6))
        _def_backend = _CFG.default("asr_engine", "moss")
        if _def_backend not in ("moss", "cohere"):
            _def_backend = "moss"
    except Exception:
        _def_mt, _def_preset, _def_batch, _def_backend = "gal37vk", "11", 6, "moss"
    ap.add_argument("--backend", choices=["moss", "cohere"], default=_def_backend, help="语音引擎：moss=MOSS精修，cohere=C2")
    ap.add_argument("--mode", choices=["fuse", "dual"], default="fuse",
                    help="fuse=原有重叠择优单轨(默认)；dual=双轨同时保留（ASR 顶部 / OCR 底部，沿用原样式）")
    ap.add_argument("--dual-track", "--dual", dest="dual_track", action="store_true",
                    help="等价于 --mode dual")
    ap.add_argument("--dual-layout", choices=["auto", "bi", "zh", "zh_bottom", "source"], default="auto",
                    help="dual 排版：auto/bi=最多四行(每轨日文在上中文在下)；zh=中文对照两行(OCR 中文 Default1 在底)；source=原文两行不翻译")
    ap.add_argument("--linebreak", type=int, default=30,
                    help="dual 模式 OCR 轨每行最大字数（默认 30；0=不换行）")
    ap.add_argument("--outdir", default="", help="输出目录（默认 视频同目录）")
    ap.add_argument("--ocr-dir", default="", help="复用已有 OCR 目录（跳过 flow_ocr）")
    ap.add_argument("--asr-dir", default="", help="复用已有 ASR 目录（跳过 full_moss/full_cohere）")
    ap.add_argument("--mt", default=_def_mt)
    ap.add_argument("--preset", default=_def_preset)
    ap.add_argument("--batch", type=int, default=_def_batch)
    ap.add_argument("--no-translate", action="store_true")
    ap.add_argument("--fresh", action="store_true", help="强制重跑 OCR/ASR，不复用 _work 目录")
    ap.add_argument("--tag", default="", help="输出文件名后缀（默认 ocr_moss / ocr_c2；dual 模式加 _dual）")
    a = ap.parse_args(argv)
    dual_mode = (a.mode == "dual") or bool(a.dual_track)

    video = Path(a.video).expanduser().resolve()
    if not video.exists():
        log(f"[融合] 找不到视频：{video}")
        return 2
    stem = video.stem
    outdir = Path(a.outdir).expanduser().resolve() if a.outdir else video.parent
    outdir.mkdir(parents=True, exist_ok=True)
    if a.tag.strip():
        tag = a.tag.strip()
    elif dual_mode:
        tag = "ocr_moss_dual" if a.backend == "moss" else "ocr_c2_dual"
    else:
        tag = "ocr_moss" if a.backend == "moss" else "ocr_c2"
    # 缓存必须按「视频身份」隔离：同名 1.mp4 / 换素材后不能复用别的视频的 OCR/ASR 结果
    try:
        st = video.stat()
        fp_src = f"{video}|{st.st_size}|{st.st_mtime_ns}"
    except OSError:
        fp_src = str(video)
    fp = hashlib.sha1(fp_src.encode("utf-8", "replace")).hexdigest()[:12]
    work = outdir / f"_work_{tag}" / f"{stem}__{fp}"
    ocr_dir = Path(a.ocr_dir).expanduser().resolve() if a.ocr_dir else (work / "ocr")
    asr_dir = Path(a.asr_dir).expanduser().resolve() if a.asr_dir else (work / "asr")
    ocr_dir.mkdir(parents=True, exist_ok=True)
    asr_dir.mkdir(parents=True, exist_ok=True)

    t_all = time.time()
    engine_name = "MOSS" if a.backend == "moss" else "C2 (Cohere2.0)"
    log("=" * 66)
    log(f"Galgame 双通道（{'双轨对比，不互补' if dual_mode else '融合择优'}）：OCR + {engine_name}")
    log(f"视频：{video.name}")
    log(f"输出：{outdir}")
    log("=" * 66)

    # 1) OCR（画面文字，不翻译）
    ocr_srt = ocr_dir / f"{stem}.ja.srt"
    ocr_raw = ocr_dir / "_raw" / "screen-tracks.json"
    if a.ocr_dir or (not a.fresh and ocr_srt.exists()):
        log("[1/4] OCR：复用已有结果")
    else:
        _run([sys.executable, HERE / "flow_ocr.py", video, "--no-translate", "--outdir", ocr_dir], "OCR 识别")
    ocr_segs = load_ocr_segments(ocr_dir, stem)
    log(f"[1/4] OCR 画面文字：{len(ocr_segs)} 句（过滤片名/水印/中文硬字幕）")

    # 2) ASR（仅日文，不翻译）
    asr_srt = _find_asr_srt(asr_dir, stem, allow_fallback=bool(a.asr_dir))
    if a.asr_dir or (not a.fresh and asr_srt is not None):
        log("[2/4] ASR：复用已有结果")
    else:
        if not a.asr_dir:
            # 缓存按当前视频精确匹配；缺失时清掉同目录其他视频残留的同名查找结果，避免串片
            asr_srt = None
        runner = "full_moss_series.py" if a.backend == "moss" else "full_cohere.py"
        _run([sys.executable, HERE / runner, video, "--mt", a.mt, "--preset", str(a.preset),
              "--mo", "5", "--fmt", "srt", "--no-tr", "--outdir", asr_dir, "--flat"],
             f"{'MOSS' if a.backend == 'moss' else 'C2'} 语音识别")
    asr_segs, asr_path = load_asr_segments(asr_dir, stem, allow_fallback=bool(a.asr_dir))
    log(f"[2/4] ASR 语音识别：{len(asr_segs)} 句" + (f"（{asr_path.name}）" if asr_path else "（无结果）"))

    try:
        from out_ts import file_suffix as _ts_suffix
    except Exception:
        def _ts_suffix(): return ""
    base = outdir / f"{stem}{_ts_suffix()}.{tag}"
    if dual_mode:
        return _run_dual_mode(video, outdir, base, ocr_dir, asr_dir,
                              ocr_segs, asr_segs, a, t_all)

    # 3) 融合
    overlays = load_ocr_overlays(ocr_dir)
    fused, audit = fuse_segments(ocr_segs, asr_segs, a.backend, overlays=overlays)
    counts = {}
    for x in fused:
        counts[x.get("source", "?")] = counts.get(x.get("source", "?"), 0) + 1
    log(f"[3/4] 融合完成：{len(fused)} 句  {counts}")
    log("      重叠取舍明细：")
    for i, x in enumerate(audit, 1):
        if x["winner"] in ("ocr_over_asr", "asr_over_ocr", "ocr_overlay_over_asr", "ocr_overlay_fix"):
            log(f"       #{i:02d} [{x['winner']}] {x['reason']}")
            log(f"           OCR: {x['ocr'][:70]}")
            log(f"           ASR: {x['asr'][:70]}")

    # 写日文与审计
    def ts_srt(t):
        ms = int(round(float(t) * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    ja_lines = []
    for i, s in enumerate(fused, 1):
        ja_lines.append(f"{i}\n{ts_srt(s['start'])} --> {ts_srt(s['end'])}\n{s['text']}\n")
    Path(str(base) + ".ja.srt").write_text("\n".join(ja_lines) + "\n", encoding="utf-8-sig")
    fusion_meta = {
        "video": str(video), "backend": a.backend, "ocr_count": len(ocr_segs), "asr_count": len(asr_segs),
        "fused_count": len(fused), "counts": counts,
        "segments": [{"i": i + 1, "start": s["start"], "end": s["end"], "text": s["text"],
                      "source": s.get("source")} for i, s in enumerate(fused)],
        "overlap_audit": audit,
    }
    Path(str(base) + ".fusion.json").write_text(json.dumps(fusion_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    rep = [f"Galgame 双通道融合报告  引擎={'MOSS' if a.backend == 'moss' else 'C2'}",
           f"OCR {len(ocr_segs)} 句 / ASR {len(asr_segs)} 句 → 融合 {len(fused)} 句  {counts}", ""]
    for i, s in enumerate(fused, 1):
        rep.append(f"[{i:02d}] {ts_srt(s['start'])} --> {ts_srt(s['end'])}  [{s.get('source')}]  {s['text']}")
    rep.append("\n--- 重叠取舍明细 ---")
    for i, x in enumerate(audit, 1):
        if x["winner"] in ("ocr_over_asr", "asr_over_ocr", "ocr_overlay_over_asr", "ocr_overlay_fix"):
            rep.append(f"#{i:02d} {x['winner']}  {x['reason']}\n  OCR: {x['ocr']}\n  ASR: {x['asr']}")
    Path(str(base) + ".fusion.txt").write_text("\n".join(rep) + "\n", encoding="utf-8")

    # 4) 翻译 + 输出
    if a.no_translate:
        log("[4/4] 已跳过翻译（--no-translate）")
        log(f"产物：{base}.ja.srt / .fusion.json / .fusion.txt")
        return 0

    log(f"[4/4] GalTransl 翻译（{a.mt} / 预设 {a.preset} / 批量 {a.batch}）")
    t_tr = time.time()
    _load_series_terms_for(video)
    try:
        import style_memory as SM
        dom = SM.detect_domain(str(video), str(outdir))
        SM.set_active_domain(dom)
    except Exception:
        dom = "normal"
    import sub as S
    tr = S.Translator(a.mt, preset=a.preset)
    try:
        zh = S.translate_segs(fused, tr, batch=a.batch)
        for i, z in enumerate(zh):
            z["start"], z["end"] = fused[i]["start"], fused[i]["end"]
            z["text"] = S.respace_zh(z.get("text") or "")
        # 中文文件用 t2s 规范，避免模型偶发繁体混入
        try:
            import opencc
            cc = opencc.OpenCC("t2s")
            for z in zh:
                z["text"] = cc.convert(z.get("text") or "")
        except Exception:
            pass
    finally:
        try:
            tr.close()
        except Exception:
            pass
    # write_ass / write_srt 第一参数是中文主字幕，bilingual 是日文原句（Default=中文，JA=日文）
    S.write_srt(zh, Path(str(base) + ".zh.srt"))
    S.write_srt(zh, Path(str(base) + ".bilingual.srt"), bilingual=fused)
    S.write_ass(zh, Path(str(base) + ".bilingual.ass"), bilingual=fused)
    publish_single_track(video, zh, fused, log_fn=log, model_tag=_catalog_model_tag(a))
    log(f"[4/4] 翻译完成 {time.time() - t_tr:.1f}s；总耗时 {time.time() - t_all:.1f}s")
    log("工作/审计产物：")
    for suf in (".bilingual.ass", ".bilingual.srt", ".ja.srt", ".zh.srt", ".fusion.json", ".fusion.txt"):
        log(f"  {base}{suf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())