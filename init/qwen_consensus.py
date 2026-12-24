# -*- coding: utf-8 -*-
"""Qwen3-ASR-1.7B-JA-Anime-Galgame 第二意见（可选，SUBAUTO_MOSS_CONSENSUS=hwq）。

需在装有 torch 与 transformers 的 Python 环境中运行。
输入 manifest JSON: [{"i": idx, "wav": path}]
输出 JSON: {"load_s":..., "run_s":..., "items":[{"i":...,"text":...}]}
"""
from __future__ import annotations

import json
import settings as _st
import os
import sys
import time

import soundfile as sf
import torch


def main():
    if len(sys.argv) < 3:
        print("usage: qwen_consensus.py manifest.json out.json")
        return 2
    manifest = json.load(open(sys.argv[1], encoding="utf-8"))
    out_path = sys.argv[2]
    mp = str(_st.model_path("asr", "03_Qwen3系", "Qwen3-ASR-1.7B-JA-Anime-Galgame"))
    try:
        from qwen_asr import Qwen3ASRModel
    except Exception as e:
        json.dump({"error": f"import qwen_asr failed: {e}"}, open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
        return 1
    t0 = time.time()
    try:
        model = Qwen3ASRModel.from_pretrained(mp, dtype=torch.bfloat16, device_map="cuda:0",
                                              max_inference_batch_size=1, max_new_tokens=256)
    except Exception as e:
        json.dump({"error": f"load qwen failed: {e}"}, open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
        return 1
    load_s = round(time.time() - t0, 1)
    out = []
    t1 = time.time()
    for it in manifest:
        idx, wav = it.get("i"), it.get("wav")
        txt = ""
        try:
            audio, sr = sf.read(wav, dtype="float32", always_2d=True)
            audio = audio.mean(axis=1)
            r = model.transcribe(audio=(audio, sr), language="Japanese")
            txt = r[0].text.strip()
        except Exception as e:
            print(f"[qwen] seg {idx} failed: {e}", file=sys.stderr, flush=True)
        out.append({"i": idx, "text": txt})
    try:
        del model
        torch.cuda.empty_cache()
    except Exception:
        pass
    json.dump({"load_s": load_s, "run_s": round(time.time() - t1, 1), "items": out},
              open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
