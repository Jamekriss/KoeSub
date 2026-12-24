# -*- coding: utf-8 -*-
"""ASR 中间产物缓存：按音频内容 hash 复用 BS 人声轨 / 尾段救援结果。

缓存只加速“重复处理同一段音频”；不缓存翻译结果，也不跨内容复用。
环境变量 SUBAUTO_ASR_CACHE=0 可关闭。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_ROOT = ROOT / "运行记录" / "asr_cache"
CACHE_VERSION = "v1"


def enabled() -> bool:
    return os.environ.get("SUBAUTO_ASR_CACHE", "1").strip().lower() not in ("0", "false", "off", "no")


def file_hash(path, limit_mb: int = 0) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _key(audio_hash: str, *parts) -> str:
    raw = "|".join([CACHE_VERSION, audio_hash[:32]] + [str(x) for x in parts])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


def bs_region_path(audio_hash: str, start: float, end: float):
    p = CACHE_ROOT / "bs" / (_key(audio_hash, "bs", round(start, 1), round(end, 1)) + ".wav")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def tail_rescue_path(audio_hash: str, retry_from: float, profile: str = "lean"):
    p = CACHE_ROOT / "tail" / (_key(audio_hash, "tail", round(retry_from, 1), profile) + ".json")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def guide_path(audio_hash: str):
    """Whisper 切句导引缓存（时间边界 + 文本双轨，275s 上限口径）。"""
    p = CACHE_ROOT / "guide" / (_key(audio_hash, "fwguide_v1") + ".json")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def load_json(path, default=None):
    if not path or not os.path.exists(path):
        return default
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def save_json_atomic(path, obj):
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except Exception:
        pass


def reuse_or_save_wav(src, dst, log=print):
    """把临时 BS 人声轨落到缓存（若已有则返回缓存路径）。"""
    try:
        p = Path(dst)
        if p.exists() and p.stat().st_size > 1024:
            return str(p), True
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        shutil.copy2(src, tmp)
        os.replace(tmp, p)
        log("  [缓存] BS 人声轨已落盘：%s" % p.name)
        return str(p), False
    except Exception:
        return str(src), False