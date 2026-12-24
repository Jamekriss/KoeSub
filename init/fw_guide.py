# -*- coding: utf-8 -*-
"""独立进程运行 faster-whisper large-v3 切句导引（词级时间戳），避免与 torch CUDA 同进程冲突导致退回 CPU。
用法：python fw_guide.py <voc16.wav> [max_end_sec]
stdout 输出 JSON 数组：[{"start","end","text","words":[[s,e,w],...]}]"""
import os
import settings as _st
import sys
import json


def main():
    if len(sys.argv) < 2:
        print("[]")
        return 2
    wav = sys.argv[1]
    max_end = float(sys.argv[2]) if len(sys.argv) > 2 else 275.0
    text_out = ""
    if len(sys.argv) > 4 and sys.argv[3] == "--text-out":
        text_out = sys.argv[4]
    here = os.path.dirname(os.path.abspath(__file__))
    gl = str(_st.model_path("runtime", "gpu_libs"))
    if os.path.isdir(gl) and gl.lower() not in os.environ.get("PATH", "").lower():
        os.environ["PATH"] = gl + os.pathsep + os.environ.get("PATH", "")
    mp = str(_st.model_path("asr", "02_Whisper系", "whisper", "large-v3"))
    if not (wav and os.path.exists(wav) and os.path.isdir(mp)):
        print("[]")
        return 0
    from faster_whisper import WhisperModel
    m = WhisperModel(mp, device="cuda", compute_type="float16")
    raw, _ = m.transcribe(wav, language="ja", beam_size=5, vad_filter=False,
                          word_timestamps=True, condition_on_previous_text=False)
    out = []
    for s in raw:
        if float(s.end) > max_end:
            break
        txt = (s.text or "").strip()
        if not txt:
            continue
        ws = []
        for w in (getattr(s, "words", None) or []):
            wt = (getattr(w, "word", "") or "")
            if wt:
                ws.append([float(w.start), float(w.end), wt])
        out.append(dict(start=float(s.start), end=float(s.end), text=txt, words=ws))
    # 第二遍：关闭 word_timestamps，得到文本更稳的 Whisper 导引（用于内容共识/纠错比对）。
    # word_timestamps=True 的强制对齐解码会把个别词改坏（如 掴む→使う），不能拿它参与改字。
    if text_out:
        try:
            raw2, _ = m.transcribe(wav, language="ja", beam_size=5, vad_filter=False,
                                   word_timestamps=False, condition_on_previous_text=False)
            out2 = []
            for s in raw2:
                if float(s.end) > max_end:
                    break
                txt = (s.text or "").strip()
                if txt:
                    out2.append(dict(start=float(s.start), end=float(s.end), text=txt))
            json.dump(out2, open(text_out, "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
