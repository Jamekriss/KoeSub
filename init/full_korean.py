# -*- coding: utf-8 -*-
"""韩语视频/歌曲 → 简体中文字幕（独立入口，不改动日语主流程）。

用法：
  python full_korean.py "视频.mp4" [--asr moss|c2|c2nano|v3|turbo]
        [--mt gal37vk|gal4vk|galvk|hymt7|hymt|qwen3vl8bvk]
        [--outdir 目录] [--flat] [--fmt srt,ass] [--preset 11]

默认：MOSS（韩语，3 句测试 CER 0）识别 → Sakura-Galtransl-7B-v3.7/VK 翻译。
输出：`<标题>.ko-zh.srt`（韩中双语）、`<标题>.ko-zh.ass`（中文主轨+韩语副轨）、
      `<标题>.zh.srt`（纯中文）。--flat 时另写同名的 `<视频名>.srt/.ass`。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
FFMPEG = HERE / "models" / "runtime" / "ffmpeg.exe"
ASR_HELPER = HERE / "korean_asr.py"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

ASR_LABEL = {
    "moss": "MOSS-Transcribe-Diarize-0.9B（韩语）",
    "c2": "Cohere-Transcribe-2.0（C2）",
    "c2nano": "Cohere-Transcribe-2.0-Nano",
    "v3": "Whisper large-v3",
    "turbo": "Whisper large-v3-turbo",
}
MT_LABEL = {
    "gal37vk": "Sakura-Galtransl-7B-v3.7 / Vulkan",
    "gal4vk": "GalTransl-v4-4B / Vulkan",
    "galvk": "GalTransl-7B-v2.6 / Vulkan",
    "hymt7": "Hy-MT3-7B",
    "hymt": "Hy-MT3-30B（慢）",
    "qwen3vl8bvk": "Qwen3-VL-8B-Instruct / Vulkan",
}


def _log(msg):
    print(msg, flush=True)


def _extract_wav(video: Path, dst: Path):
    if not FFMPEG.exists():
        raise RuntimeError("找不到 ffmpeg：%s" % FFMPEG)
    cmd = [str(FFMPEG), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
           "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0 or not dst.exists():
        raise RuntimeError("提取音轨失败：%s" % (p.stdout or "")[-500:])


def _run_asr(wav: Path, engine: str, td: Path):
    out_json = td / "asr.json"
    cmd = [sys.executable, "-X", "utf8", str(ASR_HELPER),
           "--wav", str(wav), "--out", str(out_json), "--engine", engine]
    _log("[韩语→中文] 识别模型：%s" % ASR_LABEL.get(engine, engine))
    p = subprocess.run(cmd, cwd=str(BASE))
    if p.returncode != 0 or not out_json.exists():
        raise RuntimeError("韩语 ASR 失败（exit=%s）" % p.returncode)
    obj = json.loads(out_json.read_text(encoding="utf-8"))
    segs = []
    for s in obj.get("segments") or []:
        txt = re.sub(r"\s+", " ", str(s.get("text", "") or "")).strip()
        if not txt:
            continue
        st, en = float(s.get("start", 0.0) or 0.0), float(s.get("end", 0.0) or 0.0)
        if en <= st:
            en = st + 1.0
        segs.append({"start": st, "end": en, "text": txt})
    return obj, segs


def _translate(segs, mt_kind: str, preset: str):
    import sub as S  # noqa: E402

    _log("[韩语→中文] 翻译模型：%s（预设 %s）" % (MT_LABEL.get(mt_kind, mt_kind), preset))
    tr = S.Translator(kind=mt_kind, preset=str(preset), n_ctx=4096)
    zh = []
    t0 = time.time()
    try:
        for i, s in enumerate(segs, 1):
            ko = s["text"]
            try:
                out = tr.en(ko)
            except Exception as e:
                _log("  第 %d 句翻译异常：%s" % (i, e))
                out = ""
            out = re.sub(r"\s+", " ", str(out or "")).strip()
            if not out:
                _log("  警告：第 %d 句译文为空，保留韩语原文" % i)
                out = ko
            zh.append({"start": s["start"], "end": s["end"], "text": out})
    finally:
        try:
            tr.close()
        except Exception:
            pass
    _log("[韩语→中文] 翻译完成：%d 句 / %.1fs" % (len(zh), time.time() - t0))
    return zh


def _write_outputs(video: Path, segs, zh, outdir: Path, flat: bool, fmts):
    import sub as S  # noqa: E402

    outdir.mkdir(parents=True, exist_ok=True)
    try:
        from out_ts import file_suffix as _ts_suffix
    except Exception:
        def _ts_suffix(): return ""
    stem = video.stem + _ts_suffix()
    outputs = []
    # 双语基名：ko-zh；纯中文：zh
    base = outdir / (stem if flat else stem + ".ko-zh")
    if "srt" in fmts:
        p = base.with_suffix(".srt")
        S.write_srt(zh, str(p), bilingual=segs)
        outputs.append(p)
        p_zh = outdir / (stem + ".zh.srt")
        S.write_srt(zh, str(p_zh))
        outputs.append(p_zh)
    if "ass" in fmts:
        p = base.with_suffix(".ass")
        S.write_ass(zh, str(p), bilingual=segs)
        outputs.append(p)
    return outputs


VIDEO_EXT = {".mp4", ".mkv", ".m4v", ".avi", ".mov", ".webm", ".flv", ".wmv", ".ts", ".m2ts"}


def _process_one(video: Path, a, fmts):
    outdir = video.parent if a.same_dir else Path(a.outdir)
    t_all = time.time()
    _log("=" * 60)
    _log("韩语转中文：%s" % video.name)
    _log("识别=%s ｜ 翻译=%s ｜ 输出=%s" % (ASR_LABEL[a.asr], MT_LABEL[a.mt], outdir))
    tests_dir = BASE / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    td = Path(tempfile.mkdtemp(prefix="korean_", dir=str(tests_dir)))
    try:
        wav = td / "audio16k.wav"
        _extract_wav(video, wav)
        asr_obj, segs = _run_asr(wav, a.asr, td)
        if not segs:
            raise RuntimeError("没有识别到任何韩语语音")
        _log("[韩语→中文] 识别 %d 段（加载 %.1fs / 推理 %.1fs）" % (
            len(segs), float(asr_obj.get("load_s", 0)), float(asr_obj.get("run_s", 0))))
        for s in segs:
            _log("  %6.2f → %6.2f  %s" % (s["start"], s["end"], s["text"]))
        zh = _translate(segs, a.mt, a.preset)
        outs = _write_outputs(video, segs, zh, outdir, a.flat, fmts)
        _log("[韩语→中文] 完成 %.1fs，输出：" % (time.time() - t_all))
        for p in outs:
            _log("  %s" % p)
        _log("=" * 60)
        return 0
    finally:
        if not a.keep_wav:
            shutil.rmtree(td, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--asr", default="turbo",
                    choices=["moss", "c2", "c2nano", "v3", "turbo"])
    ap.add_argument("--mt", default="gal37vk", choices=list(MT_LABEL.keys()))
    ap.add_argument("--outdir", default=str(BASE / "字幕库"))
    ap.add_argument("--flat", action="store_true", help="输出与视频同名（无语言后缀）")
    ap.add_argument("--same-dir", action="store_true", help="输出到视频同目录")
    ap.add_argument("--fmt", default="srt,ass")
    ap.add_argument("--preset", default="11")
    ap.add_argument("--keep-wav", action="store_true")
    ap.add_argument("--force", action="store_true", help="兼容 GUI；每次均重新识别")
    a = ap.parse_args(argv)

    src = Path(a.video).expanduser().resolve()
    fmts = [x.strip().lower() for x in a.fmt.split(",") if x.strip()]
    if src.is_dir():
        videos = sorted([p for p in src.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT],
                        key=lambda p: p.name.lower())
        if not videos:
            raise SystemExit("文件夹里没有可处理的视频：%s" % src)
        rc = 0
        for i, v in enumerate(videos, 1):
            _log("[%d/%d] %s" % (i, len(videos), v.name))
            try:
                _process_one(v, a, fmts)
            except Exception as e:
                rc = 1
                _log("[失败] %s：%s" % (v.name, e))
        return rc
    if not src.is_file():
        raise SystemExit("找不到输入视频：%s" % src)
    return _process_one(src, a, fmts)


if __name__ == "__main__":
    raise SystemExit(main())