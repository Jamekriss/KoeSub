# -*- coding: utf-8 -*-
"""KoeSub 多语言语音 → 字幕（通用入口）。

用一个入口覆盖：任意 ASR 支持语言 → 任意翻译模型支持语言 → 可选双语排布。
只用当前引擎/翻译模型真正支持的语言，选错会提前给出明确提示，不等到模型加载才崩。

用法：
  python full_multilang.py "视频.mp4" --asr turbo --src auto --dst zh-Hans \
      --mt qwen3vl8bvk --layout bi_src_top --flat --same-dir --fmt srt,ass
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
FFMPEG = HERE / "models" / "runtime" / "ffmpeg.exe"
ASR_HELPER = HERE / "korean_asr.py"

import lang_support as LS  # noqa: E402

ASR_LABEL = {
    "moss": "MOSS 0.9B",
    "c2": "Cohere Transcribe 2.0",
    "c2nano": "Cohere Transcribe 2.0 Nano",
    "v3": "Whisper large-v3",
    "turbo": "Whisper large-v3-turbo",
}
MT_LABEL = {
    "gal37vk": "Sakura-Galtransl-7B-v3.7 / Vulkan",
    "gal4vk": "GalTransl-v4-4B / Vulkan",
    "galvk": "GalTransl-7B-v2.6 / Vulkan",
    "hymt7": "Hy-MT3-7B",
    "hymt": "Hy-MT3-30B（慢）",
    "qwen3vl8bvk": "Qwen3-VL-8B-Instruct / Vulkan（通用多语）",
}
VIDEO_EXT = {".mp4", ".mkv", ".m4v", ".avi", ".mov", ".webm", ".flv", ".wmv", ".ts", ".m2ts"}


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


def _run_asr(wav: Path, engine: str, src: str, td: Path):
    out_json = td / "asr.json"
    cmd = [sys.executable, "-X", "utf8", str(ASR_HELPER),
           "--wav", str(wav), "--out", str(out_json), "--engine", engine, "--lang", src]
    _log("[多语] 识别：%s ｜ 源语言=%s" % (ASR_LABEL.get(engine, engine), LS.asr_lang_label(src)))
    p = subprocess.run(cmd, cwd=str(BASE))
    if p.returncode != 0 or not out_json.exists():
        raise RuntimeError("ASR 失败（exit=%s）" % p.returncode)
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


_GENERIC_SYS = (
    "你是专业的字幕组翻译。把{src}字幕翻译成{dst}，保持原意、人名和语气自然；"
    "只输出译文，不要解释，不要保留原文，不要加引号或括号注释。"
)


def _clean_generic(t: str) -> str:
    t = str(t or "").strip()
    t = re.sub(r"<think>.*?</think>", "", t, flags=re.S | re.I)
    t = re.sub(r"<\|[^>]*\|?>", "", t)
    t = re.sub(r"</?think>", "", t, flags=re.I)
    t = re.sub(r"^\s*(?:译文|翻译|翻译结果|Translation)\s*[：:]\s*", "", t, flags=re.I)
    t = t.strip().strip('"“”「」『』')
    # 模型有时把整段包成 Markdown 代码块或列表符号
    t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    t = re.sub(r"^\s*(?:[-*•]|\d{1,2}[.、)])\s+", "", t)
    t = re.sub(r"[ \t]{2,}", " ", t).strip()
    return t


def _generic_sys(src: str, dst: str) -> str:
    return _GENERIC_SYS.format(src=LS.asr_lang_label(src), dst=LS.target_label(dst))


def _translate_generic(segs, tr, src: str, dst: str):
    texts = [s["text"] for s in segs]
    out: list[str] = []
    batch_size = 6
    for start in range(0, len(texts), batch_size):
        chunk = texts[start:start + batch_size]
        got: dict[int, str] = {}
        if len(chunk) == 1:
            raw = tr._chat("翻译以下字幕，只输出译文：\n" + chunk[0], max_tokens=384, timeout=180)
            got[1] = _clean_generic(raw)
        else:
            body = "\n".join("%d.%s" % (i + 1, t) for i, t in enumerate(chunk))
            q = (body + "\n\n请输出 %d 行编号译文，格式：1.译文；只输出译文，不解释，不合并、不拆分。" % len(chunk))
            try:
                raw = tr._chat(q, max_tokens=min(1536, max(384, 90 * len(chunk))), timeout=180)
            except Exception:
                raw = ""
            for line in str(raw or "").splitlines():
                m = re.match(r"^\s*(\d{1,2})\s*[.、)．]\s*(.+?)\s*$", line)
                if m:
                    got[int(m.group(1))] = _clean_generic(m.group(2))
        for i, text in enumerate(chunk, 1):
            val = got.get(i, "")
            if not val:
                # 批量格式没对齐时逐句补翻，避免直接丢译文
                try:
                    val = _clean_generic(tr._chat("翻译以下字幕，只输出译文：\n" + text,
                                                  max_tokens=384, timeout=180))
                except Exception:
                    val = ""
            out.append(val)
    return [{"start": s["start"], "end": s["end"], "text": (out[i] or s["text"])}
            for i, s in enumerate(segs)]


def _translate(segs, src: str, dst: str, mt_kind: str, preset: str):
    import sub as S  # noqa: E402

    _log("[多语] 翻译：%s （%s → %s）" % (MT_LABEL.get(mt_kind, mt_kind),
                                          LS.asr_lang_label(src), LS.target_label(dst)))
    tr = S.Translator(kind=mt_kind, preset=str(preset), n_ctx=4096)
    t0 = time.time()
    try:
        # 日→简中沿用原有 Sakura/GalTransl 精翻；其余语言对走通用多语提示
        if src == "ja" and dst == "zh-Hans" and mt_kind not in ("qwen3vl8bvk", "qwen3vl8b"):
            res = S.translate_segs(segs, tr)
            for i, d in enumerate(res):
                val = re.sub(r"\s+", " ", str(d.get("text", "") or "")).strip()
                d["text"] = val or segs[i]["text"]
                d["start"], d["end"] = segs[i]["start"], segs[i]["end"]
            return res
        tr.sys = _generic_sys(src, dst)
        return _translate_generic(segs, tr, src, dst)
    finally:
        try:
            tr.close()
        except Exception:
            pass
        _log("[多语] 翻译完成：%d 句 / %.1fs" % (len(segs), time.time() - t0))


# ---------------------------------------------------------------- 输出
def _ts_srt(t):
    t = max(0.0, float(t))
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ts_ass(t):
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    return f"{h:d}:{m:02d}:{t % 60:05.2f}"


def _ass_escape(x):
    x = (x or "").replace("\r", "").replace("\n", "\\N")
    return x.replace("{", "\\{").replace("}", "\\}")


_ASS_STYLES = "\n".join([
    "Style: Default,Microsoft YaHei,62,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,1,0,0,0,100,100,1,0,1,1,1,2,20,20,28,1",
    "Style: Top,Microsoft YaHei,46,&H00D8D8D8,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,8,20,20,22,1",
])


def _write_srt(segs, trs, path: Path, layout: str):
    with path.open("w", encoding="utf-8-sig") as f:
        for i, s in enumerate(segs, 1):
            src = str(s.get("text", "")).strip()
            dst = str(trs[i - 1].get("text", "")).strip() if i - 1 < len(trs) else src
            if layout == "src":
                txt = src
            elif layout == "dst":
                txt = dst or src
            elif layout == "bi_dst_top":
                txt = (dst or src) + "\n" + src
            else:
                txt = src + "\n" + (dst or src)
            f.write(f"{i}\n{_ts_srt(s['start'])} --> {_ts_srt(s['end'])}\n{txt}\n\n")


def _write_ass(segs, trs, path: Path, layout: str):
    import sub as S  # noqa: E402

    head = S.ASS_HEAD.format(title=path.stem, styles=_ASS_STYLES)
    with path.open("w", encoding="utf-8-sig") as f:
        f.write(head)
        for i, s in enumerate(segs, 1):
            st, en = _ts_ass(s["start"]), _ts_ass(s["end"])
            src = str(s.get("text", "")).strip()
            dst = str(trs[i - 1].get("text", "")).strip() if i - 1 < len(trs) else src
            if layout == "src":
                if src:
                    f.write(f"Dialogue: 0,{st},{en},Default,,0,0,0,,{_ass_escape(src)}\n")
            elif layout == "dst":
                if dst or src:
                    f.write(f"Dialogue: 0,{st},{en},Default,,0,0,0,,{_ass_escape(dst or src)}\n")
            elif layout == "bi_dst_top":
                if dst or src:
                    f.write(f"Dialogue: 0,{st},{en},Top,,0,0,0,,{_ass_escape(dst or src)}\n")
                if src:
                    f.write(f"Dialogue: 0,{st},{en},Default,,0,0,0,,{_ass_escape(src)}\n")
            else:
                if src:
                    f.write(f"Dialogue: 0,{st},{en},Top,,0,0,0,,{_ass_escape(src)}\n")
                if dst or src:
                    f.write(f"Dialogue: 0,{st},{en},Default,,0,0,0,,{_ass_escape(dst or src)}\n")


def _write_outputs(video: Path, segs, trs, outdir: Path, flat: bool, fmts, src: str, dst: str, layout: str):
    outdir.mkdir(parents=True, exist_ok=True)
    try:
        from out_ts import file_suffix as _ts_suffix
    except Exception:
        def _ts_suffix(): return ""
    stem = video.stem + _ts_suffix()
    base = outdir / (stem if flat else "%s.%s-%s" % (stem, src, dst))
    outputs = []
    if "srt" in fmts:
        p = base.with_suffix(".srt")
        _write_srt(segs, trs, p, layout=layout)
        outputs.append(p)
    if "ass" in fmts:
        p = base.with_suffix(".ass")
        _write_ass(segs, trs, p, layout=layout)
        outputs.append(p)
    # 同时保留纯译文轨，方便只想要中文/日文的用户
    if layout.startswith("bi_") and "srt" in fmts:
        p2 = outdir / (("%s.%s.srt" % (stem, dst)) if flat else ("%s.%s.srt" % (stem, dst)))
        _write_srt(segs, trs, p2, layout="dst")
        outputs.append(p2)
    return outputs



def _process_one(video: Path, a, fmts):
    outdir = video.parent if a.same_dir else Path(a.outdir)
    t_all = time.time()
    _log("=" * 62)
    _log("多语言字幕：%s" % video.name)
    _log("识别=%s ｜ 源语言=%s ｜ 翻译=%s ｜ 目标=%s ｜ 排布=%s" % (
        ASR_LABEL.get(a.asr, a.asr), LS.asr_lang_label(a.src),
        MT_LABEL.get(a.mt, a.mt), LS.target_label(a.dst), LS.layout_label(a.layout)))
    _log("输出=%s" % outdir)
    td = Path(tempfile.mkdtemp(prefix="multilang_", dir=str(BASE / "tests")))
    try:
        wav = td / "audio16k.wav"
        _extract_wav(video, wav)
        asr_obj, segs = _run_asr(wav, a.asr, a.src, td)
        if not segs:
            raise RuntimeError("没有识别到任何语音；请确认音频不是纯音乐、源语言与音频一致")
        _log("[多语] 识别 %d 段（加载 %.1fs / 推理 %.1fs）" % (
            len(segs), float(asr_obj.get("load_s", 0)), float(asr_obj.get("run_s", 0))))
        for s in segs:
            _log("  %6.2f → %6.2f  %s" % (s["start"], s["end"], s["text"]))
        if a.layout == "src":
            trs = [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in segs]
            _log("[多语] 排布=只要原文，跳过翻译（更快）")
        else:
            trs = _translate(segs, a.src, a.dst, a.mt, a.preset)
        outs = _write_outputs(video, segs, trs, outdir, a.flat, fmts, a.src, a.dst, a.layout)
        _log("[多语] 完成 %.1fs，输出：" % (time.time() - t_all))
        for p in outs:
            _log("  %s" % p)
        _log("=" * 62)
        return 0
    finally:
        if not a.keep_wav:
            shutil.rmtree(td, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--asr", default="turbo", choices=list(ASR_LABEL.keys()))
    ap.add_argument("--src", default="ko", help="源语言代码；auto 仅 Whisper 支持")
    ap.add_argument("--dst", default="zh-Hans", choices=list(LS.TARGETS.keys()))
    ap.add_argument("--mt", default="qwen3vl8bvk", choices=list(MT_LABEL.keys()))
    ap.add_argument("--layout", default="bi_src_top", choices=list(LS.LAYOUTS.keys()))
    ap.add_argument("--outdir", default=str(BASE / "字幕输出"))
    ap.add_argument("--flat", action="store_true", help="输出与视频同名（无语言后缀）")
    ap.add_argument("--same-dir", action="store_true", help="输出到视频同目录")
    ap.add_argument("--fmt", default="srt,ass")
    ap.add_argument("--preset", default="11")
    ap.add_argument("--keep-wav", action="store_true")
    ap.add_argument("--force", action="store_true", help="兼容 GUI；每次均重新识别")
    a = ap.parse_args(argv)

    LS.validate_asr(a.asr, a.src)
    if a.layout != "src":
        LS.validate_mt(a.mt, a.src, a.dst)

    src = Path(a.video).expanduser().resolve()
    fmts = [x.strip().lower() for x in a.fmt.split(",") if x.strip()]
    (BASE / "tests").mkdir(parents=True, exist_ok=True)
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