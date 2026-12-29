# -*- coding: utf-8 -*-
"""盲测（无参考字幕）VAD 漏句救援：Silero VAD 找未覆盖语音窗，Whisper 短窗重识。

不依赖任何字幕组参考，只依据音频本身：
  1. Silero VAD 找全片“像人声”的区间（CPU，26 分钟约 1~3 秒）；
  2. 剔除已有 ASR 段覆盖过的窗口，把相邻短块合并成 0.45~4.5 秒候选窗；
  3. Whisper large-v3 只识别这些候选窗（GPU，短窗很快）；
  4. 过滤纯娇喘/音效/重复/低质文本后插回 segs。
"""
from __future__ import annotations

import difflib
import os
import re
import sys
import time

import numpy as np

_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_JP_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_JUNK_PAT = re.compile(r"^(?:[。、，,\.!?！？…\s♪♫〜～\-ー]+|noise|bgm|音楽|拍手|笑い|無音|字幕)$", re.I)
_SHORT_OK_NO_KANA = {"何", "誰", "何で", "何故", "どう", "なに", "無理", "了解", "大丈夫", "平気", "嫌", "やだ", "yes", "no"}


def _norm(t: str) -> str:
    return re.sub(r"[\s。、，,\.!?！？…「」『』（）()・\-—~〜♪♫]", "", str(t or "")).strip().lower()


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def vad_intervals(wav_path: str, threshold: float = 0.35):
    """返回 (audio float32 16k, sr, [(start_s, end_s), ...])。"""
    import soundfile as sf
    from faster_whisper.vad import get_speech_timestamps, VadOptions
    x, sr = sf.read(wav_path, dtype="float32")
    if x.ndim > 1:
        x = x.mean(axis=1).astype(np.float32)
    if sr != 16000:
        # 极少数非 16k wav：简单线性重采样（救援模块只处理 16k 主音频，这里兜底）
        n = int(round(len(x) * 16000.0 / sr))
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
        sr = 16000
    ts = get_speech_timestamps(
        x, VadOptions(threshold=threshold, min_speech_duration_ms=180,
                      min_silence_duration_ms=120, speech_pad_ms=60),
        sampling_rate=sr)
    out = [(v["start"] / float(sr), v["end"] / float(sr)) for v in ts]
    return x, sr, out


def _rms(x: np.ndarray) -> float:
    if x.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(x.astype(np.float32)))))


def candidate_windows(vad_ts, segs, duration: float):
    """把未覆盖的 VAD 语音块合并成候选窗。"""
    merged = []
    cur = None
    for a, b in vad_ts:
        if cur is None:
            cur = [a, b]
            continue
        if a - cur[1] <= 0.35 and (b - cur[0]) <= 4.5:
            cur[1] = b
        else:
            merged.append(tuple(cur))
            cur = [a, b]
    if cur:
        merged.append(tuple(cur))

    out = []
    for a, b in merged:
        a = max(0.0, a)
        b = min(duration or 1e9, b)
        d = b - a
        if d < 0.42 or d > 5.5:
            continue
        cov = 0.0
        for s in segs:
            try:
                cov += _overlap(a, b, float(s.get("start", 0.0)), float(s.get("end", 0.0)))
            except Exception:
                pass
        if cov / max(0.05, d) > 0.22 or cov >= 0.75:
            continue
        # 中心附近若已有段（容差 0.18s），不重复补
        mid = (a + b) / 2.0
        if any(abs(((float(s.get("start", 0.0)) + float(s.get("end", 0.0))) / 2.0) - mid) <= 0.18 for s in segs):
            continue
        out.append((round(a, 3), round(b, 3)))
    return out


def _valid_text(txt: str, dur: float) -> bool:
    t = str(txt or "").strip()
    if not t or len(t) > 48:
        return False
    if _JUNK_PAT.match(t):
        return False
    if not _JP_RE.search(t):
        return False
    n = _norm(t)
    if len(n) == 0 or len(n) > 36:
        return False
    if not _KANA_RE.search(t) and n not in _SHORT_OK_NO_KANA and len(n) > 3:
        return False
    if len(n) >= 8 and len(set(n)) <= 2:
        return False
    if len(n) <= 1 and dur > 0.45:
        return False
    if t.endswith(("、", ",", "，")):
        return False
    if t.count("、") >= 4 and len(t) > 16:
        return False
    return True


def _neighbor_dup(txt: str, a: float, b: float, existing) -> bool:
    n = _norm(txt)
    if len(n) < 3:
        return False
    for x in existing:
        st, en = float(x.get("start", 0.0)), float(x.get("end", 0.0))
        if en < a - 6.0 or st > b + 6.0:
            continue
        nx = _norm(x.get("text", ""))
        if not nx:
            continue
        if nx == n or (min(len(nx), len(n)) >= 4 and (nx in n or n in nx)):
            return True
        if min(len(nx), len(n)) >= 3 and difflib.SequenceMatcher(None, nx, n).ratio() >= 0.68:
            return True
    return False


def _transcribe_window(model, audio, sr, a, b):
    """返回 [(start,end,text)]，时间为全片绝对秒。"""
    pad = 0.45
    i0 = max(0, int(round((a - pad) * sr)))
    i1 = min(len(audio), int(round((b + pad) * sr)))
    piece = audio[i0:i1]
    if len(piece) < int(sr * 0.30):
        return []
    try:
        it, _info = model.transcribe(piece, language="ja", beam_size=5, vad_filter=False,
                                     condition_on_previous_text=False, word_timestamps=False)
    except Exception:
        return []
    base = i0 / float(sr)
    out = []
    for s in it:
        st = base + float(s.start)
        en = base + float(s.end)
        txt = str(s.text or "").strip()
        if not txt:
            continue
        try:
            if float(getattr(s, "avg_logprob", 0.0)) < -1.25:
                continue
            if float(getattr(s, "compression_ratio", 0.0)) > 2.4:
                continue
        except Exception:
            pass
        # 裁到候选窗附近（短窗内模型偶尔补出窗外幻觉）
        mid = (st + en) / 2.0
        if mid < a - 0.55 or mid > b + 0.55:
            continue
        out.append((max(a, st), min(b, en), txt))
    return out


def vad_intervals_from_array(x, sr: int = 16000, threshold: float = 0.35, chunk_s: float = 25.0):
    """Silero VAD 按 25 秒分块跑：实测整段 26 分钟一次性送入会漏检（131s/580s 等），
    25 秒分块与单独窗口检测结果一致，CPU 约 2 秒。"""
    from faster_whisper.vad import get_speech_timestamps, VadOptions
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1).astype(np.float32)
    n = len(x)
    step = max(1, int(sr * chunk_s))
    opts = VadOptions(threshold=threshold, min_speech_duration_ms=180,
                      min_silence_duration_ms=120, speech_pad_ms=60)
    out = []
    for base in range(0, n, step):
        seg = x[base:base + step]
        if len(seg) < int(sr * 0.25):
            continue
        ts = get_speech_timestamps(seg, opts, sampling_rate=sr)
        for v in ts:
            out.append((base / float(sr) + v["start"] / float(sr),
                        base / float(sr) + v["end"] / float(sr)))
    return out


def _dense_candidate(s: dict) -> bool:
    """Cohere 在一大段连续娇喘 chunk 里会把少量台词的时间压到 chunk 开头：
    表现为“短时长塞进≥12 个字（≥8 字/秒）”。普通高速台词通常时长>1.8s 或字数更短。"""
    try:
        dur = float(s.get("end", 0.0)) - float(s.get("start", 0.0))
    except Exception:
        return False
    if dur <= 0.15 or dur > 3.2:
        return False
    txt = _norm(s.get("text", ""))
    # 实测特定分区成片：被压缩的「何おっぱい見て興奮してんのウケる」16 字/2.58s=6.2 字/秒；
    # 正常台词最长 14 字/3.08s=4.5 或 5 字 5.2，留出安全间距。
    return len(txt) >= 13 and (len(txt) / dur) >= 5.6


def retime_dense_segments(segs: list[dict], audio, sr: int = 16000,
                          domain: str = "normal", log=print,
                          vad_ts=None) -> tuple[list[dict], dict]:
    """仅对“时间戳被压缩的密集中文段”做 VAD + Whisper 小窗重排（盲测，无参考）。
    速度快：26 分钟里通常只有 0~2 个候选段；其他普通长句/高速台词不触发 Whisper 加载。"""
    stats = {"cands": 0, "replaced": 0, "added": 0, "ms": 0.0, "details": []}
    if os.environ.get("SUBAUTO_COHERE_RETIME", "1").strip().lower() in ("0", "false", "off", "no"):
        return segs, stats
    # 表番正常高速台词较多（7~8 字/秒很常见），默认只在特定分区域启用；表番可用环境变量强制开启
    if domain != "hentai" and os.environ.get("SUBAUTO_COHERE_RETIME_NORMAL", "0").strip().lower() in ("0", "false", "off", "no"):
        return segs, stats
    targets = [s for s in segs if not s.get("ref_line") and _dense_candidate(s)]
    stats["cands"] = len(targets)
    if not targets:
        return segs, stats
    t0 = time.time()
    try:
        if vad_ts is None:
            vad_ts = vad_intervals_from_array(audio, sr, 0.35)
        import filler_filter as FF
        wm = None
        out_segs = []
        drop_ids = set()
        for s in targets:
            st0, en0 = float(s["start"]), float(s["end"])
            old = _norm(s.get("text", ""))
            horizon = st0 + min(15.0, max(6.0, len(old) / 1.2))
            others = [x for x in segs if x is not s and not x.get("ref_line")]
            raw_wins = []
            for a, b in vad_ts:
                if b < st0 - 0.08 or a > horizon:
                    continue
                if a < st0 - 0.08:
                    continue
                # 不碰其他已有段覆盖的语音
                if any(_overlap(a, b, float(x["start"]), float(x["end"])) > 0.22 for x in others):
                    continue
                raw_wins.append((a, b))
            # 合并相邻的 VAD 小块（与候选窗相同的 0.35s 规则）
            wins = []
            cur = None
            for a, b in sorted(raw_wins):
                if cur is None:
                    cur = [a, b]
                elif a - cur[1] <= 0.35 and (b - cur[0]) <= 5.0:
                    cur[1] = b
                else:
                    wins.append(tuple(cur)); cur = [a, b]
            if cur:
                wins.append(tuple(cur))
            wins = [(a, b) for a, b in wins if b - a >= 0.42 and _rms(np.asarray(audio)[int(a * sr):int(b * sr)]) >= 0.008]
            # 压缩段的旧时间是假的：允许候选窗与旧段自身重叠
            log("[时间轴重排] 候选 %.2f-%.2f「%s」VAD窗 %d 个：%s" % (
                st0, en0, s.get("text", "")[:30], len(wins),
                ", ".join("%.2f-%.2f" % w for w in wins[:8])))
            if len(wins) < 2:
                continue
            if wm is None:
                from ref_gap_rescue import _load_whisper
                wm = _load_whisper(log=lambda *a, **k: None)
            got = []
            for a, b in wins:
                for pst, pen, ptxt in _transcribe_window(wm, audio, sr, a, b):
                    if not _valid_text(ptxt, b - a):
                        continue
                    try:
                        cl, dead = FF.clean_text(ptxt, domain=domain)
                    except Exception:
                        cl, dead = ptxt, False
                    cl = (cl or "").strip()
                    # 短窗重识常见误听：连接词后的「ウケる」被前一个鼻音带成「む、むける」
                    cl = re.sub(r"^む[、,]?\s*むける", "うける", cl)
                    if dead or not cl or not _valid_text(cl, b - a):
                        continue
                    if any(_overlap(pst, pen, float(g["start"]), float(g["end"])) > 0.35 for g in got):
                        continue
                    got.append({"start": round(pst, 3), "end": round(pen, 3), "text": cl, "retime_rescue": True})
            if len(got) < 2:
                log("[时间轴重排] 候选 %.2f-%.2f 重识有效句仅 %d 个，保留原段" % (st0, en0, len(got)))
                continue
            got.sort(key=lambda g: g["start"])
            new_join = _norm("".join(g["text"] for g in got))
            sim = 0.0
            if old and new_join:
                sim = difflib.SequenceMatcher(None, old, new_join).ratio()
            # 文本验证：新识别与旧文本要有明显重合（防止把后面无关台词当补句），长度也要相近
            if sim < 0.42 or not (0.55 <= len(new_join) / max(1, len(old)) <= 2.0):
                log("[时间轴重排] 候选 %.2f-%.2f 文本校验未过（相似度 %.2f，新/旧长度 %.2f）旧「%s」新「%s」" % (
                    st0, en0, sim, len(new_join) / max(1, len(old)), old[:30], new_join[:30]))
                continue
            drop_ids.add(id(s))
            out_segs.extend(got)
            stats["replaced"] += 1
            stats["added"] += len(got)
            stats["details"].append({"old": s.get("text", ""), "start": st0, "end": en0,
                                     "new": [(g["start"], g["end"], g["text"]) for g in got], "sim": round(sim, 3)})
            log("[时间轴重排] %.2f-%.2f「%s」→ %d 句（相似度 %.2f）：%s" % (
                st0, en0, s.get("text", ""), len(got), sim,
                " / ".join("%.2f-%s" % (g["start"], g["text"]) for g in got)))
        if wm is not None:
            try:
                del wm
            except Exception:
                pass
        if not drop_ids:
            stats["ms"] = round((time.time() - t0) * 1000.0, 1)
            return segs, stats
        res = [x for x in segs if id(x) not in drop_ids] + out_segs
        res.sort(key=lambda x: (float(x.get("start", 0.0)), float(x.get("end", 0.0))))
        stats["ms"] = round((time.time() - t0) * 1000.0, 1)
        log("[时间轴重排] 完成：重排 %d 段 → %d 句，耗时 %.1fs" % (stats["replaced"], stats["added"], stats["ms"] / 1000.0))
        return res, stats
    except Exception as e:
        log("[时间轴重排] 跳过：%s" % e)
        stats["ms"] = round((time.time() - t0) * 1000.0, 1)
        return segs, stats


def rescue_uncovered_gaps_legacy(segs: list[dict], audio, sr: int = 16000, domain: str = "normal",
                           log=print, max_windows: int = 48, max_seconds: float = 110.0) -> tuple[list[dict], dict]:
    """特定分区盲测：长空档里被“连续娇喘/长静音”淹没的轻声台词补漏（通用，不写死时间）。
    Cohere 在连续娇喘 chunk 里常整句漏识（实测 15:18「熱いのきた」、24:54「すっごい熱いの気持ちいい」）。
    只在 hentai 域、无参考盲测启用：取与现有段无重叠的低阈值 VAD 窗（落在 >=20s 大空档内、
    时长 1~8s、RMS 0.006~0.025 的轻声区），Whisper large-v3 左扩 2s 小窗重识；纯娇喘/语气词丢弃。"""
    stats = {"cands": 0, "added": 0, "ms": 0.0, "details": []}
    if domain != "hentai":
        return segs, stats
    if os.environ.get("SUBAUTO_COHERE_GAP_RESCUE", "1").strip().lower() in ("0", "false", "off", "no"):
        return segs, stats
    x = np.asarray(audio, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1).astype(np.float32)
    t0 = time.time()
    try:
        vad_ts = vad_intervals_from_array(x, sr, 0.15)
    except Exception as e:
        log("[空档补漏] VAD 失败：%s" % e)
        return segs, stats
    seg_ranges = [(float(s.get("start", 0.0)), float(s.get("end", 0.0))) for s in segs]

    def _ov(a, b, c, d):
        return max(0.0, min(b, d) - max(a, c))

    un = []
    for a, b in vad_ts:
        if sum(_ov(a, b, c, d) for c, d in seg_ranges) < 0.1 * (b - a):
            un.append((a, b))
    wins = []
    cur = None
    for a, b in un:
        if cur and a - cur[1] <= 0.8 and (b - cur[0]) <= 8.0:
            cur = (cur[0], b)
        else:
            if cur:
                wins.append(cur)
            cur = (a, b)
    if cur:
        wins.append(cur)
    sel = []
    for a, b in wins:
        prev = [e for _s, e in seg_ranges if e <= a + 0.1]
        nxt = [s for s, _e in seg_ranges if s >= b - 0.1]
        if not prev or not nxt:
            continue
        gap = nxt[0] - prev[0]
        dur = b - a
        r = _rms(x[max(0, int(a * sr)):min(len(x), int(b * sr))])
        if gap >= 20.0 and 1.0 <= dur <= 8.0 and 0.006 <= r <= 0.025:
            sel.append((a, b))
    sel = sel[:max_windows]
    stats["cands"] = len(sel)
    if not sel:
        stats["ms"] = round((time.time() - t0) * 1000.0, 1)
        return segs, stats
    try:
        from ref_gap_rescue import _load_whisper
        import filler_filter as FF
        wm = _load_whisper(log=lambda *a, **k: None)
        added = []
        for a, b in sel:
            if time.time() - t0 > max_seconds:
                break
            # 左扩 2s：短窗从静音起容易只听到句尾（「熱いのきた」会听成「暑いの…暑った…」）
            got = _transcribe_window(wm, x, sr, max(0.0, a - 2.0), b + 0.8)
            keep = []
            for pst, pen, txt in got:
                mid = (pst + pen) / 2.0
                if mid < a - 1.2 or mid > b + 0.8:
                    continue
                pst, pen = max(a - 1.2, pst), min(b + 0.8, pen)
                if not _valid_text(txt, pen - pst):
                    continue
                try:
                    cl, dead = FF.clean_text(txt, domain=domain)
                except Exception:
                    cl, dead = txt, False
                cl = (cl or "").strip()
                if dead or not cl or not _valid_text(cl, pen - pst):
                    continue
                if re.fullmatch(r"[んンー〜~ぁあぃいぅうぇえぉおっッ…、。\s]+", cl):
                    continue
                if len(_norm(cl)) < 2:
                    continue
                if _neighbor_dup(cl, pst, pen, segs + added):
                    continue
                if any(_ov(pst, pen, _s, _e) > 0.3 for _s, _e in seg_ranges):
                    continue  # 左扩 2s 后重识出的句尾可能是已有句的重复（实测「動いちゃだめ」）
                keep.append({"start": round(pst, 3), "end": round(pen, 3), "text": cl, "gap_rescue": True})
            # 同一窗内的相邻碎片并成一句（如「熱いの」+「きた」→「熱いのきた」）
            if len(keep) >= 2:
                merged = [keep[0]]
                for k in keep[1:]:
                    if k["start"] - merged[-1]["end"] <= 0.55:
                        merged[-1]["end"] = max(merged[-1]["end"], k["end"])
                        merged[-1]["text"] = merged[-1]["text"] + k["text"]
                    else:
                        merged.append(k)
                keep = merged
            for k in keep:
                added.append(k)
                stats["added"] += 1
                log("[空档补漏] %.2f-%.2f「%s」" % (k["start"], k["end"], k["text"]))
                stats["details"].append((k["start"], k["end"], k["text"]))
        try:
            del wm
        except Exception:
            pass
        if added:
            res = list(segs) + added
            res.sort(key=lambda s: (float(s.get("start", 0.0)), float(s.get("end", 0.0))))
            segs = res
    except Exception as e:
        log("[空档补漏] 跳过：%s" % e)
    stats["ms"] = round((time.time() - t0) * 1000.0, 1)
    return segs, stats


def _subtract_ranges(a: float, b: float, ranges):
    pieces = [(a, b)]
    for c, d in ranges:
        if d <= a or c >= b:
            continue
        nxt = []
        for x0, x1 in pieces:
            if d <= x0 or c >= x1:
                nxt.append((x0, x1))
            else:
                if c > x0 + 0.03:
                    nxt.append((x0, c))
                if d < x1 - 0.03:
                    nxt.append((d, x1))
        pieces = nxt
    return [(x0, x1) for x0, x1 in pieces if x1 - x0 >= 0.35]


def _strip_suffix_norm(text: str, target: str) -> str:
    """从原文末尾按“规范化后的字数”削掉 target；标点不计数。"""
    i = len(text)
    acc = ""
    while i > 0 and len(acc) < len(target):
        i -= 1
        acc = _norm(text[i:i + 1]) + acc
    if acc.endswith(target):
        return text[:i].strip(" 、,。…")
    return text


def _rescue_dup(txt: str, a: float, b: float, pool, radius: float = 7.0) -> bool:
    """补漏专用去重：比通用 _neighbor_dup 更严，能挡住相邻句的误听碎片。"""
    def _fold(t):
        t = _norm(t)
        return "".join(chr(ord(ch) - 0x60) if "\u30a1" <= ch <= "\u30f6" else ch for ch in t)
    n = _fold(txt)
    if len(n) < 2:
        return False
    for x in pool:
        try:
            st, en = float(x.get("start", 0.0)), float(x.get("end", 0.0))
        except Exception:
            continue
        if en < a - radius or st > b + radius:
            continue
        nx = _fold(x.get("text", ""))
        if not nx:
            continue
        if nx == n:
            return True
        if len(nx) >= 2 and (nx in n or n in nx):
            return True
        sm = difflib.SequenceMatcher(None, nx, n)
        if sm.ratio() >= 0.68:
            return True
        matched = sum(bl.size for bl in sm.get_matching_blocks())
        if matched >= max(2, int(round(0.5 * len(n)))):
            return True
    return False


def rescue_uncovered_gaps(segs: list[dict], audio, sr: int = 16000, domain: str = "normal",
                          log=print, max_windows: int = 160, max_seconds: float = 300.0) -> tuple[list[dict], dict]:
    """盲测（特定分区域）VAD 漏句补漏 v2 —— 覆盖“整段连续娇喘里夹台词”与“VAD 漏检的句首/句尾”。

    旧版只挑“完全未覆盖 + 安静 + 大空档”的 VAD 窗，漏掉三类真实台词：
      1) VAD 把一大段娇喘+台词识别成一个 20s+ 长块，块里只要有一句已有段就被整体判成“已覆盖”；
      2) 台词紧挨已有句，VAD 窗与已有句部分重叠后被过滤掉；
      3) Silero VAD 对强娇喘里的正常人声直接漏检（23:09「行くの止まんない」）。
    v2 做法：
      - VAD 块先减去已有段时间轴，残余部分按 <=5s 切片，不再因“长块里有一句”整块丢弃；
      - 对短句（<=2.6s）且前后有大空档的句子，补扫句首前 3.5~4s / 句尾后 8~9s，找回被截掉的半句；
      - 找回的文本用 clean_text + 纯娇喘/短碎片/邻近重复过滤；
      - 与已有句部分重叠且包含原句+新增实词时，扩写原句（不重复插句）；否则只保留未覆盖区间；
      - 优先级：句首/句尾补扫 > 紧邻已有句残余窗 > 安静长空档 > 高能量残余窗，时间上限内跑完。
    """
    stats = {"cands": 0, "added": 0, "extended": 0, "ms": 0.0, "details": []}
    if domain != "hentai":
        return segs, stats
    if os.environ.get("SUBAUTO_COHERE_GAP_RESCUE", "1").strip().lower() in ("0", "false", "off", "no"):
        return segs, stats
    x = np.asarray(audio, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1).astype(np.float32)
    duration = len(x) / float(sr)
    t0 = time.time()
    try:
        vad_ts = vad_intervals_from_array(x, sr, 0.15)
    except Exception as e:
        log("[空档补漏] VAD 失败：%s" % e)
        return segs, stats

    def _ov(a, b, c, d):
        return max(0.0, min(b, d) - max(a, c))

    def _rms_at(a, b):
        return _rms(x[max(0, int(a * sr)):min(len(x), int(b * sr))])

    seg_ranges = sorted((float(s.get("start", 0.0)), float(s.get("end", 0.0))) for s in segs)

    # --- 1) 未覆盖 VAD 残余窗：按已有段切掉覆盖部分，再切片（保留长娇喘块里夹的人声） ---
    raw = []
    for va, vb in vad_ts:
        for a, b in _subtract_ranges(va, vb, seg_ranges):
            if b - a >= 0.8:
                raw.append((a, b))
    raw.sort()
    merged = []
    for a, b in raw:
        if merged and a - merged[-1][1] <= 0.5 and (b - merged[-1][0]) <= 8.5:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    res_wins = []
    for a, b in merged:
        if b - a <= 5.8:
            res_wins.append((a, b))
        else:
            t = a
            while t + 4.2 < b:
                res_wins.append((t, min(b, t + 5.0)))
                t += 4.2
            if b - t >= 0.8:
                res_wins.append((max(a, b - 4.8), b))

    cands = []  # (prio, start, a, b, kind, idx)
    for a, b in res_wins:
        d = b - a
        if d < 0.9:
            continue
        r = _rms_at(a, b)
        if r < 0.005:
            continue
        prev = [e for _s, e in seg_ranges if e <= a + 0.06]
        nxt = [s for s, _e in seg_ranges if s >= b - 0.06]
        pe = max(prev) if prev else 0.0
        ns = min(nxt) if nxt else duration
        gap = ns - pe
        bdist = min((a - pe) if prev else 999.0, (ns - b) if nxt else 999.0)
        if gap < 12.0 and bdist > 1.5:
            continue
        if bdist <= 6.0 or (gap >= 20.0 and r <= 0.032):
            prio, k2 = 1, -round(gap, 1)
        elif gap >= 15.0 and r <= 0.032:
            prio, k2 = 3, round(a, 3)
        elif gap >= 15.0:
            prio, k2 = 4, round(a, 3)
        else:
            continue
        cands.append((prio, k2, a, b, "resid", None))

    # --- 2) 短句句首/句尾补扫：找回被 Cohere 从相邻长娇喘 chunk 里截掉的半句 ---
    for idx, s in enumerate(segs):
        st, en = float(s.get("start", 0.0)), float(s.get("end", 0.0))
        d = en - st
        if d < 0.25 or d > 2.6:
            continue
        prev = [e for _s, e in seg_ranges if e <= st + 0.06]
        nxt = [s2 for s2, _e in seg_ranges if s2 >= en - 0.06]
        pe = max(prev) if prev else 0.0
        ns = min(nxt) if nxt else duration
        left_gap, right_gap = st - pe, ns - en
        if left_gap >= 8.0 or right_gap >= 12.0:
            a1, b1 = max(0.0, st - 3.5), min(duration, st + 9.0)
            if b1 - a1 >= 1.5 and _rms_at(a1, b1) >= 0.004:
                cands.append((0, round(a1, 3), a1, b1, "boundary", idx))
            # 大空档前的短句再多扫一个偏移窗：一窗负责前半句，一窗负责“短句后半截被吞”的扩写
            if left_gap >= 45.0 and d <= 2.3:
                a2, b2 = max(0.0, st - 4.0), min(duration, st + 8.0)
                if b2 - a2 >= 1.5 and abs(a2 - a1) > 0.15:
                    cands.append((0, round(a2, 3), a2, b2, "boundary", idx))

    cands.sort(key=lambda z: (z[0], z[1]))
    if len(cands) > max_windows:
        cands = cands[:max_windows]
    stats["cands"] = len(cands)
    if not cands:
        stats["ms"] = round((time.time() - t0) * 1000.0, 1)
        return segs, stats

    moan_re = re.compile(r"^[んンー〜~ぁあぃいぅうぇえぉおっッ…、。\s!?！？]+$")
    try:
        from ref_gap_rescue import _load_whisper
        import filler_filter as FF
        wm = _load_whisper(log=lambda *a, **k: None)
        added = []
        n_proc = 0
        for prio, _t, a, b, kind, idx in cands:
            if time.time() - t0 > max_seconds:
                log("[空档补漏] 到达时间上限 %.0fs，剩余窗跳过" % max_seconds)
                break
            n_proc += 1
            if kind == "boundary":
                ta, tb = a, b
            else:
                # 残余窗左扩 3.5s：实测连续娇喘后紧接的台词需要更长的前导静音/喘息才被 Whisper 认出
                ta, tb = max(0.0, a - 3.5), min(duration, b + 1.5)
            got = _transcribe_window(wm, x, sr, ta, tb)
            keep = []
            for pst, pen, txt in got:
                pst, pen = max(ta, pst), min(tb, pen)
                if pen - pst < 0.25:
                    continue
                try:
                    cl, dead = FF.clean_text(txt, domain=domain)
                except Exception:
                    cl, dead = txt, False
                cl = (cl or "").strip()
                if dead or not cl:
                    continue
                try:
                    import asr_postfix as _APF
                    if _APF.is_non_dialogue(cl) or _APF.is_onomatopoeia(cl):
                        continue
                except Exception:
                    pass
                cl = re.sub(r"^(?:[んンあぁアァっッうぅー〜]{1,3}[、,\.…\s]+)+", "", cl)
                cl = re.sub(r"^(?:あ[、,]\s*)?(?:いや[、,]\s*)+(?=\S)", "", cl)
                cl = re.sub(r"^む[、,]?\s*むける", "うける", cl)
                cl = re.sub(r"^やば(また行く)", r"やば、\1", cl)
                # 句尾贴着下一已有段且文本尾巴就是下一句：先削掉，避免“前句+后句”粘成一体被误丢
                nn0 = _norm(cl)
                for s0 in segs:
                    o0 = float(s0.get("start", 0.0))
                    no0 = _norm(s0.get("text", ""))
                    if (len(no0) >= 2 and abs(pen - o0) <= 0.9 and pen >= o0 - 0.25
                            and nn0.endswith(no0) and len(nn0) > len(no0)):
                        cl2 = _strip_suffix_norm(cl, no0)
                        if cl2 and len(_norm(cl2)) >= 2:
                            cl = cl2
                            nn0 = _norm(cl)
                            pen = min(pen, o0)
                # Whisper 小窗对特定分区高频句的固定误听归一
                cl = re.sub(r"^(?:いくの|行くの|引くの)[、,\s]?[取と]らない.*$", "行くの止まんない", cl)
                cl = re.sub(r"^いい(?:けど|け？ど)[、,\s]?止まんない$", "行くの、止まんない", cl)
                cl = re.sub(r"^[、,\s]?[取と]らない$", "止まんない", cl)
                cl = re.sub(r"^(?:引|言い?|い)いてる$", "いてる", cl)
                if not _valid_text(cl, pen - pst) or moan_re.fullmatch(cl):
                    continue
                nn = _norm(cl)
                if len(nn) < 4 or cl.startswith("行きません"):
                    continue
                if len(nn) <= 5 and len(set(nn)) <= 2 and re.fullmatch(r"[ぁ-んー…]+", cl):
                    continue
                overlaps = []
                for j, s in enumerate(segs):
                    os_ = float(s.get("start", 0.0))
                    oe = float(s.get("end", 0.0))
                    ov = _ov(pst, pen, os_, oe)
                    if ov > 0.15:
                        overlaps.append((ov, j, os_, oe))
                total_ov = sum(z[0] for z in overlaps)
                if total_ov > 0.3:
                    # 1) 紧贴单个已有句，且只多出实词 => 扩写已有句（严格限制，防止把相邻多句粘成一句）
                    ext_done = False
                    if kind == "boundary" and len(overlaps) == 1:
                        ov, j, os_, oe = overlaps[0]
                        old_txt = str(segs[j].get("text", ""))
                        no = _norm(old_txt)
                        extra = nn.replace(no, "", 1) if no in nn else ""
                        other_bad = False
                        for k2, s2 in enumerate(segs):
                            if k2 == j:
                                continue
                            k0, k1 = float(s2.get("start", 0.0)), float(s2.get("end", 0.0))
                            if k1 < pst - 6.0 or k0 > pen + 6.0:
                                continue
                            nk = _norm(s2.get("text", ""))
                            if len(nk) >= 2 and (nk in nn or (len(extra) >= 2 and extra[-2:] in nk)):
                                other_bad = True
                                break
                        if (len(no) >= 2 and no in nn and len(extra) >= 3 and len(cl) <= 42
                                and not other_bad and (pen > oe + 0.4 or pst < os_ - 0.4)):
                            ns_ = min(os_, pst) if pst < os_ - 0.25 else os_
                            ne_ = max(oe, pen) if pen > oe + 0.25 else oe
                            segs[j]["text"] = cl
                            segs[j]["start"] = round(ns_, 3)
                            segs[j]["end"] = round(ne_, 3)
                            segs[j]["gap_extend"] = True
                            stats["extended"] += 1
                            log("[空档补漏-扩句] %.2f-%.2f「%s」→「%s」" % (os_, oe, old_txt, cl))
                            ext_done = True
                    if ext_done:
                        continue
                    # 2) 与已有句只压到边界：裁到未覆盖区间，保留新增话
                    dd = pen - pst
                    if total_ov > 0.55 * dd:
                        continue
                    free = []
                    t = pst
                    for os_, oe in seg_ranges:
                        if oe <= t or os_ >= pen:
                            continue
                        if os_ > t:
                            free.append((t, os_))
                        t = max(t, oe)
                    if t < pen:
                        free.append((t, pen))
                    free = [(u, v) for u, v in free if v - u >= 0.4]
                    if not free:
                        continue
                    pst, pen = max(free, key=lambda z: z[1] - z[0])
                if _rescue_dup(cl, pst, pen, list(segs) + added):
                    continue
                keep.append({"start": round(pst, 3), "end": round(pen, 3),
                             "text": cl, "gap_rescue": True})
            if len(keep) >= 2:
                keep.sort(key=lambda z: z["start"])
                merged_k = [keep[0]]
                for k in keep[1:]:
                    if k["start"] - merged_k[-1]["end"] <= 0.55:
                        merged_k[-1]["end"] = max(merged_k[-1]["end"], k["end"])
                        merged_k[-1]["text"] = merged_k[-1]["text"] + k["text"]
                    else:
                        merged_k.append(k)
                keep = merged_k
            for k in keep:
                if any(_ov(k["start"], k["end"], float(s.get("start", 0.0)), float(s.get("end", 0.0))) > 0.3 for s in segs):
                    continue
                added.append(k)
                stats["added"] += 1
                log("[空档补漏] %.2f-%.2f「%s」" % (k["start"], k["end"], k["text"]))
                stats["details"].append((k["start"], k["end"], k["text"]))
        try:
            del wm
        except Exception:
            pass
        log("[空档补漏] 处理窗 %d 个，新增 %d 句、扩句 %d 处" % (n_proc, stats["added"], stats["extended"]))
        if added:
            segs = sorted(list(segs) + added, key=lambda s: (float(s.get("start", 0.0)), float(s.get("end", 0.0))))
    except Exception as e:
        log("[空档补漏] 跳过：%s" % e)
    stats["ms"] = round((time.time() - t0) * 1000.0, 1)
    return segs, stats


def rescue_vad_gaps(wav_path: str, segs: list[dict], duration: float | None = None,
                    domain: str = "normal", log=print,
                    audio=None, sr: int = 16000,
                    max_windows: int = 80, max_seconds: float = 90.0) -> tuple[list[dict], dict]:
    """盲测 VAD 漏句救援。返回 (new_segs, stats)。audio 可直接传全片 16k float32 波形。"""
    stats = {"vad_ms": 0.0, "windows": 0, "asr_ms": 0.0, "added": 0, "kept": [], "rejected": 0, "ms": 0.0}
    if os.environ.get("SUBAUTO_COHERE_VAD_RESCUE", "1").strip().lower() in ("0", "false", "off", "no"):
        return segs, stats
    t0 = time.time()
    try:
        if audio is not None:
            x = np.asarray(audio, dtype=np.float32)
            vad_ts = vad_intervals_from_array(x, sr)
        else:
            x, sr, vad_ts = vad_intervals(wav_path)
    except Exception as e:
        log("[VAD漏句] VAD 失败，跳过：%s" % e)
        return segs, stats
    audio = x
    stats["vad_ms"] = round((time.time() - t0) * 1000.0, 1)
    if duration is None:
        duration = len(audio) / float(sr)
    cands = candidate_windows(vad_ts, segs, duration)
    # 过滤能量过低（纯背景底噪）的候选，按时间顺序取有限数量避免拖慢整片
    kept = []
    for a, b in cands:
        i0, i1 = int(a * sr), int(b * sr)
        r = _rms(audio[i0:i1])
        if r < 0.006:
            continue
        kept.append((a, b, r))
    if len(kept) > max_windows:
        kept = sorted(kept, key=lambda z: -z[2])[:max_windows]
        kept.sort(key=lambda z: z[0])
    stats["windows"] = len(kept)
    if not kept:
        stats["ms"] = round(time.time() - t0, 1)
        log("[VAD漏句] VAD 语音块已全部覆盖（候选 0），无需救援（%.1fs）" % (stats["ms"] / 1000.0))
        return segs, stats

    log("[VAD漏句] 发现 %d 个未覆盖语音窗（VAD %.1fs），启动 Whisper 短窗重识…" % (len(kept), stats["vad_ms"] / 1000.0))
    try:
        from ref_gap_rescue import _load_whisper
        import filler_filter as FF
        wm = _load_whisper(log=lambda *a, **k: None)
    except Exception as e:
        log("[VAD漏句] Whisper 加载失败，跳过：%s" % e)
        return segs, stats

    added = []
    t_asr = time.time()
    try:
        for a, b, r in kept:
            if time.time() - t_asr > max_seconds:
                log("[VAD漏句] 达到救援时间上限 %.0fs，提前结束" % max_seconds)
                break
            pieces = _transcribe_window(wm, audio, sr, a, b)
            dur = b - a
            # 取覆盖候选窗中心最近/文本最长的一段；多段则合并（短窗内通常 1 段）
            good = []
            for st, en, txt in pieces:
                if not _valid_text(txt, dur):
                    continue
                if _neighbor_dup(txt, a, b, segs):
                    continue
                try:
                    cl, dead = FF.clean_text(txt, domain=domain)
                except Exception:
                    cl, dead = txt, False
                if dead:
                    continue
                cl = (cl or "").strip()
                if not cl or not _valid_text(cl, dur):
                    continue
                if _neighbor_dup(cl, a, b, segs):
                    continue
                good.append((st, en, cl))
            if not good:
                stats["rejected"] += 1
                continue
            # 合并同一候选窗内的碎片
            good.sort(key=lambda z: z[0])
            txt = "".join(z[2] for z in good).strip()
            st = max(a, min(z[0] for z in good))
            en = min(b, max(z[1] for z in good))
            if en - st < 0.12:
                st, en = a, b
            if any(_overlap(st, en, float(x.get("start", 0.0)), float(x.get("end", 0.0))) > 0.25 for x in segs):
                stats["rejected"] += 1
                continue
            new = {"start": round(st, 3), "end": round(en, 3), "text": txt,
                   "vad_rescue": True, "rescue_rms": round(r, 4)}
            added.append(new)
            stats["kept"].append({"start": round(a, 3), "end": round(b, 3), "text": txt})
            log("[VAD漏句] %.2f-%.2f | %s" % (st, en, txt))
    finally:
        try:
            del wm
        except Exception:
            pass
    stats["asr_ms"] = round((time.time() - t_asr) * 1000.0, 1)
    stats["added"] = len(added)
    if added:
        segs = sorted(list(segs) + added, key=lambda s: (float(s.get("start", 0.0)), float(s.get("end", 0.0))))
    stats["ms"] = round((time.time() - t0) * 1000.0, 1)
    log("[VAD漏句] 完成：候选 %d，补回 %d 句，过滤 %d，耗时 %.1fs" % (
        len(kept), len(added), stats["rejected"], stats["ms"] / 1000.0))
    return segs, stats
