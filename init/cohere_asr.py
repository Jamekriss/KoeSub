# -*- coding: utf-8 -*-
"""Cohere Transcribe 2.0 离线识别后端（在 env_cohere 隔离环境中运行）。

输入：16k 单声道 WAV
输出：JSON（tokens / chunks / segments / 耗时）
特点：28s 静音点切块，8G 显存 bf16 逐块推理，token 级时间戳（10ms）拼句。
本脚本既可被 full_moss.py（SUBAUTO_ASR_BACKEND=cohere）子进程调用，
也可单独运行：
  env_cohere\\Scripts\\python.exe init\\cohere_asr.py --wav xxx.wav --out xxx.json
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
import time
from pathlib import Path
# env_cohere 使用 ._pth 隔离模式启动时不会自动把脚本目录加入 sys.path，
# 这里显式补上 init 目录，保证 settings / paths 等本地模块在任意路径都能导入。
_INIT_DIR = str(Path(__file__).resolve().parent)
if _INIT_DIR not in sys.path:
    sys.path.insert(0, _INIT_DIR)
import settings as _st

import numpy as np
import soundfile as sf
import torch

INIT = Path(__file__).resolve().parent
BASE = INIT.parent
DEFAULT_MODEL = _st.model_path("asr", "07.cohere-transcribe-2.0")


def _live_ts(x: float) -> str:
    ms = int(round(max(0.0, float(x)) * 1000.0))
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    ms %= 1000
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)

TARGET = 28.0
SEARCH = 4.0
FRAME = 320  # 20ms @16k

PUNCT = set("。、！？!?…―〜～「」『』（）()《》〈〉，,. 　\n\t\r・：:；;\"'—–-")
KEEP_PUNCT = set("。！？!?」")


def split_audio(audio: np.ndarray, sr: int, target: float = TARGET, search: float = SEARCH):
    n = len(audio)
    nfr = n // FRAME
    if nfr <= 0:
        return [(0.0, n / sr)]
    rms = np.sqrt((audio[: nfr * FRAME].reshape(nfr, FRAME) ** 2).mean(axis=1) + 1e-12)
    out = []
    start = 0.0
    total = n / sr
    while total - start > target + search:
        a = int((start + target - search) * sr / FRAME)
        b = int(min(start + target + search, total) * sr / FRAME)
        a = max(a, int(start * sr / FRAME) + 1)
        if b <= a:
            cut = start + target
        else:
            k = a + int(np.argmin(rms[a:b]))
            cut = k * FRAME / sr
        if cut <= start + 8.0:
            cut = start + target
        out.append((start, min(cut, total)))
        start = cut
    out.append((start, total))
    return out


def clean_for_align(t: str) -> str:
    return "".join(c for c in str(t or "") if c not in PUNCT)


def tokenize_chunk(transcript: str, toks: list[dict]) -> list[dict]:
    """给 token 挂上原文标点/引号句界（对齐 token 本身不含标点）。"""
    if not toks:
        return []
    transcript = str(transcript or "")
    s_clean_chars = []
    orig_to_scnt = {}
    cnt = 0
    for i, c in enumerate(transcript):
        orig_to_scnt[i] = cnt
        if c not in PUNCT:
            s_clean_chars.append(c)
            cnt += 1
    orig_to_scnt[len(transcript)] = cnt
    s_clean = "".join(s_clean_chars)
    t_clean = clean_for_align("".join(t.get("w", "") for t in toks))
    tchar_tok = []
    for ti, t in enumerate(toks):
        tchar_tok.extend([ti] * len(clean_for_align(t.get("w", ""))))
    s_to_tok = [None] * len(s_clean)
    sm = difflib.SequenceMatcher(None, t_clean, s_clean, autojunk=False)
    for a, b, size in sm.get_matching_blocks():
        for k in range(size):
            if b + k < len(s_to_tok):
                s_to_tok[b + k] = tchar_tok[a + k]
    # 对齐可能漏掉 1~2 个字符（实测 基礎知識→基知識）：按原文把未对齐字符补回相邻 token，
    # 不改时间戳；否则字幕会出现缺字/半词截断。
    extra_pre = {}
    extra_app = {}
    sm2 = difflib.SequenceMatcher(None, s_clean, t_clean, autojunk=False)
    for tag, i1, i2, _j1, _j2 in sm2.get_opcodes():
        # 以 (s_clean, t_clean) 比较：transcript 有、token 没有时 opcode 是 delete
        if tag != "delete" or i1 >= i2:
            continue
        ins = s_clean[i1:i2]
        ti_next = s_to_tok[i2] if i2 < len(s_to_tok) else None
        ti_prev = s_to_tok[i1 - 1] if i1 > 0 else None
        if ti_next is not None:
            extra_pre[ti_next] = extra_pre.get(ti_next, "") + ins
        elif ti_prev is not None:
            extra_app[ti_prev] = extra_app.get(ti_prev, "") + ins
    punct_after: dict[int, str] = {}
    last_ti = None
    for i, c in enumerate(transcript):
        if c in PUNCT:
            # 句子标点挂到前一个 token；」只有后面紧跟「/行尾时才当句末
            if c in "。！？!?":
                if last_ti is not None:
                    punct_after[last_ti] = punct_after.get(last_ti, "") + c
            elif c == "」":
                nxt = transcript[i + 1] if i + 1 < len(transcript) else ""
                if nxt in ("", "「"):
                    if last_ti is not None:
                        punct_after[last_ti] = punct_after.get(last_ti, "") + "。"
        else:
            pos = orig_to_scnt[i]
            if pos < len(s_to_tok) and s_to_tok[pos] is not None:
                last_ti = s_to_tok[pos]
    out = []
    for ti, t in enumerate(toks):
        t2 = dict(t)
        if extra_pre.get(ti) or extra_app.get(ti):
            t2["w"] = extra_pre.get(ti, "") + str(t2.get("w", "")) + extra_app.get(ti, "")
        t2["punct"] = punct_after.get(ti, "")
        out.append(t2)
    return out


def build_segments(tokens: list[dict], gap_thresh: float = 0.35, maxdur: float = 7.0, maxchars: int = 30):
    lines = []
    cur: list[dict] = []

    def flush():
        nonlocal cur
        if not cur:
            return
        txt = "".join(str(x.get("w", "")) + str(x.get("punct", "")) for x in cur)
        st = float(cur[0]["s"])
        en = float(cur[-1]["e"])
        cur = []
        txt = re.sub(r"[ \t　]+", " ", txt).strip()
        txt = re.sub(r"^[「『（(]+", "", txt)
        txt = re.sub(r"[」』）)]+$", "", txt).strip()
        txt = re.sub(r"^[、。，,.！？!?…]+", "", txt).strip()
        if not txt:
            return
        if en <= st:
            en = st + 0.3
        if lines and st < lines[-1]["end"]:
            st = lines[-1]["end"] + 0.01
        if en <= st:
            en = st + 0.25
        lines.append({"start": round(st, 3), "end": round(en, 3), "text": txt})

    # 片段末尾的自然停顿点（助词/接续/标点）：只在自然边界按字数切，禁止从词中间硬切（冒険者ギル|ド）。
    _CLAUSE_TAIL = (
        "。！？!?、,，…）」』\"", "けど", "けれど", "けれども", "から", "ので", "のに", "なら",
        "たら", "れば", "たり", "つつ", "です", "ます", "だよ", "かな", "し", "て", "で",
        "が", "は", "を", "に", "も", "の", "と", "へ", "や", "ね", "よ", "か",
    )
    soft_chars = max(12, int(maxchars * 0.68))
    hard_chars = max(maxchars + 8, int(maxchars * 1.5))

    def _cur_text() -> str:
        return "".join(str(x.get("w", "")) + str(x.get("punct", "")) for x in cur)

    for i, t in enumerate(tokens):
        if cur:
            gap = float(t["s"]) - float(cur[-1]["e"])
            dur = float(t["e"]) - float(cur[0]["s"])
            chars = sum(len(str(x.get("w", ""))) for x in cur)
            txt_now = _cur_text().rstrip()
            at_clause = any(txt_now.endswith(x) for x in _CLAUSE_TAIL)
            at_punct = bool(txt_now) and txt_now[-1] in "。！？!?、,，…"
            if gap >= gap_thresh or dur >= maxdur:
                flush()
            elif chars >= soft_chars and at_clause and (chars >= maxchars or dur >= 3.2):
                flush()
            elif chars >= maxchars and at_punct:
                flush()
            elif chars >= hard_chars:
                flush()
        cur.append(t)
        if any(p in str(t.get("punct", "")) for p in "。！？!?"):
            flush()
    flush()
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default=str(DEFAULT_MODEL))
    ap.add_argument("--gap", type=float, default=0.35, help="拼句停顿阈值（秒）；默认 0.35，可分开「お願い／やめて」这类 0.4s 停顿的短句")
    ap.add_argument("--maxdur", type=float, default=7.0)
    ap.add_argument("--maxchars", type=int, default=30)
    ap.add_argument("--language", default="ja")
    args = ap.parse_args(argv)

    t_all = time.time()
    wav_path = Path(args.wav)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    from transformers import AutoProcessor, AutoModelForSpeechSeq2Seq
    proc = AutoProcessor.from_pretrained(str(args.model), local_files_only=True)
    print("[Cohere] processor loaded %.1fs" % (time.time() - t0), flush=True)
    t0 = time.time()
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        str(args.model), local_files_only=True, torch_dtype=torch.bfloat16, low_cpu_mem_usage=True
    )
    model.to("cuda")
    model.eval()
    load_s = time.time() - t0
    vram = torch.cuda.memory_allocated() / 1e9 if torch.cuda.is_available() else 0.0
    print("[Cohere] model loaded %.1fs | vram %.2f GB" % (load_s, vram), flush=True)

    audio, sr = sf.read(str(wav_path), dtype="float32")
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != 16000:
        raise RuntimeError("需要 16k 单声道 WAV，实际 sr=%s" % sr)
    chunks = split_audio(audio, sr)
    duration = len(audio) / float(sr)
    print("[Cohere] audio %.1fs -> %d chunks (target %.0fs±%.0fs)" % (duration, len(chunks), TARGET, SEARCH), flush=True)

    all_tokens = []
    chunk_rows = []
    t0 = time.time()
    for ci, (a, b) in enumerate(chunks, 1):
        clip = audio[int(a * sr): int(b * sr)]
        tc = time.time()
        inputs = proc.apply_transcription_request(clip, language=args.language, transcript_mode="verbatim")
        inputs = inputs.to(model.device, dtype=model.dtype)
        with torch.inference_mode():
            out = model.generate(**inputs, return_alignment_logits=True)
        transcripts = proc.decode(out.sequences, skip_special_tokens=True)
        ts = proc.align_word_timestamps(
            transcripts, out.alignment_logits, inputs["attention_mask"],
            language=args.language, audio_chunk_index=inputs["audio_chunk_index"]
        )
        toks = []
        for item in ts:
            for ch in item.get("chunks", []):
                st, en = ch["timestamp"]
                txt = str(ch.get("text", ""))
                if not txt:
                    continue
                toks.append({"w": txt, "s": round(a + float(st), 3), "e": round(a + float(en), 3), "chunk": ci})
        toks = tokenize_chunk(" ".join(transcripts) if isinstance(transcripts, list) else str(transcripts), toks)
        all_tokens.extend(toks)
        transcript_text = " ".join(transcripts) if isinstance(transcripts, list) else str(transcripts)
        chunk_rows.append({
            "i": ci, "a": round(a, 3), "b": round(b, 3), "text": transcript_text,
            "tokens": toks, "sec": round(time.time() - tc, 2),
        })
        try:
            for seg in build_segments(toks, gap_thresh=args.gap, maxdur=args.maxdur, maxchars=args.maxchars):
                print("[LIVE] %s --> %s | %s" % (
                    _live_ts(seg["start"]), _live_ts(seg["end"]), seg["text"]), flush=True)
        except Exception:
            pass
        if ci <= 3 or ci % 5 == 0 or ci == len(chunks):
            print("[Cohere] chunk %02d/%02d %.1f-%.1fs %.1fs | %s" % (
                ci, len(chunks), a, b, time.time() - tc, transcript_text[:70]), flush=True)
    asr_s = time.time() - t0
    print("[Cohere] ASR done %d chunks %.1fs (%.2fx realtime) | tokens %d" % (
        len(chunks), asr_s, duration / max(0.1, asr_s), len(all_tokens)), flush=True)

    # 去重叠并按停顿/标点拼句
    all_tokens.sort(key=lambda x: (x["s"], x["e"]))
    segs = build_segments(all_tokens, gap_thresh=args.gap, maxdur=args.maxdur, maxchars=args.maxchars)
    obj = {
        "engine": "Cohere-Transcribe-2.0",
        "model": str(args.model),
        "duration": round(duration, 3),
        "load_s": round(load_s, 2),
        "asr_s": round(asr_s, 2),
        "total_s": round(time.time() - t_all, 2),
        "gap": args.gap,
        "chunk_count": len(chunks),
        "token_count": len(all_tokens),
        "segments": segs,
        "chunks": chunk_rows,
        "tokens": all_tokens,
    }
    json.dump(obj, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("[Cohere] segments %d -> %s (total %.1fs)" % (len(segs), out_path, time.time() - t_all), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())