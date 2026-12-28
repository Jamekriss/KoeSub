# -*- coding: utf-8 -*-
"""韩语 ASR 子进程：给 full_korean.py 提供统一 JSON 分段输出。

用法：
  python korean_asr.py --wav xxx.wav --out out.json --engine moss|c2|c2nano|v3|turbo

输出 JSON: {"engine":..., "load_s":..., "run_s":..., "segments":[{"start":0.0,"end":1.0,"text":"..."}]}
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
ASR_ROOT = HERE / "models" / "asr"
GPU_LIBS = HERE / "models" / "runtime" / "gpu_libs"
COHERE_PY = BASE / "env_cohere" / "Scripts" / "python.exe"
COHERE_FULL = ASR_ROOT / "07.cohere-transcribe-2.0"
COHERE_NANO = ASR_ROOT / "07.cohere-transcribe-2.0-nano"
COHERE_SCRIPT = HERE / "cohere_asr.py"
WHISPER_ROOT = ASR_ROOT / "02_Whisper系" / "whisper"


def _noop(*_a, **_k):
    return None


def _add_gpu_dlls():
    if not GPU_LIBS.is_dir():
        return
    os.environ["PATH"] = str(GPU_LIBS) + ";" + os.environ.get("PATH", "")
    try:
        os.add_dll_directory(str(GPU_LIBS))
    except Exception:
        pass


def _moss(wav: str, lang: str = "ko"):
    sys.path.insert(0, str(HERE))
    import moss_asr as M

    t0 = time.time()
    model, proc = M.load(log=_noop)
    load_s = round(time.time() - t0, 1)
    t1 = time.time()
    segs = M.transcribe_wav(wav, model, proc, lang=lang, log=_noop)
    run_s = round(time.time() - t1, 1)
    out = []
    for s in segs or []:
        txt = str(s.get("text", "") or "").strip()
        if not txt:
            continue
        out.append({"start": round(float(s.get("start", 0.0) or 0.0), 3),
                    "end": round(float(s.get("end", 0.0) or 0.0), 3), "text": txt})
    try:
        del model, proc
    except Exception:
        pass
    return load_s, run_s, out


def _cohere_fix_spacing(segs, chunks):
    """Cohere 对齐 token 会去掉韩语空格；按原文 chunk 把空格还回去。"""
    if not chunks:
        return segs
    fixed = []
    for s in segs:
        st, en = float(s.get("start", 0.0)), float(s.get("end", 0.0))
        txt = str(s.get("text", "") or "").strip()
        clean = re.sub(r"\s+", "", txt)
        # 找覆盖该段中点/起点的 chunk
        c = None
        for ch in chunks:
            a, b = float(ch.get("a", 0.0)), float(ch.get("b", 0.0))
            if a - 0.05 <= st <= b + 0.05 or (a <= (st + en) / 2.0 <= b):
                c = ch
                break
        if c and clean:
            original = str(c.get("text", "") or "")
            # 去掉标点后按字符建映射，保留原始空格
            omap = []
            oclean = ""
            for i, chch in enumerate(original):
                if chch.isspace():
                    continue
                if re.match(r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318fA-Za-z0-9]", chch):
                    oclean += chch
                    omap.append(i)
            pos = oclean.find(clean)
            if pos >= 0 and len(clean) <= len(oclean):
                a_i = omap[pos]
                b_i = omap[pos + len(clean) - 1] + 1
                txt = original[a_i:b_i].strip()
        fixed.append({"start": s["start"], "end": s["end"], "text": txt})
    return fixed


def _cohere(wav: str, model: Path, lang: str = "ko"):
    if not COHERE_PY.exists():
        raise RuntimeError("缺少 Cohere 隔离环境：%s" % COHERE_PY)
    if not model.is_dir():
        raise RuntimeError("缺少 Cohere 模型：%s" % model)
    with tempfile.TemporaryDirectory(prefix="korean_c2_") as td:
        out_json = Path(td) / "cohere.json"
        t0 = time.time()
        cmd = [str(COHERE_PY), "-X", "utf8", str(COHERE_SCRIPT),
               "--wav", wav, "--out", str(out_json), "--model", str(model),
               "--language", lang, "--gap", "0.42"]
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace")
        if p.returncode != 0 or not out_json.exists():
            tail = "\n".join((p.stdout or "").splitlines()[-8:])
            raise RuntimeError("Cohere 识别失败（exit=%s）：%s" % (p.returncode, tail))
        obj = json.loads(out_json.read_text(encoding="utf-8"))
        segs = obj.get("segments") or []
        chunks = obj.get("chunks") or []
        out = []
        for s in segs:
            txt = str(s.get("text", "") or "").strip()
            if txt:
                out.append({"start": round(float(s.get("start", 0.0) or 0.0), 3),
                            "end": round(float(s.get("end", 0.0) or 0.0), 3), "text": txt})
        if lang == "ko":
            out = _cohere_fix_spacing(out, chunks)
        return round(float(obj.get("load_s", 0.0) or 0.0), 1), round(float(obj.get("asr_s", 0.0) or 0.0), 1), out


def _whisper(wav: str, subdir: str, lang: str = "ko"):
    _add_gpu_dlls()
    from faster_whisper import WhisperModel

    mp = WHISPER_ROOT / subdir
    if not (mp / "model.bin").exists():
        raise RuntimeError("缺少 Whisper 模型：%s" % mp)
    t0 = time.time()
    model = WhisperModel(str(mp), device="cuda", compute_type="float16")
    load_s = round(time.time() - t0, 1)
    t1 = time.time()
    segs, _info = model.transcribe(wav, language=None if lang == "auto" else lang, beam_size=5, vad_filter=False,
                                   condition_on_previous_text=False, without_timestamps=False)
    out = []
    for s in segs:
        txt = str(s.text or "").strip()
        if txt:
            out.append({"start": round(float(s.start), 3), "end": round(float(s.end), 3), "text": txt})
    run_s = round(time.time() - t1, 1)
    try:
        del model
    except Exception:
        pass
    return load_s, run_s, out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--engine", default="moss",
                    choices=["moss", "c2", "cohere", "c2nano", "cohere-nano", "v3", "turbo"])
    ap.add_argument("--lang", default="ko", help="源语言代码；auto 仅 Whisper 支持")
    a = ap.parse_args(argv)
    eng = a.engine
    if eng == "cohere":
        eng = "c2"
    if eng == "cohere-nano":
        eng = "c2nano"
    if eng == "moss":
        load_s, run_s, segs = _moss(a.wav, a.lang)
    elif eng == "c2":
        load_s, run_s, segs = _cohere(a.wav, COHERE_FULL, a.lang)
    elif eng == "c2nano":
        load_s, run_s, segs = _cohere(a.wav, COHERE_NANO, a.lang)
    elif eng == "v3":
        load_s, run_s, segs = _whisper(a.wav, "large-v3", a.lang)
    else:
        load_s, run_s, segs = _whisper(a.wav, "large-v3-turbo", a.lang)
    obj = {"engine": eng, "lang": a.lang, "load_s": load_s, "run_s": run_s, "segments": segs}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    print("[多语ASR] %s / %s：%d 段 / 加载 %.1fs / 推理 %.1fs" % (eng, a.lang, len(segs), load_s, run_s), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())