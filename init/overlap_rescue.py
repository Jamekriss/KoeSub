# -*- coding: utf-8 -*-
"""重叠音轨 / 枪战 / 多人抢话 定点救援工具。

做法：截取可疑时间段 → BS-Roformer 提取干净人声 → 只对人声跑 MOSS 重识。
只用于可疑段（默认不跑全片），避免整片分离拖慢生产流程。

用法：
  python init\\overlap_rescue.py "视频.mkv" --start 150 --end 180
  python init\\overlap_rescue.py "视频.mkv" --start 150 --end 180 --no-sep   # 基线：不分离直接重识
  python init\\overlap_rescue.py "视频.mkv" --start 150 --end 180 --series "示例作品"
输出：运行记录\\重叠救援\\<视频名>_<start>-<end>[ _sep|_nosep ]\\*.tsv / *.txt
"""
import os
import sys
import re
import time
import argparse
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import settings as _st

FFMPEG = str(_st.model_path("runtime", "ffmpeg.exe"))
if not os.path.isfile(FFMPEG):
    FFMPEG = "ffmpeg"


def _safe(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name).strip()[:80]


def extract_clip(video, start, end, out_wav, pad=8.0):
    dur = None
    try:
        out = subprocess.check_output([FFMPEG, "-i", video], stderr=subprocess.STDOUT, text=True,
                                      encoding="utf-8", errors="ignore")
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", out)
        if m:
            dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    a = max(0.0, float(start) - pad)
    b = float(end) + pad
    if dur:
        b = min(b, dur)
    cmd = [FFMPEG, "-y", "-v", "quiet", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", video,
           "-vn", "-ac", "2", "-ar", "44100", out_wav]
    subprocess.run(cmd, check=False)
    return a, b


def main():
    ap = argparse.ArgumentParser(description="重叠音轨定点救援：BS-Roformer 人声分离 + MOSS 重识")
    ap.add_argument("video")
    ap.add_argument("--start", type=float, required=True, help="可疑段起点（秒）")
    ap.add_argument("--end", type=float, required=True, help="可疑段终点（秒）")
    ap.add_argument("--series", default=None, help="番剧名（用于载入词库/术语提示）")
    ap.add_argument("--out", default=None)
    ap.add_argument("--no-sep", action="store_true", help="不分离人声，直接对原始音频跑 MOSS（基线）")
    ap.add_argument("--no-moss", action="store_true", help="只导出分离后的人声 wav，不跑 MOSS")
    ap.add_argument("--lang", default="ja")
    a = ap.parse_args()

    tag = "nosep" if a.no_sep else "sep"
    out_dir = a.out or os.path.join(ROOT, "运行记录", "重叠救援",
                                     _safe(os.path.splitext(os.path.basename(a.video))[0]) + f"_{int(a.start)}-{int(a.end)}_{tag}")
    os.makedirs(out_dir, exist_ok=True)
    clip = os.path.join(out_dir, "clip_44k.wav")
    base, end_at = extract_clip(a.video, a.start, a.end, clip)
    print(f"[1/4] 截取 {base:.1f}s ~ {end_at:.1f}s -> {clip}")

    if a.no_sep:
        wav16 = os.path.join(out_dir, "orig16k.wav")
        subprocess.run([FFMPEG, "-y", "-v", "quiet", "-i", clip, "-ac", "1", "-ar", "16000", wav16], check=False)
        vocal44 = None
    else:
        import roformer_sep
        if not roformer_sep.available():
            print("BS-Roformer 不可用；可加 --no-sep 跑基线")
            return 2
        print("[2/4] BS-Roformer 人声分离（8GB 卡请确认没有其他 MOSS/翻译进程占显存）…")
        wav16, others, vocal44 = roformer_sep.separate_vocals_roformer(clip, os.path.join(out_dir, "roformer"))
        if not wav16:
            print("人声分离失败")
            return 3
        print(f"      人声 16k -> {wav16}")
    if a.no_moss:
        print("已按要求跳过 MOSS。")
        return 0

    import moss_asr
    glossary = None
    try:
        if a.series:
            vdir = os.path.join(HERE, "vocab")
            if vdir not in sys.path:
                sys.path.insert(0, vdir)
            import series_terms as ST
            import dict_names as DN
            ST.load_for_source(a.series)
            parts = []
            for k, v in list(getattr(DN, "SERIES_TERMS", {}).items())[:120]:
                if k and v:
                    parts.append(str(k))
            glossary = "、".join(parts) if parts else None
    except Exception as e:
        print(f"词库载入忽略：{e}")

    print("[3/4] 加载 MOSS …")
    t0 = time.time()
    model, proc = moss_asr.load(log=print)
    print(f"      加载 {time.time()-t0:.1f}s")
    print("[4/4] MOSS 重识 …")
    t1 = time.time()
    segs = moss_asr.transcribe_wav(wav16, model, proc, lang=a.lang, target=min(240.0, max(30.0, end_at - base)),
                                   log=print, glossary=glossary,
                                   vocal_ref=vocal44 if not a.no_sep else None)
    print(f"      耗时 {time.time()-t1:.1f}s，{len(segs)} 段")
    tsv = os.path.join(out_dir, "rescue.tsv")
    with open(tsv, "w", encoding="utf-8") as f:
        f.write("start\tend\ttext\n")
        for s in segs:
            st = float(s.get("start", 0)) + base
            en = float(s.get("end", 0)) + base
            f.write(f"{st:.2f}\t{en:.2f}\t{s.get('text','')}\n")
    txt = os.path.join(out_dir, "rescue.ja.txt")
    with open(txt, "w", encoding="utf-8") as f:
        for s in segs:
            st = float(s.get("start", 0)) + base
            print(f"  [{st:7.2f}] {s.get('text','')}")
            f.write(f"[{st:.2f}] {s.get('text','')}\n")
    print(f"结果：{tsv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())