# -*- coding: utf-8 -*-
"""Cohere 原生段 → 字幕组主对白时间窗 合并器（强强合作：Cohere 文本 + 字幕组精准时轴）。

背景：Cohere 2.0 整集 398 段直接交给 series_glossary 重切/挂参考中文时，
同一句参考对白常对应 Cohere 的 2 段（例：俺たちじゃ無理だ。/ 逃げるぞ。），
结果出现重复字幕（400 段 vs 374 段），且首遍漏句口径被放大（36 句、重识 171s）。

本模块只做一件事：把 Cohere 原生段按“最大时间重叠”归入每一条字幕组主对白时间窗，
同窗多段合并成一句，时间直接用字幕组窗（精准），窗内无字则留空交给 ref_gap_rescue
做真实音频定向重识（绝不抄参考中文冒充日文）。这样：
  - 不改变日文来源（仍为 Cohere 对音频的识别文本）；
  - 每条参考对白最多 1 条字幕，消除重复/碎片；
  - 只对真正缺字的窗做 MOSS+Whisper 重识，省掉误判重识的 100+ 秒。
"""
from __future__ import annotations

import re
import time

_LEAD_PUNCT = re.compile(r"^[「『（(【\[]+")
_TAIL_PUNCT = re.compile(r"[」』）)】\]]+$")
_LEAD_JUNK = re.compile(r"^[、。，,.！？!?…―〜～]+")
_SPACES = re.compile(r"[ \t　]+")


def join_texts(parts: list[dict]) -> str:
    txt = "".join(str(x.get("text", "") or "") for x in sorted(parts, key=lambda z: (float(z.get("start", 0.0)), float(z.get("end", 0.0)))))
    txt = _SPACES.sub(" ", txt).strip()
    txt = _LEAD_PUNCT.sub("", txt)
    txt = _TAIL_PUNCT.sub("", txt).strip()
    txt = _LEAD_JUNK.sub("", txt).strip()
    return txt


def _clean_joined(parts: list[dict]) -> str:
    txt = ""
    for x in sorted(parts, key=lambda z: (float(z.get("start", 0.0)), float(z.get("end", 0.0)))):
        txt += str(x.get("w", "") or "") + str(x.get("punct", "") or "")
    txt = _SPACES.sub(" ", txt).strip()
    txt = _LEAD_PUNCT.sub("", txt)
    txt = _TAIL_PUNCT.sub("", txt).strip()
    txt = _LEAD_JUNK.sub("", txt).strip()
    return txt


def _chars(t: str) -> int:
    return len(re.sub(r"[\s。、，,.!?！？…「」『』（）()]", "", str(t or "")))


def _token_bins(tokens: list[dict], wins: list[tuple[float, float]], shift: float, pad: float):
    bins: list[list[dict]] = [[] for _ in wins]
    unassigned = 0
    n = len(wins)
    for t in tokens:
        s, e = float(t.get("s", 0.0)) + shift, float(t.get("e", 0.0)) + shift
        mid = (s + e) / 2.0
        best = -1
        best_key = None
        for i, (wa, wb) in enumerate(wins):
            if wa <= mid <= wb:
                ov = max(0.0, min(e, wb) - max(s, wa))
                key = (0, -ov)
            else:
                d = wa - mid if mid < wa else mid - wb
                if d > pad:
                    continue
                key = (1, d)
            if best_key is None or key < best_key:
                best_key = key
                best = i
        if best < 0:
            unassigned += 1
        else:
            bins[best].append(t)
    return bins, unassigned


def merge_tokens_to_windows(tokens: list[dict], windows: list[tuple[float, float]], log=None) -> tuple[list[dict], dict]:
    """用 Cohere token 时间戳直接切/并到字幕组主对白窗（推荐；比原生段合并少丢句）。

    Cohere 的 token 时间戳相对字幕组显示时间常整体偏早约 0.25~0.5s；这里用 0~0.8s
    网格自动找最佳平移，使最多参考窗有 >=2 字文本（只用于对时轴，不改文本）。
    同一窗内所有 token 拼成 1 句；不足 2 字的窗留空，让 ref_gap_rescue 用 MOSS+Whisper
    对真实音频定向重识（不抄参考中文/日文）。输出时间 = 字幕组窗口（精准）。
    """
    t0 = time.time()
    wins = [(float(a), float(b)) for a, b in (windows or []) if float(b) > float(a)]
    toks = [t for t in (tokens or []) if str(t.get("w", "") or "").strip()]
    if not wins or not toks:
        return [], {"tokens": len(toks), "windows": len(wins), "empty": len(wins), "ms": 0.0}
    # 只看主对白时间范围附近的 token，减少 OP/ED 干扰、加速网格搜索
    lo, hi = wins[0][0] - 1.5, wins[-1][1] + 1.5
    near = [t for t in toks if lo <= (float(t.get("s", 0.0)) + float(t.get("e", 0.0))) / 2.0 <= hi]
    best = None
    for k in range(0, 17):  # shift 0.00 ~ 0.80 step 0.05
        sh = k * 0.05
        inside = 0
        for t in near:
            mid = (float(t.get("s", 0.0)) + float(t.get("e", 0.0))) / 2.0 + sh
            if any(wa <= mid <= wb for wa, wb in wins):
                inside += 1
        bins, un = _token_bins(near, wins, sh, 0.40)
        good = 0
        chars = 0
        for b in bins:
            txt = _clean_joined(b)
            c = _chars(txt)
            if c >= 2:
                good += 1
                chars += c
        # 首选“token 中心落进参考窗最多”的平移（避免为了凑字数把邻句/间隙 token 拉进来）
        key = (inside, good, chars, -sh)
        if best is None or key > best[0]:
            best = (key, sh, bins, un)
    _, shift, bins, unassigned = best
    merged = []
    empty = short = 0
    for i, b in enumerate(bins):
        txt = _clean_joined(b)
        c = _chars(txt)
        if c < 2:
            if c == 1:
                short += 1
            empty += 1
            continue
        wa, wb = wins[i]
        merged.append({"start": round(wa, 3), "end": round(wb, 3), "text": txt,
                       "ref_key": i + 1, "cohere_tokens": len(b), "ref_line": True})
    stats = {
        "tokens": len(toks), "near_tokens": len(near), "windows": len(wins), "shift_s": round(shift, 2),
        "assigned_tokens": sum(len(b) for b in bins), "unassigned_tokens": unassigned,
        "merged_windows": len(merged), "empty": empty, "short1": short, "multi": sum(1 for b in bins if len(b) > 1 and _chars(_clean_joined(b)) >= 2),
        "ms": round((time.time() - t0) * 1000.0, 1),
    }
    if log:
        log("[Cohere+参考时轴/Token] tokens %d（主对白区间 %d）→ 参考窗 %d：自动平移 %+.2fs，成句 %d，空/过短窗 %d（其中单字 %d，交给定向重识），未归窗 token %d，用时 %.0fms" % (
            stats["tokens"], stats["near_tokens"], stats["windows"], stats["shift_s"], stats["merged_windows"], stats["empty"], stats["short1"], stats["unassigned_tokens"], stats["ms"]))
    return merged, stats


def merge_to_windows(native_segs: list[dict], windows: list[tuple[float, float]], log=None) -> tuple[list[dict], dict]:
    """把 Cohere 原生段按参考主对白时间窗合并。

    返回 (merged_segs, stats)：
      merged_segs 每条对应一个非空参考窗，start/end 用参考窗（精准），text 为合并后的日文 ASR。
      stats: native / windows / assigned / multi / empty / dropped / dropped_tiny / ms
    """
    t0 = time.time()
    wins = [(float(a), float(b)) for a, b in (windows or []) if float(b) > float(a)]
    bins: list[list[dict]] = [[] for _ in wins]
    dropped: list[dict] = []
    dropped_tiny = 0
    for s in native_segs or []:
        a, b = float(s.get("start", 0.0)), float(s.get("end", 0.0))
        if b <= a:
            b = a + 0.25
        dur = b - a
        mid = (a + b) / 2.0
        text = str(s.get("text", "") or "").strip()
        if not text:
            continue
        best = -1
        best_ov = 0.0
        for i, (wa, wb) in enumerate(wins):
            if wb < a or wa > b:
                continue
            ov = min(b, wb) - max(a, wa)
            if ov > best_ov:
                best_ov = ov
                best = i
        if best < 0 or best_ov < 0.05:
            # 最大重叠不足：仅当段中心落在某窗内才收（处理时间戳略偏的短应答）
            for i, (wa, wb) in enumerate(wins):
                if wa <= mid <= wb:
                    best = i
                    best_ov = min(b, wb) - max(a, wa)
                    break
        if best < 0:
            dropped.append({"start": round(a, 3), "end": round(b, 3), "text": text, "why": "no_window"})
            continue
        wa, wb = wins[best]
        inside = (wa - 0.05) <= mid <= (wb + 0.05)
        # 极小尾随语气词（うん/ああ 等）中心在窗外：属于下一句/拟声，丢掉避免把邻句粘进来
        if not inside and _chars(text) <= 2 and dur <= 1.0 and best_ov < 0.5 * dur:
            dropped_tiny += 1
            dropped.append({"start": round(a, 3), "end": round(b, 3), "text": text, "why": "tiny_outside"})
            continue
        bins[best].append(s)

    merged: list[dict] = []
    multi = 0
    empty = 0
    for i, parts in enumerate(bins):
        if not parts:
            empty += 1
            continue
        if len(parts) > 1:
            multi += 1
        txt = join_texts(parts)
        if not txt:
            empty += 1
            continue
        wa, wb = wins[i]
        merged.append({
            "start": round(wa, 3), "end": round(wb, 3), "text": txt,
            "ref_key": i + 1, "cohere_parts": len(parts), "ref_line": True,
        })
    stats = {
        "native": len(native_segs or []), "windows": len(wins),
        "assigned": sum(len(x) for x in bins), "multi": multi, "empty": empty,
        "dropped": len(dropped), "dropped_tiny": dropped_tiny,
        "ms": round((time.time() - t0) * 1000.0, 1),
        "dropped_samples": dropped[:20],
    }
    if log:
        log("[Cohere+参考时轴] 原生 %d 段 → 参考主对白窗 %d：合并多段窗 %d，空窗 %d（将定向重识），丢弃窗外/碎片 %d（其中极小尾随 %d），用时 %.0fms" % (
            stats["native"], stats["windows"], multi, empty, stats["dropped"], dropped_tiny, stats["ms"]))
    return merged, stats