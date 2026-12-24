# -*- coding: utf-8 -*-
"""
歌词强制对齐 —— 拿到 100% 正确的字幕
输入：视频/音频 + 歌词文本（一行一句）
输出：文本 100% 正确、时间由词级对齐得出的 SRT

用法:
  python lyrics_align.py "视频.mp4" "歌词.txt" [--sep] [--outdir 目录]
  --sep  先用 BS-RoFormer 分离人声（歌建议开，纯人声台词不用）
"""
import sys, os, re, wave, difflib, time, subprocess, shutil
import settings as _st
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sub as S
from paths import work_dir   # 统一临时文件规范：运行记录\...\_work

FFMPEG = str(_st.model_path("runtime", "ffmpeg.exe"))

def ff(*a):
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *a], check=True)

def sep(mix441, outdir):
    return S.separate_vocals(mix441, outdir)

def norm(c):
    return re.sub(r"[\s。、，,.!?！？…・ー「」『』（）()~〜\-—]", "", c)

def main():
    src, lyr_path = sys.argv[1], sys.argv[2]
    do_sep = "--sep" in sys.argv
    outdir = None
    if "--outdir" in sys.argv:
        outdir = sys.argv[sys.argv.index("--outdir") + 1]

    tmp = work_dir("lyrics")
    shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp, exist_ok=True)

    print("[1/4] 抽音频")
    mix = os.path.join(tmp, "mix441.wav")
    ff("-i", src, "-vn", "-ac", "2", "-ar", "44100", mix)
    voc = os.path.join(tmp, "voc16.wav")
    if do_sep:
        print("[2/4] 人声分离（demucs）")
        od = os.path.join(tmp, "sep")
        v = sep(mix, od)
        if v and os.path.exists(v):
            ff("-i", v, "-ac", "1", "-ar", "16000", voc)
        else:
            print("   分离失败，用原始音轨")
            ff("-i", mix, "-ac", "1", "-ar", "16000", voc)
    else:
        print("[2/4] 跳过分离")
        ff("-i", mix, "-ac", "1", "-ar", "16000", voc)

    print("[3/4] 词级识别 + 对齐")
    S.setup_gpu()
    from faster_whisper import WhisperModel
    name, cands = S.ASR_MODELS["v3"]
    m = WhisperModel(S.find_first(cands), device="cuda", compute_type="float16", cpu_threads=8)
    with wave.open(voc) as w:
        sr, n = w.getframerate(), w.getnframes()
        audio = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32)/32768.0
    dur = n/sr
    words, pos, WIN, STEP = [], 0.0, 20.0, 18.0
    t0 = time.time()
    while pos < dur - 2:
        a, b = int(pos*sr), min(int((pos+WIN)*sr), n)
        if b - a < sr*3: break
        segs, _ = m.transcribe(audio[a:b], language="ja", word_timestamps=True,
                               vad_filter=False, condition_on_previous_text=False,
                               no_speech_threshold=None, log_prob_threshold=None,
                               compression_ratio_threshold=None, beam_size=5)
        for s in segs:
            for wd in (s.words or []):
                for ch in norm(wd.word):
                    words.append((ch, pos + wd.start, pos + wd.end))
        pos += STEP
    seen, uniq = set(), []
    for ch, s, e in words:
        k = (ch, round(s, 1))
        if k in seen: continue
        seen.add(k); uniq.append((ch, s, e))
    uniq.sort(key=lambda x: x[1])
    words = [w for i, w in enumerate(uniq) if i == 0 or w[1] >= uniq[i-1][1] - 0.05]
    recog = "".join(w[0] for w in words)
    print(f"   识别 {len(recog)} 字 / {time.time()-t0:.0f}s")

    lyrics = [l.strip() for l in open(lyr_path, encoding="utf-8") if l.strip() and not l.startswith("#")]
    lyr_chars = []
    for i, line in enumerate(lyrics):
        for ch in norm(line):
            lyr_chars.append((ch, i))
    lyr_str = "".join(c for c, _ in lyr_chars)

    sm = difflib.SequenceMatcher(None, lyr_str, recog, autojunk=False)
    l2r = {}
    for a, b, size in sm.get_matching_blocks():
        for k in range(size):
            l2r[a+k] = b+k
    print(f"   字符对齐命中 {len(l2r)}/{len(lyr_str)} = {100*len(l2r)/max(1,len(lyr_str)):.1f}%")

    line_times = {}
    for idx, (ch, li) in enumerate(lyr_chars):
        if idx not in l2r: continue
        t = words[l2r[idx]]
        if li not in line_times: line_times[li] = [t[1], t[2]]
        else:
            line_times[li][0] = min(line_times[li][0], t[1])
            line_times[li][1] = max(line_times[li][1], t[2])
    last = None
    for i in range(len(lyrics)):
        if i in line_times: last = line_times[i]
        elif last: line_times[i] = [last[1], last[1] + 2.0]
        else: line_times[i] = [0.0, 2.0]

    segs, prev_end = [], 0.0
    for i, line in enumerate(lyrics):
        s, e = line_times[i]
        if e - s > 11.0: s = e - min(8.0, e - s)
        s = max(s, prev_end); e = max(e, s + 0.8)
        if i + 1 < len(lyrics):
            ns = line_times[i+1][0]
            if ns > s + 0.5: e = min(e, ns - 0.05)
        if e - s > 11.0: s = max(prev_end, e - 9.0)
        segs.append({"start": s, "end": e, "text": line})
        prev_end = e - 0.3

    base = os.path.splitext(src)[0]
    if outdir:
        os.makedirs(outdir, exist_ok=True)
        base = os.path.join(outdir, os.path.splitext(os.path.basename(src))[0])
    out = base + ".lyrics.ja.srt"
    S.write_srt(segs, out)
    print(f"[4/4] 输出 {out}  {len(segs)} 行（文本 100% 来自歌词）")
    S.print_preview(segs, title="歌词对齐逐句预览")
    if os.environ.get("NO_PAUSE") != "1":
        try:
            input("回车退出")
        except EOFError:
            pass

if __name__ == "__main__":
    main()
