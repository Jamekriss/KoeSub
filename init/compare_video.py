# -*- coding: utf-8 -*-
"""compare_video.py — 生成「参考字幕组 vs 本流水线」对比预览视频（可选打码）。

功能：
  - 左：参考字幕（可选；自动从视频同目录找 参考*.ass，也可 --ref 指定 / --ref none 关闭）
  - 右：本流水线 ASS（自动找 视频同名 .ass / .bilingual.ass，也可 --our 指定）
  - 自动对齐参考字幕时间轴（ref_align.py，不假设参考字幕天然对应视频；尤其片段从关键帧前剪时）
  - 打码选项：none 不打码 / light 薄码（轻度模糊）/ heavy 厚码（重度模糊）；blur 兼容旧参数等同 light
  - 支持 --start / --duration 截取几分钟片段；默认 0s 起 90s

用法：
  python compare_video.py "视频.mkv" [--ref "参考.ass"|none] [--our "输出.ass"]
      [--out "预览.mp4"] [--start 0] [--duration 90] [--mask none|light|heavy]
      [--label-ref "参考字幕组"] [--label-our "本流水线"] [--no-align] [--ref-offset x]
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE) if os.path.basename(HERE).lower() == "init" else HERE
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import settings as _st
FONT = "C\\:/Windows/Fonts/msyh.ttc"
TAG_RE = re.compile(r"\{[^}]*\}")


def _tsec(t):
    h, m, s = t.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _ass_t(t):
    t = max(0.0, t)
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def shift_ass(src, dst, start, dur, time_add=0.0, keep_styles=None):
    raw = open(src, "rb").read()
    txt = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp932"):
        try:
            txt = raw.decode(enc)
            break
        except Exception:
            continue
    if txt is None:
        txt = raw.decode("utf-8", "ignore")
    out = []
    in_events = False
    for ln in txt.splitlines():
        s = ln.rstrip("\r\n")
        if s.startswith("[Events]"):
            in_events = True
            out.append(s)
            continue
        if s.startswith("[") and s.endswith("]"):
            in_events = False
            out.append(s)
            continue
        if not s.startswith("Dialogue:"):
            if s.startswith(("Comment:", "Picture:", "Sound:", "Movie:", "Command:")):
                continue
            out.append(s)
            continue
        p = s[len("Dialogue:"):].strip().split(",", 9)
        if len(p) < 10:
            continue
        sty = p[3].strip()
        if keep_styles is not None and sty not in keep_styles:
            continue
        try:
            st, en = _tsec(p[1]) + time_add, _tsec(p[2]) + time_add
        except Exception:
            continue
        ns, ne = st - start, en - start
        if ne <= 0.02 or ns >= dur - 0.02:
            continue
        ns, ne = max(0.0, ns), min(dur, ne)
        if ne - ns < 0.05:
            continue
        p[1], p[2] = _ass_t(ns), _ass_t(ne)
        out.append("Dialogue:" + ",".join(p))
    open(dst, "w", encoding="utf-8-sig").write("\n".join(out) + "\n")


def _ffmpeg():
    for cand in (str(_st.model_path("runtime", "ffmpeg.exe")),
                 os.path.join(HERE, "models", "runtime", "ffmpeg.exe")):
        if os.path.exists(cand):
            return cand
    return shutil.which("ffmpeg") or "ffmpeg"


def _resolve_our(video, arg):
    if arg:
        if os.path.exists(arg):
            return os.path.abspath(arg)
        raise FileNotFoundError("本流水线 ASS 不存在：%s" % arg)
    d = os.path.dirname(os.path.abspath(video))
    stem = os.path.splitext(os.path.basename(video))[0]
    cands = [os.path.join(d, stem + ext) for ext in (".ass", ".bilingual.ass", ".zh.ass", ".ja.ass", ".简体.ass")]
    for p in cands:
        if os.path.exists(p):
            return p
    # 兜底：同目录中最新的非参考 .ass
    others = [os.path.join(d, f) for f in os.listdir(d)
              if f.lower().endswith(".ass") and not f.startswith("参考") and "推荐" not in f]
    if others:
        return max(others, key=os.path.getmtime)
    raise FileNotFoundError("找不到本流水线 ASS（视频同目录无同名 .ass/.bilingual.ass）")


def _resolve_ref(video, arg):
    if arg and str(arg).strip().lower() in ("none", "off", "0"):
        return ""
    if arg:
        if os.path.exists(arg):
            return os.path.abspath(arg)
        raise FileNotFoundError("参考 ASS 不存在：%s" % arg)
    d = os.path.dirname(os.path.abspath(video))
    if not os.path.isdir(d):
        return ""
    refs = []
    for f in os.listdir(d):
        if not f.lower().endswith(".ass"):
            continue
        if f.startswith("参考") or "推荐" in f or "字幕组" in f:
            refs.append(os.path.join(d, f))
    if not refs:
        return ""
    refs.sort(key=lambda p: (0 if "推荐" in os.path.basename(p) else 1, os.path.basename(p)))
    if len(refs) > 1:
        print("[参考] 同目录发现多个参考字幕，使用：%s（可用 --ref 指定）" % os.path.basename(refs[0]))
    return refs[0]


def _run_ff(cmd, cwd, name):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if p.returncode != 0:
        print("FFMPEG 失败：%s\n%s" % (name, (p.stderr or "")[-2500:]))
        return False
    return True


def make_compare(video, our_ass, ref_ass="", out_mp4="", start=0.0, dur=90.0, mask="none",
                 label_ref="参考字幕组", label_our="本流水线", ref_styles=None, our_styles=None,
                 ref_offset=None, auto_align=True, width=800, height=450, fps=24):
    video = os.path.abspath(video)
    if not os.path.exists(video):
        raise FileNotFoundError("视频不存在：%s" % video)
    if not os.path.exists(our_ass):
        raise FileNotFoundError("本流水线 ASS 不存在：%s" % our_ass)
    wd = os.path.dirname(os.path.abspath(out_mp4)) if out_mp4 else os.path.dirname(video)
    os.makedirs(wd, exist_ok=True)
    if not out_mp4:
        stem = os.path.splitext(os.path.basename(video))[0]
        out_mp4 = os.path.join(wd, "对比预览", stem + "_对比预览.mp4")
    out_mp4 = os.path.abspath(out_mp4)
    os.makedirs(os.path.dirname(out_mp4), exist_ok=True)

    # 自动对齐参考字幕时间轴
    off, score, align_note = 0.0, 0.0, "无参考/未对齐"
    if ref_ass:
        try:
            import ref_align as RA
            if ref_offset is not None:
                off, score = float(ref_offset), 1.0
                align_note = "手动偏移 %+.2fs" % off
            elif auto_align:
                ref_ev = RA.parse_events(ref_ass)
                our_ev = RA.parse_events(our_ass)
                off, score, detail = RA.estimate_offset(ref_ev, our_ev, max_offset=3600.0)
                align_note = "自动对齐 %+.2fs（重合度 %.3f）" % (off, score)
                if score < 0.25:
                    print("[警告] 参考字幕与本流水线重合度仅 %.3f，疑似参考与视频严重不一致；仍按最佳偏移烧录，请人工核对来源" % score)
                    align_note += " ⚠低重合"
            else:
                align_note = "未对齐（关闭自动对齐）"
        except Exception as e:
            print("[警告] 参考字幕自动对齐失败（按 0 偏移）：%s" % e)
            off, score, align_note = 0.0, 0.0, "对齐失败"

    tmp = tempfile.mkdtemp(prefix="cmpv_")
    try:
        our_local = os.path.join(tmp, "our.ass")
        shift_ass(our_ass, our_local, start, dur, 0.0, our_styles)
        cmd = [_ffmpeg(), "-y", "-v", "error", "-ss", "%.3f" % start, "-t", "%.3f" % dur, "-i", video]
        vf_base = ("fps=%d,scale=%d:%d:force_original_aspect_ratio=decrease,"
                   "pad=%d:%d:(ow-iw)/2:(oh-ih)/2,setsar=1" % (fps, width, height, width, height))
        if mask in ("light", "blur"):
            vf_base += ",boxblur=10:2"
        elif mask == "heavy":
            vf_base += ",boxblur=32:3"
        open(os.path.join(tmp, "label_our.txt"), "w", encoding="utf-8").write(label_our)
        if ref_ass:
            ref_local = os.path.join(tmp, "ref.ass")
            shift_ass(ref_ass, ref_local, start, dur, off, ref_styles)
            open(os.path.join(tmp, "label_ref.txt"), "w", encoding="utf-8").write(label_ref)
            flt = (
                f"[0:v]{vf_base},split=2[a][b];\n"
                f"[a]ass=ref.ass[vr0];\n"
                f"[b]ass=our.ass[vo0];\n"
                f"[vr0]drawtext=fontfile='{FONT}':textfile=label_ref.txt:x=16:y=14:fontsize=22:fontcolor=white:borderw=2:bordercolor=black[vr];\n"
                f"[vo0]drawtext=fontfile='{FONT}':textfile=label_our.txt:x=16:y=14:fontsize=22:fontcolor=white:borderw=2:bordercolor=black[vo];\n"
                f"[vr][vo]hstack=inputs=2[v]\n"
            )
            mode = "左右对比（左参考 / 右本流水线）"
        else:
            flt = (
                f"[0:v]{vf_base},ass=our.ass,"
                f"drawtext=fontfile='{FONT}':textfile=label_our.txt:x=16:y=14:fontsize=24:fontcolor=white:borderw=2:bordercolor=black[v]\n"
            )
            mode = "单画面（仅本流水线）"
        open(os.path.join(tmp, "filter.txt"), "w", encoding="utf-8").write(flt)
        cmd += ["-filter_complex_script", "filter.txt", "-map", "[v]", "-map", "0:a?",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", out_mp4]
        ok = _run_ff(cmd, tmp, os.path.basename(out_mp4))
        if not ok:
            return False, {}
        info = {
            "out": out_mp4, "mode": mode, "ref": ref_ass or "", "our": our_ass,
            "offset": off, "score": score, "align": align_note, "mask": mask,
            "start": start, "duration": dur, "size": os.path.getsize(out_mp4),
        }
        print("对比预览完成：%s\n  模式：%s | 参考：%s | %s | 打码：%s | %.0fs 起 %.0fs | %.1fMB" % (
            out_mp4, mode, os.path.basename(ref_ass) if ref_ass else "无", align_note,
            {"none": "不打码", "light": "薄码", "blur": "薄码", "heavy": "厚码"}.get(mask, mask),
            start, dur, os.path.getsize(out_mp4) / 1048576.0))
        return True, info
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="生成参考字幕组 vs 本流水线对比预览视频（可选打码）")
    ap.add_argument("video", nargs="?", default="", help="视频文件（也可用 --video 指定）")
    ap.add_argument("--video", dest="video_opt", default="")
    ap.add_argument("--our", default="", help="本流水线 ASS（默认自动找视频同名 .ass/.bilingual.ass）")
    ap.add_argument("--ref", default="", help="参考字幕 ASS；none=不对比单画面；默认自动找同目录 参考*.ass")
    ap.add_argument("--out", default="", help="输出 MP4（默认 视频目录\\对比预览\\<片名>_对比预览.mp4）")
    ap.add_argument("--start", type=float, default=0.0, help="起始秒（默认 0）")
    ap.add_argument("--duration", type=float, default=90.0, help="预览时长秒（默认 90）")
    ap.add_argument("--mask", choices=["none", "light", "blur", "heavy"], default="none",
                    help="画面打码：none 不打码 / light 薄码 / heavy 厚码（字幕保持清晰；blur 兼容旧参数=薄码）")
    ap.add_argument("--label-ref", default="参考字幕组")
    ap.add_argument("--label-our", default="本流水线")
    ap.add_argument("--ref-styles", default="", help="参考 ASS 只烧这些样式（逗号分隔；默认全部）")
    ap.add_argument("--our-styles", default="", help="本流水线 ASS 只烧这些样式（逗号分隔；默认全部）")
    ap.add_argument("--no-align", action="store_true", help="关闭参考字幕时间轴自动对齐")
    ap.add_argument("--ref-offset", type=float, default=None, help="手动指定参考字幕时间偏移秒（参考+偏移=本流水线）")
    a = ap.parse_args(argv)
    video = a.video or a.video_opt
    if not video:
        ap.error("需要视频路径：python compare_video.py <视频> 或 --video <视频>")
    our = _resolve_our(video, a.our)
    ref = _resolve_ref(video, a.ref)
    rs = [x.strip() for x in a.ref_styles.split(",") if x.strip()] or None
    os_ = [x.strip() for x in a.our_styles.split(",") if x.strip()] or None
    ok, _info = make_compare(video, our, ref, a.out, a.start, a.duration, a.mask,
                             a.label_ref, a.label_our, rs, os_, a.ref_offset, not a.no_align)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())