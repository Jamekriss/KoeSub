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
import math
import os
import queue
import random
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import concurrent.futures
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

try:
    _HERE_DIR = str(Path(__file__).resolve().parent)
    if _HERE_DIR not in sys.path:
        sys.path.insert(0, _HERE_DIR)
    from koesub_pet import PetController
    PET_IMPORT_ERR = ""
except Exception as _pet_exc:  # 桌宠模块缺失时静默禁用，不影响主界面
    PetController = None
    PET_IMPORT_ERR = repr(_pet_exc)

try:
    import koesub_i18n as i18n
    i18n.set_language("zh-CN")
except Exception:  # 多语言模块缺失时只用简体中文
    i18n = None


def i18(text):
    """界面文本翻译（当前语言）。"""
    if i18n is None or not isinstance(text, str):
        return text
    try:
        return i18n.tr(text)
    except Exception:
        return text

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
VERSION = "v0.6.2"
GUI_PREFS = {
    "font_family": UI_FONT,
    "font_size": 10,
    "custom_cursor": True,
    "show_mascot": True,
    "desktop_pet": True,
    "pet_scale": "m",
    "pet_walk": True,
    "pet_sound": True,
    "language": "zh-CN",
    "download_source": "auto",
    "theme": "studio",
    "export_auto_dir": True,
    "export_style": "bi",
}


def F(size: int = 10, bold: bool = False):
    """返回随界面字体/字号设置缩放的字体元组。"""
    s = max(8, int(round(size + FONT_DELTA + 1)))
    return (UI_FONT, s, "bold") if bold else (UI_FONT, s)

# ---------------------------------------------------------------------------
# 全局 DPI 缩放：控件尺寸/边距/字号统一按 UI_SCALE 等比缩放，窗口按屏幕工作区自适应
# ---------------------------------------------------------------------------
UI_SCALE = 1.0


def S(v):
    """把 96 DPI 设计稿像素换算为当前界面的物理像素。"""
    try:
        return max(0, int(round(float(v) * UI_SCALE)))
    except Exception:
        return v


def _scale_len(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return S(v)
    if isinstance(v, (tuple, list)):
        return type(v)(_scale_len(x) for x in v)
    return v


def _make_scaled_widget(base, ctor_keys=(), add_keys=()):
    class _Scaled(base):
        def __init__(self, master=None, **kw):
            for k in ctor_keys:
                if k in kw and kw[k] is not None:
                    kw[k] = _scale_len(kw[k])
            super().__init__(master, **kw)

        def pack(self, **kw):
            for k in ("padx", "pady", "ipadx", "ipady", "width", "height"):
                if k in kw and kw[k] is not None:
                    kw[k] = _scale_len(kw[k])
            return super().pack(**kw)

        def grid(self, **kw):
            for k in ("padx", "pady", "ipadx", "ipady", "width", "height"):
                if k in kw and kw[k] is not None:
                    kw[k] = _scale_len(kw[k])
            return super().grid(**kw)

        def place(self, **kw):
            for k in ("x", "y", "width", "height"):
                if k in kw and kw[k] is not None and isinstance(kw[k], (int, float)):
                    kw[k] = _scale_len(kw[k])
            return super().place(**kw)

    _Scaled.__name__ = base.__name__
    _Scaled.__qualname__ = base.__qualname__
    _Scaled.__module__ = base.__module__
    if add_keys:
        def add(self, child, **kw):
            for k in add_keys:
                if k in kw and kw[k] is not None:
                    kw[k] = _scale_len(kw[k])
            return super(_Scaled, self).add(child, **kw)
        _Scaled.add = add
    return _Scaled


def _install_scaled_widgets():
    px = ("width", "height", "bd", "highlightthickness", "borderwidth")
    pad = ("padx", "pady", "ipadx", "ipady")
    for base, keys in [
        (tk.Frame, px + pad),
        (tk.Label, ("padx", "pady", "wraplength", "bd", "highlightthickness")),
        (tk.Button, ("padx", "pady", "wraplength", "bd", "highlightthickness")),
        (tk.Checkbutton, ("padx", "pady", "wraplength", "bd", "highlightthickness")),
        (tk.Radiobutton, ("padx", "pady", "wraplength", "bd", "highlightthickness")),
        (tk.Entry, ("bd", "highlightthickness")),
        (tk.Text, ("padx", "pady", "bd", "highlightthickness")),
        (tk.Canvas, px),
        (tk.PanedWindow, ("sashwidth", "sashpad", "width", "height", "bd")),
        (tk.Toplevel, ("padx", "pady", "bd")),
        (tk.Menu, ()),
        (ttk.Combobox, ()),
        (ttk.Treeview, ()),
        (ttk.Progressbar, ()),
        (ttk.Scrollbar, ()),
    ]:
        name = base.__name__
        setattr(tk if base.__module__.startswith("tkinter") and base.__module__ == "tkinter" else ttk, name,
                _make_scaled_widget(base, keys, ("minsize", "width", "height", "padx", "pady") if name == "PanedWindow" else ()))


_install_scaled_widgets()


def _enable_dpi_awareness():
    """Windows 高分屏按系统 DPI 渲染，界面由 UI_SCALE 整体等比放大。"""
    if not IS_WIN:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


_enable_dpi_awareness()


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
        split = min(1400, max(320, int(lay.get("preview_split") or 480)))
    except Exception:
        split = 480
    GUI_PREFS = {
        "font_family": family,
        "font_size": size,
        "custom_cursor": bool(g.get("custom_cursor", True)),
        "show_mascot": bool(g.get("show_mascot", True)),
        "desktop_pet": bool(g.get("desktop_pet", True)),
        "pet_x": g.get("pet_x"),
        "pet_y": g.get("pet_y"),
        "pet_scale": str(g.get("pet_scale") or "m") if str(g.get("pet_scale") or "m") in ("s", "m", "l") else "m",
        "pet_walk": bool(g.get("pet_walk", True)),
        "pet_sound": bool(g.get("pet_sound", True)),
        "language": (i18n.normalize(g.get("language")) if i18n is not None else "zh-CN"),
        "show_shortcut_card": bool(lay.get("show_shortcut_card", True)),
        "sidebar_visible": bool(lay.get("sidebar_visible", True)),
        "preview_split": split,
        "layout_preset": str(lay.get("preset") or "standard"),
        "download_source": str(g.get("download_source") or "auto"),
        "theme": str(g.get("theme") or "studio"),
        "export_auto_dir": bool(g.get("export_auto_dir", True)),
        "export_style": str(g.get("export_style") or "bi") if str(g.get("export_style") or "bi") in ("bi", "s", "t", "all", "ja") else "bi",
    }



def python_exe() -> Path:
    """返回项目内置解释器；源码运行退回当前解释器，EXE 运行则找系统 Python。"""
    ov = os.environ.get("KOESUB_PYTHON", "").strip().strip('"')
    if ov and Path(ov).exists():
        return Path(ov)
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
    ("正片：语音识别 + 精翻", "asr", "识别对白后本地翻译"),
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
EXPORT_STYLES = [
    ("双语（日文 + 中文）", "bi"),
    ("简体中文", "s"),
    ("繁体中文", "t"),
    ("只要日语原文", "ja"),
    ("都要（双语 / 简体 / 繁体 / 日语）", "all"),
]
EXPORT_SUFFIX = {"bi": "bi", "s": "zh-Hans", "t": "zh-Hant", "ja": "ja"}
FMTS = [("SRT", "srt"), ("ASS", "ass"), ("SRT + ASS", "srt,ass")]
MT_CHOICES = [
    ("Sakura-Galtransl-7B-v3.7（Vulkan）", "gal37vk"),
    ("GalTransl-v4-4B（更快 · Vulkan）", "gal4vk"),
    ("GalTransl-7B-v2.6（经典 · Vulkan）", "galvk"),
    ("Hy-MT3-7B（备选 · Vulkan）", "hymt7"),
]
OCR_MODES = [("对话 / 字幕轨道", "track"), ("整页识别（漫画 / 说明页）", "page")]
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
    """模型/运行时状态行：严格按当前有效目录（默认项目目录 init/models）里是否真的存在文件来判断。"""
    mr = effective_models_root()
    fr = effective_flowocr_runtime()
    exe = lambda name: name + ".exe" if IS_WIN else name  # noqa: E731
    rows = [
        dict(name="Sakura-Galtransl-7B-v3.7", tag="必装 · 翻译", path=mr / "mt" / "Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf"),
        dict(name="ffmpeg", tag="必装 · 运行时", path=mr / "runtime" / exe("ffmpeg")),
        dict(name="llama-server (Vulkan)", tag="必装 · 运行时", path=mr / "runtime" / "llamacpp-vk" / exe("llama-server")),
        dict(name="C2 Cohere 2.0", tag="语音 · 二选一（快）", path=mr / "asr" / "07.cohere-transcribe-2.0" / "model.safetensors"),
        dict(name="MOSS-Transcribe-Diarize-0.9B", tag="语音 · 二选一（免申请）", path=mr / "asr" / "01_MOSS" / "MOSS-Transcribe-Diarize-0.9B" / "model-00000-of-00001.safetensors"),
        dict(name="PP-OCRv6 det", tag="按需 · 硬字幕 OCR", path=fr / "models" / "PP-OCRv6_medium_det_onnx" / "inference.onnx"),
        dict(name="PP-OCRv6 rec", tag="按需 · 硬字幕 OCR", path=fr / "models" / "PP-OCRv6_medium_rec_onnx" / "inference.onnx"),
        dict(name="FlowOCR 运行环境", tag="按需 · 屏幕字 OCR", path=fr / "venv" / ("Scripts" if IS_WIN else "bin") / exe("python")),
    ]
    for row in rows:
        p = row["path"]
        try:
            ok = p.is_file() and p.stat().st_size > 0
        except Exception:
            ok = False
        row["ok"] = bool(ok)
    return rows


# 界面自动安装的任务（FlowOCR 运行环境也由界面安装；全部 6 个槽位仍指模型与运行时）
MANAGED_MODELS = ("Sakura-Galtransl-7B-v3.7", "ffmpeg", "llama-server (Vulkan)", "C2 Cohere 2.0",
                  "MOSS-Transcribe-Diarize-0.9B", "PP-OCRv6 det", "PP-OCRv6 rec", "FlowOCR 运行环境")


def missing_download_tasks() -> list[str]:
    """按检测结果列出需要下载的任务：runtime / sakura / c2 / ocr / flowocr。"""
    rows = {r["name"]: r["ok"] for r in model_status()}
    tasks = []
    if IS_WIN and not (rows.get("ffmpeg", False) and rows.get("llama-server (Vulkan)", False)):
        tasks.append("runtime")
    if not rows.get("Sakura-Galtransl-7B-v3.7", False):
        tasks.append("sakura")
    if not (rows.get("C2 Cohere 2.0", False) or rows.get("MOSS-Transcribe-Diarize-0.9B", False)):
        tasks.append("c2")
    if not (rows.get("PP-OCRv6 det", False) and rows.get("PP-OCRv6 rec", False)):
        tasks.append("ocr")          # 安装 OCR 模型时会一并补装 FlowOCR 运行环境
    elif not rows.get("FlowOCR 运行环境", False):
        tasks.append("flowocr")      # 模型在但环境缺了，单独补装
    return tasks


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
        text = "\n".join(x.strip() for x in lines[ti + 1:] if x.strip()).strip()
        text = re.sub(r"<[^>]+>", "", text).replace("\\N", "\n").replace("\\n", "\n")
        cues.append((_srt_time(m.group(1)), _srt_time(m.group(2)), text, None))
    return cues


def _ass_time(t: str) -> str:
    parts = t.strip().split(":")
    if len(parts) == 3:
        return f"{int(parts[0]):02d}:{parts[1]}:{parts[2]}"
    return t.strip()


def parse_ass_text(s: str) -> list[tuple[str, str, str, object]]:
    """解析 ASS Dialogue，保留双语双行（JA + 中文合并为一条）与 \\pos(x,y) 坐标。"""
    raw = []
    for line in s.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        raw_text = parts[9]
        pm = re.search(r"\\pos\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)", raw_text)
        pos = (int(round(float(pm.group(1)))), int(round(float(pm.group(2))))) if pm else None
        text = re.sub(r"\{[^}]*\}", "", raw_text)
        text = text.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ").strip()
        style = parts[3].strip()
        raw.append((_ass_time(parts[1]), _ass_time(parts[2]), text, pos, style))
    cues = []
    groups = {}
    order = []
    for st, en, text, pos, style in raw:
        if not text:
            continue
        key = (st, en)
        if key not in groups:
            groups[key] = {"lines": [], "positions": []}
            order.append(key)
        groups[key]["lines"].append((style, text))
        if pos is not None:
            groups[key]["positions"].append(pos)
    for key in order:
        g = groups[key]
        lines = g["lines"]
        positions = g["positions"]
        if positions:
            mx = int(round(sum(x for x, _y in positions) / float(len(positions))))
            my = int(round(sum(y for _x, y in positions) / float(len(positions))))
            merged_pos = (mx, my)
        else:
            merged_pos = None
        if len(lines) > 1:
            ja, zh = [], []
            for style, text in lines:
                st_l = style.lower()
                if st_l in ("ja", "jp") or "ja" in st_l or _KANA_RE.search(text):
                    ja.append(text)
                else:
                    zh.append(text)
            if not ja and not zh:
                txt = "\n".join(t for _s, t in lines)
            else:
                txt = "\n".join(ja + zh)
        else:
            txt = lines[0][1]
        cues.append((key[0], key[1], txt, merged_pos))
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


def pick_preferred_subtitle(cands):
    """优先双语字幕（非繁中）> SRT > ASS；同优先级取最新修改。"""
    def _key(p):
        try:
            nm = p.name.lower()
            is_bi = 1 if ("bilingual" in nm or "双语" in nm) else 0
            is_tw = 1 if ("繁" in p.name or ".zh-hant" in nm or "cht" in nm) else 0
            ext_rank = 2 if p.suffix.lower() == ".srt" else 1
            mt = p.stat().st_mtime
        except Exception:
            is_bi, is_tw, ext_rank, mt = 0, 0, 0, 0
        return (is_bi, 1 - is_tw, ext_rank, mt)
    return max(cands, key=_key)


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
    for i, c in enumerate(cues, 1):
        st, en, tx = c[0], c[1], c[2]
        a, b = _cue_times(st, en, fallback=float(i - 1))
        text = str(tx).replace("\r\n", "\n").replace("\r", "\n").strip()
        blocks.append(f"{i}\n{sec_to_srt(a)} --> {sec_to_srt(b)}\n{text}\n")
    return "\n".join(blocks)


# 双语字幕样式：日文小字 / 中文大字，字体、颜色、大小、间距、描边、阴影分别可调
SUB_STYLES = {
    "ja": {"font": "Microsoft YaHei", "size": 34, "color": "#FFE7A3", "outline": "#000000",
           "shadow": "#000000", "spacing": 1, "outline_w": 2, "shadow_w": 1, "bold": 0,
           "canvas_size": 11, "canvas_bold": False},
    "zh": {"font": "Microsoft YaHei", "size": 56, "color": "#FFFFFF", "outline": "#000000",
           "shadow": "#000000", "spacing": 2, "outline_w": 3, "shadow_w": 1.5, "bold": 0,
           "canvas_size": 15, "canvas_bold": True},
    "gap": 10,
}


def _ass_hex(color: str, alpha: int = 0) -> str:
    try:
        h = str(color).strip().lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return "&H%02X%02X%02X%02X" % (int(alpha) & 0xFF, b, g, r)
    except Exception:
        return "&H00000000"


def _ass_style_def(name: str, s: dict, margin_v: int = 48) -> str:
    return ("Style: %s,%s,%d,%s,&H000000FF,%s,%s,%d,0,0,0,100,100,%.1f,0,1,%.1f,%.1f,2,60,60,%d,1" % (
        name, s["font"], int(s["size"]), _ass_hex(s["color"]), _ass_hex(s["outline"]),
        _ass_hex(s["shadow"], 128), int(s.get("bold", 0)), float(s.get("spacing", 0)),
        float(s.get("outline_w", 2)), float(s.get("shadow_w", 1)), int(margin_v)))


def cues_to_ass(cues, hint: str | None = None) -> str:
    """导出 ASS：中日双语拆成两条独立 Dialogue（JA 小字在上一行 / Default 中文大字在下一行），
    各自样式独立字体/颜色/大小/间距/描边/阴影；拖动位置以块中心换算成两条 \\pos。"""
    ja_s = SUB_STYLES["ja"]
    zh_s = SUB_STYLES["zh"]
    gap = float(SUB_STYLES.get("gap", 10))
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
%s
%s

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" % (_ass_style_def("JA", ja_s, int(round(48 + float(zh_s["size"]) * 1.15 + gap))),
       _ass_style_def("Default", zh_s, 48))
    lines = [header.rstrip("\n")]

    def _pos_of(c):
        if len(c) > 3 and c[3]:
            try:
                return (max(0, min(1920, int(round(float(c[3][0]))))),
                        max(0, min(1080, int(round(float(c[3][1]))))))
            except Exception:
                return None
        return None

    def _fmt_text(t: str) -> str:
        return str(t).replace("\r\n", "\n").replace("\r", "\n").strip().replace("\n", r"\N")

    for i, c in enumerate(cues, 1):
        st, en, tx = c[0], c[1], c[2]
        raw = str(tx).strip()
        if hint == "zh":
            ja, zh = "", raw
        elif hint == "ja":
            ja, zh = raw, ""
        else:
            ja, zh = split_cue_languages(raw)
            if not ja and not zh:
                zh = raw
            if ja and zh and ja.strip() == zh.strip():
                zh = ""
        a, b = _cue_times(st, en, fallback=float(i - 1))
        t0, t1 = sec_to_ass(a), sec_to_ass(b)
        pos = _pos_of(c)
        if ja and zh:
            h_ja = float(ja_s["size"]) * 1.15
            h_zh = float(zh_s["size"]) * 1.15
            if pos:
                bx, by = pos
                y_ja = int(round(max(h_ja / 2.0 + 8.0, min(1080 - h_zh - gap - h_ja / 2.0 - 8.0, by - (h_zh + gap) / 2.0))))
                y_zh = int(round(max(h_zh / 2.0 + 8.0, min(1080 - h_zh / 2.0 - 8.0, by + (h_ja + gap) / 2.0))))
                ov_ja = "{\\an5\\pos(%d,%d)}" % (bx, y_ja)
                ov_zh = "{\\an5\\pos(%d,%d)}" % (bx, y_zh)
            else:
                # 没拖动过：靠 JA/Default 两个 Style 各自的 MarginV 自动上下分离，不写 \pos
                ov_ja = ov_zh = ""
            lines.append("Dialogue: 1,%s,%s,JA,,0,0,0,,%s%s" % (t0, t1, ov_ja, _fmt_text(ja)))
            lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s%s" % (t0, t1, ov_zh, _fmt_text(zh)))
        elif zh:
            ov = "{\\an5\\pos(%d,%d)}" % pos if pos else ""
            lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s%s" % (t0, t1, ov, _fmt_text(zh)))
        elif ja:
            bx, by = pos if pos else (960, 990)
            lines.append("Dialogue: 0,%s,%s,JA,,0,0,0,,{\\an5\\pos(%d,%d)}%s" % (t0, t1, bx, by, _fmt_text(ja)))
        else:
            lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (t0, t1, raw))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 导出字幕：分语言 / 简繁转换
_KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
_OPENCC_CACHE = {}


def _opencc_conv(*configs):
    """返回 opencc 转换函数（依次尝试配置名）；不可用时返回 None。"""
    key = tuple(configs)
    if key in _OPENCC_CACHE:
        return _OPENCC_CACHE[key]
    fn = None
    try:
        import opencc  # type: ignore
        for cfg in configs:
            try:
                cc = opencc.OpenCC(cfg)
                fn = cc.convert
                break
            except Exception:
                continue
    except Exception:
        fn = None
    _OPENCC_CACHE[key] = fn
    return fn


_JP_PUNCT = "。、！？…ー〜・「」『』（）()!?.,，；;：:　 "


def _split_line_jp_cn(s: str) -> tuple[str, str]:
    """单行文本拆分（日文 + 中文）。字幕解析后多行会用空格拼成一行，这里按假名边界拆开。"""
    s = str(s).strip()
    if not s:
        return "", ""
    if not _KANA_RE.search(s):
        return "", s  # 纯中文（或纯汉字）
    toks = s.split()
    if len(toks) > 1:
        ja_t, zh_t = [], []
        for tk in toks:
            if _KANA_RE.search(tk):
                if zh_t:  # 中文后又出现日文，放弃按空格拆
                    ja_t, zh_t = [], []
                    break
                ja_t.append(tk)
            else:
                (zh_t if ja_t else ja_t).append(tk)
        if ja_t and zh_t:
            return " ".join(ja_t), " ".join(zh_t)
    idx = [i for i, ch in enumerate(s) if _KANA_RE.match(ch)]
    j = idx[-1] + 1
    while j < len(s) and s[j] in _JP_PUNCT:
        j += 1
    ja, zh = s[:j].strip(), s[j:].strip()
    if ja and zh and not _KANA_RE.search(zh):
        return ja, zh
    return s, ""


def split_cue_languages(text: str) -> tuple[str, str]:
    """把一条字幕文本拆成（日语原文, 中文译文）。兼容多行与“日文 中文”同一行的写法。"""
    raw = str(text).replace("\r\n", "\n").replace("\r", "\n")
    raw = raw.replace("\\N", "\n") if "\\N" in raw and "\n" not in raw else raw
    lines = [ln.strip() for ln in raw.split("\n") if ln.strip()]
    if not lines:
        return "", ""
    ja_parts, zh_parts = [], []
    for ln in lines:
        ja, zh = _split_line_jp_cn(ln)
        if ja:
            ja_parts.append(ja)
        if zh:
            zh_parts.append(zh)
    return "\n".join(ja_parts), "\n".join(zh_parts)


def build_export_cues(cues, kind: str):
    """按导出类型生成新的 cue 列表。kind: bi 双语 / s 简体 / t 繁体 / ja 仅日语。"""
    conv_s = _opencc_conv("t2s") if kind == "s" else None
    conv_t = _opencc_conv("s2tw", "s2t", "t2tw") if kind == "t" else None
    out = []
    for c in cues:
        st, en, tx = c[0], c[1], c[2]
        pos = c[3] if len(c) > 3 else None
        ja, zh = split_cue_languages(tx)
        if kind == "bi":
            new = "\n".join(x for x in (ja, zh) if x) if (ja and zh) else (ja or zh or str(tx).strip())
        elif kind == "s":
            base = zh or ja
            new = conv_s(base) if (conv_s and zh) else base
        elif kind == "t":
            base = zh or ja
            new = conv_t(base) if (conv_t and zh) else base
        elif kind == "ja":
            new = ja or str(tx).strip()
        else:
            new = str(tx)
        out.append([st, en, new, pos])
    return out


def export_kinds(style: str) -> list[str]:
    return ["bi", "s", "t", "ja"] if style == "all" else [style]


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
# 下载组件：启动器/koesub_downloader.py（多连接动态分块 · 镜像加速 · MB/s 测速选源）
# ---------------------------------------------------------------------------
from koesub_downloader import (  # noqa: E402
    GH_ACCELERATORS, MODEL_SOURCES, SOURCE_NAMES,
    accelerated_urls as _accelerated_urls, cleanup_partials as _cleanup_partials,
    connections_for_size as _connections_for_size, download_file as _download_file,
    download_github as _download_github, download_segmented as _download_segmented,
    github_release_asset as _github_release_asset, hf_tree_files as _hf_tree_files,
    http_json as _http_json, measure_url_mbps as _measure_url_mbps, ms_tree_files as _ms_tree_files,
    order_sources as _order_sources, probe_download as _probe_download, probe_url_ms as _probe_url_ms,
    source_file_url as _source_file_url, source_tree_files as _source_tree_files,
    urlopen_retry as _urlopen,
)


def _emergency_restore_cursors():
    if IS_WIN:
        try:
            ctypes.windll.user32.SystemParametersInfoW(0x57, 0, None, 2)
        except Exception:
            pass




# ---------------------------------------------------------------------------
# 下载源：魔搭 ModelScope / HF-Mirror / HuggingFace 官方（自动测速选最快）
# ---------------------------------------------------------------------------
SOURCE_CHOICES = [
    ("自动：测速选最快", "auto"),
    ("魔搭 ModelScope（国内快）", "modelscope"),
    ("HF-Mirror（国内镜像）", "hf-mirror"),
    ("HuggingFace 官方", "huggingface"),
]
# ---------------------------------------------------------------------------
# 主窗口
# ---------------------------------------------------------------------------
THEMES = {
    "studio": dict(sidebar="#0f1011", hover="#202225", accent="#e0a03a", accent_dark="#c48625", bg="#151617",
                   card="#1e2022", border="#34373b", text="#f1f0ec", muted="#a9a69f", ok="#62bd84", bad="#e57373",
                   subtitle_bg="#08090a", subtitle_fg="#ffffff", soft="#26292c", toolbar="#101112", status="#0c0d0e",
                   button="#2b2e32", button_hover="#3a3e44", table_head="#24272a", selection="#4a3a22",
                   accent_soft="#322817", danger_bg="#42262a", sidebar_fg="#d3d1ca", sidebar_muted="#85827b",
                   on_accent="#17130b"),
    "white": dict(sidebar="#f7f8fa", hover="#e8ecf2", accent="#2f6fdb", accent_dark="#1f5bc4", bg="#ffffff",
                  card="#ffffff", border="#d5dae2", text="#161b22", muted="#667085", ok="#15803d", bad="#c92a2a",
                  subtitle_bg="#101418", subtitle_fg="#ffffff", soft="#f3f5f8", toolbar="#ffffff", status="#f0f2f5",
                  button="#edf0f4", button_hover="#dfe4eb", table_head="#f2f4f7", selection="#cfe0fb",
                  accent_soft="#e3edfb", danger_bg="#fdecec", sidebar_fg="#242c37", sidebar_muted="#7a8695",
                  on_accent="#ffffff"),
    "light": dict(sidebar="#1d232d", hover="#2b3442", accent="#2563eb", accent_dark="#1d4ed8", bg="#f1f3f6",
                  card="#ffffff", border="#d8dee8", text="#111827", muted="#5f6b7c", ok="#15803d", bad="#c92a2a",
                  subtitle_bg="#0f172a", subtitle_fg="#ffffff", soft="#f6f8fb", toolbar="#ffffff", status="#e9edf3",
                  button="#e6ebf2", button_hover="#d8e0ea", table_head="#eef1f6", selection="#d5e4fb",
                  accent_soft="#e2ecfc", danger_bg="#fde8e8", sidebar_fg="#c9d1dc", sidebar_muted="#7b8798",
                  on_accent="#ffffff"),
    "dark": dict(sidebar="#0c1017", hover="#1b2330", accent="#4b93ff", accent_dark="#3377e0", bg="#11151c",
                 card="#191f29", border="#2b3442", text="#edf1f7", muted="#8e9aab", ok="#56c27d", bad="#ee6b73",
                 subtitle_bg="#05070a", subtitle_fg="#ffffff", soft="#212936", toolbar="#0f131a", status="#0b0f15",
                 button="#252e3c", button_hover="#323d4e", table_head="#202836", selection="#274a78",
                 accent_soft="#1b3254", danger_bg="#3b2227", sidebar_fg="#c4cddb", sidebar_muted="#687487",
                 on_accent="#ffffff"),
    "sakura": dict(sidebar="#3b1f2b", hover="#5b2c3e", accent="#c92a6d", accent_dark="#a91f59", bg="#fbf4f7",
                   card="#ffffff", border="#eccbd9", text="#32101f", muted="#8a6173", ok="#157f4b", bad="#c92a2a",
                   subtitle_bg="#3b0a1f", subtitle_fg="#fff1f6", soft="#f9edf3", toolbar="#fff9fb", status="#f2e4eb",
                   button="#f6e2ec", button_hover="#efd3e1", table_head="#f6e6ee", selection="#f3c9dc",
                   accent_soft="#fbe0ec", danger_bg="#fde8e8", sidebar_fg="#ead6df", sidebar_muted="#b58b9e",
                   on_accent="#ffffff"),
    "violet": dict(sidebar="#201d40", hover="#302b5c", accent="#6d4bd8", accent_dark="#5837be", bg="#f5f3fb",
                   card="#ffffff", border="#dcd5ef", text="#1c1738", muted="#685f86", ok="#157f4b", bad="#c92a2a",
                   subtitle_bg="#1e1b4b", subtitle_fg="#f5f3ff", soft="#f1eefb", toolbar="#fbfaff", status="#e9e5f6",
                   button="#e8e3f7", button_hover="#dcd5f1", table_head="#eeeaf9", selection="#d8cdf7",
                   accent_soft="#e8e0fb", danger_bg="#fde8e8", sidebar_fg="#d6d0eb", sidebar_muted="#938bb2",
                   on_accent="#ffffff"),
    "forest": dict(sidebar="#123128", hover="#1e4639", accent="#0f8a5f", accent_dark="#0a6f4b", bg="#f2f8f5",
                   card="#ffffff", border="#cfe4d9", text="#0f2b21", muted="#587568", ok="#157f4b", bad="#c92a2a",
                   subtitle_bg="#0f2e22", subtitle_fg="#ecfdf5", soft="#ebf5f0", toolbar="#fbfefc", status="#e2efe8",
                   button="#dfeee6", button_hover="#cfe4d8", table_head="#e8f3ed", selection="#c3e5d4",
                   accent_soft="#d9f0e4", danger_bg="#fde8e8", sidebar_fg="#cfe2d9", sidebar_muted="#7e9e90",
                   on_accent="#ffffff"),
    "amber": dict(sidebar="#2d1d10", hover="#452d19", accent="#c46a0a", accent_dark="#a15506", bg="#fbf7ee",
                  card="#ffffff", border="#e8dcc2", text="#2b1b0d", muted="#82694f", ok="#157f4b", bad="#c92a2a",
                  subtitle_bg="#2d1b0e", subtitle_fg="#fffbeb", soft="#f8f1e2", toolbar="#fffdf8", status="#f2e9d7",
                  button="#f1e4cb", button_hover="#e7d5b4", table_head="#f6edda", selection="#edd3a5",
                  accent_soft="#f8e7c8", danger_bg="#fde8e8", sidebar_fg="#e6d3bd", sidebar_muted="#a48a6e",
                  on_accent="#ffffff"),
}
THEME_CHOICES = [
    ("Studio 专业深色", "studio"),
    ("纯白 White", "white"),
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
                       "C_DANGER_BG", "C_SIDEBAR_FG", "C_SIDEBAR_MUTED", "C_ON_ACCENT"]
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
    globals()["C_ON_ACCENT"] = t.get("on_accent", "#17130b")   # 强调色按钮上的文字色（金底深字 / 蓝底白字）


class NiceCheck(tk.Frame):
    """自绘复选框 / 单选框：深色方框 + 金色勾（选中一眼可辨）。
    原生 Tk Checkbutton 在 Windows 上用 selectcolor 填满整个指示块（未选中也是金色），
    根本看不出是否勾选——这里用 Canvas 画：未选=暗底灰框，选中=金底深色勾。"""

    _IGNORED = {"activebackground", "activeforeground", "selectcolor", "anchor", "indicatoron", "wraplength",
                "disabledforeground", "relief", "overrelief", "offrelief", "takefocus", "highlightthickness", "bd"}

    def __init__(self, master, text="", variable=None, value=None, radio=False, bg=None, fg=None,
                 font=None, command=None, state="normal", **kw):
        for _k in list(kw):
            if _k in self._IGNORED:
                kw.pop(_k, None)
        bg = bg or master.cget("bg")
        super().__init__(master, bg=bg, **kw)
        self.variable = variable
        self.value = value
        self._radio = radio
        self._command = command
        self._state = "normal"
        self._text = text
        self._base_fg = fg or C_TEXT
        self._font = font or F(9)
        self._bg = bg
        self._hover = False
        box = S(18)
        self.cv = tk.Canvas(self, width=18, height=18, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self.cv.pack(side="left")
        self.lbl = tk.Label(self, text=text, bg=bg, fg=self._base_fg, font=self._font, cursor="hand2")
        self.lbl.pack(side="left", padx=(6, 0))
        for w in (self.cv, self.lbl):
            w.bind("<Button-1>", self._on_click)
            w.bind("<Enter>", lambda e: self._set_hover(True))
            w.bind("<Leave>", lambda e: self._set_hover(False))
        if self.variable is not None:
            try:
                self.variable.trace_add("write", lambda *a: self._redraw())
            except Exception:
                pass
        if state == "disabled":
            self._state = "disabled"
        self._redraw()

    def _is_on(self) -> bool:
        if self.variable is None:
            return False
        try:
            v = self.variable.get()
        except Exception:
            return False
        if self._radio:
            return str(v) == str(self.value)
        return bool(v)

    def _set_hover(self, on: bool):
        self._hover = on
        self._redraw()

    def _on_click(self, _ev=None):
        if self._state == "disabled":
            return
        if self.variable is not None:
            if self._radio:
                self.variable.set(self.value)
            else:
                self.variable.set(not bool(self.variable.get()))
        if callable(self._command):
            try:
                self._command()
            except Exception:
                pass
        self._redraw()

    def _redraw(self):
        cv = self.cv
        try:
            cv.delete("all")
            box = S(18)
            pad = max(1, S(1))
            on = self._is_on()
            dis = self._state == "disabled"
            acc, txt, mut, card, soft = C_ACCENT, C_TEXT, C_MUTED, C_CARD, C_SOFT
            if dis:
                outline, fill = C_BORDER, soft
            elif on:
                outline, fill = acc, acc
            else:
                outline, fill = (acc if self._hover else mut), card
            w = max(1, S(2))
            if self._radio:
                cv.create_oval(pad + 1, pad + 1, box - pad - 1, box - pad - 1, fill=fill, outline=outline, width=w)
                if on and not dis:
                    r = box * 0.24
                    cx = cy = box / 2.0
                    cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#1b1409", outline="")
            else:
                rr = S(3)
                x0, y0, x1, y1 = pad + 1, pad + 1, box - pad - 1, box - pad - 1
                pts = [x0 + rr, y0, x1 - rr, y0, x1, y0, x1, y0 + rr, x1, y1 - rr, x1, y1,
                       x1 - rr, y1, x0 + rr, y1, x0, y1, x0, y1 - rr, x0, y0 + rr, x0, y0]
                cv.create_polygon(pts, smooth=True, splinesteps=8, fill=fill, outline=outline, width=w)
                if on and not dis:
                    cv.create_line(box * 0.26, box * 0.52, box * 0.44, box * 0.69, box * 0.76, box * 0.31,
                                   fill="#1b1409", width=max(2, S(2.4)), capstyle="round", joinstyle="round")
            fg = (mut if dis else (C_ACCENT if (self._radio or not on) and False else self._base_fg))
            self.lbl.configure(text=self._text, fg=fg, cursor=("arrow" if dis else "hand2"))
        except Exception:
            pass

    def configure(self, **kw):
        for k in ("text", "state", "fg", "bg", "font", "command", "variable", "value", "radio"):
            if k in kw:
                if k == "text":
                    self._text = kw[k]
                elif k == "state":
                    self._state = kw[k]
                elif k == "fg":
                    self._base_fg = kw[k]
                elif k == "bg":
                    self._bg = kw[k]
                    try:
                        super().configure(bg=kw[k])
                        self.cv.configure(bg=kw[k])
                    except Exception:
                        pass
                elif k == "font":
                    self._font = kw[k]
                else:
                    setattr(self, {"command": "_command", "variable": "variable", "value": "value", "radio": "_radio"}[k], kw[k])
        rest = {k: v for k, v in kw.items() if k not in ("text", "state", "fg", "bg", "font", "command", "variable", "value", "radio")}
        if rest:
            try:
                super().configure(**rest)
            except Exception:
                pass
        self._redraw()

    config = configure

    def cget(self, key):
        if key == "state":
            return self._state
        if key == "text":
            return self._text
        return super().cget(key)

    def invoke(self):
        self._on_click()


def NiceRadio(master, text="", variable=None, value=None, **kw):
    return NiceCheck(master, text=text, variable=variable, value=value, radio=True, **kw)


class KoeSubGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        global UI_SCALE
        try:
            dpi_scale = max(1.0, float(self.winfo_fpixels("1i")) / 96.0)
        except Exception:
            dpi_scale = 1.0
        try:
            sw, sh = int(self.winfo_screenwidth()), int(self.winfo_screenheight())
        except Exception:
            sw, sh = 1920, 1080
        # 取系统 DPI 缩放与屏幕可容纳缩放中的较小值，任何分辨率/缩放下都完整显示
        fit_w = max(0.5, (sw - 40) / 1360.0)
        fit_h = max(0.5, (sh - 120) / 860.0)
        UI_SCALE = max(0.55, min(dpi_scale, fit_w, fit_h))
        _sc = os.environ.get("KOESUB_TK_SCALING", "").strip()
        if _sc:
            try:
                UI_SCALE = max(0.5, float(_sc))
            except Exception:
                pass
        try:
            self.tk.call("tk", "scaling", 1.3333333 * UI_SCALE)
        except Exception:
            pass
        load_gui_prefs()
        if i18n is not None:
            i18n.set_language(GUI_PREFS.get("language", "zh-CN"))
        apply_theme(GUI_PREFS.get("theme", "studio"))
        self._cursor_active = False
        self._cursor_cur = self._find_asset("docs/images/koesub_cursor.cur")
        self.title("KoeSub · " + i18("字幕识别与翻译工作台"))
        try:
            sw, sh = int(self.winfo_screenwidth()), int(self.winfo_screenheight())
        except Exception:
            sw, sh = 1920, 1080
        _w, _h = min(int(1360 * UI_SCALE), sw), min(int(860 * UI_SCALE), sh)
        _x = max(0, (sw - _w) // 2)
        _y = max(0, (sh - _h) // 2 - S(8))
        self.geometry(f"{_w}x{_h}+{_x}+{_y}")
        self.minsize(min(S(1120), _w), min(S(720), _h))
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
        self._live_cues: list[list] = []
        self._live_log_cues: list[list] = []
        self._live_file_cues: list[list] = []
        self._live_sig = None
        self._live_seen: set = set()
        self._live_after: str | None = None
        self._live_watchdog = False
        self._undo_stack: list = []
        self._redo_stack: list = []
        self._photo_refs: list = []
        self._icon_refs: dict = {}
        self._avatar_cache: dict = {}
        self._pet = None
        self._pet_state = "idle"
        self._side_avatar_label = None
        self._side_visible = bool(GUI_PREFS.get("sidebar_visible", True))
        self._sidebar_user_visible = self._side_visible
        self._sash_save_after = None
        self.current_file: Path | None = None
        self._dirty = False
        self.pages: dict[str, tk.Frame] = {}
        self.nav_buttons: dict[str, tk.Button] = {}
        self.page_meta: dict[str, tuple[str, str]] = {
            "generate": ("生成字幕", ""),
            "preview": ("预览 · 时间轴 · 校对导出", ""),
            "models": ("模型管理", ""),
            "log": ("运行日志", ""),
            "appearance": ("外观与布局", ""),
            "about": ("关于 KoeSub", ""),
        }
        self.dl_busy = False
        self.dl_stop: threading.Event | None = None
        self.dl_start_buttons: list[tk.Widget] = []
        self._pending_theme: str | None = None
        self._status_traced = False
        self._build_all_ui(start_page="generate", trace_status=True)
        self._poll_after = self.after(100, self._poll)

    def _build_all_ui(self, start_page: str = "generate", trace_status: bool = False):
        """按当前 C_* 调色板搭建整套界面；首次启动与原地切换主题共用同一入口。"""
        self.configure(bg=C_BG)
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
        if trace_status and hasattr(self, "var_status") and not self._status_traced:
            self.var_status.trace_add("write", lambda *_: self._mirror_status())
            self._status_traced = True
        self._apply_language(self)
        self.show_page(start_page)
        self._refresh_model_status()
        if not getattr(self, "_cursor_active", False):
            self._setup_cursor()
        if getattr(self, "_pet", None) is None:
            self._setup_pet()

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
    def _cursor_tk_spec(self):
        """把金色光标复制到纯英文临时路径，返回 Tk 可用的 @光标 描述。"""
        if not self._cursor_cur:
            return ""
        try:
            import tempfile, shutil
            dst = Path(tempfile.gettempdir()) / "koesub_cursor.cur"
            src_m = self._cursor_cur.stat().st_mtime
            if not dst.exists() or dst.stat().st_mtime != src_m:
                shutil.copyfile(self._cursor_cur, dst)
                try:
                    os.utime(dst, (src_m, src_m))
                except Exception:
                    pass
            return "@" + str(dst).replace("\\", "/")
        except Exception:
            return ""

    def _setup_cursor(self):
        """只给 Tk 控件设置光标，不调用 SetSystemCursor；按钮/下拉等统一显示手型。"""
        self._cursor_spec = ""
        if IS_WIN and GUI_PREFS.get("custom_cursor", True) and self._cursor_cur:
            self._cursor_spec = self._cursor_tk_spec()
        try:
            self.option_add("*Listbox.cursor", "hand2")
        except Exception:
            pass
        self._apply_custom_cursors()

    def _apply_custom_cursors(self):
        enabled = bool(IS_WIN and GUI_PREFS.get("custom_cursor", True) and self._cursor_spec)
        base = self._cursor_spec if enabled else ""
        try:
            self.configure(cursor=base)
        except Exception:
            pass
        hand_types = {"Button", "TButton", "TCombobox", "Combobox", "TCheckbutton", "TRadiobutton",
                      "Treeview", "Listbox", "TScale", "Scale", "TSpinbox", "Spinbox"}
        skip_types = {"Entry", "TEntry", "Text"}
        popdowns = []

        def visit(w):
            try:
                cls = w.winfo_class()
            except Exception:
                return
            try:
                if cls in hand_types:
                    w.configure(cursor="hand2")
                elif cls in skip_types:
                    pass
                else:
                    cur = str(w.cget("cursor") or "")
                    if cur in ("", "arrow", "left_ptr"):
                        w.configure(cursor=base)
                if cls in ("TCombobox", "Combobox"):
                    popdowns.append(w)
            except Exception:
                pass
            try:
                for ch in w.winfo_children():
                    visit(ch)
            except Exception:
                pass

        visit(self)
        # 下拉列表在首次弹出时由 Tk 创建，提前给它手型光标
        for cb in popdowns:
            try:
                pop = str(self.tk.call("ttk::combobox::PopdownWindow", cb))
                for rel in (".f.l",):
                    try:
                        self.tk.call(pop + rel, "configure", "-cursor", "hand2")
                    except Exception:
                        pass
                # 递归设置弹出窗内所有 Listbox
                def walk_tk(path):
                    try:
                        kids = self.tk.splitlist(self.tk.call("winfo", "children", path))
                    except Exception:
                        kids = ()
                    for k in kids:
                        k = str(k)
                        try:
                            if str(self.tk.call("winfo", "class", k)) == "Listbox":
                                self.tk.call(k, "configure", "-cursor", "hand2")
                        except Exception:
                            pass
                        walk_tk(k)
                walk_tk(pop)
            except Exception:
                pass

    def _restore_cursor_system(self):
        """兼容旧调用：不再改系统光标，系统与手型光标始终正常。"""
        return

    # ------------------------------------------------------------------ desktop pet
    def _pet_asset(self, state: str):
        alias = {"sleep": "idle", "pat": "happy", "drag": "idle", "dizzy": "idle"}
        for st in (state, alias.get(state, "idle")):
            p = self._find_asset(f"docs/images/pet_{st}.png")
            if p:
                return p
        return self._find_asset("docs/images/pet_idle.png") or self._find_asset("docs/images/mascot_chibi.png")

    def _avatar_photo(self, state: str, size: int = 46):
        key = ("avatar", state, size)
        if key in self._avatar_cache:
            return self._avatar_cache[key]
        p = self._pet_asset(state)
        if not p:
            return None
        try:
            from PIL import Image, ImageTk
            px = max(1, S(size))
            im = Image.open(p).convert("RGBA").resize((px, px), Image.LANCZOS)
            ph = ImageTk.PhotoImage(im)
            self._avatar_cache[key] = ph
            return ph
        except Exception:
            return None

    def _setup_pet(self):
        if PetController is None:
            self._pet = None
            return
        try:
            self._pet = PetController(
                self, (RES, BASE), GUI_PREFS,
                save_cb=self._save_pet_prefs,
                scale_fn=S, font_fn=F,
                theme={"card": C_CARD, "text": C_TEXT, "accent": C_ACCENT},
                open_main=self._pet_open_main,
                hide=self._hide_pet_setting,
                quit_app=self._on_close,
            )
        except Exception as _pet_exc:
            self._pet = None
            self._pet_err = repr(_pet_exc)
            return
        if i18n is not None and hasattr(self._pet, "set_translate"):
            try:
                self._pet.set_translate(i18n.tr)
            except Exception:
                pass
        if GUI_PREFS.get("desktop_pet", True):
            self._pet.show()
        self._set_pet_state("idle", force=True)

    def _pet_notify(self, event: str):
        """操作事件 → 桌宠表情 / 音效 / 气泡。"""
        pet = getattr(self, "_pet", None)
        if pet is None:
            return
        try:
            pet.notify(event)
        except Exception:
            pass

    def _set_pet_state(self, state: str, force: bool = False, reset_after: int = 0):
        if state not in ("idle", "happy", "sad", "work", "sleep", "pat"):
            state = "idle"
        self._pet_state = state
        # 侧边栏头像同步表情
        ph_small = self._avatar_photo(state, 46)
        if ph_small is not None and getattr(self, "_side_avatar_label", None) is not None:
            try:
                if self._side_avatar_label.winfo_exists():
                    self._side_avatar_label.configure(image=ph_small)
                    self._side_avatar_label.image = ph_small
            except Exception:
                pass
        pet = getattr(self, "_pet", None)
        if pet is not None:
            try:
                pet.set_state(state, reset_after=reset_after or 0, force=force)
            except Exception:
                pass

    def _show_pet(self):
        pet = getattr(self, "_pet", None)
        if pet is not None:
            try:
                pet.show()
            except Exception:
                pass

    def _pet_open_main(self):
        try:
            self.deiconify()
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def _save_pet_prefs(self):
        try:
            cfg = read_config()
            g = cfg.setdefault("gui", {})
            g["pet_x"] = GUI_PREFS.get("pet_x")
            g["pet_y"] = GUI_PREFS.get("pet_y")
            g["pet_scale"] = GUI_PREFS.get("pet_scale", "m")
            g["pet_walk"] = bool(GUI_PREFS.get("pet_walk", True))
            g["pet_sound"] = bool(GUI_PREFS.get("pet_sound", True))
            save_config(cfg)
        except Exception:
            pass

    def _destroy_pet(self):
        pet = getattr(self, "_pet", None)
        if pet is not None:
            try:
                pet.destroy()
            except Exception:
                pass

    def _hide_pet_setting(self):
        self._destroy_pet()
        GUI_PREFS["desktop_pet"] = False
        try:
            cfg = read_config()
            cfg.setdefault("gui", {})["desktop_pet"] = False
            save_config(cfg)
        except Exception:
            pass
        try:
            if hasattr(self, "var_desktop_pet"):
                self.var_desktop_pet.set(False)
        except Exception:
            pass
        try:
            self.var_status.set("桌面萌宠已隐藏（可在「外观与布局」重新开启）")
        except Exception:
            pass

    def _apply_pet_prefs(self, enabled: bool):
        GUI_PREFS["desktop_pet"] = bool(enabled)
        if enabled:
            self._show_pet()
            self._set_pet_state("idle", force=True)
        else:
            self._destroy_pet()

    def _on_close(self):
        self._destroy_pet()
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
            self._destroy_pet()
        except Exception:
            pass
        try:
            self._restore_cursor_system()
        except Exception:
            pass
        for _attr in ("_poll_after", "_cursor_poll_after", "_play_after", "_live_after", "_pet_reset_after"):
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
        style.configure("Treeview", font=F(9), rowheight=S(28), background=C_CARD, fieldbackground=C_CARD,
                        foreground=C_TEXT, bordercolor=C_BORDER, lightcolor=C_CARD, darkcolor=C_CARD, borderwidth=0)
        style.map("Treeview", background=[("selected", C_SELECT)], foreground=[("selected", C_TEXT)])
        style.configure("Treeview.Heading", font=F(9, True), background=C_TABLE_HEAD, foreground=C_MUTED,
                        relief="flat", padding=(6, 5), bordercolor=C_BORDER)
        style.map("Treeview.Heading", background=[("active", C_BUTTON_HOVER)])
        style.configure("Horizontal.TProgressbar", troughcolor=C_SOFT, background=C_ACCENT, thickness=S(6),
                        bordercolor=C_BORDER, lightcolor=C_ACCENT, darkcolor=C_ACCENT)
        style.configure("Vertical.TScrollbar", background=C_BUTTON, troughcolor=C_BG, bordercolor=C_BG,
                        arrowcolor=C_MUTED, width=10)
        style.map("Vertical.TScrollbar", background=[("active", C_BUTTON_HOVER)])
        style.configure("Horizontal.TScrollbar", background=C_BUTTON, troughcolor=C_BG, bordercolor=C_BG,
                        arrowcolor=C_MUTED)
        style.configure("TSeparator", background=C_BORDER)

    def _button(self, parent, text, command, kind="secondary", **kw):
        colors = {
            "primary": (C_ACCENT, C_ON_ACCENT, C_ACCENT_DARK, C_ACCENT),
            "secondary": (C_BUTTON, C_TEXT, C_BUTTON_HOVER, C_BORDER),
            "ghost": (parent.cget("bg") if "bg" not in kw else kw["bg"], C_MUTED, C_BUTTON_HOVER, C_BG),
            "danger": (C_DANGER_BG, C_BAD, C_BAD, C_DANGER_BG),
        }
        bg, fg, active, border = colors.get(kind, colors["secondary"])
        kw.pop("bg", None)
        padx = kw.pop("padx", 14)
        pady = kw.pop("pady", 6)
        return tk.Button(
            parent, text=text, command=command, bg=bg, fg=fg, activebackground=active, activeforeground=fg,
            relief="flat", bd=0, highlightthickness=1 if border else 0,
            highlightbackground=border, highlightcolor=border, padx=padx, pady=pady, font=F(9, kind == "primary"),
            anchor="center", justify="center", cursor="hand2", takefocus=0, **kw,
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
            im.thumbnail((max(1, S(box_w)), max(1, S(box_h))), Image.LANCZOS)
            ph = ImageTk.PhotoImage(im)
            self._photo_refs.append(ph)
            return ph
        except Exception:
            return self._load_photo(name, subsample=max(1, int(256 / max(32, box_w))))

    # ------------------------------------------------------------------ menu
    def _build_menu(self):
        old = getattr(self, "_menubar", None)
        if old is not None:
            try:
                old.destroy()
            except Exception:
                pass
        menubar = tk.Menu(self, tearoff=0)
        self._menubar = menubar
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
        self._i18n_menu(menubar)

    def _bind_shortcuts(self):
        def typing():
            try:
                w = self.focus_get()
                if isinstance(w, (tk.Entry, tk.Text, ttk.Combobox)):
                    return True
                return bool(w is not None and str(w.winfo_class()) in ("Entry", "TEntry", "Text", "TCombobox"))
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
        for acc, fn in [("<space>", self._toggle_play),
                        ("<Left>", lambda: self._seek_step(-1.0)), ("<Right>", lambda: self._seek_step(1.0)),
                        ("<Up>", self._prev_cue), ("<Down>", self._next_cue),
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

        # 点击非输入控件时把键盘焦点交还主窗口，避免焦点停留在输入框/表格上导致
        # Space、方向键等预览快捷键被输入框或 Treeview 的类绑定吞掉。
        def _claim_focus(event):
            try:
                w = event.widget
                if isinstance(w, (tk.Entry, tk.Text, ttk.Combobox)):
                    return
                if str(w.winfo_class()) in ("Entry", "TEntry", "Text", "TCombobox", "Spinbox", "TSpinbox"):
                    return
                self.focus_set()
            except Exception:
                pass
        self.bind_all("<Button-1>", _claim_focus, add="+")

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
        self._apply_theme_live(nxt)

    # ------------------------------------------------------------ 主题即时切换
    def _save_theme_pref(self, key: str):
        try:
            cfg = read_config()
            cfg.setdefault("gui", {})["theme"] = key
            save_config(cfg)
        except Exception:
            pass

    def _on_theme_selected(self):
        """外观页主题下拉：选中即应用（原地重建界面）并写入 config.json。"""
        label = self.var_theme_label.get()
        key = dict(THEME_CHOICES).get(label, "studio")
        self._apply_theme_live(key)
        self._update_theme_swatches()

    def _apply_theme_live(self, key: str):
        if key not in THEMES:
            key = "studio"
        GUI_PREFS["theme"] = key
        self._save_theme_pref(key)
        task_running = (self.proc is not None and self.proc.poll() is None)
        if task_running or getattr(self, "dl_busy", False):
            # 有任务在运行时延后到任务结束（_poll 中）自动重建，避免打断进度显示
            self._pending_theme = key
            try:
                self.var_status.set("主题已保存，任务结束后自动应用")
            except Exception:
                pass
            return
        self._rebuild_ui_for_theme(key)

    def _rebuild_ui_for_theme(self, key: str):
        """不重启进程：记住所有 Tk 变量与日志内容 → 拆掉全部控件 → 按新调色板重建 → 回填。"""
        cur_page = getattr(self, "_current_page", "generate")
        saved_vars: dict[str, object] = {}
        for name, val in list(self.__dict__.items()):
            if isinstance(val, tk.Variable):
                try:
                    saved_vars[name] = val.get()
                except Exception:
                    pass
        log_text = dl_log_text = ""
        try:
            if hasattr(self, "log") and self.log.winfo_exists():
                log_text = self.log.get("1.0", "end-1c")
        except Exception:
            pass
        try:
            if hasattr(self, "dl_log") and self.dl_log.winfo_exists():
                dl_log_text = self.dl_log.get("1.0", "end-1c")
        except Exception:
            pass
        try:
            saved_dl_pb = float(self.dl_pb["value"])
        except Exception:
            saved_dl_pb = 0.0
        try:
            self._pause()
        except Exception:
            pass
        for _attr in ("_play_after", "_live_after"):
            _aid = getattr(self, _attr, None)
            if _aid:
                try:
                    self.after_cancel(_aid)
                except Exception:
                    pass
                setattr(self, _attr, None)
        try:
            self._destroy_pet()
        except Exception:
            pass
        self._pet = None
        self._pending_theme = None
        # 解除旧控件引用（重建时由各 _build_* 重新赋值）
        self.pages = {}
        self.nav_buttons = {}
        self.nav_marks = {}
        self.tb_nav_buttons = {}
        self._tree_map = {}
        self._avatar_cache = {}
        self._icon_refs = {}
        self._photo_refs = []
        self._side_avatar = None
        self._side_avatar_label = None
        self._layout_btn = None
        self._video_photo_item = None
        self._video_photo = None
        self._video_item_size = (0, 0)
        self._tl_playhead = None
        self._wave_peaks = []
        self._preview_loaded_path = None
        self._preview_selected = None
        self._preview_split_applied = False
        for w in self.winfo_children():
            try:
                w.destroy()
            except Exception:
                pass
        try:
            self.configure(menu="")
        except Exception:
            pass
        self._menubar = None
        apply_theme(key)
        self._cursor_active = False
        self._current_page = "generate"
        self._build_all_ui(start_page="generate")
        # 回填 Tk 变量（新控件绑定同名变量，set 即恢复）
        for name, v in saved_vars.items():
            try:
                var = getattr(self, name, None)
                if isinstance(var, tk.Variable):
                    var.set(v)
            except Exception:
                pass
        try:
            self.var_theme_label.set(i18(next((lab for lab, k in THEME_CHOICES if k == key), THEME_CHOICES[0][0])))
        except Exception:
            pass
        try:
            self._mode_changed()
        except Exception:
            pass
        try:
            if log_text:
                self.log.insert("end", log_text)
                self.log.see("end")
        except Exception:
            pass
        try:
            if dl_log_text:
                self.dl_log.insert("end", dl_log_text)
                self.dl_log.see("end")
            if saved_dl_pb:
                self.dl_pb["value"] = saved_dl_pb
        except Exception:
            pass
        self.show_page(cur_page if cur_page in self.pages else "generate")
        if cur_page == "appearance":
            self._update_theme_swatches()
        self._mirror_status()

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

        # ---- 顶部工具栏：页面标签 + 快捷操作 ----
        tb = tk.Frame(self, bg=C_TOOLBAR, height=48)
        tb.grid(row=0, column=0, sticky="ew")
        tb.grid_propagate(False)
        tk.Frame(tb, bg=C_BORDER, height=1).pack(side="bottom", fill="x")
        tk.Label(tb, text="KOESUB", bg=C_TOOLBAR, fg=C_TEXT, font=F(11, True)).pack(side="left", padx=(14, 4))
        tk.Label(tb, text="STUDIO", bg=C_TOOLBAR, fg=C_ACCENT, font=F(8, True)).pack(side="left", padx=(0, 12))
        tk.Frame(tb, bg=C_BORDER, width=1, height=22).pack(side="left", padx=(0, 8))
        self.tb_nav_buttons = {}

        def tb_btn(text, fn, primary=False, icon=None, nav_key=None):
            bg = C_ACCENT if primary else C_TOOLBAR
            fg = C_ON_ACCENT if primary else C_TEXT
            abg = C_ACCENT_DARK if primary else C_BUTTON_HOVER
            img = self._icon(icon, fg, 15) if icon else None
            b = tk.Button(tb, text=text, command=fn, bg=bg, fg=fg, activebackground=abg,
                          activeforeground=C_ON_ACCENT if primary else C_TEXT,
                          image=img, compound="left" if img else "none", relief="flat", bd=0, highlightthickness=0,
                          padx=9, pady=4, font=F(9, primary), cursor="hand2", takefocus=0,
                          anchor="center", justify="center")
            if img:
                b.image = img
            b.pack(side="left", padx=1, pady=5)
            if nav_key:
                self.tb_nav_buttons[nav_key] = b
            return b

        tb_btn("生成字幕", lambda: self.show_page("generate"), icon="play", nav_key="generate")
        tb_btn("预览校对", lambda: self.show_page("preview"), icon="preview", nav_key="preview")
        tb_btn("模型管理", lambda: self.show_page("models"), icon="models", nav_key="models")
        tk.Frame(tb, bg=C_BORDER, width=1, height=22).pack(side="left", padx=8)
        self.tb_run = tb_btn("开始生成", self._run, primary=True, icon="play")
        tb_btn("打开视频", self._pick_preview_video, icon="video")
        tb_btn("导出 SRT", lambda: (self.show_page("preview"), self._export_subtitle("srt")), icon="export")
        tb_btn("导出 ASS", lambda: (self.show_page("preview"), self._export_subtitle("ass")), icon="export")
        tk.Frame(tb, bg=C_BORDER, width=1, height=22).pack(side="left", padx=8)
        self.tb_undo = tb_btn("", self._undo, icon="undo")
        self.tb_redo = tb_btn("", self._redo, icon="redo")
        tk.Frame(tb, bg=C_BORDER, width=1, height=22).pack(side="left", padx=8)
        self._layout_btn = tb_btn("布局", lambda: self._show_layout_menu(self._layout_btn), icon="layout")

        self.pill_model = tk.Label(tb, text="", bg=C_ACCENT_SOFT, fg=C_ACCENT, font=F(8, True),
                                   padx=9, pady=3, highlightbackground=C_ACCENT, highlightthickness=1, cursor="hand2")
        self.pill_model.pack(side="right", padx=(6, 14), pady=8)
        self.pill_model.bind("<Button-1>", lambda e: self.show_page("models"))

        # ---- 界面语言切换（工具栏右侧，原生语言名，不随翻译变化） ----
        self.var_language = tk.StringVar(value=(i18n.language_label(GUI_PREFS.get("language")) if i18n else "简体中文"))
        lang_box = tk.Frame(tb, bg=C_TOOLBAR, cursor="hand2")
        lang_box.pack(side="right", padx=(0, 2), pady=6)
        tk.Label(lang_box, text="语言", bg=C_TOOLBAR, fg=C_MUTED, font=F(8), cursor="hand2").pack(side="left", padx=(0, 4))
        self.cb_language = ttk.Combobox(lang_box, textvariable=self.var_language,
                                        values=[lab for _k, lab in i18n.LANGUAGES] if i18n else ["简体中文"],
                                        state="readonly", width=8, font=F(8), cursor="hand2")
        self.cb_language.pack(side="left")
        self.cb_language._i18n_skip = True
        self.cb_language.bind("<<ComboboxSelected>>", lambda e: self._on_language_selected())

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
        avatar = self._avatar_photo("idle", 46) if GUI_PREFS.get("show_mascot", True) else None
        if avatar is not None:
            self._side_avatar = avatar
            top_row = tk.Frame(brand, bg=C_SIDEBAR)
            top_row.pack(fill="x")
            self._side_avatar_label = tk.Label(top_row, image=avatar, bg=C_SIDEBAR, bd=0)
            self._side_avatar_label.pack(side="left", padx=(0, 8))
            txt_col = tk.Frame(top_row, bg=C_SIDEBAR)
            txt_col.pack(side="left", fill="x", expand=True)
            tk.Label(txt_col, text="KoeSub", bg=C_SIDEBAR, fg=C_SIDEBAR_FG, font=F(14, True)).pack(anchor="w")
            tk.Label(txt_col, text="字幕与 OCR 工作台", bg=C_SIDEBAR, fg=C_SIDEBAR_MUTED, font=F(7)).pack(anchor="w", pady=(1, 0))
        else:
            tk.Label(brand, text="KoeSub", bg=C_SIDEBAR, fg=C_SIDEBAR_FG, font=F(15, True)).pack(anchor="w")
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
                          bg=C_SIDEBAR, fg=C_SIDEBAR_FG, activebackground=C_SIDEBAR_HOVER, activeforeground=C_SIDEBAR_FG,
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
        tk.Label(footer, text=VERSION, bg=C_SIDEBAR, fg=C_SIDEBAR_MUTED, font=F(7)).pack(anchor="w")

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
            x = max(320, min(1400, int(x)))
            if hasattr(self, "_preview_body") and self._preview_body.winfo_exists():
                self._preview_body.update_idletasks()
                try:
                    # 允许视频侧放大到占主体 72%（给右侧校对区留约 360 物理 px）
                    body_logical = self._preview_body.winfo_width() / max(0.5, UI_SCALE)
                    max_x = max(360, int(body_logical) - 260)
                    x = max(320, min(max_x, int(x)))
                except Exception:
                    pass
                self._preview_body.sash_place(0, S(x), 0)
                GUI_PREFS["preview_split"] = int(x)
        except Exception:
            pass

    def _toggle_video_big(self):
        """放大视频区（右侧表格/校对缩小），再次点击还原。"""
        try:
            if not hasattr(self, "_preview_body") or not self._preview_body.winfo_exists():
                return
            self._preview_body.update_idletasks()
            body_logical = self._preview_body.winfo_width() / max(0.5, UI_SCALE)
            cur = int(round(self._preview_body.sash_coord(0)[0] / max(0.5, UI_SCALE)))
            big = max(620, int(body_logical * 0.70))
            if cur >= big - 30:
                restore = self._split_before_big or 480
                self._set_preview_split(restore)
                self._split_before_big = None
                if hasattr(self, "btn_video_big"):
                    self.btn_video_big.config(text="放大视频")
            else:
                self._split_before_big = cur
                self._set_preview_split(big)
                if hasattr(self, "btn_video_big"):
                    self.btn_video_big.config(text="还原视频")
            self.after(80, self._save_layout_prefs)
        except Exception:
            pass

    def _on_preview_sash(self, event=None):
        try:
            x = int(round(int(self._preview_body.sash_coord(0)[0]) / max(0.5, UI_SCALE)))
            body_logical = self._preview_body.winfo_width() / max(0.5, UI_SCALE)
            if 300 <= x <= max(940, int(body_logical * 0.85)):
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
                    activeforeground=C_ON_ACCENT, relief="flat", bd=1)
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

    # ---------------------------------------------------------- 界面语言（i18n）
    def _on_language_selected(self):
        label = self.var_language.get()
        code = "zh-CN"
        if i18n is not None:
            for k, lab in i18n.LANGUAGES:
                if lab == label:
                    code = k
                    break
        self._set_language(code, persist=True)

    def _set_language(self, code: str, persist: bool = True):
        """切换界面语言：即时重译全部控件 + 菜单，并保存到 config.json 的 gui.language。"""
        if i18n is None:
            return
        code = i18n.set_language(code)
        GUI_PREFS["language"] = code
        if persist:
            try:
                cfg = read_config()
                gui = cfg.setdefault("gui", {})
                if gui.get("language") != code:
                    gui["language"] = code
                    save_config(cfg)
            except Exception:
                pass
        try:
            self.var_language.set(i18n.language_label(code))
        except Exception:
            pass
        self._build_menu()
        self._apply_language(self)
        try:
            self.title(("* " if self._dirty else "") + "KoeSub · " + i18("字幕识别与翻译工作台"))
        except Exception:
            pass
        try:
            title, sub = self.page_meta.get(self._current_page, ("", ""))
            self.header_title.configure(text=i18(title))
            self.header_sub.configure(text=i18(sub))
            if hasattr(self, "status_page"):
                self.status_page.configure(text=f"{i18(title)}  ·  {VERSION}")
            if hasattr(self, "status_file"):
                self._update_dirty_marker()
        except Exception:
            pass
        try:
            if self._pet is not None and hasattr(self._pet, "set_translate"):
                self._pet.set_translate(i18n.tr)
        except Exception:
            pass
        try:
            self._refresh_model_status()
        except Exception:
            pass

    def _i18n_menu(self, menu):
        if i18n is None:
            return
        try:
            end = menu.index("end")
        except Exception:
            return
        if end is None:
            return
        src = getattr(menu, "_i18n_src", None)
        if src is None:
            src = {}
            menu._i18n_src = src
        for i in range(end + 1):
            try:
                typ = menu.type(i)
            except Exception:
                continue
            if typ == "separator":
                continue
            if i not in src:
                try:
                    src[i] = menu.entrycget(i, "label")
                except Exception:
                    continue
            new = i18(src[i])
            try:
                if menu.entrycget(i, "label") != new:
                    menu.entryconfigure(i, label=new)
            except Exception:
                pass
            if typ == "cascade":
                try:
                    sub = menu.nametowidget(menu.entrycget(i, "menu"))
                    self._i18n_menu(sub)
                except Exception:
                    pass

    def _apply_language(self, w=None):
        """遍历控件树翻译界面文本（只翻译未被程序改写的静态文本，动态文本保持原样）。"""
        if i18n is None:
            return
        if w is None:
            w = self
        if isinstance(w, tk.Menu):
            self._i18n_menu(w)
            return
        try:
            opts = set(w.keys())
        except Exception:
            opts = set()
        skip = bool(getattr(w, "_i18n_skip", False))
        if "text" in opts and not skip:
            try:
                cur = str(w.cget("text"))
                if cur:
                    src = getattr(w, "_i18n_src", None)
                    last = getattr(w, "_i18n_last", None)
                    if src is None:
                        src = cur
                        w._i18n_src = src
                    if cur == src or cur == last:
                        new = i18(src)
                        w._i18n_last = new
                        if new != cur:
                            w.configure(text=new)
            except Exception:
                pass
        if "values" in opts and not skip:
            try:
                raw = w.cget("values")
                vals = [str(v) for v in (self.tk.splitlist(raw) if isinstance(raw, str) else raw)]
                orig = getattr(w, "_i18n_vals_src", None)
                if orig is None:
                    orig = list(vals)
                    w._i18n_vals_src = orig
                if vals == orig or vals == [i18(v) for v in orig]:
                    newvals = [i18(v) for v in orig]
                    if newvals != vals:
                        w.configure(values=newvals)
                    try:
                        cur = str(w.get())
                    except Exception:
                        cur = ""
                    idx = vals.index(cur) if cur in vals else -1
                    if 0 <= idx < len(newvals):
                        var = str(w.cget("textvariable"))
                        if var:
                            self.setvar(var, newvals[idx])
                        else:
                            w.set(newvals[idx])
            except Exception:
                pass
        if "columns" in opts and not skip:
            try:
                heads = getattr(w, "_i18n_heads", None)
                if heads is None:
                    heads = {}
                    w._i18n_heads = heads
                for col in w["columns"]:
                    cur = w.heading(col, "text")
                    if col not in heads:
                        if not cur:
                            continue
                        heads[col] = cur
                    if cur == heads[col] or cur == i18(heads[col]):
                        new = i18(heads[col])
                        if new != cur:
                            w.heading(col, text=new)
            except Exception:
                pass
        try:
            children = w.winfo_children()
        except Exception:
            children = []
        for c in children:
            self._apply_language(c)

    def show_page(self, key: str):
        if key not in self.pages:
            return
        for k, p in self.pages.items():
            p.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        title, sub = self.page_meta.get(key, ("", ""))
        title, sub = i18(title), i18(sub)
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
        for k, b in getattr(self, "tb_nav_buttons", {}).items():
            active = (k == key)
            try:
                b.configure(bg=C_ACCENT_SOFT if active else C_TOOLBAR,
                            fg=C_ACCENT if active else C_TEXT,
                            activebackground=C_ACCENT_SOFT if active else C_BUTTON_HOVER,
                            activeforeground=C_ACCENT if active else C_TEXT)
            except Exception:
                pass
        self._current_page = key
        if key == "preview":
            try:
                self.focus_set()
            except Exception:
                pass
            if not getattr(self, "_preview_split_applied", False):
                self._preview_split_applied = True
                self.after(80, lambda: self._set_preview_split(GUI_PREFS.get("preview_split", 480)))
            if not self._live_active:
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

        c1 = self._card(page, "1. 选择视频或文件夹", "")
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
        self.var_mt = tk.StringVar(value=MT_CHOICES[0][0])
        self.cb_mt = ttk.Combobox(grid, textvariable=self.var_mt, values=[x[0] for x in MT_CHOICES], state="readonly", width=30)
        self.cb_mt.grid(row=1, column=3, sticky="ew", padx=(10, 0), pady=6)

        checks = tk.Frame(grid, bg=C_CARD)
        checks.grid(row=2, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self.var_song = tk.BooleanVar(value=False)
        self.chk_song = NiceCheck(checks, text="按歌曲 / OP / ED 处理", variable=self.var_song,
                                       bg=C_CARD, activebackground=C_CARD, fg=C_TEXT, selectcolor=C_ACCENT, font=F(9), anchor="w")
        self.chk_song.pack(side="left")
        self.var_force = tk.BooleanVar(value=False)
        self.chk_force = NiceCheck(checks, text="强制重跑（忽略已完成标记）", variable=self.var_force,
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

        self.asr_hint = tk.Label(grid, text="C2 最快，MOSS 最准，MOSS 快速兼顾速度与质量。", bg=C_CARD, fg=C_MUTED, font=F(8))
        self.asr_hint.grid(row=4, column=0, columnspan=4, sticky="w", pady=(8, 0))

        bar_card = self._card(page, pad=(14, 12))
        bar = tk.Frame(bar_card, bg=C_CARD)
        bar.pack(fill="x")
        self.btn_run = self._button(bar, "开始生成字幕", self._run, kind="primary", padx=24, pady=7)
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
            self.asr_hint.configure(text="OCR 仅识别硬字幕与画面文字，输出同名 ASS / SRT。")
        elif mode == "galgame":
            self.gal_box.grid()
            self.asr_hint.configure(text="OCR 与语音识别互补，处理单个视频。")
        else:
            self.asr_hint.configure(text="C2 最快，MOSS 最准，MOSS 快速兼顾速度与质量。")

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
        left = tk.Frame(body, bg=C_CARD, width=480, height=1, highlightbackground=C_BORDER, highlightthickness=1)
        try:
            left.pack_propagate(False)  # 由分栏决定宽度，避免内容请求宽度锁死视频区
        except Exception:
            pass
        lw = tk.Frame(left, bg=C_CARD)
        lw.pack(fill="both", expand=True, padx=10, pady=8)

        head = tk.Frame(lw, bg=C_CARD)
        head.pack(fill="x", pady=(0, 5))
        tk.Label(head, text="视频预览", bg=C_CARD, fg=C_TEXT, font=F(10, True)).pack(side="left")
        self.var_video_name = tk.StringVar(value="")
        tk.Label(head, textvariable=self.var_video_name, bg=C_CARD, fg=C_MUTED, font=F(8)).pack(side="left", padx=(8, 0))
        self.btn_video_big = tk.Button(head, text="放大视频", command=self._toggle_video_big, bg=C_SOFT, fg=C_TEXT,
                                       activebackground=C_BORDER, relief="flat", bd=0, padx=8, pady=3, font=F(8), cursor="hand2")
        self.btn_video_big.pack(side="right", padx=(0, 6))
        tk.Button(head, text="选择视频…", command=self._pick_preview_video, bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BORDER, relief="flat", bd=0, padx=8, pady=3, font=F(8), cursor="hand2").pack(side="right", padx=(0, 6))

        holder = tk.Frame(lw, bg="#000000", height=252)
        holder.pack(fill="x")
        holder.pack_propagate(False)
        self.video_canvas = tk.Canvas(holder, bg="#000000", highlightthickness=0, bd=0, cursor="hand2")
        self.video_canvas.pack(fill="both", expand=True)
        self._video_item = self.video_canvas.create_text(
            220, 143, text="尚未加载视频\n在「生成字幕」选择视频，或点右上角「选择视频…」",
            fill="#a9a69f", font=F(9), justify="center", anchor="center", width=380)
        self._video_photo_item = self.video_canvas.create_image(
            220, 143, image="", state="hidden", anchor="center")
        self.video_canvas.bind("<ButtonPress-1>", self._on_video_press)
        self.video_canvas.bind("<B1-Motion>", self._on_video_drag)
        self.video_canvas.bind("<ButtonRelease-1>", self._on_video_release)
        self.video_canvas.bind("<Motion>", self._on_video_motion)
        self.video_canvas.bind("<MouseWheel>", self._on_video_wheel)
        self.video_canvas.bind("<Control-MouseWheel>", self._on_video_wheel)
        self.video_canvas.bind("<Double-Button-1>", lambda e: self._reset_video_view())
        self.video_canvas.bind("<Configure>", lambda e: self._refresh_video_view(False))

        self.var_sub_overlay = tk.StringVar(value=" ")
        self.lbl_overlay = tk.Label(lw, textvariable=self.var_sub_overlay, bg=C_SUB_BG, fg=C_SUB_FG,
                                    font=(UI_FONT, max(10, 11 + FONT_DELTA), "bold"), height=2,
                                    wraplength=448, justify="center", anchor="center")
        # 字幕改为在视频画布内绘制，可拖动定位并导出 ASS \pos（此 Label 保留变量但不再占位）
        self._sub_drag = None
        self._sub_bbox = None
        self._sub_draw_sig = None
        self._sub_center_canvas = None
        self._overlay_cue_idx = None
        self._split_before_big = None

        ctrl = tk.Frame(lw, bg=C_CARD)
        ctrl.pack(fill="x", pady=(0, 4))
        self.btn_play = tk.Button(ctrl, text="▶ 播放", command=self._toggle_play, bg=C_ACCENT, fg=C_ON_ACCENT,
                                  activebackground=C_ACCENT_DARK, activeforeground=C_ON_ACCENT, relief="flat", bd=0,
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

        self.tl_canvas = tk.Canvas(lw, height=108, bg=C_SUB_BG, highlightthickness=1, highlightbackground=C_BORDER, bd=0)
        self.tl_canvas.pack(fill="x", pady=(4, 2))
        self.tl_canvas.bind("<Button-1>", self._on_timeline_click)
        self.tl_canvas.bind("<B1-Motion>", self._on_timeline_drag)
        self.tl_canvas.bind("<Configure>", lambda e: self._draw_timeline())
        tk.Label(lw, text="波形 · 字幕段 · 红线为播放头，点击或拖动跳转",
                 bg=C_CARD, fg=C_MUTED, font=F(8), anchor="w", wraplength=430, justify="left").pack(fill="x")
        keys = tk.Frame(lw, bg=C_SOFT, highlightbackground=C_BORDER, highlightthickness=1)
        self.shortcut_card = keys
        if GUI_PREFS.get("show_shortcut_card", True):
            keys.pack(side="bottom", fill="x", pady=(8, 0))
        tk.Label(keys, text="快捷操作", bg=C_SOFT, fg=C_MUTED, font=F(7, True), anchor="w").grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 1))
        for _i, (_k, _d) in enumerate([("Space", "播放 / 暂停"), ("← / →", "快退 / 快进 1s"),
                                       ("↑ / ↓", "上一句 / 下一句"), ("Ctrl+滚轮", "缩放视频"),
                                       ("Insert", "新增字幕"), ("Delete", "删除选中"),
                                       ("Ctrl+Z / Y", "撤销 / 重做"), ("Ctrl+E", "导出 SRT")]):
            _r, _c = 1 + _i // 2, _i % 2
            tk.Label(keys, text=_k, bg=C_SOFT, fg=C_TEXT, font=(MONO_FONT, 8), anchor="w").grid(
                row=_r, column=_c * 2, sticky="w", padx=(8, 4), pady=0)
            tk.Label(keys, text=_d, bg=C_SOFT, fg=C_MUTED, font=F(8), anchor="w").grid(
                row=_r, column=_c * 2 + 1, sticky="w", padx=(0, 8), pady=0)
        keys.grid_columnconfigure(1, weight=1)
        keys.grid_columnconfigure(3, weight=1)

        # ---------------- 右：手动校对 + 字幕表 + 导出 ----------------
        right = tk.Frame(body, bg=C_BG, width=1, height=1)
        try:
            right.pack_propagate(False)  # 允许视频放大时右侧面板跟随缩小
        except Exception:
            pass
        body.add(left, minsize=320, width=_split, stretch="never")
        body.add(right, minsize=260, stretch="always")

        ed = tk.Frame(right, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        ed.pack(fill="x")
        edw = tk.Frame(ed, bg=C_CARD)
        edw.pack(fill="x", padx=12, pady=7)
        trow = tk.Frame(edw, bg=C_CARD)
        trow.pack(fill="x")
        tk.Label(trow, text="手动校对", bg=C_CARD, fg=C_TEXT, font=F(10, True)).pack(side="left")
        tk.Label(trow, text="00:00:01.234 或秒数", bg=C_CARD, fg=C_MUTED, font=F(8)).pack(side="left", padx=(8, 0))

        timerow = tk.Frame(edw, bg=C_CARD)
        timerow.pack(fill="x", pady=(6, 4))
        tk.Label(timerow, text="开始", bg=C_CARD, fg=C_MUTED, font=F(9)).pack(side="left")
        self.var_edit_start = tk.StringVar()
        self.ent_edit_start = tk.Entry(timerow, textvariable=self.var_edit_start, font=F(9), width=13, relief="solid", bd=1, highlightthickness=0)
        self.ent_edit_start.pack(side="left", padx=(5, 10), ipady=3)
        tk.Label(timerow, text="结束", bg=C_CARD, fg=C_MUTED, font=F(9)).pack(side="left")
        self.var_edit_end = tk.StringVar()
        self.ent_edit_end = tk.Entry(timerow, textvariable=self.var_edit_end, font=F(9), width=13, relief="solid", bd=1, highlightthickness=0)
        self.ent_edit_end.pack(side="left", padx=(5, 0), ipady=3)
        self.var_edit_idx = tk.StringVar(value="未选中")
        tk.Label(timerow, textvariable=self.var_edit_idx, bg=C_CARD, fg=C_ACCENT, font=F(9, True)).pack(side="right")

        self.txt_edit_text = tk.Text(edw, height=3, width=24, font=F(10), wrap="word", relief="solid", bd=1, highlightthickness=0,
                                     bg=C_CARD, fg=C_TEXT, insertbackground=C_TEXT, padx=6, pady=4)
        self.txt_edit_text.pack(fill="x")
        for _w in (self.ent_edit_start, self.ent_edit_end):
            _w.bind("<Return>", self._on_editor_enter)
            _w.bind("<KP_Enter>", self._on_editor_enter)
        self.txt_edit_text.bind("<Return>", self._on_editor_enter)
        self.txt_edit_text.bind("<KP_Enter>", self._on_editor_enter)
        self.txt_edit_text.bind("<Shift-Return>", lambda e: (self.txt_edit_text.insert("insert", "\n"), "break")[1])

        btns = tk.Frame(edw, bg=C_CARD)
        btns.pack(fill="x", pady=(6, 0))

        def sbtn(parent, text, cmd, primary=False, danger=False):
            if primary:
                bg, fg, act = C_ACCENT, C_ON_ACCENT, C_ACCENT_DARK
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
        inner = tk.Frame(tbl, bg=C_CARD)
        inner.pack(fill="both", expand=True, padx=6, pady=6)
        cols = ("idx", "start", "end", "text")
        self.tree = ttk.Treeview(inner, columns=cols, show="headings", height=5, selectmode="browse")
        for c, title, w, anchor in [("idx", "#", 36, "center"), ("start", "开始", 104, "center"),
                                    ("end", "结束", 104, "center"), ("text", "字幕内容", 210, "w")]:
            self.tree.heading(c, text=title, anchor=anchor)
            self.tree.column(c, width=S(w), minwidth=S(w), anchor=anchor, stretch=(c == "text"))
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
        sbtn(ex, "导出 SRT", lambda: self._export_subtitle("srt"), primary=True).pack(side="left")
        sbtn(ex, "导出 ASS", lambda: self._export_subtitle("ass")).pack(side="left", padx=(6, 0))
        ex_opt = tk.Frame(right, bg=C_BG)
        tk.Label(ex_opt, text="导出内容", bg=C_BG, fg=C_MUTED, font=F(9)).pack(side="left")
        self.var_export_style = tk.StringVar(
            value=dict((k, n) for n, k in EXPORT_STYLES).get(GUI_PREFS.get("export_style", "bi"), EXPORT_STYLES[0][0]))
        self.cb_export_style = ttk.Combobox(ex_opt, textvariable=self.var_export_style, values=[n for n, _ in EXPORT_STYLES],
                                            state="readonly", width=30)
        self.cb_export_style.pack(side="left", padx=(6, 0))
        self.cb_export_style.bind("<<ComboboxSelected>>", lambda e: self._on_export_style_changed())
        self.var_export_auto = tk.BooleanVar(value=bool(GUI_PREFS.get("export_auto_dir", True)))
        self.chk_export_auto = NiceCheck(ex_opt, text="自动保存到视频目录", variable=self.var_export_auto,
                                         bg=C_BG, fg=C_TEXT, font=F(9), command=self._on_export_auto_toggled)
        self.chk_export_auto.pack(side="left", padx=(10, 0))
        # 导出区固定在右栏底部，再让字幕表格填充剩余高度（窗口再矮也不会把导出按钮挤出可视区）
        ex_opt.pack(side="bottom", fill="x", pady=(6, 0))
        ex.pack(side="bottom", fill="x", pady=(8, 0))
        tbl.pack(fill="both", expand=True)

    # ------------------------------------------------------------ 视频/时间轴
    @staticmethod
    def _fmt_ui_time(t: float) -> str:
        t = max(0.0, float(t))
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return f"{h}:{m:02d}:{s:05.2f}" if h else f"{m:02d}:{s:05.2f}"

    def _cue_span(self, idx: int):
        c = self.preview_cues[idx]
        return _cue_times(c[0], c[1], fallback=0.0)

    def _fallback_duration(self) -> float:
        mx = 0.0
        for i in range(len(self.preview_cues)):
            try:
                mx = max(mx, self._cue_span(i)[1])
            except Exception:
                pass
        return mx

    def _pick_preview_video(self):
        init_dir = ""
        try:
            if self.preview_video and self.preview_video.parent.exists():
                init_dir = str(self.preview_video.parent)
            elif self.last_target:
                init_dir = str(self.last_target if self.last_target.is_dir() else self.last_target.parent)
        except Exception:
            init_dir = ""
        p = filedialog.askopenfilename(parent=self, title="选择要预览的视频", initialdir=init_dir or None,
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
            chosen = pick_preferred_subtitle(cands)
            self.last_subtitle = chosen
            self.last_output_dir = chosen.parent
            self._preview_loaded_path = None
            self._load_preview(auto=True)
            self.var_status.set(f"已加载视频与字幕：{chosen.name}")
            self.show_page("preview")
            if self.preview_cues:
                self._select_idx(0, seek=True)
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
            self.show_page("preview")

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
                self._set_video_message("未找到 ffmpeg / OpenCV，无法显示视频\n请在「模型管理」安装运行时；时间轴、校对与导出可用")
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
            if hasattr(self, "_draw_sub_overlay"):
                self._draw_sub_overlay()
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
        bb = getattr(self, "_sub_bbox", None)
        if bb and self._overlay_cue_idx is not None and bb[0] <= event.x <= bb[2] and bb[1] <= event.y <= bb[3]:
            cc = getattr(self, "_sub_center_canvas", None) or ((bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0)
            self._sub_drag = {
                "idx": self._overlay_cue_idx,
                "offx": event.x - cc[0],
                "offy": event.y - cc[1],
                "moved": False,
            }
            self._video_drag = None
            self._video_moved = False
            return
        self._sub_drag = None
        self._video_drag = (event.x, event.y, self._video_pan_x, self._video_pan_y)
        self._video_moved = False

    def _on_video_drag(self, event):
        sd = getattr(self, "_sub_drag", None)
        if sd:
            idx = sd["idx"]
            if idx is None or idx >= len(self.preview_cues):
                return
            self._sub_drag_moved = True
            if not sd["moved"]:
                sd["moved"] = True
                try:
                    self._push_undo()
                except Exception:
                    pass
            px, py = self._canvas_to_play(event.x - sd["offx"], event.y - sd["offy"])
            cue = self.preview_cues[idx]
            while len(cue) < 4:
                cue.append(None)
            cue[3] = (px, py)
            self._draw_sub_overlay()
            return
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

    def _on_video_motion(self, event):
        bb = getattr(self, "_sub_bbox", None)
        try:
            if bb and bb[0] <= event.x <= bb[2] and bb[1] <= event.y <= bb[3]:
                self.video_canvas.config(cursor="fleur")
            elif self._video_zoom > 1.001:
                self.video_canvas.config(cursor="fleur")
            else:
                self.video_canvas.config(cursor="hand2")
        except Exception:
            pass

    def _on_video_release(self, event):
        sd = getattr(self, "_sub_drag", None)
        if sd:
            self._sub_drag = None
            if sd["moved"]:
                pos = self.preview_cues[sd["idx"]][3] if sd["idx"] < len(self.preview_cues) else None
                if pos:
                    self.var_status.set(f"字幕位置已记录 ({pos[0]}, {pos[1]})：导出 ASS 时写入 \\pos，SRT 不保存位置")
                return
            # 点到字幕但没拖动：保持播放/暂停切换
            self._toggle_play()
            return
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
            if force or t < self._cv_next_t - 0.35 or t > self._cv_next_t + 0.10:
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
                n = max(1, min(2, n))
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
        idx = None
        txt = ""
        for i, c in enumerate(self.preview_cues):
            a, b = _cue_times(c[0], c[1], fallback=0.0)
            if a <= t <= b:
                idx = i
                txt = str(c[2]).strip()
                break
        self._overlay_cue_idx = idx
        self.var_sub_overlay.set(txt if txt else " ")
        self._draw_sub_overlay()

    def _canvas_video_rect(self):
        cw, ch = self._video_view_size()
        tw, th = getattr(self, "_video_item_size", (0, 0)) or (0, 0)
        if tw <= 2 or th <= 2:
            return 0.0, 0.0, 0.0, 0.0
        cx = cw / 2.0 + self._video_pan_x
        cy = ch / 2.0 + self._video_pan_y
        return cx - tw / 2.0, cy - th / 2.0, float(tw), float(th)

    def _canvas_to_play(self, cx, cy):
        rx, ry, rw, rh = self._canvas_video_rect()
        if rw <= 2 or rh <= 2:
            return 960, 960
        px = max(0.0, min(1920.0, (cx - rx) / rw * 1920.0))
        py = max(0.0, min(1080.0, (cy - ry) / rh * 1080.0))
        return int(round(px)), int(round(py))

    def _draw_sub_overlay(self):
        c = getattr(self, "video_canvas", None)
        if c is None:
            return
        try:
            if not c.winfo_exists():
                return
        except Exception:
            return
        idx = getattr(self, "_overlay_cue_idx", None)
        if idx is None or idx >= len(self.preview_cues) or getattr(self, "_video_photo", None) is None:
            if getattr(self, "_sub_draw_sig", None) is not None:
                try:
                    c.delete("subov")
                except Exception:
                    pass
                self._sub_draw_sig = None
            self._sub_bbox = None
            self._sub_center_canvas = None
            return
        cue = self.preview_cues[idx]
        txt = str(cue[2]).strip()
        if not txt:
            try:
                c.delete("subov")
            except Exception:
                pass
            self._sub_draw_sig = None
            self._sub_bbox = None
            self._sub_center_canvas = None
            return
        rx, ry, rw, rh = self._canvas_video_rect()
        if rw <= 10 or rh <= 10:
            return
        ja, zh = split_cue_languages(txt)
        lines = []
        if ja and zh and ja.strip() != zh.strip():
            lines.append((ja, "ja"))
            lines.append((zh, "zh"))
        elif zh:
            lines.append((zh, "zh"))
        elif ja:
            lines.append((ja, "ja"))
        else:
            for ln in txt.split("\n"):
                ln = ln.strip()
                if ln:
                    lines.append((ln, "ja" if _KANA_RE.search(ln) else "zh"))
        if not lines:
            return
        pos = cue[3] if len(cue) > 3 else None
        if pos and pos[0] is not None and pos[1] is not None:
            px, py = float(pos[0]), float(pos[1])
        else:
            has_ja = any(lang == "ja" for _t, lang in lines)
            px, py = 960.0, (930.0 if has_ja else 1000.0)
        cx = rx + px / 1920.0 * rw
        cy = ry + py / 1080.0 * rh
        sig = (idx, txt, tuple(pos) if pos else None, round(rx, 1), round(ry, 1),
               round(rw, 1), round(rh, 1), tuple(l[1] for l in lines))
        try:
            if sig == getattr(self, "_sub_draw_sig", None) and c.find_withtag("subov_text"):
                return
        except Exception:
            pass
        try:
            c.delete("subov")
        except Exception:
            return
        self._sub_draw_sig = sig
        self._sub_bbox = None
        self._sub_center_canvas = None
        wrap = max(120, int(rw * 0.90))
        gap = max(2.0, rh * float(SUB_STYLES.get("gap", 10)) / 1080.0)
        groups = []
        heights = []
        for text, lang in lines:
            s = SUB_STYLES.get(lang, SUB_STYLES["zh"])
            fnt = F(int(s.get("canvas_size", 15)), bool(s.get("canvas_bold", True)))
            main = c.create_text(cx, cy, text=text, font=fnt, fill=s["color"], anchor="center",
                                 width=wrap, justify="center", tags=("subov", "subov_text"))
            bb = c.bbox(main)
            hh = (bb[3] - bb[1]) if bb else 24
            group = [main]
            ow = max(1, int(round(S(2) if lang == "zh" else S(1.5))))
            for ox, oy in ((-ow, 0), (ow, 0), (0, -ow), (0, ow),
                           (-ow, -ow), (ow, -ow), (-ow, ow), (ow, ow)):
                it = c.create_text(cx + ox, cy + oy, text=text, font=fnt, fill=s.get("outline", "#000000"),
                                   anchor="center", width=wrap, justify="center", tags=("subov", "subov_shadow"))
                c.tag_lower(it, main)
                group.append(it)
            sh = c.create_text(cx + S(2), cy + S(3), text=text, font=fnt, fill=s.get("shadow", "#000000"),
                               anchor="center", width=wrap, justify="center", tags=("subov", "subov_shadow"))
            c.tag_lower(sh, main)
            group.append(sh)
            groups.append((group, main))
            heights.append(hh)
        total = sum(heights) + gap * (len(groups) - 1)
        y0 = cy - total / 2.0
        bbox = [1e9, 1e9, -1e9, -1e9]
        for (group, main), hh in zip(groups, heights):
            target_cy = y0 + hh / 2.0
            dy = target_cy - cy
            for it in group:
                c.move(it, 0, dy)
            bb = c.bbox(main)
            if bb:
                bbox[0] = min(bbox[0], bb[0])
                bbox[1] = min(bbox[1], bb[1])
                bbox[2] = max(bbox[2], bb[2])
                bbox[3] = max(bbox[3], bb[3])
            y0 += hh + gap
        # 所有主文字压在描边/阴影之上
        for _group, main in groups:
            c.tag_raise(main)
        if bbox[0] < 1e8:
            pad = max(8, S(4))
            self._sub_bbox = (bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad)
            self._sub_center_canvas = (cx, cy)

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
        self._tl_cue_items = []
        w = max(S(160), c.winfo_width())
        h = max(S(76), c.winfo_height())
        pad = max(4, S(10))
        self._tl_pad = pad
        span = w - 2 * pad
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        self._preview_duration = dur
        ruler_h = max(8, S(13))
        band_y1 = h - max(10, S(24))
        band_y2 = h - max(3, S(6))
        wave_top = ruler_h + max(1, S(2))
        wave_mid = (wave_top + band_y1) / 2.0
        amp = max(float(S(6)), (band_y1 - wave_top) / 2.0 - S(2))

        # 刻度与网格
        if dur > 0:
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                x = pad + frac * span
                c.create_line(x, ruler_h, x, band_y1 - 1, fill=C_BORDER, dash=(max(1, S(2)), max(2, S(4))))
                anchor = "nw" if frac == 0 else ("ne" if frac == 1 else "n")
                c.create_text(x, max(0, S(1)), anchor=anchor, text=self._fmt_ui_time(dur * frac),
                              fill=C_MUTED, font=(MONO_FONT, 7))

        # 波形
        peaks = self._wave_peaks
        if peaks:
            n = len(peaks)
            cols = max(S(40), int(span))
            for col in range(cols):
                i0 = int(col * n / cols)
                i1 = max(i0 + 1, int((col + 1) * n / cols))
                try:
                    pk = max(peaks[i0:i1])
                except Exception:
                    pk = 0
                x = pad + col
                y = max(1.0, pk * amp)
                c.create_line(x, wave_mid - y, x, wave_mid + y, fill=C_ACCENT, width=max(1, S(1)))
        else:
            c.create_line(pad, wave_mid, w - pad, wave_mid, fill=C_BORDER, width=max(1, S(1)))
            if self.preview_video:
                tip = "正在提取音频波形…" if not self._audio_wav else "暂无波形（音频可能为空）"
                c.create_text(w / 2.0, wave_mid, text=tip, fill=C_MUTED, font=(UI_FONT, 7))

        # 字幕轨道
        c.create_rectangle(pad, band_y1, w - pad, band_y2, fill=C_SOFT, outline="")
        if dur > 0:
            for idx, cue in enumerate(self.preview_cues):
                a, b = _cue_times(cue[0], cue[1], fallback=0.0)
                a = max(0.0, min(dur, a))
                b = max(a, min(dur, b))
                x1 = pad + a / dur * span
                x2 = pad + b / dur * span
                if x2 - x1 < max(2.0, S(2)):
                    x2 = x1 + max(2.0, S(2))
                inset = max(1, S(2))
                item = c.create_rectangle(x1, band_y1 + inset, x2, band_y2 - inset,
                                          fill="#4b5563", outline="")
                self._tl_cue_items.append((idx, item))
        hide_x = -max(4, S(10))
        self._tl_playhead = c.create_line(hide_x, max(1, S(2)), hide_x, h - max(1, S(2)), fill=C_BAD, width=max(2, S(2)), tags=("playhead",))
        self._update_playhead()

    def _update_playhead(self):
        if not hasattr(self, "tl_canvas"):
            return
        c = self.tl_canvas
        try:
            if not c.winfo_exists():
                return
            dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
            w = max(S(160), c.winfo_width())
            h = max(S(76), c.winfo_height())
            t = max(0.0, min(dur, self._preview_time)) if dur > 0 else 0.0
            active_idx = None
            if dur > 0:
                for idx in range(len(self.preview_cues)):
                    try:
                        a, b = self._cue_span(idx)
                    except Exception:
                        continue
                    if a <= t <= b:
                        active_idx = idx
                        break
            for idx, item in getattr(self, "_tl_cue_items", []):
                try:
                    if idx == active_idx:
                        fill = C_ACCENT
                    elif idx == self._preview_selected:
                        fill = "#94a3b8"
                    else:
                        fill = "#4b5563"
                    c.itemconfigure(item, fill=fill)
                except Exception:
                    pass
            hide_x = -max(4, S(10))
            if self._tl_playhead is None or dur <= 0:
                if self._tl_playhead is not None:
                    c.coords(self._tl_playhead, hide_x, max(1, S(2)), hide_x, h - max(1, S(2)))
                return
            x = self._tl_pad + t / dur * (w - 2 * self._tl_pad)
            c.coords(self._tl_playhead, x, max(1, S(2)), x, h - max(1, S(2)))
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
        init_dir = ""
        try:
            if self.last_output_dir and self.last_output_dir.exists():
                init_dir = str(self.last_output_dir)
            elif self.preview_video and self.preview_video.parent.exists():
                init_dir = str(self.preview_video.parent)
            elif self.last_subtitle and self.last_subtitle.parent.exists():
                init_dir = str(self.last_subtitle.parent)
        except Exception:
            init_dir = ""
        p = filedialog.askopenfilename(parent=self, title="导入字幕文件", initialdir=init_dir or None,
                                       filetypes=[("字幕文件", "*.srt *.ass"), ("所有文件", "*.*")])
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
        if self.preview_cues:
            self._select_idx(0, seek=True)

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
            for i, c in enumerate(self.preview_cues):
                st, en, tx = c[0], c[1], c[2]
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
        self.preview_cues = [list(c[:3]) + [c[3] if len(c) > 3 else None] for c in raw]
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
        st, en, tx = self.preview_cues[idx][:3]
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
        if self._preview_selected != idx:
            self._commit_pending_edit()
        self._preview_selected = idx
        self._load_cue_into_editor(idx)
        self._draw_timeline()
        a, _b = self._cue_span(idx)
        self._seek_to(a)

    def _select_idx(self, idx: int, seek: bool = True):
        if idx < 0 or idx >= len(self.preview_cues):
            return
        if self._preview_selected is not None and self._preview_selected != idx:
            self._commit_pending_edit()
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
        base = "KoeSub · " + i18("字幕识别与翻译工作台")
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

    def _on_editor_enter(self, _event=None):
        self._apply_edit(auto=True)
        return "break"

    def _commit_pending_edit(self) -> bool:
        """切换字幕行/句时，把编辑器里尚未点「应用修改」的内容自动写回。"""
        if getattr(self, "_auto_commit_busy", False):
            return False
        idx = self._preview_selected
        if idx is None or idx < 0 or idx >= len(self.preview_cues) or not hasattr(self, "txt_edit_text"):
            return False
        st, en, tx = self.preview_cues[idx][:3]
        cur_st = self.var_edit_start.get().strip()
        cur_en = self.var_edit_end.get().strip()
        cur_tx = self.txt_edit_text.get("1.0", "end-1c").strip()
        if cur_st == st.strip() and cur_en == en.strip() and cur_tx == str(tx).strip():
            return False
        a = parse_clock(cur_st)
        b = parse_clock(cur_en)
        if a is None or b is None or b <= a:
            if hasattr(self, "var_status"):
                self.var_status.set("时间格式不正确或结束时间不大于开始时间，未自动应用")
            return False
        if not cur_tx:
            if hasattr(self, "var_status"):
                self.var_status.set("字幕文本为空，未自动应用（可点「删除」移除该句）")
            return False
        self._auto_commit_busy = True
        try:
            return self._apply_edit(auto=True)
        finally:
            self._auto_commit_busy = False

    def _apply_edit(self, auto: bool = False):
        idx = self._preview_selected
        if idx is None or idx < 0 or idx >= len(self.preview_cues):
            if not auto:
                messagebox.showinfo("KoeSub", "请先在右侧列表选中要校对的一句。")
            return False
        a = parse_clock(self.var_edit_start.get())
        b = parse_clock(self.var_edit_end.get())
        if a is None or b is None:
            if auto:
                self.var_status.set("时间格式不正确，未自动应用（示例：00:00:01.234 或 1.5）")
                return False
            messagebox.showwarning("KoeSub", "时间格式不正确。示例：00:00:01.234 或 1.5（秒）")
            return False
        if b <= a:
            if auto:
                self.var_status.set("结束时间必须大于开始时间，未自动应用")
                return False
            messagebox.showwarning("KoeSub", "结束时间必须大于开始时间。")
            return False
        text = self.txt_edit_text.get("1.0", "end-1c").strip()
        if not text:
            if auto:
                self.var_status.set("字幕文本为空，未自动应用（可点「删除」移除该句）")
                return False
            if not messagebox.askyesno("KoeSub", "字幕文本为空，仍然保存这一句吗？"):
                return False
        old_cue = self.preview_cues[idx]
        old_pos = old_cue[3] if len(old_cue) > 3 else None
        new_cue = [sec_to_srt(a), sec_to_srt(b), text, old_pos]
        if old_cue == new_cue:
            if not auto:
                self.var_status.set("内容没有变化")
            return False
        self._push_undo()
        self.preview_cues[idx] = new_cue
        iid = f"cue{idx}"
        if hasattr(self, "tree") and iid in getattr(self, "_tree_map", {}):
            self.tree.item(iid, values=(idx + 1, new_cue[0], new_cue[1], text.replace("\n", " / ")))
        else:
            self._render_preview()
        if not auto:
            self._load_cue_into_editor(idx)
        self._draw_timeline()
        self._update_overlay()
        self.var_status.set(f"已{'自动' if auto else ''}应用第 {idx + 1} 条修改（导出后写入新文件）")
        if not auto:
            self._pet_notify("saved")
        return True

    def _seek_step(self, delta: float):
        """← / → 快退/快进视频（没有字幕时也可用）。"""
        try:
            self._seek_to(self._preview_time + float(delta))
        except Exception:
            pass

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
        self.preview_cues.insert(pos, [sec_to_srt(new_start), sec_to_srt(new_start + 2.0), "新字幕", None])
        self._preview_selected = pos
        self._render_preview()
        self._select_idx(pos, seek=True)
        self.txt_edit_text.focus_set()
        self.var_status.set("已新增一条字幕，修改后按回车或切换字幕行自动保存")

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

    def _save_export_prefs(self):
        try:
            cfg = read_config()
            g = cfg.setdefault("gui", {})
            g["export_style"] = str(GUI_PREFS.get("export_style", "bi"))
            g["export_auto_dir"] = bool(GUI_PREFS.get("export_auto_dir", True))
            save_config(cfg)
        except Exception:
            pass

    def _on_export_style_changed(self):
        style = dict((n, k) for n, k in EXPORT_STYLES).get(self.var_export_style.get(), "bi")
        GUI_PREFS["export_style"] = style
        self._save_export_prefs()

    def _on_export_auto_toggled(self):
        GUI_PREFS["export_auto_dir"] = bool(self.var_export_auto.get())
        self._save_export_prefs()

    def _export_stem(self) -> str:
        if self.preview_video is not None:
            return self.preview_video.stem
        if self.last_subtitle and self.last_subtitle.name:
            return self.last_subtitle.stem
        if self.last_target:
            return Path(self.last_target).stem
        return "KoeSub_字幕"

    def _video_output_dir(self):
        """视频所在目录（自动保存目标）。视频为文件夹时直接用该文件夹。"""
        for p in (self.preview_video, getattr(self, "last_target", None)):
            if not p:
                continue
            pp = Path(p)
            try:
                if pp.is_dir():
                    return pp
                if pp.parent.exists():
                    return pp.parent
            except Exception:
                continue
        if self.last_subtitle and self.last_subtitle.parent.exists():
            return self.last_subtitle.parent
        if self.last_output_dir and Path(self.last_output_dir).exists():
            return Path(self.last_output_dir)
        return None

    @staticmethod
    def _unique_export_path(p: Path) -> Path:
        if not p.exists():
            return p
        i = 2
        while True:
            cand = p.with_name(f"{p.stem} ({i}){p.suffix}")
            if not cand.exists():
                return cand
            i += 1

    def _export_subtitle(self, fmt: str):
        """导出字幕：支持双语 / 简体 / 繁体 / 仅日语 / 都要，并可自动保存到视频所在目录。"""
        if not self.preview_cues:
            messagebox.showwarning("KoeSub", "没有可导出的字幕，请先生成或打开字幕文件。")
            return
        fmt = fmt.lower()
        if fmt not in ("srt", "ass"):
            return
        style = GUI_PREFS.get("export_style", "bi")
        if hasattr(self, "var_export_style") and self.var_export_style.get():
            style = dict((n, k) for n, k in EXPORT_STYLES).get(self.var_export_style.get(), style)
        auto_dir = bool(GUI_PREFS.get("export_auto_dir", True))
        if hasattr(self, "var_export_auto"):
            auto_dir = bool(self.var_export_auto.get())
        kinds = export_kinds(style)

        def _render_kind(kind: str) -> str:
            cues = build_export_cues(self.preview_cues, kind)
            if fmt == "srt":
                return cues_to_srt(cues)
            hint = {"s": "zh", "t": "zh", "ja": "ja", "bi": "bi"}.get(kind, "bi")
            return cues_to_ass(cues, hint=hint)
        stem = self._export_stem()
        targets: list[tuple[Path, str]] = []
        if auto_dir:
            out_dir = self._video_output_dir()
            if out_dir is None:
                messagebox.showwarning("KoeSub", "未找到视频所在目录，无法自动保存。\n请先在预览页加载视频，或取消勾选「自动保存到视频目录」后手动选择保存位置。")
                return
            for kind in kinds:
                p = self._unique_export_path(out_dir / f"{stem}.{EXPORT_SUFFIX[kind]}.{fmt}")
                targets.append((p, _render_kind(kind)))
        else:
            init_dir = None
            if self.last_output_dir and Path(self.last_output_dir).exists():
                init_dir = str(self.last_output_dir)
            elif self.preview_video and self.preview_video.parent.exists():
                init_dir = str(self.preview_video.parent)
            default_name = f"{stem or 'KoeSub_字幕'}.{EXPORT_SUFFIX[kinds[0]]}.{fmt}"
            ftypes = [("SRT 字幕", "*.srt")] if fmt == "srt" else [("ASS 字幕", "*.ass")]
            try:
                path = filedialog.asksaveasfilename(parent=self, title=f"导出 {fmt.upper()} 字幕", defaultextension=f".{fmt}",
                                                    initialdir=init_dir, initialfile=default_name, filetypes=ftypes + [("所有文件", "*.*")])
            except Exception:
                path = ""
            if not path:
                return
            p0 = Path(path)
            if p0.suffix.lower() != f".{fmt}":
                p0 = p0.with_name(p0.name + f".{fmt}")
            base = p0.with_suffix("")
            for kind in kinds:
                out = p0 if len(kinds) == 1 else base.with_name(f"{base.name}.{EXPORT_SUFFIX[kind]}.{fmt}")
                targets.append((out, _render_kind(kind)))
        written: list[str] = []
        try:
            for out, data in targets:
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(data, encoding="utf-8-sig")
                written.append(str(out))
        except Exception as e:
            messagebox.showerror("KoeSub", f"导出失败：{e}", parent=self)
            return
        self.last_output_dir = Path(written[0]).parent
        self._dirty = False
        self._update_dirty_marker()
        if len(written) == 1:
            self.var_status.set(f"已导出 {fmt.upper()}：{Path(written[0]).name}")
        else:
            self.var_status.set(f"已导出 {len(written)} 个 {fmt.upper()} 文件到：{self.last_output_dir}")
        self._pet_notify("export_done")
        if not auto_dir:
            messagebox.showinfo("KoeSub", f"导出成功（{fmt.upper()}）\n" + "\n".join(written), parent=self)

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
            chosen = pick_preferred_subtitle(cands)
            self.last_subtitle = chosen
            self.last_output_dir = chosen.parent
        else:
            self.last_subtitle = None
            self.last_output_dir = folder

    # -------------------------------------------------------------- 模型页
    def _build_models_page(self):
        page = self._make_page("models")
        tabbar = tk.Frame(page, bg=C_BG)
        tabbar.pack(fill="x", pady=(0, 10))
        self._model_tabs = {}
        for _key, _label in (("path", "模型路径与状态"), ("install", "安装模型与运行时")):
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

        c1 = self._card(tab_path, "模型路径")
        self.var_path_mode = tk.StringVar(value="auto")
        rrow = tk.Frame(c1, bg=C_CARD)
        rrow.pack(fill="x", pady=(0, 8))
        NiceRadio(rrow, text="自动：使用项目内模型目录", variable=self.var_path_mode, value="auto",
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), command=self._toggle_manual).pack(side="left")
        NiceRadio(rrow, text="手动：使用已有模型目录", variable=self.var_path_mode, value="manual",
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

        c2 = self._card(tab_path, "模型状态")
        stbody = tk.Frame(c2, bg=C_CARD)
        stbody.pack(fill="x")
        cols = ("state", "tag", "name", "path")
        self.status_tree = ttk.Treeview(stbody, columns=cols, show="headings", height=8)
        for c, title, w, anchor in [("state", "状态", 78, "center"), ("tag", "分类", 170, "w"), ("name", "项目", 230, "w"), ("path", "路径", 560, "w")]:
            self.status_tree.heading(c, text=title)
            self.status_tree.column(c, width=S(w), anchor=anchor, stretch=(c == "path"))
        self.status_tree.tag_configure("ok", foreground=C_OK)
        self.status_tree.tag_configure("missing", foreground=C_BAD)
        self.status_tree.tag_configure("optional", foreground=C_MUTED)
        self.status_tree.pack(fill="x")
        mrow = tk.Frame(c2, bg=C_CARD)
        mrow.pack(fill="x", pady=(6, 0))
        self.var_model_summary = tk.StringVar(value="")
        tk.Label(mrow, textvariable=self.var_model_summary, bg=C_CARD, fg=C_MUTED, font=F(8),
                 anchor="w", justify="left").pack(side="left", fill="x", expand=True)
        self.btn_dl_missing = self._button(mrow, "下载缺失项", self._download_missing, kind="primary")
        self.btn_dl_missing.pack(side="right", padx=(10, 0))
        self.btn_check_models = self._button(mrow, "重新检测", self._refresh_model_status)
        self.btn_check_models.pack(side="right")

        c3 = self._card(tab_install, "安装模型与运行时")
        optbox = tk.Frame(c3, bg=C_CARD)
        optbox.pack(fill="x")
        self.var_dl_runtime = tk.BooleanVar(value=False)
        self.var_dl_sakura = tk.BooleanVar(value=True)
        self.var_dl_c2 = tk.BooleanVar(value=False)
        self.var_dl_moss = tk.BooleanVar(value=False)
        self.var_dl_ocr = tk.BooleanVar(value=False)
        self.var_dl_flowocr = tk.BooleanVar(value=False)
        self.chk_dl_runtime = NiceCheck(optbox, text="运行时 ffmpeg + llama.cpp（Windows，约 250MB）", variable=self.var_dl_runtime,
                                             bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w")
        self.chk_dl_runtime.pack(anchor="w", pady=(3, 1))
        self.chk_dl_flowocr = NiceCheck(optbox, text="FlowOCR 屏幕字 OCR 运行环境（约 1.9GB，需 Python 3.12 / 3.13）", variable=self.var_dl_flowocr,
                                             bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w")
        self.chk_dl_flowocr.pack(anchor="w", pady=(3, 1))
        NiceCheck(optbox, text="Sakura-Galtransl-7B-v3.7 翻译模型（约 6.3GB）", variable=self.var_dl_sakura,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(anchor="w", pady=(3, 1))
        NiceCheck(optbox, text="C2 Cohere Transcribe 2.0 语音模型（约 4GB）", variable=self.var_dl_c2,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(anchor="w", pady=(3, 1))
        NiceCheck(optbox, text="MOSS 0.9B 语音模型（约 1.8GB）", variable=self.var_dl_moss,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(anchor="w", pady=(3, 1))
        NiceCheck(optbox, text="PP-OCRv6 硬字幕 OCR（约 30MB，需 FlowOCR 环境）", variable=self.var_dl_ocr,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(anchor="w", pady=(3, 1))
        src_row = tk.Frame(optbox, bg=C_CARD)
        src_row.pack(fill="x", pady=(10, 2))
        tk.Label(src_row, text="下载源", bg=C_CARD, fg=C_MUTED, font=F(9)).pack(side="left")
        cur_src = GUI_PREFS.get("download_source", "auto")
        cur_label = next((lab for lab, key in SOURCE_CHOICES if key == cur_src), SOURCE_CHOICES[0][0])
        self.var_dl_source = tk.StringVar(value=cur_label)
        self.cb_dl_source = ttk.Combobox(src_row, textvariable=self.var_dl_source, values=[x[0] for x in SOURCE_CHOICES], state="readonly", width=26)
        self.cb_dl_source.pack(side="left", padx=(10, 0))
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
        p = filedialog.askdirectory(parent=self, title="选择目录")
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
            messagebox.showerror("KoeSub", f"保存配置失败：{e}")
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
                if row["ok"]:
                    state, tag = "● 就绪", "ok"
                elif row["name"] == "FlowOCR 运行环境":
                    state, tag = "○ 未装（按需）", "optional"
                else:
                    state, tag = "● 缺失", "missing"
                self.status_tree.insert("", "end", values=(state, row["tag"], row["name"], str(row["path"])), tags=(tag,))
        core = ("Sakura-Galtransl-7B-v3.7", "ffmpeg", "llama-server (Vulkan)")
        st = {r["name"]: r["ok"] for r in rows}
        core_ok = sum(1 for name in core if st.get(name, False))
        asr_ok = bool(st.get("C2 Cohere 2.0") or st.get("MOSS-Transcribe-Diarize-0.9B"))
        ocr_ok = sum(1 for name in ("PP-OCRv6 det", "PP-OCRv6 rec") if st.get(name, False))
        total_slots = 6  # 3 核心 + ASR 二选一(1) + OCR det/rec(2)
        all_ok = core_ok + (1 if asr_ok else 0) + ocr_ok
        if hasattr(self, "pill_model"):
            self.pill_model.configure(text=f"必装 {core_ok}/3 · 全部 {all_ok}/{total_slots}")
            try:
                if core_ok < 3:
                    self.pill_model.configure(bg=C_DANGER_BG, fg=C_BAD, highlightbackground=C_BAD)
                elif all_ok < total_slots:
                    self.pill_model.configure(bg=C_SOFT, fg=C_MUTED, highlightbackground=C_BORDER)
                else:
                    self.pill_model.configure(bg=C_ACCENT_SOFT, fg=C_ACCENT, highlightbackground=C_ACCENT)
            except Exception:
                pass
        if hasattr(self, "var_path_hint"):
            self.var_path_hint.set(f"当前有效 models：{mr}\n当前有效 flowocr_runtime：{fr}")
        if hasattr(self, "var_model_summary"):
            tasks = missing_download_tasks()
            miss = [name for name in core if not st.get(name, False)]
            if not asr_ok:
                miss.append("ASR")
            miss += [name for name in ("PP-OCRv6 det", "PP-OCRv6 rec") if not st.get(name, False)]
            if not st.get("FlowOCR 运行环境", False):
                miss.append("FlowOCR 运行环境")
            if not tasks:
                self.var_model_summary.set(f"全部 {total_slots} 项就绪（{mr}）")
            else:
                summary = f"目录 {mr} 中缺失 {len(miss)} 项 · 待下载：{' / '.join(tasks)}"
                if st.get("FlowOCR 运行环境", False):
                    summary += " · FlowOCR 就绪"
                self.var_model_summary.set(summary)
        if hasattr(self, "btn_dl_missing"):
            try:
                tasks_now = missing_download_tasks()
                if self.dl_busy:
                    self.btn_dl_missing.configure(text="下载中…", state="disabled", bg=C_BUTTON, fg=C_MUTED, cursor="arrow")
                elif tasks_now:
                    self.btn_dl_missing.configure(text=f"下载缺失项（{len(tasks_now)}）", state="normal",
                                                  bg=C_ACCENT, fg=C_ON_ACCENT, cursor="hand2")
                else:
                    self.btn_dl_missing.configure(text="全部就绪", state="disabled", bg=C_BUTTON, fg=C_MUTED, cursor="arrow")
            except Exception:
                pass

    def _download_missing(self):
        """检测到缺失 → 按缺失项自动勾选并下载到当前有效目录（默认项目目录 init/models）。"""
        if getattr(self, "dl_busy", False):
            messagebox.showinfo("KoeSub", "已有下载任务在进行。")
            return
        tasks = missing_download_tasks()
        if not tasks:
            self._refresh_model_status()
            messagebox.showinfo("KoeSub", "模型已全部就绪，无需下载。")
            return
        self.show_page("models")
        self._show_models_tab("install")
        self.var_dl_runtime.set(IS_WIN and "runtime" in tasks)
        self.var_dl_sakura.set("sakura" in tasks)
        self.var_dl_c2.set("c2" in tasks)
        self.var_dl_moss.set(False)
        self.var_dl_ocr.set("ocr" in tasks)
        self.var_dl_flowocr.set("flowocr" in tasks or "ocr" in tasks)
        self._start_download()

    def _refresh_dl_defaults(self):
        """按当前状态给推荐默认勾选：缺什么勾什么，已有 C2/MOSS 一个就不勾 MOSS。"""
        if self.dl_busy or not hasattr(self, "var_dl_runtime"):
            return
        rows = {r["name"]: r["ok"] for r in model_status()}
        self.var_dl_sakura.set(not rows.get("Sakura-Galtransl-7B-v3.7", False))
        self.var_dl_ocr.set(not (rows.get("PP-OCRv6 det", False) and rows.get("PP-OCRv6 rec", False)))
        self.var_dl_flowocr.set(not rows.get("FlowOCR 运行环境", False))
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
        if getattr(self, "var_dl_flowocr", None) is not None and self.var_dl_flowocr.get():
            tasks.append("flowocr")
        if not tasks:
            messagebox.showinfo("KoeSub", "请至少勾选一项要下载的内容。")
            return
        self.dl_busy = True
        self.dl_stop = threading.Event()
        self._dl_hist = []
        self._dl_speed = 0.0
        self._dl_t0 = time.time()                       # 本次下载开始时刻（用于「已下载 x 分钟」）
        self._dl_pet_next = time.time() + random.uniform(1.5, 3.5)  # 萌宠下次播报下载进度的时刻（不定时）
        self._dl_pet_label = ""
        self._pet_notify("dl_start")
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
            log(f"[目标] models = {effective_models_root()}")
            log(f"[目标] flowocr_runtime = {effective_flowocr_runtime()}")
            log(f"[任务] {' / '.join(tasks)}")
            if "runtime" in tasks:
                self._install_runtimes(log, prog, stop_ev)
            if "sakura" in tasks:
                log("== 安装 Sakura-Galtransl-7B-v3.7 翻译模型（必装）==")
                dest = effective_models_root() / "mt" / "Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf"
                if dest.exists() and dest.stat().st_size > 0:
                    log(f"[跳过] 已存在：{dest.name}")
                else:
                    ordered = _order_sources("sakura", source_mode, log, sample_rel="Sakura-Galtransl-7B-v3.7.gguf")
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
                ordered = _order_sources("c2", source_mode, log, sample_rel="model.safetensors")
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
                det_ordered = _order_sources("ocr_det", source_mode, log, sample_rel="inference.onnx")
                rec_ordered = _order_sources("ocr_rec", source_mode, log, sample_rel="inference.onnx")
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
            fr_py = effective_flowocr_runtime() / "venv" / ("Scripts" if IS_WIN else "bin") / ("python.exe" if IS_WIN else "python")
            if "flowocr" in tasks or ("ocr" in tasks and not fr_py.is_file()):
                log("== 安装 FlowOCR 屏幕字 OCR 运行环境 ==")
                self._install_flowocr_env(log, prog, stop_ev)
        except Exception as e:
            ok_all = False
            log(f"[失败/取消] {e}")
        self.q.put(("dl_done", (ok_all, tasks)))

    def _find_py312_313(self):
        """找可用的 Python 3.12 / 3.13（FlowOCR 依赖需要）。"""
        if sys.version_info[:2] in ((3, 12), (3, 13)):
            return sys.executable
        if IS_WIN:
            for cmd in (["py", "-3.12"], ["py", "-3.13"]):
                try:
                    r = subprocess.run(cmd + ["-c", "import sys;print(sys.executable)"], capture_output=True,
                                       text=True, timeout=15, encoding="utf-8", errors="replace")
                    if r.returncode == 0 and (r.stdout or "").strip():
                        return r.stdout.strip().splitlines()[-1].strip()
                except Exception:
                    pass
            import glob as _glob
            pats = []
            for root in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("USERPROFILE", ""), "C:\\"):
                if not root:
                    continue
                for ver in ("312", "313"):
                    pats.append(os.path.join(root, "AppData", "Local", "Programs", "Python", f"Python{ver}", "python.exe"))
                    pats.append(os.path.join(root, f"Python{ver}", "python.exe"))
                    pats.append(os.path.join(root, "Program Files", f"Python{ver}", "python.exe"))
            seen = set()
            for pat in pats:
                if pat in seen:
                    continue
                seen.add(pat)
                for hit in _glob.glob(pat):
                    if Path(hit).is_file():
                        return hit
        return None

    def _install_flowocr_env(self, log, prog, stop_ev):
        """创建 init/flowocr_runtime/venv 并安装 flowocr（阿里云 PyPI 镜像，失败回退官方源）。"""
        fr = effective_flowocr_runtime()
        py = fr / "venv" / ("Scripts" if IS_WIN else "bin") / ("python.exe" if IS_WIN else "python")
        if py.is_file():
            log(f"[跳过] FlowOCR 运行环境已存在：{py}")
            return
        base = self._find_py312_313()
        if not base:
            raise RuntimeError("未找到 Python 3.12 / 3.13；请先安装 Python 3.13 后重试（安装时勾选 py launcher）")
        log(f"[FlowOCR] 基础解释器：{base}")

        def _run(cmd, label):
            log(f"[FlowOCR] {label}")
            p = subprocess.Popen(cmd, cwd=str(BASE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, encoding="utf-8", errors="replace", bufsize=1)
            try:
                for ln in p.stdout:
                    if stop_ev.is_set():
                        p.terminate()
                        raise RuntimeError("已取消")
                    ln = (ln or "").rstrip()
                    if ln:
                        log(ln)
                rc = p.wait()
            finally:
                try:
                    if p.poll() is None:
                        p.terminate()
                except Exception:
                    pass
            if rc != 0:
                raise RuntimeError(f"{label}失败（退出码 {rc}）")

        fr.mkdir(parents=True, exist_ok=True)
        _run([base, "-m", "venv", str(fr / "venv")], "创建虚拟环境 init/flowocr_runtime/venv")
        req = BASE / "requirements-flowocr.txt"
        base_cmd = [str(py), "-m", "pip", "install", "-r", str(req), "--disable-pip-version-check", "--prefer-binary"]
        try:
            _run(base_cmd + ["-i", "https://mirrors.aliyun.com/pypi/simple/", "--trusted-host", "mirrors.aliyun.com"],
                 "从阿里云镜像安装 flowocr（约 1.9GB）")
        except Exception as e:
            if stop_ev.is_set():
                raise
            log(f"[重试] 镜像安装失败：{e}，回退 PyPI 官方源")
            _run(base_cmd, "从 PyPI 官方源安装 flowocr")
        log("[FlowOCR] 运行环境安装完成")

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
            try:
                gh_url = _github_release_asset("GyanD/codexffmpeg",
                                               lambda n: n.endswith(".zip") and "essentials_build" in n)
            except Exception as e:
                log(f"[运行时] 获取 ffmpeg 版本信息失败：{e}")
                raise RuntimeError("无法获取 ffmpeg 发行信息，请检查网络后重试") from e
            _download_github(gh_url, zip_path, "ffmpeg 运行时压缩包", log, prog, stop_ev)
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
                gh_url = _github_release_asset("ggml-org/llama.cpp",
                                               lambda n: n.endswith(".zip") and "win-vulkan-x64" in n)
                zip_path = tmp / Path(gh_url).name
                _download_github(gh_url, zip_path, "llama.cpp Vulkan 压缩包", log, prog, stop_ev)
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
                log("[运行时] 可手动下载 llama.cpp 发布包：https://github.com/ggml-org/llama.cpp/releases")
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
        tc = self._card(page, "界面主题（8 套）", "选择即生效并自动保存")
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
        self.cb_theme.bind("<<ComboboxSelected>>", lambda e: self._on_theme_selected())
        self._update_theme_swatches()

        c1 = self._card(page, "界面字体与字号", "")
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
        self.var_font_preview = tk.StringVar(value="预览：你好，KoeSub 0123")
        self.lbl_font_preview = tk.Label(c1, textvariable=self.var_font_preview, bg=C_SOFT, fg=C_TEXT, font=F(10), anchor="w", padx=12, pady=10)
        self.lbl_font_preview.pack(fill="x", pady=(10, 0))
        self.cb_font_family.bind("<<ComboboxSelected>>", lambda e: self._update_font_preview())
        self.cb_font_size.bind("<<ComboboxSelected>>", lambda e: self._update_font_preview())

        c2 = self._card(page, "看板娘、桌面萌宠与鼠标光标", "")
        self.var_show_mascot = tk.BooleanVar(value=bool(GUI_PREFS.get("show_mascot", True)))
        self.var_desktop_pet = tk.BooleanVar(value=bool(GUI_PREFS.get("desktop_pet", True)))
        self.var_pet_walk = tk.BooleanVar(value=bool(GUI_PREFS.get("pet_walk", True)))
        self.var_pet_sound = tk.BooleanVar(value=bool(GUI_PREFS.get("pet_sound", True)))
        self.var_custom_cursor = tk.BooleanVar(value=bool(GUI_PREFS.get("custom_cursor", True)))
        NiceCheck(c2, text="显示看板娘", variable=self.var_show_mascot,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2").pack(anchor="w", pady=(3, 1))
        NiceCheck(c2, text="启用桌面萌宠（左键摸头、按住拖动拎起）", variable=self.var_desktop_pet,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2").pack(anchor="w", pady=(3, 1))
        prow = tk.Frame(c2, bg=C_CARD)
        prow.pack(fill="x", pady=2)
        NiceCheck(prow, text="自动散步 / 打盹", variable=self.var_pet_walk,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2").pack(side="left")
        NiceCheck(prow, text="互动音效", variable=self.var_pet_sound,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2").pack(side="left", padx=(18, 0))
        tk.Label(prow, text="桌宠大小", bg=C_CARD, fg=C_TEXT, font=F(9)).pack(side="left", padx=(18, 0))
        _pet_size_label = {"s": "小", "m": "中", "l": "大"}.get(str(GUI_PREFS.get("pet_scale", "m")), "中")
        self.var_pet_scale = tk.StringVar(value=_pet_size_label)
        self.cb_pet_scale = ttk.Combobox(prow, textvariable=self.var_pet_scale, values=["小", "中", "大"], state="readonly", width=5)
        self.cb_pet_scale.pack(side="left", padx=(6, 0))
        self.cb_pet_scale.bind("<<ComboboxSelected>>", lambda e: self._apply_pet_controls_now())
        self.chk_custom_cursor = NiceCheck(c2, text="启用金色光标与手型交互", variable=self.var_custom_cursor,
                                                 bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2")
        self.chk_custom_cursor.pack(anchor="w", pady=(3, 1))
        for _v in (self.var_pet_walk, self.var_pet_sound):
            try:
                _v.trace_add("write", lambda *_: self._apply_pet_controls_now())
            except Exception:
                pass
        self._appearance_preview = self._load_photo_fit("pet_preview.png", 560, 100)
        if self._appearance_preview is not None:
            tk.Label(c2, image=self._appearance_preview, bg=C_CARD).pack(anchor="w", pady=(8, 0))

        lc = self._card(page, "工作区布局", "")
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
        NiceCheck(l2, text="显示侧边导航栏", variable=self.var_layout_side, bg=C_CARD, activebackground=C_CARD,
                       selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w").pack(side="left")
        NiceCheck(l2, text="显示预览页快捷键卡片", variable=self.var_layout_shortcut, bg=C_CARD, activebackground=C_CARD,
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
            self.var_status.set("工作区布局已应用并保存")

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

    def _apply_pet_controls_now(self):
        """外观页里的桌宠开关/大小即时生效（无需重启）。"""
        pet = getattr(self, "_pet", None)
        if pet is None:
            return
        try:
            pet.set_walk_enabled(bool(self.var_pet_walk.get()))
            pet.set_sound_enabled(bool(self.var_pet_sound.get()))
            key = {"小": "s", "中": "m", "大": "l"}.get(self.var_pet_scale.get(), "m")
            pet.set_scale(key)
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
        g["desktop_pet"] = bool(self.var_desktop_pet.get())
        g["pet_walk"] = bool(self.var_pet_walk.get())
        g["pet_sound"] = bool(self.var_pet_sound.get())
        g["pet_scale"] = {"小": "s", "中": "m", "大": "l"}.get(self.var_pet_scale.get(), "m")
        g["custom_cursor"] = bool(self.var_custom_cursor.get())
        g["theme"] = dict(THEME_CHOICES).get(self.var_theme_label.get(), "studio")
        try:
            save_config(cfg)
        except Exception as e:
            messagebox.showerror("KoeSub", f"保存失败：{e}", parent=self)
            return
        try:
            GUI_PREFS["pet_walk"] = bool(self.var_pet_walk.get())
            GUI_PREFS["pet_sound"] = bool(self.var_pet_sound.get())
            GUI_PREFS["pet_scale"] = {"小": "s", "中": "m", "大": "l"}.get(self.var_pet_scale.get(), "m")
            self._apply_pet_prefs(bool(self.var_desktop_pet.get()))
            self._apply_pet_controls_now()
        except Exception:
            pass
        if messagebox.askyesno("KoeSub", "外观设置已保存，是否立即重启界面使其全部生效？", parent=self):
            self._restart_gui()

    def _reset_appearance(self):
        self.var_font_family.set(_DEFAULT_UI_FONT)
        self.var_font_size.set("10")
        self.var_show_mascot.set(True)
        self.var_desktop_pet.set(True)
        self.var_pet_walk.set(True)
        self.var_pet_sound.set(True)
        self.var_pet_scale.set("中")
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
        tk.Label(left, text=f"字幕识别与翻译工具    {VERSION}", bg=C_CARD, fg=C_ACCENT,
                 font=F(10, True)).pack(anchor="w", pady=(2, 14))

        intro = (
            "本地语音识别与硬字幕 OCR，配合本地模型完成翻译，导出 SRT / ASS。"
        )
        tk.Label(left, text=intro, bg=C_CARD, fg=C_TEXT, font=F(10), wraplength=560, justify="left").pack(anchor="w")

        tk.Label(left, text="作者", bg=C_CARD, fg=C_MUTED, font=F(9, True)).pack(anchor="w", pady=(16, 2))
        tk.Label(left, text="Jamekriss（GitHub）", bg=C_CARD, fg=C_TEXT, font=F(10)).pack(anchor="w")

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
            row.pack(anchor="w", pady=(3, 1))
            lb = tk.Label(row, text=text, bg=C_CARD, fg=C_ACCENT, cursor="hand2", font=(UI_FONT, max(7, 10 + FONT_DELTA), "underline"))
            lb.pack(side="left")
            lb.bind("<Button-1>", lambda e, u=url: self._open_url(u))

        tk.Label(left, text="遵循仓库 LICENSE；第三方模型归各自权利人所有。", bg=C_CARD, fg=C_MUTED,
                 font=F(8), wraplength=560, justify="left").pack(anchor="w", pady=(14, 0))

        self._about_mascot = self._load_photo_fit("mascot_about.png", 250, 300) if GUI_PREFS.get("show_mascot", True) else None
        if self._about_mascot is not None:
            tk.Label(right, image=self._about_mascot, bg=C_CARD, bd=0).pack(pady=(0, 4))
            tk.Label(right, text="看板娘 · 艾莉西亚", bg=C_CARD, fg=C_MUTED, font=F(8)).pack(pady=(0, 10))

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
            tk.Label(right, text="支付宝收款码", bg=C_SOFT, fg=C_MUTED,
                     font=F(9), padx=14, pady=28, justify="center").pack(pady=4)
        tk.Label(right, text="感谢支持", bg=C_CARD, fg=C_MUTED, font=F(8)).pack(pady=(2, 0))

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
                    self._apply_live_cues(payload, from_file=True)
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
                    self._pet_notify("run_done" if rc == 0 else "run_fail")
                    self._append("\n✔ 处理完成。\n" if rc == 0 else f"\n✘ 进程结束，返回码 {rc}，请查看日志。\n")
                    if rc == 0:
                        self._locate_latest_output()
                        self._sync_preview_video()
                        self._load_preview(auto=True)
                        self.show_page("preview")
                        if self.preview_cues:
                            self._select_idx(0, seek=True)
                        self.var_status.set(f"完成 · 已进入预览校对（共 {len(self.preview_cues)} 条）")
                        self._pet_notify("preview")
                elif kind == "dl_log":
                    if hasattr(self, "dl_log"):
                        self.dl_log.insert("end", payload)
                        self.dl_log.see("end")
                    self._append(payload)
                elif kind == "dl_prog":
                    label, done, total = payload
                    now = time.time()
                    hist = getattr(self, "_dl_hist", None)
                    if not isinstance(hist, list):
                        hist = self._dl_hist = []
                    if hist and label != hist[-1][2]:
                        hist.clear()
                    hist.append((now, done, label))
                    while len(hist) > 2 and now - hist[0][0] > 2.5:
                        hist.pop(0)
                    speed = 0.0
                    if len(hist) >= 2 and hist[-1][0] - hist[0][0] > 0.2:
                        db = done - hist[0][1]
                        if db >= 0:
                            speed = db / (hist[-1][0] - hist[0][0]) / 1048576.0
                    self._dl_speed = speed
                    sp = f"{speed:.1f} MB/s"
                    def _dur(sec: float, ceil_min: bool = False) -> str:
                        sec = max(0.0, float(sec))
                        if sec < 60:
                            return f"{max(1, int(sec))} 秒"
                        m = math.ceil(sec / 60.0) if ceil_min else int(sec // 60)
                        return f"{m} 分钟"
                    def _dur_clock(sec: float) -> str:
                        sec = max(0.0, float(sec))
                        if sec < 60:
                            return f"{max(1, int(sec))} 秒"
                        return f"{int(sec // 60)}:{int(sec % 60):02d}"
                    t0 = getattr(self, "_dl_t0", None) or now
                    elapsed = max(0.0, now - t0)
                    if total:
                        pct = min(100.0, done * 100.0 / total)
                        self.dl_pb["value"] = pct
                        eta = ""
                        rem_sec = None
                        if speed > 0.01 and done < total:
                            rem_sec = (total - done) / (speed * 1048576.0)
                            eta = f" · 还剩 {_dur_clock(rem_sec)}"
                        head = (f"{label}  {done/1e9:.2f}/{total/1e9:.2f} GB  {pct:.1f}%  ·  {sp}"
                                if total >= 1_000_000_000 else
                                f"{label}  {done/1e6:.1f}/{total/1e6:.1f} MB  {pct:.1f}%  ·  {sp}")
                        self.var_dl_status.set(f"{head}  ·  已下载 {_dur_clock(elapsed)}{eta}")
                        # ---- 萌宠不定时播报下载进度（三行气泡，独立于普通气泡，走动时不消失）
                        pet = getattr(self, "_pet", None)
                        if pet is not None and rem_sec is not None and done < total:
                            next_at = getattr(self, "_dl_pet_next", 0.0) or 0.0
                            if label != getattr(self, "_dl_pet_label", ""):
                                self._dl_pet_label = label
                                next_at = min(next_at, now + random.uniform(0.8, 1.8))
                            if now >= next_at:
                                short = label if len(label) <= 22 else label[:21] + "…"
                                if total >= 1_000_000_000:
                                    size_line = f"已下载 {done/1e9:.2f} GB · 还剩 {(total-done)/1e9:.2f} GB"
                                else:
                                    size_line = f"已下载 {done/1e6:.0f} MB · 还剩 {(total-done)/1e6:.0f} MB"
                                bubble = (f"⏳ {short}\n"
                                          f"已下载 {_dur(elapsed)} · 还剩 {_dur(rem_sec, ceil_min=True)}\n"
                                          f"{size_line}")
                                try:
                                    pet.set_download_status(bubble, seconds=random.uniform(11.0, 16.0))
                                except Exception:
                                    pass
                                self._dl_pet_next = now + random.uniform(15.0, 34.0)  # 不定时：每次间隔不同
                    else:
                        self.var_dl_status.set(f"{label}  {done/1e6:.1f} MB  ·  {sp}  ·  已下载 {_dur_clock(elapsed)}")
                elif kind == "dl_done":
                    ok, tasks = payload
                    self.dl_busy = False
                    self.btn_dl.configure(state="normal")
                    self.btn_dl_stop.configure(state="disabled")
                    pet = getattr(self, "_pet", None)
                    if pet is not None:
                        try:
                            pet.set_download_status(None)
                        except Exception:
                            pass
                    self._pet_notify("dl_done" if ok else "dl_fail")
                    if ok:
                        self.dl_pb["value"] = 100
                        self.var_dl_status.set("全部安装完成 ✔")
                        self._refresh_model_status()
                        self._append("\n[安装] 完成。\n")
                    else:
                        self.var_dl_status.set("未完成或已取消（查看日志）")
                        self._append("\n[安装] 未完成或已取消。\n")
        except queue.Empty:
            pass
        pending = getattr(self, "_pending_theme", None)
        if pending and not getattr(self, "dl_busy", False) and not (self.proc is not None and self.proc.poll() is None):
            self._pending_theme = None
            try:
                self._rebuild_ui_for_theme(pending)
            except Exception:
                pass
        self._poll_after = self.after(100, self._poll)

    def _pick_file(self):
        p = filedialog.askopenfilename(parent=self, title="选择视频", filetypes=[("视频文件", "*.mp4 *.mkv *.m4v *.avi *.mov *.webm *.flv *.wmv *.ts *.m2ts"), ("所有文件", "*.*")])
        if p:
            self.var_target.set(p)
            self._pet_notify("file_ready")

    def _pick_dir(self):
        p = filedialog.askdirectory(parent=self, title="选择视频所在文件夹")
        if p:
            self.var_target.set(p)
            self._pet_notify("file_ready")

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

    def _build_command(self, target: str):
        label = self.var_mode_label.get()
        mode = next((k for name, k, _ in ASR_MODES if name == label), "asr")
        args: list[str]
        mt = dict(MT_CHOICES).get(self.var_mt.get(), "gal37vk")
        if mode == "asr":
            script = INIT / "batch_queue.py"
            eng = dict(ENGINES)[self.var_eng.get()]
            lang = dict(LANGS)[self.var_lang.get()]
            fmt = dict(FMTS)[self.var_fmt.get()]
            args = [target, "--engine", eng, "--mo", lang, "--fmt", fmt, "--same-dir", "--flat", "--par", "2", "--mt", mt, "--preset", "11", "--models", "tw"]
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
                return None
            script = INIT / "galgame_combo.py"
            backend = "moss" if self.var_gal_backend.get().startswith("MOSS") else "cohere"
            args = [target, "--backend", backend, "--mode", "fuse", "--mt", mt, "--preset", "11"]
            if self.var_force.get():
                args += ["--fresh"]
        if not script.exists():
            messagebox.showerror("KoeSub", f"找不到脚本：{script}")
            return None
        return [str(PY), "-X", "utf8", str(script)] + args

    def _run(self):
        target = self.var_target.get().strip().strip('"')
        if not target or not Path(target).exists():
            messagebox.showwarning("KoeSub", "请先选择存在的视频文件或文件夹。")
            return
        if self.proc is not None:
            return
        py = Path(PY)
        has_env = (BASE / "env").exists() or bool(os.environ.get("KOESUB_PYTHON", "").strip())
        if not py.exists() and not shutil.which(str(PY)):
            messagebox.showwarning("KoeSub", "未找到 Python 运行环境。\n请先运行 scripts\\setup_env.bat 完成一次性环境安装，或设置环境变量 KOESUB_PYTHON 指向可用的 Python。")
            return
        if getattr(sys, "frozen", False) and not has_env:
            messagebox.showwarning("KoeSub", "未检测到 Python 依赖环境（env / env_cohere）。\n请先运行 scripts\\setup_env.bat 完成安装。")
            return
        cmd = self._build_command(target)
        if not cmd:
            return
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
        self._pet_notify("run_start")
        self.var_status.set("运行中…（进程输出中的字幕时间轴会实时显示在「预览·时间轴·校对导出」页）")
        self.task_pb.pack(fill="x", pady=(0, 6))
        self.task_pb.start(12)
        run_target = Path(target)
        self._live_active = True
        self._live_cues = []
        self._live_log_cues = []
        self._live_file_cues = []
        self._live_sig = None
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
        else:
            self._sync_preview_video()
        self.var_preview.set("识别中：等待第一条字幕出现…（视频、音轨与时间轴已就绪，完成后自动进入校对）")
        self.show_page("preview")
        if run_target.is_dir():
            self._sync_preview_video()
        self._draw_timeline()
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
            self._live_log_cues.append([key[0], key[1], text, None])
            self._apply_live_cues()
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
                    q = pick_preferred_subtitle(good)
                    try:
                        parsed = parse_subtitle_file(q)
                    except Exception:
                        parsed = []
                    if parsed:
                        cues = [[c[0], c[1], c[2], c[3] if len(c) > 3 else None] for c in parsed]
                        sig = (len(cues), cues[-1][0], cues[-1][1], cues[-1][2], str(q))
                        if sig != last_sig:
                            last_sig = sig
                            self.q.put(("live_cues", cues))
            except Exception:
                pass
            time.sleep(1.0)

    def _apply_live_cues(self, cues=None, from_file: bool = False):
        """识别中实时同步：日志逐句（日语原文）与输出字幕文件（可能已双语）按时间合并，
        同一时间段优先使用文件里的完整/双语字幕，不被后到的单语日志覆盖。"""
        if not self._live_active:
            return
        try:
            norm = lambda seq: [list(c[:3]) + [c[3] if len(c) > 3 else None] for c in (seq or [])]
            if from_file:
                if not cues:
                    return
                self._live_file_cues = norm(cues)
            elif cues is not None:
                self._live_log_cues = norm(cues)
            log_cues = self._live_log_cues or []
            file_cues = self._live_file_cues or []
            if file_cues:
                merged = [list(c) for c in file_cues]
                fspans = [_cue_times(c[0], c[1], fallback=0.0) for c in file_cues]
                for lc in log_cues:
                    a, b = _cue_times(lc[0], lc[1], fallback=0.0)
                    dup = False
                    for fa, fb in fspans:
                        if (min(b, fb) - max(a, fa) > 0.2) or abs(a - fa) < 0.25:
                            dup = True
                            break
                    if not dup:
                        merged.append(list(lc))
                merged.sort(key=lambda c: _cue_times(c[0], c[1], fallback=0.0)[0])
            else:
                merged = [list(c) for c in log_cues]
            if not merged:
                return
            sig = (len(merged), merged[-1][0], merged[-1][1], merged[-1][2],
                   tuple(merged[-1][3]) if merged[-1][3] else None)
            if sig == getattr(self, "_live_sig", None):
                return
            self._live_sig = sig
            self.preview_cues = merged
            self._live_cues = self.preview_cues
            self._preview_selected = None
            self._render_preview()
            self._draw_timeline()
            self._update_overlay()
            n = len(self.preview_cues)
            self.var_preview.set(f"识别中：已实时出现 {n} 条字幕（完成后自动载入成片字幕）")
            self.var_cue_count.set(f"识别中 · 已出现 {n} 条")
            focus = self.focus_get()
            editing = isinstance(focus, (tk.Text, tk.Entry, ttk.Combobox))
            if not self._preview_playing and self.preview_video:
                if not editing:
                    self._select_idx(n - 1, seek=True)
                else:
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