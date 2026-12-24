# -*- coding: utf-8 -*-
"""
歌曲 / 连续演唱 专用识别：立体声中置提取 -> 20 秒滑窗（重叠去重）-> SRT
用法：python song.py "<文件>" [模型: v3|turbo|kt2|kt] [窗长秒]
"""
import os, sys, re, time, wave, subprocess, shutil
import settings as _st
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sub as S
from paths import work_dir   # 统一临时文件规范：运行记录\...\_work

ROOT = os.path.dirname(os.path.abspath(__file__))
FFMPEG = str(_st.model_path("runtime", "ffmpeg.exe"))

def ff(*a):
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *a], check=True)

def mid_vocal(src, dst48):
    """L/R 中置谱掩码提取人声"""
    w = wave.open(src); sr, n, ch = w.getframerate(), w.getnframes(), w.getnchannels()
    a = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    w.close()
    a = a.reshape(-1, ch)
    L, R = a[:, 0], a[:, 1]
    nfft, hop = 2048, 512
    win = np.hanning(nfft).astype(np.float32)
    def stft(x):
        pad = np.pad(x, (nfft // 2, nfft // 2))
        frames = 1 + (len(pad) - nfft) // hop
        idx = np.arange(nfft)[None, :] + hop * np.arange(frames)[:, None]
        return np.fft.rfft(pad[idx] * win, axis=1)
    def istft(S, length):
        frames = S.shape[0]
        out = np.zeros((frames - 1) * hop + nfft, dtype=np.float32)
        ws = np.zeros_like(out)
        for i in range(frames):
            out[i*hop:i*hop+nfft] += np.fft.irfft(S[i], n=nfft).astype(np.float32) * win
            ws[i*hop:i*hop+nfft] += win ** 2
        out /= np.maximum(ws, 1e-8)
        return out[nfft//2:nfft//2+length]
    SL, SR = stft(L), stft(R)
    mid, side = (SL + SR) / 2, (SL - SR) / 2
    mm, ss = np.abs(mid), np.abs(side)
    mask = np.clip((mm - 0.85 * ss) / (mm + 1e-8), 0.0, 1.0)
    mask = np.maximum(mask, 0.05) ** 1.2
    v = istft(mid * mask, len(L))
    v = v / max(1e-6, np.abs(v).max()) * 0.95
    with wave.open(dst48, "wb") as o:
        o.setnchannels(1); o.setsampwidth(2); o.setframerate(sr)
        o.writeframes((v * 32767).astype(np.int16).tobytes())
    return sr, len(v)

def main():
    if len(sys.argv) < 2:
        print(__doc__); input("回车退出"); return
    src = os.path.abspath(sys.argv[1].strip('"'))
    rest = sys.argv[2:]
    outdir = None
    if "--outdir" in rest:
        _i = rest.index("--outdir")
        outdir = rest[_i + 1]
        del rest[_i:_i + 2]
        os.makedirs(outdir, exist_ok=True)
    key = rest[0] if rest else "v3"
    WIN = float(rest[1]) if len(rest) > 1 else 20.0
    STR = WIN - 2.0
    tmp = work_dir("song")
    os.makedirs(tmp, exist_ok=True)
    st48, st16 = os.path.join(tmp, "st48.wav"), os.path.join(tmp, "st16.wav")
    v48, v16 = os.path.join(tmp, "v48.wav"), os.path.join(tmp, "v16.wav")

    print(f"[1/4] 抽立体声 {os.path.basename(src)}")
    ff("-i", src, "-vn", "-ac", "2", "-ar", "48000", st48)
    print("[2/4] 中置人声提取")
    mid_vocal(st48, v48)
    ff("-i", v48, "-ac", "1", "-ar", "16000", v16)
    ff("-i", src, "-vn", "-ac", "1", "-ar", "16000", st16)

    print(f"[3/4] {key} 滑窗识别 (窗={WIN}s)")
    S.setup_gpu()
    from faster_whisper import WhisperModel
    name, cands = S.ASR_MODELS[key]
    m = WhisperModel(S.find_first(cands), device="cuda", compute_type="float16", cpu_threads=8)

    results = {}
    for tag, wav in (("vocal", v16), ("mix", st16)):
        with wave.open(wav) as w:
            sr, n = w.getframerate(), w.getnframes()
            audio = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32)/32768.0
        dur = n/sr; raw = []; pos = 0.0; t0 = time.time()
        while pos < dur - 2:
            a, b = int(pos*sr), min(int((pos+WIN)*sr), n)
            if b - a < sr*3: break
            segs, _ = m.transcribe(audio[a:b], language="ja", task="transcribe", beam_size=5,
                                   vad_filter=False, condition_on_previous_text=False,
                                   no_speech_threshold=None, log_prob_threshold=None,
                                   compression_ratio_threshold=None)
            for s in segs:
                t = s.text.strip()
                if t: raw.append({"start": pos+s.start, "end": min(pos+s.end, pos+WIN), "text": t})
            pos += STR
        el = time.time()-t0
        raw.sort(key=lambda x: x["start"])
        out = []
        for s in raw:
            keep = True
            for o in out:
                ov = min(o["end"], s["end"]) - max(o["start"], s["start"])
                if ov > 0.6*min(o["end"]-o["start"], s["end"]-s["start"]):
                    if len(s["text"]) > len(o["text"]): o.update(s)
                    keep = False; break
            if keep: out.append(dict(s))
        segs2 = S.split_long(S.post_segments(out, dur))
        results[tag] = (segs2, el, dur)
        print(f"   {tag}: {len(segs2)}段 {el:.1f}s RTF={el/dur:.2f}")

    base = os.path.splitext(src)[0]
    if outdir:
        base = os.path.join(outdir, os.path.splitext(os.path.basename(src))[0])
    best = "vocal" if len(results["vocal"][0]) >= len(results["mix"][0]) else "mix"
    segs, el, dur = results[best]
    p = base + ".ja.srt"
    S.write_srt(segs, p)
    with open(base + ".ja.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(x["text"] for x in segs))
    print(f"[4/4] 输出 {os.path.basename(p)} （采用 {best} 轨，{len(segs)}段）")
    S.print_preview(segs, title="歌曲逐句预览")
    print("\n完成。字幕已写入字幕输出。")
    if os.environ.get("NO_PAUSE") != "1":
        try:
            input("回车退出")
        except EOFError:
            pass

if __name__ == "__main__":
    main()
