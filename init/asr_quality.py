# -*- coding: utf-8 -*-
"""ASR 质量门：首遍 MOSS 之后判断哪些片段需要升级（BS/多窗/二遍），其余直接走快通道。

设计原则：
  - 只做“可疑才升级”，不为了跑而跑；
  - 所有阈值可通过环境变量覆盖，便于按测试集数据调参；
  - 不依赖外部字幕/歌词，只看时间轴、文本结构、MOSS 退化标记。
"""
from __future__ import annotations

import os
import re


def _norm(s: str) -> str:
    return re.sub(r"[\s。、，,.!?！？…〜～\-「」『』（）()\[\]\"']", "", s or "")


def analyze(segs, dur, *, degenerate=False, retry_from=None, song=False,
            audio_active_tail=None, log=print):
    """返回 dict：ok / reasons / need_tail / retry_from / stats。

    audio_active_tail: 可选，外部（如 BS 人声轨/RMS）算出的“末尾仍有人声”的秒数；
    首遍没 BS 时通常不传，靠退化标记与文本结构判断。
    """
    segs = list(segs or [])
    dur = float(dur or 0.0)
    reasons = []
    need_tail = False

    if degenerate:
        reasons.append("moss_degenerate")

    # 1) 文本结构异常：连续重复/循环复读
    run_key, run_n = None, 0
    max_run = 0
    for s in segs:
        k = _norm(s.get("text", ""))
        if k and k == run_key:
            run_n += 1
        else:
            run_key, run_n = k, 1
        max_run = max(max_run, run_n)
    if max_run >= 3:
        reasons.append("repeat_run_%d" % max_run)
        need_tail = True

    # 2) 异常长句（MOSS 合并/循环前兆）
    max_seg_dur = 0.0
    max_seg = None
    for s in segs:
        d = float(s.get("end", 0.0)) - float(s.get("start", 0.0))
        if d > max_seg_dur:
            max_seg_dur, max_seg = d, s
    long_thr = float(os.environ.get("SUBAUTO_GATE_LONG_SEG", "16.0") or 16.0)
    if max_seg_dur > long_thr and len(_norm((max_seg or {}).get("text", ""))) >= 12:
        reasons.append("long_seg_%.1fs" % max_seg_dur)

    # 3) 尾段覆盖：末句结束后还剩多长的“未解释空档”
    # 忽略片尾 1s 内的假句/语气词（MOSS 常在人声尾部幻觉一个 うん/… 把 last_end 填满）
    _real = []
    for s in segs:
        d = float(s.get("end", 0.0)) - float(s.get("start", 0.0))
        txt = _norm(s.get("text", ""))
        if d < 0.8:
            continue
        if len(txt) <= 2 and len(segs) > 1 and float(s.get("start", 0.0)) > dur - 15.0:
            continue
        _real.append(s)
    last_end = max([float(s.get("end", 0.0)) for s in _real], default=0.0)
    tail_gap = max(0.0, dur - last_end)
    if song:
        tail_thr = float(os.environ.get("SUBAUTO_GATE_SONG_TAIL", "22.0") or 22.0)
    else:
        tail_thr = float(os.environ.get("SUBAUTO_GATE_TAIL", "10.0") or 10.0)
    if tail_gap > tail_thr:
        reasons.append("tail_gap_%.1fs" % tail_gap)
        need_tail = True

    # 4) 确定保守重试点：优先“异常长句”的起点（歌曲首遍常把正常句+尾段吞成一个 18s 长句），
    # 其次退化前一段，再其次尾空前的最后一句。保留其前所有稳定段不重跑。
    if retry_from is None:
        if need_tail or degenerate:
            if max_seg is not None and max_seg_dur > long_thr and len(_norm(max_seg.get("text", ""))) >= 12:
                retry_from = float(max_seg.get("start", 0.0))
            elif degenerate and len(segs) >= 2:
                retry_from = float(segs[-2].get("start", segs[-1].get("start", 0.0)))
            elif _real:
                retry_from = float(_real[-1].get("start", 0.0))
            elif segs:
                retry_from = float(segs[-1].get("start", 0.0))
            else:
                retry_from = max(0.0, dur * 0.65)

    # 5) 外部人声活跃尾长（若已提供）：末尾有人声但文本没覆盖 -> 需要尾段
    if audio_active_tail is not None and float(audio_active_tail) >= 2.0:
        reasons.append("active_tail_%.1fs" % float(audio_active_tail))
        need_tail = True

    # 退化标记 / 歌曲异常长句 直接要求尾段升级
    if degenerate:
        need_tail = True
    if song and max_seg is not None and max_seg_dur > long_thr and len(_norm(max_seg.get("text", ""))) >= 12:
        need_tail = True

    stats = {
        "n": len(segs), "last_end": round(last_end, 2), "tail_gap": round(tail_gap, 2),
        "max_run": max_run, "max_seg_dur": round(max_seg_dur, 2),
        "retry_from": None if retry_from is None else round(float(retry_from), 2),
    }
    ok = not reasons
    try:
        log("  [质量门] %s | 段=%d 末句=%.1fs 尾空=%.1fs 连复读=%d 最长句=%.1fs%s" % (
            "通过(快通道)" if ok else "命中:" + ",".join(reasons),
            stats["n"], stats["last_end"], stats["tail_gap"], max_run, max_seg_dur,
            (" 重试点=%.1fs" % retry_from) if retry_from is not None else ""))
    except Exception:
        pass
    return {"ok": ok, "reasons": reasons, "need_tail": bool(need_tail),
            "retry_from": retry_from, "stats": stats}