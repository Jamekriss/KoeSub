# -*- coding: utf-8 -*-
"""BS-Roformer 人声/伴奏分离（模型与代码已复制到 init/models/sep/roformer，自包含）。
   SDR 约 12.98，对人声停顿/尾奏的切分明显优于 demucs；返回 16k 单声道人声 wav。"""
import os
import settings as _st
import sys
import glob
import time
import shutil
import subprocess

INIT = os.path.dirname(os.path.abspath(__file__))
ROOT = str(_st.model_path("sep", "roformer"))
CKPT = os.path.join(ROOT, "weights", "model_bs_roformer_ep_317_sdr_12.9755_fp16.ckpt")
FFMPEG = str(_st.model_path("runtime", "ffmpeg.exe"))


def available():
    return os.path.isfile(CKPT) and os.path.isdir(os.path.join(ROOT, "bs_roformer"))


def separate_vocals_roformer(wav_path, out_dir, device="cuda", is_half=True, log=print, keep_44k=False):
    """分离 wav_path，返回 (vocals16_path, others_path, vocals_44k_path)。失败返回 (None, None, None)。"""
    if not available():
        log("     BS-Roformer 不可用")
        return None, None, None
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    from bsroformer import Roformer_Loader

    vocal_root = os.path.join(out_dir, "vocals")
    other_root = os.path.join(out_dir, "others")
    shutil.rmtree(vocal_root, ignore_errors=True)
    shutil.rmtree(other_root, ignore_errors=True)
    os.makedirs(vocal_root, exist_ok=True)
    os.makedirs(other_root, exist_ok=True)
    t0 = time.time()
    try:
        loader = Roformer_Loader(CKPT, os.path.join(out_dir, "_no_such_config.yaml"), device, is_half)
        loader.model.eval()
        loader._path_audio_(wav_path, other_root, vocal_root, "wav")
    except Exception as e:
        log("     BS-Roformer 分离失败：%s" % e)
        return None, None, None
    finally:
        # 8GB 卡上必须把分离模型的显存缓存还给驱动，否则紧接着跑 MOSS 会触发 WDDM 分页（生成速度掉 5~10 倍）
        try:
            del loader
        except Exception:
            pass
        try:
            import gc, torch
            gc.collect()
            torch.cuda.empty_cache()
        except Exception:
            pass
    vc = glob.glob(os.path.join(glob.escape(vocal_root), "*.wav"))
    ot = glob.glob(os.path.join(glob.escape(other_root), "*.wav"))
    if not vc:
        return None, None, None
    v44 = vc[0]
    v16 = os.path.join(out_dir, "vocals16.wav")
    ff = FFMPEG if os.path.exists(FFMPEG) else "ffmpeg"
    subprocess.run([ff, "-y", "-v", "quiet", "-i", v44, "-ac", "1", "-ar", "16000", v16],
                   check=False)
    log("     BS-Roformer 人声分离完成 %.1fs（SDR 12.98）" % (time.time() - t0))
    if not os.path.exists(v16):
        return None, (ot[0] if ot else None), v44
    return v16, (ot[0] if ot else None), v44
