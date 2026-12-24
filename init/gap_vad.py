# -*- coding: utf-8 -*-
"""gap_vad.py — 漏句救援候选窗口检测（纯 CPU，独立子进程运行）。

必须作为独立子进程运行：faster-whisper 自带的 onnxruntime/Silero VAD 与加载了
MOSS/torch CUDA 的父进程在同一进程里混用可能触发 cuDNN 符号冲突，所以父进程
(moss_asr.py) 先落盘现有分段 JSON，再调用本脚本；本脚本只读 wav、跑 Silero VAD，
再补一层低能量相邻静默候选，专门找回被 MOSS 漏掉的短促/轻声台词（“又来了”“あのう”“小祈”等）。

候选来源：
  1. VAD：Silero 判断像人声、且没有被现有字幕时间段覆盖的片段（0.28~4.2s）
  2. RMS-soft：紧挨现有台词、能量比邻近台词低但仍像轻声说话的片段（0.28~2.2s，最多 24 个）
  3. quiet：极轻但贴近台词的短促语气（0.28~1.5s，最多 10 个）

用法（一般由 moss_asr 调用）：
  python gap_vad.py --wav <16k mono wav> --segs <json> --out <json>
"""
import argparse
import json
import os
import sys
import wave

import numpy as np


def _load_wav(path):
    w = wave.open(path, "rb")
    sr = w.getframerate()
    raw = w.readframes(w.getnframes())
    ch = w.getnchannels()
    sw = w.getsampwidth()
    w.close()
    if sw == 2:
        x = np.frombuffer(raw, dtype=np.int16).astype("float32") / 32768.0
    elif sw == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype("float32") - 128.0) / 128.0
    else:
        x = np.frombuffer(raw, dtype=np.int32).astype("float32") / 2147483648.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        # 只做简单线性重采样兜底（正常调用传入的已是 16k）
        n = int(round(len(x) * 16000.0 / sr))
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype("float32")
        sr = 16000
    return x.astype("float32"), sr


def _subtract(intervals, covers):
    out = []
    for a, b in intervals:
        pieces = [(a, b)]
        for cs, ce in covers:
            new = []
            for x0, x1 in pieces:
                if ce <= x0 or cs >= x1:
                    new.append((x0, x1))
                else:
                    if cs > x0:
                        new.append((x0, cs))
                    if ce < x1:
                        new.append((ce, x1))
            pieces = new
            if not pieces:
                break
        out.extend(pieces)
    return out


def detect_candidates(wav_path, segs, vad_threshold=0.35, max_candidates=64):
    x, sr = _load_wav(wav_path)
    hop = int(sr * 0.02)
    n = len(x) // hop
    if n < 10:
        return []
    rms = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(axis=1) + 1e-12)
    p90 = float(np.percentile(rms, 90))
    sm = np.convolve(rms, np.ones(5) / 5.0, mode="same")
    segs = sorted(
        [(float(d["start"]), float(d["end"])) for d in (segs or []) if float(d["end"]) > float(d["start"])],
        key=lambda z: z[0],
    )
    cov = [(a - 0.08, b + 0.08) for a, b in segs]

    out = []
    try:
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        ts = get_speech_timestamps(
            x,
            VadOptions(threshold=float(vad_threshold), min_speech_duration_ms=220,
                       min_silence_duration_ms=180, speech_pad_ms=60),
        )
        vad = [(s["start"] / float(sr), s["end"] / float(sr)) for s in ts]
    except Exception as e:
        print("[gap_vad] Silero VAD 不可用：%s（仅用 RMS 兜底）" % e, file=sys.stderr)
        vad = []
    vad_out = []
    for a, b in _subtract(vad, cov):
        if 0.28 <= b - a <= 4.2:
            vad_out.append((a, b, "vad"))
    out.extend(vad_out)

    # RMS-soft：贴近现有台词、比邻近台词略轻的片段
    thr = max(0.003, 0.075 * p90)
    ok = sm > thr
    iv = []
    i = 0
    while i < n:
        if not ok[i]:
            i += 1
            continue
        st = i
        last = i
        gap = 0
        j = i + 1
        while j < n and gap <= 18:
            if ok[j]:
                last = j
                gap = 0
            else:
                gap += 1
            j += 1
        iv.append((st * 0.02, (last + 1) * 0.02))
        i = max(j, i + 1)
    rms_c = []
    for a, b in _subtract(iv, cov):
        if not (0.28 <= b - a <= 2.2):
            continue
        if any(min(b, y) - max(a, x) > 0.05 for x, y, _ in out):
            continue
        left = max([e for _s, e in segs if e <= a + 0.08], default=-99.0)
        right = min([s for s, _e in segs if s >= b - 0.08], default=999.0)
        near = min(a - left, right - b)
        if near > 0.62:
            continue
        i0, i1 = int(a / 0.02), min(n, int(b / 0.02))
        mean = float(rms[i0:i1].mean())
        nr = []
        for s, e in segs:
            if abs(e - a) < 0.9 or abs(s - b) < 0.9:
                nr.extend(rms[int(s / 0.02):max(int(s / 0.02) + 1, int(e / 0.02))])
        nrm = float(np.median(nr)) if nr else float(np.median(rms))
        ratio = mean / max(1e-4, nrm)
        if ratio < 0.15:
            continue
        rms_c.append((a, b, "rms", ratio, near))
    rms_c.sort(key=lambda z: (-z[3], z[4]))
    chosen = []
    for c in rms_c:
        if len(chosen) >= 24:
            break
        if any(min(c[1], s[1]) - max(c[0], s[0]) > 0.10 for s in chosen):
            continue
        chosen.append(c)
    for a, b, src, _r, _n in sorted(chosen, key=lambda z: z[0]):
        out.append((a, b, src))
    out.sort()

    # quiet：极轻但紧贴台词的短促语气
    qthr = max(0.003, 0.055 * p90)
    okq = sm > qthr
    qiv = []
    i = 0
    while i < n:
        if not okq[i]:
            i += 1
            continue
        st = i
        last = i
        gap = 0
        j = i + 1
        while j < n and gap <= 15:
            if okq[j]:
                last = j
                gap = 0
            else:
                gap += 1
            j += 1
        qiv.append((st * 0.02, (last + 1) * 0.02))
        i = max(j, i + 1)
    quiet_c = []
    for a, b in _subtract(qiv, cov):
        if not (0.28 <= b - a <= 1.5):
            continue
        if any(min(b, y) - max(a, x) > 0.05 for x, y, _ in out):
            continue
        left = max([e for _s, e in segs if e <= a + 0.08], default=-99.0)
        right = min([s for s, _e in segs if s >= b - 0.08], default=999.0)
        near = min(a - left, right - b)
        if near > 0.60:
            continue
        i0, i1 = int(a / 0.02), min(n, int(b / 0.02))
        mean = float(rms[i0:i1].mean())
        pk = float(rms[i0:i1].max())
        if mean < 0.004 or pk < 0.04:
            continue
        quiet_c.append((a, b, "quiet", pk))
    quiet_c.sort(key=lambda z: -z[3])
    qsel = []
    for c in quiet_c:
        if len(qsel) >= 10:
            break
        if any(min(c[1], s[1]) - max(c[0], s[0]) > 0.10 for s in qsel):
            continue
        if any(min(c[1], s[1]) - max(c[0], s[0]) > 0.10 for s in out):
            continue
        qsel.append(c)
    for a, b, src, _pk in sorted(qsel, key=lambda z: z[0]):
        out.append((a, b, src))
    out.sort()

    # isolated：远离现有台词（停顿后独立一句）的短促轻声，如 示例 309.6 “这是…”
    # 条件比 RMS-soft 更严（必须 0.22~1.4s、能量明显高于底噪），最多 10 个。
    iso_c = []
    for a, b in _subtract(iv, cov):
        if not (0.22 <= b - a <= 1.4):
            continue
        if any(min(b, y) - max(a, x) > 0.05 for x, y, _ in out):
            continue
        left = max([e for _s, e in segs if e <= a + 0.08], default=-99.0)
        right = min([s for s, _e in segs if s >= b - 0.08], default=999.0)
        near = min(a - left, right - b)
        if near <= 0.62 or near > 3.2:
            continue
        i0, i1 = int(a / 0.02), min(n, int(b / 0.02))
        if i1 <= i0:
            continue
        mean = float(rms[i0:i1].mean())
        pk = float(rms[i0:i1].max())
        if mean < max(0.005, 0.10 * p90) or pk < 0.02:
            continue
        iso_c.append((a, b, "iso", mean / max(1e-4, float(np.median(rms))), near))
    iso_c.sort(key=lambda z: -z[3])
    isel = []
    for c in iso_c:
        if len(isel) >= 10:
            break
        if any(min(c[1], s[1]) - max(c[0], s[0]) > 0.10 for s in isel):
            continue
        if any(min(c[1], s[1]) - max(c[0], s[0]) > 0.10 for s in out):
            continue
        isel.append(c)
    for a, b, src, _r, _n in sorted(isel, key=lambda z: z[0]):
        out.append((a, b, src))
    out.sort()

    # 合并重叠候选（优先保留更长的）
    merged = []
    for c in out:
        if merged and min(c[1], merged[-1][1]) - max(c[0], merged[-1][0]) > 0.15:
            if (c[1] - c[0]) > (merged[-1][1] - merged[-1][0]):
                merged[-1] = c
        else:
            merged.append(c)
    merged = merged[:int(max_candidates)]
    return [[round(a, 3), round(b, 3), src] for a, b, src in merged]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", required=True)
    ap.add_argument("--segs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--vad-threshold", type=float, default=0.35)
    ap.add_argument("--max-candidates", type=int, default=80)
    a = ap.parse_args(argv)
    with open(a.segs, encoding="utf-8") as f:
        segs = json.load(f)
    cands = detect_candidates(a.wav, segs, a.vad_threshold, a.max_candidates)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(cands, f, ensure_ascii=False)
    print("gap_vad: %d candidates" % len(cands))
    return 0


if __name__ == "__main__":
    sys.exit(main())