# -*- coding: utf-8 -*-
"""独立进程 Whisper large-v3 第二意见转写（供 consensus_asr 调用）。

必须独立进程运行：主进程的 torch/MOSS CUDA 上下文与 ctranslate2 同进程时，
faster-whisper 会退化到 CPU（~6 分钟/片）；独立进程 GPU fp16 约 10~15s 加载 +
0.15x 实时。输入输出均为 JSON 文件路径，避免命令行长度/编码问题。
"""
from __future__ import annotations

import json
import settings as _st
import os
import sys
import time

INIT = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(INIT)


def _fix_dll():
    try:
        _cands = [os.path.join(BASE, "env", "Lib", "site-packages", "torch", "lib"),
                  os.path.join(os.path.dirname(os.path.dirname(sys.executable)), "Lib", "site-packages", "torch", "lib")]
        for tl in _cands:
            if os.path.isdir(tl):
                os.add_dll_directory(tl)
                if tl.lower() not in os.environ.get("PATH", "").lower():
                    os.environ["PATH"] = tl + os.pathsep + os.environ.get("PATH", "")
                break
    except Exception:
        pass
    try:
        gl = str(_st.model_path("runtime", "gpu_libs"))
        if os.path.isdir(gl) and gl.lower() not in os.environ.get("PATH", "").lower():
            os.environ["PATH"] = gl + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass


def main():
    if len(sys.argv) < 3:
        print("usage: fw_consensus.py manifest.json out.json")
        return 2
    _fix_dll()
    manifest = json.load(open(sys.argv[1], encoding="utf-8"))
    out_path = sys.argv[2]
    mw = str(_st.model_path("asr", "02_Whisper系", "whisper", "large-v3"))
    try:
        from faster_whisper import WhisperModel
    except Exception as e:
        json.dump({"error": f"import faster_whisper failed: {e}"}, open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
        return 1
    t0 = time.time()
    try:
        model = WhisperModel(mw, device="cuda", compute_type="float16", local_files_only=True)
    except Exception as e:
        json.dump({"error": f"load whisper failed: {e}"}, open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
        return 1
    load_s = round(time.time() - t0, 1)
    out = []
    t1 = time.time()
    for it in manifest:
        idx = it.get("i")
        wav = it.get("wav")
        txt = ""
        try:
            segs, _info = model.transcribe(wav, language="ja", beam_size=5, vad_filter=False,
                                           condition_on_previous_text=False)
            txt = "".join(x.text for x in segs).strip()
        except Exception as e:
            txt = ""
            print(f"[fw] seg {idx} failed: {e}", file=sys.stderr, flush=True)
        out.append({"i": idx, "text": txt})
    try:
        del model
    except Exception:
        pass
    json.dump({"load_s": load_s, "run_s": round(time.time() - t1, 1), "items": out},
              open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
