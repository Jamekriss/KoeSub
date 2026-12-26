# -*- coding: utf-8 -*-
"""KoeSub 图形界面（Tkinter，零第三方依赖，Windows / macOS / Linux）。

功能：
- 选择视频或文件夹，一键生成字幕（正片语音识别 / 硬字幕 OCR / Galgame 融合）
- 侧边栏工作台：生成字幕、字幕预览、模型管理、运行日志、打赏支持
- 模型路径设置（自动/手动目录）、模型完整性检测
- 一键安装模型与运行时（Sakura / MOSS / PP-OCRv6 / ffmpeg / llama.cpp；支持镜像与断点续传）
- 字幕结果表格预览、搜索过滤、实时日志、打开输出目录

所有路径都从本文件所在目录向上推导，复制整个 KoeSub 文件夹到别处也能用。
"""
from __future__ import annotations

import atexit
import ctypes
import hashlib
import json
import os
import queue
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

try:
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import filedialog, messagebox, scrolledtext, ttk
except Exception as _e:  # pragma: no cover
    raise SystemExit(
        "无法加载图形界面（tkinter）：%s\n"
        "Windows：重装 Python 时勾选 tcl/tk；Linux：安装 python3-tk；macOS：用 python.org 官方 Python 或 brew install python-tk。\n"
        "也可进入「启动器」目录运行现有脚本（命令行方式）。" % _e
    )

def _detect_base() -> Path:
    """源码运行取仓库根；PyInstaller EXE 运行取 EXE 所在目录或上一级。"""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        for cand in (exe_dir, exe_dir.parent):
            if (cand / "init").is_dir() or (cand / "config.json").exists():
                return cand
        return exe_dir
    return Path(__file__).resolve().parent.parent


BASE = _detect_base()
RES = Path(getattr(sys, "_MEIPASS", BASE))
INIT = BASE / "init"
CONFIG_PATH = BASE / "config.json"
IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
_DEFAULT_UI_FONT = "Microsoft YaHei UI" if IS_WIN else ("PingFang SC" if IS_MAC else "TkDefaultFont")
UI_FONT = _DEFAULT_UI_FONT
FONT_DELTA = 0
MONO_FONT = "Consolas" if IS_WIN else "Monospace"
VERSION = "v0.5.0"
GUI_PREFS = {
    "font_family": UI_FONT,
    "font_size": 10,
    "custom_cursor": True,
    "show_mascot": True,
    "download_source": "auto",
    "theme": "studio",
}


def F(size: int = 10, bold: bool = False):
    """返回随界面字体/字号设置缩放的字体元组。"""
    s = max(8, int(round(size + FONT_DELTA + 1)))
    return (UI_FONT, s, "bold") if bold else (UI_FONT, s)


def load_gui_prefs() -> None:
    global UI_FONT, FONT_DELTA, GUI_PREFS
    cfg = read_config()
    g = cfg.get("gui") if isinstance(cfg.get("gui"), dict) else {}
    family = str(g.get("font_family") or "").strip() or _DEFAULT_UI_FONT
    try:
        size = int(g.get("font_size") or 10)
    except Exception:
        size = 10
    size = min(16, max(8, size))
    UI_FONT = family
    FONT_DELTA = size - 10
    lay = g.get("layout") if isinstance(g.get("layout"), dict) else {}
    try:
        split = min(900, max(360, int(lay.get("preview_split") or 480)))
    except Exception:
        split = 480
    GUI_PREFS = {
        "font_family": family,
        "font_size": max(10, size),
        "custom_cursor": bool(g.get("custom_cursor", True)),
        "show_mascot": bool(g.get("show_mascot", True)),
        "show_shortcut_card": bool(lay.get("show_shortcut_card", True)),
        "sidebar_visible": bool(lay.get("sidebar_visible", True)),
        "preview_split": split,
        "layout_preset": str(lay.get("preset") or "standard"),
        "download_source": str(g.get("download_source") or "auto"),
        "theme": str(g.get("theme") or "studio"),
    }



def python_exe() -> Path:
    """返回项目内置解释器；源码运行退回当前解释器，EXE 运行则找系统 Python。"""
    for p in (BASE / "env" / "Scripts" / "python.exe", BASE / "env" / "bin" / "python", BASE / "env" / "bin" / "python3"):
        if p.exists():
            return p
    if getattr(sys, "frozen", False):
        cand = shutil.which("python") or shutil.which("python3") or shutil.which("py")
        return Path(cand) if cand else Path("python")
    return Path(sys.executable)


PY = python_exe()

VIDEO_EXT = {".mp4", ".mkv", ".m4v", ".avi", ".mov", ".webm", ".flv", ".wmv", ".ts", ".m2ts"}
ASR_MODES = [
    ("正片：语音识别 + 精翻", "asr", "适合普通番剧/电影，识别人声后交给本地大模型翻译"),
    ("硬字幕 / 画面 OCR：只识别不翻译", "ocr", "适合内嵌硬字幕视频、Galgame 画面；输出同名字幕"),
    ("Galgame：OCR + ASR 融合", "galgame", "游戏对话 OCR 与语音识别融合，单次处理一个视频"),
]
ENGINES = [
    ("C2 高速（Cohere 2.0 + 翻译）", "cohere"),
    ("MOSS 精修（质量优先，含共识）", "moss"),
    ("MOSS 快速（跳过共识 + 翻译）", "moss_fast"),
    ("TW 旧流程（TransWithAI）", "tw"),
]
LANGS = [("简日双语", "bi"), ("简体中文", "s"), ("繁体中文", "t"), ("日文原文", "ja"), ("全部语言（分类归档）", "all")]
FMTS = [("SRT", "srt"), ("ASS", "ass"), ("SRT + ASS", "srt,ass")]
OCR_MODES = [("对话 / 字幕轨道（推荐）", "track"), ("整页识别（漫画 / 说明页）", "page")]
OCR_FMTS = [("ASS", "ass"), ("SRT", "srt"), ("ASS + SRT", "ass,srt")]


# ---------------------------------------------------------------------------
# 配置与模型路径
# ---------------------------------------------------------------------------
def read_config() -> dict:
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _resolve_path(raw) -> Path | None:
    s = str(raw or "").strip().strip('"')
    if not s:
        return None
    p = Path(os.path.expandvars(os.path.expanduser(s)))
    if not p.is_absolute():
        p = BASE / p
    return p


def _paths_mode() -> str:
    env_mode = os.environ.get("KOESUB_PATHS_MODE", "").strip()
    if env_mode:
        return env_mode
    cfg = read_config()
    paths = cfg.get("paths") or {}
    return str(paths.get("mode", "auto") or "auto").strip()


def effective_models_root() -> Path:
    env = os.environ.get("KOESUB_MODELS_DIR", "").strip()
    if env:
        p = _resolve_path(env)
        if p:
            return p
    cfg = read_config()
    paths = cfg.get("paths") or {}
    if _paths_mode().lower() in ("manual", "custom", "absolute", "手动"):
        p = _resolve_path(paths.get("models_dir"))
        if p:
            return p
    return BASE / "init" / "models"


def effective_flowocr_runtime() -> Path:
    env = os.environ.get("KOESUB_FLOWOCR_RUNTIME", "").strip()
    if env:
        p = _resolve_path(env)
        if p:
            return p
    cfg = read_config()
    paths = cfg.get("paths") or {}
    if _paths_mode().lower() in ("manual", "custom", "absolute", "手动"):
        p = _resolve_path(paths.get("flowocr_runtime"))
        if p:
            return p
    return BASE / "init" / "flowocr_runtime"


def model_status() -> list[dict]:
    """返回模型/运行时状态行。"""
    mr = effective_models_root()
    fr = effective_flowocr_runtime()
    exe = lambda name: name + ".exe" if IS_WIN else name  # noqa: E731
    rows = [
        dict(name="Sakura-Galtransl-7B-v3.7", tag="必装 · 翻译", path=mr / "mt" / "Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf"),
        dict(name="ffmpeg", tag="必装 · 运行时", path=mr / "runtime" / exe("ffmpeg"), alt=exe("ffmpeg")),
        dict(name="llama-server (Vulkan)", tag="必装 · 运行时", path=mr / "runtime" / "llamacpp-vk" / exe("llama-server"), alt=exe("llama-server")),
        dict(name="C2 Cohere 2.0", tag="语音 · 二选一（快）", path=mr / "asr" / "07.cohere-transcribe-2.0" / "model.safetensors"),
        dict(name="MOSS-Transcribe-Diarize-0.9B", tag="语音 · 二选一（免申请）", path=mr / "asr" / "01_MOSS" / "MOSS-Transcribe-Diarize-0.9B" / "model-00000-of-00001.safetensors"),
        dict(name="PP-OCRv6 det", tag="按需 · 硬字幕 OCR", path=fr / "models" / "PP-OCRv6_medium_det_onnx" / "inference.onnx"),
        dict(name="PP-OCRv6 rec", tag="按需 · 硬字幕 OCR", path=fr / "models" / "PP-OCRv6_medium_rec_onnx" / "inference.onnx"),
        dict(name="FlowOCR 运行环境", tag="按需 · 硬字幕 OCR", path=fr / "venv" / ("Scripts" if IS_WIN else "bin") / exe("python")),
    ]
    for row in rows:
        p = row["path"]
        ok = p.exists()
        if not ok and row.get("alt"):
            ok = bool(shutil.which(row["alt"]))
        row["ok"] = ok
    return rows


# ---------------------------------------------------------------------------
# 字幕解析
# ---------------------------------------------------------------------------
def _srt_time(t: str) -> str:
    return t.replace(",", ".").strip()


def parse_srt_text(s: str) -> list[tuple[str, str, str]]:
    s = s.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    cues = []
    for block in re.split(r"\n\s*\n", s):
        lines = [x for x in block.split("\n") if x.strip() != ""]
        ti = next((i for i, x in enumerate(lines) if "-->" in x), None)
        if ti is None:
            continue
        m = re.match(r"\s*(\S+)\s*-->\s*(\S+)", lines[ti])
        if not m:
            continue
        text = " ".join(lines[ti + 1:]).strip()
        text = re.sub(r"<[^>]+>", "", text).replace("\\N", " ")
        cues.append((_srt_time(m.group(1)), _srt_time(m.group(2)), text))
    return cues


def _ass_time(t: str) -> str:
    parts = t.strip().split(":")
    if len(parts) == 3:
        return f"{int(parts[0]):02d}:{parts[1]}:{parts[2]}"
    return t.strip()


def parse_ass_text(s: str) -> list[tuple[str, str, str]]:
    cues = []
    for line in s.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        text = re.sub(r"\{[^}]*\}", "", parts[9]).replace("\\N", " ").replace("\\n", " ").replace("\\h", " ").strip()
        cues.append((_ass_time(parts[1]), _ass_time(parts[2]), text))
    return cues


def parse_subtitle_file(path: Path) -> list[tuple[str, str, str]]:
    try:
        s = path.read_text(encoding="utf-8-sig", errors="replace")
    except Exception:
        return []
    ext = path.suffix.lower()
    if ext == ".ass":
        return parse_ass_text(s)
    if ext == ".srt":
        return parse_srt_text(s)
    return []


def parse_clock(text: str):
    """解析 00:01:02.345 / 00:01:02,345 / 01:02.3 / 12.5 等时间，返回秒。"""
    s = str(text or "").strip().replace(",", ".")
    if not s:
        return None
    parts = s.split(":")
    if len(parts) > 3:
        return None
    try:
        nums = [float(x) for x in parts]
    except Exception:
        return None
    if any(n < 0 for n in nums):
        return None
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    return nums[0]


def sec_to_srt(sec: float) -> str:
    ms = max(0, int(round(float(sec) * 1000)))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def sec_to_ass(sec: float) -> str:
    cs = max(0, int(round(float(sec) * 100)))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _cue_times(st: str, en: str, fallback: float = 0.0):
    a = parse_clock(st)
    b = parse_clock(en)
    if a is None:
        a = fallback
        b = a + 1.0
    if b is None or b <= a:
        b = a + 1.0
    return a, b


def cues_to_srt(cues) -> str:
    blocks = []
    for i, (st, en, tx) in enumerate(cues, 1):
        a, b = _cue_times(st, en, fallback=float(i - 1))
        text = str(tx).replace("\r\n", "\n").replace("\r", "\n").strip()
        blocks.append(f"{i}\n{sec_to_srt(a)} --> {sec_to_srt(b)}\n{text}\n")
    return "\n".join(blocks)


def cues_to_ass(cues) -> str:
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Microsoft YaHei,58,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,3,1,2,60,60,48,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header.rstrip("\n")]
    for i, (st, en, tx) in enumerate(cues, 1):
        a, b = _cue_times(st, en, fallback=float(i - 1))
        text = str(tx).replace("\r\n", "\n").replace("\r", "\n").strip().replace("\n", r"\N")
        lines.append(f"Dialogue: 0,{sec_to_ass(a)},{sec_to_ass(b)},Default,,0,0,0,,{text}")
    return "\n".join(lines) + "\n"


def find_ffmpeg():
    exe = "ffmpeg.exe" if IS_WIN else "ffmpeg"
    cands = [
        effective_models_root() / "runtime" / exe,
        effective_flowocr_runtime() / exe,
        BASE / "init" / "models" / "runtime" / exe,
    ]
    for p in cands:
        try:
            if p.exists():
                return p
        except Exception:
            pass
    w = shutil.which("ffmpeg")
    return Path(w) if w else None


def find_ffprobe():
    exe = "ffprobe.exe" if IS_WIN else "ffprobe"
    ff = find_ffmpeg()
    cands = []
    if ff:
        cands.append(ff.with_name(exe))
    cands += [effective_models_root() / "runtime" / exe, BASE / "init" / "models" / "runtime" / exe]
    for p in cands:
        try:
            if p.exists():
                return p
        except Exception:
            pass
    w = shutil.which("ffprobe")
    return Path(w) if w else None


def _subproc_flags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0


def video_duration(path: Path) -> float:
    try:
        fp = find_ffprobe()
        if fp:
            r = subprocess.run([str(fp), "-v", "error", "-show_entries", "format=duration",
                                "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                               capture_output=True, text=True, timeout=15, creationflags=_subproc_flags())
            d = float((r.stdout or "").strip().splitlines()[0])
            if d > 0:
                return d
    except Exception:
        pass
    try:
        ff = find_ffmpeg()
        if ff:
            r = subprocess.run([str(ff), "-hide_banner", "-i", str(path)],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=15, creationflags=_subproc_flags())
            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr or "")
            if m:
                return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


def extract_video_frame(path: Path, t: float, out_dir: Path, gen: int) -> str:
    ff = find_ffmpeg()
    if not ff:
        return ""
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"frame_{gen}_{int(max(0.0, t) * 1000)}.png"
        cmd = [str(ff), "-y", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(path),
               "-frames:v", "1", "-vf", "scale=420:-2:force_original_aspect_ratio=decrease",
               "-vcodec", "png", str(out)]
        subprocess.run(cmd, capture_output=True, timeout=25, creationflags=_subproc_flags())
        if out.exists() and out.stat().st_size > 0:
            return str(out)
    except Exception:
        pass
    return ""


def audio_cache_path(video: Path, out_dir: Path) -> Path:
    try:
        st = video.stat()
        key = f"{video.resolve()}|{st.st_size}|{st.st_mtime_ns}"
        h = hashlib.sha1(key.encode("utf-8", "ignore")).hexdigest()[:16]
        return out_dir / f"audio_{h}.wav"
    except Exception:
        return out_dir / "audio_preview.wav"


def extract_audio_wav(video: Path, out_dir: Path):
    """用 ffmpeg 抽取 16k 单声道 WAV（供 MCI 播放与波形显示），按视频缓存。"""
    ff = find_ffmpeg()
    if not ff:
        return None
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        out = audio_cache_path(video, out_dir)
        if out.exists() and out.stat().st_size > 1000:
            return out
        tmp = out.with_suffix(".tmp.wav")
        cmd = [str(ff), "-y", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
               "-c:a", "pcm_s16le", str(tmp)]
        subprocess.run(cmd, capture_output=True, timeout=900, creationflags=_subproc_flags())
        if tmp.exists() and tmp.stat().st_size > 1000:
            try:
                tmp.replace(out)
            except Exception:
                pass
            # 只保留最近 3 个音频缓存，避免临时目录膨胀
            try:
                olds = sorted(out_dir.glob("audio_*.wav"), key=lambda x: x.stat().st_mtime, reverse=True)
                for q in olds[3:]:
                    try:
                        q.unlink()
                    except Exception:
                        pass
            except Exception:
                pass
            return out
    except Exception:
        pass
    return None


def waveform_peaks(wav_path: Path, buckets: int = 1200) -> list:
    try:
        import wave as _wave
        import array as _array
        with _wave.open(str(wav_path), "rb") as w:
            n = w.getnframes()
            sw = w.getsampwidth()
            raw = w.readframes(n)
        if sw != 2:
            return []
        samples = _array.array("h")
        samples.frombytes(raw[: len(raw) // 2 * 2])
        total = len(samples)
        if total <= 0:
            return []
        step = max(1, total // buckets)
        peaks = []
        for i in range(0, total, step):
            chunk = samples[i:i + step]
            if not chunk:
                peaks.append(0)
                continue
            hi = max(chunk)
            lo = min(chunk)
            peaks.append(max(abs(hi), abs(lo)))
        mx = max(peaks) or 1
        return [min(1.0, p / float(mx)) for p in peaks[:buckets]]
    except Exception:
        return []


class MciAudio:
    """Windows MCI WAV 播放：播放/暂停/从任意位置开始（用于视频预览同步音频）。"""
    def __init__(self):
        self.alias = "koesub_preview_audio"
        self.opened = False
        self.path = None
        self._winmm = ctypes.windll.winmm if IS_WIN else None

    def _cmd(self, cmd: str):
        if not self._winmm:
            return -1, ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            rc = self._winmm.mciSendStringW(cmd, buf, 511, 0)
            return rc, buf.value
        except Exception:
            return -1, ""

    def close(self):
        if self.opened:
            try:
                self._cmd(f"close {self.alias}")
            except Exception:
                pass
        self.opened = False
        self.path = None

    def open(self, path: Path):
        self.close()
        if not self._winmm:
            return False
        rc, _ = self._cmd(f'open "{path}" type waveaudio alias {self.alias}')
        if rc != 0:
            return False
        self._cmd(f"set {self.alias} time format milliseconds")
        self.opened = True
        self.path = Path(path)
        return True

    def play_from(self, t: float):
        if not self.opened:
            return
        ms = max(0, int(round(float(t) * 1000)))
        self._cmd(f"stop {self.alias}")
        self._cmd(f"play {self.alias} from {ms}")

    def stop(self):
        if self.opened:
            self._cmd(f"stop {self.alias}")

    def position_ms(self):
        if not self.opened:
            return -1
        rc, val = self._cmd(f"status {self.alias} position")
        try:
            return int(val) if rc == 0 else -1
        except Exception:
            return -1


# ---------------------------------------------------------------------------
# 下载工具（仅标准库，支持断点续传）
# ---------------------------------------------------------------------------
def _urlopen(req: urllib.request.Request, timeout: int = 60):
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.URLError as e:
        reason = getattr(e, "reason", None)
        if isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(reason):
            return urllib.request.urlopen(req, timeout=timeout, context=ssl._create_unverified_context())
        raise


def _http_json(url: str) -> object:
    req = urllib.request.Request(url, headers={"User-Agent": "KoeSub"})
    with _urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _download_file(url: str, dest: Path, label: str, log_fn, prog_fn, stop_ev: threading.Event) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        log_fn(f"[跳过] 已存在：{dest.name}")
        return
    part = dest.with_name(dest.name + ".part")
    resume = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(url, headers={"User-Agent": "KoeSub"})
    if resume:
        req.add_header("Range", f"bytes={resume}-")
    try:
        resp = _urlopen(req, timeout=90)
    except Exception:
        if resume:
            part.unlink(missing_ok=True)
            return _download_file(url, dest, label, log_fn, prog_fn, stop_ev)
        raise
    with resp:
        status = getattr(resp, "status", 200)
        total = int(resp.headers.get("Content-Length", 0) or 0)
        if status == 206:
            total += resume
        elif resume:
            resume = 0
        if total:
            free = shutil.disk_usage(str(dest.parent)).free
            if free < total * 0.98:
                raise RuntimeError(f"磁盘空间不足：需约 {total/1e9:.2f}GB，可用 {free/1e9:.2f}GB（{dest}）")
        done = resume
        last = 0.0
        with open(part, "ab" if resume else "wb") as f:
            while True:
                if stop_ev.is_set():
                    raise RuntimeError("已取消")
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                now = time.time()
                if now - last >= 0.25 or (total and done >= total):
                    last = now
                    prog_fn(label, done, total)
        part.replace(dest)
        prog_fn(label, done, total or done)
        log_fn(f"[完成] {dest}")


def _hf_tree_files(api_base: str, repo: str) -> list[dict]:
    data = _http_json(f"{api_base}/api/models/{repo}/tree/main?recursive=true")
    if not isinstance(data, list):
        return []
    out = []
    for x in data:
        if x.get("type") != "file":
            continue
        p = str(x.get("path", ""))
        if p.startswith(".eval_results/") or p.startswith("."):
            continue
        out.append(x)
    return out


def _emergency_restore_cursors():
    if IS_WIN:
        try:
            ctypes.windll.user32.SystemParametersInfoW(0x57, 0, None, 2)
        except Exception:
            pass


atexit.register(_emergency_restore_cursors)


# ---------------------------------------------------------------------------
# 下载源：魔搭 ModelScope / HF-Mirror / HuggingFace 官方（自动测速选最快）
# ---------------------------------------------------------------------------
SOURCE_CHOICES = [
    ("自动：测速选最快（推荐）", "auto"),
    ("魔搭 ModelScope（国内快）", "modelscope"),
    ("HF-Mirror（国内镜像）", "hf-mirror"),
    ("HuggingFace 官方", "huggingface"),
]
SOURCE_NAMES = {"modelscope": "魔搭 ModelScope", "hf-mirror": "HF-Mirror", "huggingface": "HuggingFace"}
MODEL_SOURCES = {
    "moss": {
        "hf_repo": "OpenMOSS-Team/MOSS-Transcribe-Diarize",
        "ms_repo": "OpenMOSS/MOSS-Transcribe-Diarize",
        "probe": "config.json",
    },
    "c2": {
        "hf_repo": "CohereLabs/cohere-transcribe-2.0",
        "ms_repo": "CohereLabs/cohere-transcribe-2.0",
        "probe": "config.json",
    },
    "sakura": {
        "hf_repo": "SakuraLLM/Sakura-GalTransl-7B-v3.7",
        "ms_repo": None,
        "probe": "README.md",
    },
    "ocr_det": {
        "hf_repo": "PaddlePaddle/PP-OCRv6_medium_det_onnx",
        "ms_repo": "PaddlePaddle/PP-OCRv6_medium_det_onnx",
        "probe": "inference.yml",
    },
    "ocr_rec": {
        "hf_repo": "PaddlePaddle/PP-OCRv6_medium_rec_onnx",
        "ms_repo": "PaddlePaddle/PP-OCRv6_medium_rec_onnx",
        "probe": "inference.yml",
    },
}


def _source_file_url(source: str, task_key: str, rel_path: str) -> str:
    spec = MODEL_SOURCES[task_key]
    q = urllib.parse.quote(rel_path)
    if source == "modelscope":
        return f"https://modelscope.cn/models/{spec['ms_repo']}/resolve/master/{q}"
    base = "https://hf-mirror.com" if source == "hf-mirror" else "https://huggingface.co"
    return f"{base}/{spec['hf_repo']}/resolve/main/{q}"


def _ms_tree_files(repo: str) -> list[dict]:
    data = _http_json(f"https://modelscope.cn/api/v1/models/{repo}/repo/files?Revision=master&Recursive=true")
    files = data.get("Data", {}).get("Files", []) if isinstance(data, dict) else []
    out = []
    for x in files:
        path = str(x.get("Path") or x.get("path") or "")
        typ = str(x.get("Type") or "blob").lower()
        if not path or typ == "tree" or path.startswith(".") or path.startswith(".eval_results/"):
            continue
        out.append({"path": path, "size": int(x.get("Size") or x.get("size") or 0)})
    return out


def _source_tree_files(source: str, task_key: str) -> list[dict]:
    spec = MODEL_SOURCES[task_key]
    if source == "modelscope":
        return _ms_tree_files(spec["ms_repo"])
    base = "https://hf-mirror.com" if source == "hf-mirror" else "https://huggingface.co"
    return _hf_tree_files(base, spec["hf_repo"])


def _probe_url_ms(url: str, timeout: int = 7):
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "KoeSub", "Range": "bytes=0-1023"})
        with _urlopen(req, timeout=timeout) as r:
            r.read(1024)
        return int((time.time() - t0) * 1000)
    except Exception:
        return None


def _order_sources(task_key: str, mode: str, log_fn) -> list[str]:
    """返回按优先级/实测速度排序的可用下载源。"""
    spec = MODEL_SOURCES[task_key]
    if mode == "modelscope":
        pref = ["modelscope", "hf-mirror", "huggingface"]
    elif mode == "hf-mirror":
        pref = ["hf-mirror", "huggingface"]
    elif mode == "huggingface":
        pref = ["huggingface", "hf-mirror"]
    else:
        pref = ["modelscope", "hf-mirror", "huggingface"]
    if not spec.get("ms_repo"):
        if mode == "modelscope":
            log_fn("[提示] 魔搭未收录该模型（Sakura 仅 HuggingFace 提供），自动改用 HF-Mirror / 官方。")
        pref = [x for x in pref if x != "modelscope"]
    if mode == "hf-mirror":
        pref = [x for x in pref if x != "modelscope"]
    elif mode == "huggingface":
        pref = [x for x in pref if x != "modelscope"]
    if mode in ("auto", "modelscope") or len(pref) > 1:
        if mode == "auto":
            measured = {}
            for src in pref:
                ms = _probe_url_ms(_source_file_url(src, task_key, spec["probe"]))
                measured[src] = ms
                log_fn(f"[测速] {SOURCE_NAMES[src]}：{'超时/失败' if ms is None else f'{ms} ms'}")
            ok = sorted((s for s in pref if measured.get(s) is not None), key=lambda s: measured[s])
            if ok:
                log_fn("[选源] " + " → ".join(SOURCE_NAMES[s] for s in ok) + "（优先最快）")
                return ok
            log_fn("[选源] 全部测速失败，按默认顺序重试。")
        elif mode == "modelscope":
            # 只指定了魔搭时也保留回退，单一源失败仍可下载
            pass
    return pref


# ---------------------------------------------------------------------------
# 主窗口
# ---------------------------------------------------------------------------
THEMES = {
    "studio": dict(sidebar="#0f1011", hover="#202225", accent="#e0a03a", accent_dark="#c48625", bg="#151617",
                   card="#1e2022", border="#34373b", text="#f1f0ec", muted="#a9a69f", ok="#62bd84", bad="#e57373",
                   subtitle_bg="#08090a", subtitle_fg="#ffffff", soft="#26292c", toolbar="#101112", status="#0c0d0e",
                   button="#2b2e32", button_hover="#3a3e44", table_head="#24272a", selection="#4a3a22",
                   accent_soft="#322817", danger_bg="#42262a", sidebar_fg="#d3d1ca", sidebar_muted="#85827b"),
    "light": dict(sidebar="#1d232d", hover="#2b3442", accent="#2563eb", accent_dark="#1d4ed8", bg="#f1f3f6",
                  card="#ffffff", border="#d8dee8", text="#111827", muted="#5f6b7c", ok="#15803d", bad="#c92a2a",
                  subtitle_bg="#0f172a", subtitle_fg="#ffffff", soft="#f6f8fb", toolbar="#ffffff", status="#e9edf3",
                  button="#e6ebf2", button_hover="#d8e0ea", table_head="#eef1f6", selection="#d5e4fb",
                  accent_soft="#e2ecfc", danger_bg="#fde8e8", sidebar_fg="#c9d1dc", sidebar_muted="#7b8798"),
    "dark": dict(sidebar="#0c1017", hover="#1b2330", accent="#4b93ff", accent_dark="#3377e0", bg="#11151c",
                 card="#191f29", border="#2b3442", text="#edf1f7", muted="#8e9aab", ok="#56c27d", bad="#ee6b73",
                 subtitle_bg="#05070a", subtitle_fg="#ffffff", soft="#212936", toolbar="#0f131a", status="#0b0f15",
                 button="#252e3c", button_hover="#323d4e", table_head="#202836", selection="#274a78",
                 accent_soft="#1b3254", danger_bg="#3b2227", sidebar_fg="#c4cddb", sidebar_muted="#687487"),
    "sakura": dict(sidebar="#3b1f2b", hover="#5b2c3e", accent="#c92a6d", accent_dark="#a91f59", bg="#fbf4f7",
                   card="#ffffff", border="#eccbd9", text="#32101f", muted="#8a6173", ok="#157f4b", bad="#c92a2a",
                   subtitle_bg="#3b0a1f", subtitle_fg="#fff1f6", soft="#f9edf3", toolbar="#fff9fb", status="#f2e4eb",
                   button="#f6e2ec", button_hover="#efd3e1", table_head="#f6e6ee", selection="#f3c9dc",
                   accent_soft="#fbe0ec", danger_bg="#fde8e8", sidebar_fg="#ead6df", sidebar_muted="#b58b9e"),
    "violet": dict(sidebar="#201d40", hover="#302b5c", accent="#6d4bd8", accent_dark="#5837be", bg="#f5f3fb",
                   card="#ffffff", border="#dcd5ef", text="#1c1738", muted="#685f86", ok="#157f4b", bad="#c92a2a",
                   subtitle_bg="#1e1b4b", subtitle_fg="#f5f3ff", soft="#f1eefb", toolbar="#fbfaff", status="#e9e5f6",
                   button="#e8e3f7", button_hover="#dcd5f1", table_head="#eeeaf9", selection="#d8cdf7",
                   accent_soft="#e8e0fb", danger_bg="#fde8e8", sidebar_fg="#d6d0eb", sidebar_muted="#938bb2"),
    "forest": dict(sidebar="#123128", hover="#1e4639", accent="#0f8a5f", accent_dark="#0a6f4b", bg="#f2f8f5",
                   card="#ffffff", border="#cfe4d9", text="#0f2b21", muted="#587568", ok="#157f4b", bad="#c92a2a",
                   subtitle_bg="#0f2e22", subtitle_fg="#ecfdf5", soft="#ebf5f0", toolbar="#fbfefc", status="#e2efe8",
                   button="#dfeee6", button_hover="#cfe4d8", table_head="#e8f3ed", selection="#c3e5d4",
                   accent_soft="#d9f0e4", danger_bg="#fde8e8", sidebar_fg="#cfe2d9", sidebar_muted="#7e9e90"),
    "amber": dict(sidebar="#2d1d10", hover="#452d19", accent="#c46a0a", accent_dark="#a15506", bg="#fbf7ee",
                  card="#ffffff", border="#e8dcc2", text="#2b1b0d", muted="#82694f", ok="#157f4b", bad="#c92a2a",
                  subtitle_bg="#2d1b0e", subtitle_fg="#fffbeb", soft="#f8f1e2", toolbar="#fffdf8", status="#f2e9d7",
                  button="#f1e4cb", button_hover="#e7d5b4", table_head="#f6edda", selection="#edd3a5",
                  accent_soft="#f8e7c8", danger_bg="#fde8e8", sidebar_fg="#e6d3bd", sidebar_muted="#a48a6e"),
}
THEME_CHOICES = [
    ("专业深色 Studio（默认）", "studio"),
    ("浅色蓝 Light", "light"),
    ("深色夜 Dark", "dark"),
    ("樱花粉 Sakura", "sakura"),
    ("薄暮紫 Violet", "violet"),
    ("森林绿 Forest", "forest"),
    ("暖阳橙 Amber", "amber"),
]
LAYOUT_PRESETS = [("标准工作区", "standard"), ("预览优先", "preview"), ("校对优先", "proof")]
_GLOBAL_COLOR_NAMES = ["C_SIDEBAR", "C_SIDEBAR_HOVER", "C_ACCENT", "C_ACCENT_DARK", "C_BG", "C_CARD", "C_BORDER",
                       "C_TEXT", "C_MUTED", "C_OK", "C_BAD", "C_SUB_BG", "C_SUB_FG", "C_SOFT", "C_TOOLBAR",
                       "C_STATUS", "C_BUTTON", "C_BUTTON_HOVER", "C_TABLE_HEAD", "C_SELECT", "C_ACCENT_SOFT",
                       "C_DANGER_BG", "C_SIDEBAR_FG", "C_SIDEBAR_MUTED"]
globals().update({_n: None for _n in _GLOBAL_COLOR_NAMES})


def apply_theme(name: str) -> None:
    globals()["C_SIDEBAR"], globals()["C_SIDEBAR_HOVER"], globals()["C_ACCENT"], globals()["C_ACCENT_DARK"] = (
        t := THEMES.get(name or "studio", THEMES["studio"]))["sidebar"], t["hover"], t["accent"], t["accent_dark"]
    globals()["C_BG"], globals()["C_CARD"], globals()["C_BORDER"], globals()["C_TEXT"], globals()["C_MUTED"] = (
        t["bg"], t["card"], t["border"], t["text"], t["muted"])
    globals()["C_OK"], globals()["C_BAD"], globals()["C_SUB_BG"], globals()["C_SUB_FG"], globals()["C_SOFT"] = (
        t["ok"], t["bad"], t["subtitle_bg"], t["subtitle_fg"], t["soft"])
    dark = name in ("studio", "dark")
    defaults = {
        "toolbar": t["sidebar"] if dark else t["card"],
        "status": "#121417" if dark else "#e8ecf2",
        "button": "#2a3038" if dark else "#e6ebf2",
        "button_hover": "#363d48" if dark else "#d8e0ea",
        "table_head": "#262b32" if dark else "#eef1f6",
        "selection": "#294a73" if dark else "#d5e4fb",
        "accent_soft": "#1e3152" if dark else "#e2ecfc",
        "danger_bg": "#3a2226" if dark else "#fde8e8",
        "sidebar_fg": "#c3cad4" if dark else "#c9d1dc",
        "sidebar_muted": "#687280" if dark else "#7b8798",
    }
    for key, gname in [("toolbar", "C_TOOLBAR"), ("status", "C_STATUS"), ("button", "C_BUTTON"),
                       ("button_hover", "C_BUTTON_HOVER"), ("table_head", "C_TABLE_HEAD"), ("selection", "C_SELECT"),
                       ("accent_soft", "C_ACCENT_SOFT"), ("danger_bg", "C_DANGER_BG"), ("sidebar_fg", "C_SIDEBAR_FG"),
                       ("sidebar_muted", "C_SIDEBAR_MUTED")]:
        globals()[gname] = t.get(key, defaults[key])


class KoeSubGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        load_gui_prefs()
        apply_theme(GUI_PREFS.get("theme", "studio"))
        self._cursor_active = False
        self._cursor_cur = self._find_asset("docs/images/koesub_cursor.cur")
        self.title("KoeSub Studio — AI翻译 · 本地字幕与硬字幕工作台")
        self.geometry("1360x860")
        self.minsize(1120, 720)
        self.configure(bg=C_BG)
        if IS_WIN:
            try:
                ico = next((p for p in (RES / "docs" / "images" / "koesub.ico", BASE / "docs" / "images" / "koesub.ico") if p.exists()), None)
                if ico:
                    self.iconbitmap(str(ico))
            except Exception:
                pass

        self.q: queue.Queue = queue.Queue()
        self.proc: subprocess.Popen | None = None
        self.last_target: Path | None = None
        self.last_output_dir: Path | None = None
        self.last_subtitle: Path | None = None
        self.preview_cues: list[list[str]] = []
        self._preview_loaded_path: Path | None = None
        self._preview_selected: int | None = None
        self._tree_map: dict[str, int] = {}
        self.preview_video: Path | None = None
        self._preview_duration = 0.0
        self._preview_time = 0.0
        self._preview_playing = False
        self._play_after: str | None = None
        self._last_frame_req = -10.0
        self._frame_busy = False
        self._frame_pending: float | None = None
        self._frame_gen = 0
        self._video_photo = None
        self._tl_pad = 8
        self._tl_playhead = None
        self._current_page = "generate"
        self._quiet_select = False
        self._subtitle_tmp = Path(tempfile.gettempdir()) / "koesub_preview_frames"
        self._audio_tmp = Path(tempfile.gettempdir()) / "koesub_preview_audio"
        self._cv2 = None
        self._cv_cap = None
        self._cv_fps = 25.0
        self._cv_next_t = 0.0
        self._pil = None
        self._last_cv_draw = 0.0
        self._audio_wav: Path | None = None
        self._audio = MciAudio() if IS_WIN else None
        self._muted = False
        self._video_zoom = 1.0
        self._video_pan_x = 0.0
        self._video_pan_y = 0.0
        self._video_item_size = (0, 0)
        self._video_photo_item = None
        self._video_drag = None
        self._video_moved = False
        self._wave_peaks: list = []
        self._play_wall = 0.0
        self._live_active = False
        self._live_cues: list[list[str]] = []
        self._live_seen: set = set()
        self._live_after: str | None = None
        self._live_watchdog = False
        self._undo_stack: list = []
        self._redo_stack: list = []
        self._photo_refs: list = []
        self._icon_refs: dict = {}
        self._side_visible = bool(GUI_PREFS.get("sidebar_visible", True))
        self._sidebar_user_visible = self._side_visible
        self._sash_save_after = None
        self.current_file: Path | None = None
        self._dirty = False
        self.pages: dict[str, tk.Frame] = {}
        self.nav_buttons: dict[str, tk.Button] = {}
        self.page_meta: dict[str, tuple[str, str]] = {
            "generate": ("生成字幕", "选择视频，一键完成语音识别 / 硬字幕 OCR 与本地 AI翻译"),
            "preview": ("预览 · 时间轴 · 校对导出", "加载视频预览画面，时间轴跳转，逐句校对并手动导出 SRT / ASS"),
            "models": ("模型管理", "设置模型路径、检测完整性、一键下载缺失模型与运行时"),
            "log": ("运行日志", "完整处理日志，出错时先看这里"),
            "appearance": ("外观与布局", "主题配色、界面字体、看板娘光标与工作区布局，全部即时预览并持久化保存"),
            "about": ("关于 KoeSub", "本地 AI翻译字幕工作室 · 作者、链接与赞助"),
        }
        self.dl_busy = False
        self.dl_stop: threading.Event | None = None
        self.dl_start_buttons: list[tk.Widget] = []
        self._build_style()
        self._build_menu()
        self._build_layout()
        self._build_generate_page()
        self._build_preview_page()
        self._build_models_page()
        self._build_log_page()
        self._build_appearance_page()
        self._build_about_page()
        self._bind_shortcuts()
        if hasattr(self, "var_status"):
            self.var_status.trace_add("write", lambda *_: self._mirror_status())
        self.show_page("generate")
        self._refresh_model_status()
        self._setup_cursor()
        self._poll_after = self.after(100, self._poll)

    # ------------------------------------------------------------------ assets
    def _find_asset(self, rel: str):
        for root in (RES, BASE):
            p = root / rel
            if p.exists():
                return p
        return None

    def _load_photo(self, name: str, subsample: int = 1):
        p = self._find_asset("docs/images/" + name)
        if not p:
            return None
        try:
            ph = tk.PhotoImage(file=str(p))
            if subsample > 1:
                ph = ph.subsample(subsample, subsample)
            return ph
        except Exception:
            return None

    # ------------------------------------------------------------------ cursor
    def _setup_cursor(self):
        if IS_WIN and GUI_PREFS.get("custom_cursor", True) and self._cursor_cur:
            self.bind("<Enter>", self._cursor_on, add="+")
            self.bind("<Leave>", self._cursor_leave, add="+")
            self.protocol("WM_DELETE_WINDOW", self._on_close)
            self._cursor_poll_after = self.after(250, self._cursor_poll)

    def _cursor_on(self, event=None):
        if event is not None and str(getattr(event, "detail", "")) == "NotifyInferior":
            return
        self._set_cursor_custom()

    def _cursor_leave(self, event=None):
        if event is not None and str(getattr(event, "detail", "")) == "NotifyInferior":
            return
        self._restore_cursor_system()

    def _set_cursor_custom(self):
        if self._cursor_active or not IS_WIN or not self._cursor_cur:
            return
        try:
            u = ctypes.windll.user32
            h = u.LoadImageW(None, str(self._cursor_cur), 2, 0, 0, 0x10)
            if h and u.SetSystemCursor(h, 32512):
                self._cursor_active = True
        except Exception:
            pass

    def _restore_cursor_system(self):
        if not self._cursor_active or not IS_WIN:
            self._cursor_active = False
            return
        try:
            ctypes.windll.user32.SystemParametersInfoW(0x57, 0, None, 2)
        except Exception:
            pass
        self._cursor_active = False

    def _cursor_poll(self):
        if not self.winfo_exists():
            return
        try:
            x, y = self.winfo_pointerxy()
            rx, ry = self.winfo_rootx(), self.winfo_rooty()
            inside = rx <= x < rx + self.winfo_width() and ry <= y < ry + self.winfo_height() and self.state() != "withdrawn"
            if inside and not self._cursor_active:
                self._set_cursor_custom()
            elif not inside and self._cursor_active:
                self._restore_cursor_system()
        except Exception:
            pass
        self._cursor_poll_after = self.after(300, self._cursor_poll)

    def _on_close(self):
        self._restore_cursor_system()
        self.destroy()

    def destroy(self):
        try:
            self._pause()
        except Exception:
            pass
        try:
            if self._audio is not None:
                self._audio.close()
        except Exception:
            pass
        try:
            if self._cv_cap is not None:
                self._cv_cap.release()
                self._cv_cap = None
        except Exception:
            pass
        try:
            self._restore_cursor_system()
        except Exception:
            pass
        for _attr in ("_poll_after", "_cursor_poll_after", "_play_after", "_live_after"):
            _aid = getattr(self, _attr, None)
            if _aid:
                try:
                    self.after_cancel(_aid)
                except Exception:
                    pass
                setattr(self, _attr, None)
        super().destroy()

    # ------------------------------------------------------------------ style
    def _build_style(self):
        style = ttk.Style(self)
        for theme in ("clam", "alt", "default"):
            try:
                style.theme_use(theme)
                break
            except Exception:
                continue
        style.configure(".", background=C_BG, foreground=C_TEXT, font=F(10))
        style.configure("TCombobox", font=F(9), padding=4, fieldbackground=C_CARD, background=C_BUTTON,
                        foreground=C_TEXT, arrowcolor=C_TEXT, bordercolor=C_BORDER, lightcolor=C_BORDER, darkcolor=C_BORDER)
        style.map("TCombobox", fieldbackground=[("readonly", C_CARD), ("disabled", C_SOFT)],
                  foreground=[("readonly", C_TEXT), ("disabled", C_MUTED)],
                  background=[("active", C_BUTTON_HOVER), ("readonly", C_BUTTON)],
                  selectbackground=[("readonly", C_CARD)], selectforeground=[("readonly", C_TEXT)])
        self.option_add("*TCombobox*Listbox.background", C_CARD)
        self.option_add("*TCombobox*Listbox.foreground", C_TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", C_ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")
        style.configure("TEntry", font=F(10), padding=5, fieldbackground=C_CARD, foreground=C_TEXT, bordercolor=C_BORDER)
        self.option_add("*Entry.background", C_CARD)
        self.option_add("*Entry.foreground", C_TEXT)
        self.option_add("*Entry.insertBackground", C_TEXT)
        self.option_add("*Entry.selectBackground", C_ACCENT)
        self.option_add("*Entry.selectForeground", "#ffffff")
        self.option_add("*Text.background", C_CARD)
        self.option_add("*Text.foreground", C_TEXT)
        self.option_add("*Text.insertBackground", C_TEXT)
        self.option_add("*Text.selectBackground", C_ACCENT)
        self.option_add("*Text.selectForeground", "#ffffff")
        self.option_add("*Listbox.background", C_CARD)
        self.option_add("*Listbox.foreground", C_TEXT)
        style.configure("Treeview", font=F(9), rowheight=28, background=C_CARD, fieldbackground=C_CARD,
                        foreground=C_TEXT, bordercolor=C_BORDER, lightcolor=C_CARD, darkcolor=C_CARD, borderwidth=0)
        style.map("Treeview", background=[("selected", C_SELECT)], foreground=[("selected", C_TEXT)])
        style.configure("Treeview.Heading", font=F(9, True), background=C_TABLE_HEAD, foreground=C_MUTED,
                        relief="flat", padding=(6, 5), bordercolor=C_BORDER)
        style.map("Treeview.Heading", background=[("active", C_BUTTON_HOVER)])
        style.configure("Horizontal.TProgressbar", troughcolor=C_SOFT, background=C_ACCENT, thickness=6,
                        bordercolor=C_BORDER, lightcolor=C_ACCENT, darkcolor=C_ACCENT)
        style.configure("Vertical.TScrollbar", background=C_BUTTON, troughcolor=C_BG, bordercolor=C_BG,
                        arrowcolor=C_MUTED, width=10)
        style.map("Vertical.TScrollbar", background=[("active", C_BUTTON_HOVER)])
        style.configure("Horizontal.TScrollbar", background=C_BUTTON, troughcolor=C_BG, bordercolor=C_BG,
                        arrowcolor=C_MUTED)
        style.configure("TSeparator", background=C_BORDER)

    def _button(self, parent, text, command, kind="secondary", **kw):
        colors = {
            "primary": (C_ACCENT, "#17130b", C_ACCENT_DARK, C_ACCENT),
            "secondary": (C_BUTTON, C_TEXT, C_BUTTON_HOVER, C_BORDER),
            "ghost": (parent.cget("bg") if "bg" not in kw else kw["bg"], C_MUTED, C_BUTTON_HOVER, C_BG),
            "danger": (C_DANGER_BG, C_BAD, C_BAD, C_DANGER_BG),
        }
        bg, fg, active, border = colors.get(kind, colors["secondary"])
        kw.pop("bg", None)
        return tk.Button(
            parent, text=text, command=command, bg=bg, fg=fg, activebackground=active, activeforeground=fg,
            relief="flat", bd=0, highlightthickness=1 if border else 0,
            highlightbackground=border, highlightcolor=border, padx=12, pady=5, font=F(9, kind == "primary"),
            cursor="hand2", takefocus=0, **kw,
        )

    def _card(self, parent, title=None, subtitle=None, pad=(14, 10)):
        outer = tk.Frame(parent, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        outer.pack(fill="x", pady=(0, 7))
        inner = tk.Frame(outer, bg=C_CARD)
        inner.pack(fill="both", expand=True, padx=pad[0], pady=pad[1])
        if title:
            tk.Label(inner, text=title, bg=C_CARD, fg=C_TEXT, font=F(10, True)).pack(anchor="w")
        if subtitle:
            tk.Label(inner, text=subtitle, bg=C_CARD, fg=C_MUTED, font=F(8), justify="left").pack(anchor="w", pady=(2, 8))
        return inner

    def _icon(self, name: str, color: str, size: int = 16):
        cache_key = (name, color, size)
        if cache_key in self._icon_refs:
            return self._icon_refs[cache_key]
        try:
            from PIL import Image, ImageDraw, ImageTk
        except Exception:
            return None
        k = 4
        S = size * k
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        def L(pts, w=1.5, fill=True):
            xy = [(int(x * S), int(y * S)) for x, y in pts]
            if fill and len(xy) > 2:
                d.polygon(xy, fill=color)
            else:
                d.line(xy, fill=color, width=max(1, int(round(w * k))), joint="curve")
        def R(x1, y1, x2, y2, w=1.4, radius=1.5):
            d.rounded_rectangle([int(x1*S), int(y1*S), int(x2*S), int(y2*S)], radius=int(radius*k),
                                outline=color, width=max(1, int(round(w*k))))
        def C(cx, cy, r, w=1.4, fill=False):
            box = [int((cx-r)*S), int((cy-r)*S), int((cx+r)*S), int((cy+r)*S)]
            if fill:
                d.ellipse(box, fill=color)
            else:
                d.ellipse(box, outline=color, width=max(1, int(round(w*k))))
        if name == "play":
            L([(5, 3.5), (13.5, 8), (5, 12.5)], fill=True)
        elif name == "preview":
            R(2, 3, 14, 13, 1.3, 2)
            L([(6.5, 5.8), (11, 8), (6.5, 10.2)], fill=True)
        elif name == "models":
            L([(8, 2), (13.5, 5), (13.5, 11), (8, 14), (2.5, 11), (2.5, 5)], w=1.4, fill=False)
            d.line([(int(2.5*S), int(5*S)), (int(8*S), int(8*S)), (int(13.5*S), int(5*S))], fill=color, width=int(1.3*k))
            d.line([(int(8*S), int(8*S)), (int(8*S), int(14*S))], fill=color, width=int(1.3*k))
        elif name == "log":
            R(2, 3, 14, 13, 1.3, 2)
            d.line([(int(4.5*S), int(6*S)), (int(7*S), int(8*S)), (int(4.5*S), int(10*S))], fill=color, width=int(1.3*k), joint="curve")
            d.line([(int(8.5*S), int(10.5*S)), (int(11.5*S), int(10.5*S))], fill=color, width=int(1.3*k))
        elif name == "appearance":
            for yy, cx in ((4.5, 6.0), (8.0, 10.0), (11.5, 5.0)):
                d.line([(int(2.5*S), int(yy*S)), (int(13.5*S), int(yy*S))], fill=color, width=int(1.3*k))
                C(cx, yy, 1.7, fill=True)
        elif name == "about":
            C(8, 8, 6.0, 1.4)
            C(8, 5.4, 0.8, fill=True)
            d.line([(int(8*S), int(7.6*S)), (int(8*S), int(11.5*S))], fill=color, width=int(1.4*k))
        elif name == "video":
            R(1.8, 4, 11, 12.5, 1.3, 2)
            L([(11, 7), (14.2, 5.3), (14.2, 11), (11, 9.4)], fill=True)
        elif name == "export":
            d.line([(int(8*S), int(2.5*S)), (int(8*S), int(10.5*S))], fill=color, width=int(1.5*k))
            L([(5, 7.8), (8, 11), (11, 7.8)], w=1.5, fill=False)
            d.line([(int(3*S), int(13.2*S)), (int(13*S), int(13.2*S))], fill=color, width=int(1.5*k))
        elif name == "layout":
            R(2, 2.5, 14, 13.5, 1.3, 2)
            d.line([(int(6*S), int(2.5*S)), (int(6*S), int(13.5*S))], fill=color, width=int(1.2*k))
            d.line([(int(6*S), int(8*S)), (int(14*S), int(8*S))], fill=color, width=int(1.2*k))
        elif name == "undo" or name == "redo":
            if name == "redo":
                im = im.transpose(Image.FLIP_LEFT_RIGHT)
            d.arc([int(3*S), int(4*S), int(13*S), int(13*S)], start=200, end=340, fill=color, width=int(1.5*k))
            L([(3, 6.2), (4.8, 10), (8.5, 8.2)], fill=True)
        elif name == "zoom_in" or name == "zoom_out":
            C(7, 7, 4.2, 1.5)
            d.line([(int(10.2*S), int(10.2*S)), (int(14*S), int(14*S))], fill=color, width=int(1.8*k))
            d.line([(int(5*S), int(7*S)), (int(9*S), int(7*S))], fill=color, width=int(1.3*k))
            if name == "zoom_in":
                d.line([(int(7*S), int(5*S)), (int(7*S), int(9*S))], fill=color, width=int(1.3*k))
        else:
            C(8, 8, 4, fill=True)
        im = im.resize((size, size), Image.LANCZOS)
        photo = ImageTk.PhotoImage(im)
        self._icon_refs[cache_key] = photo
        return photo

    def _load_photo_fit(self, name: str, box_w: int, box_h: int):
        p = self._find_asset("docs/images/" + name)
        if not p:
            return None
        try:
            from PIL import Image, ImageTk
            im = Image.open(p).convert("RGBA")
            im.thumbnail((box_w, box_h), Image.LANCZOS)
            ph = ImageTk.PhotoImage(im)
            self._photo_refs.append(ph)
            return ph
        except Exception:
            return self._load_photo(name, subsample=max(1, int(256 / max(32, box_w))))

    # ------------------------------------------------------------------ menu
    def _build_menu(self):
        menubar = tk.Menu(self)
        menu_kw = dict(tearoff=0, bg=C_CARD, fg=C_TEXT, activebackground=C_ACCENT, activeforeground="#ffffff",
                       disabledforeground=C_MUTED, relief="flat", bd=0)

        def sub(title, items):
            m = tk.Menu(menubar, **menu_kw)
            for it in items:
                if it is None:
                    m.add_separator()
                elif isinstance(it, tuple) and len(it) == 3 and callable(it[1]):
                    m.add_command(label=it[0], accelerator=it[2], command=it[1])
                elif isinstance(it, tuple) and len(it) == 4:
                    m.add_command(label=it[0], accelerator=it[3], command=it[1], state=it[2])
                elif isinstance(it, tuple):
                    m.add_command(label=it[0], accelerator=it[1] if len(it) > 1 else "", command=it[1] if callable(it[1]) else None)
            menubar.add_cascade(label=title, menu=m)
            return m

        def cmd(label, fn, acc=""):
            return (label, fn, acc)

        def go_export(fmt):
            def _f():
                self.show_page("preview")
                self._export_subtitle(fmt)
            return _f

        sub("文件", [
            cmd("选择视频…", self._pick_file, "Ctrl+O"),
            cmd("选择文件夹…", self._pick_dir, "Ctrl+Shift+O"),
            cmd("打开字幕文件…", lambda: (self.show_page("preview"), self._pick_subtitle()), "Ctrl+Shift+S"),
            None,
            cmd("导出 SRT…", go_export("srt"), "Ctrl+E"),
            cmd("导出 ASS…", go_export("ass"), "Ctrl+Shift+E"),
            cmd("打开输出目录", self._open_out, "Ctrl+Shift+D"),
            None,
            cmd("退出", self._on_close, "Alt+F4"),
        ])
        sub("编辑", [
            cmd("撤销", self._undo, "Ctrl+Z"),
            cmd("重做", self._redo, "Ctrl+Y"),
            None,
            cmd("新增字幕", self._menu_add_cue, "Insert"),
            cmd("删除选中字幕", self._menu_delete_cue, "Delete"),
            cmd("复制字幕文本", self._copy_selected_cue, "Ctrl+Shift+C"),
            None,
            cmd("搜索字幕", self._focus_search, "Ctrl+F"),
        ])
        sub("视图", [
            cmd("生成字幕", lambda: self.show_page("generate"), "Ctrl+1"),
            cmd("字幕预览与校对", lambda: self.show_page("preview"), "Ctrl+2"),
            cmd("模型管理", lambda: self.show_page("models"), "Ctrl+3"),
            cmd("运行日志", lambda: self.show_page("log"), "Ctrl+4"),
            cmd("外观与布局", lambda: self.show_page("appearance"), "Ctrl+5"),
            cmd("关于 KoeSub", lambda: self.show_page("about"), "Ctrl+6"),
            None,
            cmd("显示 / 隐藏侧边栏", self._toggle_sidebar, "Ctrl+B"),
            cmd("显示 / 隐藏快捷键卡片", self._toggle_shortcut_card),
            cmd("工作区预设：标准布局", lambda: self._apply_layout_preset("standard")),
            cmd("工作区预设：预览优先", lambda: self._apply_layout_preset("preview")),
            cmd("工作区预设：校对优先", lambda: self._apply_layout_preset("proof")),
            cmd("聚焦预览区模式", self._focus_preview_mode, "Ctrl+Shift+P"),
            None,
            cmd("播放 / 暂停", self._toggle_play, "Space"),
            cmd("重播", self._replay, "Ctrl+R"),
            cmd("上一句", self._prev_cue, "Left"),
            cmd("下一句", self._next_cue, "Right"),
        ])
        tools_menu = [
            cmd("开始生成字幕", self._run, "F5"),
            cmd("停止生成", self._stop, "Esc"),
            None,
            cmd("下一套界面主题…", self._cycle_theme),
            cmd("终端运行完整模型检查", self._run_check_models),
        ]
        if IS_WIN:
            tools_menu += [cmd("安装 / 更新右键菜单", self._install_right_click)]
        sub("工具", tools_menu)
        sub("帮助", [
            cmd("使用文档", lambda: self._open_path(BASE / "docs" / "USAGE.md")),
            cmd("模型下载说明", lambda: self._open_path(BASE / "docs" / "MODELS.md")),
            None,
            cmd("GitHub 项目主页", lambda: self._open_url("https://github.com/Jamekriss/KoeSub")),
            cmd("问题反馈 Issues", lambda: self._open_url("https://github.com/Jamekriss/KoeSub/issues")),
            None,
            cmd("关于 KoeSub", lambda: self.show_page("about")),
        ])
        self.configure(menu=menubar)

    def _bind_shortcuts(self):
        def typing():
            try:
                w = self.focus_get()
                return isinstance(w, (tk.Entry, tk.Text, ttk.Combobox))
            except Exception:
                return False

        def key(fn, accel=None, guard_typing=False, page=None):
            def _h(event=None):
                if guard_typing and typing():
                    return None
                if page and self._current_page != page:
                    return "break"
                fn()
                return "break"
            self.bind_all(accel, _h)

        key(self._pick_file, "<Control-o>")
        key(self._pick_dir, "<Control-Shift-O>")
        key(lambda: (self.show_page("preview"), self._pick_subtitle()), "<Control-Shift-S>")
        key(lambda: (self.show_page("preview"), self._export_subtitle("srt")), "<Control-e>")
        key(lambda: (self.show_page("preview"), self._export_subtitle("ass")), "<Control-Shift-E>")
        key(self._open_out, "<Control-Shift-D>")
        key(self._undo, "<Control-z>", guard_typing=True)
        key(self._redo, "<Control-y>", guard_typing=True)
        key(self._focus_search, "<Control-f>", page="preview")
        key(self._toggle_sidebar, "<Control-b>")
        key(lambda: self._zoom_video(1), "<Control-plus>", page="preview")
        key(lambda: self._zoom_video(1), "<Control-equal>", page="preview")
        key(lambda: self._zoom_video(-1), "<Control-minus>", page="preview")
        key(self._reset_video_view, "<Control-Key-0>", page="preview")
        key(self._focus_preview_mode, "<Control-Shift-P>")
        key(self._run, "<F5>")
        key(self._stop, "<Escape>")
        key(self._replay, "<Control-r>", page="preview")
        for i, k in enumerate(["generate", "preview", "models", "log", "appearance", "about"], 1):
            key(lambda kk=k: self.show_page(kk), f"<Control-Key-{i}>")
        for acc, fn in [("<space>", self._toggle_play), ("<Left>", self._prev_cue), ("<Right>", self._next_cue),
                        ("<Insert>", self._menu_add_cue), ("<Delete>", self._menu_delete_cue)]:
            def _mk(fn=fn):
                def _h(e=None):
                    if typing() or self._current_page != "preview":
                        return None
                    fn()
                    return "break"
                return _h
            self.bind_all(acc, _mk())
        self.bind_all("<Button-3>", self._on_global_context, add="+")

    def _on_global_context(self, event):
        w = event.widget
        if hasattr(self, "tree") and w is self.tree:
            return
        try:
            if w.winfo_class() in ("Text", "TEntry", "Entry", "TCombobox"):
                return
        except Exception:
            return

    def _menu_add_cue(self):
        self.show_page("preview")
        self._add_cue()

    def _menu_delete_cue(self):
        if self._current_page == "preview":
            self._delete_cue()

    def _focus_search(self):
        self.show_page("preview")
        if hasattr(self, "ent_search"):
            self.ent_search.focus_set()
            self.ent_search.selection_range(0, "end")

    def _focus_preview_mode(self):
        self.show_page("preview")
        if self._side_visible:
            self._toggle_sidebar()

    def _cycle_theme(self):
        keys = [k for _lab, k in THEME_CHOICES]
        cur = GUI_PREFS.get("theme", "studio")
        nxt = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0]
        label = dict((k, lab) for lab, k in THEME_CHOICES).get(nxt, nxt)
        if messagebox.askyesno("KoeSub · 外观", f"切换到【{label}】并重启界面？"):
            cfg = read_config()
            cfg.setdefault("gui", {})["theme"] = nxt
            try:
                save_config(cfg)
            except Exception as e:
                messagebox.showerror("KoeSub", f"保存失败：{e}")
                return
            self._restart_gui()

    def _mirror_status(self):
        if hasattr(self, "status_main") and hasattr(self, "var_status"):
            try:
                self.status_main.configure(text="● " + self.var_status.get())
            except Exception:
                pass

    def _set_status(self, text: str):
        if hasattr(self, "status_main"):
            try:
                self.status_main.configure(text=text)
            except Exception:
                pass

    # ----------------------------------------------------------------- layout
    def _build_layout(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # ---- 顶部快速工具栏 ----
        tb = tk.Frame(self, bg=C_TOOLBAR, height=42)
        tb.grid(row=0, column=0, sticky="ew")
        tb.grid_propagate(False)
        tk.Frame(tb, bg=C_BORDER, height=1).pack(side="bottom", fill="x")
        tk.Label(tb, text="KOESUB", bg=C_TOOLBAR, fg=C_TEXT, font=F(11, True)).pack(side="left", padx=(14, 4))
        tk.Label(tb, text="STUDIO", bg=C_TOOLBAR, fg=C_ACCENT, font=F(8, True)).pack(side="left", padx=(0, 12))
        tk.Frame(tb, bg=C_BORDER, width=1, height=22).pack(side="left", padx=(0, 8))

        def tb_btn(text, fn, primary=False, icon=None):
            bg = C_ACCENT if primary else C_TOOLBAR
            fg = "#17130b" if primary else C_TEXT
            abg = C_ACCENT_DARK if primary else C_BUTTON_HOVER
            img = self._icon(icon, fg, 15) if icon else None
            b = tk.Button(tb, text=text, command=fn, bg=bg, fg=fg, activebackground=abg, activeforeground="#17130b" if primary else C_TEXT,
                          image=img, compound="left" if img else "none", relief="flat", bd=0, highlightthickness=0,
                          padx=8, pady=5, font=F(9, primary), cursor="hand2", takefocus=0)
            if img:
                b.image = img
            b.pack(side="left", padx=1, pady=6)
            return b

        tb_btn("生成", self._run, primary=True, icon="play")
        tb_btn("预览校对", lambda: self.show_page("preview"), icon="preview")
        tb_btn("模型", lambda: self.show_page("models"), icon="models")
        tk.Frame(tb, bg=C_BORDER, width=1, height=20).pack(side="left", padx=8)
        tb_btn("打开视频", self._pick_preview_video, icon="video")
        tb_btn("导出 SRT", lambda: (self.show_page("preview"), self._export_subtitle("srt")), icon="export")
        tb_btn("导出 ASS", lambda: (self.show_page("preview"), self._export_subtitle("ass")), icon="export")
        tk.Frame(tb, bg=C_BORDER, width=1, height=20).pack(side="left", padx=8)
        self.tb_undo = tb_btn("", self._undo, icon="undo")
        self.tb_redo = tb_btn("", self._redo, icon="redo")
        tk.Frame(tb, bg=C_BORDER, width=1, height=20).pack(side="left", padx=8)
        self._layout_btn = tb_btn("布局 ▾", lambda: self._show_layout_menu(self._layout_btn), icon="layout")

        self.pill_model = tk.Label(tb, text="", bg=C_ACCENT_SOFT, fg=C_ACCENT, font=F(8, True),
                                   padx=9, pady=3, highlightbackground=C_ACCENT, highlightthickness=1, cursor="hand2")
        self.pill_model.pack(side="right", padx=(6, 14), pady=8)
        self.pill_model.bind("<Button-1>", lambda e: self.show_page("models"))

        # ---- 主区域：左侧栏 + 工作区 ----
        main = tk.Frame(self, bg=C_BG)
        main.grid(row=1, column=0, sticky="nsew")
        self._main = main

        side = tk.Frame(main, bg=C_SIDEBAR, width=188)
        self._side = side
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Frame(side, bg=C_BORDER, width=1).pack(side="right", fill="y")

        brand = tk.Frame(side, bg=C_SIDEBAR)
        brand.pack(fill="x", padx=12, pady=(12, 10))
        self._side_avatar = None
        avatar = self._load_photo_fit("mascot_avatar.png", 46, 46) if GUI_PREFS.get("show_mascot", True) else None
        if avatar is not None:
            self._side_avatar = avatar
            top_row = tk.Frame(brand, bg=C_SIDEBAR)
            top_row.pack(fill="x")
            tk.Label(top_row, image=avatar, bg=C_SIDEBAR, bd=0).pack(side="left", padx=(0, 8))
            txt_col = tk.Frame(top_row, bg=C_SIDEBAR)
            txt_col.pack(side="left", fill="x", expand=True)
            tk.Label(txt_col, text="KoeSub", bg=C_SIDEBAR, fg="#ffffff", font=F(14, True)).pack(anchor="w")
            tk.Label(txt_col, text="字幕与 OCR 工作台", bg=C_SIDEBAR, fg=C_SIDEBAR_MUTED, font=F(7)).pack(anchor="w", pady=(1, 0))
        else:
            tk.Label(brand, text="KoeSub", bg=C_SIDEBAR, fg="#ffffff", font=F(15, True)).pack(anchor="w")
            tk.Label(brand, text="字幕与 OCR 工作台", bg=C_SIDEBAR, fg=C_SIDEBAR_MUTED, font=F(8)).pack(anchor="w", pady=(2, 0))

        def section(text):
            tk.Label(side, text=text, bg=C_SIDEBAR, fg=C_SIDEBAR_MUTED, font=F(7, True), anchor="w").pack(fill="x", padx=14, pady=(8, 3))

        self.nav_buttons = {}
        self.nav_marks = {}

        def nav_row(key, label, icon_name=None):
            row = tk.Frame(side, bg=C_SIDEBAR, cursor="hand2")
            row.pack(fill="x", pady=0)
            mark = tk.Frame(row, bg=C_SIDEBAR, width=2, height=32)
            mark.pack(side="left", fill="y")
            mark.pack_propagate(False)
            _img = self._icon(icon_name, C_SIDEBAR_FG, 15) if icon_name else None
            b = tk.Button(row, text=label, anchor="w", command=lambda k=key: self.show_page(k),
                          image=_img, compound="left" if _img else "none",
                          bg=C_SIDEBAR, fg=C_SIDEBAR_FG, activebackground=C_SIDEBAR_HOVER, activeforeground="#ffffff",
                          relief="flat", bd=0, highlightthickness=0, padx=10, pady=7, font=F(9), cursor="hand2",
                          takefocus=0)
            if _img:
                b.image = _img
            b.pack(side="left", fill="x", expand=True)
            row.bind("<Enter>", lambda e, r=row, btn=b: (r.configure(bg=C_SIDEBAR_HOVER), btn.configure(bg=C_SIDEBAR_HOVER)))
            row.bind("<Leave>", lambda e, r=row, btn=b, k=key: self._nav_leave(r, btn, k))
            self.nav_buttons[key] = b
            self.nav_marks[key] = mark

        section("工作区")
        nav_row("generate", "生成字幕", "play")
        nav_row("preview", "预览与校对", "preview")
        section("资源")
        nav_row("models", "模型管理", "models")
        nav_row("log", "运行日志", "log")
        section("系统")
        nav_row("appearance", "外观与布局", "appearance")
        nav_row("about", "关于 KoeSub", "about")

        footer = tk.Frame(side, bg=C_SIDEBAR)
        footer.pack(side="bottom", fill="x", padx=12, pady=10)
        tk.Frame(footer, bg=C_BORDER, height=1).pack(fill="x", pady=(0, 8))
        tk.Label(footer, text=f"{VERSION}  ·  本地离线运行", bg=C_SIDEBAR, fg=C_SIDEBAR_MUTED, font=F(7)).pack(anchor="w")
        tk.Label(footer, text="视频与字幕不上传云端", bg=C_SIDEBAR, fg=C_SIDEBAR_MUTED, font=F(7)).pack(anchor="w", pady=(2, 0))

        right = tk.Frame(main, bg=C_BG)
        self._right = right
        right.pack(side="left", fill="both", expand=True)
        if not self._side_visible:
            self._side.pack_forget()
        header = tk.Frame(right, bg=C_BG)
        header.pack(fill="x", padx=16, pady=(10, 6))
        hleft = tk.Frame(header, bg=C_BG)
        hleft.pack(side="left", fill="x", expand=True)
        self.header_title = tk.Label(hleft, text="", bg=C_BG, fg=C_TEXT, font=F(15, True))
        self.header_title.pack(anchor="w")
        self.header_sub = tk.Label(hleft, text="", bg=C_BG, fg=C_MUTED, font=F(8))
        self.header_sub.pack(anchor="w", pady=(2, 0))

        self.content = tk.Frame(right, bg=C_BG)
        self.content.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        # ---- 底部状态栏 ----
        sb = tk.Frame(self, bg=C_STATUS, height=24)
        sb.grid(row=2, column=0, sticky="ew")
        sb.grid_propagate(False)
        tk.Frame(sb, bg=C_BORDER, height=1).pack(side="top", fill="x")
        self.status_main = tk.Label(sb, text="● 就绪", bg=C_STATUS, fg=C_TEXT, font=F(8), anchor="w")
        self.status_main.pack(side="left", padx=(10, 0))
        self.status_page = tk.Label(sb, text="", bg=C_STATUS, fg=C_MUTED, font=F(8), anchor="w")
        self.status_page.pack(side="left", padx=(18, 0))
        self.status_file = tk.Label(sb, text="", bg=C_STATUS, fg=C_MUTED, font=F(8), anchor="e")
        self.status_file.pack(side="right", padx=(0, 10))
        tk.Label(sb, text="本地离线 · 不上传视频", bg=C_STATUS, fg=C_MUTED, font=F(8)).pack(side="right", padx=(0, 18))

    def _nav_leave(self, row, btn, key):
        if self._current_page == key:
            return
        try:
            row.configure(bg=C_SIDEBAR)
            btn.configure(bg=C_SIDEBAR)
        except Exception:
            pass

    def _set_sidebar_visible(self, visible: bool):
        visible = bool(visible)
        if visible == self._side_visible:
            return
        if visible:
            self._side.pack(side="left", fill="y", before=self._right)
        else:
            self._side.pack_forget()
        self._side_visible = visible
        self._sidebar_user_visible = visible

    def _toggle_sidebar(self):
        self._set_sidebar_visible(not self._side_visible)
        self._save_layout_prefs()

    def _set_shortcut_card(self, visible: bool):
        try:
            mapped = bool(self.shortcut_card.winfo_manager())
            if visible and not mapped:
                self.shortcut_card.pack(side="bottom", fill="x", pady=(8, 0))
            elif not visible and mapped:
                self.shortcut_card.pack_forget()
        except Exception:
            pass

    def _toggle_shortcut_card(self):
        GUI_PREFS["show_shortcut_card"] = not bool(GUI_PREFS.get("show_shortcut_card", True))
        self._set_shortcut_card(GUI_PREFS["show_shortcut_card"])
        self._save_layout_prefs()

    def _set_preview_split(self, x: int):
        try:
            x = max(360, min(900, int(x)))
            if hasattr(self, "_preview_body") and self._preview_body.winfo_manager():
                self._preview_body.update_idletasks()
                self._preview_body.sash_place(0, x, 0)
                GUIPREFS_TMP = None
                GUI_PREFS["preview_split"] = x
        except Exception:
            pass

    def _on_preview_sash(self, event=None):
        try:
            x = int(self._preview_body.sash_coord(0)[0])
            if 340 <= x <= 920:
                GUI_PREFS["preview_split"] = x
                if self._sash_save_after:
                    try:
                        self.after_cancel(self._sash_save_after)
                    except Exception:
                        pass
                self._sash_save_after = self.after(500, self._save_layout_prefs)
        except Exception:
            pass

    def _apply_layout_preset(self, key: str, persist: bool = True):
        specs = {"standard": (True, True, 480), "preview": (False, False, 620), "proof": (True, False, 380)}
        if key not in specs:
            key = "standard"
        side, shortcuts, split = specs[key]
        GUI_PREFS["layout_preset"] = key
        GUI_PREFS["show_shortcut_card"] = shortcuts
        GUI_PREFS["preview_split"] = split
        self._set_sidebar_visible(side)
        self._set_shortcut_card(shortcuts)
        if self._current_page == "preview":
            self.after(60, lambda: self._set_preview_split(split))
        if persist:
            self._save_layout_prefs()
        if hasattr(self, "var_status"):
            self.var_status.set(f"已切换工作区布局：{dict((k, n) for n, k in LAYOUT_PRESETS).get(key, key)}")

    def _save_layout_prefs(self):
        self._sash_save_after = None
        try:
            cfg = read_config()
            g = cfg.setdefault("gui", {})
            g["layout"] = {
                "preset": GUI_PREFS.get("layout_preset", "standard"),
                "sidebar_visible": bool(self._side_visible),
                "show_shortcut_card": bool(GUI_PREFS.get("show_shortcut_card", True)),
                "preview_split": int(GUI_PREFS.get("preview_split", 480)),
            }
            save_config(cfg)
        except Exception:
            pass

    def _show_layout_menu(self, widget):
        m = tk.Menu(self, tearoff=0, bg=C_CARD, fg=C_TEXT, activebackground=C_ACCENT,
                    activeforeground="#17130b", relief="flat", bd=1)
        cur = GUI_PREFS.get("layout_preset", "standard")
        for label, key in LAYOUT_PRESETS:
            m.add_command(label=("●  " if key == cur else "○  ") + label,
                          command=lambda k=key: self._apply_layout_preset(k))
        m.add_separator()
        m.add_command(label=("☑  " if self._side_visible else "☐  ") + "显示侧边栏",
                      command=self._toggle_sidebar)
        m.add_command(label=("☑  " if GUI_PREFS.get("show_shortcut_card", True) else "☐  ") + "显示快捷键卡片",
                      command=self._toggle_shortcut_card)
        m.add_separator()
        m.add_command(label="自定义布局（打开外观与布局）", command=lambda: self.show_page("appearance"))
        try:
            m.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())
        finally:
            try:
                m.grab_release()
            except Exception:
                pass

    def show_page(self, key: str):
        if key not in self.pages:
            return
        for k, p in self.pages.items():
            p.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        title, sub = self.page_meta.get(key, ("", ""))
        self.header_title.configure(text=title)
        self.header_sub.configure(text=sub)
        if key != "preview" and getattr(self, "_preview_playing", False):
            try:
                self._pause()
            except Exception:
                pass
        for k, b in self.nav_buttons.items():
            active = (k == key)
            b.configure(bg=C_ACCENT_SOFT if active else C_SIDEBAR, fg=C_ACCENT if active else C_SIDEBAR_FG)
            mk = self.nav_marks.get(k)
            if mk is not None:
                mk.configure(bg=C_ACCENT if active else C_SIDEBAR)
            if active and hasattr(self, "status_page"):
                self.status_page.configure(text=f"{title}  ·  {VERSION}")
        self._current_page = key
        if key == "preview":
            if not getattr(self, "_preview_split_applied", False):
                self._preview_split_applied = True
                self.after(80, lambda: self._set_preview_split(GUI_PREFS.get("preview_split", 480)))
            if not (self._live_active and self._live_cues):
                self._load_preview(auto=False)
            self._sync_preview_video()
        elif key == "models":
            self._refresh_model_status()
            self._refresh_dl_defaults()

    def _make_page(self, key: str) -> tk.Frame:
        page = tk.Frame(self.content, bg=C_BG)
        self.pages[key] = page
        return page

    # ---------------------------------------------------------- 生成字幕页
    def _build_generate_page(self):
        page = self._make_page("generate")

        c1 = self._card(page, "1. 选择视频或文件夹", "支持 MP4 / MKV / AVI / MOV / WEBM 等；也可以直接把路径粘贴到输入框")
        row = tk.Frame(c1, bg=C_CARD)
        row.pack(fill="x")
        self.var_target = tk.StringVar()
        self.ent_target = tk.Entry(row, textvariable=self.var_target, font=F(10), relief="solid", bd=1, highlightthickness=0)
        self.ent_target.pack(side="left", fill="x", expand=True, ipady=7)
        self._button(row, "选择视频…", self._pick_file).pack(side="left", padx=(8, 0))
        self._button(row, "选择文件夹…", self._pick_dir).pack(side="left", padx=(6, 0))

        c2 = self._card(page, "2. 处理模式")
        self.var_mode_label = tk.StringVar(value=ASR_MODES[0][0])
        modes_row = tk.Frame(c2, bg=C_CARD)
        modes_row.pack(fill="x")
        self.mode_radios = []
        self._mode_cards = {}
        for i, (label, key, desc) in enumerate(ASR_MODES):
            box = tk.Frame(modes_row, bg=C_SOFT, highlightbackground=C_BORDER, highlightthickness=1, cursor="hand2")
            box.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            modes_row.grid_columnconfigure(i, weight=1)
            head = tk.Frame(box, bg=C_SOFT, cursor="hand2")
            head.pack(fill="x", padx=10, pady=(8, 0))
            ind = tk.Label(head, text="○", bg=C_SOFT, fg=C_MUTED, font=F(11, True), cursor="hand2")
            ind.pack(side="left", padx=(0, 6))
            title = tk.Label(head, text=label, bg=C_SOFT, fg=C_TEXT, font=F(10, True), anchor="w", cursor="hand2")
            title.pack(side="left", fill="x", expand=True)
            desc_lb = tk.Label(box, text=desc, bg=C_SOFT, fg=C_MUTED, font=F(8), wraplength=260, justify="left", cursor="hand2")
            desc_lb.pack(anchor="w", padx=(31, 10), pady=(2, 9))
            for w in (box, head, ind, title, desc_lb):
                w.bind("<Button-1>", lambda e, lb=label: self._select_mode(lb))
            self._mode_cards[label] = (box, head, ind, title, desc_lb)
            self.mode_radios.append(title)
        self._select_mode(ASR_MODES[0][0], notify=False)

        c3 = self._card(page, "3. 识别与输出选项")
        grid = tk.Frame(c3, bg=C_CARD)
        grid.pack(fill="x")
        for col in (1, 3):
            grid.grid_columnconfigure(col, weight=1)

        def lbl(parent, text, r, c, **kw):
            kw.pop("sticky", None)
            return tk.Label(parent, text=text, bg=C_CARD, fg=C_MUTED, font=F(9), **kw)

        lbl(grid, "识别引擎", 0, 0, sticky="w", pady=6)
        self.var_eng = tk.StringVar(value=ENGINES[0][0])
        self.cb_eng = ttk.Combobox(grid, textvariable=self.var_eng, values=[x[0] for x in ENGINES], state="readonly", width=38)
        self.cb_eng.grid(row=0, column=1, sticky="ew", padx=(10, 22), pady=6)
        lbl(grid, "输出语言", 0, 2, sticky="w", pady=6)
        self.var_lang = tk.StringVar(value=LANGS[0][0])
        self.cb_lang = ttk.Combobox(grid, textvariable=self.var_lang, values=[x[0] for x in LANGS], state="readonly", width=20)
        self.cb_lang.grid(row=0, column=3, sticky="ew", padx=(10, 0), pady=6)

        lbl(grid, "输出格式", 1, 0, sticky="w", pady=6)
        self.var_fmt = tk.StringVar(value=FMTS[2][0])
        self.cb_fmt = ttk.Combobox(grid, textvariable=self.var_fmt, values=[x[0] for x in FMTS], state="readonly", width=38)
        self.cb_fmt.grid(row=1, column=1, sticky="ew", padx=(10, 22), pady=6)
        lbl(grid, "翻译模型", 1, 2, sticky="w", pady=6)
        self.var_mt = tk.StringVar(value="Sakura-Galtransl-7B-v3.7（推荐）")
        self.cb_mt = ttk.Combobox(grid, textvariable=self.var_mt, values=["Sakura-Galtransl-7B-v3.7（推荐）"], state="readonly", width=30)
        self.cb_mt.grid(row=1, column=3, sticky="ew", padx=(10, 0), pady=6)

        checks = tk.Frame(grid, bg=C_CARD)
        checks.grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.var_song = tk.BooleanVar(value=False)
        self.chk_song = tk.Checkbutton(checks, text="按歌曲 / OP / ED 处理（默认否；交给用户判断，不按文件名猜）", variable=self.var_song,
                                       bg=C_CARD, activebackground=C_CARD, fg=C_TEXT, selectcolor=C_ACCENT, font=F(9), anchor="w")
        self.chk_song.pack(side="left")
        self.var_force = tk.BooleanVar(value=False)
        self.chk_force = tk.Checkbutton(checks, text="强制重跑（忽略已完成标记）", variable=self.var_force,
                                        bg=C_CARD, activebackground=C_CARD, fg=C_TEXT, selectcolor=C_ACCENT, font=F(9), anchor="w")
        self.chk_force.pack(side="left", padx=(18, 0))

        self.ocr_box = tk.Frame(grid, bg=C_CARD)
        self.ocr_box.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        lbl(self.ocr_box, "字幕位置", 0, 0, sticky="w").pack(side="left")
        self.var_ocr_mode = tk.StringVar(value=OCR_MODES[0][0])
        self.cb_ocr_mode = ttk.Combobox(self.ocr_box, textvariable=self.var_ocr_mode, values=[x[0] for x in OCR_MODES], state="readonly", width=30)
        self.cb_ocr_mode.pack(side="left", padx=(10, 20))
        lbl(self.ocr_box, "OCR 格式", 0, 0, sticky="w").pack(side="left")
        self.var_ocr_fmt = tk.StringVar(value=OCR_FMTS[2][0])
        self.cb_ocr_fmt = ttk.Combobox(self.ocr_box, textvariable=self.var_ocr_fmt, values=[x[0] for x in OCR_FMTS], state="readonly", width=16)
        self.cb_ocr_fmt.pack(side="left", padx=(10, 0))

        self.gal_box = tk.Frame(grid, bg=C_CARD)
        self.gal_box.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        lbl(self.gal_box, "语音引擎", 0, 0, sticky="w").pack(side="left")
        self.var_gal_backend = tk.StringVar(value="MOSS 精修")
        self.cb_gal_backend = ttk.Combobox(self.gal_box, textvariable=self.var_gal_backend, values=["MOSS 精修", "C2 高速"], state="readonly", width=18)
        self.cb_gal_backend.pack(side="left", padx=(10, 0))

        self.asr_hint = tk.Label(grid, text="提示：C2 最快；MOSS 最准；MOSS 快速跳过第二意见共识，速度与质量折中。", bg=C_CARD, fg=C_MUTED, font=F(8))
        self.asr_hint.grid(row=4, column=0, columnspan=4, sticky="w", pady=(8, 0))

        bar_card = self._card(page, pad=(14, 12))
        bar = tk.Frame(bar_card, bg=C_CARD)
        bar.pack(fill="x")
        self.btn_run = self._button(bar, "▶  开始生成字幕", self._run, kind="primary", width=18)
        self.btn_run.pack(side="left")
        self.btn_stop = self._button(bar, "■  停止", self._stop, kind="danger", state="disabled", width=9)
        self.btn_stop.pack(side="left", padx=(8, 0))
        self._button(bar, "打开输出目录", self._open_out).pack(side="left", padx=(8, 0))
        self._button(bar, "播放视频", self._open_video).pack(side="left", padx=(8, 0))
        if IS_WIN:
            self._button(bar, "安装右键菜单", self._install_right_click).pack(side="right")
        self.var_status = tk.StringVar(value="就绪")
        self.lbl_status = tk.Label(bar, textvariable=self.var_status, bg=C_CARD, fg=C_MUTED, font=F(9))
        self.lbl_status.pack(side="right", padx=(0, 14))
        self.task_pb = ttk.Progressbar(page, mode="indeterminate")

        self._mode_changed()

    def _select_mode(self, label: str, notify: bool = True):
        self.var_mode_label.set(label)
        for lb, (box, head, ind, title, desc_lb) in getattr(self, "_mode_cards", {}).items():
            active = (lb == label)
            bg = C_ACCENT_SOFT if active else C_SOFT
            border = C_ACCENT if active else C_BORDER
            box.configure(bg=bg, highlightbackground=border, highlightcolor=border)
            for w in (head, ind, title, desc_lb):
                w.configure(bg=bg)
            ind.configure(text="●" if active else "○", fg=C_ACCENT if active else C_MUTED)
            title.configure(fg=C_TEXT if active else C_SIDEBAR_FG)
        if notify:
            self._mode_changed()

    def _mode_changed(self):
        label = self.var_mode_label.get()
        mode = next((k for name, k, _ in ASR_MODES if name == label), "asr")
        asr_state = "normal" if mode == "asr" else "disabled"
        for w in (self.cb_eng, self.cb_lang, self.cb_fmt, self.cb_mt, self.chk_song):
            try:
                w.configure(state="readonly" if asr_state == "normal" and isinstance(w, ttk.Combobox) else asr_state)
            except Exception:
                pass
        self.ocr_box.grid_remove()
        self.gal_box.grid_remove()
        if mode == "ocr":
            self.ocr_box.grid()
            self.asr_hint.configure(text="OCR 模式只识别硬字幕/画面文字，不翻译；输出与原视频同名的 ASS / SRT。")
        elif mode == "galgame":
            self.gal_box.grid()
            self.asr_hint.configure(text="Galgame 融合模式：OCR 对话 + 语音识别互补，一次处理一个视频。")
        else:
            self.asr_hint.configure(text="提示：C2 最快；MOSS 最准；MOSS 快速跳过第二意见共识，速度与质量折中。")

    # -------------------------------------------------------------- 预览页
    def _build_preview_page(self):
        page = self._make_page("preview")

        top = tk.Frame(page, bg=C_BG)
        top.pack(fill="x", pady=(0, 8))
        self.var_preview = tk.StringVar(value="尚未加载字幕")
        tk.Label(top, textvariable=self.var_preview, bg=C_BG, fg=C_MUTED, font=F(9)).pack(side="left", fill="x", expand=True)
        self._button(top, "刷新", lambda: self._load_preview(auto=True), kind="ghost").pack(side="right", padx=(6, 0))
        self._button(top, "打开字幕文件…", self._pick_subtitle, kind="ghost").pack(side="right", padx=(6, 0))
        self._button(top, "打开输出目录", self._open_out, kind="ghost").pack(side="right", padx=(6, 0))

        body = tk.PanedWindow(page, orient="horizontal", bg=C_BORDER, sashwidth=5, sashrelief="flat",
                              bd=0, opaqueresize=True)
        body.pack(fill="both", expand=True)
        self._preview_body = body
        body.bind("<ButtonRelease-1>", self._on_preview_sash)
        _split = int(GUI_PREFS.get("preview_split", 480))

        # ---------------- 左：视频预览 + 时间轴 ----------------
        left = tk.Frame(body, bg=C_CARD, width=480, highlightbackground=C_BORDER, highlightthickness=1)
        lw = tk.Frame(left, bg=C_CARD)
        lw.pack(fill="both", expand=True, padx=10, pady=8)

        head = tk.Frame(lw, bg=C_CARD)
        head.pack(fill="x", pady=(0, 5))
        tk.Label(head, text="视频预览", bg=C_CARD, fg=C_TEXT, font=F(10, True)).pack(side="left")
        self.var_video_name = tk.StringVar(value="")
        tk.Label(head, textvariable=self.var_video_name, bg=C_CARD, fg=C_MUTED, font=F(8)).pack(side="left", padx=(8, 0))
        tk.Button(head, text="选择视频…", command=self._pick_preview_video, bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BORDER, relief="flat", bd=0, padx=8, pady=3, font=F(8), cursor="hand2").pack(side="right")

        holder = tk.Frame(lw, bg="#000000", height=286)
        holder.pack(fill="x")
        holder.pack_propagate(False)
        self.video_canvas = tk.Canvas(holder, bg="#000000", highlightthickness=0, bd=0, cursor="hand2")
        self.video_canvas.pack(fill="both", expand=True)
        self._video_item = self.video_canvas.create_text(
            220, 143, text="尚未加载视频\n在「生成字幕」选择视频后会自动显示，或点右上角「选择视频…」",
            fill="#a9a69f", font=F(9), justify="center", anchor="center", width=380)
        self._video_photo_item = self.video_canvas.create_image(
            220, 143, image="", state="hidden", anchor="center")
        self.video_canvas.bind("<ButtonPress-1>", self._on_video_press)
        self.video_canvas.bind("<B1-Motion>", self._on_video_drag)
        self.video_canvas.bind("<ButtonRelease-1>", self._on_video_release)
        self.video_canvas.bind("<MouseWheel>", self._on_video_wheel)
        self.video_canvas.bind("<Double-Button-1>", lambda e: self._reset_video_view())
        self.video_canvas.bind("<Configure>", lambda e: self._refresh_video_view(False))

        self.var_sub_overlay = tk.StringVar(value=" ")
        self.lbl_overlay = tk.Label(lw, textvariable=self.var_sub_overlay, bg=C_SUB_BG, fg=C_SUB_FG,
                                    font=(UI_FONT, max(10, 11 + FONT_DELTA), "bold"), height=2,
                                    wraplength=448, justify="center", anchor="center")
        self.lbl_overlay.pack(fill="x", pady=(5, 4))

        ctrl = tk.Frame(lw, bg=C_CARD)
        ctrl.pack(fill="x", pady=(0, 4))
        self.btn_play = tk.Button(ctrl, text="▶ 播放", command=self._toggle_play, bg=C_ACCENT, fg="#17130b",
                                  activebackground=C_ACCENT_DARK, activeforeground="#17130b", relief="flat", bd=0,
                                  padx=12, pady=5, font=F(9, True), cursor="hand2")
        self.btn_play.pack(side="left")
        tk.Button(ctrl, text="−1s", command=lambda: self._seek_to(self._preview_time - 1.0), bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BORDER, relief="flat", bd=0, padx=5, pady=5, font=F(8), cursor="hand2").pack(side="left", padx=(5, 0))
        tk.Button(ctrl, text="+1s", command=lambda: self._seek_to(self._preview_time + 1.0), bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BORDER, relief="flat", bd=0, padx=5, pady=5, font=F(8), cursor="hand2").pack(side="left", padx=(3, 0))
        self.btn_mute = tk.Button(ctrl, text="有声", command=self._toggle_mute, bg=C_SOFT, fg=C_TEXT,
                                  activebackground=C_BORDER, relief="flat", bd=0, padx=6, pady=5, font=F(8), cursor="hand2")
        self.btn_mute.pack(side="left", padx=(6, 0))
        self.btn_loop = tk.Button(ctrl, text="↻", command=self._replay, bg=C_SOFT, fg=C_TEXT,
                                  activebackground=C_BORDER, relief="flat", bd=0, padx=6, pady=5, font=F(8), cursor="hand2")
        self.btn_loop.pack(side="left", padx=(3, 0))
        self.var_video_time = tk.StringVar(value="00:00.00 / 00:00.00")
        tk.Label(ctrl, textvariable=self.var_video_time, bg=C_CARD, fg=C_TEXT, font=(MONO_FONT, 8)).pack(side="right")
        self.var_video_zoom = tk.StringVar(value="100%")
        tk.Button(ctrl, text="适应", command=self._reset_video_view, bg=C_SOFT, fg=C_MUTED,
                  activebackground=C_BUTTON_HOVER, relief="flat", bd=0, padx=4, pady=5, font=F(7), cursor="hand2").pack(side="right", padx=(2, 0))
        tk.Button(ctrl, text="+", command=lambda: self._zoom_video(1), bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BUTTON_HOVER, relief="flat", bd=0, padx=5, pady=5, font=F(8), cursor="hand2").pack(side="right", padx=(2, 0))
        tk.Label(ctrl, textvariable=self.var_video_zoom, bg=C_CARD, fg=C_MUTED, font=(MONO_FONT, 7), width=4).pack(side="right", padx=(1, 1))
        tk.Button(ctrl, text="−", command=lambda: self._zoom_video(-1), bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BUTTON_HOVER, relief="flat", bd=0, padx=5, pady=5, font=F(8), cursor="hand2").pack(side="right")

        self.play_pb = ttk.Progressbar(lw, maximum=1000, mode="determinate", style="Horizontal.TProgressbar")
        self.play_pb.pack(fill="x", pady=(0, 4))

        self.tl_canvas = tk.Canvas(lw, height=98, bg=C_SUB_BG, highlightthickness=1, highlightbackground=C_BORDER, bd=0)
        self.tl_canvas.pack(fill="x", pady=(4, 2))
        self.tl_canvas.bind("<Button-1>", self._on_timeline_click)
        self.tl_canvas.bind("<B1-Motion>", self._on_timeline_drag)
        self.tl_canvas.bind("<Configure>", lambda e: self._draw_timeline())
        tk.Label(lw, text="波形 / 字幕段（高亮=当前句）/ 红线=播放头；点击或拖动跳转",
                 bg=C_CARD, fg=C_MUTED, font=F(8), anchor="w").pack(fill="x")
        keys = tk.Frame(lw, bg=C_SOFT, highlightbackground=C_BORDER, highlightthickness=1)
        self.shortcut_card = keys
        if GUI_PREFS.get("show_shortcut_card", True):
            keys.pack(side="bottom", fill="x", pady=(8, 0))
        tk.Label(keys, text="快捷操作", bg=C_SOFT, fg=C_MUTED, font=F(7, True), anchor="w").grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(5, 2))
        for _i, (_k, _d) in enumerate([("Space", "播放 / 暂停"), ("← / →", "上一句 / 下一句"),
                                       ("Insert", "新增字幕"), ("Delete", "删除选中"),
                                       ("Ctrl+Z / Y", "撤销 / 重做"), ("Ctrl+E", "导出 SRT")]):
            _r, _c = 1 + _i // 2, _i % 2
            tk.Label(keys, text=_k, bg=C_SOFT, fg=C_TEXT, font=(MONO_FONT, 8), anchor="w").grid(
                row=_r, column=_c * 2, sticky="w", padx=(8, 4), pady=1)
            tk.Label(keys, text=_d, bg=C_SOFT, fg=C_MUTED, font=F(8), anchor="w").grid(
                row=_r, column=_c * 2 + 1, sticky="w", padx=(0, 8), pady=1)
        keys.grid_columnconfigure(1, weight=1)
        keys.grid_columnconfigure(3, weight=1)

        # ---------------- 右：手动校对 + 字幕表 + 导出 ----------------
        right = tk.Frame(body, bg=C_BG)
        body.add(left, minsize=360, width=_split, stretch="never")
        body.add(right, minsize=380, stretch="always")

        ed = tk.Frame(right, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        ed.pack(fill="x")
        edw = tk.Frame(ed, bg=C_CARD)
        edw.pack(fill="x", padx=12, pady=9)
        trow = tk.Frame(edw, bg=C_CARD)
        trow.pack(fill="x")
        tk.Label(trow, text="手动校对", bg=C_CARD, fg=C_TEXT, font=F(10, True)).pack(side="left")
        tk.Label(trow, text="时间格式：00:00:01.234 或秒数", bg=C_CARD, fg=C_MUTED, font=F(8)).pack(side="left", padx=(8, 0))

        timerow = tk.Frame(edw, bg=C_CARD)
        timerow.pack(fill="x", pady=(6, 4))
        tk.Label(timerow, text="开始", bg=C_CARD, fg=C_MUTED, font=F(9)).pack(side="left")
        self.var_edit_start = tk.StringVar()
        tk.Entry(timerow, textvariable=self.var_edit_start, font=F(9), width=13, relief="solid", bd=1, highlightthickness=0).pack(side="left", padx=(5, 10), ipady=3)
        tk.Label(timerow, text="结束", bg=C_CARD, fg=C_MUTED, font=F(9)).pack(side="left")
        self.var_edit_end = tk.StringVar()
        tk.Entry(timerow, textvariable=self.var_edit_end, font=F(9), width=13, relief="solid", bd=1, highlightthickness=0).pack(side="left", padx=(5, 0), ipady=3)
        self.var_edit_idx = tk.StringVar(value="未选中")
        tk.Label(timerow, textvariable=self.var_edit_idx, bg=C_CARD, fg=C_ACCENT, font=F(9, True)).pack(side="right")

        self.txt_edit_text = tk.Text(edw, height=4, font=F(10), wrap="word", relief="solid", bd=1, highlightthickness=0,
                                     bg=C_CARD, fg=C_TEXT, insertbackground=C_TEXT, padx=6, pady=4)
        self.txt_edit_text.pack(fill="x")

        btns = tk.Frame(edw, bg=C_CARD)
        btns.pack(fill="x", pady=(6, 0))

        def sbtn(parent, text, cmd, primary=False, danger=False):
            if primary:
                bg, fg, act = C_ACCENT, "#17130b", C_ACCENT_DARK
            elif danger:
                bg, fg, act = C_DANGER_BG, C_BAD, C_BAD
            else:
                bg, fg, act = C_SOFT, C_TEXT, C_BORDER
            return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=act, activeforeground=fg,
                             relief="flat", bd=0, padx=9, pady=4, font=F(9, primary), cursor="hand2")

        sbtn(btns, "应用修改", self._apply_edit, primary=True).pack(side="left")
        sbtn(btns, "上一句", self._prev_cue).pack(side="left", padx=(6, 0))
        sbtn(btns, "下一句", self._next_cue).pack(side="left", padx=(4, 0))
        sbtn(btns, "新增", self._add_cue).pack(side="left", padx=(4, 0))
        sbtn(btns, "删除", self._delete_cue, danger=True).pack(side="left", padx=(4, 0))
        sbtn(btns, "复制文本", self._copy_selected_cue).pack(side="left", padx=(4, 0))

        search = tk.Frame(right, bg=C_BG)
        search.pack(fill="x", pady=(8, 4))
        tk.Label(search, text="搜索", bg=C_BG, fg=C_MUTED, font=F(9)).pack(side="left")
        self.var_search = tk.StringVar()
        self.ent_search = tk.Entry(search, textvariable=self.var_search, font=F(10), relief="solid", bd=1, highlightthickness=0)
        self.ent_search.pack(side="left", fill="x", expand=True, padx=(8, 8), ipady=5)
        self.var_search.trace_add("write", lambda *_: self._render_preview())
        self.var_cue_count = tk.StringVar(value="共 0 条")
        tk.Label(search, textvariable=self.var_cue_count, bg=C_BG, fg=C_MUTED, font=F(8)).pack(side="right")

        tbl = tk.Frame(right, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        tbl.pack(fill="both", expand=True)
        inner = tk.Frame(tbl, bg=C_CARD)
        inner.pack(fill="both", expand=True, padx=6, pady=6)
        cols = ("idx", "start", "end", "text")
        self.tree = ttk.Treeview(inner, columns=cols, show="headings", height=12, selectmode="browse")
        for c, title, w, anchor in [("idx", "#", 32, "center"), ("start", "开始", 88, "center"),
                                    ("end", "结束", 88, "center"), ("text", "字幕内容", 210, "w")]:
            self.tree.heading(c, text=title)
            self.tree.column(c, width=w, anchor=anchor, stretch=(c == "text"))
        ysb = ttk.Scrollbar(inner, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ysb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ysb.pack(side="right", fill="y")
        self.tree.tag_configure("odd", background=C_SOFT)
        self.tree.tag_configure("even", background=C_CARD)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Double-1>", lambda e: self.txt_edit_text.focus_set())
        self.tree.bind("<Button-3>", self._on_tree_context)
        self.tree.bind("<Control-c>", lambda e: (self._copy_selected_cue(), "break")[1])
        self._tree_menu = tk.Menu(self, tearoff=0, bg=C_CARD, fg=C_TEXT, activebackground=C_ACCENT,
                                  activeforeground="#ffffff", relief="flat", bd=1)
        self._tree_menu.add_command(label="定位到此句", command=lambda: self._select_idx(self._preview_selected or 0, True))
        self._tree_menu.add_command(label="复制字幕文本", command=self._copy_selected_cue)
        self._tree_menu.add_separator()
        self._tree_menu.add_command(label="在此句后新增", command=self._add_cue)
        self._tree_menu.add_command(label="删除此句", command=self._delete_cue)

        ex = tk.Frame(right, bg=C_BG)
        ex.pack(fill="x", pady=(8, 0))
        sbtn(ex, "导出 SRT", lambda: self._export_subtitle("srt"), primary=True).pack(side="left")
        sbtn(ex, "导出 ASS", lambda: self._export_subtitle("ass")).pack(side="left", padx=(6, 0))
        tk.Label(ex, text="修改仅存内存，导出写入新文件",
                 bg=C_BG, fg=C_MUTED, font=F(8)).pack(side="left", padx=(8, 0))

    # ------------------------------------------------------------ 视频/时间轴
    @staticmethod
    def _fmt_ui_time(t: float) -> str:
        t = max(0.0, float(t))
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return f"{h}:{m:02d}:{s:05.2f}" if h else f"{m:02d}:{s:05.2f}"

    def _cue_span(self, idx: int):
        st, en, _tx = self.preview_cues[idx]
        return _cue_times(st, en, fallback=0.0)

    def _fallback_duration(self) -> float:
        mx = 0.0
        for i in range(len(self.preview_cues)):
            try:
                mx = max(mx, self._cue_span(i)[1])
            except Exception:
                pass
        return mx

    def _pick_preview_video(self):
        p = filedialog.askopenfilename(title="选择要预览的视频",
                                       filetypes=[("视频文件", "*.mp4 *.mkv *.m4v *.avi *.mov *.webm *.flv *.wmv *.ts *.m2ts"), ("所有文件", "*.*")])
        if not p:
            return
        vp = Path(p)
        self._load_video(vp)
        # 同目录 / 字幕输出 里找同名字幕
        cands = []
        for d in (vp.parent, vp.parent / "字幕输出"):
            for ext in (".srt", ".ass"):
                q = d / (vp.stem + ext)
                if q.exists():
                    cands.append(q)
        if cands:
            cands.sort(key=lambda q: q.stat().st_mtime, reverse=True)
            self.last_subtitle = cands[0]
            self.last_output_dir = cands[0].parent
            self._preview_loaded_path = None
            self._load_preview(auto=True)
            self.var_status.set(f"已加载视频与字幕：{cands[0].name}")
        else:
            self.last_subtitle = None
            self.last_output_dir = vp.parent
            self.preview_cues = []
            self._preview_loaded_path = None
            self._preview_selected = None
            self._render_preview()
            self._clear_editor()
            self._fallback_duration()
            self._draw_timeline()
            self.var_preview.set(f"已加载视频：{vp.name}（未找到同名字幕，可点「打开字幕文件…」）")
            self.var_status.set("已加载视频预览；未找到同名字幕")

    def _sync_preview_video(self):
        if not hasattr(self, "video_canvas"):
            return
        raw = ""
        try:
            raw = self.var_target.get().strip().strip('"')
        except Exception:
            raw = ""
        cand = None
        if raw:
            p = Path(raw)
            if p.is_file() and p.suffix.lower() in VIDEO_EXT:
                cand = p
            elif p.is_dir() and not (self.preview_video and self.preview_video.exists() and self.preview_video.parent == p):
                vids = sorted((x for x in p.glob("*") if x.is_file() and x.suffix.lower() in VIDEO_EXT),
                              key=lambda x: x.stat().st_mtime, reverse=True)
                if vids:
                    cand = vids[0]
        if cand and cand.exists() and cand != self.preview_video:
            self._load_video(cand)

    def _close_video_resources(self):
        try:
            if self._audio is not None:
                self._audio.stop()
        except Exception:
            pass
        try:
            if self._cv_cap is not None:
                self._cv_cap.release()
                self._cv_cap = None
        except Exception:
            pass

    def _load_video(self, path: Path):
        try:
            self._pause()
        except Exception:
            pass
        self._close_video_resources()
        if not path or not path.exists():
            return
        self.preview_video = path
        self._frame_gen += 1
        self._frame_busy = False
        self._frame_pending = None
        self._last_frame_req = -10.0
        self._last_cv_draw = 0.0
        self._audio_wav = None
        self._wave_peaks = []
        self._preview_duration = video_duration(path)
        self._preview_time = 0.0
        self._video_zoom = 1.0
        self._video_pan_x = 0.0
        self._video_pan_y = 0.0
        try:
            self.var_video_zoom.set("100%")
        except Exception:
            pass
        self.current_file = path
        self._update_dirty_marker()

        # 尝试用 OpenCV 在窗口内直接播放（更流畅），失败则退回 ffmpeg 取帧
        self._cv2 = None
        self._cv_cap = None
        self._pil = None
        try:
            import cv2
            from PIL import Image, ImageTk
            cap = cv2.VideoCapture(str(path))
            if cap.isOpened():
                fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
                if fps < 1.0 or fps > 120.0:
                    fps = 25.0
                self._cv_cap = cap
                self._cv2 = cv2
                self._cv_fps = fps
                self._cv_next_t = 0.0
                self._pil = (Image, ImageTk)
                if self._preview_duration <= 0:
                    nf = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                    if nf > 0:
                        self._preview_duration = nf / fps
            else:
                try:
                    cap.release()
                except Exception:
                    pass
        except Exception:
            self._cv_cap = None
            self._cv2 = None
            self._pil = None

        try:
            self.var_video_name.set(("▶ " if self._cv_cap is not None else "") + (path.name if len(path.name) <= 30 else path.name[:28] + "…"))
        except Exception:
            pass

        if self._cv_cap is not None and self._pil is not None:
            try:
                self._video_photo = None
                self._set_video_message("正在加载视频画面…")
            except Exception:
                pass
            self._show_frame(0.0, force=True)
        elif find_ffmpeg():
            try:
                self._set_video_message("正在加载视频预览画面…")
                self._video_photo = None
            except Exception:
                pass
            self._request_frame(0.0)
        else:
            try:
                self._set_video_message("未找到 ffmpeg / OpenCV，暂时不能显示视频画面\n可在「模型管理 → 一键安装」安装运行时；时间轴与字幕校对/导出仍可用")
                self._video_photo = None
            except Exception:
                pass

        if self._preview_duration <= 0:
            self._preview_duration = self._fallback_duration()
        self._update_time_label()
        self._update_overlay()
        self._draw_timeline()
        # 后台抽取音频（用于同步播放 + 波形显示）
        gen = self._frame_gen
        threading.Thread(target=self._audio_worker, args=(gen, path), daemon=True).start()

    def _audio_worker(self, gen: int, video: Path):
        wav = extract_audio_wav(video, self._audio_tmp)
        peaks = waveform_peaks(wav) if wav else []
        self.q.put(("audio_ready", (gen, str(wav) if wav else "", peaks)))

    def _on_audio_ready(self, gen: int, wav: str, peaks: list):
        if gen != self._frame_gen:
            return
        self._wave_peaks = peaks or []
        if wav:
            self._audio_wav = Path(wav)
            if self._audio is not None:
                ok = self._audio.open(self._audio_wav)
                if ok and self._preview_playing and not self._muted:
                    self._audio.play_from(self._preview_time)
            if not self._muted:
                self.var_status.set("音频就绪：可播放 / 静音 / 拖动时间轴预览")
        else:
            self._audio_wav = None
        self._draw_timeline()

    def _start_audio(self, t: float):
        if self._muted or not self._audio_wav or self._audio is None:
            return
        try:
            if not self._audio.opened or self._audio.path != self._audio_wav:
                if not self._audio.open(self._audio_wav):
                    return
            self._audio.play_from(t)
        except Exception:
            pass

    def _toggle_mute(self):
        self._muted = not self._muted
        try:
            self.btn_mute.configure(text="静音" if self._muted else "有声")
        except Exception:
            pass
        if self._muted:
            try:
                if self._audio is not None:
                    self._audio.stop()
            except Exception:
                pass
            self.var_status.set("已静音（视频画面与时间轴继续播放）")
        else:
            if self._preview_playing:
                self._start_audio(self._preview_time)
            self.var_status.set("已取消静音")

    def _replay(self):
        if not self.preview_video:
            self.var_status.set("请先加载视频")
            return
        was_playing = self._preview_playing
        self._pause()
        self._seek_to(0.0)
        if not was_playing:
            self._toggle_play()

    def _fallback_duration(self):
        if self._preview_duration <= 0:
            mx = 0.0
            for i in range(len(self.preview_cues)):
                try:
                    mx = max(mx, self._cue_span(i)[1])
                except Exception:
                    pass
            self._preview_duration = mx
        return self._preview_duration

    # ffmpeg 单帧取帧（无 OpenCV 时的兜底）
    def _request_frame(self, t: float, force: bool = False):
        if not self.preview_video or not find_ffmpeg():
            return
        if self._frame_busy:
            self._frame_pending = t
            return
        self._frame_busy = True
        self._last_frame_req = time.time()
        gen = self._frame_gen
        value = self.preview_video
        threading.Thread(target=self._frame_worker, args=(gen, t, value), daemon=True).start()

    def _frame_worker(self, gen: int, t: float, video: Path):
        path = extract_video_frame(video, t, self._subtitle_tmp, gen)
        self.q.put(("frame", (gen, t, path)))

    def _show_frame(self, t: float, force: bool = False):
        if self._cv_cap is not None and self._cv2 is not None and self._pil is not None:
            self._show_cv_frame(t, force=force)
            return
        if self.preview_video and find_ffmpeg():
            now = time.time()
            if force or now - self._last_frame_req >= 0.30:
                self._request_frame(t, force=force)

    def _video_view_size(self):
        w = self.video_canvas.winfo_width() if hasattr(self, "video_canvas") else 440
        h = self.video_canvas.winfo_height() if hasattr(self, "video_canvas") else 280
        return (w if w > 20 else 440, h if h > 20 else 280)

    def _video_target_size(self, w: int, h: int):
        cw, ch = self._video_view_size()
        fit = min(cw / float(max(1, w)), ch / float(max(1, h)))
        scale = max(0.02, fit * self._video_zoom)
        return max(2, int(round(w * scale))), max(2, int(round(h * scale)))

    def _set_video_message(self, text: str):
        try:
            self._video_photo = None
            self.video_canvas.itemconfigure(self._video_photo_item, image="", state="hidden")
            self.video_canvas.itemconfigure(self._video_item, text=text, state="normal")
            cw, ch = self._video_view_size()
            self.video_canvas.coords(self._video_item, cw / 2.0, ch / 2.0)
        except Exception:
            pass

    def _place_video_photo(self, photo, tw: int, th: int):
        self._video_photo = photo
        self._video_item_size = (tw, th)
        try:
            self.video_canvas.itemconfigure(self._video_item, state="hidden")
            self.video_canvas.itemconfigure(self._video_photo_item, image=photo, state="normal")
            cw, ch = self._video_view_size()
            if self._video_zoom <= 1.001:
                self._video_pan_x = 0.0
                self._video_pan_y = 0.0
            mx = max(0.0, (tw - cw) / 2.0 + 24.0)
            my = max(0.0, (th - ch) / 2.0 + 24.0)
            self._video_pan_x = max(-mx, min(mx, self._video_pan_x))
            self._video_pan_y = max(-my, min(my, self._video_pan_y))
            self.video_canvas.coords(self._video_photo_item, cw / 2.0 + self._video_pan_x, ch / 2.0 + self._video_pan_y)
            self.var_video_zoom.set(f"{int(round(self._video_zoom * 100))}%")
        except Exception:
            pass

    def _display_video_file(self, path: str):
        try:
            from PIL import Image, ImageTk
        except Exception:
            return
        im = Image.open(path).convert("RGB")
        tw, th = self._video_target_size(*im.size)
        im = im.resize((tw, th), Image.LANCZOS)
        self._place_video_photo(ImageTk.PhotoImage(im), tw, th)

    def _refresh_video_view(self, force: bool = True):
        if not getattr(self, "preview_video", None):
            return
        try:
            self._show_frame(self._preview_time, force=True)
            if self._cv_cap is None:
                self._request_frame(self._preview_time, force=True)
        except Exception:
            pass

    def _zoom_video(self, delta: int, around=None):
        old = self._video_zoom
        nz = old * (1.15 if delta > 0 else 1.0 / 1.15)
        nz = max(0.25, min(6.0, nz))
        if abs(nz - old) < 1e-4:
            return
        if around and old > 0:
            cw, ch = self._video_view_size()
            k = nz / old
            self._video_pan_x = (self._video_pan_x - (around[0] - cw / 2.0)) * k + (around[0] - cw / 2.0)
            self._video_pan_y = (self._video_pan_y - (around[1] - ch / 2.0)) * k + (around[1] - ch / 2.0)
        self._video_zoom = nz
        try:
            self.var_video_zoom.set(f"{int(round(nz * 100))}%")
        except Exception:
            pass
        self._refresh_video_view()

    def _reset_video_view(self):
        self._video_zoom = 1.0
        self._video_pan_x = 0.0
        self._video_pan_y = 0.0
        try:
            self.var_video_zoom.set("100%")
        except Exception:
            pass
        self._refresh_video_view()

    def _on_video_wheel(self, event):
        self._zoom_video(1 if event.delta > 0 else -1, around=(event.x, event.y))
        return "break"

    def _on_video_press(self, event):
        self._video_drag = (event.x, event.y, self._video_pan_x, self._video_pan_y)
        self._video_moved = False

    def _on_video_drag(self, event):
        if not self._video_drag or self._video_zoom <= 1.001:
            return
        x0, y0, px, py = self._video_drag
        dx, dy = event.x - x0, event.y - y0
        if abs(dx) + abs(dy) > 3:
            self._video_moved = True
        self._video_pan_x = px + dx
        self._video_pan_y = py + dy
        if self._video_photo is not None and self._video_item_size[0] > 0:
            self._place_video_photo(self._video_photo, *self._video_item_size)

    def _on_video_release(self, event):
        if not self._video_moved:
            self._toggle_play()
        self._video_drag = None

    def _show_cv_frame(self, t: float, force: bool = False):
        cap = self._cv_cap
        cv2 = self._cv2
        if cap is None or cv2 is None:
            return
        now = time.perf_counter()
        if not force and now - self._last_cv_draw < 0.040:
            return
        fps = max(1.0, float(self._cv_fps or 25.0))
        try:
            if force or t < self._cv_next_t - 0.35 or t > self._cv_next_t + 2.5:
                cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(t)) * 1000.0)
                ok, fr = cap.read()
                self._cv_next_t = float(t) + 1.0 / fps
                if not ok or fr is None:
                    return
                frame = fr
            else:
                if self._cv_next_t > t + 0.006:
                    return
                n = int(round((t - self._cv_next_t) * fps)) + 1
                n = max(1, min(15, n))
                frame = None
                for _ in range(n):
                    ok, fr = cap.read()
                    if not ok or fr is None:
                        break
                    frame = fr
                    self._cv_next_t += 1.0 / fps
                if frame is None:
                    return
            h, w = frame.shape[:2]
            if w <= 0 or h <= 0:
                return
            tw, th = self._video_target_size(w, h)
            interp = cv2.INTER_AREA if tw <= w else cv2.INTER_CUBIC
            frame = cv2.resize(frame, (max(2, tw), max(2, th)), interpolation=interp)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            Image, ImageTk = self._pil
            photo = ImageTk.PhotoImage(Image.fromarray(rgb))
            self._place_video_photo(photo, tw, th)
            self._last_cv_draw = now
        except Exception:
            pass

    def _update_time_label(self):
        if not hasattr(self, "var_video_time"):
            return
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        self.var_video_time.set(f"{self._fmt_ui_time(self._preview_time)} / {self._fmt_ui_time(dur)}")
        try:
            self.play_pb["value"] = (max(0.0, min(1.0, self._preview_time / dur)) * 1000.0) if dur > 0 else 0
        except Exception:
            pass

    def _update_overlay(self):
        if not hasattr(self, "var_sub_overlay"):
            return
        t = self._preview_time
        txt = ""
        for st, en, tx in self.preview_cues:
            a, b = _cue_times(st, en, fallback=0.0)
            if a <= t <= b:
                txt = str(tx)
                break
        self.var_sub_overlay.set(txt if txt else " ")

    def _draw_timeline(self):
        if not hasattr(self, "tl_canvas"):
            return
        c = self.tl_canvas
        try:
            if not c.winfo_exists():
                return
        except Exception:
            return
        c.delete("all")
        w = max(160, c.winfo_width())
        h = max(60, c.winfo_height())
        pad = 10
        self._tl_pad = pad
        span = w - 2 * pad
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        self._preview_duration = dur
        band_top = h - 24
        wave_mid = (6 + band_top) / 2.0
        amp = max(6.0, (band_top - 6) / 2.0 - 3)

        # 波形（像 Aegisub 一样显示音频振幅）
        peaks = self._wave_peaks
        if peaks:
            n = len(peaks)
            cols = max(40, int(span))
            wave_color = "#60a5fa"
            for col in range(cols):
                i0 = int(col * n / cols)
                i1 = max(i0 + 1, int((col + 1) * n / cols))
                try:
                    pk = max(peaks[i0:i1])
                except Exception:
                    pk = 0
                x = pad + col
                y = max(1.0, pk * amp)
                c.create_line(x, wave_mid - y, x, wave_mid + y, fill=wave_color, width=1)
        else:
            c.create_line(pad, wave_mid, w - pad, wave_mid, fill="#334155", width=1)
            if self.preview_video:
                tip = "正在提取音频波形… 稍后即可听到声音" if not self._audio_wav else "暂无波形（音频可能为空）"
                c.create_text(w / 2.0, wave_mid, text=tip, fill="#94a3b8", font=(UI_FONT, 7))

        # 字幕块（底部一条带上一条条显示，识别/校对时逐步增加）
        band_y1 = h - 21
        band_y2 = h - 6
        c.create_rectangle(pad, band_y1, w - pad, band_y2, fill="#1e293b", outline="")
        if dur > 0:
            for idx, (st, en, _tx) in enumerate(self.preview_cues):
                a, b = _cue_times(st, en, fallback=0.0)
                a = max(0.0, min(dur, a))
                b = max(a, min(dur, b))
                x1 = pad + a / dur * span
                x2 = pad + b / dur * span
                if x2 - x1 < 2.5:
                    x2 = x1 + 2.5
                selected = (idx == self._preview_selected)
                c.create_rectangle(x1, band_y1 + 2, x2, band_y2 - 2,
                                   fill="#f472b6" if selected else "#a78bfa", outline="")
            c.create_text(pad + 2, 2, anchor="nw", text=self._fmt_ui_time(0), fill="#94a3b8", font=(MONO_FONT, 7))
            c.create_text(w - pad - 2, 2, anchor="ne", text=self._fmt_ui_time(dur), fill="#94a3b8", font=(MONO_FONT, 7))
        self._tl_playhead = c.create_line(-10, 4, -10, h - 4, fill="#ef4444", width=2, tags=("playhead",))
        self._update_playhead()

    def _update_playhead(self):
        if not hasattr(self, "tl_canvas"):
            return
        c = self.tl_canvas
        try:
            if not c.winfo_exists():
                return
            dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
            w = max(160, c.winfo_width())
            h = max(60, c.winfo_height())
            if self._tl_playhead is None or dur <= 0:
                if self._tl_playhead is not None:
                    c.coords(self._tl_playhead, -10, 4, -10, h - 4)
                return
            t = max(0.0, min(dur, self._preview_time))
            x = self._tl_pad + t / dur * (w - 2 * self._tl_pad)
            c.coords(self._tl_playhead, x, 4, x, h - 4)
            c.tag_raise("playhead")
        except Exception:
            pass

    def _tl_time_from_x(self, x: int) -> float:
        c = self.tl_canvas
        w = max(160, c.winfo_width())
        pad = self._tl_pad
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        if dur <= 0:
            return 0.0
        ratio = max(0.0, min(1.0, (x - pad) / float(max(1, w - 2 * pad))))
        return ratio * dur

    def _on_timeline_click(self, event):
        if not self.preview_video and not self.preview_cues:
            return
        try:
            self._pause()
        except Exception:
            pass
        t = self._tl_time_from_x(event.x)
        self._seek_to(t)
        for idx in range(len(self.preview_cues)):
            a, b = self._cue_span(idx)
            if a <= t <= b:
                self._select_idx(idx, seek=False)
                break

    def _on_timeline_drag(self, event):
        if not self.preview_video and not self.preview_cues:
            return
        if self._preview_playing:
            try:
                self._pause()
            except Exception:
                pass
        t = self._tl_time_from_x(event.x)
        self._seek_to(t)

    def _seek_to(self, t: float, select_at: bool = False):
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        if dur > 0:
            t = max(0.0, min(dur, float(t)))
        else:
            t = max(0.0, float(t))
        self._preview_time = t
        self._update_time_label()
        self._update_overlay()
        self._update_playhead()
        if self._preview_playing:
            self._play_wall = time.perf_counter() - t
            self._start_audio(t)
        else:
            try:
                if self._audio is not None:
                    self._audio.stop()
            except Exception:
                pass
        self._show_frame(t, force=True)
        if select_at and not self._preview_playing:
            for idx in range(len(self.preview_cues)):
                a, b = self._cue_span(idx)
                if a <= t <= b:
                    self._select_idx(idx, seek=False)
                    break

    def _toggle_play(self):
        if not self.preview_video:
            self.var_status.set("请先选择/加载视频（视频区域右上角「选择视频…」）")
            return
        if self._preview_playing:
            self._pause()
            return
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        if dur > 0 and self._preview_time >= dur - 0.05:
            self._preview_time = 0.0
            self._update_time_label()
            self._update_overlay()
            self._update_playhead()
        self._preview_playing = True
        try:
            self.btn_play.configure(text="⏸ 暂停")
        except Exception:
            pass
        self._play_wall = time.perf_counter() - self._preview_time
        self._show_frame(self._preview_time, force=True)
        self._start_audio(self._preview_time)
        self._play_tick()

    def _pause(self):
        self._preview_playing = False
        if self._play_after is not None:
            try:
                self.after_cancel(self._play_after)
            except Exception:
                pass
            self._play_after = None
        try:
            if self._audio is not None:
                self._audio.stop()
        except Exception:
            pass
        try:
            if hasattr(self, "btn_play") and self.btn_play.winfo_exists():
                self.btn_play.configure(text="▶ 播放")
        except Exception:
            pass

    def _play_tick(self):
        if not self._preview_playing:
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        t = time.perf_counter() - self._play_wall
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        if dur > 0 and t >= dur:
            self._preview_time = dur
            self._update_time_label()
            self._update_overlay()
            self._update_playhead()
            self._show_frame(dur, force=True)
            self._pause()
            return
        self._preview_time = max(0.0, t)
        self._update_time_label()
        self._update_overlay()
        self._update_playhead()
        self._show_frame(self._preview_time)
        self._play_after = self.after(40, self._play_tick)

    # ------------------------------------------------------------ 字幕校对/导出
    def _clear_editor(self):
        if not hasattr(self, "var_edit_start"):
            return
        self.var_edit_start.set("")
        self.var_edit_end.set("")
        self.var_edit_idx.set("未选中")
        self.txt_edit_text.delete("1.0", "end")

    def _pick_subtitle(self):
        p = filedialog.askopenfilename(title="选择字幕文件", filetypes=[("字幕文件", "*.srt *.ass"), ("所有文件", "*.*")])
        if not p:
            return
        self.last_subtitle = Path(p)
        self.last_output_dir = self.last_subtitle.parent
        self._preview_loaded_path = None
        self._load_preview(auto=True)
        # 若还没视频，自动找同名字幕对应的视频
        if not self.preview_video or not self.preview_video.exists():
            for ext in (".mp4", ".mkv", ".m4v", ".mov", ".avi", ".webm", ".ts"):
                vp = self.last_subtitle.with_suffix(ext)
                if vp.exists():
                    self._load_video(vp)
                    break
        self._fill_video_from_cues_if_needed()

    def _fill_video_from_cues_if_needed(self):
        if self._preview_duration <= 0:
            self._preview_duration = self._fallback_duration()
            self._draw_timeline()
            self._update_time_label()
            self._update_overlay()

    def _render_preview(self):
        if not hasattr(self, "tree"):
            return
        self._quiet_select = True
        try:
            for iid in self.tree.get_children():
                self.tree.delete(iid)
            self._tree_map = {}
            q = self.var_search.get().strip().lower()
            shown = 0
            for i, (st, en, tx) in enumerate(self.preview_cues):
                if q and q not in str(tx).lower() and q not in str(st).lower() and q not in str(en).lower():
                    continue
                iid = f"cue{i}"
                self.tree.insert("", "end", iid=iid, values=(i + 1, st, en, str(tx).replace("\n", " / ")),
                                 tags=("odd" if i % 2 else "even",))
                self._tree_map[iid] = i
                shown += 1
                if shown >= 5000:
                    break
            if self._preview_selected is not None:
                iid = f"cue{self._preview_selected}"
                if iid in self._tree_map:
                    self.tree.selection_set(iid)
                    self.tree.focus(iid)
            self.var_cue_count.set(f"共 {len(self.preview_cues)} 条" + (f" / 显示 {shown} 条" if q else ""))
        finally:
            self._quiet_select = False

    def _load_preview(self, auto: bool = True):
        if not self.last_subtitle or not self.last_subtitle.exists():
            self._locate_latest_output()
        sub = self.last_subtitle
        if not sub or not sub.exists():
            if not auto:
                self.var_preview.set("未找到字幕文件；请先生成字幕后刷新，或手动选择字幕文件。")
                if not self.preview_cues:
                    self._render_preview()
                    self._draw_timeline()
            return
        if not auto and self._preview_loaded_path == sub and self.preview_cues:
            return
        raw = parse_subtitle_file(sub)
        self.preview_cues = [[a, b, c] for a, b, c in raw]
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._dirty = False
        self._preview_loaded_path = sub
        self._preview_selected = None
        self._update_dirty_marker()
        self._preview_time = 0.0
        if not self.preview_video or self._preview_duration <= 0:
            self._preview_duration = self._fallback_duration()
        self._clear_editor()
        self._render_preview()
        self._draw_timeline()
        self._update_time_label()
        self._update_overlay()
        self.var_preview.set(f"文件：{sub}    共 {len(self.preview_cues)} 条（选中句子可校对，底部导出新文件）")

    def _load_cue_into_editor(self, idx: int):
        if idx < 0 or idx >= len(self.preview_cues) or not hasattr(self, "var_edit_start"):
            return
        st, en, tx = self.preview_cues[idx]
        self.var_edit_start.set(st)
        self.var_edit_end.set(en)
        self.var_edit_idx.set(f"第 {idx + 1} / {len(self.preview_cues)} 条")
        self.txt_edit_text.delete("1.0", "end")
        self.txt_edit_text.insert("1.0", str(tx))

    def _on_tree_select(self, _event=None):
        if self._quiet_select:
            return
        sel = self.tree.selection()
        if not sel:
            return
        idx = self._tree_map.get(sel[0])
        if idx is None:
            return
        self._preview_selected = idx
        self._load_cue_into_editor(idx)
        self._draw_timeline()
        a, _b = self._cue_span(idx)
        self._seek_to(a)

    def _select_idx(self, idx: int, seek: bool = True):
        if idx < 0 or idx >= len(self.preview_cues):
            return
        if f"cue{idx}" not in self._tree_map and self.var_search.get().strip():
            self.var_search.set("")
        iid = f"cue{idx}"
        if iid not in self._tree_map:
            return
        self._quiet_select = True
        try:
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            self.tree.see(iid)
        finally:
            self._quiet_select = False
        self._preview_selected = idx
        self._load_cue_into_editor(idx)
        self._draw_timeline()
        if seek:
            a, _b = self._cue_span(idx)
            self._seek_to(a)

    def _on_tree_context(self, event):
        row = self.tree.identify_row(event.y)
        if not row:
            return
        idx = self._tree_map.get(row)
        if idx is None:
            return
        self._quiet_select = True
        try:
            self.tree.selection_set(row)
            self.tree.focus(row)
        finally:
            self._quiet_select = False
        self._preview_selected = idx
        self._load_cue_into_editor(idx)
        self._draw_timeline()
        try:
            self._tree_menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                self._tree_menu.grab_release()
            except Exception:
                pass

    def _push_undo(self):
        self._undo_stack.append([list(c) for c in self.preview_cues])
        if len(self._undo_stack) > 60:
            del self._undo_stack[:-60]
        self._redo_stack.clear()
        self._dirty = True
        self._update_dirty_marker()

    def _restore_snapshot(self, snap):
        self.preview_cues = [list(c) for c in snap]
        if self._preview_selected is not None and self._preview_selected >= len(self.preview_cues):
            self._preview_selected = max(0, len(self.preview_cues) - 1) if self.preview_cues else None
        self._render_preview()
        if self._preview_selected is not None:
            self._select_idx(self._preview_selected, seek=False)
        else:
            self._clear_editor()
        self._draw_timeline()
        self._update_overlay()

    def _undo(self):
        if not self._undo_stack:
            if hasattr(self, "var_status"):
                self.var_status.set("没有可撤销的操作")
            return
        self._redo_stack.append([list(c) for c in self.preview_cues])
        snap = self._undo_stack.pop()
        self._restore_snapshot(snap)
        self._dirty = True
        self._update_dirty_marker()
        if hasattr(self, "var_status"):
            self.var_status.set(f"已撤销（可重做 {len(self._redo_stack)} 步）")

    def _redo(self):
        if not self._redo_stack:
            if hasattr(self, "var_status"):
                self.var_status.set("没有可重做的操作")
            return
        self._undo_stack.append([list(c) for c in self.preview_cues])
        snap = self._redo_stack.pop()
        self._restore_snapshot(snap)
        self._dirty = True
        self._update_dirty_marker()
        if hasattr(self, "var_status"):
            self.var_status.set(f"已重做（可撤销 {len(self._undo_stack)} 步）")

    def _update_dirty_marker(self):
        base = "KoeSub Studio — AI翻译 · 本地字幕与硬字幕工作台"
        try:
            self.title(("* " if self._dirty else "") + base)
        except Exception:
            pass
        if hasattr(self, "status_file"):
            name = ""
            if self._preview_loaded_path and self._preview_loaded_path.name:
                name = self._preview_loaded_path.name
            elif self.preview_video and self.preview_video.name:
                name = self.preview_video.name
            self.status_file.configure(text=((name + "  ·  ") if name else "") + ("校对稿未导出" if self._dirty else ""))

    def _apply_edit(self):
        idx = self._preview_selected
        if idx is None or idx < 0 or idx >= len(self.preview_cues):
            messagebox.showinfo("KoeSub", "请先在右侧列表选中要校对的一句。")
            return
        a = parse_clock(self.var_edit_start.get())
        b = parse_clock(self.var_edit_end.get())
        if a is None or b is None:
            messagebox.showwarning("KoeSub", "时间格式不正确。示例：00:00:01.234 或 1.5（秒）")
            return
        if b <= a:
            messagebox.showwarning("KoeSub", "结束时间必须大于开始时间。")
            return
        text = self.txt_edit_text.get("1.0", "end-1c").strip()
        if not text:
            if not messagebox.askyesno("KoeSub", "字幕文本为空，仍然保存这一句吗？"):
                return
        new_cue = [sec_to_srt(a), sec_to_srt(b), text]
        if self.preview_cues[idx] != new_cue:
            self._push_undo()
            self.preview_cues[idx] = new_cue
        self._load_cue_into_editor(idx)
        self._render_preview()
        self._draw_timeline()
        self._update_overlay()
        self.var_status.set(f"已应用第 {idx + 1} 条修改（导出后写入新文件）")

    def _prev_cue(self):
        if not self.preview_cues:
            return
        idx = 0 if self._preview_selected is None else max(0, self._preview_selected - 1)
        self._select_idx(idx)

    def _next_cue(self):
        if not self.preview_cues:
            return
        idx = 0 if self._preview_selected is None else min(len(self.preview_cues) - 1, self._preview_selected + 1)
        self._select_idx(idx)

    def _add_cue(self):
        if self._preview_selected is not None:
            pos = self._preview_selected + 1
            a, _b = self._cue_span(self._preview_selected)
            new_start = _b
        else:
            pos = len(self.preview_cues)
            new_start = self._preview_time if self.preview_video else self._fallback_duration()
        self._push_undo()
        self.preview_cues.insert(pos, [sec_to_srt(new_start), sec_to_srt(new_start + 2.0), "新字幕"])
        self._preview_selected = pos
        self._render_preview()
        self._select_idx(pos, seek=True)
        self.txt_edit_text.focus_set()
        self.var_status.set("已新增一条字幕，修改后点「应用修改」")

    def _delete_cue(self):
        idx = self._preview_selected
        if idx is None or idx < 0 or idx >= len(self.preview_cues):
            return
        if not messagebox.askyesno("KoeSub", f"确定删除第 {idx + 1} 条字幕吗？（仅影响当前校对稿，导出前不改原文件）"):
            return
        self._push_undo()
        self.preview_cues.pop(idx)
        self._preview_selected = None
        self._render_preview()
        self._clear_editor()
        self._draw_timeline()
        self._update_overlay()
        self.var_status.set("已删除一条字幕（导出后写入新文件）")

    def _copy_selected_cue(self, _event=None):
        idx = self._preview_selected
        if idx is not None and 0 <= idx < len(self.preview_cues):
            try:
                self.clipboard_clear()
                self.clipboard_append(str(self.preview_cues[idx][2]))
                self.var_status.set(f"已复制第 {idx + 1} 条字幕文本")
            except Exception:
                pass
            return
        sel = self.tree.selection()
        if not sel:
            return
        vals = self.tree.item(sel[0], "values")
        if len(vals) >= 4:
            try:
                self.clipboard_clear()
                self.clipboard_append(vals[3])
                self.var_status.set("已复制字幕文本")
            except Exception:
                pass

    def _export_subtitle(self, fmt: str):
        if not self.preview_cues:
            messagebox.showwarning("KoeSub", "没有可导出的字幕，请先生成或打开字幕文件。")
            return
        fmt = fmt.lower()
        if fmt == "srt":
            data = cues_to_srt(self.preview_cues)
            ftypes = [("SRT 字幕", "*.srt")]
        elif fmt == "ass":
            data = cues_to_ass(self.preview_cues)
            ftypes = [("ASS 字幕", "*.ass")]
        else:
            return
        stem = ""
        if self.last_subtitle and self.last_subtitle.name:
            stem = self.last_subtitle.stem
        elif self.preview_video:
            stem = self.preview_video.stem
        default_name = (stem or "KoeSub_字幕") + f"_edited.{fmt}"
        init_dir = None
        if self.last_output_dir and self.last_output_dir.exists():
            init_dir = str(self.last_output_dir)
        elif self.preview_video and self.preview_video.parent.exists():
            init_dir = str(self.preview_video.parent)
        try:
            path = filedialog.asksaveasfilename(title=f"导出 {fmt.upper()} 字幕", defaultextension=f".{fmt}",
                                                initialdir=init_dir, initialfile=default_name, filetypes=ftypes + [("所有文件", "*.*")])
        except Exception:
            path = ""
        if not path:
            return
        if not path.lower().endswith("." + fmt):
            path += "." + fmt
        try:
            Path(path).write_text(data, encoding="utf-8-sig")
        except Exception as e:
            messagebox.showerror("KoeSub", f"导出失败：{e}")
            return
        self.last_output_dir = Path(path).parent
        self._dirty = False
        self._update_dirty_marker()
        self.var_status.set(f"已导出 {fmt.upper()}：{Path(path).name}")
        messagebox.showinfo("KoeSub", f"导出成功（{fmt.upper()}）\n{path}")

    def _locate_latest_output(self):
        t = self.last_target
        if not t:
            return
        folder = t if t.is_dir() else t.parent
        stem = None if t.is_dir() else t.stem
        cands: list[Path] = []
        search_dirs = [folder]
        if (folder / "字幕输出").is_dir():
            search_dirs.append(folder / "字幕输出")
        for d in search_dirs:
            for ext in ("*.srt", "*.ass"):
                cands.extend(d.glob(ext))
                cands.extend(d.glob("*/*." + ext[2:]))
                cands.extend(d.glob("*/*/*." + ext[2:]))
        if stem:
            same = [p for p in cands if p.stem == stem or p.stem.startswith(stem + ".")]
            if same:
                cands = same
        cands = [p for p in set(cands) if p.is_file()]
        if cands:
            cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
            self.last_subtitle = cands[0]
            self.last_output_dir = cands[0].parent
        else:
            self.last_subtitle = None
            self.last_output_dir = folder

    # -------------------------------------------------------------- 模型页
    def _build_models_page(self):
        page = self._make_page("models")
        tabbar = tk.Frame(page, bg=C_BG)
        tabbar.pack(fill="x", pady=(0, 10))
        self._model_tabs = {}
        for _key, _label in (("path", "模型路径与状态"), ("install", "一键安装模型与运行时")):
            _b = tk.Button(tabbar, text=_label, relief="flat", bd=0, highlightthickness=0, padx=18, pady=8,
                           font=F(10, True), cursor="hand2", command=lambda k=_key: self._show_models_tab(k))
            _b.pack(side="left", padx=(0, 6))
            self._model_tabs[_key] = _b
        models_body = tk.Frame(page, bg=C_BG)
        models_body.pack(fill="both", expand=True)
        tab_path = tk.Frame(models_body, bg=C_BG)
        tab_install = tk.Frame(models_body, bg=C_BG)
        self._model_tab_frames = {"path": tab_path, "install": tab_install}
        self._model_tab_key = "path"
        self._show_models_tab("path")

        c1 = self._card(tab_path, "模型路径", "所有入口共用 config.json；复制整个 KoeSub 文件夹到别处也能用（推荐自动）")
        self.var_path_mode = tk.StringVar(value="auto")
        rrow = tk.Frame(c1, bg=C_CARD)
        rrow.pack(fill="x", pady=(0, 8))
        tk.Radiobutton(rrow, text="自动：使用项目内 init/models 与 init/flowocr_runtime", variable=self.var_path_mode, value="auto",
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), command=self._toggle_manual).pack(side="left")
        tk.Radiobutton(rrow, text="手动：使用已有模型目录", variable=self.var_path_mode, value="manual",
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), command=self._toggle_manual).pack(side="left", padx=(22, 0))

        self.ent_models_dir = self._path_row(c1, "models 目录", "models_dir")
        self.ent_flow_dir = self._path_row(c1, "FlowOCR 运行时目录", "flowocr_runtime")
        btns = tk.Frame(c1, bg=C_CARD)
        btns.pack(fill="x", pady=(6, 0))
        self._button(btns, "保存路径", self._save_paths, kind="primary").pack(side="left")
        self._button(btns, "重新检测", self._refresh_model_status).pack(side="left", padx=(8, 0))
        self._button(btns, "打开模型说明", lambda: self._open_path(BASE / "docs" / "MODELS.md")).pack(side="left", padx=(8, 0))
        self._button(btns, "终端运行完整检查", self._run_check_models).pack(side="left", padx=(8, 0))
        self.var_path_hint = tk.StringVar(value="")
        tk.Label(c1, textvariable=self.var_path_hint, bg=C_CARD, fg=C_MUTED, font=F(8), wraplength=820, justify="left").pack(anchor="w", pady=(6, 0))

        c2 = self._card(tab_path, "模型状态", "绿色=就绪，红色=缺失；当前有效路径随设置实时更新")
        stbody = tk.Frame(c2, bg=C_CARD)
        stbody.pack(fill="x")
        cols = ("state", "tag", "name", "path")
        self.status_tree = ttk.Treeview(stbody, columns=cols, show="headings", height=7)
        for c, title, w, anchor in [("state", "状态", 78, "center"), ("tag", "分类", 170, "w"), ("name", "项目", 230, "w"), ("path", "路径", 560, "w")]:
            self.status_tree.heading(c, text=title)
            self.status_tree.column(c, width=w, anchor=anchor, stretch=(c == "path"))
        self.status_tree.tag_configure("ok", foreground=C_OK)
        self.status_tree.tag_configure("missing", foreground=C_BAD)
        self.status_tree.pack(fill="x")
        tk.Label(c2, text="C2 与 MOSS 均可直接一键下载（无需登录或申请）；缺失模型请在「一键安装模型与运行时」勾选下载。",
                 bg=C_CARD, fg=C_MUTED, font=F(8), anchor="w", justify="left").pack(fill="x", pady=(6, 0))

        c3 = self._card(tab_install, "一键安装（只下载权重与运行时，支持断点续传）", "按需勾选，建议零冗余：必装先装，语音二选一，OCR 按需")
        optbox = tk.Frame(c3, bg=C_CARD)
        optbox.pack(fill="x")
        self.var_dl_runtime = tk.BooleanVar(value=False)
        self.var_dl_sakura = tk.BooleanVar(value=True)
        self.var_dl_c2 = tk.BooleanVar(value=False)
        self.var_dl_moss = tk.BooleanVar(value=False)
        self.var_dl_ocr = tk.BooleanVar(value=False)
        self.chk_dl_runtime = tk.Checkbutton(optbox, text="运行时 ffmpeg + llama.cpp Vulkan（Windows，约 250MB）", variable=self.var_dl_runtime,
                                             bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w")
        self.chk_dl_runtime.pack(anchor="w", pady=1)
        tk.Checkbutton(optbox, text="必装 · 翻译：Sakura-Galtransl-7B-v3.7（约 6.3GB）", variable=self.var_dl_sakura,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(anchor="w", pady=1)
        tk.Checkbutton(optbox, text="语音二选一 · C2 Cohere Transcribe 2.0（约 4GB，高速首选，免登录直接下载）", variable=self.var_dl_c2,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(anchor="w", pady=1)
        tk.Checkbutton(optbox, text="语音二选一 · MOSS 0.9B（约 1.8GB，省显存；与 C2 二选一即可）", variable=self.var_dl_moss,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(anchor="w", pady=1)
        tk.Checkbutton(optbox, text="按需 · 硬字幕 OCR：PP-OCRv6 检测+识别（约几十 MB，需先有 FlowOCR 环境）", variable=self.var_dl_ocr,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(anchor="w", pady=1)
        src_row = tk.Frame(optbox, bg=C_CARD)
        src_row.pack(fill="x", pady=(6, 1))
        tk.Label(src_row, text="下载源", bg=C_CARD, fg=C_MUTED, font=F(9)).pack(side="left")
        cur_src = GUI_PREFS.get("download_source", "auto")
        cur_label = next((lab for lab, key in SOURCE_CHOICES if key == cur_src), SOURCE_CHOICES[0][0])
        self.var_dl_source = tk.StringVar(value=cur_label)
        self.cb_dl_source = ttk.Combobox(src_row, textvariable=self.var_dl_source, values=[x[0] for x in SOURCE_CHOICES], state="readonly", width=26)
        self.cb_dl_source.pack(side="left", padx=(10, 12))
        tk.Label(src_row, text="自动 = 魔搭 ModelScope / HF-Mirror / HuggingFace 测速后选最快并自动回退", bg=C_CARD, fg=C_MUTED, font=F(8)).pack(side="left")
        if not IS_WIN:
            self.chk_dl_runtime.configure(state="disabled", text="运行时 ffmpeg + llama.cpp（非 Windows 请用系统包管理器安装）")

        dlbar = tk.Frame(c3, bg=C_CARD)
        dlbar.pack(fill="x", pady=(8, 4))
        self.btn_dl = self._button(dlbar, "开始下载", self._start_download, kind="primary")
        self.btn_dl.pack(side="left")
        self.btn_dl_stop = self._button(dlbar, "停止下载", self._stop_download, kind="danger", state="disabled")
        self.btn_dl_stop.pack(side="left", padx=(8, 0))
        self.dl_start_buttons.extend([self.btn_dl, self.btn_dl_stop])
        self.var_dl_status = tk.StringVar(value="准备就绪")
        tk.Label(dlbar, textvariable=self.var_dl_status, bg=C_CARD, fg=C_MUTED, font=F(9)).pack(side="left", padx=(12, 0))
        self.dl_pb = ttk.Progressbar(c3, maximum=100, mode="determinate")
        self.dl_pb.pack(fill="x", pady=(0, 8))
        logbox = tk.Frame(c3, bg="#111418", highlightbackground=C_BORDER, highlightthickness=1)
        logbox.pack(fill="x")
        self.dl_log = tk.Text(logbox, height=7, font=(MONO_FONT, 9), bg="#111418", fg="#d1d5db", insertbackground=C_TEXT,
                              relief="flat", bd=0, padx=8, pady=5, wrap="word", highlightthickness=0)
        dlsb = ttk.Scrollbar(logbox, orient="vertical", command=self.dl_log.yview)
        self.dl_log.configure(yscrollcommand=dlsb.set)
        dlsb.pack(side="right", fill="y")
        self.dl_log.pack(side="left", fill="both", expand=True)

        c4 = self._card(tab_install, "下载建议（零冗余）")
        for text, color in [
            ("必装：Sakura 翻译模型 + ffmpeg + llama.cpp；语音在 C2 与 MOSS 中二选一。", C_TEXT),
            ("硬字幕再加 PP-OCRv6；Whisper large-v3、GalTransl-v2.6、Hy-MT3、Haas、CrispASR、TW 仅实验对照，可不装。", C_MUTED),
        ]:
            tk.Label(c4, text=text, bg=C_CARD, fg=color, font=F(9), anchor="w", justify="left").pack(fill="x", pady=1)

        self._load_paths_to_entries()

    def _show_models_tab(self, key: str):
        if not hasattr(self, "_model_tab_frames"):
            return
        self._model_tab_key = key
        for k, f in self._model_tab_frames.items():
            if k == key:
                f.pack(fill="both", expand=True)
            else:
                f.pack_forget()
        for k, b in self._model_tabs.items():
            active = (k == key)
            b.configure(bg=C_ACCENT_SOFT if active else C_CARD, fg=C_ACCENT if active else C_MUTED,
                        activebackground=C_ACCENT_SOFT if active else C_SOFT, activeforeground=C_ACCENT if active else C_TEXT,
                        highlightbackground=C_ACCENT if active else C_BORDER, highlightthickness=1)

    def _path_row(self, parent, label, key):
        row = tk.Frame(parent, bg=C_CARD)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, width=18, anchor="w", bg=C_CARD, fg=C_TEXT, font=F(9)).pack(side="left")
        ent = tk.Entry(row, font=F(9), relief="solid", bd=1, highlightthickness=0, bg=C_CARD, fg=C_TEXT,
                       disabledbackground=C_SOFT, disabledforeground=C_TEXT, insertbackground=C_TEXT,
                       selectbackground=C_ACCENT, selectforeground="#ffffff")
        ent.pack(side="left", fill="x", expand=True, ipady=5, padx=(8, 0))
        self._button(row, "浏览…", lambda e=ent: self._browse_dir_into(e), kind="ghost").pack(side="left", padx=(6, 0))
        setattr(self, "ent_" + key, ent)
        return ent

    def _browse_dir_into(self, entry):
        p = filedialog.askdirectory(title="选择目录")
        if p:
            entry.delete(0, "end")
            entry.insert(0, p)

    def _load_paths_to_entries(self):
        cfg = read_config()
        paths = cfg.get("paths") or {}
        mode = str(paths.get("mode", "auto") or "auto").lower()
        self.var_path_mode.set("manual" if mode in ("manual", "custom", "absolute", "手动") else "auto")
        self.ent_models_dir.delete(0, "end")
        self.ent_flow_dir.delete(0, "end")
        self.ent_models_dir.insert(0, str(paths.get("models_dir") or (BASE / "init" / "models")))
        self.ent_flow_dir.insert(0, str(paths.get("flowocr_runtime") or (BASE / "init" / "flowocr_runtime")))
        self._toggle_manual()

    def _toggle_manual(self):
        manual = self.var_path_mode.get() == "manual"
        st = "normal" if manual else "disabled"
        self.ent_models_dir.configure(state=st)
        self.ent_flow_dir.configure(state=st)

    def _save_paths(self):
        cfg = read_config()
        paths = cfg.setdefault("paths", {})
        paths["mode"] = self.var_path_mode.get()
        if paths["mode"] == "manual":
            paths["models_dir"] = self.ent_models_dir.get().strip()
            paths["flowocr_runtime"] = self.ent_flow_dir.get().strip()
        else:
            paths["models_dir"] = ""
            paths["flowocr_runtime"] = ""
        try:
            save_config(cfg)
        except Exception as e:
            messagebox.showerror("KoeSub", f"保存 config.json 失败：{e}")
            return
        self._refresh_model_status()
        self._refresh_dl_defaults()
        self._append(f"[模型路径] 已保存：mode={paths['mode']} models={effective_models_root()} runtime={effective_flowocr_runtime()}\n")
        self.var_path_hint.set("已保存。下次任务生效；复制整个文件夹后请保持「自动」模式。")

    def _refresh_model_status(self):
        mr = effective_models_root()
        fr = effective_flowocr_runtime()
        rows = model_status()
        if hasattr(self, "status_tree"):
            for iid in self.status_tree.get_children():
                self.status_tree.delete(iid)
            for row in rows:
                self.status_tree.insert("", "end", values=("● 就绪" if row["ok"] else "● 缺失", row["tag"], row["name"], str(row["path"])),
                                        tags=("ok" if row["ok"] else "missing",))
        core = ["Sakura-Galtransl-7B-v3.7", "ffmpeg", "llama-server (Vulkan)"]
        core_ok = sum(1 for r in rows if r["name"] in core and r["ok"])
        all_ok = sum(1 for r in rows if r["ok"])
        if hasattr(self, "pill_model"):
            self.pill_model.configure(text=f"必装 {core_ok}/3 · 全部 {all_ok}/{len(rows)}")
        if hasattr(self, "var_path_hint"):
            self.var_path_hint.set(f"当前有效 models：{mr}\n当前有效 flowocr_runtime：{fr}")

    def _refresh_dl_defaults(self):
        """按当前状态给推荐默认勾选：缺什么勾什么，已有 C2/MOSS 一个就不勾 MOSS。"""
        if self.dl_busy or not hasattr(self, "var_dl_runtime"):
            return
        rows = {r["name"]: r["ok"] for r in model_status()}
        self.var_dl_sakura.set(not rows.get("Sakura-Galtransl-7B-v3.7", False))
        self.var_dl_ocr.set(rows.get("FlowOCR 运行环境", False) and not (rows.get("PP-OCRv6 det", False) and rows.get("PP-OCRv6 rec", False)))
        need_asr = not rows.get("MOSS-Transcribe-Diarize-0.9B", False) and not rows.get("C2 Cohere 2.0", False)
        self.var_dl_c2.set(need_asr)
        self.var_dl_moss.set(False)
        if IS_WIN:
            self.var_dl_runtime.set(not (rows.get("ffmpeg", False) and rows.get("llama-server (Vulkan)", False)))
        else:
            self.var_dl_runtime.set(False)

    def _run_check_models(self):
        script = BASE / "scripts" / "check_models.py"
        if not script.exists():
            messagebox.showinfo("KoeSub", f"找不到：{script}")
            return
        self.show_page("log")
        self._append(f"\n[模型检查] {script}\n")

        def worker():
            try:
                r = subprocess.run([str(PY), "-X", "utf8", str(script), "--all"], cwd=str(BASE), capture_output=True,
                                   text=True, encoding="utf-8", errors="replace", timeout=60)
                self.q.put(("log", (r.stdout or "") + (r.stderr or "") + "\n"))
            except Exception as e:
                self.q.put(("log", f"[模型检查] 失败：{e}\n"))
        threading.Thread(target=worker, daemon=True).start()

    # -------------------------------------------------------------- 下载逻辑
    def _start_download(self):
        if self.dl_busy:
            return
        tasks = []
        if self.var_dl_runtime.get() and IS_WIN:
            tasks.append("runtime")
        if self.var_dl_sakura.get():
            tasks.append("sakura")
        if self.var_dl_c2.get():
            tasks.append("c2")
        if self.var_dl_moss.get():
            tasks.append("moss")
        if self.var_dl_ocr.get():
            tasks.append("ocr")
        if not tasks:
            messagebox.showinfo("KoeSub", "请至少勾选一项要下载的内容。")
            return
        self.dl_busy = True
        self.dl_stop = threading.Event()
        self.dl_pb["value"] = 0
        self.var_dl_status.set("准备下载…")
        self.dl_log.delete("1.0", "end")
        self.btn_dl.configure(state="disabled")
        self.btn_dl_stop.configure(state="normal")
        source_mode = dict(SOURCE_CHOICES).get(self.var_dl_source.get(), "auto")
        try:
            cfg = read_config()
            g = cfg.setdefault("gui", {})
            g["download_source"] = source_mode
            save_config(cfg)
            GUI_PREFS["download_source"] = source_mode
        except Exception:
            pass
        threading.Thread(target=self._installer_worker, args=(tasks, source_mode, self.dl_stop), daemon=True).start()

    def _stop_download(self):
        if self.dl_stop is not None:
            self.dl_stop.set()
            self.var_dl_status.set("正在取消…")

    def _installer_worker(self, tasks, source_mode, stop_ev):
        log = lambda msg: self.q.put(("dl_log", msg + "\n"))
        prog = lambda label, done, total: self.q.put(("dl_prog", (label, done, total)))
        ok_all = True
        try:
            if "runtime" in tasks:
                self._install_runtimes(log, prog, stop_ev)
            if "sakura" in tasks:
                log("== 安装 Sakura-Galtransl-7B-v3.7 翻译模型（必装）==")
                dest = effective_models_root() / "mt" / "Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf"
                if dest.exists() and dest.stat().st_size > 0:
                    log(f"[跳过] 已存在：{dest.name}")
                else:
                    ordered = _order_sources("sakura", source_mode, log)
                    last_err = None
                    done = False
                    for src in ordered:
                        try:
                            url = _source_file_url(src, "sakura", "Sakura-Galtransl-7B-v3.7.gguf")
                            log(f"[下载] 来源：{SOURCE_NAMES[src]}")
                            _download_file(url, dest, "Sakura-Galtransl-7B-v3.7.gguf", log, prog, stop_ev)
                            done = True
                            break
                        except Exception as e:
                            last_err = e
                            log(f"[重试] {SOURCE_NAMES[src]} 失败：{e}")
                            if stop_ev.is_set():
                                raise RuntimeError("已取消")
                    if not done:
                        raise RuntimeError(f"Sakura 翻译模型下载失败：{last_err}")
            if "c2" in tasks:
                log("== 安装 Cohere Transcribe 2.0（C2 语音识别，免登录直接下载）==")
                dest_root = effective_models_root() / "asr" / "07.cohere-transcribe-2.0"
                ordered = _order_sources("c2", source_mode, log)
                files = None
                last_err = None
                for src in ordered:
                    try:
                        raw_files = _source_tree_files(src, "c2")
                        files = [x for x in raw_files if str(x.get("path", "")) and not str(x.get("path", "")).startswith(("tests/", "assets/", ".github/", "."))]
                        if files:
                            log(f"[列表] 来源：{SOURCE_NAMES[src]}（{len(files)} 个文件）")
                            ordered = [src] + [x for x in ordered if x != src]
                            break
                    except Exception as e:
                        last_err = e
                        log(f"[重试] 读取 {SOURCE_NAMES[src]} 文件列表失败：{e}")
                if not files:
                    raise RuntimeError(f"无法读取 C2 文件列表：{last_err}")
                for item in files:
                    if stop_ev.is_set():
                        raise RuntimeError("已取消")
                    rel = str(item["path"])
                    expected = int(item.get("size") or 0)
                    dest = dest_root / rel
                    if dest.exists() and (not expected or dest.stat().st_size == expected):
                        continue
                    done = False
                    lerr = None
                    for src in ordered:
                        try:
                            url = _source_file_url(src, "c2", rel)
                            _download_file(url, dest, f"C2 {rel}", log, prog, stop_ev)
                            done = True
                            break
                        except Exception as e:
                            lerr = e
                            log(f"[重试] {SOURCE_NAMES[src]} 失败：{e}")
                            if stop_ev.is_set():
                                raise RuntimeError("已取消")
                    if not done:
                        raise RuntimeError(f"C2 文件 {rel} 下载失败：{lerr}")
            if "moss" in tasks:
                log("== 安装 MOSS-Transcribe-Diarize-0.9B 语音模型 ==")
                dest_root = effective_models_root() / "asr" / "01_MOSS" / "MOSS-Transcribe-Diarize-0.9B"
                ordered = _order_sources("moss", source_mode, log)
                files = None
                last_err = None
                for src in ordered:
                    try:
                        files = _source_tree_files(src, "moss")
                        if files:
                            log(f"[列表] 来源：{SOURCE_NAMES[src]}（{len(files)} 个文件）")
                            # 把成功列出文件的源提到当前顺序最前
                            ordered = [src] + [x for x in ordered if x != src]
                            break
                    except Exception as e:
                        last_err = e
                        log(f"[重试] 读取 {SOURCE_NAMES[src]} 文件列表失败：{e}")
                if not files:
                    raise RuntimeError(f"无法读取 MOSS 文件列表：{last_err}")
                for item in files:
                    if stop_ev.is_set():
                        raise RuntimeError("已取消")
                    rel = str(item["path"])
                    expected = int(item.get("size") or 0)
                    dest = dest_root / rel
                    if dest.exists() and (not expected or dest.stat().st_size == expected):
                        continue
                    done = False
                    lerr = None
                    for src in ordered:
                        try:
                            url = _source_file_url(src, "moss", rel)
                            _download_file(url, dest, f"MOSS {rel}", log, prog, stop_ev)
                            done = True
                            break
                        except Exception as e:
                            lerr = e
                            log(f"[重试] {SOURCE_NAMES[src]} 失败：{e}")
                            if stop_ev.is_set():
                                raise RuntimeError("已取消")
                    if not done:
                        raise RuntimeError(f"MOSS 文件 {rel} 下载失败：{lerr}")
            if "ocr" in tasks:
                log("== 安装 PP-OCRv6 硬字幕 OCR 模型（按需）==")
                fr = effective_flowocr_runtime()
                det_ordered = _order_sources("ocr_det", source_mode, log)
                rec_ordered = _order_sources("ocr_rec", source_mode, log)
                pairs = [
                    ("ocr_det", det_ordered, "inference.onnx", fr / "models" / "PP-OCRv6_medium_det_onnx" / "inference.onnx"),
                    ("ocr_det", det_ordered, "inference.yml", fr / "models" / "PP-OCRv6_medium_det_onnx" / "inference.yml"),
                    ("ocr_rec", rec_ordered, "inference.onnx", fr / "models" / "PP-OCRv6_medium_rec_onnx" / "inference.onnx"),
                    ("ocr_rec", rec_ordered, "inference.yml", fr / "models" / "PP-OCRv6_medium_rec_onnx" / "inference.yml"),
                ]
                for key, ordered, fn, dest in pairs:
                    if stop_ev.is_set():
                        raise RuntimeError("已取消")
                    if dest.exists() and dest.stat().st_size > 0:
                        log(f"[跳过] 已存在：{dest.name}")
                        continue
                    ok = False
                    lerr = None
                    for src in ordered:
                        try:
                            url = _source_file_url(src, key, fn)
                            _download_file(url, dest, f"PP-OCRv6 {dest.parent.name} {fn}", log, prog, stop_ev)
                            ok = True
                            break
                        except Exception as e:
                            lerr = e
                            log(f"[重试] {SOURCE_NAMES[src]} 失败：{e}")
                            if stop_ev.is_set():
                                raise RuntimeError("已取消")
                    if not ok:
                        raise RuntimeError(f"PP-OCRv6 {fn} 下载失败：{lerr}")
        except Exception as e:
            ok_all = False
            log(f"[失败/取消] {e}")
        self.q.put(("dl_done", (ok_all, tasks)))

    def _install_runtimes(self, log, prog, stop_ev):
        mr = effective_models_root()
        rt = mr / "runtime"
        rt.mkdir(parents=True, exist_ok=True)
        exe = "ffmpeg.exe" if IS_WIN else "ffmpeg"
        if not (rt / "ffmpeg.exe").exists() and not (rt / exe).exists():
            log("== 下载 ffmpeg 运行时 ==")
            tmp = rt / "_downloads"
            tmp.mkdir(parents=True, exist_ok=True)
            zip_path = tmp / "ffmpeg-release-essentials.zip"
            url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
            _download_file(url, zip_path, "ffmpeg 运行时压缩包", log, prog, stop_ev)
            try:
                with zipfile.ZipFile(zip_path) as zf:
                    for info in zf.infolist():
                        base = Path(info.filename).name.lower()
                        if base in ("ffmpeg.exe", "ffprobe.exe"):
                            target = rt / base
                            with zf.open(info) as src, open(target, "wb") as dst:
                                shutil.copyfileobj(src, dst)
                            log(f"[完成] {target}")
            finally:
                zip_path.unlink(missing_ok=True)
        else:
            log("[跳过] ffmpeg 已存在")

        if not (rt / "llamacpp-vk" / "llama-server.exe").exists():
            log("== 下载 llama.cpp Vulkan 运行时 ==")
            tmp = rt / "_downloads"
            tmp.mkdir(parents=True, exist_ok=True)
            try:
                rel = _http_json("https://api.github.com/repos/ggml-org/llama.cpp/releases/latest")
                assets = rel.get("assets", []) if isinstance(rel, dict) else []
                asset = next((a for a in assets if "win-vulkan-x64.zip" in str(a.get("name", "")).lower()), None)
                if not asset:
                    raise RuntimeError("未找到 win-vulkan-x64.zip 资产，请按 docs/MODELS.md 手动下载")
                zip_path = tmp / str(asset["name"])
                _download_file(str(asset["browser_download_url"]), zip_path, "llama.cpp Vulkan 压缩包", log, prog, stop_ev)
                extract_dir = tmp / "llamacpp_extract"
                if extract_dir.exists():
                    shutil.rmtree(extract_dir, ignore_errors=True)
                extract_dir.mkdir(parents=True, exist_ok=True)
                with zipfile.ZipFile(zip_path) as zf:
                    zf.extractall(extract_dir)
                found = next((p for p in extract_dir.rglob("llama-server.exe")), None)
                if not found:
                    raise RuntimeError("压缩包内未找到 llama-server.exe")
                dest_dir = rt / "llamacpp-vk"
                dest_dir.mkdir(parents=True, exist_ok=True)
                for item in found.parent.iterdir():
                    if item.is_file():
                        shutil.copy2(item, dest_dir / item.name)
                log(f"[完成] {dest_dir / 'llama-server.exe'}")
                zip_path.unlink(missing_ok=True)
                shutil.rmtree(extract_dir, ignore_errors=True)
            except Exception as e:
                log(f"[运行时] llama.cpp 下载失败：{e}")
                log("[运行时] 可手动下载：https://github.com/ggml-org/llama.cpp/releases")
                raise
        else:
            log("[跳过] llama.cpp Vulkan 已存在")

    # ------------------------------------------------------------- 外观设置页
    def _build_appearance_page(self):
        page0 = self._make_page("appearance")
        _cv = tk.Canvas(page0, bg=C_BG, highlightthickness=0, bd=0)
        _vsb = ttk.Scrollbar(page0, orient="vertical", command=_cv.yview)
        _cv.configure(yscrollcommand=_vsb.set)
        _vsb.pack(side="right", fill="y")
        _cv.pack(side="left", fill="both", expand=True)
        page = tk.Frame(_cv, bg=C_BG)
        _win = _cv.create_window((0, 0), window=page, anchor="nw")
        page.bind("<Configure>", lambda e: _cv.configure(scrollregion=_cv.bbox("all")))
        _cv.bind("<Configure>", lambda e: _cv.itemconfigure(_win, width=e.width))
        _cv.bind("<Enter>", lambda e: _cv.bind_all("<MouseWheel>", lambda ev: _cv.yview_scroll(int(-ev.delta / 120), "units")))
        _cv.bind("<Leave>", lambda e: _cv.unbind_all("<MouseWheel>"))
        self._appearance_canvas = _cv
        tc = self._card(page, "界面主题（7 套）", "配色保存在 config.json 的 gui.theme（JSON 配置），点保存并重启界面后整体生效")
        trow = tk.Frame(tc, bg=C_CARD)
        trow.pack(fill="x")
        tk.Label(trow, text="主题", bg=C_CARD, fg=C_TEXT, font=F(9)).pack(side="left")
        cur_theme = GUI_PREFS.get("theme", "studio")
        cur_theme_label = next((lab for lab, key in THEME_CHOICES if key == cur_theme), THEME_CHOICES[0][0])
        self.var_theme_label = tk.StringVar(value=cur_theme_label)
        self.cb_theme = ttk.Combobox(trow, textvariable=self.var_theme_label, values=[lab for lab, _k in THEME_CHOICES],
                                     state="readonly", width=30)
        self.cb_theme.pack(side="left", padx=(10, 18))
        self.theme_swatches = []
        for _i in range(5):
            lb = tk.Label(trow, text="  ", bg=C_CARD, width=4, height=1, relief="flat")
            lb.pack(side="left", padx=(0, 4))
            self.theme_swatches.append(lb)
        self.cb_theme.bind("<<ComboboxSelected>>", lambda e: self._update_theme_swatches())
        self._update_theme_swatches()
        tk.Label(tc, text="专业深色 Studio（默认）/ 浅色蓝 / 深色夜 / 樱花粉 / 薄暮紫 / 森林绿 / 暖阳橙",
                 bg=C_CARD, fg=C_MUTED, font=F(8), anchor="w").pack(fill="x", pady=(5, 0))

        c1 = self._card(page, "界面字体与字号", "改写 config.json 的 gui 设置，点保存后自动重启界面生效（团子 / Luna 风格可调字体）")
        row = tk.Frame(c1, bg=C_CARD)
        row.pack(fill="x", pady=4)
        tk.Label(row, text="界面字体", bg=C_CARD, fg=C_TEXT, font=F(9)).pack(side="left")
        try:
            families = sorted(set(tkfont.families()))
        except Exception:
            families = [UI_FONT]
        cur_family = GUI_PREFS.get("font_family") or UI_FONT
        if cur_family not in families:
            families.insert(0, cur_family)
        self.var_font_family = tk.StringVar(value=cur_family)
        self.cb_font_family = ttk.Combobox(row, textvariable=self.var_font_family, values=families, state="readonly", width=34)
        self.cb_font_family.pack(side="left", padx=(10, 22))
        tk.Label(row, text="字号", bg=C_CARD, fg=C_TEXT, font=F(9)).pack(side="left")
        self.var_font_size = tk.StringVar(value=str(GUI_PREFS.get("font_size", 10)))
        self.cb_font_size = ttk.Combobox(row, textvariable=self.var_font_size, values=[str(x) for x in range(8, 17)], state="readonly", width=5)
        self.cb_font_size.pack(side="left", padx=(10, 0))
        self.var_font_preview = tk.StringVar(value="预览：你好，KoeSub！AI翻译字幕工作室 0123")
        self.lbl_font_preview = tk.Label(c1, textvariable=self.var_font_preview, bg=C_SOFT, fg=C_TEXT, font=F(10), anchor="w", padx=12, pady=10)
        self.lbl_font_preview.pack(fill="x", pady=(10, 0))
        self.cb_font_family.bind("<<ComboboxSelected>>", lambda e: self._update_font_preview())
        self.cb_font_size.bind("<<ComboboxSelected>>", lambda e: self._update_font_preview())

        c2 = self._card(page, "看板娘与鼠标光标", "取自 VNR 的体验：进入窗口自动换成精灵看板娘光标，移出窗口立即恢复系统光标")
        self.var_show_mascot = tk.BooleanVar(value=bool(GUI_PREFS.get("show_mascot", True)))
        self.var_custom_cursor = tk.BooleanVar(value=bool(GUI_PREFS.get("custom_cursor", True)))
        tk.Checkbutton(c2, text="在侧边栏与关于页显示看板娘头像 / 立绘（金发金眼精灵）", variable=self.var_show_mascot,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(anchor="w", pady=2)
        self.chk_custom_cursor = tk.Checkbutton(c2, text="启用自定义鼠标光标（仅 Windows 主窗口内生效，移出 / 关闭自动恢复）", variable=self.var_custom_cursor,
                                                 bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w")
        self.chk_custom_cursor.pack(anchor="w", pady=2)
        self._appearance_preview = self._load_photo_fit("mascot_avatar.png", 88, 88)
        if self._appearance_preview is not None:
            tk.Label(c2, image=self._appearance_preview, bg=C_CARD).pack(anchor="w", pady=(8, 0))
        tk.Label(c2, text="光标素材：docs/images/koesub_cursor.cur（原创金色箭头，仅窗口内生效，不持久化替换系统光标）", bg=C_CARD, fg=C_MUTED, font=F(8), anchor="w").pack(fill="x", pady=(6, 0))

        lc = self._card(page, "工作区布局（卡片式 · 可自定义）", "选择预设或单独开关面板；预览区分栏也能直接拖动，布局自动保存到 config.json 的 gui.layout")
        l1 = tk.Frame(lc, bg=C_CARD)
        l1.pack(fill="x", pady=(2, 5))
        tk.Label(l1, text="布局预设", bg=C_CARD, fg=C_TEXT, font=F(9)).pack(side="left")
        cur_lay = GUI_PREFS.get("layout_preset", "standard")
        cur_lay_lab = next((lab for lab, k in LAYOUT_PRESETS if k == cur_lay), LAYOUT_PRESETS[0][0])
        self.var_layout_preset = tk.StringVar(value=cur_lay_lab)
        self.cb_layout_preset = ttk.Combobox(l1, textvariable=self.var_layout_preset, values=[x[0] for x in LAYOUT_PRESETS],
                                             state="readonly", width=16)
        self.cb_layout_preset.pack(side="left", padx=(8, 18))
        self.cb_layout_preset.bind("<<ComboboxSelected>>", lambda e: self._layout_form_from_preset())
        tk.Label(l1, text="预览区分栏", bg=C_CARD, fg=C_TEXT, font=F(9)).pack(side="left")
        _split = int(GUI_PREFS.get("preview_split", 480))
        self.var_layout_split = tk.StringVar(value=f"视频区 {_split}px")
        self.cb_layout_split = ttk.Combobox(l1, textvariable=self.var_layout_split,
                                            values=[f"视频区 {x}px" for x in (400, 480, 560, 640, 720)], state="readonly", width=13)
        self.cb_layout_split.pack(side="left", padx=(8, 0))
        l2 = tk.Frame(lc, bg=C_CARD)
        l2.pack(fill="x", pady=(2, 4))
        self.var_layout_side = tk.BooleanVar(value=bool(GUI_PREFS.get("sidebar_visible", True)))
        self.var_layout_shortcut = tk.BooleanVar(value=bool(GUI_PREFS.get("show_shortcut_card", True)))
        tk.Checkbutton(l2, text="显示侧边导航栏", variable=self.var_layout_side, bg=C_CARD, activebackground=C_CARD,
                       selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(side="left")
        tk.Checkbutton(l2, text="显示预览页快捷键卡片", variable=self.var_layout_shortcut, bg=C_CARD, activebackground=C_CARD,
                       selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(side="left", padx=(18, 0))
        self._button(l2, "应用布局", self._apply_layout_from_appearance, kind="primary").pack(side="right")

        bar_card = self._card(page, pad=(14, 12))
        bar = tk.Frame(bar_card, bg=C_CARD)
        bar.pack(fill="x")
        self._button(bar, "保存并重启界面", self._save_appearance, kind="primary").pack(side="left")
        self._button(bar, "恢复默认外观", self._reset_appearance).pack(side="left", padx=(8, 0))
        self._button(bar, "打开配置文件 config.json", lambda: self._open_path(CONFIG_PATH), kind="ghost").pack(side="left", padx=(8, 0))
        tk.Frame(page, bg=C_BG, height=10).pack()

    def _layout_form_from_preset(self):
        key = dict(LAYOUT_PRESETS).get(self.var_layout_preset.get(), "standard")
        specs = {"standard": (True, True, 480), "preview": (False, False, 620), "proof": (True, False, 380)}
        side, sc, split = specs.get(key, specs["standard"])
        if hasattr(self, "var_layout_side"):
            self.var_layout_side.set(side)
            self.var_layout_shortcut.set(sc)
            nearest = min((400, 480, 560, 640, 720), key=lambda x: abs(x - split))
            self.var_layout_split.set(f"视频区 {nearest}px")

    def _apply_layout_from_appearance(self):
        key = dict(LAYOUT_PRESETS).get(self.var_layout_preset.get(), "standard")
        try:
            split = int("".join(ch for ch in self.var_layout_split.get() if ch.isdigit()) or "480")
        except Exception:
            split = 480
        GUI_PREFS["layout_preset"] = key
        GUI_PREFS["sidebar_visible"] = bool(self.var_layout_side.get())
        GUI_PREFS["show_shortcut_card"] = bool(self.var_layout_shortcut.get())
        GUI_PREFS["preview_split"] = split
        self._set_sidebar_visible(bool(self.var_layout_side.get()))
        self._set_shortcut_card(bool(self.var_layout_shortcut.get()))
        self._save_layout_prefs()
        if hasattr(self, "var_status"):
            self.var_status.set("工作区布局已应用并保存（自定义布局）")

    def _update_theme_swatches(self):
        key = dict(THEME_CHOICES).get(self.var_theme_label.get(), "studio")
        t = THEMES.get(key, THEMES["studio"])
        vals = [t["sidebar"], t["accent"], t["bg"], t["card"], t["text"]]
        for lb, color in zip(self.theme_swatches, vals):
            try:
                lb.configure(bg=color, highlightbackground=C_BORDER, highlightthickness=1)
            except Exception:
                pass
        self._update_font_preview()

    def _update_font_preview(self):
        if not hasattr(self, "var_font_family") or not hasattr(self, "var_font_size"):
            return
        fam = self.var_font_family.get() or UI_FONT
        try:
            size = int(self.var_font_size.get())
        except Exception:
            size = 10
        try:
            self.lbl_font_preview.configure(font=(fam, size))
        except Exception:
            pass

    def _save_appearance(self):
        try:
            size = int(self.var_font_size.get())
        except Exception:
            size = 10
        cfg = read_config()
        g = cfg.setdefault("gui", {})
        g["font_family"] = self.var_font_family.get().strip() or _DEFAULT_UI_FONT
        g["font_size"] = max(8, min(16, size))
        g["show_mascot"] = bool(self.var_show_mascot.get())
        g["custom_cursor"] = bool(self.var_custom_cursor.get())
        g["theme"] = dict(THEME_CHOICES).get(self.var_theme_label.get(), "studio")
        try:
            save_config(cfg)
        except Exception as e:
            messagebox.showerror("KoeSub", f"保存失败：{e}")
            return
        if messagebox.askyesno("KoeSub", "外观设置已保存，是否立即重启界面使其生效？"):
            self._restart_gui()

    def _reset_appearance(self):
        self.var_font_family.set(_DEFAULT_UI_FONT)
        self.var_font_size.set("10")
        self.var_show_mascot.set(True)
        self.var_custom_cursor.set(True)
        self.var_theme_label.set(THEME_CHOICES[0][0])
        self._update_theme_swatches()

    def _restart_gui(self):
        try:
            if getattr(sys, "frozen", False):
                cmd = [sys.executable]
            else:
                py = PY
                if IS_WIN and py.with_name("pythonw.exe").exists():
                    py = py.with_name("pythonw.exe")
                cmd = [str(py), str(Path(__file__).resolve())]
            subprocess.Popen(cmd, cwd=str(BASE))
        except Exception:
            pass
        self._restore_cursor_system()
        self.destroy()

    # --------------------------------------------------------------- 关于页
    def _build_about_page(self):
        page = self._make_page("about")
        card = tk.Frame(page, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        card.pack(fill="both", expand=True)

        wrap = tk.Frame(card, bg=C_CARD)
        wrap.pack(fill="both", expand=True, padx=30, pady=24)
        left = tk.Frame(wrap, bg=C_CARD)
        left.pack(side="left", fill="both", expand=True, padx=(0, 26))
        right = tk.Frame(wrap, bg=C_CARD)
        right.pack(side="right", anchor="n")

        tk.Label(left, text="KoeSub", bg=C_CARD, fg=C_TEXT, font=F(26, True)).pack(anchor="w")
        tk.Label(left, text=f"AI翻译 · 本地语音字幕 + 硬字幕 OCR 工作室    {VERSION}", bg=C_CARD, fg=C_ACCENT,
                 font=F(10, True)).pack(anchor="w", pady=(2, 14))

        intro = (
            "KoeSub 是一个本地优先的字幕制作工具：既能用 MOSS / Cohere 做语音识别字幕，"
            "也能用 PP-OCRv6 提取硬字幕与游戏画面文字；配合本地大模型完成日译中，"
            "自动补空格、补引号、过滤场景文字并导出 SRT / ASS。全程离线，不上传视频。"
        )
        tk.Label(left, text=intro, bg=C_CARD, fg=C_TEXT, font=F(10), wraplength=560, justify="left").pack(anchor="w")

        tk.Label(left, text="作者", bg=C_CARD, fg=C_MUTED, font=F(9, True)).pack(anchor="w", pady=(16, 2))
        tk.Label(left, text="Jamekriss（GitHub）· 欢迎 Issue 反馈与 PR 共建", bg=C_CARD, fg=C_TEXT, font=F(10)).pack(anchor="w")

        tk.Label(left, text="链接", bg=C_CARD, fg=C_MUTED, font=F(9, True)).pack(anchor="w", pady=(14, 4))
        links = [
            ("GitHub 项目主页", "https://github.com/Jamekriss/KoeSub"),
            ("下载最新版本", "https://github.com/Jamekriss/KoeSub/releases/latest"),
            ("问题反馈 / Issues", "https://github.com/Jamekriss/KoeSub/issues"),
            ("使用文档", "https://github.com/Jamekriss/KoeSub/blob/main/docs/USAGE.md"),
            ("模型下载说明", "https://github.com/Jamekriss/KoeSub/blob/main/docs/MODELS.md"),
        ]
        for text, url in links:
            row = tk.Frame(left, bg=C_CARD)
            row.pack(anchor="w", pady=2)
            lb = tk.Label(row, text=text, bg=C_CARD, fg=C_ACCENT, cursor="hand2", font=(UI_FONT, max(7, 10 + FONT_DELTA), "underline"))
            lb.pack(side="left")
            lb.bind("<Button-1>", lambda e, u=url: self._open_url(u))

        tk.Label(left, text="开源协议详见仓库 LICENSE；模型与第三方组件归各自权利人所有。", bg=C_CARD, fg=C_MUTED,
                 font=F(8), wraplength=560, justify="left").pack(anchor="w", pady=(14, 0))

        self._about_mascot = self._load_photo_fit("mascot_about.png", 250, 300) if GUI_PREFS.get("show_mascot", True) else None
        if self._about_mascot is not None:
            tk.Label(right, image=self._about_mascot, bg=C_CARD, bd=0).pack(pady=(0, 4))
            tk.Label(right, text="看板娘 · 金发金眼精灵", bg=C_CARD, fg=C_MUTED, font=F(8)).pack(pady=(0, 10))

        tk.Label(right, text="☕ 赞助支持", bg=C_CARD, fg=C_TEXT, font=F(10, True)).pack()
        tk.Label(right, text="如果帮到了您，完全自愿", bg=C_CARD, fg=C_MUTED, font=F(8)).pack(pady=(0, 4))
        photo = self._load_photo("donate_alipay_small.png")
        shown = False
        if photo is not None:
            try:
                lbl = tk.Label(right, image=photo, bg=C_CARD)
                lbl.image = photo  # type: ignore[attr-defined]
                lbl.pack(pady=2)
                shown = True
            except Exception:
                shown = False
        if not shown:
            tk.Label(right, text="支付宝收款码\n（docs/images/donate_alipay.jpg）", bg=C_SOFT, fg=C_MUTED,
                     font=F(9), padx=14, pady=28, justify="center").pack(pady=4)
        tk.Label(right, text="不影响任何功能 · 感谢支持", bg=C_CARD, fg=C_MUTED, font=F(8)).pack(pady=(2, 0))

    def _open_url(self, url: str):
        try:
            webbrowser.open(url)
        except Exception:
            messagebox.showinfo("KoeSub", url)

    # --------------------------------------------------------------- 日志页
    def _build_log_page(self):
        page = self._make_page("log")
        bar = tk.Frame(page, bg=C_BG)
        bar.pack(fill="x", pady=(0, 8))
        self._button(bar, "打开输出目录", self._open_out).pack(side="left")
        self._button(bar, "复制日志", self._copy_log, kind="ghost").pack(side="left", padx=(8, 0))
        self._button(bar, "清空日志", self._clear_log, kind="ghost").pack(side="left", padx=(8, 0))
        self._button(bar, "终端运行完整检查", self._run_check_models, kind="ghost").pack(side="left", padx=(8, 0))
        logwrap = tk.Frame(page, bg="#111418", highlightbackground=C_BORDER, highlightthickness=1)
        logwrap.pack(fill="both", expand=True)
        self.log = tk.Text(logwrap, wrap="word", font=(MONO_FONT, 9), bg="#111418", fg="#d5dbe4", insertbackground="#ffffff",
                           relief="flat", bd=0, padx=10, pady=8, highlightthickness=0)
        logsb = ttk.Scrollbar(logwrap, orient="vertical", command=self.log.yview)
        self.log.configure(yscrollcommand=logsb.set)
        logsb.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)

    def _append(self, text: str):
        if hasattr(self, "log"):
            self.log.insert("end", text)
            self.log.see("end")

    def _copy_log(self):
        try:
            self.clipboard_clear()
            self.clipboard_append(self.log.get("1.0", "end-1c"))
            self.var_status.set("日志已复制")
        except Exception:
            pass

    def _clear_log(self):
        self.log.delete("1.0", "end")

    # --------------------------------------------------------------- 任务
    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self._append(payload)
                    self._consume_log_cue(payload)
                elif kind == "frame":
                    gen, _t, path = payload
                    self._frame_busy = False
                    if gen == self._frame_gen and path and Path(path).exists():
                        try:
                            self._display_video_file(path)
                        except Exception:
                            pass
                    if self._frame_pending is not None:
                        pt = self._frame_pending
                        self._frame_pending = None
                        if self._preview_playing or not self._frame_busy:
                            self._request_frame(pt)
                elif kind == "audio_ready":
                    self._on_audio_ready(*payload)
                elif kind == "live_cues":
                    self._apply_live_cues(payload)
                elif kind == "done":
                    rc = payload
                    self.btn_run.configure(state="normal")
                    self.btn_stop.configure(state="disabled")
                    try:
                        self.task_pb.stop()
                        self.task_pb.pack_forget()
                    except Exception:
                        pass
                    self.proc = None
                    self._live_active = False
                    self.var_status.set("完成" if rc == 0 else f"已结束（返回码 {rc}）")
                    self._append("\n✔ 处理完成。\n" if rc == 0 else f"\n✘ 进程结束，返回码 {rc}，请查看日志。\n")
                    if rc == 0:
                        self._locate_latest_output()
                        self._load_preview(auto=True)
                        self._sync_preview_video()
                        self.show_page("preview")
                elif kind == "dl_log":
                    if hasattr(self, "dl_log"):
                        self.dl_log.insert("end", payload)
                        self.dl_log.see("end")
                    self._append(payload)
                elif kind == "dl_prog":
                    label, done, total = payload
                    if total:
                        pct = min(100.0, done * 100.0 / total)
                        self.dl_pb["value"] = pct
                        self.var_dl_status.set(f"{label}  {done/1e9:.2f}/{total/1e9:.2f} GB  {pct:.1f}%")
                    else:
                        self.var_dl_status.set(f"{label}  已下载 {done/1e6:.1f} MB")
                elif kind == "dl_done":
                    ok, tasks = payload
                    self.dl_busy = False
                    self.btn_dl.configure(state="normal")
                    self.btn_dl_stop.configure(state="disabled")
                    if ok:
                        self.dl_pb["value"] = 100
                        self.var_dl_status.set("全部安装完成 ✔")
                        self._refresh_model_status()
                        self._append("\n[一键安装] 完成。\n")
                    else:
                        self.var_dl_status.set("未完成或已取消（查看日志）")
                        self._append("\n[一键安装] 未完成或已取消。\n")
        except queue.Empty:
            pass
        self._poll_after = self.after(100, self._poll)

    def _pick_file(self):
        p = filedialog.askopenfilename(title="选择视频", filetypes=[("视频文件", "*.mp4 *.mkv *.m4v *.avi *.mov *.webm *.flv *.wmv *.ts *.m2ts"), ("所有文件", "*.*")])
        if p:
            self.var_target.set(p)

    def _pick_dir(self):
        p = filedialog.askdirectory(title="选择视频所在文件夹")
        if p:
            self.var_target.set(p)

    def _open_path(self, path: Path):
        try:
            if not path.exists():
                messagebox.showinfo("KoeSub", f"路径不存在：{path}")
                return
            if IS_WIN:
                os.startfile(str(path))  # type: ignore[attr-defined]
            elif IS_MAC:
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as e:
            messagebox.showinfo("KoeSub", f"无法打开：{path}\n{e}")

    def _run(self):
        target = self.var_target.get().strip().strip('"')
        if not target or not Path(target).exists():
            messagebox.showwarning("KoeSub", "请先选择存在的视频文件或文件夹。")
            return
        if self.proc is not None:
            return
        label = self.var_mode_label.get()
        mode = next((k for name, k, _ in ASR_MODES if name == label), "asr")
        args: list[str]
        if mode == "asr":
            script = INIT / "batch_queue.py"
            eng = dict(ENGINES)[self.var_eng.get()]
            lang = dict(LANGS)[self.var_lang.get()]
            fmt = dict(FMTS)[self.var_fmt.get()]
            args = [target, "--engine", eng, "--mo", lang, "--fmt", fmt, "--same-dir", "--flat", "--par", "2", "--mt", "gal37vk", "--preset", "11", "--models", "tw"]
            args += ["--song" if self.var_song.get() else "--no-song"]
            if self.var_force.get():
                args += ["--force"]
        elif mode == "ocr":
            script = INIT / "flow_ocr.py"
            om = dict(OCR_MODES)[self.var_ocr_mode.get()]
            of = dict(OCR_FMTS)[self.var_ocr_fmt.get()]
            args = [target, "--no-translate", "--flat", "--fmt", of, "--mode", om]
        else:
            if Path(target).is_dir():
                messagebox.showwarning("KoeSub", "Galgame 融合模式一次处理一个视频文件，请选择具体视频。")
                return
            script = INIT / "galgame_combo.py"
            backend = "moss" if self.var_gal_backend.get().startswith("MOSS") else "cohere"
            args = [target, "--backend", backend, "--mode", "fuse", "--mt", "gal37vk", "--preset", "11"]
            if self.var_force.get():
                args += ["--fresh"]
        if not script.exists():
            messagebox.showerror("KoeSub", f"找不到脚本：{script}")
            return
        cmd = [str(PY), "-X", "utf8", str(script)] + args
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        self.last_target = Path(target)
        self._clear_log()
        self._append("$ " + " ".join(cmd) + "\n\n")
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0
            self.proc = subprocess.Popen(cmd, cwd=str(BASE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, encoding="utf-8", errors="replace", bufsize=1, env=env, creationflags=flags)
        except Exception as e:
            messagebox.showerror("KoeSub", f"启动失败：{e}")
            return
        self.btn_run.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.var_status.set("运行中…（进程输出中的字幕时间轴会实时显示在「预览·时间轴·校对导出」页）")
        self.task_pb.pack(fill="x", pady=(0, 6))
        self.task_pb.start(12)
        run_target = Path(target)
        self._live_active = True
        self._live_cues = []
        self._live_seen = set()
        self._preview_loaded_path = None
        self._preview_selected = None
        self.preview_cues = []
        self._clear_editor()
        self._render_preview()
        self._draw_timeline()
        self._update_overlay()
        if run_target.is_file() and run_target.suffix.lower() in VIDEO_EXT:
            self._load_video(run_target)
        self.var_preview.set("识别中：等待第一条字幕出现…（可切到「预览」页观看视频与时间轴逐条增长）")
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()
        threading.Thread(target=self._live_watch, args=(self.proc, run_target, time.time()), daemon=True).start()

    def _consume_log_cue(self, line: str):
        """识别/翻译日志若打印带时间轴的字幕行，实时追加到时间轴。"""
        if not self._live_active:
            return
        try:
            m = re.search(r"(\d{1,2}:\d{2}:\d{2}[.,]\d{1,3})\s*(?:-->|->|→|–|-)\s*(\d{1,2}:\d{2}:\d{2}[.,]\d{1,3})\)?\s*(?:[\]\|]\s*)?(.*\S)\s*$", str(line))
            if not m:
                return
            a = parse_clock(m.group(1))
            b = parse_clock(m.group(2))
            text = m.group(3).strip()
            if a is None or b is None or b <= a or not text:
                return
            key = (sec_to_srt(a), sec_to_srt(b), text)
            if key in self._live_seen:
                return
            self._live_seen.add(key)
            self._live_cues.append([key[0], key[1], text])
            self._apply_live_cues(self._live_cues)
        except Exception:
            pass

    def _live_watch(self, proc, target: Path, started: float):
        """识别过程中轮询输出字幕文件，边出边更新预览时间轴。"""
        root = target if target.is_dir() else target.parent
        stem = None if target.is_dir() else target.stem
        patterns = ["*.srt", "*.ass", "字幕输出/*.srt", "字幕输出/*.ass",
                    "*/*.srt", "*/*.ass", "*/*/*.srt", "*/*/*.ass"]
        last_sig = None
        while proc.poll() is None:
            try:
                cands = []
                for pat in patterns:
                    try:
                        cands.extend(root.glob(pat))
                    except Exception:
                        pass
                good = []
                for q in set(cands):
                    try:
                        if q.is_file() and q.stat().st_size > 10 and q.stat().st_mtime >= started - 3:
                            if stem and not (q.stem == stem or q.stem.startswith(stem + ".") or q.stem.startswith(stem + "_")):
                                continue
                            good.append(q)
                    except Exception:
                        pass
                if good:
                    good.sort(key=lambda q: q.stat().st_mtime, reverse=True)
                    q = good[0]
                    try:
                        parsed = parse_subtitle_file(q)
                    except Exception:
                        parsed = []
                    if parsed:
                        cues = [[a, b, c] for a, b, c in parsed]
                        sig = (len(cues), cues[-1][0], cues[-1][1], cues[-1][2], str(q))
                        if sig != last_sig:
                            last_sig = sig
                            self.q.put(("live_cues", cues))
            except Exception:
                pass
            time.sleep(1.0)

    def _apply_live_cues(self, cues):
        if not cues or not self._live_active:
            return
        try:
            self.preview_cues = [[a, b, c] for a, b, c in cues]
            self._live_cues = self.preview_cues
            self._preview_selected = None
            self._render_preview()
            self._draw_timeline()
            self._update_overlay()
            n = len(self.preview_cues)
            self.var_preview.set(f"识别中：已实时出现 {n} 条字幕（完成后自动载入成片字幕）")
            self.var_cue_count.set(f"识别中 · 已出现 {n} 条")
            if not self._preview_playing and self.preview_video:
                a, _b = self._cue_span(n - 1)
                self._preview_time = a
                self._update_time_label()
                self._update_overlay()
                self._update_playhead()
                self._show_frame(a, force=True)
        except Exception:
            pass

    def _reader(self, proc):
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                self.q.put(("log", line))
            rc = proc.wait()
        except Exception as e:
            self.q.put(("log", f"[GUI] 读取日志失败：{e}\n"))
            rc = -1
        self.q.put(("done", rc))

    def _stop(self):
        if self.proc is not None:
            try:
                self.proc.terminate()
                self._append("\n[GUI] 已发送停止信号。\n")
            except Exception:
                pass

    def _open_out(self):
        t = self.last_target
        if self.last_output_dir and self.last_output_dir.exists():
            self._open_path(self.last_output_dir)
            return
        raw = self.var_target.get().strip().strip('"')
        if raw:
            p = Path(raw)
            folder = p if p.is_dir() else p.parent
            if folder.exists():
                self._open_path(folder)

    def _open_video(self):
        raw = self.var_target.get().strip().strip('"')
        if not raw:
            return
        p = Path(raw)
        if p.is_file():
            self._open_path(p)
        elif p.is_dir():
            vids = sorted(x for x in p.glob("*") if x.suffix.lower() in VIDEO_EXT)
            if vids:
                self._open_path(vids[0])
            else:
                self._open_path(p)

    def _install_right_click(self):
        if not IS_WIN:
            messagebox.showinfo("KoeSub", "右键菜单仅支持 Windows；当前系统请使用主界面或 启动器 内脚本。")
            return
        ps = BASE / "scripts" / "install_right_click.ps1"
        if not ps.exists():
            messagebox.showerror("KoeSub", f"找不到安装脚本：{ps}")
            return
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)],
                               capture_output=True, text=True, encoding="mbcs", errors="replace", cwd=str(BASE))
            self._append("\n[右键菜单]\n" + (r.stdout or "") + (r.stderr or "") + "\n")
        except Exception as e:
            self._append(f"\n[右键菜单] 安装失败：{e}\n")


def main():
    app = KoeSubGUI()
    if "--self-test" in sys.argv:
        app.withdraw()
        app.update()
        for key in list(app.pages):
            app.show_page(key)
            app.update()
        app.destroy()
        return 0
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())