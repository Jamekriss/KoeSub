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
import unicodedata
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

def vocab_norm_text(s):
    """词表搜索归一化：全半角、大小写、空格和标点全部忽略。"""
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    return re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)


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
if str(INIT) not in sys.path:
    sys.path.insert(0, str(INIT))
try:
    import lang_support as LS
except Exception:
    LS = None
CONFIG_PATH = BASE / "config.json"
IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
_DEFAULT_UI_FONT = "Microsoft YaHei UI" if IS_WIN else ("PingFang SC" if IS_MAC else "TkDefaultFont")
UI_FONT = _DEFAULT_UI_FONT
FONT_DELTA = 0
MONO_FONT = "Consolas" if IS_WIN else "Monospace"
# 视频缩放档位（仿 Aegisub：12.5% 步进，100% = 完整显示整帧，>100% 放大裁切可拖动，最高 800%）
VIDEO_ZOOM_STEPS = (1.0, 1.125, 1.25, 1.375, 1.5, 1.625, 1.75, 1.875, 2.0, 2.25, 2.5, 2.75, 3.0, 3.5, 4.0, 4.5, 5.0, 6.0, 7.0, 8.0)

# 预览页默认三区布局（照用户截图：左视频 ≈45% 宽，右侧「音频频谱 + 手动校对」≈55%；
# 上方区域 ≈62% 高，下方字幕表 ≈38%。全部按比例存，不按固定像素，任何窗口尺寸/最大化都三区同屏）
PREVIEW_SPLIT_RATIO_DEFAULT = 0.57
PREVIEW_VSASH_RATIO_DEFAULT = 0.67
PREVIEW_GRID_ROWS_DEFAULT = 5      # 下方字幕表默认固定露出 5 行（同 Aegisub 字幕网格默认高度，不再每次手动拖）


PROGRESS_TRACK = "#4a4f58"   # 视频进度条轨道（深灰）
PROGRESS_FILL = "#ff8a1e"    # 视频进度条已播放部分（亮橙，深色界面里很显眼）
VERSION = "v0.7.4"
GUI_PREFS = {
    "font_family": UI_FONT,
    "font_size": 10,
    "custom_cursor": True,
    "show_mascot": True,
    "desktop_pet": True,
    "pet_scale": "m",
    "pet_walk": True,
    "pet_sound": True,
    "pet_company": True,
    "language": "zh-CN",
    "download_source": "auto",
    "theme": "studio",
    "export_auto_dir": True,
    "export_style": "bi",
    "hide_txt_json": False,
    "vocab_visible_series": [],
    "vocab_hidden_globals": [],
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
    try:
        split_ratio = float(lay.get("preview_split_ratio") or PREVIEW_SPLIT_RATIO_DEFAULT)
    except Exception:
        split_ratio = PREVIEW_SPLIT_RATIO_DEFAULT
    split_ratio = max(0.20, min(0.85, split_ratio))
    try:
        vsash_ratio = float(lay.get("vsash_ratio") or PREVIEW_VSASH_RATIO_DEFAULT)
    except Exception:
        vsash_ratio = PREVIEW_VSASH_RATIO_DEFAULT
    vsash_ratio = max(0.24, min(0.90, vsash_ratio))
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
        "pet_company": bool(g.get("pet_company", True)),
        "language": (i18n.normalize(g.get("language")) if i18n is not None else "zh-CN"),
        "show_shortcut_card": bool(lay.get("show_shortcut_card", True)),
        "sidebar_visible": bool(lay.get("sidebar_visible", True)),
        "preview_split": split,
        "preview_split_ratio": split_ratio,
        "vsash_ratio": vsash_ratio,
        "layout_preset": str(lay.get("preset") or "standard"),
        "download_source": str(g.get("download_source") or "auto"),
        "theme": str(g.get("theme") or "studio"),
        "export_auto_dir": bool(g.get("export_auto_dir", True)),
        "export_style": str(g.get("export_style") or "bi") if str(g.get("export_style") or "bi") in ("bi", "s", "t", "all", "ja") else "bi",
        "hide_txt_json": bool(g.get("hide_txt_json", False)),
        "nsfw_consent": bool(g.get("nsfw_consent", False)),
        "nsfw_mode": bool(g.get("nsfw_mode", False)) and bool(g.get("nsfw_consent", False)),
        "vocab_visible_series": [str(x) for x in (g.get("vocab_visible_series") or []) if str(x).strip()] if isinstance(g.get("vocab_visible_series"), list) else [],
        "vocab_hidden_globals": [str(x) for x in (g.get("vocab_hidden_globals") or []) if str(x).strip()] if isinstance(g.get("vocab_hidden_globals"), list) else [],
    }



try:
    import env_check as _ENV_CHECK
except Exception:  # 打包环境未包含 env_check 时退回内置逻辑
    _ENV_CHECK = None

ENV_DIAG = None


def python_exe() -> Path:
    """返回一个真正能启动的解释器；优先 KOESUB_PYTHON -> 项目 env -> 系统 Python。

    关键：若项目 env 的文件存在但已损坏（例如从别的电脑拷来，pyvenv.cfg 的
    home 指向不存在的 Python），不静默拿它启动，而是把诊断写进 ENV_DIAG，
    由 _run() 弹窗给出明确修复指引，避免只看到晦涩的 "No Python at ... 103"。
    """
    global ENV_DIAG
    if _ENV_CHECK is not None:
        py, ENV_DIAG = _ENV_CHECK.resolve_python(BASE)
        if py is not None:
            return py
        blocked = ENV_DIAG.get("blocked_env")
        if blocked:
            return Path(blocked["path"])   # 保留原路径，_run() 会拦截并弹窗
        return Path("python")

    # 兜底（env_check 不可用时）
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
    ("正片 ASR：原文识别 + 翻译", "asr", "语音识别转写后接本地翻译；C2 快 / MOSS 准，直接输出双语字幕"),
    ("硬字幕 OCR：只识别原文", "ocr", "只做画面文字识别、不翻译；可选字幕轨/整页，输出 ASS / SRT 原文"),
    ("硬字幕 OCR：原文 + 翻译", "ocr_tr", "先 OCR 识别原文，再本地翻译；单模型直出，或四款模型并排对照"),
    ("Galgame：OCR + ASR 融合 / 对照", "galgame", "OCR 画面文字 + ASR 语音识别：可融合一条，也可原文+译文双轨对照"),
    ("多语言 ASR：原文识别 + 翻译", "multi", "韩语/英语/日语等：Whisper/Cohere/MOSS 识别，再翻译到目标语言"),
]
GAL_TRACK_CHOICES = [
    ("融合：OCR + ASR 合成一条（原文 + 译文）", "fuse"),
    ("双轨对照：OCR / ASR「原文 + 译文」", "bi"),
    ("双轨对照：OCR / ASR「只要原文」", "source"),
    ("双轨对照：OCR / ASR「只要译文」", "zh"),
    ("双轨对照：OCR / ASR「只要译文·都在底部」", "zh_bottom"),
]
ENGINES = [
    ("C2 高速（Cohere 2.0 + 翻译）", "cohere"),
    ("MOSS 精修（质量优先，含共识）", "moss"),
    ("MOSS 快速（跳过共识 + 翻译）", "moss_fast"),
    ("TW 旧流程（TransWithAI）", "tw"),
]
MULTI_ENGINES = [
    ("Whisper large-v3-turbo（多语言推荐 · 快）", "turbo"),
    ("Whisper large-v3（质量优先）", "v3"),
    ("Cohere C2 2.0（14 语种 · 极速）", "c2"),
    ("Cohere C2 2.0 Nano（14 语种 · 最快）", "c2nano"),
    ("MOSS 0.9B（中/日/韩/英）", "moss"),
]
# 多语言识别引擎的型号名与优缺点备注（备注按源语言显示，选中后写入下拉文本）
MULTI_ENGINE_MODELS = {
    "turbo": "Whisper large-v3-turbo",
    "v3": "Whisper large-v3",
    "c2": "Cohere C2 2.0",
    "c2nano": "Cohere C2 2.0 Nano",
    "moss": "MOSS 0.9B",
}
MULTI_ENGINE_NOTES = {
    "turbo": {
        "ko": "韩语转写快 · 实测 CER 0；缺点：安静段/伴奏处可能幻听、重复或无中生有",
        "default": "多语言推荐 · 快；缺点：安静段/伴奏处可能幻听、重复或无中生有",
    },
    "v3": {
        "ko": "韩语质量优先 · 较慢；缺点：安静段/伴奏处也可能幻听或重复",
        "default": "质量优先 · 较慢；缺点：安静段/伴奏处也可能幻听或重复",
    },
    "c2": {
        "ko": "韩语备选 · 14 语种极速；缺点：歌词和长段稳定性仍需人工校对",
        "default": "14 语种 · 极速；缺点：歌词和长段稳定性仍需人工校对",
    },
    "c2nano": {
        "ko": "韩语备选 · 14 语种最快；缺点：精度略低于 C2 标准版",
        "default": "14 语种 · 最快；缺点：精度略低于 C2 标准版",
    },
    "moss": {
        "ko": "韩语备选 · 较稳；缺点：只支持中/日/韩/英四种语言",
        "default": "中/日/韩/英 · 较稳；缺点：只支持这四种语言",
    },
}


def multi_engine_options(src_code: str) -> list[tuple[str, str]]:
    """返回带优缺点备注的多语言识别引擎项：[(显示文本, 内部代码)]。"""
    is_ko = str(src_code or "") == "ko"
    out = []
    for name, code in MULTI_ENGINES:
        note = MULTI_ENGINE_NOTES[code]["ko" if is_ko else "default"]
        out.append((f"{MULTI_ENGINE_MODELS[code]}（{i18(note)}）", code))
    return out
LANGS = [("简日双语", "bi"), ("简体中文", "s"), ("繁体中文", "t"), ("日文原文", "ja"), ("全部语言（分类归档）", "all")]
EXPORT_STYLES = [
    ("双语（原文 + 中文）", "bi"),
    ("简体中文", "s"),
    ("繁体中文", "t"),
    ("只要原文（日/韩/其他语言）", "ja"),
    ("都要（双语 / 简体 / 繁体 / 原文）", "all"),
]
EXPORT_SUFFIX = {"bi": "bi", "bi_ko": "ko-zh", "bi_other": "other-zh", "s": "zh-Hans", "t": "zh-Hant", "ja": "ja", "ko": "ko", "other": "other"}
FMTS = [("SRT", "srt"), ("ASS", "ass"), ("SRT + ASS", "srt,ass")]
MT_CHOICES = [
    ("Sakura-Galtransl-7B-v3.7（Vulkan）", "gal37vk"),
    ("GalTransl-v4-4B（更快 · Vulkan）", "gal4vk"),
    ("GalTransl-7B-v2.6（经典 · Vulkan）", "galvk"),
    ("Hy-MT3-7B（备选 · Vulkan）", "hymt7"),
    ("Hy-MT3-30B（最慢 · 质量优先）", "hymt"),
    ("Qwen3-VL-8B（通用多语）", "qwen3vl8bvk"),
]
OCR_MODES = [("对话 / 字幕轨道", "track"), ("整页识别（漫画 / 说明页）", "page")]
OCR_FMTS = [("ASS", "ass"), ("SRT", "srt"), ("ASS + SRT", "ass,srt")]
OCR_OUTPUTS = [
    ("中日双语（日文底部 + 中文底部）", "bi"),
    ("中日双语（顶部日文 + 底部中文）", "bi_tb"),
    ("中文单独（只要中文翻译）", "zh"),
    ("日文单独（只要日文原文）", "ja"),
]
OCR_ENGINES = [
    ("PP-OCRv6（默认，稳定快速）", "v6"),
    ("GLM-OCR Q8（识别/空格更强，较慢）", "glm"),
]
OCR_MT_CHOICES = [
    ("Sakura-Galtransl-7B-v3.7（Vulkan）", "gal37vk"),
    ("GalTransl-v4-4B（更快 · Vulkan）", "gal4vk"),
    ("GalTransl-7B-v2.6（经典 · Vulkan）", "galvk"),
    ("Hy-MT3-7B（备选 · Vulkan）", "hymt7"),
    ("四款模型并排对比（CSV + 译文对比.txt）", "all"),
]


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
        dict(name="Whisper large-v3-turbo", tag="按需 · 韩语转中文", path=mr / "asr" / "02_Whisper系" / "whisper" / "large-v3-turbo" / "model.bin"),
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
                  "MOSS-Transcribe-Diarize-0.9B", "Whisper large-v3-turbo", "PP-OCRv6 det", "PP-OCRv6 rec", "FlowOCR 运行环境")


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
    if not rows.get("Whisper large-v3-turbo", False):
        tasks.append("whisper_turbo")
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


def parse_srt_text(s: str, assume_src_first: bool = True) -> list[tuple]:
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
        flags = infer_cue_flags(text, assume_src_first=assume_src_first)
        cues.append((_srt_time(m.group(1)), _srt_time(m.group(2)), text, None, None, flags))
    return cues


def _ass_time(t: str) -> str:
    parts = t.strip().split(":")
    if len(parts) == 3:
        return f"{int(parts[0]):02d}:{parts[1]}:{parts[2]}"
    return t.strip()


def parse_ass_text(s: str) -> list[tuple]:
    """解析 ASS Dialogue，保留每行所属音轨 flag：0=原声/日文轨（顶部），1=译文/中文轨（底部）。
    生成器输出的 JA / Default 两条 Dialogue 即使文字同为纯汉字（如 桔梗 / 桔梗），
    也按样式 flag 保留，不再靠“是否含假名”猜语言。"""
    raw = []
    for line in s.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        raw_text = parts[9]
        top_align = raw_text.lstrip().startswith("{\\an8}")
        pm = re.search(r"\\pos\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)", raw_text)
        pos = (int(round(float(pm.group(1)))), int(round(float(pm.group(2))))) if pm else None
        text = re.sub(r"\{[^}]*\}", "", raw_text)
        text = text.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ").strip()
        style = parts[3].strip()
        raw.append((_ass_time(parts[1]), _ass_time(parts[2]), text, pos, style, top_align))
    cues = []
    groups = {}
    order = []
    for st, en, text, pos, style, top_align in raw:
        if not text:
            continue
        key = (st, en)
        if key not in groups:
            groups[key] = {"lines": [], "positions": []}
            order.append(key)
        groups[key]["lines"].append((style, text, top_align))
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
        is_dual = any(_dual_line_layout(st, top) is not None for st, _tx, top in lines)
        if is_dual:
            # 双轨对照 ASS：保留每条原 Dialogue 的样式与上下轨（ASR日/中 + OCR日/中 四行）
            meta = [(st, tx, bool(top)) for st, tx, top in lines]
            txt = "\n".join(tx for _s, tx, _t in lines)
            flags = []
            for st, tx, top in lines:
                role = _dual_line_layout(st, top)
                fl = TRACK_SRC if (role and role[0] == "ja") else TRACK_TRANS
                n_ln = max(1, len([ln for ln in str(tx).split("\n") if ln.strip()]))
                flags.extend([fl] * n_ln)
            cues.append((key[0], key[1], txt, merged_pos, meta, flags))
            continue
        # 普通 ASS（含生成器的 JA + Default 双 Dialogue、单语字幕）：
        # 每行优先用样式对应的音轨 flag，样式未知才按文字兜底。
        pieces = []  # (flag, text_line)
        for style, text, top_align in lines:
            fl_explicit = _ass_style_flag_explicit(style, top_align)
            sub_lines = [ln.strip() for ln in str(text).split("\n") if ln.strip()] or [str(text).strip()]
            if fl_explicit is None:
                inferred = infer_cue_flags("\n".join(sub_lines))
                for ln, fl in zip(sub_lines, inferred):
                    pieces.append((fl, ln))
            else:
                for ln in sub_lines:
                    pieces.append((fl_explicit, ln))
        ja_lines = [tx for f, tx in pieces if f == 0]
        zh_lines = [tx for f, tx in pieces if f != 0]
        if ja_lines or zh_lines:
            txt = "\n".join(ja_lines + zh_lines)
            flags_out = [TRACK_SRC] * len(ja_lines) + [TRACK_TRANS] * len(zh_lines)
        else:
            txt = "\n".join(tx for _s, tx, _t in lines)
            flags_out = []
        cues.append((key[0], key[1], txt, merged_pos, None, flags_out))
    return cues

def parse_subtitle_file(path: Path) -> list[tuple]:
    try:
        s = path.read_text(encoding="utf-8-sig", errors="replace")
    except Exception:
        return []
    ext = path.suffix.lower()
    if ext == ".ass":
        return parse_ass_text(s)
    if ext == ".srt":
        nm = path.name.lower()
        assume_src_first = ".bilingual" not in nm
        cues = parse_srt_text(s, assume_src_first=assume_src_first)
        if nm.endswith(".ja.srt"):
            out = []
            for c in cues:
                n_ln = max(1, len([x for x in str(c[2]).split("\n") if x.strip()]))
                out.append((c[0], c[1], c[2], c[3], None, [TRACK_SRC] * n_ln))
            return out
        if nm.endswith(".zh.srt"):
            out = []
            for c in cues:
                n_ln = max(1, len([x for x in str(c[2]).split("\n") if x.strip()]))
                out.append((c[0], c[1], c[2], c[3], None, [TRACK_TRANS] * n_ln))
            return out
        return cues
    return []


def _dual_line_layout(style: str, top_align: bool = False):
    """双轨 ASS 的样式→(预览语言, 上/下轨)；兼容用户原样式与旧版自造样式。"""
    st = str(style or "").strip()
    if st in ("DefaultTop", "ASRJA"):
        return "ja", "top"
    if st in ("Default2", "OCRJA"):
        return "ja", "bottom"
    if st in ("ASRZH", "ASRZH_Top"):
        return "zh", "top"
    if st in ("Default1", "pink"):
        return "zh", "bottom"
    if st == "Default":
        # 仅带行内 \an8 的 Default 属于双轨顶部中文；普通单轨 Default 不能算双轨
        return ("zh", "top") if top_align else None
    return None


def _ass_style_flag_explicit(style: str, top_align: bool = False):
    """ASS 样式 → 音轨 flag：0=原声/日文轨，1=译文/中文轨；未知样式返回 None。"""
    role = _dual_line_layout(style, top_align)
    if role is not None:
        return TRACK_SRC if role[0] == "ja" else TRACK_TRANS
    st = str(style or "").strip()
    low = st.lower()
    if low in ("default", "zh", "cn", "trans", "translation") or "zh" in low or "cn" in low or "trans" in low or "中文" in st or "译文" in st:
        return TRACK_TRANS
    if low in ("ja", "jp", "source", "src") or "ja" in low or "jp" in low or "source" in low or "原文" in st or "日文" in st:
        return TRACK_SRC
    return None


def _is_dual_ass(path: Path) -> bool:
    """判断是否为双轨对比 ASS（对话实际使用双轨样式或 \\an8）。"""
    try:
        if Path(path).suffix.lower() != ".ass":
            return False
        txt = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except Exception:
        return False
    for line in txt.splitlines():
        if not line.startswith("Dialogue:"):
            continue
        parts = line.split(",", 9)
        if len(parts) < 10:
            continue
        style = parts[3].strip()
        if _dual_line_layout(style, False) is not None:
            return True
        if parts[9].lstrip().startswith("{\\an8}"):
            return True
    return False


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


def _hex_rgb(color, default=(59, 130, 246)):
    """把 #rrggbb / #rgb 颜色转成 (r, g, b)，识别失败返回 default（用于 numpy 位图着色）。"""
    try:
        s = str(color or "").strip()
        if s.startswith("#"):
            h = s[1:]
            if len(h) == 3:
                h = "".join(ch * 2 for ch in h)
            if len(h) >= 6:
                return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except Exception:
        pass
    return default


def cues_to_srt(cues) -> str:
    blocks = []
    for i, c in enumerate(cues, 1):
        st, en, tx = c[0], c[1], c[2]
        a, b = _cue_times(st, en, fallback=float(i - 1))
        text = str(tx).replace("\r\n", "\n").replace("\r", "\n").strip()
        blocks.append(f"{i}\n{sec_to_srt(a)} --> {sec_to_srt(b)}\n{text}\n")
    return "\n".join(blocks)


# 双语字幕样式（对齐 Aegisub 样式编辑器字段）：日文副轨 JA / 中文主轨 Default，
# 字体、字号、粗体/斜体/下划线/删除线、主色/次色/边框色/阴影色、边框、阴影、缩放、旋转、间距、
# 对齐方式、左/右/垂直边距、不透明背景、编码全部独立可调，并保存到 config.json 的 gui.sub_styles。
def _ja_default_font() -> str:
    """日文轨默认字体：优先选本机已装的日语字体（字形才正、不会发虚），没有则退回微软雅黑。"""
    try:
        fd = os.path.join((os.environ.get("WINDIR") or os.environ.get("SystemRoot") or ""), "Fonts")
        for fam, fn in (("Yu Gothic", "YuGothM.ttc"), ("Yu Gothic UI", "YuGothM.ttc"),
                        ("Meiryo", "meiryo.ttc"), ("MS Gothic", "msgothic.ttc")):
            if os.path.exists(os.path.join(fd, fn)):
                return fam
    except Exception:
        pass
    return "Microsoft YaHei"


SUB_STYLE_REV = 2
SUB_STYLE_DEFAULTS = {
    # 日文副轨默认：顶部居中（小键盘 8）+ 加粗 / 更大的字 / 更厚的描边，压在亮画面也看得清
    "ja": {"font": _ja_default_font(), "size": 42, "color": "#FFE9A8", "color2": "#FFFFFF",
           "outline": "#000000", "shadow": "#000000", "bold": 1, "italic": 0, "underline": 0,
           "strikeout": 0, "spacing": 1, "outline_w": 3.5, "shadow_w": 1.5, "scale_x": 100,
           "scale_y": 100, "angle": 0, "align": 8, "margin_l": 60, "margin_r": 60,
           "margin_v": 36, "opaque": 0, "encoding": 1},
    # 中文主轨默认：底部居中（2）
    "zh": {"font": "Microsoft YaHei", "size": 56, "color": "#FFFFFF", "color2": "#FFFFFF",
           "outline": "#000000", "shadow": "#000000", "bold": 1, "italic": 0, "underline": 0,
           "strikeout": 0, "spacing": 2, "outline_w": 3, "shadow_w": 1.5, "scale_x": 100,
           "scale_y": 100, "angle": 0, "align": 2, "margin_l": 60, "margin_r": 60,
           "margin_v": 48, "opaque": 0, "encoding": 1},
}
SUB_STYLE_KEYS = ("ja", "zh")


def _migrate_legacy_sub_styles(st: dict) -> None:
    """把旧版保存的字幕样式迁到 v0.6.6 语义（只改旧默认/明显有问题的值，用户自定义保留）：
    - 日文轨旧默认叠在中文上面（align=2, margin_v=122）→ 顶部居中 align=8, margin_v=36；
    - 旧配置里日文轨选到 Malgun Gothic（韩文字体，假名/汉字缺字形发虚）→ 换回日语字体；
    - 整套仍是旧默认外观（34 号、不加粗、2px 描边）→ 升级为新默认（更大、加粗、粗描边）。
    """
    try:
        ja = st.get("ja")
        if not isinstance(ja, dict):
            return
        dja = SUB_STYLE_DEFAULTS["ja"]
        fam = str(ja.get("font") or "").strip().lower()
        if fam in ("", "malgun gothic", "malgun gothic semilight"):
            ja["font"] = dja["font"]
        try:
            al = int(round(float(ja.get("align", 2))))
        except Exception:
            al = 2
        try:
            mv = float(ja.get("margin_v", 122))
        except Exception:
            mv = 122.0
        try:
            sz = float(ja.get("size", 34))
        except Exception:
            sz = 34.0
        if al == 2 and abs(mv - 122.0) < 0.5:
            ja["align"] = 8
            ja["margin_v"] = 36
        elif al == 8 and abs(mv - 122.0) < 0.5:
            ja["margin_v"] = 36
        try:
            ow = float(ja.get("outline_w", 2))
        except Exception:
            ow = 2.0
        try:
            sw = float(ja.get("shadow_w", 1))
        except Exception:
            sw = 1.0
        if abs(sz - 34.0) < 0.5 and not ja.get("bold") and abs(ow - 2.0) < 0.5:
            for k in ("size", "bold", "outline_w", "shadow_w", "color", "spacing"):
                ja[k] = dja[k]
        else:
            # 旧配置里日文轨描边偏细（2px）在大字号/亮画面下发虚 → 保底加到 3.5 / 阴影 1.5
            if ow < 3.5:
                ja["outline_w"] = 3.5
            if sw < 1.5:
                ja["shadow_w"] = 1.5
    except Exception:
        pass


def _default_sub_styles() -> dict:
    st = {"ja": dict(SUB_STYLE_DEFAULTS["ja"]), "zh": dict(SUB_STYLE_DEFAULTS["zh"]), "gap": 10}
    return st


def load_sub_styles() -> dict:
    """读取用户保存的字幕样式；旧配置缺字段时按默认值补齐，旧版默认值自动迁移。"""
    st = _default_sub_styles()
    try:
        cfg = read_config()
        saved = (cfg.get("gui") or {}).get("sub_styles") or {}
        if isinstance(saved, dict):
            for k in SUB_STYLE_KEYS:
                if isinstance(saved.get(k), dict):
                    for kk in SUB_STYLE_DEFAULTS[k]:
                        if kk in saved[k]:
                            st[k][kk] = saved[k][kk]
            try:
                st["gap"] = max(0, min(80, float(saved.get("gap", st["gap"]))))
            except Exception:
                pass
            try:
                rev = int(saved.get("rev", 1))
            except Exception:
                rev = 1
            if rev < SUB_STYLE_REV:
                _migrate_legacy_sub_styles(st)
    except Exception:
        pass
    return st


def save_sub_styles(st: dict) -> None:
    try:
        cfg = read_config()
        g = cfg.setdefault("gui", {})
        g["sub_styles"] = {"ja": dict(st["ja"]), "zh": dict(st["zh"]), "gap": float(st.get("gap", 10)),
                           "rev": SUB_STYLE_REV}
        save_config(cfg)
    except Exception:
        pass


SUB_STYLES = load_sub_styles()


_PIL_FONT_FILES = {
    "microsoft yahei": ("msyh.ttc", "msyhbd.ttc"), "微软雅黑": ("msyh.ttc", "msyhbd.ttc"),
    "simhei": ("simhei.ttf", "simhei.ttf"), "黑体": ("simhei.ttf", "simhei.ttf"),
    "simsun": ("simsun.ttc", "simsun.ttc"), "宋体": ("simsun.ttc", "simsun.ttc"),
    "nsimsun": ("simsun.ttc", "simsun.ttc"), "kaiti": ("simkai.ttf", "simkai.ttf"),
    "楷体": ("simkai.ttf", "simkai.ttf"), "fangsong": ("simfang.ttf", "simfang.ttf"),
    "arial": ("arial.ttf", "arialbd.ttf"), "segoe ui": ("segoeui.ttf", "segoeuib.ttf"),
    "meiryo": ("meiryo.ttc", "meiryob.ttc"), "meiryo ui": ("meiryo.ttc", "meiryob.ttc"),
    "yu gothic": ("YuGothM.ttc", "YuGothB.ttc"), "yu gothic ui": ("YuGothM.ttc", "YuGothB.ttc"),
    "yu gothic medium": ("YuGothM.ttc", "YuGothB.ttc"),
    "msgothic": ("msgothic.ttc", "msgothic.ttc"), "ms gothic": ("msgothic.ttc", "msgothic.ttc"),
    "ms mincho": ("msmincho.ttc", "msmincho.ttc"),
    "consolas": ("consola.ttf", "consolab.ttf"),
}


def _pil_load_font(family, px, bold=False):
    from PIL import ImageFont
    fam = str(family or "").strip().lower()
    wdir = (os.environ.get("WINDIR") or os.environ.get("SystemRoot") or "")
    cands = []
    if fam in _PIL_FONT_FILES:
        cands.append(os.path.join(wdir, "Fonts", _PIL_FONT_FILES[fam][1 if bold else 0]))
        cands.append(os.path.join(wdir, "Fonts", _PIL_FONT_FILES[fam][0]))
    if family:
        cands.append(str(family))
    cands += [os.path.join(wdir, "Fonts", "msyhbd.ttc" if bold else "msyh.ttc"),
              os.path.join(wdir, "Fonts", "msyh.ttc"), "simhei.ttf", "arial.ttf"]
    for c in cands:
        try:
            return ImageFont.truetype(c, max(4, int(px)))
        except Exception:
            continue
    try:
        return ImageFont.load_default()
    except Exception:
        return None


def _pil_hex(color, default=(255, 255, 255), alpha=255):
    try:
        h = str(color).strip().lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(alpha))
    except Exception:
        return (default[0], default[1], default[2], int(alpha))


def _pil_draw_styled_line(img, text, style, cx, cy, px_scale=0.8):
    """在 PIL RGBA 图像上按 ASS 样式绘制一行字幕：字体/字号/粗斜/描边/阴影/间距/
    水平垂直缩放/旋转/下划线/删除线/不透明背景全部生效（与导出 ASS 的 Style 字段一致）。"""
    from PIL import Image, ImageDraw
    size = float(style.get("size", 48)) * px_scale
    px = max(6, int(round(size * max(0.2, float(style.get("scale_y", 100)) / 100.0))))
    font = _pil_load_font(style.get("font"), px, bool(style.get("bold")))
    if font is None:
        return (0, 0)
    spacing = float(style.get("spacing", 0)) * px_scale
    outline_w = max(0.0, float(style.get("outline_w", 0)) * px_scale)
    shadow_w = max(0.0, float(style.get("shadow_w", 0)) * px_scale)
    widths = []
    for ch in text:
        try:
            widths.append(float(font.getlength(ch)))
        except Exception:
            widths.append(float(px))
    total_w = sum(widths) + spacing * max(0, len(text) - 1)
    try:
        asc, desc = font.getmetrics()
    except Exception:
        asc, desc = px, int(px * 0.25)
    line_h = asc + desc
    pad = int(max(10, outline_w + shadow_w + 8))
    sx = max(0.2, float(style.get("scale_x", 100)) / 100.0)
    layer = Image.new("RGBA", (max(8, int((total_w + pad * 2) * sx)), max(8, int(line_h + pad * 2))), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    def _put(x0, y0, fill, sw=0.0, sf=None):
        xx = x0
        for i, ch in enumerate(text):
            try:
                draw.text((xx, y0), ch, font=font, fill=fill, stroke_width=int(round(sw)), stroke_fill=sf or fill)
            except Exception:
                pass
            xx += widths[i] + spacing

    bx = float(pad)
    by = float(pad)
    main_col = _pil_hex(style.get("color", "#FFFFFF"))
    out_col = _pil_hex(style.get("outline", "#000000"))
    sh_col = _pil_hex(style.get("shadow", "#000000"), alpha=170)
    if shadow_w > 0:
        _put(bx + shadow_w, by + shadow_w, sh_col, sw=outline_w if not style.get("opaque") else 0, sf=sh_col)
    if style.get("opaque"):
        draw.rectangle((bx - 2, by, bx + total_w + outline_w, by + line_h + outline_w * 0.4), fill=out_col)
        _put(bx, by, main_col)
    elif outline_w > 0:
        _put(bx, by, main_col, sw=outline_w, sf=out_col)
    else:
        _put(bx, by, main_col)
    if style.get("underline"):
        yl = by + asc + max(1.0, px * 0.07)
        draw.line((bx, yl, bx + total_w, yl), fill=main_col, width=max(1, int(round(px * 0.06))))
    if style.get("strikeout"):
        ys = by + asc * 0.55
        draw.line((bx, ys, bx + total_w, ys), fill=main_col, width=max(1, int(round(px * 0.06))))
    angle = float(style.get("angle", 0))
    if abs(angle) > 0.01:
        try:
            layer = layer.rotate(-angle, expand=True, resample=Image.BICUBIC)
        except Exception:
            pass
    x = int(round(cx - layer.width / 2.0))
    y = int(round(cy - layer.height / 2.0))
    try:
        img.alpha_composite(layer, dest=(max(0, x), max(0, y)),
                            source=(max(0, -x), max(0, -y)))
    except Exception:
        try:
            img.paste(layer, (x, y), layer)
        except Exception:
            pass
    return layer.size


def _aligned_line_center(style, text, w, h, px_scale):
    """按 ASS 的 Alignment(小键盘 1~9) + MarginL/R/V 计算一行字幕在 w×h 画面里的中心点。"""
    al = _si(style.get("align", 2), 2)
    if al < 1 or al > 9:
        al = 2
    arow, acol = (al - 1) // 3, (al - 1) % 3
    try:
        size = float(style.get("size", 48)) * px_scale
        px = max(6, int(round(size)))
        font = _pil_load_font(style.get("font"), px, bool(style.get("bold")))
        tw = 0.0
        for ch in text:
            try:
                tw += float(font.getlength(ch))
            except Exception:
                tw += float(px)
        tw += float(style.get("spacing", 0)) * px_scale * max(0, len(text) - 1)
    except Exception:
        tw = len(text) * float(style.get("size", 48)) * px_scale * 0.9
    tw *= max(0.2, float(style.get("scale_x", 100)) / 100.0)
    th = float(style.get("size", 48)) * px_scale * max(0.2, float(style.get("scale_y", 100)) / 100.0)
    fx, fy = w / 1920.0, h / 1080.0
    try:
        ml = max(0.0, float(style.get("margin_l", 60))) * fx
    except Exception:
        ml = 0.0
    try:
        mr = max(0.0, float(style.get("margin_r", 60))) * fx
    except Exception:
        mr = 0.0
    try:
        mv = max(0.0, float(style.get("margin_v", 48))) * fy
    except Exception:
        mv = 0.0
    if acol == 0:
        cx = ml + tw / 2.0
    elif acol == 1:
        cx = w / 2.0
    else:
        cx = w - mr - tw / 2.0
    if arow == 0:
        cy = h - mv - th / 2.0
    elif arow == 1:
        cy = h / 2.0
    else:
        cy = mv + th / 2.0
    return cx, cy


def render_style_preview(styles, w=520, h=190):
    """样式编辑器实时预览：Aegisub 蓝灰棋盘格背景上，按各自 Alignment/Margin 绘制中日双语示例。"""
    from PIL import Image, ImageDraw
    w, h = max(60, int(w)), max(40, int(h))
    bg = Image.new("RGBA", (w, h), (108, 126, 148, 255))
    d = ImageDraw.Draw(bg)
    step = max(8, int(min(w, h) / 10))
    for yy in range(0, h, step):
        for xx in range(0, w, step):
            if ((xx // step) + (yy // step)) % 2 == 0:
                d.rectangle((xx, yy, xx + step - 1, yy + step - 1), fill=(118, 137, 160, 255))
    ja_s = styles.get("ja", {})
    zh_s = styles.get("zh", {})
    scale = 0.8 * min(1.0, w / 520.0)
    # 两行加起来超过预览高度就整体缩小，保证都能看到（位置仍按对齐/边距计算）
    need = (float(zh_s.get("size", 56)) + float(ja_s.get("size", 42))) * 1.15 * scale
    if need > h - 14:
        scale *= max(0.3, (h - 14) / max(1.0, need))
    for text, st in (("即使知道也停不下来", zh_s), ("わかっても止まらない", ja_s)):
        cx, cy = _aligned_line_center(st, text, w, h, scale)
        half = float(st.get("size", 42)) * scale * 0.55
        cy = max(4 + half, min(h - 4 - half, cy))
        _pil_draw_styled_line(bg, text, st, cx, cy, px_scale=scale)
    return bg.convert("RGB")


def _ass_hex(color: str, alpha: int = 0) -> str:
    try:
        h = str(color).strip().lstrip("#")
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return "&H%02X%02X%02X%02X" % (int(alpha) & 0xFF, b, g, r)
    except Exception:
        return "&H00000000"


def _si(v, default: int = 0) -> int:
    try:
        return int(round(float(v)))
    except Exception:
        return default


def _sf(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except Exception:
        return default


def _ass_style_def(name: str, s: dict) -> str:
    """按 ASS V4+ Styles 的 23 个字段输出完整样式定义（Aegisub 同款）。"""
    def _bool(k):
        return -1 if s.get(k) else 0
    return ("Style: %s,%s,%d,%s,%s,%s,%s,%d,%d,%d,%d,%d,%d,%.1f,%.1f,%d,%.1f,%.1f,%d,%d,%d,%d,%d" % (
        name, str(s.get("font", "Microsoft YaHei")), _si(s.get("size", 48), 48),
        _ass_hex(s.get("color", "#FFFFFF")), _ass_hex(s.get("color2", "#FFFFFF")),
        _ass_hex(s.get("outline", "#000000")), _ass_hex(s.get("shadow", "#000000"), 128),
        _bool("bold"), _bool("italic"), _bool("underline"), _bool("strikeout"),
        _si(s.get("scale_x", 100), 100), _si(s.get("scale_y", 100), 100),
        _sf(s.get("spacing", 0)), _sf(s.get("angle", 0)),
        3 if s.get("opaque") else 1, _sf(s.get("outline_w", 2)), _sf(s.get("shadow_w", 1)),
        _si(s.get("align", 2), 2), _si(s.get("margin_l", 60), 60), _si(s.get("margin_r", 60), 60),
        _si(s.get("margin_v", 48), 48), _si(s.get("encoding", 1), 1)))


def sub_lang_of_text(text: str) -> str:
    """判断一条字幕属于哪条轨：ja=原文/其他语言副轨（日/韩等通用），zh=中文主轨，bi=双语。"""
    ja, zh = split_cue_languages(str(text or ""))
    if ja and zh and ja.strip() != zh.strip():
        return "bi"
    if ja and not zh:
        return "ja"
    return "zh"


def _pair_code(label, pairs, default=None):
    """把界面显示文本反查为内部代码；兼容任意语言下已翻译的显示文本。"""
    if not isinstance(label, str):
        return default
    for _name, _code in pairs:
        if label == _name or label == i18(_name):
            return _code
        if i18n is not None and label in i18n.all_translations(_name):
            return _code
    return default


def cue_cps(cue) -> str:
    """字/秒（Aegisub 字幕表列）：文本字符数 ÷ 时长。"""
    try:
        a, b = _cue_times(cue[0], cue[1], fallback=0.0)
        dur = max(0.001, b - a)
        txt = str(cue[2]).replace("\n", "").replace("\r", "").replace(" ", "").replace("\u3000", "")
        v = len(txt) / dur
        return ("%.1f" % v) if v < 100 else str(int(round(v)))
    except Exception:
        return "-"


def cue_style_label(text: str, flags=None) -> str:
    """字幕表「样式」列：有 track_flags 时按音轨 flag 判断（0=原文轨，1=译文轨）。"""
    if flags:
        lang = cue_lang_from_flags(flags)
        return {"bi": "原文+Default", "ja": "原文", "zh": "Default"}.get(lang, "Default")
    return {"bi": "原文+Default", "ja": "原文", "zh": "Default"}.get(sub_lang_of_text(text), "Default")


def cues_to_ass(cues, hint: str | None = None) -> str:
    """导出 ASS：中日双语拆成两条独立 Dialogue（JA 小字在上一行 / Default 中文大字在下一行），
    各自样式独立字体/颜色/大小/间距/描边/阴影/对齐边距；拖动位置以块中心换算成两条 \\pos。"""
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
""" % (_ass_style_def("JA", ja_s), _ass_style_def("Default", zh_s))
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

    def _fn_fix(t: str) -> str:
        """韩语行强制用支持谚文的字体，避免日文字体缺字发虚。"""
        return ("{\\fnMalgun Gothic}" if _HANGUL_RE.search(str(t or "")) else "") + _fmt_text(t)

    for i, c in enumerate(cues, 1):
        st, en, tx = c[0], c[1], c[2]
        raw = str(tx).strip()
        flags = cue_flags(c)
        if hint == "zh":
            ja, zh = "", raw
        elif hint == "ja":
            ja, zh = raw, ""
        else:
            ja, zh = split_cue_by_flags(raw, flags) if flags else split_cue_languages(raw)
            if not ja and not zh:
                zh = raw
            if ja and zh and ja.strip() == zh.strip():
                zh = ""
        a, b = _cue_times(st, en, fallback=float(i - 1))
        t0, t1 = sec_to_ass(a), sec_to_ass(b)
        pos = _pos_of(c)
        if ja and zh:
            # 双语固定按样式定位：原文 JA 顶部居中，中文 Default 底部居中；不写 \pos，避免两行都被拉到同一边
            lines.append("Dialogue: 1,%s,%s,JA,,0,0,0,,%s" % (t0, t1, _fmt_text(ja)))
            lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (t0, t1, _fmt_text(zh)))
        elif zh:
            ov = "{\\an5\\pos(%d,%d)}" % pos if (pos and hint != "zh") else ""
            lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s%s" % (t0, t1, ov, _fmt_text(zh)))
        elif ja:
            ov = "{\\an5\\pos(%d,%d)}" % pos if pos else ""
            lines.append("Dialogue: 0,%s,%s,JA,,0,0,0,,%s%s" % (t0, t1, ov, _fmt_text(ja)))
        else:
            lines.append("Dialogue: 0,%s,%s,Default,,0,0,0,,%s" % (t0, t1, raw))
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 导出字幕：分语言 / 简繁转换
_KANA_RE = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
_HANGUL_RE = re.compile(r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]")
_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
_OTHER_RE = re.compile(r"[A-Za-z\u00c0-\u024f\u0370-\u03ff\u0400-\u04ff\u0600-\u06ff\u0e00-\u0e7f\u0900-\u097f]")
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
    if _HANGUL_RE.search(s):
        return s, ""          # 韩语原文（作为副字幕/原文轨，不当中文）
    if _OTHER_RE.search(s) and not _HAN_RE.search(s):
        return s, ""          # 其他语言原文（英/俄/法/德/西/泰等）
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


# ---------------------------------------------------------------------------
# 音轨 flag：字幕每条 cue 可带 track_flags（cue[5]），逐行标明所属音轨：
#   0 = 原声/日文轨（顶部显示，无论文字是否被 ASR 替换成中文或纯汉字）
#   1 = 译文/中文轨（底部显示）
# 双语一次给两个 flag（如 [0, 1]）；OCR+ASR 双轨双语给四个（如 [0, 1, 0, 1]）。
# 预览定位、样式列、导出 ASS/SRT 都以 flag 为准，不再靠文字是否含假名猜语言。
# ---------------------------------------------------------------------------
TRACK_SRC = 0
TRACK_TRANS = 1


def infer_cue_flags(text: str, assume_src_first: bool = True) -> list[int]:
    """无显式 flag 时的兜底推断：仅用于 SRT 或未知样式；统一输出 0=原文/1=译文。"""
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.strip() for ln in raw.split("\n") if ln.strip()]
    if not lines:
        return []
    if len(lines) == 1:
        return [TRACK_SRC if _KANA_RE.search(lines[0]) else TRACK_TRANS]
    if len(lines) == 2:
        a, b = lines
        ka, kb = bool(_KANA_RE.search(a)), bool(_KANA_RE.search(b))
        if ka and not kb:
            return [TRACK_SRC, TRACK_TRANS]
        if kb and not ka:
            return [TRACK_TRANS, TRACK_SRC]
        if ka and kb:
            return [TRACK_SRC, TRACK_SRC]
        ha, hb = bool(_HANGUL_RE.search(a)), bool(_HANGUL_RE.search(b))
        if ha and not hb:
            return [TRACK_SRC, TRACK_TRANS]
        if hb and not ha:
            return [TRACK_TRANS, TRACK_SRC]
        # 两行都是中文且没有假名/韩文：这是“中文单独”字幕的多行（或自动换行），
        # 不是“原文 + 中文翻译”。曾把第一行误标成原文轨并送到画面顶部，
        # 剩余半句留在底部；这里两行都归中文轨，按底部多行整体绘制。
        if _HAN_RE.search(a) and _HAN_RE.search(b):
            return [TRACK_TRANS, TRACK_TRANS]
        return [TRACK_SRC, TRACK_TRANS] if assume_src_first else [TRACK_TRANS, TRACK_SRC]
    return [TRACK_SRC if _KANA_RE.search(ln) else TRACK_TRANS for ln in lines]


def cue_flags(cue) -> list[int] | None:
    """读取 cue[5] 的 track_flags（仅当是 0/1 列表时采用）。"""
    try:
        if isinstance(cue, (list, tuple)) and len(cue) > 5 and isinstance(cue[5], (list, tuple)):
            fl = [int(x) for x in cue[5] if int(x) in (0, 1)]
            if fl:
                return fl
    except Exception:
        pass
    return None


def normalize_cue_flags(text: str, flags=None) -> list[int]:
    """把已有 flag 对齐到当前文本行数；保留显式轨道，只有新增/缺失行才兜底推断。"""
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.strip() for ln in raw.split("\n") if ln.strip()]
    if not lines:
        return []
    if flags:
        fl = [int(x) for x in flags if int(x) in (0, 1)]
        if len(fl) == len(lines):
            return fl
        if len(fl) == 1:
            if len(lines) > 1 and _KANA_RE.search(lines[0]) and not _KANA_RE.search(lines[1]):
                return [TRACK_SRC, TRACK_TRANS] + [fl[0]] * (len(lines) - 2)
            return fl * len(lines)
        inf = infer_cue_flags("\n".join(lines))
        out = []
        for i in range(len(lines)):
            out.append(fl[i] if i < len(fl) else inf[i])
        return out
    return infer_cue_flags("\n".join(lines))


def cue_lang_from_flags(flags) -> str | None:
    if not flags:
        return None
    has_src = any(int(f) == TRACK_SRC for f in flags)
    has_zh = any(int(f) == TRACK_TRANS for f in flags)
    if has_src and has_zh:
        return "bi"
    return "ja" if has_src else "zh"


def split_cue_by_flags(text: str, flags=None) -> tuple[str, str]:
    """按音轨 flag 拆成（原文/日文轨, 译文/中文轨）；无 flag 才退回旧的语言猜测。"""
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\\N", "\n")
    lines = [ln.strip() for ln in raw.split("\n") if ln.strip()]
    if not flags:
        return split_cue_languages(text)
    fl = normalize_cue_flags("\n".join(lines), flags)
    ja_lines, zh_lines = [], []
    for ln, f in zip(lines, fl):
        if int(f) == TRACK_SRC:
            ja_lines.append(ln)
        else:
            zh_lines.append(ln)
    return "\n".join(ja_lines), "\n".join(zh_lines)


def cue_update_text(cue, new_text: str):
    """修改文本但保留/修正音轨 flags 与双轨元数据（cue 结构：[st,en,text,pos,meta,flags]）。"""
    nc = list(cue)
    while len(nc) < 4:
        nc.append(None)
    old_meta = nc[4] if len(nc) > 4 else None
    old_flags = cue_flags(cue)
    new_flags = normalize_cue_flags(new_text, old_flags)
    nc[2] = new_text
    nc = nc[:4] + [old_meta, new_flags]
    return nc


def build_export_cues(cues, kind: str):
    """按导出类型生成新的 cue 列表。kind: bi 双语(原文上/中文下，自动识别日/韩) / bi_ko 韩中 / s 简体 / t 繁体 / ja 仅日语 / ko 仅韩语。"""
    conv_s = _opencc_conv("t2s") if kind == "s" else None
    conv_t = _opencc_conv("s2tw", "s2t", "t2tw") if kind == "t" else None
    out = []
    for c in cues:
        st, en, tx = c[0], c[1], c[2]
        pos = c[3] if len(c) > 3 else None
        flags = cue_flags(c)
        ja, zh = split_cue_by_flags(tx, flags) if flags else split_cue_languages(tx)
        if kind in ("bi", "bi_ko", "bi_other"):
            new = "\n".join(x for x in (ja, zh) if x) if (ja and zh) else (ja or zh or str(tx).strip())
        elif kind == "s":
            base = zh or ja
            new = conv_s(base) if (conv_s and zh) else base
        elif kind == "t":
            base = zh or ja
            new = conv_t(base) if (conv_t and zh) else base
        elif kind == "ja":
            new = ja or str(tx).strip()
        elif kind == "ko":
            new = ja if (ja and _HANGUL_RE.search(ja)) else str(tx).strip()
        elif kind == "other":
            new = ja if (ja and _OTHER_RE.search(ja) and not _HANGUL_RE.search(ja)) else str(tx).strip()
        else:
            new = str(tx)
        out.append([st, en, new, pos])
    return out


def export_kinds(style: str) -> list[str]:
    if style == "all":
        return ["bi", "s", "t", "ja"]
    if style in ("bi_ko", "bi_other"):
        style = "bi"
    if style in ("ko", "other"):
        style = "ja"
    return [style]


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


def audio_spectrum(wav_path: Path, columns: int = 180, bins: int = 18) -> list:
    """生成音频频谱矩阵（Aegisub 音频频谱风格）：columns 列 × bins 个对数频段，值 0..1。"""
    try:
        import wave as _wave
        import array as _array
        with _wave.open(str(wav_path), "rb") as w:
            n = w.getnframes()
            sr = w.getframerate() or 16000
            sw = w.getsampwidth()
            raw = w.readframes(n)
        if sw != 2 or not raw:
            return []
        samples = _array.array("h")
        samples.frombytes(raw[: len(raw) // 2 * 2])
        total = len(samples)
        if total <= 0:
            return []
        import numpy as np
        hop = max(1, total // columns)
        nfft = 1024
        f_lo, f_hi = 50.0, float(min(8000.0, sr / 2.0))
        edges = [f_lo * (f_hi / f_lo) ** (bi / float(bins)) for bi in range(bins + 1)]
        mat = []
        for ci in range(columns):
            s0 = ci * hop
            seg = samples[s0: s0 + hop]
            if len(seg) < 64:
                mat.append([0.0] * bins)
                continue
            chunk = np.frombuffer(seg.tobytes(), dtype=np.int16).astype(np.float32)[:nfft]
            if len(chunk) < 64:
                mat.append([0.0] * bins)
                continue
            spec = np.abs(np.fft.rfft(chunk * np.hanning(len(chunk))))
            freqs = np.fft.rfftfreq(len(chunk), 1.0 / sr)
            row = []
            for bi in range(bins):
                mask = (freqs >= edges[bi]) & (freqs < edges[bi + 1])
                row.append(float(spec[mask].mean()) if bool(mask.any()) else 0.0)
            mat.append(row)
        mx = 0.0
        for row in mat:
            if row:
                mx = max(mx, max(row))
        mx = mx or 1.0
        return [[min(1.0, math.sqrt(v / mx)) for v in row] for row in mat]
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
    "dark": dict(sidebar="#0c1017", hover="#1b2330", accent="#4b93ff", accent_dark="#3f86ee", bg="#11151c",
                 card="#191f29", border="#2b3442", text="#edf1f7", muted="#8e9aab", ok="#56c27d", bad="#ee6b73",
                 subtitle_bg="#05070a", subtitle_fg="#ffffff", soft="#212936", toolbar="#0f131a", status="#0b0f15",
                 button="#252e3c", button_hover="#323d4e", table_head="#202836", selection="#274a78",
                 accent_soft="#1b3254", danger_bg="#3b2227", sidebar_fg="#c4cddb", sidebar_muted="#687487",
                 on_accent="#08101c"),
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
    "forest": dict(sidebar="#123128", hover="#1e4639", accent="#0b7752", accent_dark="#086342", bg="#f2f8f5",
                   card="#ffffff", border="#cfe4d9", text="#0f2b21", muted="#587568", ok="#157f4b", bad="#c92a2a",
                   subtitle_bg="#0f2e22", subtitle_fg="#ecfdf5", soft="#ebf5f0", toolbar="#fbfefc", status="#e2efe8",
                   button="#dfeee6", button_hover="#cfe4d8", table_head="#e8f3ed", selection="#c3e5d4",
                   accent_soft="#d9f0e4", danger_bg="#fde8e8", sidebar_fg="#cfe2d9", sidebar_muted="#7e9e90",
                   on_accent="#ffffff"),
    "amber": dict(sidebar="#2d1d10", hover="#452d19", accent="#a85608", accent_dark="#8a4505", bg="#fbf7ee",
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
PET_SCALE_CHOICES = [("小", "s"), ("中", "m"), ("大", "l")]


def _choice_key(choices, label, default=None):
    """把界面当前语言下的选项文本映射回内部 key（兼容中文原值）。"""
    for lab, key in choices:
        if label == lab or label == i18(lab):
            return key
    return dict(choices).get(label, default)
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
            self.lbl.configure(text=i18(self._text), fg=fg, cursor=("arrow" if dis else "hand2"))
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
        # 默认窗口：直接最大化铺满工作区（同校对截图布局：左视频 + 右频谱/修改框 + 下字幕表同屏可见）
        _w, _h = sw, sh
        self.geometry(f"{_w}x{_h}+0+0")
        if IS_WIN:
            try:
                self.state("zoomed")
            except Exception:
                pass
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
        self._tl_view_start = 0.0
        self._tl_view_dur = 0.0
        self._tl_zoom = 1.0
        self._spectrum: list = []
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
        self._cv_last_frame = None
        self._audio_rev = 0
        self._tl_audio_cache = None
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
            "glossary": ("术语库 · 词表管理", "左侧选择词表即可预览；支持搜索、新增、编辑、删除，保存时自动备份原文件"),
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
        self._build_glossary_page()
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
            g["pet_company"] = bool(GUI_PREFS.get("pet_company", True))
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
        # 字幕校对表：暗色主题用与当前主题协调的中性灰底 + 强调色选中行（不做纯黑白，太刺眼），
        # 浅色（白色）主题才用白底黑字 + 选中浅绿（Aegisub 风格）
        try:
            _c = str(C_CARD).strip().lstrip("#")
            if len(_c) == 3:
                _c = "".join(ch * 2 for ch in _c)
            _r, _g, _b = (int(_c[i:i + 2], 16) for i in (0, 2, 4))
            _dark = (0.299 * _r + 0.587 * _g + 0.114 * _b) < 128
        except Exception:
            _dark = True

        def _blend_c(c1, c2, t):
            def _p(c):
                c = str(c).strip().lstrip("#")
                if len(c) == 3:
                    c = "".join(ch * 2 for ch in c)
                return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
            a_, b_ = _p(c1), _p(c2)
            return "#%02x%02x%02x" % tuple(int(round(a_[i] * (1 - t) + b_[i] * t)) for i in range(3))

        if _dark:
            # 暗色主题：黑灰底 #333333 + 白字；选中行稍亮 #666666 白字；正在播放行用强调色文字
            cue = {"bg": "#333333", "fg": "#f5f5f5", "sel_bg": "#666666", "sel_fg": "#ffffff",
                   "head_bg": "#222222", "head_fg": "#e0e0e0", "head_act": "#444444", "border": "#1c1c1c"}
        else:
            cue = {"bg": "#ffffff", "fg": "#141414", "sel_bg": "#c3f6cc", "sel_fg": "#0b2b12",
                   "head_bg": "#cfe4f7", "head_fg": "#12314d", "head_act": "#b9d7f2", "border": "#b8c4cf"}
        self._cue_palette = cue
        style.configure("Cue.Treeview", font=F(9), rowheight=S(28), background=cue["bg"], fieldbackground=cue["bg"],
                        foreground=cue["fg"], bordercolor=cue["border"], lightcolor=cue["bg"], darkcolor=cue["bg"], borderwidth=0)
        style.map("Cue.Treeview", background=[("selected", cue["sel_bg"])], foreground=[("selected", cue["sel_fg"])])
        style.configure("Cue.Treeview.Heading", font=F(9, True), background=cue["head_bg"], foreground=cue["head_fg"],
                        relief="flat", padding=(6, 5), bordercolor=cue["border"])
        style.map("Cue.Treeview.Heading", background=[("active", cue["head_act"])])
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
        sub("字幕", [
            cmd("样式编辑器…", self._open_style_editor, "Ctrl+T"),
            None,
            cmd("设开始 = 当前播放时间", lambda: self._set_cue_edge("start"), "Ctrl+["),
            cmd("设结束 = 当前播放时间", lambda: self._set_cue_edge("end"), "Ctrl+]"),
            None,
            cmd("在光标处拆分为两句", self._split_cue_at_playhead, "Ctrl+K"),
            cmd("与下一句合并", self._join_next_cue, "Ctrl+J"),
            None,
            cmd("上移", lambda: self._move_cue(-1), "Alt+↑"),
            cmd("下移", lambda: self._move_cue(1), "Alt+↓"),
            cmd("按开始时间排序", self._sort_cues),
            None,
            cmd("平移时间（调轴）…", self._open_shift_times, "Ctrl+I"),
            cmd("查找与替换…", self._open_replace_dialog, "Ctrl+H"),
            None,
            cmd("新增字幕", self._menu_add_cue, "Insert"),
            cmd("删除选中字幕", self._menu_delete_cue, "Delete"),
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
            cmd("快退 1 秒", lambda: self._seek_step(-1.0), "Left"),
            cmd("快进 1 秒", lambda: self._seek_step(1.0), "Right"),
            cmd("上一句", self._prev_cue, "↑"),
            cmd("下一句", self._next_cue, "↓"),
            cmd("缩放音频时间轴", lambda: self._tl_zoom_step(1.6, None), "Ctrl+滚轮"),
            cmd("复位音频时间轴", self._reset_tl_zoom),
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
        key(self._save_preview_overwrite, "<Control-s>", page="preview")
        key(self._open_out, "<Control-Shift-D>")
        key(self._undo, "<Control-z>", page="preview")
        key(self._redo, "<Control-y>", page="preview")
        key(self._undo, "<Control-Z>", page="preview")
        key(self._focus_search, "<Control-f>", page="preview")
        key(self._toggle_sidebar, "<Control-b>")
        key(lambda: self._zoom_video(1), "<Control-plus>", page="preview")
        key(lambda: self._zoom_video(1), "<Control-equal>", page="preview")
        key(lambda: self._zoom_video(-1), "<Control-minus>", page="preview")
        key(self._reset_video_view, "<Control-Key-0>", page="preview")
        key(self._toggle_video_fill, "<Control-Return>", guard_typing=True, page="preview")
        key(self._focus_preview_mode, "<Control-Shift-P>")
        key(self._run, "<F5>")
        key(self._stop, "<Escape>")
        key(self._replay, "<Control-r>", page="preview")
        # Aegisub 风格字幕快捷键：样式编辑器 / 设开始结束 / 拆分合并 / 上下移动 / 查找替换
        key(self._open_style_editor, "<Control-t>")
        key(lambda: self._set_cue_edge("start"), "<Control-bracketleft>", page="preview")
        key(lambda: self._set_cue_edge("end"), "<Control-bracketright>", page="preview")
        key(self._split_cue_at_playhead, "<Control-k>", page="preview")
        key(self._join_next_cue, "<Control-j>", page="preview")
        key(self._open_replace_dialog, "<Control-h>", page="preview")
        key(self._open_shift_times, "<Control-i>", page="preview")
        key(lambda: self._move_cue(-1), "<Alt-Up>", page="preview")
        key(lambda: self._move_cue(1), "<Alt-Down>", page="preview")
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
        key = _choice_key(THEME_CHOICES, label, "studio")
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
        try:
            self._build_style()
        except Exception:
            pass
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
        self._side_avatar_label = None
        avatar = self._avatar_photo("idle", 46)
        if avatar is not None:
            self._side_avatar = avatar
            top_row = tk.Frame(brand, bg=C_SIDEBAR)
            top_row.pack(fill="x")
            self._side_avatar_label = tk.Label(top_row, image=avatar, bg=C_SIDEBAR, bd=0)
            if GUI_PREFS.get("show_mascot", True):
                self._side_avatar_label.pack(side="left", padx=(0, 8))
            txt_col = tk.Frame(top_row, bg=C_SIDEBAR)
            txt_col.pack(side="left", fill="x", expand=True)
            self._side_txt_col = txt_col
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
        nav_row("glossary", "术语库管理", "models")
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
        """兼容布局预设接口：快捷键不再占视频下方空间（改为右上角「快捷键」按钮弹出独立浮窗）。"""
        try:
            if not visible:
                self._close_shortcut_popup()
        except Exception:
            pass

    def _close_shortcut_popup(self):
        win = getattr(self, "_shortcut_popup", None)
        if win is not None:
            try:
                if win.winfo_exists():
                    win.destroy()
            except Exception:
                pass
        self._shortcut_popup = None

    def _shortcut_items(self):
        return [("Space", "播放 / 暂停"), ("← / →", "快退 / 快进 1s"),
                ("↑ / ↓", "上一句 / 下一句"), ("Ctrl+回车", "铺满 / 还原视频页"),
                ("Ctrl+滚轮", "放大 / 缩小所在区域（画面自动铺满）"),
                ("Ctrl+I", "调轴（平移时间，Ctrl/Shift 可多选行）"),
                ("Ctrl+[ / ]", "设开始 / 结束时间"), ("Ctrl+K / J", "拆分 / 合并"),
                ("Insert / Delete", "新增 / 删除"), ("Alt+↑ / ↓", "上移 / 下移"),
                ("Ctrl+Z / Y", "撤销 / 重做"), ("Ctrl+I", "调轴（平移时间）"),
                ("Ctrl+S", "保存并覆盖原字幕（已勾选自动保存到视频目录）"), ("Ctrl+E", "导出字幕")]

    def _maybe_close_shortcut_popup(self, event=None):
        win = getattr(self, "_shortcut_popup", None)
        if win is None or not win.winfo_exists():
            return
        try:
            w = getattr(event, "widget", None)
            if w is getattr(self, "btn_shortcut", None):
                return
            cur = w
            depth = 0
            while cur is not None and depth < 10:
                if str(cur) == str(win):
                    return
                cur = getattr(cur, "master", None)
                depth += 1
            self._close_shortcut_popup()
        except Exception:
            pass

    def _toggle_shortcut_card(self):
        """右上角「快捷键」按钮：点一下弹出独立快捷键浮窗，再点 / Esc / 点别处关闭。"""
        win = getattr(self, "_shortcut_popup", None)
        if win is not None and win.winfo_exists():
            self._close_shortcut_popup()
        else:
            self._open_shortcut_popup()

    def _center_toplevel(self, win, width=None, height=None, min_w=360, min_h=180, margin=40):
        """把弹窗按内容/指定尺寸居中到主窗口（主窗口不可见时居中到屏幕），并限制在屏幕可见区域内。"""
        try:
            win.update_idletasks()
            sw = int(win.winfo_screenwidth() or 1920)
            sh = int(win.winfo_screenheight() or 1080)
            px, py, pw, ph = 0, 0, sw, sh
            try:
                if self.winfo_viewable() and self.winfo_width() > 100 and self.winfo_height() > 100:
                    px, py, pw, ph = self.winfo_rootx(), self.winfo_rooty(), self.winfo_width(), self.winfo_height()
            except Exception:
                pass
            req_w = int(win.winfo_reqwidth())
            req_h = int(win.winfo_reqheight())
            w = int(width) if width else req_w
            h = int(height) if height else req_h
            max_w = max(320, sw - 2 * margin)
            max_h = max(200, sh - 2 * margin)
            w = max(int(min_w), min(w, max_w))
            h = max(int(min_h), min(h, max_h))
            if pw > 100 and ph > 100:
                x = px + (pw - w) // 2
                y = py + (ph - h) // 2
            else:
                x = (sw - w) // 2
                y = (sh - h) // 2
            x = max(margin, min(x, sw - w - margin))
            y = max(margin, min(y, sh - h - margin))
            win.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            pass

    def _open_shortcut_popup(self):
        try:
            self._close_shortcut_popup()
            win = tk.Toplevel(self)
            win.configure(bg=C_CARD)
            win.title("快捷键一览")
            try:
                win.transient(self)
                win.attributes("-topmost", True)
                win.resizable(False, False)
                win.protocol("WM_DELETE_WINDOW", self._close_shortcut_popup)
            except Exception:
                pass
            box = tk.Frame(win, bg=C_CARD, highlightbackground=C_ACCENT, highlightthickness=1, padx=12, pady=10)
            box.pack(fill="both", expand=True)
            lbl = tk.Label(box, text="快捷键一览", bg=C_CARD, fg=C_TEXT, font=F(10, True))
            lbl.grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 6))
            items = self._shortcut_items()
            for i, (k, d) in enumerate(items):
                r = 1 + i // 2
                c = (i % 2) * 2
                tk.Label(box, text=k, bg=C_SOFT, fg=C_TEXT, font=(MONO_FONT, 8), padx=5, pady=1).grid(
                    row=r, column=c, sticky="w", padx=(0, 8), pady=2)
                tk.Label(box, text=d, bg=C_CARD, fg=C_MUTED, font=F(8), anchor="w").grid(
                    row=r, column=c + 1, sticky="w", padx=(0, 18), pady=2)
            # 点浮窗外的任意位置（主界面）也关闭；点浮窗内部不关，方便对着看
            try:
                self.bind_all("<Button-1>", self._maybe_close_shortcut_popup, add="+")
            except Exception:
                pass
            win.bind("<Escape>", lambda e: self._close_shortcut_popup())
            self._shortcut_popup = win

            def _fit_popup():
                if not win.winfo_exists():
                    return
                try:
                    win.update_idletasks()
                    bw = max(win.winfo_reqwidth(), box.winfo_reqwidth())
                    bh = max(win.winfo_reqheight(), box.winfo_reqheight() + 4)
                    self._center_toplevel(win, bw, bh, min_w=200, min_h=120, margin=20)
                    win.lift()
                except Exception:
                    pass

            _fit_popup()
            try:
                win.after(60, _fit_popup)
            except Exception:
                pass
        except Exception:
            self._shortcut_popup = None

    def _set_pane_mins(self, right_min=None, lower_min=None):
        """调整右栏/下方字幕表的最小尺寸（PanedWindow 的 minsize 会把分隔条卡住，放大视频区时要放开）。"""
        try:
            if right_min is not None and getattr(self, "_preview_right", None) is not None:
                self._preview_body.paneconfigure(self._preview_right, minsize=max(0, int(right_min)))
            if lower_min is not None and getattr(self, "_preview_lower", None) is not None:
                self._preview_main.paneconfigure(self._preview_lower, minsize=max(0, int(lower_min)))
        except Exception:
            pass

    def _place_hsplit(self, x_logical, remember: bool = False, hard: bool = False):
        """把视频/校对区左右分隔条放到指定逻辑像素位置（不写配置，供悬停放大等临时布局用）。
        hard=True：铺满视频页时把右栏收到 0，不受「至少留 150 给右栏」限制。
        remember=True 时同时记下逻辑像素和占 body 宽度的比例（比例才是跨窗口尺寸的默认布局）。"""
        try:
            if not (hasattr(self, "_preview_body") and self._preview_body.winfo_exists()):
                return
            self._preview_body.update_idletasks()
            body_w = self._preview_body.winfo_width()
            body_logical = body_w / max(0.5, UI_SCALE)
            if hard:
                # 铺满模式：直接按像素把分隔条推到最右（留 6px 容差，Tk 不接受正好等于总宽的坐标）
                self._preview_body.sash_place(0, max(0, body_w - 6), 0)
                return
            hi = max(360, int(body_logical) - 150)
            x = max(320, min(hi, int(x_logical)))
            self._preview_body.sash_place(0, S(x), 0)
            if remember:
                GUI_PREFS["preview_split"] = int(x)
                if body_logical > 200:
                    GUI_PREFS["preview_split_ratio"] = round(max(0.20, min(0.85, float(x) / float(body_logical))), 4)
        except Exception:
            pass

    def _place_hsplit_ratio(self, ratio: float, remember: bool = False):
        """按 body 宽度的比例放左右分隔条：窗口多大都保持「左视频 45% / 右频谱+校对 55%」的三区同屏比例。"""
        try:
            if not (hasattr(self, "_preview_body") and self._preview_body.winfo_exists()):
                return
            self._preview_body.update_idletasks()
            body_logical = self._preview_body.winfo_width() / max(0.5, UI_SCALE)
            if body_logical < 200:
                return
            r = max(0.20, min(0.85, float(ratio)))
            self._split_placing = True
            try:
                self._place_hsplit(int(round(body_logical * r)), remember=False)
            finally:
                self._split_placing = False
            if remember:
                GUI_PREFS["preview_split_ratio"] = round(r, 4)
                GUI_PREFS["preview_split"] = int(round(body_logical * r))
        except Exception:
            self._split_placing = False

    def _split_ratio(self) -> float:
        try:
            r = float(GUI_PREFS.get("preview_split_ratio", PREVIEW_SPLIT_RATIO_DEFAULT) or PREVIEW_SPLIT_RATIO_DEFAULT)
        except Exception:
            r = PREVIEW_SPLIT_RATIO_DEFAULT
        return max(0.20, min(0.85, r))

    def _apply_saved_preview_split(self):
        """首次进入预览页（或窗口尺寸变化）时按保存的比例放左右分隔条。"""
        self._place_hsplit_ratio(self._split_ratio())

    def _on_body_configure(self, event=None):
        """预览 body 宽度变化（首次显示 / 拖动窗口 / 最大化）时按比例重放左右分隔条，始终三区同屏。
        只认宽度变化：Ctrl+滚轮临时放大某区（改的是右栏 minsize / 高度）时不会被拉回默认比例。"""
        try:
            if event is not None and str(event.widget) != str(self._preview_body):
                return
            if getattr(self, "_video_fill_mode", False) or getattr(self, "_split_placing", False):
                return
            w = self._preview_body.winfo_width()
            last = getattr(self, "_body_last_w", 0)
            if w < 200 or abs(w - last) < max(24, int(last * 0.03)):
                return
            self._body_last_w = w
            if float(getattr(self, "_video_aspect", 0) or 0) > 0.05 and getattr(self, "preview_video", None) and not getattr(self, "_pane_user_split", False):
                self._schedule_fit_video_pane(40)
            else:
                self._place_hsplit_ratio(self._split_ratio())
        except Exception:
            pass

    def _lower_target_logical(self) -> int:
        """下方字幕表（搜索框 + 表头 + 5 行字幕 + 导出条）默认高度（逻辑像素），窗口多高都保持这么多行可见。"""
        try:
            fdelta = int(getattr(self, "FONT_DELTA", 0) or 0)
        except Exception:
            fdelta = 0
        return int(round(300 + max(0, fdelta) * 6))

    def _place_vsplit_default(self):
        """Aegisub 式默认上下布局：下方字幕表固定为「表头 + 5 行字幕 + 搜索/导出」的高度，其余全部给上方视频 + 右栏。"""
        try:
            main = getattr(self, "_preview_main", None)
            if main is None or not main.winfo_exists():
                return
            h = main.winfo_height()
            if h < 200 or getattr(self, "_video_fill_mode", False):
                return
            hl = h / max(0.5, UI_SCALE)
            y = int(round(hl - self._lower_target_logical()))
            y = max(160, min(int(round(hl * 0.86)), y))
            self._vsash_ratio = max(0.05, min(0.90, y / max(1.0, hl)))
            self._vsash_h = h
            main.sash_place(0, 0, S(y))
            self._vsash_inited = True
            self._schedule_vsplit_reassert(90)
            self._schedule_fit_video_pane(30)
        except Exception:
            pass

    def _schedule_vsplit_reassert(self, delay: int = 90):
        try:
            job = getattr(self, "_vs_reassert_job", None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
            self._vs_reassert_job = self.after(delay, self._reassert_vsplit_default)
        except Exception:
            self._vs_reassert_job = None

    def _reassert_vsplit_default(self):
        """Tk 首次映射 PanedWindow 时会按 stretch/minsize 重排（把下方字幕表压回 minsize 150），这里在布局稳定后再校准一次。"""
        self._vs_reassert_job = None
        try:
            if getattr(self, "_current_page", "") != "preview":
                return
            if getattr(self, "_video_fill_mode", False) or getattr(self, "_vsash_user", False):
                return
            main = self._preview_main
            if not main.winfo_exists():
                return
            h = main.winfo_height()
            if h < 200:
                self._schedule_vsplit_reassert(120)
                return
            hl = h / max(0.5, UI_SCALE)
            want_log = int(round(hl - self._lower_target_logical()))
            want_log = max(160, min(int(round(hl * 0.86)), want_log))
            cur_log = main.sash_coord(0)[1] / max(0.5, UI_SCALE)
            cnt = int(getattr(self, "_vs_reassert_cnt", 0) or 0)
            if abs(cur_log - want_log) > 8 and cnt < 8:
                self._vs_reassert_cnt = cnt + 1
                self._place_vsplit_default()
            else:
                self._vs_reassert_cnt = 0
        except Exception:
            pass

    def _schedule_fit_video_pane(self, delay: int = 60):
        try:
            job = getattr(self, "_fit_pane_job", None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
            self._fit_pane_job = self.after(delay, self._fit_video_pane_now)
        except Exception:
            self._fit_pane_job = None

    def _fit_video_pane_now(self):
        """Aegisub 式视频框：视频区的宽度跟着画面宽高比走（= 画布高度 × 视频宽高比），视频恰好铺满画布，
        左右不再出现多余的黑框；窗口 / 分隔条尺寸变化时自动重算，用户手动拖过左右分隔条后不再覆盖。"""
        self._fit_pane_job = None
        try:
            if getattr(self, "_current_page", "") != "preview":
                return
            if getattr(self, "_video_fill_mode", False) or getattr(self, "_video_big_on", False):
                return
            if getattr(self, "_pane_user_split", False):
                return
            asp = float(getattr(self, "_video_aspect", 0) or 0)
            body = getattr(self, "_preview_body", None)
            cv = getattr(self, "video_canvas", None)
            if asp <= 0.05 or body is None or cv is None or not cv.winfo_exists():
                return
            ch = cv.winfo_height()
            cw = cv.winfo_width()
            if ch < 40 or cw < 40:
                return
            want_canvas_w = int(round(ch * asp))
            body_w = body.winfo_width()
            if body_w < 400:
                return
            # 画布左右各有 lw padx=10（逻辑像素，按 tk scaling 缩放）+ 2px 边框
            pad_phys = 2 * S(10) + 2
            want_left_logical = (want_canvas_w + pad_phys) / max(0.5, UI_SCALE)
            right_min_logical = 260.0
            lo = 180.0
            hi = max(lo + 1, body_w / max(0.5, UI_SCALE) - right_min_logical)
            x_logical = max(lo, min(hi, want_left_logical))
            cur_x_phys = body.sash_coord(0)[0] if body.panes() else 0
            want_phys = S(int(round(x_logical)))
            if abs(want_phys - cur_x_phys) <= 6 and abs(cw - want_canvas_w) <= 8:
                self._fit_retry_cnt = 0
                return
            cnt = int(getattr(self, "_fit_retry_cnt", 0) or 0)
            if cnt >= 8:
                self._fit_retry_cnt = 0
                return
            self._fit_retry_cnt = cnt + 1
            self._split_placing = True
            try:
                body.sash_place(0, want_phys, 0)
            finally:
                self._split_placing = False
            # 首次映射 / 窗口缩放瞬间 Tk 可能还没完成内部重排，稍后再校准一次
            self._schedule_fit_video_pane(110)
        except Exception:
            pass

    def _place_vsplit(self, ratio: float, remember: bool = False, hard: bool = False):
        """把上方（视频+频谱/校对）与下方（全宽字幕表）的横向分隔条放到指定比例。
        hard=True：铺满视频页时把下方字幕表收到 0，不受 0.24~0.90 限制。"""
        try:
            main = self._preview_main
            if not main.winfo_exists():
                return
            h = main.winfo_height()
            if h < 200:
                return
            ratio = max(0.05 if hard else 0.24, min(1.0 if hard else 0.90, float(ratio)))
            self._vsash_ratio = ratio
            if remember:
                self._vsash_base_ratio = ratio
            self._vsash_h = h
            if hard:
                # 铺满模式：分隔条直接推到最底（Tk 不接受正好等于总高的坐标，留 6px）
                self._vsash_ratio = 1.0
                self._vsash_h = h
                main.sash_place(0, 0, max(0, h - 6))
                self._vsash_inited = True
                return
            log_y = max(110, int(round((h / max(0.5, UI_SCALE)) * ratio)))
            main.sash_place(0, 0, S(log_y))
            self._vsash_inited = True
            if remember:
                GUI_PREFS["vsash_ratio"] = round(float(ratio), 3)
        except Exception:
            pass

    def _set_preview_split(self, x: int):
        try:
            x = max(320, min(1400, int(x)))
            self._place_hsplit(x, remember=True)
        except Exception:
            pass

    def _toggle_video_big(self):
        """放大视频区：宽高同时放大到最大（右侧校对列收窄、下方字幕表压低，接近铺满整页），再次点击还原。"""
        try:
            if getattr(self, "_video_fill_mode", False):
                self._exit_video_fill()
                return
            if not hasattr(self, "_preview_body") or not self._preview_body.winfo_exists():
                return
            self._preview_body.update_idletasks()
            self._preview_main.update_idletasks()
            body_logical = self._preview_body.winfo_width() / max(0.5, UI_SCALE)
            cur = int(round(self._preview_body.sash_coord(0)[0] / max(0.5, UI_SCALE)))
            big = max(620, int(body_logical * 0.92))
            if getattr(self, "_video_big_on", False) or cur >= big - 40:
                self._split_before_big = None
                self._video_big_on = False
                self._pane_user_split = False
                self._place_vsplit_default()
                if float(getattr(self, "_video_aspect", 0) or 0) > 0.05 and getattr(self, "preview_video", None):
                    self._schedule_fit_video_pane(50)
                else:
                    self._set_preview_split(480)
                if hasattr(self, "btn_video_big"):
                    self.btn_video_big.config(text="放大视频")
            else:
                cur_r = float(getattr(self, "_vsash_ratio", 0) or 0) or float(GUI_PREFS.get("vsash_ratio", PREVIEW_VSASH_RATIO_DEFAULT) or PREVIEW_VSASH_RATIO_DEFAULT)
                self._split_before_big = (cur, cur_r)
                self._pane_user_split = True
                self._set_preview_split(big)
                self._place_vsplit(0.88, remember=False)
                self._video_big_on = True
                if hasattr(self, "btn_video_big"):
                    self.btn_video_big.config(text="还原视频")
            self.after(80, self._save_layout_prefs)
            self.after(120, lambda: self._refresh_video_view(False))
        except Exception:
            pass

    def _toggle_video_fill(self):
        """Ctrl+回车（仿 PotPlayer 全屏铺满）：隐藏侧栏 / 右栏 / 下方字幕表 / 快捷卡片，
        视频画布铺满整个预览页，整幅画面（无论原视频多大）等比放大到铺满画布；再按一次还原。"""
        try:
            if getattr(self, "_video_fill_mode", False):
                self._exit_video_fill()
            else:
                self._enter_video_fill()
        except Exception:
            pass
        return "break"

    def _enter_video_fill(self):
        if not (hasattr(self, "_preview_body") and self._preview_body.winfo_exists()):
            return
        try:
            self._preview_body.update_idletasks()
            cur_x = int(round(self._preview_body.sash_coord(0)[0] / max(0.5, UI_SCALE)))
            cur_r = float(getattr(self, "_vsash_ratio", 0) or 0) or float(GUI_PREFS.get("vsash_ratio", PREVIEW_VSASH_RATIO_DEFAULT) or PREVIEW_VSASH_RATIO_DEFAULT)
            self._fill_saved = {
                "split": cur_x, "ratio": self._split_ratio(), "ratio_v": cur_r,
                "side": bool(getattr(self, "_side_visible", True)),
                "card": bool(GUI_PREFS.get("show_shortcut_card", True)),
                "big": bool(getattr(self, "_video_big_on", False)),
            }
            self._video_fill_mode = True
            self._set_shortcut_card(False)
            self._set_sidebar_visible(False)
            self._set_pane_mins(right_min=0, lower_min=0)
            self._preview_body.update_idletasks()
            self._preview_main.update_idletasks()
            self._place_hsplit(99999, remember=False, hard=True)
            self._place_vsplit(1.0, remember=False, hard=True)
            self._video_zoom = 1.0
            self._video_pan_x = 0.0
            self._video_pan_y = 0.0
            try:
                self.var_video_zoom.set("100%")
            except Exception:
                pass
            for _ms in (50, 120, 260):
                self.after(_ms, lambda: self._refresh_video_view(False))
        except Exception:
            pass

    def _exit_video_fill(self):
        if not getattr(self, "_video_fill_mode", False):
            return
        sv = getattr(self, "_fill_saved", None) or {}
        self._video_fill_mode = False
        self._zone_zoom["video"] = 1.0
        try:
            self._set_pane_mins(right_min=260, lower_min=150)
            if sv.get("card", True):
                self._set_shortcut_card(True)
            self._set_sidebar_visible(bool(sv.get("side", False)))
            self._preview_body.update_idletasks()
            self._preview_main.update_idletasks()
            self._pane_user_split = False
            self._vsash_user = False
            self._place_vsplit_default()
            if float(getattr(self, "_video_aspect", 0) or 0) > 0.05 and getattr(self, "preview_video", None):
                self._schedule_fit_video_pane(80)
            else:
                self._place_hsplit_ratio(float(sv.get("ratio", self._split_ratio())), remember=False)
            for _ms in (60, 140):
                self.after(_ms, lambda: self._refresh_video_view(False))
        except Exception:
            pass

    # ---------------- 三区悬停放大：视频区 / 字幕表 / 手动校对区 ----------------
    def _zone_of_widget(self, w):
        """判断某个控件属于哪个区域：video（视频）/ table（字幕表）/ editor（校对+频谱）。"""
        try:
            for name, z in (("video", getattr(self, "_zone_video", None)),
                            ("table", getattr(self, "_zone_table", None)),
                            ("editor", getattr(self, "_zone_editor", None))):
                if z is None:
                    continue
                cur = w
                depth = 0
                while cur is not None and depth < 12:
                    if str(cur) == str(z):
                        return name
                    cur = getattr(cur, "master", None)
                    depth += 1
        except Exception:
            pass
        return None

    def _apply_zone_focus(self, zone):
        """鼠标光标在哪个区域，就把那个区域放大、另外两个缩小；Ctrl+滚轮可在该区域继续加码。"""
        if getattr(self, "_video_fill_mode", False):
            return  # 铺满视频页期间不让悬停/加码改动布局
        self._zone_cur = zone
        try:
            z = float(self._zone_zoom.get(zone, 1.0)) if zone else 1.0
        except Exception:
            z = 1.0
        z = max(0.8, min(1.8, z))
        try:
            body = getattr(self, "_preview_body", None)
            body_logical = (body.winfo_width() / max(0.5, UI_SCALE)) if (body is not None and body.winfo_exists()) else 900.0
        except Exception:
            body_logical = 900.0
        base_x = int(round(body_logical * self._split_ratio()))
        base_r = float(getattr(self, "_vsash_base_ratio", 0) or 0) or float(GUI_PREFS.get("vsash_ratio", PREVIEW_VSASH_RATIO_DEFAULT) or PREVIEW_VSASH_RATIO_DEFAULT)
        try:
            if zone == "video":
                # 放大视频区时同步放开右栏/字幕表的最小尺寸限制（z 越大限制越小，最大可到几乎全页）
                t = max(0.0, min(1.0, (z - 0.8) / 1.0))
                self._set_pane_mins(right_min=round(260 * (1.0 - 0.85 * t)),
                                    lower_min=round(150 * (1.0 - 0.85 * t)))
            else:
                self._set_pane_mins(right_min=260, lower_min=150)
        except Exception:
            pass
        if zone is not None:
            self._pane_user_split = True
        if zone == "video":
            # 视频区：宽、高同时放大（右侧校对列收窄 + 下方字幕表压低），z 越大越接近铺满整页
            frac = min(0.92, 0.48 + 0.28 * z)
            self._place_hsplit(int(body_logical * frac), remember=False)
            self._place_vsplit(min(0.88, 0.46 + 0.24 * z), remember=False)
        elif zone == "table":
            # 下方字幕表：下区占大头，上区压到约 40% 以下
            self._place_hsplit(base_x, remember=False)
            self._place_vsplit(max(0.24, 0.56 - 0.16 * z), remember=False)
        elif zone == "editor":
            # 手动校对（右侧）：右栏拉宽 + 上区增高
            frac = max(0.27, 0.50 - 0.12 * z)
            self._place_hsplit(int(body_logical * frac), remember=False)
            self._place_vsplit(min(0.80, 0.50 + 0.16 * z), remember=False)
        else:
            # 复位：回到默认布局（下方 5 行字幕表 + 视频控件按视频宽高比自动定宽）
            self._pane_user_split = False
            self._place_vsplit_default()
            if float(getattr(self, "_video_aspect", 0) or 0) > 0.05 and getattr(self, "preview_video", None):
                self._schedule_fit_video_pane(40)
            else:
                self._place_hsplit(base_x, remember=False)

    def _on_zone_wheel(self, event, zone):
        """Ctrl+滚轮：在当前区域继续放大 / 缩小（0.8x ~ 1.8x）。"""
        try:
            d = 1 if int(getattr(event, "delta", 0)) > 0 else -1
            cur = float(self._zone_zoom.get(zone, 1.0)) + 0.1 * d
            self._zone_zoom[zone] = max(0.8, min(1.8, round(cur, 2)))
            self._apply_zone_focus(zone)
        except Exception:
            pass
        return "break"

    def _zone_nudge(self, zone, d):
        """在当前区域用 Ctrl+滚轮加码：放大该区域、另两区缩小（0.8x ~ 1.8x 强度）。"""
        try:
            if getattr(self, "_video_fill_mode", False):
                self._exit_video_fill()  # 铺满状态下用 Ctrl+滚轮即退出铺满，回到三区布局再加码
            cur = float(self._zone_zoom.get(zone, 1.0)) + 0.1 * (1 if d > 0 else -1)
            self._zone_zoom[zone] = max(0.8, min(1.8, round(cur, 2)))
            self._apply_zone_focus(zone)
        except Exception:
            pass

    def _on_ctrl_wheel_any(self, event):
        """Ctrl+滚轮：光标停在哪个区域（视频 / 字幕表 / 手动校对）就放大哪个区域，另外两区自动缩小。"""
        try:
            if getattr(self, "_current_page", "") != "preview":
                return None
            w = getattr(event, "widget", None)
            if w is None:
                return None
            zone = self._zone_of_widget(w)
            if zone is None:
                return None
            if zone == "editor" and w is getattr(self, "tl_canvas", None):
                return None  # 频谱自己的 Ctrl+滚轮用于缩放时间轴
            self._zone_nudge(zone, 1 if int(getattr(event, "delta", 0)) > 0 else -1)
            return "break"
        except Exception:
            return None

    def _zone_hover_poll(self):
        """可选：悬停自动放大（默认关闭，避免鼠标路过就乱跳；用户主动用 Ctrl+滚轮放大当前区域）。"""
        try:
            if not self.winfo_exists():
                return
            page = getattr(self, "_current_page", "")
            if page == "preview":
                if (not getattr(self, "_video_fill_mode", False)
                        and bool(GUI_PREFS.get("zone_auto_zoom", False)) and getattr(self, "_zone_suspend", 0) <= 0):
                    st = getattr(self, "_style_win", None)
                    if not (st is not None and getattr(st, "winfo_exists", lambda: False)()):
                        px, py = self.winfo_pointerxy()
                        w = self.winfo_containing(px, py)
                        if w is not None:
                            z = self._zone_of_widget(w)
                            if z is not None and z != getattr(self, "_zone_cur", None):
                                self._apply_zone_focus(z)
        except Exception:
            pass
        try:
            # 悬停自动放大默认关闭：关闭时不排任何定时器（原来每 240ms 空转一次，纯属浪费）
            if bool(GUI_PREFS.get("zone_auto_zoom", False)) and self.winfo_exists():
                self.after(240, self._zone_hover_poll)
        except Exception:
            pass

    def _on_preview_sash(self, event=None):
        try:
            if getattr(self, "_video_fill_mode", False):
                return
            if not getattr(self, "_split_placing", False):
                self._pane_user_split = True
            x = int(round(int(self._preview_body.sash_coord(0)[0]) / max(0.5, UI_SCALE)))
            body_logical = self._preview_body.winfo_width() / max(0.5, UI_SCALE)
            if 300 <= x <= max(940, int(body_logical * 0.85)):
                GUI_PREFS["preview_split"] = x
                if body_logical > 200:
                    GUI_PREFS["preview_split_ratio"] = round(max(0.20, min(0.85, x / float(body_logical))), 4)
                if self._sash_save_after:
                    try:
                        self.after_cancel(self._sash_save_after)
                    except Exception:
                        pass
                self._sash_save_after = self.after(500, self._save_layout_prefs)
        except Exception:
            pass

    def _apply_layout_preset(self, key: str, persist: bool = True):
        # 布局预设按「视频区占 body 宽度比例」存（标准 45% = 截图里的三区同屏：左视频 / 右频谱+校对 / 下字幕表）
        specs = {"standard": (True, True, 0.57), "preview": (False, False, 0.56), "proof": (True, False, 0.38)}
        if key not in specs:
            key = "standard"
        side, shortcuts, ratio = specs[key]
        GUI_PREFS["layout_preset"] = key
        GUI_PREFS["show_shortcut_card"] = shortcuts
        GUI_PREFS["preview_split_ratio"] = ratio
        self._set_sidebar_visible(side)
        self._set_shortcut_card(shortcuts)
        if self._current_page == "preview":
            self._vsash_user = False
            self._pane_user_split = False
            def _apply_preset_layout():
                self._place_vsplit_default()
                if float(getattr(self, "_video_aspect", 0) or 0) > 0.05 and getattr(self, "preview_video", None):
                    self._schedule_fit_video_pane(30)
                else:
                    self._place_hsplit_ratio(ratio)
            self.after(60, _apply_preset_layout)
        if persist:
            self._save_layout_prefs()
        if hasattr(self, "var_status"):
            self.var_status.set(f"已切换工作区布局：{dict((k, n) for n, k in LAYOUT_PRESETS).get(key, key)}")

    def _save_layout_prefs(self):
        self._sash_save_after = None
        try:
            cfg = read_config()
            g = cfg.setdefault("gui", {})
            ratio = self._split_ratio()
            try:
                body = getattr(self, "_preview_body", None)
                bl = (body.winfo_width() / max(0.5, UI_SCALE)) if (body is not None and body.winfo_exists()) else 0.0
            except Exception:
                bl = 0.0
            split_px = int(round(bl * ratio)) if bl > 200 else int(GUI_PREFS.get("preview_split", 480))
            GUI_PREFS["preview_split"] = split_px
            g["layout"] = {
                "preset": GUI_PREFS.get("layout_preset", "standard"),
                "sidebar_visible": bool(self._side_visible),
                "show_shortcut_card": bool(GUI_PREFS.get("show_shortcut_card", True)),
                "preview_split": split_px,
                "preview_split_ratio": round(ratio, 4),
                "vsash_ratio": round(float(getattr(self, "_vsash_base_ratio", 0) or float(GUI_PREFS.get("vsash_ratio", PREVIEW_VSASH_RATIO_DEFAULT) or PREVIEW_VSASH_RATIO_DEFAULT)), 3),
            }
            save_config(cfg)
        except Exception:
            pass

    def _show_layout_menu(self, widget):
        m = tk.Menu(self, tearoff=0, bg=C_CARD, fg=C_TEXT, activebackground=C_ACCENT,
                    activeforeground=C_ON_ACCENT, relief="flat", bd=1)
        cur = GUI_PREFS.get("layout_preset", "standard")
        for label, key in LAYOUT_PRESETS:
            m.add_command(label=("●  " if key == cur else "○  ") + i18(label),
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
        try:
            self._mode_changed()
        except Exception:
            pass
        self._apply_language(self)
        try:
            if hasattr(self, "var_status"):
                self.var_status.set(i18("就绪"))
        except Exception:
            pass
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
        try:
            self._vocab_update_selector_summary()
        except Exception:
            pass
        try:
            if getattr(self, "_vocab_all", None) is not None and hasattr(self, "_vocab_render"):
                self._vocab_render()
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
        """遍历控件树翻译界面文本（静态文本按源文案重译，动态文本遇到已收录文案也会刷新）。"""
        if i18n is None:
            return
        if w is None:
            w = self
        if isinstance(w, tk.Menu):
            self._i18n_menu(w)
            return
        # 自绘复选框/单选框：按保存的中文源文案重绘标签
        if isinstance(w, NiceCheck):
            try:
                w._redraw()
            except Exception:
                pass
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
                        src = i18n.to_source(cur)
                        w._i18n_src = src
                    if cur == src or cur == last:
                        new = i18(src)
                        w._i18n_last = new
                        if new != cur:
                            w.configure(text=new)
                    else:
                        # 动态改写过但仍能识别为已知界面文案（如“就绪”/“下载中…”）
                        new = i18(i18n.to_source(cur))
                        if new != cur:
                            w._i18n_src = i18n.to_source(cur)
                            w._i18n_last = new
                            w.configure(text=new)
            except Exception:
                pass
        if "values" in opts and not skip:
            try:
                raw = w.cget("values")
                vals = [str(v) for v in (self.tk.splitlist(raw) if isinstance(raw, str) else raw)]
                orig = getattr(w, "_i18n_vals_src", None)
                last_vals = getattr(w, "_i18n_vals_last", None)
                if orig is None:
                    orig = [i18n.to_source(v) for v in vals]
                    w._i18n_vals_src = orig
                newvals = [i18(v) for v in orig]
                if vals == orig or vals == last_vals or vals == newvals:
                    if newvals != vals:
                        w.configure(values=newvals)
                    w._i18n_vals_last = list(newvals)
                    try:
                        cur = str(w.get())
                    except Exception:
                        cur = ""
                    idx = -1
                    for seq in (vals, orig, last_vals or []):
                        if cur in seq:
                            idx = seq.index(cur)
                            break
                    if 0 <= idx < len(newvals):
                        var = str(w.cget("textvariable"))
                        if var:
                            self.setvar(var, newvals[idx])
                        else:
                            w.set(newvals[idx])
                else:
                    # 程序按当前语言重设过选项：重新记录源文案与当前值
                    w._i18n_vals_src = [i18n.to_source(v) for v in vals]
                    w._i18n_vals_last = list(vals)
            except Exception:
                pass
        if "textvariable" in opts and not skip and "values" not in opts:
            # Label/Button 等通过 textvariable 显示的短文案（如“尚未加载字幕”“就绪”）
            try:
                var = str(w.cget("textvariable"))
                if var:
                    cur = str(self.getvar(var))
                    if cur:
                        src = i18n.to_source(cur)
                        new = i18(src)
                        if new != cur:
                            self.setvar(var, new)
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
                        heads[col] = i18n.to_source(cur)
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
        if key != "preview" and getattr(self, "_video_fill_mode", False):
            self._exit_video_fill()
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
        if key != "preview" and getattr(self, "_zone_cur", None):
            self._zone_cur = None
            try:
                self.after(80, lambda: self._apply_zone_focus(None))
            except Exception:
                pass
        if key == "preview":
            try:
                self.focus_set()
            except Exception:
                pass
            if not getattr(self, "_preview_split_applied", False):
                self._preview_split_applied = True
                # 按比例恢复三区布局（左视频 / 右频谱+校对 / 下字幕表 同屏），不再写死某个像素宽度
                self.after(80, self._apply_saved_preview_split)
            if not self._live_active:
                self._load_preview(auto=False)
            self._sync_preview_video()
        elif key == "models":
            self._refresh_model_status()
            self._refresh_dl_defaults()
        elif key == "glossary":
            try:
                self._vocab_on_page_shown()
            except Exception:
                pass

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
        for _c in range(3):
            modes_row.grid_columnconfigure(_c, weight=1, uniform="modecard")
        for i, (label, key, desc) in enumerate(ASR_MODES):
            _r, _c = divmod(i, 3)
            box = tk.Frame(modes_row, bg=C_SOFT, highlightbackground=C_BORDER, highlightthickness=1, cursor="hand2")
            box.grid(row=_r, column=_c, sticky="nsew", padx=(0 if _c == 0 else 8, 0), pady=(0 if _r == 0 else 8, 0))
            head = tk.Frame(box, bg=C_SOFT, cursor="hand2")
            head.pack(fill="x", padx=10, pady=(8, 0))
            ind = tk.Label(head, text="○", bg=C_SOFT, fg=C_MUTED, font=F(11, True), cursor="hand2")
            ind.pack(side="left", padx=(0, 6))
            title = tk.Label(head, text=label, bg=C_SOFT, fg=C_TEXT, font=F(10, True), anchor="w", cursor="hand2")
            title.pack(side="left", fill="x", expand=True)
            desc_lb = tk.Label(box, text=desc, bg=C_SOFT, fg=C_MUTED, font=F(8), wraplength=430, justify="left", anchor="w", cursor="hand2")
            desc_lb.pack(anchor="w", fill="x", padx=(31, 10), pady=(2, 9))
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
        self.var_ts = tk.BooleanVar(value=True)
        self.chk_ts = NiceCheck(checks, text="文件名加时间戳后缀（防覆盖）", variable=self.var_ts,
                                     bg=C_CARD, activebackground=C_CARD, fg=C_TEXT, selectcolor=C_ACCENT, font=F(9), anchor="w")
        self.chk_ts.pack(side="left", padx=(18, 0))

        self.ocr_box = tk.Frame(grid, bg=C_CARD)
        self.ocr_box.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        lbl(self.ocr_box, "字幕位置", 0, 0, sticky="w").pack(side="left")
        self.var_ocr_mode = tk.StringVar(value=OCR_MODES[0][0])
        self.cb_ocr_mode = ttk.Combobox(self.ocr_box, textvariable=self.var_ocr_mode, values=[x[0] for x in OCR_MODES], state="readonly", width=30)
        self.cb_ocr_mode.pack(side="left", padx=(10, 20))
        lbl(self.ocr_box, "OCR 格式", 0, 0, sticky="w").pack(side="left")
        self.var_ocr_fmt = tk.StringVar(value=OCR_FMTS[2][0])
        self.cb_ocr_fmt = ttk.Combobox(self.ocr_box, textvariable=self.var_ocr_fmt, values=[x[0] for x in OCR_FMTS], state="readonly", width=14)
        self.cb_ocr_fmt.pack(side="left", padx=(10, 0))
        lbl(self.ocr_box, "输出内容", 0, 0, sticky="w").pack(side="left", padx=(18, 0))
        self.var_ocr_out = tk.StringVar(value=OCR_OUTPUTS[0][0])
        self.cb_ocr_out = ttk.Combobox(self.ocr_box, textvariable=self.var_ocr_out, values=[x[0] for x in OCR_OUTPUTS], state="readonly", width=34)
        self.cb_ocr_out.pack(side="left", padx=(10, 0))
        lbl(self.ocr_box, "OCR 语种包", 0, 0, sticky="w").pack(side="left", padx=(18, 0))
        self._ocr_pack_label_to_code = {}
        self._ocr_pack_labels = []
        if LS is not None:
            for _pk in LS.ocr_packs_installed():
                _lb = LS.OCR_PACKS[_pk]["label"]
                self._ocr_pack_label_to_code[_lb] = _pk
                self._ocr_pack_labels.append(_lb)
        if not self._ocr_pack_labels:
            self._ocr_pack_labels = ["中文 / 日文 / 英文 / 多语种（PP-OCRv6）"]
            self._ocr_pack_label_to_code = {self._ocr_pack_labels[0]: "zh"}
        self.var_ocr_lang = tk.StringVar(value=self._ocr_pack_labels[0])
        self.cb_ocr_lang = ttk.Combobox(self.ocr_box, textvariable=self.var_ocr_lang, values=self._ocr_pack_labels, state="readonly", width=34)
        self.cb_ocr_lang.pack(side="left", padx=(10, 0))

        self.ocr_model_box = tk.Frame(grid, bg=C_CARD)
        self.ocr_model_box.grid(row=4, column=0, columnspan=4, sticky="w", pady=(8, 0))
        lbl(self.ocr_model_box, "OCR 模型", 0, 0, sticky="w").pack(side="left")
        self.var_ocr_engine = tk.StringVar(value=OCR_ENGINES[0][0])
        self.cb_ocr_engine = ttk.Combobox(self.ocr_model_box, textvariable=self.var_ocr_engine,
                                          values=[x[0] for x in OCR_ENGINES],
                                          state="readonly", width=34)
        self.cb_ocr_engine.pack(side="left", padx=(10, 0))
        tk.Label(self.ocr_model_box,
                 text="默认 PP-OCRv6；想测试更高识别率可选 GLM-OCR Q8（仅支持对话/字幕轨道，不支持整页模式）",
                 bg=C_CARD, fg=C_MUTED, font=F(8)).pack(side="left", padx=(12, 0))

        # 多语言 ASR：源语言 / 目标语言 / 排布
        self.multi_box = tk.Frame(grid, bg=C_CARD)
        self.multi_box.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        lbl(self.multi_box, "源语言", 0, 0, sticky="w").pack(side="left")
        self._multi_src_label_to_code = {}
        self._multi_src_labels = [LS.asr_lang_label("ko")] if LS else ["韩语"]
        self._multi_src_label_to_code = {self._multi_src_labels[0]: "ko"}
        self.var_src_lang = tk.StringVar(value=self._multi_src_labels[0])
        self.cb_src_lang = ttk.Combobox(self.multi_box, textvariable=self.var_src_lang, values=self._multi_src_labels, state="readonly", width=18)
        self.cb_src_lang.pack(side="left", padx=(8, 16))
        lbl(self.multi_box, "翻译到", 0, 0, sticky="w").pack(side="left")
        self._multi_dst_label_to_code = {}
        self._multi_dst_labels = []
        if LS is not None:
            for _k, _v in LS.TARGETS.items():
                _lb = "简体中文" if _k == "zh-Hans" else ("繁体中文" if _k == "zh-Hant" else _v)
                self._multi_dst_label_to_code[_lb] = _k
                self._multi_dst_labels.append(_lb)
        if not self._multi_dst_labels:
            self._multi_dst_labels = ["简体中文", "繁体中文", "日语", "韩语", "英语"]
            self._multi_dst_label_to_code = {"简体中文": "zh-Hans", "繁体中文": "zh-Hant", "日语": "ja", "韩语": "ko", "英语": "en"}
        self.var_dst_lang = tk.StringVar(value="简体中文")
        self.cb_dst_lang = ttk.Combobox(self.multi_box, textvariable=self.var_dst_lang, values=self._multi_dst_labels, state="readonly", width=14)
        self.cb_dst_lang.pack(side="left", padx=(8, 16))
        lbl(self.multi_box, "字幕排布", 0, 0, sticky="w").pack(side="left")
        self._multi_layout_label_to_code = {}
        self._multi_layout_labels = []
        if LS is not None:
            for _k, _v in LS.LAYOUTS.items():
                self._multi_layout_label_to_code[_v] = _k
                self._multi_layout_labels.append(_v)
        self.var_layout = tk.StringVar(value=self._multi_layout_labels[0] if self._multi_layout_labels else "双语：原文在上，译文在下")
        self.cb_layout = ttk.Combobox(self.multi_box, textvariable=self.var_layout, values=self._multi_layout_labels, state="readonly", width=30)
        self.cb_layout.pack(side="left", padx=(8, 0))
        for _cb in (getattr(self, "cb_eng", None), getattr(self, "cb_src_lang", None), getattr(self, "cb_dst_lang", None), getattr(self, "cb_layout", None)):
            if _cb is not None:
                _cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_multi_langs())

        self.gal_box = tk.Frame(grid, bg=C_CARD)
        self.gal_box.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        lbl(self.gal_box, "语音引擎", 0, 0, sticky="w").pack(side="left")
        self.var_gal_backend = tk.StringVar(value="MOSS 精修")
        self.cb_gal_backend = ttk.Combobox(self.gal_box, textvariable=self.var_gal_backend, values=["MOSS 精修", "C2 高速"], state="readonly", width=18)
        self.cb_gal_backend.pack(side="left", padx=(10, 0))
        lbl(self.gal_box, "对比方式", 0, 0, sticky="w").pack(side="left", padx=(18, 0))
        self.var_gal_track = tk.StringVar(value=GAL_TRACK_CHOICES[0][0])
        self.cb_gal_track = ttk.Combobox(
            self.gal_box, textvariable=self.var_gal_track,
            values=[x[0] for x in GAL_TRACK_CHOICES],
            state="readonly", width=40)
        self.cb_gal_track.pack(side="left", padx=(8, 0))
        self.cb_gal_track.bind("<<ComboboxSelected>>", lambda _e: self._mode_changed())

        self.asr_hint = tk.Label(grid, text="C2 最快，MOSS 最准，MOSS 快速兼顾速度与质量。", bg=C_CARD, fg=C_MUTED, font=F(8))
        self.asr_hint.grid(row=5, column=0, columnspan=4, sticky="w", pady=(8, 0))

        fcard = self._card(page, "全局词库文件显示选项", "隐藏 TXT / JSON 辅助文件；隐藏后也不再为词库生成无关的 TXT / JSON 文件")
        self.var_hide_txt_json = tk.BooleanVar(value=bool(GUI_PREFS.get("hide_txt_json", False)))
        NiceCheck(fcard, text="不显示 TXT / JSON 文件（不再生成 先看我_词库修改.txt / meta.json）",
                  variable=self.var_hide_txt_json, command=self._on_hide_txt_json_toggled,
                  bg=C_CARD, activebackground=C_CARD, fg=C_TEXT, selectcolor=C_ACCENT,
                  font=F(9), anchor="w", cursor="hand2").pack(anchor="w", pady=(2, 2))
        tk.Label(fcard, text="只隐藏词库/词表导航里的 .txt、.json 项；不删除已有文件。勾选后后续自动建库也不再写说明 TXT 与 meta.json。",
                 bg=C_CARD, fg=C_MUTED, font=F(8), anchor="w").pack(anchor="w", pady=(2, 0))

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

    def _map_code(self, attr, value, default):
        mp = getattr(self, attr, {})
        if value in mp:
            return mp[value]
        for k, v in mp.items():
            if i18(k) == value or (i18n is not None and value in i18n.all_translations(k)):
                return v
        return default

    def _multi_src_code(self):
        return self._map_code("_multi_src_label_to_code", self.var_src_lang.get(), "ko")

    def _multi_dst_code(self):
        return self._map_code("_multi_dst_label_to_code", self.var_dst_lang.get(), "zh-Hans")

    def _multi_layout_code(self):
        return self._map_code("_multi_layout_label_to_code", self.var_layout.get(), "bi_src_top")

    def _ocr_lang_code(self):
        return self._map_code("_ocr_pack_label_to_code", self.var_ocr_lang.get(), "zh")

    def _ocr_engine_code(self):
        return _pair_code(self.var_ocr_engine.get(), OCR_ENGINES, "v6")

    def _multi_eng_code(self):
        """把带优缺点备注的当前识别引擎显示文本反查为内部代码。"""
        lbl = self.var_eng.get()
        mp = getattr(self, "_multi_eng_label_to_code", {}) or {}
        if lbl in mp:
            return mp[lbl]
        for shown, c in mp.items():
            if i18(shown) == lbl or (i18n is not None and lbl in i18n.all_translations(shown)):
                return c
        return _pair_code(lbl, MULTI_ENGINES, "turbo")

    def _refresh_multi_langs(self, keep_mt_code: str | None = None):
        """按当前识别引擎刷新源语言；再按语言方向刷新可用翻译模型，避免选到不支持而报错。"""
        mode = next((k for name, k, _ in ASR_MODES
                     if name == self.var_mode_label.get() or name == (i18n.to_source(self.var_mode_label.get()) if i18n else self.var_mode_label.get())), "asr")
        if mode != "multi":
            return
        cur_eng = self._multi_eng_code()
        codes = LS.asr_langs(cur_eng) if LS is not None else ["auto", "ja", "ko", "zh", "en"]
        labels_raw = [LS.asr_lang_label(c) for c in codes] if LS is not None else list(codes)
        labels = [i18(lb) for lb in labels_raw]
        self._multi_src_label_to_code = {}
        for raw, shown, c in zip(labels_raw, labels, codes):
            self._multi_src_label_to_code[raw] = c
            self._multi_src_label_to_code[shown] = c
        self.cb_src_lang.configure(values=labels)
        cur = self._multi_src_code()
        if cur not in codes:
            prefer = "ko" if "ko" in codes else ("en" if "en" in codes else codes[0])
            self.var_src_lang.set(i18(LS.asr_lang_label(prefer) if LS is not None else prefer))
        else:
            self.var_src_lang.set(i18(LS.asr_lang_label(cur) if LS is not None else cur))
        src = self._multi_src_code()
        dst = self._multi_dst_code()
        # 识别引擎下拉：保留当前引擎，显示对应源语言的优缺点备注
        eng_pairs = multi_engine_options(src)
        self._multi_eng_label_to_code = {lab: code for lab, code in eng_pairs}
        self._multi_eng_code_to_label = {code: lab for lab, code in eng_pairs}
        self.cb_eng.configure(values=[lab for lab, _ in eng_pairs])
        self.var_eng.set(self._multi_eng_code_to_label.get(cur_eng, eng_pairs[0][0]))
        if LS is not None:
            mt_keys = LS.mt_models_for(src, dst)
        else:
            mt_keys = ["gal37vk", "qwen3vl8bvk"]
        mt_pairs = [(lb, key) for lb, key in MT_CHOICES if key in mt_keys]
        mt_labels = [i18(lb) for lb, key in mt_pairs]
        self.cb_mt.configure(values=mt_labels)
        cur_mt_code = keep_mt_code or _pair_code(self.var_mt.get(), MT_CHOICES, None) or _pair_code(self.var_mt.get(), OCR_MT_CHOICES, None)
        pick = next((i18(lb) for lb, key in mt_pairs if key == cur_mt_code), None)
        if pick is None:
            # 默认用通用多语模型；日→简中优先保留 Sakura-Galtransl
            want = "qwen3vl8bvk" if "qwen3vl8bvk" in mt_keys else (mt_keys[0] if mt_keys else "")
            pick = next((i18(lb) for lb, key in mt_pairs if key == want), mt_labels[0] if mt_labels else "")
        self.var_mt.set(pick)
        # 翻译模型和目标语言始终允许选择；排布选“只要原文”时后端自动跳过翻译
        self.cb_mt.configure(state="readonly")
        self.cb_dst_lang.configure(state="readonly")

    def _mode_changed(self):
        label = self.var_mode_label.get()
        src_label = i18n.to_source(label) if i18n is not None else label
        mode = next((k for name, k, _ in ASR_MODES if name == label or name == src_label), "asr")
        self.ocr_box.grid_remove()
        if hasattr(self, "ocr_model_box"):
            self.ocr_model_box.grid_remove()
        self.gal_box.grid_remove()
        if hasattr(self, "multi_box"):
            self.multi_box.grid_remove()

        def apply_pairs(cb, var, pairs, default_code=None):
            """按下拉内部代码保留当前选择，并把显示文本刷新为当前界面语言。"""
            if cb is None:
                return default_code
            try:
                code = _pair_code(var.get(), pairs, default_code)
                labels = [i18(lb) for lb, _ in pairs]
                cb.configure(values=labels)
                pick = next((i18(lb) for lb, c in pairs if c == code), labels[0] if labels else "")
                var.set(pick)
                return code
            except Exception:
                return default_code

        # 切换语言前先把旧语言下的当前选择还原成内部代码，避免重置成第一项或残留旧语言
        _mt_code = (_pair_code(self.var_mt.get(), MT_CHOICES, None)
                    or _pair_code(self.var_mt.get(), OCR_MT_CHOICES, None) or "gal37vk")
        _out_code = _pair_code(self.var_ocr_out.get(), OCR_OUTPUTS, "bi")
        _ocr_eng_code = _pair_code(self.var_ocr_engine.get(), OCR_ENGINES, "v6")
        _eng_code = _pair_code(self.var_eng.get(), ENGINES, "cohere")
        apply_pairs(getattr(self, "cb_ocr_out", None), getattr(self, "var_ocr_out", None), OCR_OUTPUTS, _out_code)
        apply_pairs(getattr(self, "cb_ocr_engine", None), getattr(self, "var_ocr_engine", None), OCR_ENGINES, _ocr_eng_code)
        apply_pairs(getattr(self, "cb_ocr_mode", None), getattr(self, "var_ocr_mode", None), OCR_MODES, "track")
        apply_pairs(getattr(self, "cb_ocr_fmt", None), getattr(self, "var_ocr_fmt", None), OCR_FMTS, "ass,srt")
        apply_pairs(getattr(self, "cb_lang", None), getattr(self, "var_lang", None), LANGS, "bi")
        apply_pairs(getattr(self, "cb_fmt", None), getattr(self, "var_fmt", None), FMTS, "srt,ass")
        try:
            _ocr_lang_code = self._ocr_lang_code()
            _raw_langs = list(getattr(self, "_ocr_pack_labels", []) or [])
            _shown_langs = [i18(x) for x in _raw_langs]
            self.cb_ocr_lang.configure(values=_shown_langs)
            _pick_lang = next((i18(x) for x in _raw_langs
                               if self._ocr_pack_label_to_code.get(x) == _ocr_lang_code), _shown_langs[0] if _shown_langs else "")
            self.var_ocr_lang.set(_pick_lang)
        except Exception:
            pass

        if mode == "multi":
            cur_eng = self._multi_eng_code()
            self._multi_eng_label_to_code = {}
            self._multi_eng_code_to_label = {}
            vals = [i18(x[0]) for x in MULTI_ENGINES]
            self.cb_eng.configure(values=vals, state="readonly")
            self.var_eng.set(i18(next((lb for lb, k in MULTI_ENGINES if k == cur_eng), MULTI_ENGINES[0][0])))
            for w in (self.cb_fmt, self.cb_mt):
                w.configure(state="readonly")
            for w in (self.cb_lang, self.chk_song):
                w.configure(state="disabled")
            self.multi_box.grid()
            self._refresh_multi_langs(keep_mt_code=_mt_code)
            self.asr_hint.configure(text=i18("多语言：先选识别引擎（括号内已标注优缺点，Whisper 快但安静段/伴奏处可能幻听或重复），再选源语言/翻译到/排布；只要原文时会跳过翻译。"))
            return
        if mode == "ocr_tr":
            for w in (self.cb_eng, self.cb_lang, self.cb_fmt, self.chk_song):
                try:
                    w.configure(state="disabled")
                except Exception:
                    pass
            apply_pairs(self.cb_mt, self.var_mt, OCR_MT_CHOICES, _mt_code)
            self.cb_mt.configure(state="readonly")
            apply_pairs(self.cb_ocr_out, self.var_ocr_out, OCR_OUTPUTS, _out_code)
            self.cb_ocr_out.configure(state="readonly")
            self.ocr_box.grid()
            self.ocr_model_box.grid()
            self.asr_hint.configure(text=i18("OCR 识别硬字幕/画面文字后翻译（适用于有日文对话框 + 中文翻译的视频）：『输出内容』选中日双语（日文底部 + 中文底部）→ 日文底部 + 中文底部；选中日双语（顶部日文 + 底部中文）→ 顶部日文 + 底部中文；选中文单独 → 只出中文译文；选日文单独 → 只出日文原文、不翻译。"))
            return
        if mode == "ocr":
            for w in (self.cb_eng, self.cb_lang, self.cb_fmt, self.cb_mt, self.chk_song):
                try:
                    w.configure(state="disabled")
                except Exception:
                    pass
            apply_pairs(self.cb_ocr_out, self.var_ocr_out, OCR_OUTPUTS, _out_code)
            self.cb_ocr_out.configure(state="readonly")
            self.ocr_box.grid()
            self.ocr_model_box.grid()
            self.asr_hint.configure(text=i18("OCR 只识别硬字幕与画面文字，不翻译；适用于有日文对话框 + 中文翻译的画面：『输出内容』选中日双语（日文底部 + 中文底部）、中日双语（顶部日文 + 底部中文）、中文单独或日文单独；在视频旁输出同名 ASS / SRT 原文。"))
            return
        apply_pairs(self.cb_eng, self.var_eng, ENGINES, _eng_code)
        apply_pairs(self.cb_mt, self.var_mt, MT_CHOICES, _mt_code)
        self.cb_eng.configure(state="readonly")
        for w in (self.cb_eng, self.cb_lang, self.cb_fmt, self.cb_mt, self.chk_song):
            try:
                w.configure(state="readonly" if isinstance(w, ttk.Combobox) else "normal")
            except Exception:
                pass
        if mode == "galgame":
            self.gal_box.grid()
            try:
                self.cb_lang.configure(state="disabled")
            except Exception:
                pass
            apply_pairs(self.cb_gal_track, self.var_gal_track, GAL_TRACK_CHOICES, "fuse")
            apply_pairs(self.cb_gal_backend, self.var_gal_backend, [("MOSS 精修", "moss"), ("C2 高速", "cohere")], "moss")
            _track = _pair_code(self.var_gal_track.get(), GAL_TRACK_CHOICES, "fuse")
            if _track == "bi":
                self.asr_hint.configure(text=i18("双轨对照（OCR / ASR 原文+译文）：最多四行——OCR 画面文字原文+译文、ASR 语音原文+译文各占一轨；ASR 在顶部，OCR 在底部，处理单个视频。"))
            elif _track == "source":
                self.asr_hint.configure(text=i18("双轨对照（只要原文）：不翻译，只保留 ASR 语音日文原文（顶部）+ OCR 画面文字原文（底部），处理单个视频。"))
            elif _track == "zh":
                self.asr_hint.configure(text=i18("双轨对照（只要译文）：只保留中文——ASR 语音译文在顶部，OCR 画面文字译文在底部，处理单个视频。"))
            elif _track == "zh_bottom":
                self.asr_hint.configure(text=i18("双轨对照（只要译文·都在底部）：ASR 译文与 OCR 译文都放在画面底部，重叠时 ASR 自动抬到 OCR 上方，处理单个视频。"))
            else:
                self.asr_hint.configure(text=i18("OCR 画面文字与 ASR 语音识别互补融合成一条字幕（原文+译文），处理单个视频；要分开对照请在上方「对比方式」选双轨选项。"))
        else:
            self.asr_hint.configure(text=i18("C2 最快，MOSS 最准，MOSS 快速兼顾速度与质量。"))

    # -------------------------------------------------------------- 预览页
    def _init_preview_vsash(self, force: bool = False):
        """Aegisub 式上下布局：上方视频 + 音频/编辑区，下方全宽字幕表（默认固定露出 5 行）。
        首次显示、窗口高度变化、或 Tk 重排把分隔条挪走时自动放回默认位置；用户手动拖动后不再自动覆盖。"""
        try:
            main = self._preview_main
            if not main.winfo_exists():
                return
            h = main.winfo_height()
            if h < 200 or getattr(self, "_video_fill_mode", False):
                return
            if getattr(self, "_vsash_user", False):
                return
            hl = h / max(0.5, UI_SCALE)
            want_log = int(round(hl - self._lower_target_logical()))
            want_log = max(160, min(int(round(hl * 0.86)), want_log))
            try:
                cur_log = main.sash_coord(0)[1] / max(0.5, UI_SCALE)
            except Exception:
                cur_log = -999
            if (not force) and abs(cur_log - want_log) <= 8 and getattr(self, "_vsash_inited", False):
                self._vsash_h = h
                return
            self._place_vsplit_default()
        except Exception:
            pass

    def _on_vsash_user(self, event=None):
        try:
            if getattr(self, "_video_fill_mode", False):
                return
            if event is not None and str(event.widget) == str(self._preview_main):
                h = self._preview_main.winfo_height()
                if h >= 200:
                    y = self._preview_main.sash_coord(0)[1]
                    # sash_coord 与 winfo_height 同为物理像素：比值与 DPI / 窗口尺寸无关，可持久化
                    r = max(0.24, min(0.90, float(y) / float(h)))
                    self._vsash_base_ratio = r
                    self._vsash_ratio = r
                    GUI_PREFS["vsash_ratio"] = round(r, 3)
                self._vsash_user = True
                if getattr(self, "_sash_save_after", None):
                    try:
                        self.after_cancel(self._sash_save_after)
                    except Exception:
                        pass
                self._sash_save_after = self.after(500, self._save_layout_prefs)
        except Exception:
            pass

    def _build_preview_page(self):
        page = self._make_page("preview")

        top = tk.Frame(page, bg=C_BG)
        top.pack(fill="x", pady=(0, 6))
        self.var_preview = tk.StringVar(value="尚未加载字幕")
        tk.Label(top, textvariable=self.var_preview, bg=C_BG, fg=C_MUTED, font=F(9)).pack(side="left", fill="x", expand=True)
        self._button(top, "刷新", lambda: self._load_preview(auto=True), kind="ghost").pack(side="right", padx=(6, 0))
        self._button(top, "打开字幕文件…", self._pick_subtitle, kind="ghost").pack(side="right", padx=(6, 0))
        self._button(top, "打开输出目录", self._open_out, kind="ghost").pack(side="right", padx=(6, 0))
        self._btn_subtools = self._button(top, "字幕工具 ▾", lambda: self._show_subtitle_menu(self._btn_subtools), kind="ghost")
        self._btn_subtools.pack(side="right", padx=(6, 0))
        self._button(top, "样式编辑器…", self._open_style_editor, kind="ghost").pack(side="right", padx=(6, 0))

        # 外层面板：上（视频 + 音频频谱/校对） / 下（全宽字幕表）——对齐 Aegisub 布局
        main = tk.PanedWindow(page, orient="vertical", bg=C_BORDER, sashwidth=5, sashrelief="flat",
                              bd=0, opaqueresize=True)
        main.pack(fill="both", expand=True)
        self._preview_main = main
        self._vsash_inited = False

        body = tk.PanedWindow(main, orient="horizontal", bg=C_BORDER, sashwidth=5, sashrelief="flat",
                              bd=0, opaqueresize=True)
        self._preview_body = body
        body.bind("<ButtonRelease-1>", self._on_preview_sash)
        body.bind("<Configure>", self._on_body_configure, add="+")
        _split = int(GUI_PREFS.get("preview_split", 480))

        # ---------------- 左上：视频预览 ----------------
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
        self.btn_shortcut = tk.Button(head, text="快捷键", command=self._toggle_shortcut_card, bg=C_SOFT,
                                      fg=C_TEXT, activebackground=C_BORDER, relief="flat", bd=0,
                                      padx=8, pady=3, font=F(8), cursor="hand2")
        self.btn_shortcut.pack(side="right", padx=(0, 6))
        tk.Button(head, text="选择视频…", command=self._pick_preview_video, bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BORDER, relief="flat", bd=0, padx=8, pady=3, font=F(8), cursor="hand2").pack(side="right", padx=(0, 6))

        holder = tk.Frame(lw, bg="#000000", height=160)
        self._video_holder = holder
        # 视频画面占满上半区全部剩余空间（宽、高都跟着区域走，不再是固定尺寸/被下方控件挡住的条）
        holder.pack(fill="both", expand=True)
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
        self.video_canvas.bind("<Configure>", lambda e: self._on_video_canvas_configure(e))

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
        self._overlay_cues = []
        self._sub_hit_boxes = []
        self._split_before_big = None

        ctrl = tk.Frame(lw, bg=C_CARD)
        self._video_ctrl = ctrl
        # 播放控制条放到视频下方（Aegisub 式：上方视频，下方进度条 + 控制条 + 快捷卡片）
        ctrl.pack(side="bottom", fill="x", pady=(0, 4), before=holder)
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
        self.lbl_video_zoom = tk.Label(ctrl, textvariable=self.var_video_zoom, bg=C_CARD, fg=C_TEXT,
                                       font=(MONO_FONT, 8), width=6, cursor="hand2")
        self.lbl_video_zoom.pack(side="right", padx=(1, 1))
        self.lbl_video_zoom.bind("<Button-1>", lambda e: self._reset_video_view())
        tk.Button(ctrl, text="−", command=lambda: self._zoom_video(-1), bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BUTTON_HOVER, relief="flat", bd=0, padx=5, pady=5, font=F(8), cursor="hand2").pack(side="right")

        # 进度条：自绘粗条（紧贴视频正下方），亮橙色 + 白色圆点，比系统灰细条显眼得多；支持点击 / 拖动直接跳转
        self._play_frac = 0.0
        pb_holder = tk.Frame(lw, bg=C_CARD, height=24)
        self._pb_holder = pb_holder
        pb_holder.pack(side="bottom", fill="x", pady=(2, 2), before=holder)
        pb_holder.pack_propagate(False)
        self.play_pb = tk.Canvas(pb_holder, bg=C_CARD, height=24, highlightthickness=0, bd=0, cursor="hand2")
        self.play_pb.pack(fill="both", expand=True)
        self._pb_track = self.play_pb.create_rectangle(0, 0, 1, 1, fill=PROGRESS_TRACK, outline="")
        self._pb_fill = self.play_pb.create_rectangle(0, 0, 1, 1, fill=PROGRESS_FILL, outline="")
        self._pb_dot = self.play_pb.create_oval(0, 0, 1, 1, fill="#ffffff", outline=PROGRESS_FILL, width=2)
        self.play_pb.bind("<Configure>", lambda e: self._draw_play_progress())
        self.play_pb.bind("<Button-1>", self._on_progress_click)
        self.play_pb.bind("<B1-Motion>", self._on_progress_drag)
        self.play_pb.bind("<ButtonRelease-1>", self._on_progress_release)

        # 快捷键不再占视频下方一长条：全部空间让给视频画面，右上角「快捷键」按钮弹出独立浮窗查看
        self.shortcut_card = None

        # ---------------- 右上：音频频谱 + 手动校对 ----------------
        right = tk.Frame(body, bg=C_BG, width=1, height=1)
        try:
            right.pack_propagate(False)  # 允许视频放大时右侧面板跟随缩小
        except Exception:
            pass
        body.add(left, minsize=200, width=_split, stretch="never")
        body.add(right, minsize=260, stretch="always")
        self._preview_right = right

        tl_card = tk.Frame(right, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        tl_card.pack(fill="x")
        tl_head = tk.Frame(tl_card, bg=C_CARD)
        tl_head.pack(fill="x", padx=8, pady=(5, 2))
        tk.Label(tl_head, text="音频频谱", bg=C_CARD, fg=C_TEXT, font=F(9, True)).pack(side="left")
        tk.Label(tl_head, text="Ctrl+滚轮缩放 · 双击复位", bg=C_CARD, fg=C_MUTED, font=F(7)).pack(side="left", padx=(6, 0))
        tk.Button(tl_head, text="适应", command=self._reset_tl_zoom, bg=C_SOFT, fg=C_TEXT, activebackground=C_BORDER,
                  relief="flat", bd=0, padx=6, pady=2, font=F(8), cursor="hand2").pack(side="right", padx=(2, 0))
        self.var_tl_zoom = tk.StringVar(value="适应")
        tk.Label(tl_head, textvariable=self.var_tl_zoom, bg=C_CARD, fg=C_MUTED, font=(MONO_FONT, 8), width=5).pack(side="right", padx=(2, 0))
        tk.Button(tl_head, text="＋", command=lambda: self._tl_zoom_step(1.6, None), bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BORDER, relief="flat", bd=0, padx=6, pady=2, font=F(8), cursor="hand2").pack(side="right", padx=(2, 0))
        tk.Button(tl_head, text="−", command=lambda: self._tl_zoom_step(1.0 / 1.6, None), bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BORDER, relief="flat", bd=0, padx=6, pady=2, font=F(8), cursor="hand2").pack(side="right")

        self.tl_canvas = tk.Canvas(tl_card, height=70, bg=C_SUB_BG, highlightthickness=0, bd=0, cursor="hand2")
        self.tl_canvas.pack(fill="x", padx=8, pady=(0, 6))
        self.tl_canvas.bind("<Button-1>", self._on_timeline_click)
        self.tl_canvas.bind("<B1-Motion>", self._on_timeline_drag)
        self.tl_canvas.bind("<MouseWheel>", self._on_timeline_wheel)
        self.tl_canvas.bind("<Control-MouseWheel>", self._on_timeline_wheel)
        self.tl_canvas.bind("<Double-Button-1>", self._on_timeline_dblclick)
        self.tl_canvas.bind("<Configure>", lambda e: self._schedule_timeline_draw())
        self._tl_cue_items = []
        self._tl_playhead = None
        self._tl_pad = 8

        ed = tk.Frame(right, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        ed.pack(fill="both", expand=True, pady=(6, 0))
        edw = tk.Frame(ed, bg=C_CARD)
        edw.pack(fill="both", expand=True, padx=12, pady=6)
        trow = tk.Frame(edw, bg=C_CARD)
        trow.pack(fill="x")
        tk.Label(trow, text="手动校对", bg=C_CARD, fg=C_TEXT, font=F(10, True)).pack(side="left")
        tk.Label(trow, text="00:00:01.234 或秒数", bg=C_CARD, fg=C_MUTED, font=F(8)).pack(side="left", padx=(8, 0))
        tk.Button(trow, text="样式编辑器…", command=self._open_style_editor, bg=C_SOFT, fg=C_TEXT,
                  activebackground=C_BORDER, relief="flat", bd=0, padx=8, pady=3, font=F(8), cursor="hand2").pack(side="right")

        timerow = tk.Frame(edw, bg=C_CARD)
        timerow.pack(fill="x", pady=(4, 3))
        tk.Label(timerow, text="开始", bg=C_CARD, fg=C_MUTED, font=F(9)).pack(side="left")
        self.var_edit_start = tk.StringVar()
        self.ent_edit_start = tk.Entry(timerow, textvariable=self.var_edit_start, font=F(9), width=13, relief="solid", bd=1, highlightthickness=0)
        self.ent_edit_start.pack(side="left", padx=(5, 10), ipady=2)
        tk.Label(timerow, text="结束", bg=C_CARD, fg=C_MUTED, font=F(9)).pack(side="left")
        self.var_edit_end = tk.StringVar()
        self.ent_edit_end = tk.Entry(timerow, textvariable=self.var_edit_end, font=F(9), width=13, relief="solid", bd=1, highlightthickness=0)
        self.ent_edit_end.pack(side="left", padx=(5, 0), ipady=2)
        self.var_edit_idx = tk.StringVar(value="未选中")
        tk.Label(timerow, textvariable=self.var_edit_idx, bg=C_CARD, fg=C_ACCENT, font=F(9, True)).pack(side="right")

        def sbtn(parent, text, cmd, primary=False, danger=False):
            if primary:
                bg, fg, act = C_ACCENT, C_ON_ACCENT, C_ACCENT_DARK
            elif danger:
                bg, fg, act = C_DANGER_BG, C_BAD, C_BAD
            else:
                bg, fg, act = C_SOFT, C_TEXT, C_BORDER
            return tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=act, activeforeground=fg,
                             relief="flat", bd=0, padx=9, pady=3, font=F(9, primary), cursor="hand2")

        # 按钮行用 side="bottom" 先占位，窗口较矮（4K 225%）时只压缩文本编辑框，按钮永不消失
        btns2 = tk.Frame(edw, bg=C_CARD)
        btns2.pack(side="bottom", fill="x", pady=(4, 0))
        for _t, _cmd in [("设开始", lambda: self._set_cue_edge("start")),
                         ("设结束", lambda: self._set_cue_edge("end")),
                         ("在光标处拆分", self._split_cue_at_playhead),
                         ("合并下一句", self._join_next_cue),
                         ("调轴…", self._open_shift_times)]:
            tk.Button(btns2, text=_t, command=_cmd, bg=C_SOFT, fg=C_TEXT, activebackground=C_BORDER,
                      relief="flat", bd=0, padx=7, pady=2, font=F(8), cursor="hand2").pack(side="left", padx=(0, 4))

        btns = tk.Frame(edw, bg=C_CARD)
        btns.pack(side="bottom", fill="x", pady=(4, 0))
        sbtn(btns, "应用修改", self._apply_edit, primary=True).pack(side="left")
        sbtn(btns, "上一句", self._prev_cue).pack(side="left", padx=(6, 0))
        sbtn(btns, "下一句", self._next_cue).pack(side="left", padx=(4, 0))
        sbtn(btns, "新增", self._add_cue).pack(side="left", padx=(4, 0))
        sbtn(btns, "删除", self._delete_cue, danger=True).pack(side="left", padx=(4, 0))
        sbtn(btns, "复制文本", self._copy_selected_cue).pack(side="left", padx=(4, 0))

        self.txt_edit_text = tk.Text(edw, height=2, width=24, font=F(10), wrap="word", relief="solid", bd=1, highlightthickness=0,
                                     bg=C_CARD, fg=C_TEXT, insertbackground=C_TEXT, padx=6, pady=4)
        self.txt_edit_text.pack(fill="both", expand=True)
        for _w in (self.ent_edit_start, self.ent_edit_end):
            _w.bind("<Return>", self._on_editor_enter)
            _w.bind("<KP_Enter>", self._on_editor_enter)
        self.txt_edit_text.bind("<Return>", self._on_editor_enter)
        self.txt_edit_text.bind("<KP_Enter>", self._on_editor_enter)
        self.txt_edit_text.bind("<Shift-Return>", lambda e: (self.txt_edit_text.insert("insert", "\n"), "break")[1])

        # ---------------- 下方：全宽字幕表（# / 开始 / 结束 / 字/秒 / 样式 / 文本） ----------------
        lower = tk.Frame(main, bg=C_BG)
        main.add(body, minsize=200, stretch="always")
        main.add(lower, minsize=150, stretch="never")
        self._preview_lower = lower

        search = tk.Frame(lower, bg=C_BG)
        search.pack(fill="x", pady=(2, 2))
        tk.Label(search, text="搜索", bg=C_BG, fg=C_MUTED, font=F(9)).pack(side="left")
        self.var_search = tk.StringVar()
        self.ent_search = tk.Entry(search, textvariable=self.var_search, font=F(10), relief="solid", bd=1, highlightthickness=0)
        self.ent_search.pack(side="left", fill="x", expand=True, padx=(8, 8), ipady=2)
        self.var_search.trace_add("write", lambda *_: self._render_preview())
        self._button(search, "替换…", self._open_replace_dialog, kind="ghost").pack(side="right", padx=(6, 0))
        self.var_cue_count = tk.StringVar(value="共 0 条")
        tk.Label(search, textvariable=self.var_cue_count, bg=C_BG, fg=C_MUTED, font=F(8)).pack(side="right", padx=(0, 6))

        _cue = getattr(self, "_cue_palette", None) or {"bg": C_CARD, "fg": C_TEXT, "border": C_BORDER}
        self._cue_active_fg = C_ACCENT if _cue["bg"] != "#ffffff" else "#d81e1e"
        tbl = tk.Frame(lower, bg=_cue["bg"], highlightbackground=_cue["border"], highlightthickness=1)
        inner = tk.Frame(tbl, bg=_cue["bg"])
        inner.pack(fill="both", expand=True, padx=6, pady=6)
        cols = ("idx", "start", "end", "cps", "style", "text")
        self.tree = ttk.Treeview(inner, columns=cols, show="headings", height=6, style="Cue.Treeview",
                                 selectmode="extended")
        for c, title, w, anchor in [("idx", "#", 36, "center"), ("start", "开始时间", 104, "center"),
                                    ("end", "结束时间", 104, "center"), ("cps", "字/秒", 58, "center"),
                                    ("style", "样式", 88, "center"), ("text", "文本", 300, "w")]:
            self.tree.heading(c, text=title, anchor=anchor)
            self.tree.column(c, width=S(w), minwidth=S(w), anchor=anchor, stretch=(c == "text"))
        ysb = ttk.Scrollbar(inner, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ysb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ysb.pack(side="right", fill="y")
        # 行配色：暗色主题 = 主题中性灰底 + 浅字（选中暖琥珀底）；白色主题白底黑字、选中浅绿
        self._row_colors = {"zh": (_cue["bg"], _cue["fg"]), "ja": (_cue["bg"], _cue["fg"]), "bi": (_cue["bg"], _cue["fg"])}
        for _lang, (_bg, _fg) in self._row_colors.items():
            self.tree.tag_configure(f"row_{_lang}", background=_bg, foreground=_fg)
        self.tree.tag_configure("active", background=_cue["bg"], foreground=self._cue_active_fg)
        self._tree_active_idx = None
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Double-1>", lambda e: self.txt_edit_text.focus_set())
        self.tree.bind("<Button-3>", self._on_tree_context)
        self.tree.bind("<Control-c>", lambda e: (self._copy_selected_cue(), "break")[1])
        self._tree_menu = tk.Menu(self, tearoff=0, bg=C_CARD, fg=C_TEXT, activebackground=C_ACCENT,
                                  activeforeground="#ffffff", relief="flat", bd=1)
        self._tree_menu.add_command(label="定位到此句", command=lambda: self._select_idx(self._preview_selected or 0, True))
        self._tree_menu.add_command(label="复制字幕文本", command=self._copy_selected_cue)
        self._tree_menu.add_separator()
        self._tree_menu.add_command(label="设开始 = 当前播放时间", command=lambda: self._set_cue_edge("start"))
        self._tree_menu.add_command(label="设结束 = 当前播放时间", command=lambda: self._set_cue_edge("end"))
        self._tree_menu.add_command(label="在光标处拆分为两句", command=self._split_cue_at_playhead)
        self._tree_menu.add_command(label="与下一句合并", command=self._join_next_cue)
        self._tree_menu.add_separator()
        self._tree_menu.add_command(label="在此句后新增", command=self._add_cue)
        self._tree_menu.add_command(label="上移", command=lambda: self._move_cue(-1))
        self._tree_menu.add_command(label="下移", command=lambda: self._move_cue(1))
        self._tree_menu.add_separator()
        self._tree_menu.add_command(label="平移时间（调轴，所选行）…", command=self._open_shift_times)
        self._tree_menu.add_command(label="按开始时间排序", command=self._sort_cues)
        self._tree_menu.add_command(label="删除此句", command=self._delete_cue)
        self._tree_menu.add_separator()
        self._tree_menu.add_command(label="样式编辑器…", command=self._open_style_editor)

        ex = tk.Frame(lower, bg=C_BG)
        sbtn(ex, "导出 SRT", lambda: self._export_subtitle("srt"), primary=True).pack(side="left")
        sbtn(ex, "导出 ASS", lambda: self._export_subtitle("ass")).pack(side="left", padx=(6, 0))
        sbtn(ex, "打开视频文件夹", self._open_video_folder).pack(side="left", padx=(6, 0))
        ex_opt = tk.Frame(lower, bg=C_BG)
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
        self.var_edit_autosave = tk.BooleanVar(value=bool(GUI_PREFS.get("edit_autosave", True)))
        self.chk_edit_autosave = NiceCheck(ex_opt, text="修改后自动保存字幕", variable=self.var_edit_autosave,
                                           bg=C_BG, fg=C_TEXT, font=F(9), command=self._on_export_auto_toggled)
        self.chk_edit_autosave.pack(side="left", padx=(10, 0))
        ex_opt.pack(side="bottom", fill="x", pady=(2, 0))
        ex.pack(side="bottom", fill="x", pady=(3, 0))
        tbl.pack(fill="both", expand=True)

        self._vsash_user = False
        self._vsash_h = 0
        self._vsash_base_ratio = float(GUI_PREFS.get("vsash_ratio", PREVIEW_VSASH_RATIO_DEFAULT) or PREVIEW_VSASH_RATIO_DEFAULT)
        self._vsash_ratio = self._vsash_base_ratio
        # ---- 三区悬停放大 ----
        self._zone_video = left
        self._zone_table = lower
        self._zone_editor = right
        self._zone_cur = None
        self._zone_suspend = 0
        if not hasattr(self, "_zone_zoom") or not isinstance(getattr(self, "_zone_zoom", None), dict):
            self._zone_zoom = {"video": 1.0, "table": 1.0, "editor": 1.0}
        try:
            self.tree.bind("<Control-MouseWheel>", lambda e: self._on_zone_wheel(e, "table"), add="+")
            self.txt_edit_text.bind("<Control-MouseWheel>", lambda e: self._on_zone_wheel(e, "editor"), add="+")
        except Exception:
            pass
        if not getattr(self, "_zone_wheel_all_bound", False):
            self._zone_wheel_all_bound = True
            try:
                self.bind_all("<Control-MouseWheel>", self._on_ctrl_wheel_any, add="+")
            except Exception:
                pass
        main.bind("<Configure>", lambda e: self._init_preview_vsash())
        main.bind("<Map>", lambda e: self._schedule_vsplit_reassert(120), add="+")
        body.bind("<Map>", lambda e: self._schedule_vsplit_reassert(150), add="+")
        main.bind("<ButtonRelease-1>", self._on_vsash_user, add="+")
        try:
            self.after(120, lambda: self._init_preview_vsash(True))
            self.after(420, lambda: self._init_preview_vsash(True))
            self.after(800, lambda: self._init_preview_vsash(True))
        except Exception:
            pass
        if not getattr(self, "_zone_poll_started", False):
            self._zone_poll_started = True
            try:
                self.after(400, self._zone_hover_poll)
            except Exception:
                pass

    # ------------------------------------------------------------ 视频/时间轴
    @staticmethod
    def _fmt_ui_time(t: float) -> str:
        t = max(0.0, float(t))
        h = int(t // 3600)
        m = int((t % 3600) // 60)
        s = t % 60
        return f"{h}:{m:02d}:{s:05.2f}" if h else f"{m:02d}:{s:05.2f}"

    def _cue_spans(self):
        """全部字幕的 (起, 止) 秒数缓存：时间字符串只在真正改动时重新解析（播放/拖动时每 tick 调用）。"""
        cues = self.preview_cues
        try:
            sig = tuple((c[0], c[1]) for c in cues)
        except Exception:
            sig = None
        cache = getattr(self, "_cue_spans_cache", None)
        if cache is not None and sig is not None and cache[0] == sig:
            return cache[1]
        spans = []
        for c in cues:
            try:
                spans.append(_cue_times(c[0], c[1], fallback=0.0))
            except Exception:
                spans.append((0.0, 0.0))
        if sig is not None:
            self._cue_spans_cache = (sig, spans)
        return spans

    def _cue_span(self, idx: int):
        spans = self._cue_spans()
        if 0 <= idx < len(spans) and len(spans) == len(self.preview_cues):
            return spans[idx]
        c = self.preview_cues[idx]
        return _cue_times(c[0], c[1], fallback=0.0)

    def _fallback_duration(self) -> float:
        mx = 0.0
        for _a, b in self._cue_spans():
            if b > mx:
                mx = b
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
            self._cv_last_frame = None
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
        try:
            self._vocab_load_series_now()
        except Exception:
            pass
        self._frame_gen += 1
        self._frame_busy = False
        self._frame_pending = None
        self._last_frame_req = -10.0
        self._last_cv_draw = 0.0
        self._cv_last_frame = None
        self._audio_wav = None
        self._wave_peaks = []
        self._spectrum = []
        self._audio_rev = int(getattr(self, "_audio_rev", 0)) + 1
        self._tl_audio_cache = None
        self._tl_view_start = 0.0
        self._tl_view_dur = 0.0
        self._tl_zoom = 1.0
        self._preview_duration = video_duration(path)
        self._preview_time = 0.0
        self._video_zoom = 1.0
        self._video_pan_x = 0.0
        self._video_pan_y = 0.0
        self._pane_user_split = False
        self._fit_retry_cnt = 0
        self._video_aspect = 0.0
        try:
            import cv2 as _cv2p
            _c = _cv2p.VideoCapture(str(path))
            if _c.isOpened():
                _vw = float(_c.get(_cv2p.CAP_PROP_FRAME_WIDTH) or 0)
                _vh = float(_c.get(_cv2p.CAP_PROP_FRAME_HEIGHT) or 0)
                if _vw > 0 and _vh > 0:
                    self._video_aspect = _vw / _vh
            _c.release()
        except Exception:
            pass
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
        for _ms in (60, 180, 420):
            self.after(_ms, lambda: self._schedule_fit_video_pane(10))
        # 后台抽取音频（用于同步播放 + 波形显示）
        gen = self._frame_gen
        threading.Thread(target=self._audio_worker, args=(gen, path), daemon=True).start()

    def _audio_worker(self, gen: int, video: Path):
        wav = extract_audio_wav(video, self._audio_tmp)
        peaks = waveform_peaks(wav) if wav else []
        spec = audio_spectrum(wav) if wav else []
        self.q.put(("audio_ready", (gen, str(wav) if wav else "", peaks, spec)))

    def _on_audio_ready(self, gen: int, wav: str, peaks: list, spectrum: list | None = None):
        if gen != self._frame_gen:
            return
        self._wave_peaks = peaks or []
        self._spectrum = spectrum or []
        self._audio_rev = int(getattr(self, "_audio_rev", 0)) + 1
        self._tl_audio_cache = None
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
            for _a, b in self._cue_spans():
                if b > mx:
                    mx = b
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

    def _on_video_canvas_configure(self, event=None):
        try:
            self._refresh_video_view(False)
        except Exception:
            pass
        try:
            if not getattr(self, "_split_placing", False) and not getattr(self, "_video_fill_mode", False):
                self._schedule_fit_video_pane(50)
        except Exception:
            pass

    def _video_view_size(self):
        w = self.video_canvas.winfo_width() if hasattr(self, "video_canvas") else 440
        h = self.video_canvas.winfo_height() if hasattr(self, "video_canvas") else 280
        return (w if w > 20 else 440, h if h > 20 else 280)

    def _video_target_size(self, w: int, h: int):
        cw, ch = self._video_view_size()
        # 100% = 完整显示整帧（contain）：取较小的缩放比，等比放大到视频区能容纳的最大尺寸，
        # 画面一帧不裁、全部看得见（4:3 / 16:9 都不切头切尾，也不会缩成中间一小块）。
        # >100% 才是继续放大，超出部分按住画面拖动查看（此时 cover 裁切）。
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

    def _place_video_photo(self, photo, tw: int, th: int, disp=None):
        """显示一帧画面。tw/th 为逻辑画面尺寸（按 1920×1080 字幕坐标换算与平移范围用）；
        disp 为图片实际像素尺寸——铺满/放大裁切视图时图片本身就是视口大小 (cw,ch)，直接居中贴。"""
        self._video_photo = photo
        self._video_item_size = (tw, th)
        self._video_disp_size = tuple(disp) if disp else (tw, th)
        try:
            self.video_canvas.itemconfigure(self._video_item, state="hidden")
            self.video_canvas.itemconfigure(self._video_photo_item, image=photo, state="normal")
            cw, ch = self._video_view_size()
            # 画面比视口大（铺满裁切 / 放大后）时允许拖动平移，最多拖到画面边缘贴合视口边缘
            mx = max(0.0, (tw - cw) / 2.0)
            my = max(0.0, (th - ch) / 2.0)
            self._video_pan_x = max(-mx, min(mx, self._video_pan_x))
            self._video_pan_y = max(-my, min(my, self._video_pan_y))
            if disp:
                self.video_canvas.coords(self._video_photo_item, cw / 2.0, ch / 2.0)
            else:
                self.video_canvas.coords(self._video_photo_item, cw / 2.0 + self._video_pan_x, ch / 2.0 + self._video_pan_y)
            self.var_video_zoom.set(self._fmt_zoom(self._video_zoom))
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
        """刷新画面：缩放 / 分隔条变化时只需把「上一帧」按新尺寸重新贴一次，不必重新 seek 解码（seek 一次 80~130ms）。"""
        if not getattr(self, "preview_video", None):
            return
        try:
            if (not force) and self._cv_cap is not None and getattr(self, "_cv_last_frame", None) is not None:
                self._cv_present(None)
                return
            self._show_frame(self._preview_time, force=True)
            if self._cv_cap is None:
                self._request_frame(self._preview_time, force=True)
        except Exception:
            pass

    @staticmethod
    def _fmt_zoom(z: float) -> str:
        pct = float(z) * 100.0
        if abs(pct - round(pct)) < 0.05:
            return f"{int(round(pct))}%"
        return f"{pct:.1f}%"

    def _zoom_video(self, delta: int, around=None):
        old = self._video_zoom
        nz = old
        if delta > 0:
            nz = next((s_ for s_ in VIDEO_ZOOM_STEPS if s_ > old + 1e-6), VIDEO_ZOOM_STEPS[-1])
        else:
            nz = next((s_ for s_ in reversed(VIDEO_ZOOM_STEPS) if s_ < old - 1e-6), VIDEO_ZOOM_STEPS[0])
        if abs(nz - old) < 1e-4:
            return
        if abs(nz - old) < 1e-4:
            return
        if nz <= 1.0 + 1e-6:
            self._video_pan_x = 0.0
            self._video_pan_y = 0.0
        if around and old > 0:
            cw, ch = self._video_view_size()
            k = nz / old
            self._video_pan_x = (self._video_pan_x - (around[0] - cw / 2.0)) * k + (around[0] - cw / 2.0)
            self._video_pan_y = (self._video_pan_y - (around[1] - ch / 2.0)) * k + (around[1] - ch / 2.0)
        self._video_zoom = nz
        try:
            self.var_video_zoom.set(self._fmt_zoom(nz))
        except Exception:
            pass
        self._refresh_video_view(False)

    def _reset_video_view(self):
        self._video_zoom = 1.0
        self._video_pan_x = 0.0
        self._video_pan_y = 0.0
        self._pane_user_split = False
        try:
            self.var_video_zoom.set("100%")
        except Exception:
            pass
        self._refresh_video_view(False)
        self._schedule_fit_video_pane(20)

    def _on_video_wheel(self, event):
        """滚轮：缩放视频画面（100% = 完整显示整帧，往上放大后按住画面拖动查看；双击画面 / 点「适应」回 100%）。
        Ctrl+滚轮：只放大 / 缩小视频区（区域变大变小），画面自动按新的区域宽高等比铺满、完整显示。"""
        try:
            st = int(getattr(event, "state", 0))
            d = 1 if int(getattr(event, "delta", 0)) > 0 else -1
            if st & 0x0004:  # Ctrl 按住：只调视频区大小，不动画面缩放
                self._zone_nudge("video", d)
            else:  # 普通滚轮：缩放画面（以鼠标位置为锚点）
                self._zoom_video(d, around=(event.x, event.y))
        except Exception:
            pass
        return "break"

    def _on_video_press(self, event):
        hit = self._hit_sub_at(event.x, event.y)
        if hit:
            hidx, cc = hit
            self._sub_drag = {
                "idx": hidx,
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
        if not self._video_drag:
            return
        cw, ch = self._video_view_size()
        tw, th = getattr(self, "_video_item_size", (0, 0)) or (0, 0)
        if tw <= cw + 1 and th <= ch + 1:
            return
        x0, y0, px, py = self._video_drag
        dx, dy = event.x - x0, event.y - y0
        if abs(dx) + abs(dy) > 3:
            self._video_moved = True
        self._video_pan_x = px + dx
        self._video_pan_y = py + dy
        # 拖动画面的平移：只重裁上一帧，30ms 节流（每帧只重算视口大小的图）
        now = time.perf_counter()
        if now - getattr(self, "_last_pan_present", 0.0) >= 0.030:
            self._last_pan_present = now
            if getattr(self, "_cv_last_frame", None) is not None:
                self._cv_present(None)
            elif self._video_photo is not None and self._video_item_size[0] > 0:
                self._place_video_photo(self._video_photo, *self._video_item_size)

    def _on_video_motion(self, event):
        try:
            cw, ch = self._video_view_size()
            tw, th = getattr(self, "_video_item_size", (0, 0)) or (0, 0)
            if self._hit_sub_at(event.x, event.y) is not None:
                self.video_canvas.config(cursor="fleur")
            elif tw > cw + 1 or th > ch + 1:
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
            # 点到字幕但没拖动：选中字幕表对应行，并切换播放/暂停
            try:
                _idx = sd.get("idx")
                if _idx is not None and 0 <= _idx < len(self.preview_cues):
                    self._select_idx(_idx, seek=False)
                    self._apply_tree_active(_idx)
            except Exception:
                pass
            self._toggle_play()
            return
        if not self._video_moved:
            self._toggle_play()
        else:
            try:
                self._refresh_video_view(False)
            except Exception:
                pass
        self._video_drag = None

    def _cv_present(self, fr=None):
        """把一帧 BGR 画面贴到画布；fr=None 表示按当前缩放/平移重贴上一帧。
        铺满裁切 / 放大时只裁出视口里真正看得到的那块源画面再缩放到视口大小：
        每帧像素数恒等于视频区大小，不会因为铺满或放大而变慢（这是卡顿的根因）。"""
        cv2 = self._cv2
        if fr is not None:
            self._cv_last_frame = fr
        fr = getattr(self, "_cv_last_frame", None)
        if fr is None or cv2 is None:
            return
        h, w = fr.shape[:2]
        if w <= 0 or h <= 0:
            return
        if abs(float(getattr(self, "_video_aspect", 0) or 0) - (w / float(h))) > 0.01:
            self._video_aspect = w / float(h)
        cw, ch = self._video_view_size()
        tw, th = self._video_target_size(w, h)
        Image, ImageTk = self._pil
        if tw >= cw and th >= ch and cw >= 16 and ch >= 16:
            mx = max(0.0, (tw - cw) / 2.0)
            my = max(0.0, (th - ch) / 2.0)
            self._video_pan_x = max(-mx, min(mx, self._video_pan_x))
            self._video_pan_y = max(-my, min(my, self._video_pan_y))
            rx = cw / 2.0 + self._video_pan_x - tw / 2.0
            ry = ch / 2.0 + self._video_pan_y - th / 2.0
            ix0 = max(0, min(w - 2, int(round((0.0 - rx) / tw * w))))
            ix1 = max(ix0 + 2, min(w, int(round((cw - rx) / tw * w))))
            iy0 = max(0, min(h - 2, int(round((0.0 - ry) / th * h))))
            iy1 = max(iy0 + 2, min(h, int(round((ch - ry) / th * h))))
            crop = fr[iy0:iy1, ix0:ix1]
            interp = cv2.INTER_AREA if (ix1 - ix0) >= cw else cv2.INTER_LINEAR
            resized = cv2.resize(crop, (cw, ch), interpolation=interp)
            rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            photo = ImageTk.PhotoImage(Image.fromarray(rgb))
            self._place_video_photo(photo, tw, th, disp=(cw, ch))
            return
        interp = cv2.INTER_AREA if tw <= w else cv2.INTER_CUBIC
        resized = cv2.resize(fr, (max(2, tw), max(2, th)), interpolation=interp)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        photo = ImageTk.PhotoImage(Image.fromarray(rgb))
        self._place_video_photo(photo, tw, th)

    def _show_cv_frame(self, t: float, force: bool = False):
        """OpenCV 取帧。

        force=True ：用户 seek / 点时间轴 —— 必要时 cap.set 定位后读帧（单次 70~130ms，只在跳转时发生）。
        播放中     ：顺序解码 + 只读需要的帧；只有漂移超过 ±0.5s 才 seek，
                     避免旧逻辑「每 tick 都 cap.set → 每帧 100ms → 越卡越追不上」的雪崩。
        """
        cap = self._cv_cap
        cv2 = self._cv2
        if cap is None or cv2 is None:
            return
        now = time.perf_counter()
        if not force and now - self._last_cv_draw < 0.040:
            return
        t = max(0.0, float(t))
        fps = max(1.0, float(self._cv_fps or 25.0))
        dt = 1.0 / fps
        try:
            if force:
                if t < self._cv_next_t - dt * 1.5 or t > self._cv_next_t + dt * 1.5:
                    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
                    self._cv_next_t = t
                frame = None
                for _ in range(3):
                    ok, fr = cap.read()
                    if not ok or fr is None:
                        break
                    frame = fr
                    self._cv_next_t += dt
                    if self._cv_next_t > t:
                        break
                if frame is None:
                    return
                self._cv_present(frame)
                self._last_cv_draw = time.perf_counter()
                return
            if t < self._cv_next_t - 0.50 or t > self._cv_next_t + 0.60:
                cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
                self._cv_next_t = t
            frame = None
            reads = 0
            while self._cv_next_t <= t + 0.004 and reads < 3:
                ok, fr = cap.read()
                reads += 1
                if not ok or fr is None:
                    break
                frame = fr
                self._cv_next_t += dt
            if reads >= 3 and self._cv_next_t < t - 0.04:
                self._cv_next_t = t  # 解码跟不上实时：丢帧对齐时钟，不强行追帧
            if frame is None:
                return
            self._cv_present(frame)
            self._last_cv_draw = now
        except Exception:
            pass

    def _update_time_label(self):
        if not hasattr(self, "var_video_time"):
            return
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        self.var_video_time.set(f"{self._fmt_ui_time(self._preview_time)} / {self._fmt_ui_time(dur)}")
        try:
            self._set_play_progress((max(0.0, min(1.0, self._preview_time / dur)) if dur > 0 else 0.0))
        except Exception:
            pass

    def _set_play_progress(self, frac: float):
        try:
            self._play_frac = max(0.0, min(1.0, float(frac or 0.0)))
        except Exception:
            self._play_frac = 0.0
        self._draw_play_progress()

    def _draw_play_progress(self):
        """自绘进度条：深色轨道 + 亮橙进度 + 白色圆点。"""
        try:
            cv = self.play_pb
            w = cv.winfo_width()
            h = cv.winfo_height()
            if w < 10 or h < 4:
                return
            frac = float(getattr(self, "_play_frac", 0.0) or 0.0)
            # 粗细按画布高度等比（高分屏不会变细线）：轨道高约 1/5，圆点直径约 3/4
            r = max(4.0, h * 0.22)
            m = r + 2.0
            x0, x1 = m, max(m + 2.0, w - m)
            cy = h / 2.0
            bh = max(3.0, h * 0.17)
            cv.coords(self._pb_track, x0, cy - bh, x1, cy + bh)
            fx = x0 + (x1 - x0) * frac
            cv.coords(self._pb_fill, x0, cy - bh, max(x0 + 1.0, fx), cy + bh)
            cv.coords(self._pb_dot, fx - r, cy - r, fx + r, cy + r)
        except Exception:
            pass

    def _update_overlay(self):
        """显示当前时刻所有生效的字幕（双语硬字幕拆成的日文条 + 中文条同一时间段内同时生效，必须一起画，不能只看第一条）。"""
        if not hasattr(self, "var_sub_overlay"):
            return
        cues = self.preview_cues
        spans = self._cue_spans()
        active = []
        for i in range(min(len(cues), len(spans))):
            a, b = spans[i]
            if a <= self._preview_time < b:
                active.append(i)
        if not active:
            for i in range(min(len(cues), len(spans))):
                a, b = spans[i]
                if abs(self._preview_time - b) < 1e-4:
                    active.append(i)
        self._overlay_cues = active
        idx = self._cue_index_at(self._preview_time)
        if idx is None and active:
            idx = active[0]
        txt = str(cues[idx][2]).strip() if (idx is not None and idx < len(cues)) else ""
        self._overlay_cue_idx = idx
        self.var_sub_overlay.set(txt if txt else " ")
        self._draw_sub_overlay()
        try:
            self._apply_tree_active(idx)
        except Exception:
            pass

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

    def _visible_video_rect(self):
        """视频画面在画布内实际可见的区域（铺满裁切 / 放大平移后 = 画面与视口的交集）。
        未拖动 \pos 的字幕按各自对齐方式贴在这个可见区域边缘，保证任何窗口比例下都看得见。"""
        rx, ry, rw, rh = self._canvas_video_rect()
        try:
            cw, ch = self._video_view_size()
        except Exception:
            return rx, ry, rw, rh
        x0 = max(0.0, rx)
        y0 = max(0.0, ry)
        x1 = min(float(cw), rx + rw)
        y1 = min(float(ch), ry + rh)
        if x1 - x0 < 20.0 or y1 - y0 < 20.0:
            return rx, ry, rw, rh
        return x0, y0, x1 - x0, y1 - y0

    def _sub_cue_lines(self, txt: str, ja_top: bool = False, flags=None):
        """把一条字幕文本拆成要画的 (文本, 语言) 行列表。
        flags 存在时逐行以音轨 flag 为准：0=原声/日文轨(顶部)，1=译文/中文轨(底部)。"""
        lines = []
        raw_txt = str(txt).replace("\r\n", "\n").replace("\r", "\n").replace("\\N", "\n")
        row_lines = [ln.strip() for ln in raw_txt.split("\n") if ln.strip()]
        if flags and row_lines:
            fl = normalize_cue_flags("\n".join(row_lines), flags)
            only_src = all(int(f) == TRACK_SRC for f in fl)
            # 单语日文（没有同时间轴中文对照）按普通字幕放底部；日文在顶部只用于中日对照
            src_lang = "ja" if (not only_src or ja_top) else "zh"
            for ln, f in zip(row_lines, fl):
                lang = src_lang if int(f) == TRACK_SRC else "zh"
                if lines and lines[-1][1] == lang:
                    lines[-1] = (lines[-1][0] + "\n" + ln, lang)
                else:
                    lines.append((ln, lang))
            return lines
        ja, zh = split_cue_languages(txt)
        if ja and zh and ja.strip() != zh.strip():
            lines.append((ja, "ja"))
            lines.append((zh, "zh"))
        elif zh:
            lines.append((zh, "zh"))
        elif ja:
            # 单独一条原文：默认贴底部；若同一时间码另有独立中文条（SRT 双语拆分条），
            # 原文条由调用方传 ja_top=True，按 JA 样式放顶部，中文条放底部，避免两行重叠。
            lines.append((ja, "ja" if ja_top else "zh"))
        else:
            for ln in txt.split("\n"):
                ln = ln.strip()
                if ln:
                    lines.append((ln, "zh"))
        return lines

    def _hit_sub_at(self, x, y):
        """命中测试：返回 (cue_idx, 字幕块中心) 或 None。"""
        for idx, bb, cc in (getattr(self, "_sub_hit_boxes", None) or []):
            if bb[0] <= x <= bb[2] and bb[1] <= y <= bb[3]:
                return idx, cc
        bb = getattr(self, "_sub_bbox", None)
        if bb and getattr(self, "_overlay_cue_idx", None) is not None and bb[0] <= x <= bb[2] and bb[1] <= y <= bb[3]:
            return self._overlay_cue_idx, (getattr(self, "_sub_center_canvas", None) or ((bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0))
        return None

    def _draw_sub_overlay(self):
        c = getattr(self, "video_canvas", None)
        if c is None:
            return
        try:
            if not c.winfo_exists():
                return
        except Exception:
            return
        active = getattr(self, "_overlay_cues", None)
        if active is None:
            _i0 = getattr(self, "_overlay_cue_idx", None)
            active = [_i0] if _i0 is not None else []
        active = [i for i in active if isinstance(i, int) and 0 <= i < len(self.preview_cues)]

        def _clear():
            if getattr(self, "_sub_draw_sig", None) is not None:
                try:
                    c.delete("subov")
                except Exception:
                    pass
                self._sub_draw_sig = None
            self._sub_bbox = None
            self._sub_center_canvas = None
            self._sub_hit_boxes = []

        if not active or getattr(self, "_video_photo", None) is None:
            _clear()
            return
        rx, ry, rw, rh = self._canvas_video_rect()
        if rw <= 10 or rh <= 10:
            return
        vx, vy, vw, vh = self._visible_video_rect()
        k = rh / 1080.0
        items = []
        sig_items = []
        # 同一时间码同时存在独立的日文条和中文条（SRT 双语通常拆成两条）时，
        # 日文条按 JA 顶部样式绘制、中文条按 Default 底部样式绘制，不能都贴底重叠。
        pair_langs = {}
        for i in active:
            cue = self.preview_cues[i]
            txt = str(cue[2]).strip()
            if not txt:
                continue
            key = (str(cue[0]), str(cue[1]))
            flags_ = cue_flags(cue)
            if flags_:
                flset = {"ja" if int(f) == 0 else "zh" for f in flags_}
                if len(flset) == 1:
                    pair_langs.setdefault(key, set()).update(flset)
            else:
                ja_, zh_ = split_cue_languages(txt)
                if ja_ and not zh_:
                    pair_langs.setdefault(key, set()).add("ja")
                elif zh_ and not ja_:
                    pair_langs.setdefault(key, set()).add("zh")
        for i in active:
            cue = self.preview_cues[i]
            txt = str(cue[2]).strip()
            if not txt:
                continue
            dual_meta = None
            cue_fl = cue_flags(cue)
            if len(cue) > 4 and cue[4]:
                try:
                    meta = cue[4]
                    if txt == "\n".join(str(m[1]) for m in meta):
                        dual_meta = []
                        for style, ltext, top in meta:
                            role = _dual_line_layout(style, top)
                            lang, side = role if role else ("zh", "bottom")
                            for subln in str(ltext).split("\n"):
                                subln = subln.strip()
                                if subln:
                                    dual_meta.append((subln, lang, side))
                except Exception:
                    dual_meta = None
            pos = cue[3] if len(cue) > 3 else None
            if pos and (pos[0] is None or pos[1] is None):
                pos = None
            if dual_meta:
                lines = [(tx_, lang_) for tx_, lang_, _side in dual_meta]
                anchors = [side for _tx, _lang, side in dual_meta]
            else:
                ja_, zh_ = split_cue_languages(txt)
                ja_top = bool(ja_ and not zh_ and "zh" in pair_langs.get(
                    (str(cue[0]), str(cue[1])), set()))
                lines = self._sub_cue_lines(txt, ja_top=ja_top, flags=cue_fl)
                anchors = None
            if not lines:
                continue
            items.append((i, lines, pos, anchors))
            sig_items.append((i, txt, tuple(pos) if pos else None,
                              tuple(l[1] for l in lines), tuple(anchors) if anchors else None,
                              tuple(cue_fl) if cue_fl else None))
        if not items:
            _clear()
            return
        sig = (round(rx, 1), round(ry, 1), round(rw, 1), round(rh, 1), tuple(sig_items),
               json.dumps({kk: SUB_STYLES.get(kk) for kk in ("ja", "zh", "gap")}, sort_keys=True, ensure_ascii=False))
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
        self._sub_hit_boxes = []
        try:
            tk_sc = float(c.tk.call("tk", "scaling")) or 1.0
        except Exception:
            tk_sc = 1.0

        def _style(lang):
            return SUB_STYLES.get(lang) or SUB_STYLES["zh"]

        def _font(s, factor=1.0):
            px_size = float(s.get("size", 48)) * k * float(factor) * max(0.5, float(s.get("scale_y", 100)) / 100.0)
            pt = max(4, int(round(px_size / max(0.5, tk_sc))))
            fam = str(s.get("font") or "Microsoft YaHei")
            stl = []
            if s.get("bold"):
                stl.append("bold")
            if s.get("italic"):
                stl.append("italic")
            if s.get("underline"):
                stl.append("underline")
            if s.get("strikeout"):
                stl.append("overstrike")
            return (fam, pt, " ".join(stl)) if stl else (fam, pt)

        def _layout_block(text, style, max_w, max_h):
            """按视频可见宽度折行并测量整块高度；过长时缩小字号，保证字幕完整落在视频画面内。"""
            raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
            factor = 1.0
            best = None
            for _ in range(14):
                fnt = _font(style, factor)
                try:
                    fo = tkfont.Font(root=c, font=fnt)
                except Exception:
                    fo = tkfont.Font(font=fnt)
                rows = []
                for para in raw.split("\n"):
                    para = para.rstrip()
                    if not para:
                        rows.append("")
                        continue
                    cur = ""
                    for ch in para:
                        if cur and fo.measure(cur + ch) > max_w:
                            rows.append(cur)
                            cur = ch
                        else:
                            cur += ch
                    if cur:
                        rows.append(cur)
                if not rows:
                    rows = [""]
                line_h = max(1, int(fo.metrics("linespace")))
                total_h = line_h * len(rows)
                widest = max((int(fo.measure(x)) for x in rows), default=0)
                best = (fnt, "\n".join(rows), float(total_h), float(widest))
                if widest <= max_w and total_h <= max_h:
                    break
                sw = max_w / max(1.0, float(widest))
                sh = max_h / max(1.0, float(total_h))
                nxt = factor * min(0.96, max(0.55, min(sw, sh)))
                if abs(nxt - factor) < 0.005 or nxt < 0.22:
                    break
                factor = nxt
            return best

        def _h(s):
            return float(s.get("size", 48)) * 1.15 * k * max(0.5, float(s.get("scale_y", 100)) / 100.0)

        # 字幕只能画在可见视频画面内（不能越到画布黑边/被裁掉）
        wrap = max(40, int(vw * 0.92))
        max_block_h = max(20.0, vh * 0.42)
        gap = max(2.0, rh * float(SUB_STYLES.get("gap", 10)) / 1080.0)
        for idx, lines, pos, anchors in items:
            prim_lang = "zh" if any(l == "zh" for _t, l in lines) else ("ja" if any(l == "ja" for _t, l in lines) else lines[0][1])
            prim_idx = next((ii for ii, (_t, l) in enumerate(lines) if l == prim_lang), 0)
            layouts = [_layout_block(tx_, _style(lg_), float(wrap), max_block_h) for tx_, lg_ in lines]
            hs = [ly[2] for ly in layouts]
            ys = []
            x_cols = []
            if anchors:
                # 双轨 ASS 预览：按原来的上下轨位置画全部行，ASR 贴顶、OCR 贴底，
                # 顶部/底部各自按原 Dialogue 顺序向下/向上堆叠，长行换行也不重叠。
                cx = vx + vw / 2.0
                y_top = vy + 20.0 * k
                ys = [0.0] * len(lines)
                for ii, side in enumerate(anchors):
                    if side == "top":
                        hh = hs[ii]
                        ys[ii] = y_top + hh / 2.0
                        y_top += hh + max(2.0, gap * 0.6)
                y_bot = vy + vh - 30.0 * k
                for ii in range(len(lines) - 1, -1, -1):
                    if anchors[ii] != "top":
                        hh = hs[ii]
                        ys[ii] = y_bot - hh / 2.0
                        y_bot -= hh + max(2.0, gap * 0.6)
                x_cols = [1] * len(lines)
                yb = sum(ys) / len(ys)
            elif pos and len(lines) <= 1:
                # 单语字幕拖动过：整块堆叠在 \pos 处；双语仍按“原文顶部、中文底部”定位
                px, py = float(pos[0]), float(pos[1])
                cx = rx + px / 1920.0 * rw
                yb_target = ry + py / 1080.0 * rh
                ys = [0.0] * len(lines)
                ys[prim_idx] = 0.0
                for ii in range(prim_idx - 1, -1, -1):
                    ys[ii] = ys[ii + 1] - hs[ii + 1] / 2.0 - gap - hs[ii] / 2.0
                for ii in range(prim_idx + 1, len(lines)):
                    ys[ii] = ys[ii - 1] + hs[ii - 1] / 2.0 + gap + hs[ii] / 2.0
                yb0 = (ys[0] + ys[-1]) / 2.0
                ys = [yb_target + (y - yb0) for y in ys]
                yb = yb_target
                x_cols = [1] * len(lines)
            else:
                # 未拖动：每一行独立按自己样式的 Alignment(小键盘 1~9) + MarginV 定位（日文默认 8 顶部、中文默认 2 底部）
                for li, (_t, lang) in enumerate(lines):
                    s_ = _style(lang)
                    al = _si(s_.get("align", 2), 2)
                    if al < 1 or al > 9:
                        al = 2
                    arow_i, acol_i = (al - 1) // 3, (al - 1) % 3
                    mv_i = float(s_.get("margin_v", 48)) * k
                    # 用整块排版后的真实高度（可能已折成多行/缩放），不能用单行高度；
                    # 否则多行字幕会以单行中心为锚点上下同时溢出，顶行被推到画面顶部。
                    hh = float(layouts[li][2]) if li < len(layouts) else _h(s_)
                    if arow_i == 0:
                        ys.append(vy + vh - mv_i - hh / 2.0)
                    elif arow_i == 1:
                        ys.append(vy + vh / 2.0)
                    else:
                        ys.append(vy + mv_i + hh / 2.0)
                    x_cols.append(acol_i)
                cx = vx + vw / 2.0
                yb = sum(ys) / len(ys)

            groups = []
            for (text, lang), (fnt, draw_txt, _bh, _bw), cy_ in zip(lines, layouts, ys):
                s_ = _style(lang)
                angle = _sf(s_.get("angle", 0))
                ow_px = max(0.0, _sf(s_.get("outline_w", 0))) * k
                sh_px = max(0.0, _sf(s_.get("shadow_w", 0))) * k

                def _ct(text_, fill_, x_, y_, tag_, font_=fnt):
                    kw = dict(text=text_, font=font_, fill=fill_, anchor="center", width=wrap, justify="center",
                              tags=("subov", tag_))
                    if abs(angle) > 0.01:
                        try:
                            return c.create_text(x_, y_, angle=angle, **kw)
                        except Exception:
                            pass
                    return c.create_text(x_, y_, **kw)

                main = _ct(draw_txt, s_.get("color", "#FFFFFF"), cx, cy_, "subov_text")
                group = [main]
                if s_.get("opaque"):
                    bb = c.bbox(main) or (cx - 40, cy_ - 12, cx + 40, cy_ + 12)
                    pad_box = max(2.0, ow_px)
                    rect = c.create_rectangle(bb[0] - pad_box, bb[1] - pad_box, bb[2] + pad_box, bb[3] + pad_box,
                                              fill=s_.get("outline", "#000000"), outline="", tags=("subov", "subov_shadow"))
                    c.tag_lower(rect, main)
                    group.append(rect)
                elif ow_px > 0.05:
                    radii = [ow_px] if ow_px <= 1.6 else [ow_px * 0.55, ow_px]
                    for rr in radii:
                        for ox, oy in ((-rr, 0), (rr, 0), (0, -rr), (0, rr),
                                       (-rr * 0.7, -rr * 0.7), (rr * 0.7, -rr * 0.7),
                                       (-rr * 0.7, rr * 0.7), (rr * 0.7, rr * 0.7)):
                            it = _ct(draw_txt, s_.get("outline", "#000000"), cx + ox, cy_ + oy, "subov_shadow")
                            c.tag_lower(it, main)
                            group.append(it)
                if sh_px > 0.05:
                    sh = _ct(draw_txt, s_.get("shadow", "#000000"), cx + sh_px, cy_ + sh_px, "subov_shadow")
                    c.tag_lower(sh, main)
                    group.append(sh)
                # 兜底：实际 bbox 若仍越过视频可见区域，整体平移回画面内
                bb0 = c.bbox(main)
                if bb0:
                    pad_v = 2.0
                    dx = dy = 0.0
                    if bb0[0] < vx + pad_v:
                        dx = vx + pad_v - bb0[0]
                    elif bb0[2] > vx + vw - pad_v:
                        dx = (vx + vw - pad_v) - bb0[2]
                    if bb0[1] < vy + pad_v:
                        dy = vy + pad_v - bb0[1]
                    elif bb0[3] > vy + vh - pad_v:
                        dy = (vy + vh - pad_v) - bb0[3]
                    if abs(dx) > 0.5 or abs(dy) > 0.5:
                        for it in group:
                            try:
                                c.move(it, dx, dy)
                            except Exception:
                                pass
                groups.append((group, main, s_.get("color", "#FFFFFF"), lang))
            if not pos:
                for (text, lang), _cy, col, (group, gmain, _col, _lang) in zip(lines, ys, x_cols, groups):
                    if col not in (0, 2):
                        continue
                    s_ = _style(lang)
                    m_lr = float(s_.get("margin_l" if col == 0 else "margin_r", 60)) * k
                    bb = c.bbox(gmain)
                    if not bb:
                        continue
                    target = (vx + m_lr) if col == 0 else (vx + vw - m_lr)
                    dx = (target - bb[0]) if col == 0 else (target - bb[2])
                    if abs(dx) > 0.5:
                        for it in group:
                            try:
                                c.move(it, dx, 0)
                            except Exception:
                                pass
            for _group, gmain, _col, _lang in groups:
                c.tag_raise(gmain)
            bbox = [1e9, 1e9, -1e9, -1e9]
            for _group, gmain, _col, _lang in groups:
                bb = c.bbox(gmain)
                if bb:
                    bbox[0] = min(bbox[0], bb[0])
                    bbox[1] = min(bbox[1], bb[1])
                    bbox[2] = max(bbox[2], bb[2])
                    bbox[3] = max(bbox[3], bb[3])
            if bbox[0] < 1e8:
                pad = max(8, S(4))
                bb2 = (bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad)
                self._sub_hit_boxes.append((idx, bb2, (cx, yb)))
                if self._sub_bbox is None:
                    self._sub_bbox = bb2
                    self._sub_center_canvas = (cx, yb)
        # 命中框统一成全部字幕块的并集，便于点击/拖动判断
        if self._sub_hit_boxes:
            bxs = [b[1] for b in self._sub_hit_boxes]
            self._sub_bbox = (min(b[0] for b in bxs), min(b[1] for b in bxs), max(b[2] for b in bxs), max(b[3] for b in bxs))

    def _tl_vis_range(self):
        """当前时间轴可见时间窗 (start, dur)；未缩放时返回整段 [0, duration]。"""
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        if dur <= 0:
            return 0.0, 0.0
        vd = float(getattr(self, "_tl_view_dur", 0.0) or 0.0)
        vs = float(getattr(self, "_tl_view_start", 0.0) or 0.0)
        if vd <= 0.0 or vd >= dur - 1e-6:
            return 0.0, dur
        vd = max(0.5, min(dur, vd))
        vs = max(0.0, min(dur - vd, vs))
        return vs, vd

    def _tl_zoom_step(self, factor: float, anchor_x=None, reset: bool = False):
        """缩放音频时间轴（Aegisub 音频缩放）：factor>1 放大，anchor_x 为鼠标位置（None 以播放头/中点为中心）。"""
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        if dur <= 0:
            return
        vs, vd = self._tl_vis_range()
        if reset:
            self._tl_view_start = 0.0
            self._tl_view_dur = 0.0
            self._tl_zoom = 1.0
            self._draw_timeline()
            return
        ratio = 0.5
        if anchor_x is not None and hasattr(self, "tl_canvas"):
            try:
                w = max(S(160), self.tl_canvas.winfo_width())
                pad = getattr(self, "_tl_pad", 8)
                ratio = max(0.0, min(1.0, (anchor_x - pad) / float(max(1, w - 2 * pad))))
            except Exception:
                ratio = 0.5
            t_anchor = vs + ratio * vd
        else:
            t_anchor = self._preview_time if vs <= self._preview_time <= vs + vd else vs + vd / 2.0
            ratio = max(0.0, min(1.0, (t_anchor - vs) / vd)) if vd > 0 else 0.5
        nvd = max(0.5, min(dur, vd / max(0.01, float(factor))))
        if nvd >= dur - 1e-6:
            self._tl_view_start = 0.0
            self._tl_view_dur = 0.0
            self._tl_zoom = 1.0
            self._draw_timeline()
            return
        nvs = max(0.0, min(dur - nvd, t_anchor - ratio * nvd))
        self._tl_view_start = nvs
        self._tl_view_dur = nvd
        self._tl_zoom = dur / nvd
        self._draw_timeline()

    def _reset_tl_zoom(self):
        self._tl_zoom_step(1.0, reset=True)

    def _on_timeline_wheel(self, event):
        try:
            ctrl = bool(int(getattr(event, "state", 0)) & 0x0004)
        except Exception:
            ctrl = False
        delta = 1 if getattr(event, "delta", 0) > 0 else -1
        vs, vd = self._tl_vis_range()
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        if ctrl or dur <= 0 or vd >= dur - 1e-6:
            self._tl_zoom_step(1.35 ** delta, anchor_x=event.x)
        else:
            step = vd * 0.15
            self._tl_view_start = max(0.0, min(dur - vd, vs - delta * step))
            self._draw_timeline()
        return "break"

    def _tl_follow(self, t: float):
        """缩放状态下播放/跳转时保持播放头在可见窗口内。"""
        vd = float(getattr(self, "_tl_view_dur", 0.0) or 0.0)
        dur = self._preview_duration if self._preview_duration > 0 else 0.0
        if vd <= 0 or vd >= dur or dur <= 0:
            return
        vs = float(getattr(self, "_tl_view_start", 0.0) or 0.0)
        if t < vs or t > vs + vd:
            self._tl_view_start = max(0.0, min(dur - vd, t - vd * 0.5))
            self._draw_timeline()

    def _schedule_timeline_draw(self, delay: int = 60):
        """合并多次 <Configure> 重绘请求，避免拖动分隔条/窗口缩放时每个事件都全量重绘。"""
        try:
            if getattr(self, "_tl_draw_job", None) is not None:
                return
            self._tl_draw_job = self.after(delay, self._flush_timeline_draw)
        except Exception:
            self._tl_draw_job = None

    def _flush_timeline_draw(self):
        self._tl_draw_job = None
        self._draw_timeline()

    def _tl_audio_layers(self, span: int, rng: int, vs: float, vd: float, dur: float):
        """把频谱热力谱 + 波形渲染成两张 RGBA 位图（每张只占 1 个 canvas item）。

        旧实现每列 × 每频段各建一条 line item（1080p 窗口约 3000+ 个，4K 225% 下 6000+），
        每次滚动 / 缩放 / 播放头跟随 / 拖分隔条都要 delete all 再重建，单次 80~250ms 造成明显卡顿。
        """
        key = (int(span), int(rng), round(vs, 4), round(vd, 4), round(dur, 3),
               id(self._spectrum), id(self._wave_peaks), getattr(self, "_audio_rev", 0))
        cache = getattr(self, "_tl_audio_cache", None)
        if cache is not None and cache[0] == key:
            return cache[1], cache[2]
        spec_ph = None
        wave_ph = None
        W = max(8, int(span))
        H = max(8, int(rng))
        spec = getattr(self, "_spectrum", None) or []
        peaks = getattr(self, "_wave_peaks", None) or []
        if dur <= 0 or vd <= 0 or (not spec and not peaks):
            return None, None
        try:
            import numpy as np
            from PIL import Image, ImageTk
        except Exception:
            return None, None
        cols_t = vs + (np.arange(W, dtype=np.float64) + 0.5) / W * vd
        try:
            if spec:
                arr = np.asarray(spec, dtype=np.float32)
                if arr.ndim == 2 and arr.shape[0] > 0 and arr.shape[1] > 0:
                    ncol, nbin = arr.shape
                    ci = np.clip((cols_t / dur * ncol).astype(np.int64), 0, ncol - 1)
                    e = np.clip(arr[ci] * 1.35, 0.0, 1.0).T  # (nbin, W)，低频在下
                    rgba = np.zeros((nbin, W, 4), dtype=np.uint8)
                    for lo, hi, colr in ((0.06, 0.35, (0x1d, 0x4a, 0x8a)),
                                         (0.35, 0.70, (0x2f, 0x7f, 0xd6)),
                                         (0.70, 1.01, (0x9a, 0xd2, 0xff))):
                        m = (e >= lo) & (e < hi)
                        rgba[m] = (colr[0], colr[1], colr[2], 255)
                    rgba = np.ascontiguousarray(rgba[::-1])
                    im = Image.fromarray(rgba, "RGBA").resize((W, H), Image.NEAREST)
                    spec_ph = ImageTk.PhotoImage(im)
            if peaks:
                pk = np.asarray(peaks, dtype=np.float32)
                if pk.ndim == 1 and pk.size > 0:
                    n = pk.size
                    ci = np.clip((cols_t / dur * n).astype(np.int64), 0, n - 1)
                    i0 = np.clip(ci - 1, 0, n - 1)
                    i1 = np.minimum(ci + 1, n - 1)
                    pkv = np.maximum(np.maximum(pk[i0], pk[ci]), pk[i1])
                    amp = max(float(S(4)), rng / 2.0 - S(1))
                    y = np.maximum(1.0, pkv * amp)
                    yy = np.abs(np.arange(H, dtype=np.float32)[:, None] - (H - 1) / 2.0)
                    mask = yy <= y[None, :]
                    r, g, b = _hex_rgb(C_ACCENT)
                    wv = np.zeros((H, W, 4), dtype=np.uint8)
                    wv[mask] = (r, g, b, 255)
                    wave_ph = ImageTk.PhotoImage(Image.fromarray(wv, "RGBA"))
        except Exception:
            spec_ph = wave_ph = None
        self._tl_audio_cache = (key, spec_ph, wave_ph)
        return spec_ph, wave_ph

    def _draw_timeline(self):
        if not hasattr(self, "tl_canvas"):
            return
        if getattr(self, "_tl_draw_job", None) is not None:
            try:
                self.after_cancel(self._tl_draw_job)
            except Exception:
                pass
            self._tl_draw_job = None
        c = self.tl_canvas
        try:
            if not c.winfo_exists():
                return
        except Exception:
            return
        c.delete("all")
        self._tl_cue_items = []
        self._tl_marks_drawn = None
        w = max(S(160), c.winfo_width())
        h = max(S(76), c.winfo_height())
        pad = max(4, S(10))
        self._tl_pad = pad
        span = w - 2 * pad
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        self._preview_duration = dur
        vs, vd = self._tl_vis_range()
        try:
            self.var_tl_zoom.set("适应" if vd >= dur - 1e-6 or dur <= 0 else f"{int(round(dur / vd * 100))}%")
        except Exception:
            pass
        ruler_h = max(8, S(13))
        band_h = max(10, S(18))
        band_y2 = h - max(3, S(6))
        band_y1 = band_y2 - band_h
        wave_top = ruler_h + max(1, S(2))
        wave_bot = band_y1 - max(2, S(2))
        wave_mid = (wave_top + wave_bot) / 2.0

        # 刻度与网格（按可见窗口自适应步长）
        if dur > 0 and vd > 0:
            steps = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1200, 1800, 3600]
            target = vd / 5.5
            step = next((s for s in steps if s >= target), steps[-1])
            t0 = math.floor(vs / step) * step
            k_t = 0
            while t0 <= vs + vd + 1e-6 and k_t < 200:
                k_t += 1
                if t0 >= vs - 1e-9:
                    x = pad + (t0 - vs) / vd * span
                    c.create_line(x, ruler_h, x, band_y1 - 1, fill=C_BORDER, dash=(max(1, S(2)), max(2, S(4))))
                    anchor = "nw" if x < pad + S(26) else ("ne" if x > w - pad - S(26) else "n")
                    c.create_text(x, max(0, S(1)), anchor=anchor, text=self._fmt_ui_time(t0),
                                  fill=C_MUTED, font=(MONO_FONT, 7))
                t0 += step

        drawn_audio = False
        # 频谱 + 波形：一次性渲染成 RGBA 图片（各 1 个 canvas item），不再生成数千条 line（修复滚动/缩放/重绘卡顿）
        spec = getattr(self, "_spectrum", None) or []
        peaks = self._wave_peaks
        rng_px = int(round(wave_bot - wave_top))
        if (spec or peaks) and dur > 0 and vd > 0 and rng_px >= 4:
            spec_ph, wave_ph = self._tl_audio_layers(span, rng_px, vs, vd, dur)
            if spec_ph is not None:
                self._tl_spec_photo = spec_ph
                c.create_image(pad, wave_top, anchor="nw", image=spec_ph, tags=("tl_audio",))
                drawn_audio = True
            if wave_ph is not None:
                self._tl_wave_photo = wave_ph
                c.create_image(pad, wave_top, anchor="nw", image=wave_ph, tags=("tl_audio",))
                drawn_audio = True
        if not drawn_audio:
            c.create_line(pad, wave_mid, w - pad, wave_mid, fill=C_BORDER, width=max(1, S(1)))
            if self.preview_video:
                tip = "正在提取音频频谱…" if not self._audio_wav else "暂无频谱（音频可能为空）"
                c.create_text(w / 2.0, wave_mid, text=tip, fill=C_MUTED, font=(UI_FONT, 7))

        # 字幕轨道：所有字幕条合成 1 张位图（Tk canvas 每个矩形 item 渲染约 0.1ms，400 条就 40ms+），
        # 「当前播放句 / 选中句」用 2 个独立高亮矩形按需移动。
        inset = max(1, S(2))
        self._tl_band_geo = (pad, span, band_y1 + inset, band_y2 - inset, vs, vd, dur)
        spans = self._cue_spans() if (dur > 0 and vd > 0) else []
        cue_ph = None
        try:
            if spans and span > 4 and (band_y2 - band_y1 - 2 * inset) >= 2:
                import numpy as np
                from PIL import Image, ImageTk
                W = max(4, int(span))
                H = max(2, int(band_y2 - band_y1 - 2 * inset))
                arr = np.zeros((H, W, 4), dtype=np.uint8)
                minw = max(2, int(round(max(2.0, S(2)))))
                arr[:, :, 0] = 0x4b; arr[:, :, 1] = 0x55; arr[:, :, 2] = 0x63
                mask = np.zeros(W, dtype=bool)
                for idx in range(min(len(spans), len(self.preview_cues))):
                    a, b = spans[idx]
                    if b < vs or a > vs + vd:
                        continue
                    x1 = int(round((max(vs, a) - vs) / vd * W))
                    x2 = int(round((min(vs + vd, b) - vs) / vd * W))
                    x1 = max(0, min(W - 1, x1))
                    x2 = max(x1 + minw, min(W, x2 if x2 > x1 else x1 + minw))
                    mask[x1:x2] = True
                arr[:, :, 3] = np.where(mask, 255, 0).astype(np.uint8)[None, :]
                cue_ph = ImageTk.PhotoImage(Image.fromarray(arr, "RGBA"))
                self._tl_cue_photo = cue_ph
                c.create_image(pad, band_y1 + inset, anchor="nw", image=cue_ph, tags=("tl_cues",))
        except Exception:
            cue_ph = None
        if cue_ph is None and spans:
            for idx in range(min(len(spans), len(self.preview_cues))):
                rect = self._tl_cue_rect(idx, spans=spans)
                if rect is None:
                    continue
                item = c.create_rectangle(rect[0], band_y1 + inset, rect[1], band_y2 - inset,
                                          fill="#4b5563", outline="")
                self._tl_cue_items.append((idx, item))
        self._tl_sel_item = c.create_rectangle(0, 0, 0, 0, fill="#94a3b8", outline="", state="hidden")
        self._tl_active_item = c.create_rectangle(0, 0, 0, 0, fill=C_ACCENT, outline="", state="hidden")
        hide_x = -max(4, S(10))
        self._tl_playhead = c.create_line(hide_x, max(1, S(2)), hide_x, h - max(1, S(2)), fill=C_BAD,
                                          width=max(2, S(2)), tags=("playhead",))
        self._update_playhead()

    def _tl_cue_rect(self, idx: int, spans=None):
        """第 idx 条字幕在当前时间轴窗口内的矩形 x 范围 (x1, x2)；不可见返回 None。"""
        geo = getattr(self, "_tl_band_geo", None)
        if not geo:
            return None
        pad, span, _by1, _by2, vs, vd, dur = geo
        if dur <= 0 or vd <= 0 or span <= 0:
            return None
        if spans is None:
            spans = self._cue_spans()
        if idx < 0 or idx >= len(spans) or idx >= len(self.preview_cues):
            return None
        a, b = spans[idx]
        if b < vs or a > vs + vd:
            return None
        a = max(vs, a)
        b = min(vs + vd, b)
        if b <= a:
            return None
        x1 = pad + (a - vs) / vd * span
        x2 = pad + (b - vs) / vd * span
        if x2 - x1 < max(2.0, S(2)):
            x2 = x1 + max(2.0, S(2))
        return x1, x2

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
                spans = self._cue_spans()
                for idx in range(min(len(spans), len(self.preview_cues))):
                    a, b = spans[idx]
                    if a <= t <= b:
                        active_idx = idx
                        break
            # 只有「当前句 / 选中句」变化时才去动高亮矩形；播放头坐标每 tick 平滑更新
            marks = (active_idx, self._preview_selected)
            if marks != getattr(self, "_tl_marks_drawn", None):
                self._tl_marks_drawn = marks
                geo = getattr(self, "_tl_band_geo", None)
                by1 = geo[2] if geo else 0
                by2 = geo[3] if geo else 0
                for attr, idx in (("_tl_sel_item", self._preview_selected), ("_tl_active_item", active_idx)):
                    item = getattr(self, attr, None)
                    if item is None:
                        continue
                    rect = self._tl_cue_rect(idx) if idx is not None else None
                    try:
                        if rect is None:
                            c.itemconfigure(item, state="hidden")
                        else:
                            c.coords(item, rect[0], by1, rect[1], by2)
                            c.itemconfigure(item, state="normal")
                            c.tag_raise(item)
                    except Exception:
                        pass
                # 旧版逐条矩形路径（无 numpy/PIL 时）仍需逐条改色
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
            vs, vd = self._tl_vis_range()
            if self._tl_playhead is None or dur <= 0 or vd <= 0 or t < vs - 1e-6 or t > vs + vd + 1e-6:
                if self._tl_playhead is not None:
                    c.coords(self._tl_playhead, hide_x, max(1, S(2)), hide_x, h - max(1, S(2)))
                return
            pad = self._tl_pad
            x = pad + (t - vs) / vd * (w - 2 * pad)
            c.coords(self._tl_playhead, x, max(1, S(2)), x, h - max(1, S(2)))
            c.tag_raise("playhead")
        except Exception:
            pass

    def _tl_time_from_x(self, x: int) -> float:
        c = self.tl_canvas
        w = max(160, c.winfo_width())
        pad = self._tl_pad
        vs, vd = self._tl_vis_range()
        if vd <= 0:
            return 0.0
        ratio = max(0.0, min(1.0, (x - pad) / float(max(1, w - 2 * pad))))
        return vs + ratio * vd

    def _on_timeline_click(self, event):
        if not self.preview_video and not self.preview_cues:
            return
        try:
            self._pause()
        except Exception:
            pass
        # 清掉还没执行的拖动 seek，避免旧目标把这次点击的跳转盖回去
        if getattr(self, "_drag_seek_job", None) is not None:
            try:
                self.after_cancel(self._drag_seek_job)
            except Exception:
                pass
            self._drag_seek_job = None
        self._drag_target_t = None
        t = self._tl_time_from_x(event.x)
        self._seek_to(t)

    def _on_timeline_dblclick(self, event):
        """双击时间轴：照样跳到双击的位置，再顺手把缩放复位。
        （以前双击只复位缩放、不跳转；快速连点时 Tk 会把第 2、3 下都算成双击，看起来就像「点了没反应」）"""
        try:
            self._on_timeline_click(event)
        finally:
            try:
                self._reset_tl_zoom()
            except Exception:
                pass

    def _on_timeline_drag(self, event):
        if not self.preview_video and not self.preview_cues:
            return
        if self._preview_playing:
            try:
                self._pause()
            except Exception:
                pass
        t = self._tl_time_from_x(event.x)
        # 拖动时：时间标签 / 字幕叠加 / 播放头立即跟随，但画面解码 seek（单次 80~130ms）按 ~70ms 节流，
        # 否则鼠标一动就连续 seek，界面像冻住一样。
        self._seek_to(t, frame=False)
        self._drag_target_t = t
        if getattr(self, "_drag_seek_job", None) is None:
            try:
                self._drag_seek_job = self.after(70, self._flush_drag_seek)
            except Exception:
                self._drag_seek_job = None

    def _flush_drag_seek(self):
        self._drag_seek_job = None
        t = getattr(self, "_drag_target_t", None)
        if t is None:
            return
        self._drag_target_t = None
        if self._preview_playing:
            return
        try:
            self._show_frame(t, force=True)
        except Exception:
            pass

    def _progress_time_at(self, x) -> float:
        """进度条 x 像素位置 → 视频时间（秒）。"""
        try:
            w = max(1, self.play_pb.winfo_width())
            frac = max(0.0, min(1.0, float(x) / float(w)))
        except Exception:
            frac = 0.0
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        return frac * max(0.0, float(dur or 0))

    def _on_progress_click(self, event):
        try:
            if not self.preview_video and not self.preview_cues:
                return "break"
            self._prog_drag = True
            self._prog_resume = bool(self._preview_playing)
            if self._preview_playing:
                self._pause()
            t = self._progress_time_at(event.x)
            self._seek_to(t, frame=False)
            self._drag_target_t = t
            if getattr(self, "_drag_seek_job", None) is None:
                try:
                    self._drag_seek_job = self.after(60, self._flush_drag_seek)
                except Exception:
                    self._drag_seek_job = None
        except Exception:
            pass
        return "break"

    def _on_progress_drag(self, event):
        try:
            if not getattr(self, "_prog_drag", False):
                return "break"
            t = self._progress_time_at(event.x)
            self._seek_to(t, frame=False)
            self._drag_target_t = t
            if getattr(self, "_drag_seek_job", None) is None:
                try:
                    self._drag_seek_job = self.after(60, self._flush_drag_seek)
                except Exception:
                    self._drag_seek_job = None
        except Exception:
            pass
        return "break"

    def _on_progress_release(self, event):
        try:
            self._prog_drag = False
            if getattr(self, "_drag_seek_job", None) is not None:
                try:
                    self.after_cancel(self._drag_seek_job)
                except Exception:
                    pass
                self._drag_seek_job = None
            self._flush_drag_seek()
            if getattr(self, "_prog_resume", False):
                self._prog_resume = False
                if self.preview_video and not self._preview_playing:
                    self._toggle_play()
        except Exception:
            pass
        return "break"

    def _seek_to(self, t: float, select_at: bool = False, frame: bool = True):
        dur = self._preview_duration if self._preview_duration > 0 else self._fallback_duration()
        if dur > 0:
            t = max(0.0, min(dur, float(t)))
        else:
            t = max(0.0, float(t))
        self._preview_time = t
        self._update_time_label()
        self._update_overlay()
        try:
            self._tl_follow(t)
        except Exception:
            pass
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
        if frame:
            self._show_frame(t, force=True)
        try:
            self._follow_cue_time(t)
        except Exception:
            pass

    def _cue_index_at(self, t: float):
        """当前时刻对应的字幕行：半开区间 [start, end)，边界处优先新开始的一句。"""
        spans = self._cue_spans()
        hits = []
        for i, (a, b) in enumerate(spans):
            if a <= t < b:
                hits.append(i)
        if hits:
            return max(hits, key=lambda i: spans[i][0])
        best = None
        for i, (a, b) in enumerate(spans):
            if abs(t - b) < 1e-4 or abs(t - a) < 1e-4:
                if best is None or a >= spans[best][0]:
                    best = i
        return best

    def _follow_cue_time(self, t: float):
        """播放/拖动/点击时间轴时，让字幕表选中行与橘色当前行同步跟随。"""
        idx = self._cue_index_at(t)
        if idx is None:
            return
        if f"cue{idx}" not in getattr(self, "_tree_map", {}):
            return
        if self._preview_selected != idx or getattr(self, "_tree_active_idx", None) != idx:
            self._select_idx(idx, seek=False)
        else:
            try:
                self._apply_tree_active(idx)
            except Exception:
                pass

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
        try:
            self._follow_cue_time(self._preview_time)
        except Exception:
            pass
        try:
            self._tl_follow(self._preview_time)
        except Exception:
            pass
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

    def _cue_row_values(self, i: int, c) -> tuple:
        st, en, tx = c[0], c[1], c[2]
        return (i + 1, st, en, cue_cps(c), cue_style_label(tx, cue_flags(c)), str(tx).replace("\n", " / "))

    def _cue_row_tags(self, cue_or_text, flags=None) -> tuple:
        text = cue_or_text
        if isinstance(cue_or_text, (list, tuple)) and len(cue_or_text) >= 3:
            text = cue_or_text[2]
            flags = cue_flags(cue_or_text)
        lang = cue_lang_from_flags(flags) if flags else sub_lang_of_text(text)
        if lang not in getattr(self, "_row_colors", {}):
            lang = "zh"
        return (f"row_{lang}",)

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
                self.tree.insert("", "end", iid=iid, values=self._cue_row_values(i, c), tags=self._cue_row_tags(c))
                self._tree_map[iid] = i
                shown += 1
                if shown >= 5000:
                    break
            if self._preview_selected is not None:
                iid = f"cue{self._preview_selected}"
                if iid in self._tree_map:
                    self.tree.selection_set(iid)
                    self.tree.focus(iid)
            self.var_cue_count.set((i18("共 %d 条") % len(self.preview_cues)) + ((i18(" / 显示 %d 条") % shown) if q else ""))
            self._tree_active_idx = None
        finally:
            self._quiet_select = False
        try:
            self._apply_tree_active(getattr(self, "_overlay_cue_idx", None))
        except Exception:
            pass

    def _apply_tree_active(self, idx):
        """Aegisub 式：正在播放/定位的那一行用红字（白底），不抢占网格选中色。"""
        if not hasattr(self, "tree"):
            return
        prev = getattr(self, "_tree_active_idx", None)
        if prev == idx:
            return
        self._tree_active_idx = idx
        for i in (prev, idx):
            if i is None or i < 0 or i >= len(self.preview_cues):
                continue
            iid = f"cue{i}"
            if iid not in self._tree_map:
                continue
            try:
                tags = ("active",) if i == idx else self._cue_row_tags(self.preview_cues[i])
                self.tree.item(iid, tags=tags)
            except Exception:
                pass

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
        self.preview_cues = [list(c) + [None] * max(0, 4 - len(c)) for c in raw]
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
        self.var_preview.set(i18("文件：%s    共 %d 条（选中句子可校对，底部导出新文件）") % (sub, len(self.preview_cues)))

    def _load_cue_into_editor(self, idx: int):
        if idx < 0 or idx >= len(self.preview_cues) or not hasattr(self, "var_edit_start"):
            return
        st, en, tx = self.preview_cues[idx][:3]
        self.var_edit_start.set(st)
        self.var_edit_end.set(en)
        self.var_edit_idx.set(f"第 {idx + 1} / {len(self.preview_cues)} 条")
        self.txt_edit_text.delete("1.0", "end")
        self.txt_edit_text.insert("1.0", str(tx))

    def _selected_cue_indices(self) -> list:
        """字幕表当前选中的行号（升序）：支持 Ctrl 点选多行 / Shift 连选。"""
        out = []
        try:
            sel = self.tree.selection()
        except Exception:
            sel = ()
        for iid in sel:
            i = self._tree_map.get(iid)
            if i is not None and i not in out:
                out.append(i)
        out.sort()
        if not out and self._preview_selected is not None:
            out = [self._preview_selected]
        return out

    def _on_tree_select(self, _event=None):
        if self._quiet_select:
            return
        sel = self.tree.selection()
        if not sel:
            return
        focus = self.tree.focus()
        primary = focus if focus in sel else sel[0]
        idx = self._tree_map.get(primary)
        if idx is None:
            return
        if self._preview_selected != idx:
            self._commit_pending_edit()
        self._preview_selected = idx
        self._load_cue_into_editor(idx)
        try:
            self._apply_tree_active(idx)
        except Exception:
            pass
        if len(sel) > 1:
            # Ctrl/Shift 多选：只换编辑内容，不抢播点
            try:
                self.var_edit_idx.set(f"已选 {len(sel)} 行"); self.var_status.set("已选 %d 行：Ctrl+I 调轴 / Delete 删除" % len(sel))
            except Exception:
                pass
            return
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
        try:
            self._apply_tree_active(idx)
        except Exception:
            pass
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
            if row not in self.tree.selection():
                self.tree.selection_set(row)
            self.tree.focus(row)
        finally:
            self._quiet_select = False
        if len(self.tree.selection()) > 1:
            try:
                self._tree_menu.tk_popup(event.x_root, event.y_root)
            finally:
                try:
                    self._tree_menu.grab_release()
                except Exception:
                    pass
            return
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
        # 勾选「自动保存到视频目录」时：每次编辑（应用/增删/撤回/重做）后防抖自动写回
        _auto_on = False
        try:
            if hasattr(self, "var_edit_autosave"):
                _auto_on = bool(self.var_edit_autosave.get())
            elif hasattr(self, "var_export_auto"):
                _auto_on = bool(self.var_export_auto.get())
        except Exception:
            _auto_on = False
        if self._dirty and _auto_on:
            try:
                pid = getattr(self, "_autosave_after_id", None)
                if pid:
                    self.after_cancel(pid)
                self._autosave_after_id = self.after(250, self._autosave_if_enabled)
            except Exception:
                pass

    def _autosave_if_enabled(self):
        """「修改后自动保存字幕」开启时，把当前校对结果同步写回字幕文件。"""
        self._autosave_after_id = None
        if getattr(self, "_autosave_busy", False):
            return False
        if not getattr(self, "_dirty", False):
            return False
        if not getattr(self, "preview_cues", None):
            return False
        _enabled = False
        try:
            if hasattr(self, "var_edit_autosave"):
                _enabled = bool(self.var_edit_autosave.get())
            elif hasattr(self, "var_export_auto"):
                _enabled = bool(self.var_export_auto.get())
        except Exception:
            _enabled = False
        if not _enabled:
            return False
        self._autosave_busy = True
        target = None
        try:
            src = getattr(self, "_preview_loaded_path", None) or getattr(self, "last_subtitle", None)
            src = Path(src) if src and Path(src).is_file() else None
            if src is not None:
                # 正在编辑的字幕文件优先直接覆盖，保证修改立刻落盘
                target = src
                ext = target.suffix.lower()
                if ext == ".srt":
                    data = cues_to_srt(self.preview_cues)
                elif ext == ".ass":
                    orig = target.read_text(encoding="utf-8-sig", errors="replace")
                    data = self._ass_overwrite_text(orig, self.preview_cues)
                else:
                    self.var_status.set(f"自动保存跳过：不支持 .{ext.lstrip('.')} 文件")
                    return False
                target.write_text(data, encoding="utf-8-sig")
            else:
                out_dir = self._video_output_dir()
                if out_dir is None:
                    self.var_status.set("自动保存失败：未找到可保存目录（请先保存/选择视频或字幕文件）")
                    return False
                style = "bi"
                try:
                    if hasattr(self, "var_export_style") and self.var_export_style.get():
                        style = _pair_code(self.var_export_style.get(), EXPORT_STYLES, "bi")
                    else:
                        style = GUI_PREFS.get("export_style", "bi")
                except Exception:
                    style = "bi"
                kinds = export_kinds(style)
                kind = kinds[0] if kinds else "bi"
                ext = (getattr(getattr(self, "last_subtitle", None), "suffix", "") or ".srt").lower()
                if ext not in (".srt", ".ass"):
                    ext = ".srt"
                target = Path(out_dir) / f"{self._export_stem()}.{EXPORT_SUFFIX.get(kind, 'zh-Hans')}{ext}"
                if ext == ".ass":
                    cues_out = build_export_cues(self.preview_cues, kind)
                    hint = {"s": "zh", "t": "zh", "ja": "zh", "ko": "zh", "other": "zh",
                            "bi": "bi", "bi_ko": "bi", "bi_other": "bi"}.get(kind, "bi")
                    data = cues_to_ass(cues_out, hint=hint)
                else:
                    cues_out = build_export_cues(self.preview_cues, kind)
                    data = cues_to_srt(cues_out)
                target.write_text(data, encoding="utf-8-sig")
                self._preview_loaded_path = target
            self._dirty = False
            self._update_dirty_marker()
            self.var_status.set(f"已自动保存：{target.name}  {time.strftime('%H:%M:%S')}")
            return True
        except Exception as e:
            try:
                self.var_status.set(f"自动保存失败：{e}")
            except Exception:
                pass
            return False
        finally:
            self._autosave_busy = False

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
        new_cue = cue_update_text(old_cue, text)
        new_cue[0] = sec_to_srt(a)
        new_cue[1] = sec_to_srt(b)
        new_cue[3] = old_pos
        if (str(old_cue[0]) == str(new_cue[0]) and str(old_cue[1]) == str(new_cue[1])
                and str(old_cue[2]) == str(new_cue[2])):
            if not auto:
                self.var_status.set("内容没有变化")
            return False
        self._push_undo()
        self.preview_cues[idx] = new_cue
        iid = f"cue{idx}"
        if hasattr(self, "tree") and iid in getattr(self, "_tree_map", {}):
            self.tree.item(iid, values=self._cue_row_values(idx, new_cue), tags=self._cue_row_tags(new_cue))
        else:
            self._render_preview()
        if not auto:
            self._load_cue_into_editor(idx)
        self._dirty = True
        self._draw_timeline()
        self._update_overlay()
        self._update_dirty_marker()
        self.var_status.set(f"已{'自动' if auto else ''}应用第 {idx + 1} 条修改（导出后写入新文件）")
        try:
            if hasattr(self, "var_edit_autosave") and self.var_edit_autosave.get():
                self._autosave_if_enabled()
        except Exception:
            pass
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
        self.preview_cues.insert(pos, [sec_to_srt(new_start), sec_to_srt(new_start + 2.0), "新字幕", None, None, [TRACK_TRANS]])
        self._preview_selected = pos
        self._render_preview()
        self._select_idx(pos, seek=True)
        self.txt_edit_text.focus_set()
        self.var_status.set("已新增一条字幕，修改后按回车或切换字幕行自动保存")

    def _delete_cue(self):
        # 按字幕表当前选中的全部行批量删除：Ctrl 点选 / Shift 连选后按 Delete
        # 或右键删除，都一次删掉所选字幕，而不是只删最后点中的那一条。
        idxs = [i for i in self._selected_cue_indices() if 0 <= i < len(self.preview_cues)]
        if not idxs:
            return
        try:
            self._commit_pending_edit()
        except Exception:
            pass
        n = len(idxs)
        if n == 1:
            msg = f"确定删除第 {idxs[0] + 1} 条字幕吗？（仅影响当前校对稿，导出前不改原文件）"
        else:
            msg = (f"确定删除选中的 {n} 条字幕吗？（第 {idxs[0] + 1}–{idxs[-1] + 1} 条等，"
                   f"仅影响当前校对稿，导出前不改原文件）")
        if not messagebox.askyesno("KoeSub", msg):
            return
        self._push_undo()
        anchor = idxs[0]
        for i in reversed(idxs):
            self.preview_cues.pop(i)
        self._preview_selected = None
        self._render_preview()
        if self.preview_cues:
            # 删完把选中落到原位置的下一条（没有则最后一条），方便继续校对
            self._select_idx(min(anchor, len(self.preview_cues) - 1), seek=False)
        else:
            self._clear_editor()
        self._draw_timeline()
        self._update_overlay()
        self.var_status.set((f"已删除 {n} 条字幕（导出后写入新文件）" if n > 1
                             else "已删除一条字幕（导出后写入新文件）"))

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
        if len(vals) >= 1:
            try:
                self.clipboard_clear()
                self.clipboard_append(vals[-1])
                self.var_status.set("已复制字幕文本")
            except Exception:
                pass

    def _open_style_editor(self, focus: str | None = None):
        """Aegisub 风格「样式编辑器」：Default（中文主字幕）与 JA（原文/其他语言通用副字幕，日/韩/未来语种共用一套样式），
        字体/字号/粗斜下划线删除线/主色/次色/边框色/阴影色/边框/阴影/水平垂直缩放/旋转/间距/
        对齐方式/左右垂直边距/不透明背景/编码 全部可调，实时预览并保存到 config.json。"""
        try:
            if getattr(self, "_style_win", None) is not None and self._style_win.winfo_exists():
                self._style_win.lift()
                self._style_win.focus_force()
                return
        except Exception:
            pass
        try:
            from PIL import ImageTk
        except Exception:
            ImageTk = None
        win = tk.Toplevel(self)
        self._style_win = win
        win.title("样式编辑器")
        win.configure(bg=C_BG)
        try:
            win.transient(self)
        except Exception:
            pass
        ww = min(S(920), int(self.winfo_screenwidth() * 0.88))
        wh = min(S(620), int(self.winfo_screenheight() * 0.84))
        self._center_toplevel(win, ww, wh, min_w=640, min_h=420)
        state = {"key": focus if focus in ("zh", "ja") else "zh",
                 "work": json.loads(json.dumps(SUB_STYLES, ensure_ascii=False)), "photo": None}
        state["work"].setdefault("gap", 10)
        vvars: dict = {}

        def _var(name):
            if name not in vvars:
                vvars[name] = tk.StringVar(value="")
            return vvars[name]

        def _bv(name):
            k = "_" + name
            if k not in vvars:
                vvars[k] = tk.BooleanVar(value=False)
            return vvars[k]

        body = tk.Frame(win, bg=C_BG)
        body.pack(fill="both", expand=True, padx=12, pady=(10, 8))

        head = tk.Frame(body, bg=C_BG)
        head.pack(fill="x", pady=(0, 8))
        track_btns = {}
        for _k, _label in (("zh", "Default · 中文主字幕"), ("ja", "原文（日 / 韩 / 其他语言）")):
            b = tk.Button(head, text=_label, command=lambda k=_k: _switch(k), bg=C_SOFT, fg=C_TEXT,
                          relief="flat", bd=0, padx=14, pady=5, font=F(9, True), cursor="hand2")
            b.pack(side="left", padx=(0, 6))
            track_btns[_k] = b
        tk.Label(head, text="双语行距", bg=C_BG, fg=C_MUTED, font=F(9)).pack(side="right", padx=(0, 4))
        tk.Spinbox(head, from_=0, to=80, increment=1, width=5, textvariable=_var("gap"), font=F(9)).pack(side="right", padx=(0, 10))

        content = tk.Frame(body, bg=C_BG)
        content.pack(fill="both", expand=True)
        left = tk.Frame(content, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        left.pack(side="left", fill="y", padx=(0, 10))
        lf = tk.Frame(left, bg=C_CARD)
        lf.pack(fill="both", expand=True, padx=12, pady=10)
        right = tk.Frame(content, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        right.pack(side="left", fill="both", expand=True)
        rf = tk.Frame(right, bg=C_CARD)
        rf.pack(fill="both", expand=True, padx=10, pady=10)

        def lab(text, r, c, parent=None):
            tk.Label(parent or lf, text=text, bg=C_CARD, fg=C_MUTED, font=F(9), anchor="w").grid(
                row=r, column=c, sticky="w", padx=(0, 4), pady=3)

        def entry(field, r, c, width=7, values=None):
            if values is not None:
                w = ttk.Combobox(lf, textvariable=_var(field), values=values, width=width, font=F(9))
                w.bind("<<ComboboxSelected>>", lambda e: _preview())
            else:
                w = tk.Entry(lf, textvariable=_var(field), width=width, font=F(9), relief="solid", bd=1, highlightthickness=0)
                w.bind("<KeyRelease>", lambda e: _preview())
            w.grid(row=r, column=c, sticky="w", pady=3, padx=(0, 8))
            return w

        # 字体
        lab("字体", 0, 0)
        try:
            fams = sorted(set(tkfont.families()))
        except Exception:
            fams = ["Microsoft YaHei", "Arial", "SimHei", "Yu Gothic"]
        cb_font = ttk.Combobox(lf, textvariable=_var("font"), values=fams, width=24, font=F(9))
        cb_font.grid(row=0, column=1, columnspan=3, sticky="we", pady=3)
        cb_font.bind("<<ComboboxSelected>>", lambda e: _preview())
        lf.grid_columnconfigure(3, weight=1)

        cf = tk.Frame(lf, bg=C_CARD)
        cf.grid(row=1, column=0, columnspan=4, sticky="w", pady=3)
        for _f, _t in (("bold", "粗体(B)"), ("italic", "斜体(I)"), ("underline", "下划线(U)"), ("strikeout", "删除线(S)")):
            NiceCheck(cf, text=_t, variable=_bv(_f), bg=C_CARD, fg=C_TEXT, font=F(9), command=lambda: _preview()).pack(side="left", padx=(0, 8))

        # 字号 / 缩放
        lab("字号", 2, 0)
        tk.Spinbox(lf, from_=8, to=400, increment=1, width=6, textvariable=_var("size"), font=F(9),
                   command=lambda: _preview()).grid(row=2, column=1, sticky="w", padx=(0, 8), pady=3)
        lab("水平缩放 %", 2, 2)
        entry("scale_x", 2, 3, width=6)
        lab("垂直缩放 %", 3, 0)
        entry("scale_y", 3, 1, width=6)
        lab("旋转 °", 3, 2)
        entry("angle", 3, 3, width=6)
        lab("间距", 4, 0)
        entry("spacing", 4, 1, width=6)
        lab("编码", 4, 2)
        entry("encoding", 4, 3, width=8, values=["1", "0", "134", "128", "204", "255"])
        lf.grid_columnconfigure(1, weight=0)
        lf.grid_columnconfigure(3, weight=1)

        # 颜色
        state["swatches"] = {}

        def _color_btn(field, r, c):
            btn = tk.Button(lf, text="#FFFFFF", width=8, relief="flat", bd=0, cursor="hand2", font=(MONO_FONT, 8),
                            command=lambda f=field: _pick_color(f))
            btn.grid(row=r, column=c, sticky="w", pady=3, padx=(0, 8))
            state["swatches"][field] = btn

        lab("主颜色", 5, 0)
        _color_btn("color", 5, 1)
        lab("次颜色", 5, 2)
        _color_btn("color2", 5, 3)
        lab("边框颜色", 6, 0)
        _color_btn("outline", 6, 1)
        lab("阴影颜色", 6, 2)
        _color_btn("shadow", 6, 3)

        lab("边框", 7, 0)
        entry("outline_w", 7, 1, width=6)
        lab("阴影", 7, 2)
        entry("shadow_w", 7, 3, width=6)

        lab("左边距", 8, 0)
        entry("margin_l", 8, 1, width=6)
        lab("右边距", 8, 2)
        entry("margin_r", 8, 3, width=6)
        lab("垂直边距", 9, 0)
        entry("margin_v", 9, 1, width=6)
        NiceCheck(lf, text="不透明背景", variable=_bv("opaque"), bg=C_CARD, fg=C_TEXT, font=F(9), command=lambda: _preview()).grid(
            row=9, column=2, columnspan=2, sticky="w", pady=3)

        # 对齐方式（小键盘 7 8 9 / 4 5 6 / 1 2 3）
        lab("对齐方式", 10, 0)
        align_box = tk.Frame(lf, bg=C_CARD)
        align_box.grid(row=10, column=1, columnspan=3, sticky="w", pady=3)
        state["align_btns"] = {}
        for _i, _n in enumerate((7, 8, 9, 4, 5, 6, 1, 2, 3)):
            b = tk.Button(align_box, text=str(_n), width=3, relief="flat", bd=0, font=F(9), cursor="hand2",
                          command=lambda n=_n: _set_align(n))
            b.grid(row=_i // 3, column=_i % 3, padx=2, pady=1)
            state["align_btns"][_n] = b

        # 预览
        tk.Label(rf, text="预览", bg=C_CARD, fg=C_TEXT, font=F(10, True), anchor="w").pack(fill="x")
        pw = max(260, int(380 * min(max(UI_SCALE, 1.0), 1.45)))
        ph = int(round(pw * 190.0 / 520.0))
        lbl_preview = tk.Label(rf, bg=C_CARD, bd=0, text="预览加载中…", fg=C_MUTED, font=F(9))
        lbl_preview.pack(fill="x", pady=(6, 8))
        tk.Label(rf, text="预览按当前参数实时绘制（字体 / 字号 / 描边 / 阴影 / 间距 / 缩放 / 旋转 / 颜色）；\n导出 ASS 时写入对应 Style 行，SRT 不受影响。",
                 bg=C_CARD, fg=C_MUTED, font=F(8), justify="left").pack(fill="x", pady=(4, 0))

        def _refresh_swatches():
            for fld, btn in state["swatches"].items():
                val = _var(fld).get() or "#000000"
                r, g, b = _pil_hex(val)[:3]
                fg = "#111111" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#FFFFFF"
                try:
                    btn.configure(text=val, bg=val, fg=fg, activebackground=val, activeforeground=fg)
                except Exception:
                    pass

        def _refresh_align():
            try:
                cur = int(_var("align").get())
            except Exception:
                cur = 2
            for n, btn in state["align_btns"].items():
                btn.configure(bg=C_ACCENT if n == cur else C_SOFT, fg=C_ON_ACCENT if n == cur else C_TEXT)

        def _set_align(n):
            _var("align").set(str(n))
            _refresh_align()
            _preview()

        def _pick_color(field):
            try:
                from tkinter import colorchooser
                cur = _var(field).get() or "#FFFFFF"
                res = colorchooser.askcolor(color=cur, parent=win, title="选择颜色")
            except Exception:
                res = None
            if res and res[1]:
                _var(field).set(str(res[1]).upper())
                _refresh_swatches()
                _preview()

        def _collect(key):
            d = state["work"].setdefault(key, dict(SUB_STYLE_DEFAULTS[key]))
            txt = _var("font").get().strip()
            if txt:
                d["font"] = txt
            for fld, lo, hi in (("size", 8, 400), ("outline_w", 0, 40), ("shadow_w", 0, 40),
                                ("scale_x", 20, 400), ("scale_y", 20, 400), ("angle", -360, 360),
                                ("spacing", -20, 60)):
                try:
                    d[fld] = max(lo, min(hi, float(_var(fld).get())))
                except Exception:
                    pass
            for fld in ("margin_l", "margin_r", "margin_v"):
                try:
                    d[fld] = max(0, min(800, int(round(float(_var(fld).get())))))
                except Exception:
                    pass
            for fld in ("bold", "italic", "underline", "strikeout", "opaque"):
                try:
                    d[fld] = 1 if _bv(fld).get() else 0
                except Exception:
                    pass
            for fld in ("color", "color2", "outline", "shadow"):
                val = _var(fld).get().strip().upper()
                if re.match(r"^#[0-9A-F]{6}$", val):
                    d[fld] = val
            try:
                al = int(_var("align").get())
                if 1 <= al <= 9:
                    d["align"] = al
            except Exception:
                pass
            try:
                d["encoding"] = int(float(_var("encoding").get()))
            except Exception:
                pass
            return d

        def _collect_gap():
            try:
                state["work"]["gap"] = max(0.0, min(80.0, float(_var("gap").get())))
            except Exception:
                pass

        def _preview(*_):
            try:
                _collect(state["key"])
                _collect_gap()
            except Exception:
                pass
            if ImageTk is None:
                return
            try:
                img = render_style_preview(state["work"], pw, ph)
                state["photo"] = ImageTk.PhotoImage(img)
                lbl_preview.configure(image=state["photo"], text="", width=pw, height=ph)
            except Exception as e:
                try:
                    lbl_preview.configure(image="", text=f"预览不可用：{e}")
                except Exception:
                    pass

        def _load(key):
            state["key"] = key
            d = state["work"][key]
            for fld in ("font", "size", "color", "color2", "outline", "shadow", "outline_w", "shadow_w",
                        "scale_x", "scale_y", "angle", "spacing", "margin_l", "margin_r", "margin_v",
                        "encoding", "align"):
                val = d.get(fld, SUB_STYLE_DEFAULTS[key].get(fld, ""))
                if isinstance(val, float) and float(val).is_integer():
                    val = int(val)
                _var(fld).set(str(val))
            for fld in ("bold", "italic", "underline", "strikeout", "opaque"):
                _bv(fld).set(bool(d.get(fld, 0)))
            _var("gap").set(str(state["work"].get("gap", 10)))
            for kk, btn in track_btns.items():
                btn.configure(bg=C_ACCENT if kk == key else C_SOFT, fg=C_ON_ACCENT if kk == key else C_TEXT)
            _refresh_swatches()
            _refresh_align()
            _preview()

        def _switch(newkey):
            if newkey == state["key"]:
                return
            _collect(state["key"])
            _collect_gap()
            _load(newkey)

        def _reset_defaults():
            key = state["key"]
            state["work"][key] = dict(SUB_STYLE_DEFAULTS[key])
            if key == "ja":
                state["work"]["zh"]["margin_v"] = SUB_STYLE_DEFAULTS["zh"]["margin_v"]
            _load(key)

        def _apply(close_after=False):
            try:
                _collect(state["key"])
                _collect_gap()
            except Exception:
                pass
            SUB_STYLES.clear()
            SUB_STYLES.update(json.loads(json.dumps(state["work"], ensure_ascii=False)))
            save_sub_styles(SUB_STYLES)
            self._sub_draw_sig = None
            try:
                self._draw_sub_overlay()
                self._draw_timeline()
            except Exception:
                pass
            if close_after:
                _close()
                if hasattr(self, "var_status"):
                    self.var_status.set("字幕样式已保存并应用到预览与 ASS 导出")
            else:
                _preview()
                if hasattr(self, "var_status"):
                    self.var_status.set("字幕样式已应用并保存")

        def _close():
            try:
                win.destroy()
            except Exception:
                pass
            self._style_win = None

        foot = tk.Frame(win, bg=C_BG)
        foot.pack(fill="x", padx=12, pady=(0, 10))
        tk.Button(foot, text="恢复默认", command=_reset_defaults, bg=C_SOFT, fg=C_TEXT, activebackground=C_BORDER,
                  relief="flat", bd=0, padx=12, pady=5, font=F(9), cursor="hand2").pack(side="left")
        tk.Button(foot, text="确定", command=lambda: _apply(True), bg=C_ACCENT, fg=C_ON_ACCENT,
                  activebackground=C_ACCENT_DARK, activeforeground=C_ON_ACCENT, relief="flat", bd=0,
                  padx=16, pady=5, font=F(9, True), cursor="hand2").pack(side="right")
        tk.Button(foot, text="取消", command=_close, bg=C_SOFT, fg=C_TEXT, activebackground=C_BORDER,
                  relief="flat", bd=0, padx=12, pady=5, font=F(9), cursor="hand2").pack(side="right", padx=(0, 6))
        tk.Button(foot, text="应用", command=lambda: _apply(False), bg=C_SOFT, fg=C_TEXT, activebackground=C_BORDER,
                  relief="flat", bd=0, padx=12, pady=5, font=F(9), cursor="hand2").pack(side="right", padx=(0, 6))
        win.protocol("WM_DELETE_WINDOW", _close)
        try:
            win.bind("<Escape>", lambda e: _close())
        except Exception:
            pass
        self._style_ctrl = {"state": state, "vars": vvars, "apply": _apply, "load": _load, "switch": _switch,
                            "reset": _reset_defaults, "close": _close, "preview": _preview}
        _load(state["key"])

    def _after_cue_change(self, idx=None):
        """字幕增删改/移动/排序后刷新表格、编辑框、时间轴与画面字幕。"""
        self._render_preview()
        if idx is not None and 0 <= idx < len(self.preview_cues):
            self._preview_selected = idx
            self._select_idx(idx, seek=False)
        else:
            self._preview_selected = None
            self._clear_editor()
        try:
            self._draw_timeline()
            self._update_overlay()
        except Exception:
            pass

    def _show_subtitle_menu(self, widget=None):
        m = tk.Menu(self, tearoff=0, bg=C_CARD, fg=C_TEXT, activebackground=C_ACCENT, activeforeground=C_ON_ACCENT,
                    relief="flat", bd=1)
        m.add_command(label="样式编辑器…", command=self._open_style_editor, accelerator="Ctrl+T")
        m.add_separator()
        m.add_command(label="设开始 = 当前播放时间", command=lambda: self._set_cue_edge("start"), accelerator="Ctrl+[")
        m.add_command(label="设结束 = 当前播放时间", command=lambda: self._set_cue_edge("end"), accelerator="Ctrl+]")
        m.add_separator()
        m.add_command(label="在光标处拆分为两句", command=self._split_cue_at_playhead, accelerator="Ctrl+K")
        m.add_command(label="与下一句合并", command=self._join_next_cue, accelerator="Ctrl+J")
        m.add_separator()
        m.add_command(label="上移", command=lambda: self._move_cue(-1), accelerator="Alt+Up")
        m.add_command(label="下移", command=lambda: self._move_cue(1), accelerator="Alt+Down")
        m.add_command(label="按开始时间排序", command=self._sort_cues)
        m.add_separator()
        m.add_command(label="平移时间（调轴）…", command=self._open_shift_times, accelerator="Ctrl+I")
        m.add_command(label="查找与替换…", command=self._open_replace_dialog, accelerator="Ctrl+H")
        m.add_separator()
        m.add_command(label="新增字幕", command=self._add_cue, accelerator="Insert")
        m.add_command(label="删除当前字幕", command=self._delete_cue, accelerator="Delete")
        try:
            if widget is not None and widget.winfo_exists():
                x = widget.winfo_rootx()
                y = widget.winfo_rooty() + widget.winfo_height()
            else:
                x = self.winfo_rootx() + 200
                y = self.winfo_rooty() + 120
            m.tk_popup(x, y)
        finally:
            try:
                m.grab_release()
            except Exception:
                pass

    def _set_cue_edge(self, which: str):
        """以当前播放时间设置选中字幕的开始/结束时间（Aegisub 音频定时核心操作）。"""
        if getattr(self, "_current_page", "preview") != "preview":
            self.show_page("preview")
        idx = self._preview_selected
        if idx is None or idx < 0 or idx >= len(self.preview_cues):
            self.var_status.set("请先在字幕表中选中一条字幕")
            return
        try:
            self._commit_pending_edit()
        except Exception:
            pass
        idx = min(idx, len(self.preview_cues) - 1)
        cue = self.preview_cues[idx]
        t = float(self._preview_time)
        a, b = _cue_times(cue[0], cue[1], fallback=0.0)
        if which == "start":
            na = t
            nb = b if b > na + 0.02 else na + 0.5
            label = "开始"
        else:
            nb = t
            na = a if a < nb - 0.02 else max(0.0, nb - 0.5)
            label = "结束"
        self._push_undo()
        nc = list(cue)
        nc[0], nc[1] = sec_to_srt(na), sec_to_srt(nb)
        self.preview_cues[idx] = nc
        self._after_cue_change(idx)
        self.var_status.set(f"第 {idx + 1} 条字幕{label}时间已设为 {self._fmt_ui_time(t)}")

    def _split_cue_at_playhead(self):
        """把当前字幕在播放头位置拆成两句；文本按编辑框光标位置切开（光标不在中间则取文本中点）。"""
        idx = self._preview_selected
        if idx is None or idx < 0 or idx >= len(self.preview_cues):
            self.var_status.set("请先选中要拆分的字幕")
            return
        try:
            self._commit_pending_edit()
        except Exception:
            pass
        idx = min(idx, len(self.preview_cues) - 1)
        cue = self.preview_cues[idx]
        a, b = _cue_times(cue[0], cue[1], fallback=0.0)
        t = float(self._preview_time)
        if not (a + 0.05 < t < b - 0.05):
            self.var_status.set("播放头不在这句字幕中间：请先把播放头移到要拆分的位置")
            return
        txt = str(cue[2])
        cut = len(txt)
        try:
            cut = len(self.txt_edit_text.get("1.0", "insert"))
        except Exception:
            cut = len(txt)
        cut = max(0, min(len(txt), cut))
        left, right = txt[:cut].strip(), txt[cut:].strip()
        if not left or not right:
            mid = max(1, len(txt) // 2)
            left, right = txt[:mid].strip(), txt[mid:].strip() or txt[mid:].strip()
        if not right:
            self.var_status.set("文本太短，无法拆分为两句")
            return
        self._push_undo()
        pos = cue[3] if len(cue) > 3 else None
        left_cue = cue_update_text(cue, left)
        left_cue[0], left_cue[1], left_cue[3] = sec_to_srt(a), sec_to_srt(t), pos
        right_cue = cue_update_text(cue, right)
        right_cue[0], right_cue[1], right_cue[3] = sec_to_srt(t), sec_to_srt(b), None
        self.preview_cues[idx] = left_cue
        self.preview_cues.insert(idx + 1, right_cue)
        self._after_cue_change(idx)
        self.var_status.set(f"已在 {self._fmt_ui_time(t)} 处拆分为第 {idx + 1}、{idx + 2} 两条")

    def _join_next_cue(self):
        idx = self._preview_selected
        if idx is None or idx < 0 or idx >= len(self.preview_cues):
            self.var_status.set("请先选中要合并的字幕")
            return
        try:
            self._commit_pending_edit()
        except Exception:
            pass
        idx = min(idx, len(self.preview_cues) - 1)
        if idx + 1 >= len(self.preview_cues):
            self.var_status.set("已经是最后一句，没有下一句可合并")
            return
        cur = self.preview_cues[idx]
        nxt = self.preview_cues[idx + 1]
        _a, b1 = _cue_times(cur[0], cur[1], fallback=0.0)
        _a2, b2 = _cue_times(nxt[0], nxt[1], fallback=0.0)
        t1 = str(cur[2]).strip()
        t2 = str(nxt[2]).strip()
        merged = (t1 + "\n" + t2) if (t1 and t2 and t1 != t2) else (t1 or t2)
        if t1 and t2 and t1 != t2:
            merged_flags = (normalize_cue_flags(t1, cue_flags(cur))
                            + normalize_cue_flags(t2, cue_flags(nxt)))
        else:
            merged_flags = normalize_cue_flags(merged, cue_flags(cur) or cue_flags(nxt))
        self._push_undo()
        self.preview_cues[idx] = [cur[0], sec_to_srt(max(b1, b2)), merged,
                                  cur[3] if len(cur) > 3 else None, None, merged_flags]
        del self.preview_cues[idx + 1]
        self._after_cue_change(idx)
        self.var_status.set(f"已合并第 {idx + 1} 与第 {idx + 2} 条")

    def _move_cue(self, delta: int):
        idx = self._preview_selected
        if idx is None or idx < 0 or idx >= len(self.preview_cues):
            self.var_status.set("请先选中要移动的字幕")
            return
        j = idx + int(delta)
        if j < 0 or j >= len(self.preview_cues):
            return
        try:
            self._commit_pending_edit()
        except Exception:
            pass
        self._push_undo()
        self.preview_cues[idx], self.preview_cues[j] = self.preview_cues[j], self.preview_cues[idx]
        self._after_cue_change(j)
        self.var_status.set(f"已{'上移' if delta < 0 else '下移'}到第 {j + 1} 条")

    def _sort_cues(self):
        if len(self.preview_cues) < 2:
            return
        try:
            self._commit_pending_edit()
        except Exception:
            pass

        def _key(item):
            i, c = item
            a, _b = _cue_times(c[0], c[1], fallback=0.0)
            return (a, i)

        order = [c for _i, c in sorted(enumerate(self.preview_cues), key=_key)]
        if all(x is y for x, y in zip(order, self.preview_cues)):
            self.var_status.set("字幕已经按开始时间排序")
            return
        sel = self._preview_selected
        self._push_undo()
        self.preview_cues[:] = order
        self._after_cue_change(sel if sel is not None and sel < len(self.preview_cues) else None)
        self.var_status.set("已按开始时间排序")

    def _parse_shift_time(self, text):
        """解析 Aegisub 风格时间：H:MM:SS.cc / MM:SS.cc / 纯秒数；返回秒或 None。"""
        s = str(text or "").strip().replace("：", ":").replace("　", " ")
        if not s:
            return None
        sign = 1.0
        if s.startswith("-"):
            sign = -1.0
            s = s[1:].strip()
        elif s.startswith("+"):
            s = s[1:].strip()
        try:
            if ":" in s:
                parts = s.split(":")
                if len(parts) == 2:
                    h, m, sec = 0.0, float(parts[0]), float(parts[1])
                elif len(parts) == 3:
                    h, m, sec = float(parts[0]), float(parts[1]), float(parts[2])
                else:
                    return None
                val = h * 3600.0 + m * 60.0 + sec
            else:
                val = float(s)
        except Exception:
            return None
        if val != val or val < 0:
            return None
        return sign * val

    @staticmethod
    def _fmt_shift_time(sec: float) -> str:
        neg = sec < 0
        cs = int(round(abs(sec) * 100.0))
        h, rem = divmod(cs, 360000)
        m, rem = divmod(rem, 6000)
        s_, c_ = divmod(rem, 100)
        return f"{'-' if neg else ''}{h}:{m:02d}:{s_:02d}.{c_:02d}"

    def _open_shift_times(self, preset_delta=None):
        """Aegisub「平移时间」(调轴) 对话框：Ctrl+I 打开；作用于所有行 / 所选行（Ctrl、Shift 多选）/ 所选行及其后续。"""
        dlg = tk.Toplevel(self)
        dlg.title("平移时间（调轴）")
        dlg.configure(bg=C_BG)
        try:
            dlg.transient(self)
        except Exception:
            pass
        dlg.resizable(False, False)
        wrap = tk.Frame(dlg, bg=C_BG)
        wrap.pack(padx=16, pady=12)

        def radio(parent, text, var, value, command=None):
            # 用自绘单选（NiceCheck）：选中 = 金色块 + 深色勾，暗/亮主题都一眼可辨
            return NiceCheck(parent, text=text, variable=var, value=value, radio=True, bg=C_BG, fg=C_TEXT,
                             font=F(10), command=command)

        tk.Label(wrap, text="平移方式", bg=C_BG, fg=C_ACCENT, font=F(10, True)).grid(row=0, column=0, sticky="w")
        v_unit = tk.StringVar(value="time")
        v_time = tk.StringVar(value=self._fmt_shift_time(preset_delta) if preset_delta else "0:00:00.00")
        v_frames = tk.StringVar(value="0")
        v_dir = tk.StringVar(value="later")

        left = tk.Frame(wrap, bg=C_BG)
        left.grid(row=1, column=0, sticky="w", padx=(8, 0), pady=(2, 8))
        ent_time = tk.Entry(left, textvariable=v_time, width=12, font=F(10), relief="solid", bd=1, highlightthickness=0,
                            bg=C_CARD, fg=C_TEXT, insertbackground=C_TEXT)
        ent_frames = tk.Entry(left, textvariable=v_frames, width=8, font=F(10), relief="solid", bd=1, highlightthickness=0,
                              bg=C_SOFT, fg=C_MUTED, insertbackground=C_TEXT, state="disabled")

        def _sync_unit(*_a):
            is_time = v_unit.get() == "time"
            ent_time.configure(state="normal" if is_time else "disabled",
                               bg=C_CARD if is_time else C_SOFT, fg=C_TEXT if is_time else C_MUTED)
            ent_frames.configure(state="disabled" if is_time else "normal",
                                 bg=C_SOFT if is_time else C_CARD, fg=C_MUTED if is_time else C_TEXT)

        radio(left, "时间(T)：", v_unit, "time", _sync_unit).grid(row=0, column=0, sticky="w")
        ent_time.grid(row=0, column=1, sticky="w", padx=(4, 0), pady=2)
        radio(left, "帧数(F)：", v_unit, "frames", _sync_unit).grid(row=1, column=0, sticky="w")
        ent_frames.grid(row=1, column=1, sticky="w", padx=(4, 0), pady=2)
        radio(left, "延后(W)", v_dir, "later").grid(row=2, column=0, sticky="w", pady=(4, 0))
        radio(left, "提前(B)", v_dir, "earlier").grid(row=2, column=1, sticky="w", padx=(8, 0), pady=(4, 0))

        tk.Label(wrap, text="应用于", bg=C_BG, fg=C_ACCENT, font=F(10, True)).grid(row=2, column=0, sticky="w", pady=(4, 0))
        sel_idx = self._selected_cue_indices() if self.preview_cues else []
        v_scope = tk.StringVar(value="sel" if sel_idx and self._preview_selected is not None else "all")
        sc = tk.Frame(wrap, bg=C_BG)
        sc.grid(row=3, column=0, sticky="w", padx=(8, 0), pady=(2, 8))
        radio(sc, "所有行(A)", v_scope, "all").pack(anchor="w")
        radio(sc, "所选行(R)" + (f"（当前 {len(sel_idx)} 行）" if sel_idx else ""), v_scope, "sel").pack(anchor="w")
        radio(sc, "所选行及其后续(O)", v_scope, "after").pack(anchor="w")

        tk.Label(wrap, text="时间", bg=C_BG, fg=C_ACCENT, font=F(10, True)).grid(row=4, column=0, sticky="w")
        v_part = tk.StringVar(value="both")
        pt = tk.Frame(wrap, bg=C_BG)
        pt.grid(row=5, column=0, sticky="w", padx=(8, 0), pady=(2, 8))
        radio(pt, "开始和结束时间(N)", v_part, "both").pack(anchor="w")
        radio(pt, "仅开始时间(S)", v_part, "start").pack(anchor="w")
        radio(pt, "仅结束时间(E)", v_part, "end").pack(anchor="w")

        # 历史记录（最近用过的偏移，点选即回填）
        hist_box = tk.Frame(wrap, bg=C_BG)
        hist_box.grid(row=0, column=1, rowspan=6, sticky="ns", padx=(18, 0))
        tk.Label(hist_box, text="从历史加载", bg=C_BG, fg=C_ACCENT, font=F(10, True)).pack(anchor="w")
        lb = tk.Listbox(hist_box, height=6, width=16, font=(MONO_FONT, 10), bg=C_CARD, fg=C_TEXT,
                        selectbackground="#c3f6cc", selectforeground="#0b2b12", relief="solid", bd=1,
                        highlightthickness=0, activestyle="none")
        lb.pack(fill="both", expand=True)
        hist = getattr(self, "_shift_history", None)
        if hist is None:
            hist = []
            self._shift_history = hist

        def _fill_hist():
            lb.delete(0, "end")
            for h in hist:
                lb.insert("end", self._fmt_shift_time(h))

        _fill_hist()

        def _load_hist(_e=None):
            sel = lb.curselection()
            if not sel:
                return
            h = hist[int(sel[0])]
            v_unit.set("time")
            _sync_unit()
            v_time.set(self._fmt_shift_time(abs(h)))
            v_dir.set("later" if h >= 0 else "earlier")

        lb.bind("<<ListboxSelect>>", _load_hist)

        def _clear_hist():
            del hist[:]
            _fill_hist()

        tk.Button(hist_box, text="清除(C)", command=_clear_hist, bg=C_SOFT, fg=C_TEXT, activebackground=C_BORDER,
                  relief="flat", bd=0, padx=10, pady=3, font=F(9), cursor="hand2").pack(fill="x", pady=(4, 0))

        tk.Label(wrap, text="时间格式 时:分:秒.百分秒，例如 0:00:00.80 = 0.8 秒（80 毫秒写作 0:00:00.08）",
                 bg=C_BG, fg=C_TEXT, font=F(9)).grid(row=6, column=0, columnspan=2, sticky="w", pady=(2, 8))

        def _ok(_e=None):
            try:
                if v_unit.get() == "frames":
                    fps = float(getattr(self, "_cv_fps", 25.0) or 25.0)
                    try:
                        frames = float(str(v_frames.get()).strip() or "0")
                    except Exception:
                        messagebox.showwarning("KoeSub", "帧数请输入数字，例如 24 或 -24", parent=dlg)
                        return
                    delta = frames / max(1.0, fps)
                else:
                    delta = self._parse_shift_time(v_time.get())
                    if delta is None:
                        messagebox.showwarning("KoeSub", "时间格式不对，请输入 时:分:秒.百分秒，例如 0:00:00.80", parent=dlg)
                        return
            except Exception:
                messagebox.showwarning("KoeSub", "偏移量格式不对", parent=dlg)
                return
            delta = abs(delta) if v_dir.get() != "earlier" else -abs(delta)
            scope = v_scope.get() or "all"
            if scope != "all" and not (self._selected_cue_indices() if self.preview_cues else []):
                messagebox.showinfo("KoeSub", "请先在字幕表中选中至少一行字幕", parent=dlg)
                return
            if abs(delta) < 1e-9:
                dlg.destroy()
                return
            part = v_part.get() or "both"
            do_st = part in ("both", "start")
            do_en = part in ("both", "end")
            try:
                self._commit_pending_edit()
            except Exception:
                pass
            n = self._apply_shift_times(delta, scope, do_st, do_en)
            dlg.destroy()
            if n:
                if delta not in hist:
                    hist.insert(0, delta)
                    del hist[12:]
                self.var_status.set(f"已平移 {n} 条字幕 {int(round(delta * 1000)):+d} ms")

        btns = tk.Frame(wrap, bg=C_BG)
        btns.grid(row=7, column=0, columnspan=2, sticky="e", pady=(2, 0))
        tk.Button(btns, text="取消", command=dlg.destroy, bg=C_SOFT, fg=C_TEXT, activebackground=C_BORDER,
                  relief="flat", bd=0, padx=14, pady=4, font=F(9), cursor="hand2").pack(side="right", padx=(6, 0))
        tk.Button(btns, text="确定", command=_ok, bg=C_ACCENT, fg=C_ON_ACCENT, activebackground=C_ACCENT_DARK,
                  activeforeground=C_ON_ACCENT, relief="flat", bd=0, padx=16, pady=4, font=F(9, True), cursor="hand2").pack(side="right")
        dlg.bind("<Return>", _ok)
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        _sync_unit()
        self._center_toplevel(dlg, min_w=420, min_h=320)
        ent_time.focus_set()
        ent_time.select_range(0, "end")
        try:
            dlg.grab_set()
        except Exception:
            pass
        return dlg

    def _apply_shift_times(self, delta: float, scope: str = "all", do_start: bool = True, do_end: bool = True) -> int:
        """平移时间（调轴）：delta 秒（可负）；scope=all/sel/after；sel/after 支持 Ctrl、Shift 多选行；返回修改条数。"""
        if not self.preview_cues or (not do_start and not do_end) or abs(float(delta)) < 1e-9:
            return 0
        picked = self._selected_cue_indices()
        if scope != "all" and not picked:
            return 0
        if scope == "all":
            targets = list(range(len(self.preview_cues)))
        elif scope == "sel":
            targets = [i for i in picked if 0 <= i < len(self.preview_cues)]
        else:
            start = min(picked) if picked else self._preview_selected
            if start is None or start < 0 or start >= len(self.preview_cues):
                return 0
            targets = list(range(start, len(self.preview_cues)))
        if not targets:
            return 0
        delta = float(delta)
        self._push_undo()
        for i in targets:
            c = self.preview_cues[i]
            a, b = _cue_times(c[0], c[1], fallback=0.0)
            if do_start:
                a = max(0.0, a + delta)
            if do_end:
                b = max(0.0, b + delta)
            if b <= a:
                b = a + 0.5
            nc = list(c)
            nc[0], nc[1] = sec_to_srt(a), sec_to_srt(b)
            self.preview_cues[i] = nc
        self._after_cue_change(self._preview_selected)
        return len(targets)

    def _replace_all_text(self, find: str, repl: str) -> int:
        """全部替换字幕文本，返回替换处数（0 不修改、不写撤销）；可用 Ctrl+Z 撤销。"""
        find = str(find or "")
        if not find or not self.preview_cues:
            return 0
        repl = str(repl if repl is not None else "")
        count = 0
        new_cues = []
        for c in self.preview_cues:
            tx = str(c[2])
            if find in tx:
                count += tx.count(find)
                tx = tx.replace(find, repl)
            new_cues.append(cue_update_text(c, tx))
        if count <= 0:
            return 0
        self._push_undo()
        self.preview_cues[:] = new_cues
        self._after_cue_change(self._preview_selected)
        return count

    def _open_replace_dialog(self):
        """查找与替换：对全部字幕文本替换，支持撤销。"""
        dlg = tk.Toplevel(self)
        dlg.title("查找与替换")
        dlg.configure(bg=C_BG)
        try:
            dlg.transient(self)
        except Exception:
            pass
        dlg.resizable(False, False)
        wrap = tk.Frame(dlg, bg=C_BG)
        wrap.pack(padx=16, pady=14)
        tk.Label(wrap, text="查找", bg=C_BG, fg=C_MUTED, font=F(9)).grid(row=0, column=0, sticky="w", pady=4)
        v_find = tk.StringVar()
        e1 = tk.Entry(wrap, textvariable=v_find, width=34, font=F(10), relief="solid", bd=1, highlightthickness=0)
        e1.grid(row=0, column=1, sticky="w", pady=4, padx=(8, 0))
        tk.Label(wrap, text="替换为", bg=C_BG, fg=C_MUTED, font=F(9)).grid(row=1, column=0, sticky="w", pady=4)
        v_rep = tk.StringVar()
        e2 = tk.Entry(wrap, textvariable=v_rep, width=34, font=F(10), relief="solid", bd=1, highlightthickness=0)
        e2.grid(row=1, column=1, sticky="w", pady=4, padx=(8, 0))
        e1.focus_set()

        def _find_next():
            q = str(v_find.get()).strip()
            if not q:
                return
            n = len(self.preview_cues)
            start = (self._preview_selected + 1) if self._preview_selected is not None else 0
            for k in range(n):
                i = (start + k) % n
                if q.lower() in str(self.preview_cues[i][2]).lower():
                    self.var_search.set("")
                    self._select_idx(i, seek=True)
                    break

        def _replace_all():
            q = str(v_find.get())
            if not q:
                messagebox.showinfo("KoeSub", "请输入要查找的内容", parent=dlg)
                return
            rep = str(v_rep.get())
            try:
                self._commit_pending_edit()
            except Exception:
                pass
            count = self._replace_all_text(q, rep)
            if count == 0:
                messagebox.showinfo("KoeSub", "没有找到匹配的字幕文本", parent=dlg)
                return
            dlg.destroy()
            self.var_status.set(f"已替换 {count} 处")

        btns = tk.Frame(wrap, bg=C_BG)
        btns.grid(row=2, column=0, columnspan=2, sticky="e", pady=(10, 0))
        tk.Button(btns, text="取消", command=dlg.destroy, bg=C_SOFT, fg=C_TEXT, activebackground=C_BORDER,
                  relief="flat", bd=0, padx=12, pady=4, font=F(9), cursor="hand2").pack(side="right", padx=(6, 0))
        tk.Button(btns, text="全部替换", command=_replace_all, bg=C_ACCENT, fg=C_ON_ACCENT, activebackground=C_ACCENT_DARK,
                  activeforeground=C_ON_ACCENT, relief="flat", bd=0, padx=14, pady=4, font=F(9, True), cursor="hand2").pack(side="right", padx=(6, 0))
        tk.Button(btns, text="查找下一个", command=_find_next, bg=C_SOFT, fg=C_TEXT, activebackground=C_BORDER,
                  relief="flat", bd=0, padx=12, pady=4, font=F(9), cursor="hand2").pack(side="right")
        e1.bind("<Return>", lambda e: _find_next())
        e2.bind("<Return>", lambda e: _replace_all())
        self._center_toplevel(dlg, min_w=440, min_h=180)

    def _save_export_prefs(self):
        try:
            cfg = read_config()
            g = cfg.setdefault("gui", {})
            g["export_style"] = str(GUI_PREFS.get("export_style", "bi"))
            g["export_auto_dir"] = bool(GUI_PREFS.get("export_auto_dir", True))
            g["edit_autosave"] = bool(GUI_PREFS.get("edit_autosave", True))
            save_config(cfg)
        except Exception:
            pass

    def _on_export_style_changed(self):
        style = _pair_code(self.var_export_style.get(), EXPORT_STYLES, "bi")
        GUI_PREFS["export_style"] = style
        self._save_export_prefs()

    def _on_export_auto_toggled(self):
        GUI_PREFS["export_auto_dir"] = bool(self.var_export_auto.get())
        if hasattr(self, "var_edit_autosave"):
            GUI_PREFS["edit_autosave"] = bool(self.var_edit_autosave.get())
        self._save_export_prefs()
        if self.var_export_auto.get():
            try:
                self.after(50, self._autosave_if_enabled)
            except Exception:
                pass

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

    @staticmethod
    def _ass_overwrite_text(orig: str, cues) -> str:
        """只重写 [Events] 里的 Dialogue 行，保留原文件头部、[V4+ Styles] 与其他事件不动。
        原文件是双行（JA 一条 + 中文一条）就沿用原来的样式名；只是单行就沿用第一条样式。"""
        lines = orig.splitlines()
        groups = []
        styles_in_file = []
        for ln in lines:
            s_ln = ln.strip()
            if s_ln.startswith("Style:"):
                try:
                    styles_in_file.append(s_ln.split(":", 1)[1].split(",")[0].strip())
                except Exception:
                    pass
            if ln.startswith("Dialogue:"):
                parts = ln.split(",", 9)
                if len(parts) < 10:
                    continue
                key = (_ass_time(parts[1]), _ass_time(parts[2]))
                if groups and groups[-1][0] == key:
                    groups[-1][1].append(parts[3].strip())
                else:
                    groups.append((key, [parts[3].strip()]))
        ja_style = next((s_ for s_ in styles_in_file if s_.lower() in ("ja", "jp") or "ja" in s_.lower() or "jp" in s_.lower()), None)
        zh_style = next((s_ for s_ in styles_in_file if s_ != ja_style), None)
        new_dialogues = []
        for i, c in enumerate(cues):
            st, en, tx = c[0], c[1], c[2]
            pos = c[3] if len(c) > 3 and c[3] else None
            a, b = _cue_times(st, en, fallback=float(i))
            t0, t1 = sec_to_ass(a), sec_to_ass(b)
            raw = str(tx).replace("\r\n", "\n").replace("\r", "\n").strip()
            parts_txt = [p_.strip() for p_ in raw.split("\n") if p_.strip()] or [raw]
            orig_styles = groups[i][1] if i < len(groups) else []
            flags = cue_flags(c)
            if flags:
                ja_s, zh_s = split_cue_by_flags(raw, flags)
            elif len(parts_txt) >= 2:
                ja_s, zh_s = parts_txt[0], "\n".join(parts_txt[1:])
            else:
                ja_s, zh_s = split_cue_languages(raw)
            ja_lines = [x for x in ja_s.split("\n") if x.strip()]
            zh_lines = [x for x in zh_s.split("\n") if x.strip()]
            ov_ja = ov_zh = ""
            if pos:
                ov_ja = "{\\an5\\pos(%d,%d)}" % (int(pos[0]), int(pos[1]) - 26)
                ov_zh = "{\\an5\\pos(%d,%d)}" % (int(pos[0]), int(pos[1]) + 26)
            if ja_lines and zh_lines:
                ja_t = r"\N".join(ja_lines)
                zh_t = r"\N".join(zh_lines)
                s_ja = orig_styles[0] if orig_styles else (ja_style or "Default")
                s_zh = orig_styles[1] if len(orig_styles) >= 2 else (zh_style or s_ja)
                new_dialogues.append("Dialogue: 1,%s,%s,%s,,0,0,0,,%s%s" % (t0, t1, s_ja, ov_ja, ja_t))
                new_dialogues.append("Dialogue: 0,%s,%s,%s,,0,0,0,,%s%s" % (t0, t1, s_zh, ov_zh, zh_t))
            elif ja_lines:
                s_ja = orig_styles[0] if orig_styles else (ja_style or "Default")
                ov = ov_ja if pos else ""
                new_dialogues.append("Dialogue: 1,%s,%s,%s,,0,0,0,,%s%s" % (t0, t1, s_ja, ov, r"\N".join(ja_lines)))
            elif zh_lines:
                s_zh = orig_styles[0] if orig_styles else (zh_style or ja_style or "Default")
                ov = ov_zh if pos else ""
                new_dialogues.append("Dialogue: 0,%s,%s,%s,,0,0,0,,%s%s" % (t0, t1, s_zh, ov, r"\N".join(zh_lines)))
            else:
                s0 = orig_styles[0] if orig_styles else (zh_style or ja_style or "Default")
                ov = "{\\an5\\pos(%d,%d)}" % (int(pos[0]), int(pos[1])) if pos else ""
                new_dialogues.append("Dialogue: 0,%s,%s,%s,,0,0,0,,%s%s" % (t0, t1, s0, ov, raw.replace("\n", r"\N")))
        out = []
        insert_at = None
        for ln in lines:
            if ln.startswith("Dialogue:"):
                if insert_at is None:
                    insert_at = len(out)
                continue
            out.append(ln)
        if insert_at is None:
            insert_at = len(out)
            for j, l_ in enumerate(out):
                if l_.strip().lower() == "[events]":
                    insert_at = len(out)
                    for k_ in range(j + 1, len(out)):
                        if out[k_].strip().startswith("[") and out[k_].strip().endswith("]"):
                            insert_at = k_
                            break
                    break
        out[insert_at:insert_at] = new_dialogues
        return "\n".join(out) + "\n"

    def _save_preview_overwrite(self):
        """Ctrl+S：把当前校对结果直接覆盖保存回正在编辑的字幕文件（需勾选「自动保存到视频目录」）。"""
        if getattr(self, "_current_page", "") != "preview":
            return
        if not getattr(self, "preview_cues", None):
            self.var_status.set("没有可保存的字幕")
            return
        auto_dir = bool(GUI_PREFS.get("export_auto_dir", True))
        if hasattr(self, "var_export_auto"):
            auto_dir = bool(self.var_export_auto.get())
        if not auto_dir:
            self.var_status.set("未勾选「自动保存到视频目录」：请先勾选，或用 导出 SRT/ASS 选择保存位置")
            return
        try:
            self._commit_pending_edit()
        except Exception:
            pass
        src = getattr(self, "_preview_loaded_path", None) or self.last_subtitle
        if not src or not Path(src).is_file():
            self.var_status.set("没有已打开的字幕文件，无法覆盖保存；请先打开字幕文件")
            return
        src = Path(src)
        ext = src.suffix.lower()
        try:
            if ext == ".srt":
                data = cues_to_srt(self.preview_cues)
            elif ext == ".ass":
                orig = src.read_text(encoding="utf-8-sig", errors="replace")
                data = self._ass_overwrite_text(orig, self.preview_cues)
            else:
                self.var_status.set(f"不支持覆盖保存 .{ext.lstrip('.')} 文件")
                return
            if data is not None:
                src.write_text(data, encoding="utf-8-sig")
        except Exception as e:
            messagebox.showerror("KoeSub", f"保存失败：{e}", parent=self)
            return
        self._dirty = False
        self._update_dirty_marker()
        self.var_status.set(f"已保存（覆盖原文件）：{src.name}")
        self._pet_notify("export_done")

    def _export_subtitle(self, fmt: str):
        """导出字幕：支持双语 / 简体 / 繁体 / 仅原文（底部显示）/ 都要，并可自动保存到视频所在目录。"""
        if not self.preview_cues:
            messagebox.showwarning("KoeSub", "没有可导出的字幕，请先生成或打开字幕文件。")
            return
        fmt = fmt.lower()
        if fmt not in ("srt", "ass"):
            return
        style = GUI_PREFS.get("export_style", "bi")
        if hasattr(self, "var_export_style") and self.var_export_style.get():
            style = _pair_code(self.var_export_style.get(), EXPORT_STYLES, style)
        auto_dir = bool(GUI_PREFS.get("export_auto_dir", True))
        if hasattr(self, "var_export_auto"):
            auto_dir = bool(self.var_export_auto.get())
        kinds = export_kinds(style)

        def _render_kind(kind: str) -> str:
            cues = build_export_cues(self.preview_cues, kind)
            if fmt == "srt":
                return cues_to_srt(cues)
            hint = {"s": "zh", "t": "zh", "ja": "zh", "ko": "zh", "other": "zh",
                    "bi": "bi", "bi_ko": "bi", "bi_other": "bi"}.get(kind, "bi")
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
            # 同时兼容同目录输出：原名.srt / 原名.zh.srt / 原名-时间戳.srt / 原名-时间戳.zh-Hans.srt
            direct = [p for p in cands if p.stem == stem or p.stem.startswith(stem + ".")]
            ts_re = re.compile(r"^" + re.escape(stem) + r"-(\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2})")
            ts_groups: dict[str, list[Path]] = {}
            for p in cands:
                m = ts_re.match(p.name)
                if m:
                    ts_groups.setdefault(m.group(1), []).append(p)
            if ts_groups:
                newest_ts = max(ts_groups)
                group = ts_groups[newest_ts]
                # 双轨运行会同时产出双轨 ASS 与 ASR-only SRT；预览必须优先双轨 ASS，
                # 否则只剩中文，看不到顶部 ASR 日文和底部 OCR 日文。
                dual_ass = [p for p in group if _is_dual_ass(p)]
                # 本次运行的无语言后缀主文件通常是双语 SRT，优先选它
                base_srt = next((p for p in group if p.name.lower() == f"{stem}-{newest_ts}.srt".lower()), None)
                if dual_ass:
                    cands = dual_ass
                elif base_srt is not None:
                    cands = [base_srt]
                else:
                    cands = group
            elif direct:
                cands = direct
        cands = [p for p in set(cands) if p.is_file()]
        dual_cands = [p for p in cands if _is_dual_ass(p)]
        if dual_cands:
            chosen = max(dual_cands, key=lambda p: (p.parent == folder, p.stat().st_mtime))
            self.last_subtitle = chosen
            self.last_output_dir = chosen.parent
        elif cands:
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
        self.var_dl_whisper = tk.BooleanVar(value=False)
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
        NiceCheck(optbox, text="Whisper large-v3-turbo 语音模型（约 1.6GB，韩语转中文推荐）", variable=self.var_dl_whisper,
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
            self.pill_model.configure(text=f"{i18('必装')} {core_ok}/3 · {i18('全部')} {all_ok}/{total_slots}")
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
            self.var_path_hint.set(f"{i18('当前有效 models：')}{mr}\n{i18('当前有效 flowocr_runtime：')}{fr}")
        if hasattr(self, "var_model_summary"):
            tasks = missing_download_tasks()
            miss = [name for name in core if not st.get(name, False)]
            if not asr_ok:
                miss.append("ASR")
            if not st.get("Whisper large-v3-turbo", False):
                miss.append("Whisper large-v3-turbo")
            miss += [name for name in ("PP-OCRv6 det", "PP-OCRv6 rec") if not st.get(name, False)]
            if not st.get("FlowOCR 运行环境", False):
                miss.append("FlowOCR 运行环境")
            if not tasks:
                self.var_model_summary.set(f"{i18('全部')} {total_slots} {i18('项就绪')}（{mr}）")
            else:
                summary = f"{i18('目录')} {mr} {i18('中缺失')} {len(miss)} {i18('项')} · {i18('待下载：')}{' / '.join(tasks)}"
                if st.get("FlowOCR 运行环境", False):
                    summary += f" · {i18('FlowOCR 就绪')}"
                self.var_model_summary.set(summary)
        if hasattr(self, "btn_dl_missing"):
            try:
                tasks_now = missing_download_tasks()
                if self.dl_busy:
                    self.btn_dl_missing.configure(text=i18("下载中…"), state="disabled", bg=C_BUTTON, fg=C_MUTED, cursor="arrow")
                elif tasks_now:
                    self.btn_dl_missing.configure(text=f"{i18('下载缺失项')}（{len(tasks_now)}）", state="normal",
                                                  bg=C_ACCENT, fg=C_ON_ACCENT, cursor="hand2")
                else:
                    self.btn_dl_missing.configure(text=i18("全部就绪"), state="disabled", bg=C_BUTTON, fg=C_MUTED, cursor="arrow")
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
        if getattr(self, "var_dl_whisper", None) is not None:
            self.var_dl_whisper.set("whisper_turbo" in tasks)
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
        if getattr(self, "var_dl_whisper", None) is not None:
            self.var_dl_whisper.set(not rows.get("Whisper large-v3-turbo", False))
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
        if getattr(self, "var_dl_whisper", None) is not None and self.var_dl_whisper.get():
            tasks.append("whisper_turbo")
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
            if "whisper_turbo" in tasks:
                log("== 安装 Whisper large-v3-turbo 语音模型（韩语转中文）==")
                dest_root = effective_models_root() / "asr" / "02_Whisper系" / "whisper" / "large-v3-turbo"
                ordered = _order_sources("whisper_turbo", source_mode, log)
                files = None
                last_err = None
                for src in ordered:
                    try:
                        raw_files = _source_tree_files(src, "whisper_turbo")
                        files = [x for x in raw_files if str(x.get("path", "")) and not str(x.get("path", "")).startswith(("tests/", "assets/", ".github/", "."))]
                        if files:
                            log(f"[列表] 来源：{SOURCE_NAMES[src]}（{len(files)} 个文件）")
                            ordered = [src] + [x for x in ordered if x != src]
                            break
                    except Exception as e:
                        last_err = e
                        log(f"[重试] 读取 {SOURCE_NAMES[src]} 文件列表失败：{e}")
                if not files:
                    raise RuntimeError(f"无法读取 Whisper turbo 文件列表：{last_err}")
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
                            url = _source_file_url(src, "whisper_turbo", rel)
                            _download_file(url, dest, f"Whisper turbo {rel}", log, prog, stop_ev)
                            done = True
                            break
                        except Exception as e:
                            lerr = e
                            log(f"[重试] {SOURCE_NAMES[src]} 失败：{e}")
                            if stop_ev.is_set():
                                raise RuntimeError("已取消")
                    if not done:
                        raise RuntimeError(f"Whisper turbo 文件 {rel} 下载失败：{lerr}")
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
            fr_ok = fr_py.is_file() and (_ENV_CHECK is None or _ENV_CHECK.venv_status(fr_py)["usable"])
            if "flowocr" in tasks or ("ocr" in tasks and not fr_ok):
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
        if py.is_file() and _ENV_CHECK is not None:
            st = _ENV_CHECK.venv_status(py)
            if st["usable"]:
                log(f"[跳过] FlowOCR 运行环境已存在：{py}")
                return
            log(f"[修复] FlowOCR 环境已损坏（{st['error'].splitlines()[0]}），删除后重建…")
            shutil.rmtree(fr / "venv", ignore_errors=True)
        elif py.is_file():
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
        self.cb_font_family.bind("<<ComboboxSelected>>", lambda e: self._apply_font_now())
        self.cb_font_size.bind("<<ComboboxSelected>>", lambda e: self._apply_font_now())

        c2 = self._card(page, "看板娘、桌面萌宠与鼠标光标", "")
        self.var_show_mascot = tk.BooleanVar(value=bool(GUI_PREFS.get("show_mascot", True)))
        self.var_desktop_pet = tk.BooleanVar(value=bool(GUI_PREFS.get("desktop_pet", True)))
        self.var_pet_walk = tk.BooleanVar(value=bool(GUI_PREFS.get("pet_walk", True)))
        self.var_pet_sound = tk.BooleanVar(value=bool(GUI_PREFS.get("pet_sound", True)))
        self.var_pet_company = tk.BooleanVar(value=bool(GUI_PREFS.get("pet_company", True)))
        self.var_custom_cursor = tk.BooleanVar(value=bool(GUI_PREFS.get("custom_cursor", True)))
        NiceCheck(c2, text="显示看板娘", variable=self.var_show_mascot,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2").pack(anchor="w", pady=(3, 1))
        NiceCheck(c2, text="启用桌面萌宠（左键摸头、按住拖动拎起）", variable=self.var_desktop_pet,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2").pack(anchor="w", pady=(3, 1))
        NiceCheck(c2, text="显示大肥鱼伙伴（和艾莉西亚一起玩）", variable=self.var_pet_company,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2").pack(anchor="w", pady=(3, 1))
        prow = tk.Frame(c2, bg=C_CARD)
        prow.pack(fill="x", pady=2)
        NiceCheck(prow, text="自动散步 / 打盹", variable=self.var_pet_walk,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2").pack(side="left")
        NiceCheck(prow, text="互动音效", variable=self.var_pet_sound,
                       bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2").pack(side="left", padx=(18, 0))
        tk.Label(prow, text="桌宠大小", bg=C_CARD, fg=C_TEXT, font=F(9)).pack(side="left", padx=(18, 0))
        _pet_size_label = i18({"s": "小", "m": "中", "l": "大"}.get(str(GUI_PREFS.get("pet_scale", "m")), "中"))
        self.var_pet_scale = tk.StringVar(value=_pet_size_label)
        self.cb_pet_scale = ttk.Combobox(prow, textvariable=self.var_pet_scale, values=[i18(x[0]) for x in PET_SCALE_CHOICES], state="readonly", width=8)
        self.cb_pet_scale.pack(side="left", padx=(6, 0))
        self.cb_pet_scale.bind("<<ComboboxSelected>>", lambda e: self._apply_pet_controls_now())
        self.chk_custom_cursor = NiceCheck(c2, text="启用金色光标与手型交互", variable=self.var_custom_cursor,
                                                 bg=C_CARD, activebackground=C_CARD, selectcolor=C_ACCENT, fg=C_TEXT, font=F(9), anchor="w", cursor="hand2")
        self.chk_custom_cursor.pack(anchor="w", pady=(3, 1))
        for _v in (self.var_show_mascot, self.var_desktop_pet, self.var_pet_walk,
                   self.var_pet_sound, self.var_pet_company, self.var_custom_cursor):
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
        self.cb_layout_preset = ttk.Combobox(l1, textvariable=self.var_layout_preset, values=[i18(x[0]) for x in LAYOUT_PRESETS],
                                             state="readonly", width=20)
        self.cb_layout_preset.pack(side="left", padx=(8, 18))
        self.cb_layout_preset.bind("<<ComboboxSelected>>", lambda e: self._layout_form_from_preset())
        tk.Label(l1, text="预览区分栏", bg=C_CARD, fg=C_TEXT, font=F(9)).pack(side="left")
        _ratio = float(GUI_PREFS.get("preview_split_ratio", PREVIEW_SPLIT_RATIO_DEFAULT) or PREVIEW_SPLIT_RATIO_DEFAULT)
        _ratio_pct = int(round(max(0.20, min(0.85, _ratio)) * 100))
        self.var_layout_split = tk.StringVar(value=f"{i18('视频区')} {_ratio_pct}%")
        self.cb_layout_split = ttk.Combobox(l1, textvariable=self.var_layout_split,
                                            values=[f"{i18('视频区')} {x}%" for x in (35, 40, 45, 50, 55, 60)], state="readonly", width=18)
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

        ncard = self._card(page, "NSFW 词库（默认隐藏）", "手动勾选并同意免责声明后才显示")
        self.var_nsfw = tk.BooleanVar(value=bool(GUI_PREFS.get("nsfw_mode", False)))
        self.chk_nsfw = NiceCheck(ncard, text="启用 NSFW 词库（开启后术语库管理才显示 NSFW 词库分组）",
                                  variable=self.var_nsfw, command=self._on_nsfw_toggle,
                                  bg=C_CARD, activebackground=C_CARD, fg=C_TEXT, selectcolor=C_ACCENT,
                                  font=F(9), anchor="w", cursor="hand2")
        self.chk_nsfw.pack(anchor="w", pady=(2, 2))
        self.lbl_nsfw_warn = tk.Label(ncard, text="NSFW 词库默认隐藏。开启后仅用于个人学习与研究，禁止任何违法用途；使用者应自行确认并遵守所在地法律法规。",
                                      bg=C_CARD, fg=C_BAD, font=F(8), anchor="w", justify="left", wraplength=760)
        self.lbl_nsfw_warn.pack(anchor="w", pady=(2, 2))
        if not self.var_nsfw.get():
            self.lbl_nsfw_warn.configure(fg=C_MUTED, text="NSFW 词库当前已隐藏（默认）。如需显示，请勾选上方选项并阅读、同意免责声明。")
        nrow = tk.Frame(ncard, bg=C_CARD)
        nrow.pack(anchor="w", pady=(2, 0))
        self._button(nrow, "查看免责声明", self._show_nsfw_disclaimer_info, kind="ghost", padx=8, pady=2).pack(side="left")
        tk.Label(nrow, text="开启前会弹出完整免责声明，必须手动确认同意；取消勾选后 NSFW 词库立即隐藏。",
                 bg=C_CARD, fg=C_MUTED, font=F(8)).pack(side="left", padx=(8, 0))

        bar_card = self._card(page, pad=(14, 12))
        bar = tk.Frame(bar_card, bg=C_CARD)
        bar.pack(fill="x")
        self._button(bar, "保存并重启界面", self._save_appearance, kind="primary").pack(side="left")
        self._button(bar, "恢复默认外观", self._reset_appearance).pack(side="left", padx=(8, 0))
        self._button(bar, "打开配置文件 config.json", lambda: self._open_path(CONFIG_PATH), kind="ghost").pack(side="left", padx=(8, 0))
        tk.Frame(page, bg=C_BG, height=10).pack()

    def _layout_form_from_preset(self):
        key = _choice_key(LAYOUT_PRESETS, self.var_layout_preset.get(), "standard")
        specs = {"standard": (True, True, 0.57), "preview": (False, False, 0.56), "proof": (True, False, 0.38)}
        side, sc, ratio = specs.get(key, specs["standard"])
        if hasattr(self, "var_layout_side"):
            self.var_layout_side.set(side)
            self.var_layout_shortcut.set(sc)
            nearest = min((35, 40, 45, 50, 55, 60), key=lambda x: abs(x - ratio * 100))
            self.var_layout_split.set(f"{i18('视频区')} {nearest}%")

    def _apply_layout_from_appearance(self):
        key = _choice_key(LAYOUT_PRESETS, self.var_layout_preset.get(), "standard")
        try:
            pct = int("".join(ch for ch in self.var_layout_split.get() if ch.isdigit()) or "45")
        except Exception:
            pct = 45
        ratio = max(0.20, min(0.85, pct / 100.0))
        GUI_PREFS["layout_preset"] = key
        GUI_PREFS["sidebar_visible"] = bool(self.var_layout_side.get())
        GUI_PREFS["show_shortcut_card"] = bool(self.var_layout_shortcut.get())
        GUI_PREFS["preview_split_ratio"] = round(ratio, 4)
        self._set_sidebar_visible(bool(self.var_layout_side.get()))
        self._set_shortcut_card(bool(self.var_layout_shortcut.get()))
        try:
            self._place_hsplit_ratio(ratio)
        except Exception:
            pass
        self._save_layout_prefs()
        if hasattr(self, "var_status"):
            self.var_status.set("工作区布局已应用并保存")

    def _update_theme_swatches(self):
        key = _choice_key(THEME_CHOICES, self.var_theme_label.get(), "studio")
        t = THEMES.get(key, THEMES["studio"])
        vals = [t["sidebar"], t["accent"], t["bg"], t["card"], t["text"]]
        for lb, color in zip(self.theme_swatches, vals):
            try:
                lb.configure(bg=color, highlightbackground=C_BORDER, highlightthickness=1)
            except Exception:
                pass
        self._update_font_preview()

    def _update_font_preview(self):
        # 字体预览条已移除；保留空方法供主题切换回调兼容调用
        return

    def _apply_font_now(self, save: bool = True):
        """字体/字号即时生效：遍历现有控件与 ttk 样式改字号，不用重启界面。"""
        global UI_FONT, FONT_DELTA
        old_family, old_delta = UI_FONT, FONT_DELTA
        try:
            size = int(self.var_font_size.get())
        except Exception:
            size = 10
        size = max(8, min(16, size))
        new_family = (self.var_font_family.get() or "").strip() or _DEFAULT_UI_FONT
        new_delta = size - 10
        UI_FONT, FONT_DELTA = new_family, new_delta
        GUI_PREFS["font_family"] = new_family
        GUI_PREFS["font_size"] = size

        def convert(spec):
            if not spec:
                return None
            try:
                fnt = tkfont.Font(root=self, font=spec)
                a = fnt.actual()
                fam = a.get("family", "")
                if fam not in (old_family, new_family, "TkDefaultFont"):
                    return None
                sz = int(a.get("size", 10))
                if sz <= 0:
                    return None
                nsz = max(7, min(26, sz - old_delta + new_delta))
                weight = a.get("weight", "normal")
                slant = a.get("slant", "roman")
                if weight == "bold" and slant == "italic":
                    return (new_family, nsz, "bold italic")
                if weight == "bold":
                    return (new_family, nsz, "bold")
                if slant == "italic":
                    return (new_family, nsz, "italic")
                return (new_family, nsz)
            except Exception:
                return None

        def walk(w):
            try:
                spec = w.cget("font")
            except Exception:
                spec = None
            if spec:
                ns = convert(spec)
                if ns is not None:
                    try:
                        w.configure(font=ns)
                    except Exception:
                        pass
            try:
                for ch in w.winfo_children():
                    walk(ch)
            except Exception:
                pass

        walk(self)
        try:
            st = ttk.Style(self)
            for sname, base_size, bold in ((".", 10, False), ("TCombobox", 9, False), ("TEntry", 10, False),
                                           ("Treeview", 9, False), ("Treeview.Heading", 9, True),
                                           ("Cue.Treeview", 9, False), ("Cue.Treeview.Heading", 9, True)):
                try:
                    st.configure(sname, font=F(base_size, bold))
                except Exception:
                    pass
        except Exception:
            pass
        if save:
            try:
                cfg = read_config()
                g = cfg.setdefault("gui", {})
                g["font_family"] = new_family
                g["font_size"] = size
                save_config(cfg)
            except Exception:
                pass
        try:
            self.var_status.set(f"字体已调整：{new_family} {size} 号（已即时生效）")
        except Exception:
            pass

    def _apply_show_mascot_now(self):
        """“显示看板娘”即时生效：侧边栏头像 + 关于页看板娘立绘同步显示/隐藏。"""
        enabled = bool(self.var_show_mascot.get())
        GUI_PREFS["show_mascot"] = enabled
        lbl = getattr(self, "_side_avatar_label", None)
        try:
            if lbl is not None and lbl.winfo_exists():
                if enabled:
                    lbl.pack(side="left", padx=(0, 8), before=getattr(self, "_side_txt_col", None))
                else:
                    lbl.pack_forget()
        except Exception:
            pass
        wrap = getattr(self, "_about_mascot_wrap", None)
        if wrap is not None:
            try:
                if enabled:
                    wrap.pack(before=getattr(self, "_about_sponsor_first", None), pady=(0, 4))
                else:
                    wrap.pack_forget()
            except Exception:
                pass

    def _apply_custom_cursor_now(self):
        enabled = bool(self.var_custom_cursor.get())
        GUI_PREFS["custom_cursor"] = enabled
        try:
            if enabled and not getattr(self, "_cursor_spec", ""):
                self._cursor_spec = self._cursor_tk_spec()
            self._apply_custom_cursors()
        except Exception:
            pass

    def _apply_pet_controls_now(self):
        """外观页里的看板娘/桌宠/大肥鱼/音效/光标开关即时生效并保存（无需重启）。"""
        self._apply_show_mascot_now()
        self._apply_custom_cursor_now()
        # 启用桌面萌宠：即时创建/销毁桌面萌宠（连同大肥鱼和分身一起）
        desk = bool(self.var_desktop_pet.get())
        if bool(GUI_PREFS.get("desktop_pet", True)) != desk:
            try:
                self._apply_pet_prefs(desk)
            except Exception:
                pass
        pet = getattr(self, "_pet", None)
        if pet is None or not desk:
            return
        try:
            pet.set_walk_enabled(bool(self.var_pet_walk.get()))
            pet.set_sound_enabled(bool(self.var_pet_sound.get()))
            raw = str(self.var_pet_scale.get() or "")
            key = {"小": "s", "中": "m", "大": "l", "Small": "s", "Medium": "m", "Large": "l"}.get(raw)
            if key is None:
                key = raw if raw in ("s", "m", "l") else "m"
            pet.set_scale(key)
            company = bool(self.var_pet_company.get())
            if bool(GUI_PREFS.get("pet_company", True)) != company:
                pet.toggle_company(show=company)
                GUI_PREFS["pet_company"] = company
            elif company and getattr(pet, "_company", None) is not None and not getattr(pet, "_company_visible", True):
                pet.toggle_company(show=True)
        except Exception:
            pass
        try:
            self._save_pet_prefs()
        except Exception:
            pass

    def _on_hide_txt_json_toggled(self):
        on = bool(self.var_hide_txt_json.get())
        GUI_PREFS["hide_txt_json"] = on
        try:
            cfg = read_config()
            cfg.setdefault("gui", {})["hide_txt_json"] = on
            save_config(cfg)
        except Exception:
            pass
        try:
            self._vocab_reload_catalog()
        except Exception:
            pass
        try:
            self.var_status.set("已" + ("隐藏" if on else "显示") + " TXT / JSON 词表项（后续也不再自动生成）")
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
        g["pet_company"] = bool(self.var_pet_company.get())
        g["pet_scale"] = _choice_key(PET_SCALE_CHOICES, self.var_pet_scale.get(), "m")
        g["custom_cursor"] = bool(self.var_custom_cursor.get())
        g["hide_txt_json"] = bool(self.var_hide_txt_json.get())
        g["theme"] = dict(THEME_CHOICES).get(self.var_theme_label.get(), "studio")
        try:
            save_config(cfg)
        except Exception as e:
            messagebox.showerror("KoeSub", f"保存失败：{e}", parent=self)
            return
        try:
            self._apply_font_now(save=False)
            GUI_PREFS["pet_walk"] = bool(self.var_pet_walk.get())
            GUI_PREFS["pet_sound"] = bool(self.var_pet_sound.get())
            GUI_PREFS["pet_company"] = bool(self.var_pet_company.get())
            GUI_PREFS["pet_scale"] = _choice_key(PET_SCALE_CHOICES, self.var_pet_scale.get(), "m")
            self._apply_pet_prefs(bool(self.var_desktop_pet.get()))
            self._apply_pet_controls_now()
        except Exception:
            pass
        try:
            self.var_status.set("外观设置已保存并即时生效")
        except Exception:
            pass

    def _reset_appearance(self):
        self.var_font_family.set(_DEFAULT_UI_FONT)
        self.var_font_size.set("10")
        self.var_show_mascot.set(True)
        self.var_desktop_pet.set(True)
        self.var_pet_walk.set(True)
        self.var_pet_sound.set(True)
        self.var_pet_company.set(True)
        self.var_pet_scale.set(i18("中"))
        self.var_custom_cursor.set(True)
        self.var_hide_txt_json.set(False)
        self.var_theme_label.set(i18(THEME_CHOICES[0][0]))
        self._update_theme_swatches()
        self.var_font_family.set(_DEFAULT_UI_FONT)
        self.var_font_size.set("10")
        self._apply_font_now()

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

        self._about_mascot = self._load_photo_fit("mascot_about.png", 250, 300)
        self._about_mascot_wrap = None
        self._about_mascot_caption = None
        if self._about_mascot is not None:
            self._about_mascot_wrap = tk.Frame(right, bg=C_CARD)
            tk.Label(self._about_mascot_wrap, image=self._about_mascot, bg=C_CARD, bd=0).pack(pady=(0, 4))
            self._about_mascot_caption = tk.Label(self._about_mascot_wrap, text="看板娘 · 艾莉西亚", bg=C_CARD, fg=C_MUTED, font=F(8))
            self._about_mascot_caption.pack(pady=(0, 10))

        self._about_sponsor_first = tk.Label(right, text="☕ 赞助支持", bg=C_CARD, fg=C_TEXT, font=F(10, True))
        self._about_sponsor_first.pack()
        if GUI_PREFS.get("show_mascot", True) and self._about_mascot_wrap is not None:
            self._about_mascot_wrap.pack(before=self._about_sponsor_first, pady=(0, 4))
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

# --------------------------------------------------------------- 术语库页
    def _vocab_root(self) -> Path:
        return INIT / "vocab"

    def _vocab_custom_dir(self) -> Path:
        p = self._vocab_root() / "custom"
        try:
            p.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return p

    @staticmethod
    def _vocab_header_like(cells) -> bool:
        """首行是否像表头（全为常见字段名）。"""
        toks = [str(c).strip() for c in cells]
        if len([t for t in toks if t]) < 2:
            return False
        cn_hdr = {"原文", "译文", "原句", "译句", "错", "对", "错误", "正确", "错误文本", "正确文本",
                  "备注", "备注/语境", "日文", "中文", "说明", "来源", "错听文本", "正确日文",
                  "中文名", "日文名", "英文名/罗马名", "英文名", "罗马名", "中文译名", "别名",
                  "适用范围", "文本", "替换", "分类", "类型", "匹配方式", "启用",
                  "日文原文", "错误译文", "错听写法", "错听/错字", "正确写法", "错", "错听"}
        ascii_hdr = {"ja", "zh", "bad", "good", "note", "mode", "ratio", "src", "dst", "from", "to",
                     "a", "b", "jp", "type", "lang", "source", "text", "scope_type", "scope_value", "hits",
                     "series_key", "ja_key", "series_id", "canonical", "alias", "group_id", "source_line",
                     "kind", "priority", "year", "episodes", "source_lines", "zh_s", "variants", "n_occ",
                     "n_files", "n_series", "high_share", "normal_share", "hentai_share", "top_ratio",
                     "n_variants", "reason", "curated_zh", "corpus_top_zh"}
        hit = False
        for t, raw in zip([x.lower() for x in toks], toks):
            if not t:
                continue
            if raw in cn_hdr or t in cn_hdr or t in ascii_hdr:
                hit = True
                continue
            if re.fullmatch(r"[a-z][a-z0-9_]*", t):
                continue
            return False
        return hit

    def _vocab_read_tsv_file(self, path: Path, max_rows: int | None = None) -> dict:
        raw = path.read_bytes()
        bom = raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8-sig", errors="replace")
        comments, data = [], []
        started = False
        for ln in text.splitlines():
            if not started:
                if ln.startswith("#"):
                    comments.append(ln)
                    continue
                if not ln.strip():
                    continue
                started = True
            if not ln.strip():
                continue
            data.append(ln.split("\t"))
            if max_rows is not None and len(data) > max_rows + 1:
                break
        header = None
        if data and self._vocab_header_like(data[0]):
            header = [c.strip() or ("列%d" % (i + 1)) for i, c in enumerate(data[0])]
            data = data[1:]
        if max_rows is not None and len(data) > max_rows:
            data = data[:max_rows]
        return {"bom": bom, "comments": comments, "header": header, "rows": data}

    def _vocab_item(self, group: str, fmt: str, key: str, label: str, path: Path, desc: str, nsfw: bool = False, editable_xlsx: bool = False) -> dict:
        return {"group": group, "fmt": fmt, "key": key, "label": label, "path": Path(path), "desc": desc, "nsfw": nsfw, "editable_xlsx": editable_xlsx}

    def _vocab_catalog(self) -> list[dict]:
        vr = self._vocab_root()
        L = vr / "lexicon"
        S = vr / "style"
        R = S / ".research"
        T = vr / "titles"
        items = [
            # ---- 翻译术语库
            self._vocab_item("翻译术语库", "table", "domain_terms_normal", "表番术语（整句直译）", L / "domain_terms_normal.tsv", "表番/一般向整句直译术语；仅表番域加载，不会与NSFW混用。列：ja 日文 → zh 译文 → mode 生效方式。"),
            self._vocab_item("翻译术语库", "table", "curated_token_prefs", "精修用词偏好", L / "curated_token_prefs.tsv", "人工精修的高频词对应（日文 → 中文 → 备注），用于翻译提示与词库门闸。"),
            self._vocab_item("翻译术语库", "table", "curated_line_constants", "精选整句常量", L / "curated_line_constants.tsv", "人工精修的整句固定译法（日文 → 中文 → 备注）。"),
            self._vocab_item("翻译术语库", "table", "global_line_constants", "全局整句常量", L / "global_line_constants.tsv", "跨作品共识的整句直译常量；mode 必须是 direct_line 才会全局直替换。"),
            self._vocab_item("翻译术语库", "table", "series_constants", "各番固定译名", L / "series_constants.tsv", "按番剧（series_key）生效的固定译名；domain 列区分 normal / hentai。"),
            self._vocab_item("翻译术语库", "table", "variable_phrases", "可变短语库（大）", L / "variable_phrases.tsv", "同一日文的多种译法分布统计，用于参考与门闸。"),
            self._vocab_item("翻译术语库", "table", "kana_terms_s", "假名术语（简）", vr / "out" / "kana_terms_s.tsv", "假名 → 简体中文对应表。"),
            self._vocab_item("翻译术语库", "table", "words_ext", "扩展词表（大）", vr / "out" / "words_ext.tsv", "日语词典扩展词表（日文 → 读音/中文）。"),
            self._vocab_item("翻译术语库", "table", "tm", "翻译记忆 tm.tsv（大）", vr / "out" / "tm.tsv", "翻译记忆库（日文 → 中文句对），供翻译时参考。"),
            # ---- 日语纠错库
            self._vocab_item("日语纠错库（识别 / OCR）", "table", "asr_fix_all", "全局识别纠错", vr / "asr_fix_all.xlsx", "语音识别结果全局替换：错听/错字 → 正确写法；界面可直接增删改查，保存为带格式 xlsx。", editable_xlsx=True),
            self._vocab_item("日语纠错库（识别 / OCR）", "table", "asr_fixes", "ASR 纠错（带作用域）", L / "asr_fixes.tsv", "带 scope_type / scope_value 的识别纠错，只在对应作用域内生效。"),
            self._vocab_item("日语纠错库（识别 / OCR）", "table", "ocr_fix_global", "OCR 全局形近字纠错", vr / "ocr_fix_global.xlsx", "OCR 硬字幕识别的形近字 / 乱码修正：错听/错字 → 正确写法；界面可直接编辑。", editable_xlsx=True),
            self._vocab_item("日语纠错库（识别 / OCR）", "table", "ocr_fix_xlsx", "纠错表.xlsx", vr / "纠错表.xlsx", "表格形式的纠错表（xlsx）：界面只读预览，点击「打开当前文件」用系统表格软件编辑后重新加载。"),
            self._vocab_item("日语纠错库（识别 / OCR）", "table", "japan_dict", "日语词典 japan_dict.txt", vr / "japan_dict.txt", "日语词典（每行一条），供分词/纠错参考。"),
            # ---- NSFW 词库
            self._vocab_item("NSFW 词库（需开启 NSFW 模式）", "table", "nsfw_glossary", "NSFW 固定译法词库", R / "personal_hentai_glossary.tsv", "NSFW 固定译法 / 术语库（日文 → 推荐中文 → 语境备注）。🔒 仅当「生成字幕」页开启 NSFW 模式后才会加载。", nsfw=True),
            self._vocab_item("NSFW 词库（需开启 NSFW 模式）", "table", "nsfw_asr_fix", "NSFW ASR 错听修复", R / "hentai_asr_fix.tsv", "NSFW 专用成人词错听修复：错听文本<TAB>正确日文。🔒 仅开启 NSFW 模式后加载。", nsfw=True),
            self._vocab_item("NSFW 词库（需开启 NSFW 模式）", "table", "nsfw_domain_terms", "NSFW 术语（整句直译）", L / "domain_terms_hentai.tsv", "NSFW 域整句直译术语；表番模式绝不加载。🔒", nsfw=True),
            self._vocab_item("NSFW 词库（需开启 NSFW 模式）", "table", "nsfw_token_prefs", "NSFW 用词偏好", L / "domain_token_prefs_hentai.tsv", "NSFW 专用词对应与备注（日文 → 中文 → 备注）。🔒 仅开启 NSFW 模式后加载。", nsfw=True),
            self._vocab_item("NSFW 词库（需开启 NSFW 模式）", "table", "nsfw_titles", "NSFW 标题库", L / "nsfw_titles.tsv", "NSFW 作品标题 / 译名索引（中文名 ｜ 日文名 ｜ 英文名/罗马名），与主番剧标题库分开存放。🔒 仅开启 NSFW 模式后加载。", nsfw=True),
            self._vocab_item("NSFW 词库（需开启 NSFW 模式）", "text", "nsfw_style", "NSFW 翻译风格 hentai_style.md", R / "hentai_style.md", "NSFW 专用翻译风格规则（追加到翻译提示）。🔒 仅开启 NSFW 模式后加载。", nsfw=True),
            self._vocab_item("NSFW 词库（需开启 NSFW 模式）", "text", "nsfw_keywords", "NSFW 番名关键词 hentai_titles.txt", R / "hentai_titles.txt", "每行一个NSFW 番名 / 路径关键词，用于判定是否加载NSFW词库。🔒 公开发布版不内置具体作品名，可按需自行添加。", nsfw=True),
            # ---- 风格与语料
            self._vocab_item("翻译风格与语料", "text", "global_style", "全局翻译风格 global_style.md", S / "global_style.md", "所有片都会追加到翻译提示的全局风格规则。"),
            self._vocab_item("翻译风格与语料", "text", "lyrics_style", "歌词翻译规则 lyrics_style.md", S / "lyrics_style.md", "检测为 OP/ED/插曲歌词时使用的翻译规则。"),
            self._vocab_item("翻译风格与语料", "text", "tone_style", "轻口吻层 tone_style.md", S / "tone_style.md", "可选轻口吻风格层（SUBAUTO_TONE_STYLE=1 时启用）。"),
            self._vocab_item("翻译风格与语料", "table", "reference_pairs", "字幕组参考句对（大）", S / "reference_pairs.tsv", "从推荐字幕组沉淀的日→中参考句对，翻译时检索相似句作参考。"),
            # ---- 番名总表（TXT 统一库：搜索、文件名/文件夹自动匹配共用此索引）
            self._vocab_item("番名总表（统一库）", "table", "anime_titles", "番名总表（中文 ｜ 日文 ｜ 英文/罗马名）", T / "anime_titles.tsv", "由个人 TXT 番名总表统一去重生成；搜索、文件名与文件夹自动匹配、术语表定位共用这一份索引。"),
            # ---- 角色 / 系列术语库（Bangumi 官方角色名与专名）
            self._vocab_item("角色 / 系列术语库", "table", "series_terms", "角色 / 系列术语库（大）", vr / "characters" / "series_terms.tsv", "各番角色名与专有名词（series_id → 日文 / 中文 → 类型）。"),
        ]
        # ---- 番剧词库（每番 terms.xlsx / asr_fix.xlsx，GUI 直接编辑）
        series_items = []
        sroot = vr / "series"
        try:
            if sroot.is_dir():
                dirs = []
                for d in sorted(sroot.iterdir()):
                    if not d.is_dir() or d.name == "_dirs":
                        continue
                    if d.name == "_未识别":
                        for u in sorted(d.iterdir()):
                            if u.is_dir():
                                dirs.append((u, "未识别 · " + u.name.split("__")[0], str(u.relative_to(sroot))))
                    else:
                        dirs.append((d, d.name, d.name))
                for d, disp, rel in dirs:
                    tp, fp = d / "terms.xlsx", d / "asr_fix.xlsx"
                    sp = d / "sentences.xlsx"
                    if not tp.exists() and not fp.exists() and not sp.exists():
                        continue
                    for _kind, _path, _suffix, _desc in (
                        ("terms", tp, "术语", "列：日文原文 / 中文译名 / 错误译文 / 错听写法。写好日文原文+中文译名即为固定译名；错听写法多个用英文逗号。界面可直接增删改查，保存为带格式 xlsx。"),
                        ("asr_fix", fp, "识别纠错", "列：错听/错字 → 正确写法。长词优先；错听整词写成正确日文，保存后下次识别/重跑立即生效。界面可直接增删改查，保存为带格式 xlsx。"),
                        ("sentences", sp, "指定句子翻译", "列：日文原文 / 中文译文。人工指定句子或短语的翻译；整句命中直接采用，短语在翻译前直替换，优先于模型和普通术语；不参与 ASR 日文纠错。界面可直接增删改查并保存。"),
                    ):
                        _it = self._vocab_item(
                            "番剧词库（每番可直接编辑）", "table", "series::%s::%s" % (rel, _kind),
                            "%s · %s" % (disp, _suffix), _path, _desc, editable_xlsx=True)
                        _it["series_rel"] = rel
                        _it["series_name"] = disp
                        series_items.append(_it)
        except Exception:
            pass
        if series_items:
            try:
                at = next(i for i, it in enumerate(items) if it.get("group") == "翻译风格与语料")
            except StopIteration:
                at = len(items)
            items[at:at] = series_items

        cdir = self._vocab_custom_dir()
        try:
            for p in sorted(cdir.glob("*")):
                if p.is_file() and p.suffix.lower() in (".tsv", ".xlsx", ".txt", ".md"):
                    is_txt = p.suffix.lower() in (".txt", ".md")
                    items.append(self._vocab_item(
                        "自定义词表", "text" if is_txt else "table",
                        "custom::" + p.name, p.stem, p,
                        "自己新增的词表（init/vocab/custom/）。可自由增删改查；如需参与识别/翻译，把条目整理进上方对应的纠错库或术语库。",
                        editable_xlsx=(p.suffix.lower() == ".xlsx")))
        except Exception:
            pass
        if bool(GUI_PREFS.get("hide_txt_json", False)):
            items = [it for it in items
                     if Path(str(it.get("path") or "")).suffix.lower() not in (".txt", ".json")]
        return items

    def _build_glossary_page(self):
        page = self._make_page("glossary")
        self._vocab_items = {}
        self._vocab_full_catalog = []
        self._vocab_visible_series = list(GUI_PREFS.get("vocab_visible_series") or [])
        self._vocab_hidden_globals = set(GUI_PREFS.get("vocab_hidden_globals") or [])
        self._vocab_detected_series = None
        self._vocab_last_auto_series = None
        self._vocab_nav_map = []
        self._vocab_current = None
        self._vocab_all = []
        self._vocab_view = []
        self._vocab_headers = ["列1", "列2"]
        self._vocab_header_n = 0
        self._vocab_has_header = False
        self._vocab_comments = []
        self._vocab_bom = False
        self._vocab_editable = False
        self._vocab_dirty = False
        self._vocab_readonly_note = ""
        self._vocab_search_after = None
        self.vocab_tree = None

        wrap = tk.Frame(page, bg=C_BG)
        wrap.pack(fill="both", expand=True)

        left = tk.Frame(wrap, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1, width=248)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        lh = tk.Frame(left, bg=C_CARD)
        lh.pack(fill="x", padx=10, pady=(8, 4))
        tk.Label(lh, text="词表导航", bg=C_CARD, fg=C_TEXT, font=F(10, True)).pack(side="left")
        self._button(lh, "⟳", self._vocab_reload_catalog, kind="ghost", padx=6, pady=1).pack(side="right")
        selbar = tk.Frame(left, bg=C_SOFT, highlightbackground=C_BORDER, highlightthickness=1)
        selbar.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(selbar, text="当前番剧", bg=C_SOFT, fg=C_MUTED, font=F(8), anchor="w").pack(fill="x", padx=8, pady=(6, 0))
        self.vocab_cur_series_var = tk.StringVar(value="未加载视频 · 请手动选择")
        tk.Label(selbar, textvariable=self.vocab_cur_series_var, bg=C_SOFT, fg=C_TEXT,
                 font=F(9, True), anchor="w", justify="left", wraplength=208).pack(fill="x", padx=8, pady=(2, 4))
        self._button(selbar, "🔍 选择番剧 / 管理全局…", self._vocab_open_picker, kind="primary", padx=6, pady=4).pack(fill="x", padx=8, pady=(0, 4))
        tk.Label(selbar, text="番剧和全局词表都可单独显示/隐藏\n未加载视频时点上面搜索选择", bg=C_SOFT, fg=C_MUTED,
                 font=F(7), anchor="w", justify="left").pack(fill="x", padx=8, pady=(0, 6))
        navwrap = tk.Frame(left, bg=C_CARD)
        navwrap.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.vocab_nav = tk.Listbox(navwrap, bg=C_CARD, fg=C_TEXT, font=F(9), relief="flat", bd=0, highlightthickness=0,
                                    activestyle="none", selectbackground=C_ACCENT_SOFT, selectforeground=C_ACCENT,
                                    exportselection=False)
        navsb = ttk.Scrollbar(navwrap, orient="vertical", command=self.vocab_nav.yview)
        self.vocab_nav.configure(yscrollcommand=navsb.set)
        navsb.pack(side="right", fill="y")
        self.vocab_nav.pack(side="left", fill="both", expand=True)
        self.vocab_nav.bind("<<ListboxSelect>>", self._vocab_on_nav)

        right = tk.Frame(wrap, bg=C_BG)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))

        ih = tk.Frame(right, bg=C_BG)
        ih.pack(fill="x")
        self.vocab_title_var = tk.StringVar(value="")
        tk.Label(ih, textvariable=self.vocab_title_var, bg=C_BG, fg=C_TEXT, font=F(11, True)).pack(side="left")
        self.vocab_path_var = tk.StringVar(value="")
        tk.Label(ih, textvariable=self.vocab_path_var, bg=C_BG, fg=C_MUTED, font=F(8)).pack(side="right")
        self.vocab_desc_var = tk.StringVar(value="")
        tk.Label(right, textvariable=self.vocab_desc_var, bg=C_BG, fg=C_MUTED, font=F(8), justify="left", anchor="w").pack(fill="x", pady=(2, 6))

        bar = tk.Frame(right, bg=C_BG)
        bar.pack(fill="x", pady=(0, 6))
        tk.Label(bar, text="搜索", bg=C_BG, fg=C_MUTED, font=F(9)).pack(side="left")
        self.var_vocab_search = tk.StringVar()
        self.ent_vocab_search = tk.Entry(bar, textvariable=self.var_vocab_search, font=F(9), width=18, relief="solid", bd=1, highlightthickness=0)
        self.ent_vocab_search.pack(side="left", padx=(4, 8), ipady=3)
        self.ent_vocab_search.bind("<KeyRelease>", self._vocab_on_search)
        self._button(bar, "＋ 新增条目", self._vocab_add_row).pack(side="left", padx=(0, 4))
        self._button(bar, "✎ 编辑", self._vocab_edit_row).pack(side="left", padx=(0, 4))
        self._button(bar, "🗑 删除", self._vocab_del_row, kind="danger").pack(side="left", padx=(0, 4))
        self._button(bar, "💾 保存修改", self._vocab_save, kind="primary").pack(side="left", padx=(0, 4))
        self._button(bar, "重新加载", self._vocab_reload_file, kind="ghost").pack(side="left", padx=(0, 4))
        self._button(bar, "新建词表", self._vocab_new_table).pack(side="right")
        self._button(bar, "打开当前文件", self._vocab_open_file, kind="ghost").pack(side="right", padx=(0, 4))
        self._button(bar, "打开词表文件夹", self._vocab_open_folder, kind="ghost").pack(side="right", padx=(0, 4))

        self.vocab_table_wrap = tk.Frame(right, bg=C_BG)
        self.vocab_table_wrap.pack(fill="both", expand=True)

        self.vocab_text_wrap = tk.Frame(right, bg=C_BG)
        tw = tk.Frame(self.vocab_text_wrap, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        tw.pack(fill="both", expand=True)
        self.vocab_text = tk.Text(tw, wrap="word", font=(MONO_FONT, 9), bg=C_CARD, fg=C_TEXT, insertbackground=C_TEXT,
                                  relief="flat", bd=0, padx=10, pady=8, highlightthickness=0, undo=True)
        tsb = ttk.Scrollbar(tw, orient="vertical", command=self.vocab_text.yview)
        self.vocab_text.configure(yscrollcommand=tsb.set)
        tsb.pack(side="right", fill="y")
        self.vocab_text.pack(side="left", fill="both", expand=True)
        self.vocab_text.bind("<<Modified>>", self._vocab_text_modified)

        self.vocab_status_var = tk.StringVar(value="")
        tk.Label(right, textvariable=self.vocab_status_var, bg=C_BG, fg=C_MUTED, font=F(8), anchor="w", justify="left").pack(fill="x", pady=(4, 0))

        self._vocab_reload_catalog()

    def _vocab_series_meta(self):
        out = {}
        for it in getattr(self, "_vocab_full_catalog", []) or []:
            rel = it.get("series_rel")
            if rel and rel not in out:
                out[rel] = it.get("series_name") or rel
        return out

    def _vocab_current_video_probe(self):
        """取当前已加载视频/目标路径；目录则取其中第一个视频或构造探针文件以保留文件夹名。"""
        cand = []
        for attr in ("preview_video", "current_file"):
            p = getattr(self, attr, None)
            try:
                if isinstance(p, Path) and p.suffix.lower() in VIDEO_EXT:
                    cand.append(p)
            except Exception:
                pass
        try:
            raw = self.var_target.get().strip().strip('"')
        except Exception:
            raw = ""
        if raw:
            try:
                p = Path(raw)
                if p.suffix.lower() in VIDEO_EXT:
                    cand.append(p)
                elif p.is_dir():
                    vids = sorted((x for x in p.iterdir() if x.is_file() and x.suffix.lower() in VIDEO_EXT),
                                  key=lambda x: x.name.lower())
                    cand.append(vids[0] if vids else (p / "__vocab_probe__.mp4"))
            except Exception:
                pass
        try:
            lt = getattr(self, "last_target", None)
            if isinstance(lt, Path):
                if lt.suffix.lower() in VIDEO_EXT:
                    cand.append(lt)
                elif lt.is_dir():
                    vids = sorted((x for x in lt.iterdir() if x.is_file() and x.suffix.lower() in VIDEO_EXT),
                                  key=lambda x: x.name.lower())
                    cand.append(vids[0] if vids else (lt / "__vocab_probe__.mp4"))
        except Exception:
            pass
        return cand[0] if cand else None

    def _vocab_detect_current_series(self, probe):
        if not probe:
            return None
        try:
            vr = self._vocab_root()
            if str(vr) not in sys.path:
                sys.path.insert(0, str(vr))
            import series_terms as _ST
            entry, _cands, _how = _ST._find_entry(str(probe))
            if not entry:
                return None
            sroot = vr / "series"
            existing = {}
            try:
                if sroot.is_dir():
                    for d in sroot.iterdir():
                        if d.is_dir() and d.name not in ("_dirs", "_未识别"):
                            existing[d.name] = d.name
            except Exception:
                existing = {}
            rel = None
            for nm in (entry.get("canonical"), entry.get("id")):
                nm = str(nm or "").strip()
                if not nm:
                    continue
                if nm in existing:
                    rel = nm
                    break
                safe = _ST._safe(nm)
                if safe in existing:
                    rel = safe
                    break
            if rel is None:
                nm = str(entry.get("canonical") or entry.get("id") or "").strip()
                if not nm:
                    return None
                rel = _ST._safe(nm)
            folder = sroot / rel
            try:
                if not folder.exists() or not all((folder / fn).exists() for fn in ("terms.xlsx", "asr_fix.xlsx", "sentences.xlsx")):
                    _ST.ensure_vocab_files(folder, rel, fallback=bool(entry.get("_folder_fallback")))
            except Exception:
                pass
            return rel
        except Exception:
            return None

    def _vocab_save_prefs(self):
        try:
            GUI_PREFS["vocab_visible_series"] = list(self._vocab_visible_series)
            GUI_PREFS["vocab_hidden_globals"] = sorted(self._vocab_hidden_globals)
            cfg = read_config()
            g = cfg.setdefault("gui", {})
            g["vocab_visible_series"] = list(self._vocab_visible_series)
            g["vocab_hidden_globals"] = sorted(self._vocab_hidden_globals)
            save_config(cfg)
        except Exception:
            pass

    def _vocab_update_selector_summary(self):
        var = getattr(self, "vocab_cur_series_var", None)
        if var is None:
            return
        det = getattr(self, "_vocab_detected_series", None)
        meta = self._vocab_series_meta()
        if det:
            disp = meta.get(det, det)
            vis = det in (self._vocab_visible_series or [])
            txt = i18("当前番剧：") + disp + ("" if vis else i18("（已隐藏）"))
        else:
            vis = [x for x in (self._vocab_visible_series or []) if x]
            if vis:
                txt = i18("未加载视频 · 已选：") + meta.get(vis[0], vis[0])
                if len(vis) > 1:
                    txt += i18(" 等 %d 部").replace("%d", str(len(vis)))
            else:
                txt = i18("未加载视频 · 请手动选择")
        try:
            var.set(txt[:90])
        except Exception:
            pass

    def _vocab_sync_current_series(self):
        probe = self._vocab_current_video_probe()
        pkey = str(probe) if probe else ""
        if getattr(self, "_vocab_probe_key", None) != pkey:
            self._vocab_probe_key = pkey
            self._vocab_detected_series = self._vocab_detect_current_series(probe) if probe else None
        rel = getattr(self, "_vocab_detected_series", None)
        if rel and rel != getattr(self, "_vocab_last_auto_series", None):
            if rel not in self._vocab_visible_series:
                self._vocab_visible_series.append(rel)
            self._vocab_last_auto_series = rel
            self._vocab_save_prefs()
        self._vocab_update_selector_summary()

    def _vocab_on_page_shown(self):
        if not getattr(self, "vocab_nav", None):
            return
        try:
            if not self.vocab_nav.winfo_exists():
                return
        except Exception:
            return
        probe = self._vocab_current_video_probe()
        if str(probe or "") != str(getattr(self, "_vocab_probe_key", "") or ""):
            self._vocab_probe_key = None
            self._vocab_reload_catalog()
        else:
            self._vocab_update_selector_summary()

    def _vocab_load_series_now(self):
        """加载视频后若正在看词库页，立即同步当前番剧。"""
        try:
            self._vocab_probe_key = None
            self._vocab_detected_series = None
            if getattr(self, "_current_page", None) == "glossary" and getattr(self, "vocab_nav", None) is not None:
                self._vocab_reload_catalog()
        except Exception:
            pass

    def _vocab_set_iid_visible(self, iid: str, show: bool):
        if iid.startswith("s::"):
            rel = iid[3:]
            if show:
                if rel not in self._vocab_visible_series:
                    self._vocab_visible_series.append(rel)
            else:
                self._vocab_visible_series = [x for x in self._vocab_visible_series if x != rel]
        elif iid.startswith("g::"):
            key = iid[3:]
            if show:
                self._vocab_hidden_globals.discard(key)
            else:
                self._vocab_hidden_globals.add(key)

    def _vocab_open_picker(self):
        win_old = getattr(self, "_vocab_picker_win", None)
        if win_old is not None:
            try:
                if win_old.winfo_exists():
                    win_old.lift()
                    win_old.focus_set()
                    return
            except Exception:
                self._vocab_picker_win = None
        if getattr(self, "_vocab_dirty", False):
            ans = messagebox.askyesnocancel("术语库", "当前词表有未保存的修改，是否保存后再打开选择器？\n「是」保存并继续 · 「否」放弃修改 · 「取消」留在当前词表")
            if ans is None:
                return
            if ans and not self._vocab_save():
                return
            self._vocab_dirty = False
        self._vocab_reload_catalog()
        full = list(getattr(self, "_vocab_full_catalog", []) or [])
        top = tk.Toplevel(self)
        self._vocab_picker_win = top
        top.title("选择显示的番剧 / 全局词表")
        top.configure(bg=C_CARD)
        top.transient(self)
        top.grab_set()
        def close():
            try:
                top.grab_release()
            except Exception:
                pass
            self._vocab_picker_win = None
            top.destroy()
        top.protocol("WM_DELETE_WINDOW", close)
        body = tk.Frame(top, bg=C_CARD)
        body.pack(fill="both", expand=True, padx=14, pady=12)
        tk.Label(body, text="搜索番名 / 全局词表名；点任意一行任意位置即可切换显示/隐藏（Ctrl / Shift 可多选后批量操作）。加载视频后会自动显示当前番剧（★）。",
                 bg=C_CARD, fg=C_MUTED, font=F(9), anchor="w", justify="left").pack(fill="x")
        sv = tk.StringVar()
        ent = tk.Entry(body, textvariable=sv, font=F(10), relief="solid", bd=1, highlightthickness=0)
        ent.pack(fill="x", pady=(6, 8), ipady=4)
        lw = tk.Frame(body, bg=C_CARD)
        lw.pack(fill="both", expand=True)
        cols = ("state", "kind", "name")
        try:
            tstyle = ttk.Style(top)
            tstyle.configure("VocabPicker.Treeview", font=F(10), rowheight=36)
            tstyle.configure("VocabPicker.Treeview.Heading", font=F(10))
        except Exception:
            pass
        tv = ttk.Treeview(lw, columns=cols, show="headings", selectmode="extended", height=20,
                          style="VocabPicker.Treeview")
        tv.heading("state", text="")
        tv.heading("kind", text="类别")
        tv.heading("name", text="番剧 / 全局词表")
        tv.column("state", width=52, minwidth=46, anchor="center", stretch=False)
        tv.column("kind", width=190, minwidth=140, anchor="w", stretch=False)
        tv.column("name", width=600, minwidth=300, anchor="w", stretch=True)
        vsb = ttk.Scrollbar(lw, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        tv.pack(side="left", fill="both", expand=True)
        status_var = tk.StringVar()
        def refresh(preserve=None, select_current=False):
            old_sel = list(preserve) if preserve is not None else list(tv.selection())
            try:
                tv.delete(*tv.get_children())
            except Exception:
                pass
            q = sv.get().strip().lower()
            series = []
            seen = set()
            for it in full:
                rel = it.get("series_rel")
                if rel and rel not in seen:
                    seen.add(rel)
                    series.append((rel, it.get("series_name") or rel))
            series.sort(key=lambda x: x[0].casefold())
            n_series = 0
            for rel, disp in series:
                if q and q not in disp.lower() and q not in rel.lower():
                    continue
                vis = rel in self._vocab_visible_series
                star = "★ " if rel == getattr(self, "_vocab_detected_series", None) else ""
                try:
                    tv.insert("", "end", iid="s::" + rel,
                              values=("☑" if vis else "☐", "番剧词库", star + disp))
                    n_series += 1
                except Exception:
                    pass
            n_global = 0
            for it in full:
                key = str(it.get("key") or "")
                if key.startswith("series::"):
                    continue
                if q and q not in str(it.get("label") or "").lower() and q not in str(it.get("group") or "").lower() and q not in key.lower():
                    continue
                vis = key not in self._vocab_hidden_globals
                try:
                    tv.insert("", "end", iid="g::" + key,
                              values=("☑" if vis else "☐", "全局 · " + str(it.get("group") or ""), it.get("label") or key))
                    n_global += 1
                except Exception:
                    pass
            keep = []
            for iid in old_sel:
                if tv.exists(iid):
                    keep.append(iid)
            if keep:
                tv.selection_set(keep)
                tv.see(keep[0])
            elif select_current and getattr(self, "_vocab_detected_series", None):
                ciid = "s::" + self._vocab_detected_series
                if tv.exists(ciid):
                    tv.selection_set(ciid)
                    tv.see(ciid)
            status_var.set("搜索到 %d 项（番剧 %d 部，全局词表 %d 项）" % (n_series + n_global, n_series, n_global))
        def apply_one(iid, show):
            self._vocab_set_iid_visible(iid, show)
        def apply_selected(show):
            sel = list(tv.selection())
            if not sel:
                messagebox.showinfo("词库显示", "请先在列表中选择一项或多项（Ctrl / Shift 可多选）。", parent=top)
                return
            for iid in sel:
                apply_one(iid, show)
            self._vocab_save_prefs()
            self._vocab_reload_catalog()
            refresh(preserve=sel)
        def toggle_row(_e=None):
            iid = tv.identify_row(_e.y) if _e is not None else ""
            if _e is not None:
                try:
                    region = tv.identify_region(_e.x, _e.y)
                    if region not in ("cell", "tree"):
                        return "break"
                except Exception:
                    pass
            if not iid and _e is not None:
                iid = tv.focus()
            if not iid:
                return "break"
            # 单击整行任意位置切换该行显示/隐藏（不再要求精准点小勾选框或双击）
            if iid.startswith("s::"):
                cur_vis = iid[3:] in self._vocab_visible_series
            elif iid.startswith("g::"):
                cur_vis = iid[3:] not in self._vocab_hidden_globals
            else:
                cur_vis = False
            apply_one(iid, not cur_vis)
            self._vocab_save_prefs()
            self._vocab_reload_catalog()
            refresh()
            return "break"
        def show_current_only():
            det = getattr(self, "_vocab_detected_series", None)
            if not det:
                messagebox.showinfo("词库显示", "当前没有检测到加载视频的番名；请先加载视频，或在列表里手动选择。", parent=top)
                return
            self._vocab_visible_series = [det]
            self._vocab_save_prefs()
            self._vocab_reload_catalog()
            refresh(preserve=["s::" + det])
        ent.bind("<KeyRelease>", lambda _e: refresh())
        tv.bind("<ButtonRelease-1>", toggle_row)
        tv.bind("<Return>", toggle_row)
        top.bind("<Escape>", lambda _e: close())
        bar = tk.Frame(body, bg=C_CARD)
        bar.pack(fill="x", pady=(8, 0))
        self._button(bar, "显示选中", lambda: apply_selected(True), kind="primary").pack(side="left")
        self._button(bar, "隐藏选中", lambda: apply_selected(False)).pack(side="left", padx=(6, 0))
        self._button(bar, "仅显示当前番剧", show_current_only, kind="ghost").pack(side="left", padx=(6, 0))
        hide_var = tk.BooleanVar(value=bool(GUI_PREFS.get("hide_txt_json", False)))
        def toggle_hide_txt_json():
            on = bool(hide_var.get())
            GUI_PREFS["hide_txt_json"] = on
            try:
                cfg = read_config()
                cfg.setdefault("gui", {})["hide_txt_json"] = on
                save_config(cfg)
            except Exception:
                pass
            if hasattr(self, "var_hide_txt_json"):
                try:
                    self.var_hide_txt_json.set(on)
                except Exception:
                    pass
            self._vocab_reload_catalog()
            refresh()
        NiceCheck(bar, text="不显示 TXT / JSON（不再生成）", variable=hide_var,
                  command=toggle_hide_txt_json, bg=C_CARD, activebackground=C_CARD, fg=C_TEXT,
                  selectcolor=C_ACCENT, font=F(9), anchor="w", cursor="hand2").pack(side="left", padx=(12, 0))
        self._button(bar, "关闭", close, kind="ghost").pack(side="right")
        tk.Label(body, textvariable=status_var, bg=C_CARD, fg=C_MUTED, font=F(8), anchor="w").pack(fill="x", pady=(6, 0))
        self._center_toplevel(top, width=960, height=720, min_w=760, min_h=560)
        refresh(select_current=True)
        ent.focus_set()

    def _vocab_reload_catalog(self, select_key: str | None = None):
        if not hasattr(self, "vocab_nav") or not self.vocab_nav.winfo_exists():
            return
        cur = select_key or getattr(self, "_vocab_current", None)
        self._vocab_sync_current_series()
        _full_items = self._vocab_catalog()
        if not self._nsfw_on():
            _full_items = [it for it in _full_items if not it.get("nsfw")]
        self._vocab_full_catalog = list(_full_items)
        vis = set(getattr(self, "_vocab_visible_series", []) or [])
        hidden = set(getattr(self, "_vocab_hidden_globals", set()) or set())
        _all_items = []
        for it in _full_items:
            key = str(it.get("key") or "")
            if key.startswith("series::"):
                if it.get("series_rel") in vis:
                    _all_items.append(it)
            elif key not in hidden:
                _all_items.append(it)
        self._vocab_items = {it["key"]: it for it in _all_items}
        self._vocab_update_selector_summary()
        if not self._vocab_items:
            self._vocab_current = None
            self._vocab_nav_map = []
            lb = self.vocab_nav
            lb.delete(0, "end")
            lb.insert("end", "")
            lb.insert("end", "（当前没有显示任何词表）")
            lb.insert("end", "点上方「选择番剧 / 管理全局…」")
            self.vocab_title_var.set("词表导航")
            self.vocab_path_var.set("")
            self.vocab_desc_var.set("未显示任何词表。点击左侧上方按钮搜索并选择要显示的番剧或全局词表。")
            self._vocab_show_text("当前没有显示任何词表。\n\n点击左侧「🔍 选择番剧 / 管理全局…」搜索并显示。", editable=False)
            self.vocab_status_var.set("未显示词表")
            return
        if cur and cur not in self._vocab_items:
            cur = None
            self._vocab_current = None
        self._vocab_nav_map = []
        lb = self.vocab_nav
        lb.delete(0, "end")
        last_group = None
        target_idx = None
        for it in self._vocab_items.values():
            if it["group"] != last_group:
                last_group = it["group"]
                lb.insert("end", "")
                lb.insert("end", "▸ " + it["group"])
                self._vocab_nav_map.extend([None, None])
                try:
                    gi = lb.size() - 1
                    lb.itemconfigure(gi, fg=C_MUTED)
                except Exception:
                    pass
            if cur is None and target_idx is None:
                target_idx = lb.size()
            mark = " 🔒" if it.get("nsfw") else ""
            lb.insert("end", "    " + it["label"] + mark)
            self._vocab_nav_map.append(it["key"])
            if cur == it["key"]:
                target_idx = lb.size() - 1
        if target_idx is not None and target_idx < lb.size():
            lb.selection_clear(0, "end")
            lb.selection_set(target_idx)
            lb.activate(target_idx)
            lb.see(target_idx)
            key = self._vocab_nav_map[target_idx]
            if key and key != getattr(self, "_vocab_current", None):
                self._vocab_open_key(key)

    def _vocab_restore_nav_selection(self):
        lb = getattr(self, "vocab_nav", None)
        if lb is None or not lb.winfo_exists():
            return
        cur = getattr(self, "_vocab_current", None)
        try:
            lb.selection_clear(0, "end")
            for i, k in enumerate(self._vocab_nav_map):
                if k == cur:
                    lb.selection_set(i)
                    lb.activate(i)
                    lb.see(i)
                    break
        except Exception:
            pass

    def _vocab_on_nav(self, _event=None):
        lb = self.vocab_nav
        sel = lb.curselection()
        if not sel:
            return
        idx = sel[0]
        key = self._vocab_nav_map[idx] if idx < len(self._vocab_nav_map) else None
        if not key:
            self._vocab_restore_nav_selection()
            return
        if key == getattr(self, "_vocab_current", None):
            return
        if getattr(self, "_vocab_dirty", False):
            ans = messagebox.askyesnocancel("术语库", "当前词表有未保存的修改，是否保存后再切换？\n「是」保存并切换 · 「否」放弃修改 · 「取消」留在当前词表")
            if ans is None:
                self._vocab_restore_nav_selection()
                return
            if ans and not self._vocab_save():
                self._vocab_restore_nav_selection()
                return
            self._vocab_dirty = False
        self._vocab_open_key(key)

    def _vocab_open_key(self, key: str):
        item = self._vocab_items.get(key)
        if not item:
            return
        self._vocab_current = key
        path: Path = item["path"]
        try:
            rel = str(path.relative_to(BASE))
        except Exception:
            rel = str(path)
        self.vocab_title_var.set(("🔒 " if item.get("nsfw") else "") + item["label"])
        self.vocab_path_var.set(rel)
        self.vocab_desc_var.set(item["desc"])
        try:
            self.var_vocab_search.set("")
        except Exception:
            pass
        self._vocab_dirty = False
        self._vocab_readonly_note = ""
        self._vocab_is_big = False
        self._vocab_full_path = None
        self._vocab_full_total = 0
        suffix = path.suffix.lower()
        if not path.exists():
            self._vocab_set_dirty(False)
            self._vocab_show_text("", editable=False, note=f"文件不存在：{rel}\n\n点击「打开词表文件夹」查看词库目录，或用「新建词表」创建自定义词表。")
            self.vocab_status_var.set(f"文件不存在：{rel}")
            return
        if suffix in (".tsv", ".csv"):
            self._vocab_load_table(item, path)
        elif suffix == ".xlsx":
            self._vocab_load_table(item, path)
            if getattr(self, "_vocab_editable", False):
                self._vocab_readonly_note = ""
                self.vocab_status_var.set("xlsx 表格：可直接双击编辑 / 新增 / 删除，点「保存修改」写回（保留居中与自适应列宽格式）")
            else:
                self.vocab_status_var.set("xlsx 表格（只读预览）：可用「打开当前文件」在 Excel / WPS 中编辑后重新加载")
        elif suffix == ".py":
            self._vocab_set_dirty(False)
            try:
                txt = path.read_text(encoding="utf-8-sig", errors="replace")
            except Exception as e:
                txt = "[读取失败] %s" % e
            self._vocab_show_text(txt, editable=False, note="代码文件（只读预览）：如需修改请用「打开当前文件」在编辑器中打开。")
            self.vocab_status_var.set("代码文件（只读预览）")
        else:
            size = path.stat().st_size
            editable = size <= 2_000_000
            try:
                txt = path.read_text(encoding="utf-8-sig", errors="replace")
            except Exception as e:
                txt = "[读取失败] %s" % e
            note = "" if editable else "文件较大（%.1f MB），已切换为只读预览。" % (size / 1048576.0)
            self._vocab_show_text(txt, editable=editable, note=note)
            self._vocab_editable = editable
            self.vocab_status_var.set((note + "  " if note else "") + "文本文件：可直接编辑后点击「保存修改」" if editable else note)

    def _vocab_show_text(self, txt: str, editable: bool, note: str = ""):
        self._vocab_editable = editable
        self._vocab_readonly_note = note
        try:
            self.vocab_table_wrap.pack_forget()
        except Exception:
            pass
        self.vocab_text_wrap.pack(fill="both", expand=True)
        t = self.vocab_text
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("1.0", txt)
        try:
            t.edit_modified(False)
            t.edit_reset()
        except Exception:
            pass
        t.configure(state="normal" if editable else "disabled")

    def _vocab_read_xlsx_file(self, path: Path, max_rows: int | None = None) -> dict:
        """用标准库 zipfile + XML 读取 xlsx 第一个工作表，返回与 _vocab_read_tsv_file 相同结构。"""
        import zipfile, xml.etree.ElementTree as ET
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        shared = []
        raw_rows = []
        with zipfile.ZipFile(path, "r") as z:
            names = set(z.namelist())
            if "xl/sharedStrings.xml" in names:
                sroot = ET.fromstring(z.read("xl/sharedStrings.xml"))
                for si in sroot.findall(ns + "si"):
                    shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
            sheets = [n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
            sheets.sort(key=lambda n: int(re.search(r"sheet(\d+)", n).group(1)))
            if sheets:
                root = ET.fromstring(z.read(sheets[0]))
                for row in root.iter(ns + "row"):
                    vals = {}
                    for c in row.findall(ns + "c"):
                        ref = c.get("r", "")
                        m = re.match(r"([A-Z]+)", ref)
                        if not m:
                            continue
                        col = 0
                        for ch in m.group(1):
                            col = col * 26 + (ord(ch) - 64)
                        col -= 1
                        ctype = c.get("t", "")
                        if ctype == "inlineStr":
                            val = "".join(x.text or "" for x in c.iter(ns + "t"))
                        else:
                            v = c.find(ns + "v")
                            if v is None:
                                val = ""
                            elif ctype == "s":
                                try:
                                    val = shared[int(v.text)]
                                except Exception:
                                    val = ""
                            elif ctype == "b":
                                val = "TRUE" if (v.text or "") == "1" else "FALSE"
                            else:
                                val = v.text or ""
                        vals[col] = (val or "").replace("\r", " ").replace("\n", " ")
                    if not vals:
                        continue
                    width = max(vals) + 1
                    cells = [vals.get(i, "") for i in range(width)]
                    if any(str(x).strip() for x in cells):
                        raw_rows.append(cells)
                    if max_rows is not None and len(raw_rows) >= max_rows:
                        break
        maxw = 1
        for r in raw_rows:
            maxw = max(maxw, len(r))
        raw_rows = [list(r) + [""] * (maxw - len(r)) for r in raw_rows]
        header = []
        rows = raw_rows
        if raw_rows and self._vocab_header_like(raw_rows[0]):
            header = raw_rows[0]
            rows = raw_rows[1:]
        return {"comments": [], "bom": False, "header": header, "rows": rows}

    def _vocab_load_table(self, item: dict, path: Path):
        size = path.stat().st_size
        big = size > 2_000_000
        is_xlsx = path.suffix.lower() == ".xlsx"
        if is_xlsx:
            info = self._vocab_read_xlsx_file(path, max_rows=800 if big else None)
        else:
            info = self._vocab_read_tsv_file(path, max_rows=800 if big else None)
        self._vocab_comments = info["comments"]
        self._vocab_bom = info["bom"]
        header = info["header"]
        rows = info["rows"]
        maxw = 2
        if header:
            maxw = max(maxw, len(header))
        for r in rows:
            if len(r) > maxw:
                maxw = len(r)
        if header:
            self._vocab_has_header = True
            self._vocab_header_n = len(header)
            self._vocab_headers = list(header) + ["列%d" % (i + 1) for i in range(len(header), maxw)]
        else:
            self._vocab_has_header = False
            self._vocab_header_n = 0
            self._vocab_headers = ["列%d" % (i + 1) for i in range(maxw)]
        self._vocab_all = [list(r) + [""] * (maxw - len(r)) for r in rows]
        self._vocab_editable = (not big) and ((not is_xlsx) or bool(item.get("editable_xlsx")))
        self._vocab_is_big = bool(big) and (not is_xlsx)
        self._vocab_full_path = path if (big and not is_xlsx) else None
        self._vocab_full_total = len(self._vocab_all)
        if is_xlsx and not self._vocab_editable:
            note = "xlsx 表格（只读预览）：可用「打开当前文件」在 Excel / WPS 中编辑后保存，再点「重新加载」。"
            if big:
                note = "文件较大（%.1f MB），只读预览前 %d 行；" % (size / 1048576.0, len(self._vocab_all)) + note
            self._vocab_readonly_note = note
        elif big:
            # 大文件：界面只载入前 800 行做预览，搜索时流式扫描全文件（不再只搜前 800 行）
            self._vocab_full_total = self._vocab_count_rows(path, self._vocab_has_header)
            self._vocab_readonly_note = ("文件较大（%.1f MB，共 %d 行），预览前 %d 行、只读；搜索会检索全文件。修改请用「打开当前文件」在外部编辑器编辑。" % (size / 1048576.0, self._vocab_full_total, len(self._vocab_all)))
        else:
            self._vocab_readonly_note = ""
        self._vocab_dirty = False
        self._vocab_show_table()

    def _vocab_count_rows(self, path: Path, has_header: bool) -> int:
        """统计 TSV 数据行数（跳过开头注释、空行、表头），不建列表，供大文件搜索显示总数。"""
        n = 0
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                started = not has_header
                for ln in f:
                    if not ln.strip():
                        continue
                    if not started:
                        if ln.startswith("#"):
                            continue
                        started = True          # 第一行数据 = 表头，跳过
                        continue
                    n += 1
        except Exception:
            return n
        return n

    def _vocab_full_search(self, path: Path, has_header: bool, q_terms: list, ncols: int, limit: int):
        """大文件全量检索：逐行流式扫描全文件，返回 (匹配总数, 前 limit 行)。
        先按原串匹配；未命中时按归一化文本匹配（全半角/大小写/空格/标点差异都能命中）。"""
        total = 0
        shown = []
        q_norms = [vocab_norm_text(t) for t in q_terms]
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                started = not has_header
                for ln in f:
                    if not ln.strip():
                        continue
                    if not started:
                        if ln.startswith("#"):
                            continue
                        started = True
                        continue
                    cells = ln.rstrip("\r\n").split("\t")
                    low = [c.lower() for c in cells]
                    ok = all(any(t in c for c in low) for t in q_terms) if q_terms else True
                    if not ok and q_terms:
                        norm_cells = [vocab_norm_text(c) for c in cells]
                        ok = all(qn and any(qn in x for x in norm_cells) for qn in q_norms)
                    if not ok:
                        continue
                    total += 1
                    if len(shown) < limit:
                        row = list(cells)
                        if len(row) < ncols:
                            row += [""] * (ncols - len(row))
                        shown.append(row)
        except Exception:
            pass
        return total, shown

    def _vocab_show_table(self):
        try:
            self.vocab_text_wrap.pack_forget()
        except Exception:
            pass
        for ch in list(self.vocab_table_wrap.winfo_children()):
            try:
                ch.destroy()
            except Exception:
                pass
        heads = self._vocab_headers
        cols = ["c%d" % i for i in range(len(heads))]
        box = tk.Frame(self.vocab_table_wrap, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        box.pack(fill="both", expand=True)
        tv = ttk.Treeview(box, columns=cols, show="headings", height=16, selectmode="extended")
        for i, (c, h) in enumerate(zip(cols, heads)):
            tv.heading(c, text=h)
            w = 200 if i == 0 else (130 if len(str(h)) <= 6 else 180)
            tv.column(c, width=w, minwidth=60, anchor="w", stretch=(len(heads) <= 4))
        ys = ttk.Scrollbar(box, orient="vertical", command=tv.yview)
        xs = ttk.Scrollbar(box, orient="horizontal", command=tv.xview)
        tv.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        tv.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        tv.bind("<Double-Button-1>", lambda e: self._vocab_edit_row())
        tv.bind("<Delete>", lambda e: self._vocab_del_row())
        tv.bind("<Configure>", lambda e: self._vocab_schedule_autofit(), add="+")
        self.vocab_tree = tv
        self._vocab_tree_cols = cols
        self.vocab_table_wrap.pack(fill="both", expand=True)
        self._vocab_render()

    def _vocab_schedule_autofit(self):
        """表格/窗口尺寸变化后稍等布局稳定再自动适配列宽（防抖，不卡顿）。"""
        try:
            job = getattr(self, "_vocab_fit_job", None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
            self._vocab_fit_job = self.after(120, self._vocab_autofit_columns)
        except Exception:
            self._vocab_fit_job = None

    def _vocab_autofit_columns(self):
        """表格预览列宽自适应：按表头 + 当前显示行内容测宽，再整体缩放填满表格可视宽度，
        不用每次手动拖列宽，也不出现横向滚动条。"""
        self._vocab_fit_job = None
        tv = getattr(self, "vocab_tree", None)
        cols = getattr(self, "_vocab_tree_cols", None)
        heads = getattr(self, "_vocab_headers", None) or []
        if tv is None or not cols or not tv.winfo_exists():
            return
        try:
            vis_w = tv.winfo_width()
            if vis_w < 120:
                return
            try:
                fnt = tkfont.Font(font=F(9))
            except Exception:
                fnt = tkfont.nametofont("TkDefaultFont")
            iids = tv.get_children()
            sample = iids[:300]
            base = []
            for ci, c in enumerate(cols):
                h = str(heads[ci]) if ci < len(heads) else ""
                try:
                    w = fnt.measure(h) + 28
                except Exception:
                    w = 90
                for iid in sample:
                    try:
                        vals = tv.item(iid, "values")
                        txt = str(vals[ci]) if ci < len(vals) else ""
                    except Exception:
                        txt = ""
                    if txt:
                        try:
                            w = max(w, fnt.measure(txt) + 20)
                        except Exception:
                            pass
                base.append(min(520, max(64, w)))
            tot = sum(base) or 1
            avail = max(160, vis_w - 3)
            scale = avail / float(tot)
            # 内容很窄时允许适度拉伸铺满；内容很宽时按比例压缩到可视宽度，不出横向滚动条
            scale = max(0.35, min(2.2, scale))
            final = [max(56, int(round(b * scale))) for b in base]
            diff = avail - sum(final)
            if diff:
                k = max(range(len(final)), key=lambda j: final[j])
                final[k] = max(56, final[k] + diff)
            for c, w in zip(cols, final):
                try:
                    tv.column(c, width=w, minwidth=48, stretch=True)
                except Exception:
                    pass
        except Exception:
            pass

    def _vocab_cell(self, row, k) -> str:
        try:
            v = str(row[k])
        except Exception:
            v = ""
        v = v.replace("\t", " ").replace("\r", " ").replace("\n", " ")
        return v if len(v) <= 200 else v[:197] + "..."

    def _vocab_render(self):
        tv = getattr(self, "vocab_tree", None)
        if tv is None or not tv.winfo_exists():
            return
        try:
            tv.delete(*tv.get_children())
        except Exception:
            pass
        q = ""
        try:
            q = self.var_vocab_search.get().strip().lower()
        except Exception:
            pass
        lim = 800
        cols = self._vocab_tree_cols
        q_raw = ""
        try:
            q_raw = self.var_vocab_search.get().strip()
        except Exception:
            pass
        q_terms = [t for t in q.lower().split() if t]
        is_big = bool(getattr(self, "_vocab_is_big", False))
        full_path = getattr(self, "_vocab_full_path", None)
        if is_big and q_terms and full_path is not None:
            # 大文件：搜索走全文件流式扫描，不局限于已载入的前 800 行
            ncols = len(cols)
            total_match, rows = self._vocab_full_search(full_path, getattr(self, "_vocab_has_header", True), q_terms, ncols, lim)
            self._vocab_full_total = total_match
            self._vocab_view = []
            for j, row in enumerate(rows):
                vals = [self._vocab_cell(row, k) for k in range(ncols)]
                try:
                    tv.insert("", "end", iid="s%d" % j, values=vals)
                except Exception:
                    pass
            total = getattr(self, "_vocab_full_total", 0)
            msg = "搜索「%s」匹配 %d 行（全文件共 %d 行，已全量检索）" % (q_raw, total_match, total)
            if total_match > lim:
                msg += "，当前只显示前 %d 行" % lim
            if getattr(self, "_vocab_readonly_note", ""):
                msg = self._vocab_readonly_note + ("  |  " + msg if msg else "")
            if getattr(self, "_vocab_dirty", False):
                msg += "   ● 有未保存修改"
            self.vocab_status_var.set(msg)
            self._vocab_schedule_autofit()
            return
        view = []
        q_norms = [vocab_norm_text(t) for t in q_terms]
        for i, row in enumerate(self._vocab_all):
            if q_terms:
                low = [str(c).lower() for c in row]
                ok = all(any(t in c for c in low) for t in q_terms)
                if not ok:
                    norm_cells = [vocab_norm_text(c) for c in row]
                    ok = all(qn and any(qn in x for x in norm_cells) for qn in q_norms)
                if not ok:
                    continue
            view.append(i)
            if len(view) > lim:
                break
        shown = view[:lim]
        self._vocab_view = shown
        for i in shown:
            vals = [self._vocab_cell(self._vocab_all[i], k) for k in range(len(cols))]
            try:
                tv.insert("", "end", iid=str(i), values=vals)
            except Exception:
                pass
        total = getattr(self, "_vocab_full_total", len(self._vocab_all)) if is_big else len(self._vocab_all)
        if q_terms:
            msg = (i18("搜索「%s」匹配 %d%s 行（共 %d 行）") % (q_raw, len(view), "+" if len(view) > lim else "", total))
        else:
            msg = i18("共 %d 行") % total
            if is_big:
                msg += i18("（预览前 %d 行，输入关键词可检索全文件）") % len(self._vocab_all)
        if len(view) > lim:
            msg += i18("，当前只显示前 %d 行") % lim
        if getattr(self, "_vocab_readonly_note", ""):
            msg = self._vocab_readonly_note + ("  |  " + msg if msg else "")
        if getattr(self, "_vocab_dirty", False):
            msg += "   ● 有未保存修改"
        self.vocab_status_var.set(msg)
        self._vocab_schedule_autofit()

    def _vocab_set_dirty(self, flag: bool):
        self._vocab_dirty = bool(flag)

    def _vocab_text_modified(self, _event=None):
        t = self.vocab_text
        try:
            if not t.edit_modified():
                return
            t.edit_modified(False)
        except Exception:
            return
        if getattr(self, "_vocab_editable", False):
            self._vocab_set_dirty(True)
            self.vocab_status_var.set("● 有未保存修改（点击「保存修改」写回文件，自动备份原文件）")

    def _vocab_on_search(self, _event=None):
        if self.vocab_table_wrap.winfo_ismapped():
            if getattr(self, "_vocab_search_after", None):
                try:
                    self.after_cancel(self._vocab_search_after)
                except Exception:
                    pass
            self._vocab_search_after = self.after(220, self._vocab_render)

    def _vocab_selected_indices(self) -> list[int]:
        tv = getattr(self, "vocab_tree", None)
        if tv is None or not tv.winfo_exists():
            return []
        out = []
        try:
            for iid in tv.selection():
                if str(iid).isdigit():
                    out.append(int(iid))
        except Exception:
            pass
        return out

    def _vocab_guard_editable(self) -> bool:
        if not getattr(self, "_vocab_editable", False):
            messagebox.showinfo("术语库", "当前视图为只读预览（文件较大、二进制表格或代码文件）。\n请用「打开当前文件」在外部软件中编辑，或切换到其他可编辑词表。")
            return False
        if getattr(self, "_vocab_current", None) is None:
            return False
        return True

    def _vocab_prompt(self, title: str, label: str, initial: str = "") -> str | None:
        top = tk.Toplevel(self)
        top.title(title)
        top.configure(bg=C_CARD)
        top.transient(self)
        top.resizable(False, False)
        top.grab_set()
        res = {"v": None}
        body = tk.Frame(top, bg=C_CARD)
        body.pack(fill="both", expand=True, padx=16, pady=14)
        tk.Label(body, text=label, bg=C_CARD, fg=C_MUTED, font=F(9), anchor="w").pack(fill="x")
        var = tk.StringVar(value=initial)
        ent = tk.Entry(body, textvariable=var, font=F(10), width=46, relief="solid", bd=1, highlightthickness=0)
        ent.pack(fill="x", pady=(4, 10), ipady=4)
        btns = tk.Frame(body, bg=C_CARD)
        btns.pack(fill="x")
        def ok(_e=None):
            res["v"] = var.get().strip()
            top.destroy()
        def cancel(_e=None):
            res["v"] = None
            top.destroy()
        self._button(btns, "确定", ok, kind="primary").pack(side="right")
        self._button(btns, "取消", cancel).pack(side="right", padx=(0, 6))
        top.bind("<Escape>", cancel)
        top.bind("<Return>", ok)
        self._center_toplevel(top, min_w=360, min_h=150)
        ent.focus_set()
        ent.select_range(0, "end")
        self.wait_window(top)
        return res["v"]

    def _vocab_row_dialog(self, title: str, values=None):
        heads = self._vocab_headers
        top = tk.Toplevel(self)
        top.title(title)
        top.configure(bg=C_CARD)
        top.transient(self)
        top.grab_set()
        res = {"v": None}
        body = tk.Frame(top, bg=C_CARD)
        body.pack(fill="both", expand=True, padx=14, pady=12)
        ents = []
        for i, h in enumerate(heads):
            tk.Label(body, text=h, bg=C_CARD, fg=C_MUTED, font=F(8), anchor="w").grid(row=i, column=0, sticky="w", padx=(0, 10), pady=3)
            e = tk.Entry(body, font=F(9), width=72, relief="solid", bd=1, highlightthickness=0)
            e.grid(row=i, column=1, sticky="ew", pady=3)
            if values is not None and i < len(values):
                e.insert(0, str(values[i]))
            ents.append(e)
        body.grid_columnconfigure(1, weight=1)
        btns = tk.Frame(body, bg=C_CARD)
        btns.grid(row=len(heads), column=0, columnspan=2, sticky="e", pady=(10, 0))
        def ok(_e=None):
            res["v"] = [e.get().replace("\t", " ").strip() for e in ents]
            top.destroy()
        def cancel(_e=None):
            res["v"] = None
            top.destroy()
        self._button(btns, "确定", ok, kind="primary").pack(side="left", padx=(0, 6))
        self._button(btns, "取消", cancel).pack(side="left")
        top.bind("<Escape>", cancel)
        top.bind("<Return>", ok)
        self._center_toplevel(top, min_w=420, min_h=180)
        if ents:
            ents[0].focus_set()
        self.wait_window(top)
        return res["v"]

    def _vocab_add_row(self):
        if not self._vocab_guard_editable() or not self.vocab_table_wrap.winfo_ismapped():
            return
        vals = self._vocab_row_dialog("新增条目")
        if vals is None:
            return
        vals = list(vals) + [""] * (len(self._vocab_headers) - len(vals))
        self._vocab_all.append(vals[:len(self._vocab_headers)])
        self._vocab_set_dirty(True)
        try:
            self.var_vocab_search.set("")
        except Exception:
            pass
        self._vocab_render()
        tv = self.vocab_tree
        try:
            iid = str(len(self._vocab_all) - 1)
            if tv.exists(iid):
                tv.selection_set(iid)
                tv.see(iid)
        except Exception:
            pass

    def _vocab_edit_row(self):
        if not self._vocab_guard_editable() or not self.vocab_table_wrap.winfo_ismapped():
            return
        idxs = self._vocab_selected_indices()
        if not idxs:
            messagebox.showinfo("术语库", "请先在表格里点选要编辑的行（双击行也可以直接编辑）。")
            return
        i = idxs[0]
        vals = self._vocab_row_dialog("编辑条目", self._vocab_all[i])
        if vals is None:
            return
        vals = list(vals) + [""] * (len(self._vocab_headers) - len(vals))
        self._vocab_all[i] = vals[:len(self._vocab_headers)]
        self._vocab_set_dirty(True)
        self._vocab_render()
        try:
            iid = str(i)
            if self.vocab_tree.exists(iid):
                self.vocab_tree.selection_set(iid)
                self.vocab_tree.see(iid)
        except Exception:
            pass

    def _vocab_del_row(self):
        if not self._vocab_guard_editable() or not self.vocab_table_wrap.winfo_ismapped():
            return
        idxs = self._vocab_selected_indices()
        if not idxs:
            messagebox.showinfo("术语库", "请先在表格里点选要删除的行（可按住 Ctrl / Shift 多选）。")
            return
        if not messagebox.askyesno("术语库", "确定删除选中的 %d 条记录？\n（删除后需点击「保存修改」才会写入文件，原文件会自动备份）" % len(idxs)):
            return
        for i in sorted(set(idxs), reverse=True):
            if 0 <= i < len(self._vocab_all):
                del self._vocab_all[i]
        self._vocab_set_dirty(True)
        self._vocab_render()

    def _vocab_backup(self, path: Path) -> Path | None:
        if not path.exists():
            return None
        bdir = self._vocab_root() / "_backups"
        bdir.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        dst = bdir / ("%s.%s%s.bak" % (path.stem, ts, path.suffix))
        shutil.copy2(path, dst)
        try:
            olds = sorted(bdir.glob("%s.*.bak" % path.stem))
            while len(olds) > 30:
                olds.pop(0).unlink(missing_ok=True)
        except Exception:
            pass
        return dst

    def _vocab_save(self) -> bool:
        item = self._vocab_items.get(getattr(self, "_vocab_current", None))
        if not item:
            return False
        if not getattr(self, "_vocab_editable", False):
            messagebox.showinfo("术语库", "当前词表为只读预览（文件过大、二进制表格或代码文件），不能直接保存。")
            return False
        path: Path = item["path"]
        try:
            if item["fmt"] == "text" or item["path"].suffix.lower() not in (".tsv", ".csv", ".xlsx"):
                txt = self.vocab_text.get("1.0", "end-1c")
                if txt and not txt.endswith("\n"):
                    txt += "\n"
                self._vocab_backup(path)
                path.write_text(txt, encoding="utf-8")
            elif path.suffix.lower() == ".xlsx":
                self._vocab_backup(path)
                headers = (self._vocab_headers[:self._vocab_header_n]
                           if (self._vocab_has_header and self._vocab_header_n)
                           else ["列%d" % (i + 1) for i in range(len(self._vocab_headers) or 2)])
                key = str(item.get("key") or "")
                sheet = ("术语" if key.endswith("::terms") else
                         ("识别纠错" if (key.endswith("::asr_fix") or key == "asr_fix_all") else
                          ("指定句子翻译" if key.endswith("::sentences") else
                           ("OCR纠错" if key == "ocr_fix_global" else "词库"))))
                try:
                    vr = self._vocab_root()
                    if str(vr) not in sys.path:
                        sys.path.insert(0, str(vr))
                    from xlsx_io import write_table as _xlsx_write
                except Exception as e:
                    raise RuntimeError("缺少 xlsx 写入模块 openpyxl/xlsx_io：%s" % e)
                _xlsx_write(path, headers, self._vocab_all, sheet=sheet)
            else:
                self._vocab_backup(path)
                out = list(self._vocab_comments)
                if self._vocab_has_header and self._vocab_header_n:
                    out.append("\t".join(self._vocab_headers[:self._vocab_header_n]))
                for r in self._vocab_all:
                    out.append("\t".join(str(x).replace("\t", " ").replace("\r", " ").replace("\n", " ") for x in r))
                enc = "utf-8-sig" if self._vocab_bom else "utf-8"
                path.write_text("\n".join(out) + "\n", encoding=enc)
            self._vocab_set_dirty(False)
            try:
                self.vocab_status_var.set("已保存：%s（原文件已备份到 init/vocab/_backups/）" % path.name)
                if hasattr(self, "var_status"):
                    self.var_status.set("术语库已保存：%s" % path.name)
            except Exception:
                pass
            return True
        except Exception as e:
            messagebox.showerror("术语库", "保存失败：%s" % e)
            return False

    def _vocab_reload_file(self):
        cur = getattr(self, "_vocab_current", None)
        if not cur:
            return
        if getattr(self, "_vocab_dirty", False):
            if not messagebox.askyesno("术语库", "当前有未保存的修改，重新加载将丢弃这些修改，继续？"):
                return
        self._vocab_open_key(cur)

    def _vocab_open_folder(self):
        d = self._vocab_root()
        try:
            d.mkdir(parents=True, exist_ok=True)
            self._open_path(d)
        except Exception as e:
            messagebox.showinfo("术语库", "无法打开文件夹：%s" % e)

    def _vocab_open_file(self):
        item = self._vocab_items.get(getattr(self, "_vocab_current", None))
        if not item:
            return
        if getattr(self, "_vocab_dirty", False):
            if not messagebox.askyesno("术语库", "当前有未保存的修改，先在外部软件打开文件可能导致修改丢失，继续？"):
                return
        self._open_path(item["path"])

    def _vocab_new_table(self):
        name = self._vocab_prompt("新建词表", "输入词表名称（将创建 init/vocab/custom/<名称>.xlsx，列为：原文 / 译文）")
        if not name:
            return
        safe = re.sub(r'[\\/:*?"<>|]+', "_", str(name)).strip()
        if not safe:
            return
        if safe.lower().endswith(".xlsx"):
            safe = safe[:-5]
        safe += ".xlsx"
        path = self._vocab_custom_dir() / safe
        if path.exists():
            messagebox.showinfo("术语库", "已存在同名词表：%s" % safe)
            self._vocab_reload_catalog(select_key="custom::" + safe)
            return
        try:
            vr = self._vocab_root()
            if str(vr) not in sys.path:
                sys.path.insert(0, str(vr))
            from xlsx_io import write_table as _xlsx_write
            _xlsx_write(path, ["原文", "译文"], [], sheet="词表")
        except Exception as e:
            messagebox.showerror("术语库", "创建失败：%s" % e)
            return
        self._vocab_reload_catalog(select_key="custom::" + safe)
        try:
            if hasattr(self, "var_status"):
                self.var_status.set("已新建词表：custom/%s" % safe)
        except Exception:
            pass

    def _attach_tip(self, widget, text: str):
        """悬停提示气泡（用于NSFW 模式免责说明等）。"""
        tip = {"win": None}
        def show(_e=None):
            if tip["win"] is not None:
                return
            try:
                tw = tk.Toplevel(self)
                tw.wm_overrideredirect(True)
                tw.configure(bg=C_BORDER)
                tk.Label(tw, text=text, bg=C_CARD, fg=C_TEXT, font=F(9), justify="left", padx=10, pady=7,
                         wraplength=440, relief="flat").pack(padx=1, pady=1)
                tw.update_idletasks()
                x = widget.winfo_rootx() + 12
                y = widget.winfo_rooty() + widget.winfo_height() + 8
                sw = self.winfo_screenwidth()
                if x + tw.winfo_reqwidth() > sw - 12:
                    x = max(0, sw - tw.winfo_reqwidth() - 12)
                tw.wm_geometry("+%d+%d" % (x, y))
                tw.lift()
                tip["win"] = tw
            except Exception:
                tip["win"] = None
        def hide(_e=None):
            try:
                if tip["win"] is not None:
                    tip["win"].destroy()
            except Exception:
                pass
            tip["win"] = None
        widget.bind("<Enter>", show, add="+")
        widget.bind("<Leave>", hide, add="+")
        widget.bind("<Button-1>", hide, add="+")

    # --------------------------------------------------------- NSFW 模式（NSFW）
    def _nsfw_on(self) -> bool:
        try:
            v = getattr(self, "var_nsfw", None)
            if v is not None:
                return bool(v.get())
        except Exception:
            pass
        return bool(GUI_PREFS.get("nsfw_mode", False))

    NSFW_DISCLAIMER_TEXT = """NSFW 词库使用免责声明与合规提示

一、用途限定
本软件提供的 NSFW 词库（包括但不限于术语、译名、标题、ASR 纠错、翻译风格与相关索引）仅面向已达到法定成年年龄、具备完全民事行为能力的用户，仅供个人学习、语言研究、字幕技术研究与合法的个人非商业用途使用。

二、合法合规义务
用户在使用 NSFW 词库前，应自行了解并遵守其所在国家或地区的法律法规、监管要求及平台规则。用户不得利用本软件或 NSFW 词库从事、协助、传播任何违法或违规行为，包括但不限于：制作、复制、发布、传播、出售、出租、交易或持有法律禁止的内容；侵害他人人格权、隐私权、知识产权或其他合法权益；涉及未成年人或任何非自愿内容；诈骗、敲诈、骚扰、仇恨言论或其他违法犯罪活动。

三、责任承担
用户确认并同意：是否启用、如何使用 NSFW 词库及其产生的一切后果，均由用户本人独立判断并自行承担全部法律责任。因用户违反法律法规、公序良俗或本声明而导致的任何损失、纠纷、行政处罚或刑事责任，均由用户自行承担，开发者不承担任何责任。

四、开发者免责
在适用法律允许的最大范围内，本软件的开发者、贡献者、维护者及相关权利人不保证 NSFW 词库内容的完整性、准确性、适用性或合法性，亦不对用户使用或无法使用 NSFW 词库所造成的任何直接、间接、附带、特殊或惩罚性损害承担责任。开发者提供本开关仅作为内容可见性控制与合规提示，不构成对任何内容、用途或行为的认可、授权或担保。

五、用户补偿与持续义务
如因用户使用 NSFW 词库或违反本声明而引发第三方索赔、投诉、诉讼或行政机关调查，用户应自行处理并承担全部费用；由此给开发者造成损失的，用户应予赔偿。用户勾选启用即视为已完整阅读、理解并同意本声明全部条款。若不同意，请取消勾选并停止使用 NSFW 词库。

（本软件不鼓励、不支持也不纵容任何违法或有害使用行为。）"""

    def _show_nsfw_disclaimer_info(self):
        return self._show_nsfw_disclaimer(require_agree=False)

    def _show_nsfw_disclaimer(self, require_agree: bool = True) -> bool:
        """显示完整免责声明弹窗；开启时必须阅读满 30 秒倒计时后才能点击「同意并开启」。"""
        win = tk.Toplevel(self)
        win.title(i18("NSFW 词库免责声明与合规提示"))
        win.configure(bg=C_BG)
        try:
            win.transient(self)
        except Exception:
            pass
        sw = int(win.winfo_screenwidth() or 1920)
        sh = int(win.winfo_screenheight() or 1080)
        w = max(620, min(S(900), int(sw * 0.80)))
        h = max(480, min(S(700), int(sh * 0.82)))
        result = {"ok": False, "remain": 30 if require_agree else 0}
        # 先固定头部/底部区域，再让正文 Text 占用剩余空间，避免按钮被挤出窗口
        head = tk.Label(win, text=i18("使用 NSFW 词库前请完整阅读以下免责声明（需阅读满 30 秒后才可同意）"),
                        bg=C_BG, fg=C_TEXT, font=F(11, True), anchor="w")
        head.pack(side="top", fill="x", padx=16, pady=(14, 6))
        brow = tk.Frame(win, bg=C_BG)
        brow.pack(side="bottom", fill="x", padx=16, pady=(4, 12))
        body = tk.Frame(win, bg=C_CARD, highlightbackground=C_BORDER, highlightthickness=1)
        body.pack(side="top", fill="both", expand=True, padx=16, pady=(0, 8))
        txt = tk.Text(body, wrap="word", font=F(9), bg=C_CARD, fg=C_TEXT, relief="flat", bd=0, padx=12, pady=10,
                      highlightthickness=0, height=12)
        sb = ttk.Scrollbar(body, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        try:
            _dtext = i18n.nsfw_disclaimer_text() if (i18n is not None and hasattr(i18n, "nsfw_disclaimer_text")) else self.NSFW_DISCLAIMER_TEXT
        except Exception:
            _dtext = self.NSFW_DISCLAIMER_TEXT
        txt.insert("1.0", _dtext)
        txt.configure(state="disabled")
        txt.yview_moveto(0.0)
        def _accept():
            if require_agree and result["remain"] > 0:
                return
            result["ok"] = True
            try:
                win.destroy()
            except Exception:
                pass
        def _cancel():
            result["ok"] = False
            try:
                win.destroy()
            except Exception:
                pass
        btn_ok = None
        lbl_count = None
        if require_agree:
            lbl_count = tk.Label(brow, text=i18("请完整阅读免责声明，倒计时结束后才能点击我同意"),
                                 bg=C_BG, fg=C_MUTED, font=F(8), anchor="w")
            lbl_count.pack(side="left")
            # 习惯顺序：同意在前（左），不同意/取消在后（右）
            self._button(brow, i18("取消 / 不同意"), _cancel).pack(side="right")
            btn_ok = self._button(brow, "{} (30s)".format(i18("我同意")), _accept, kind="primary")
            btn_ok.configure(state="disabled", bg=C_SOFT, fg=C_TEXT, disabledforeground=C_TEXT, cursor="arrow")
            btn_ok.pack(side="right", padx=(0, 8))
        else:
            self._button(brow, i18("关闭"), _cancel, kind="ghost").pack(side="right")
        win.protocol("WM_DELETE_WINDOW", _cancel)
        win.minsize(560, 420)
        self._center_toplevel(win, w, h, min_w=560, min_h=420)
        try:
            win.grab_set()
        except Exception:
            pass
        if require_agree and btn_ok is not None:
            def _tick():
                if not win.winfo_exists():
                    return
                result["remain"] = max(0, int(result["remain"]) - 1)
                if result["remain"] > 0:
                    try:
                        btn_ok.configure(text="{} ({})".format(i18("我同意"), str(result["remain"]) + "s"))
                    except Exception:
                        pass
                    win.after(1000, _tick)
                else:
                    try:
                        btn_ok.configure(text=i18("我同意"), state="normal", cursor="hand2", bg=C_ACCENT, fg=C_ON_ACCENT, activebackground=C_ACCENT_DARK, activeforeground=C_ON_ACCENT, disabledforeground=C_ON_ACCENT)
                        lbl_count.configure(text=i18("倒计时结束：请确认已阅读并理解全部条款后点击底部「我同意」"), fg=C_TEXT)
                    except Exception:
                        pass
            win.after(1000, _tick)
        try:
            win.wait_window()
        except Exception:
            pass
        return bool(result["ok"])

    def _on_nsfw_toggle(self):
        was = bool(GUI_PREFS.get("nsfw_mode", False)) and bool(GUI_PREFS.get("nsfw_consent", False))
        on = bool(self.var_nsfw.get()) if hasattr(self, "var_nsfw") else bool(GUI_PREFS.get("nsfw_mode", False))
        if on and not was:
            try:
                self.var_nsfw.set(False)
            except Exception:
                pass
            if not self._show_nsfw_disclaimer(require_agree=True):
                on = False
                GUI_PREFS["nsfw_mode"] = False
                try:
                    cfg = read_config()
                    cfg.setdefault("gui", {})["nsfw_mode"] = False
                    save_config(cfg)
                except Exception:
                    pass
                return
            try:
                self.var_nsfw.set(True)
            except Exception:
                pass
            on = True
            GUI_PREFS["nsfw_consent"] = True
        GUI_PREFS["nsfw_mode"] = on
        try:
            cfg = read_config()
            g = cfg.setdefault("gui", {})
            g["nsfw_mode"] = on
            if on:
                g["nsfw_consent"] = True
            save_config(cfg)
        except Exception:
            pass
        try:
            if hasattr(self, "lbl_nsfw_warn"):
                if on:
                    _src = "NSFW 词库已开启：仅用于个人学习研究；禁止任何违法用途，使用者自行承担全部责任。"
                    self.lbl_nsfw_warn._i18n_src = _src
                    self.lbl_nsfw_warn._i18n_last = i18(_src)
                    self.lbl_nsfw_warn.configure(fg=C_BAD, text=i18(_src))
                else:
                    _src = "NSFW 词库当前已隐藏（默认）。如需显示，请勾选上方选项并阅读、同意免责声明。"
                    self.lbl_nsfw_warn._i18n_src = _src
                    self.lbl_nsfw_warn._i18n_last = i18(_src)
                    self.lbl_nsfw_warn.configure(fg=C_MUTED, text=i18(_src))
        except Exception:
            pass
        try:
            self._vocab_reload_catalog()
        except Exception:
            pass
        try:
            if hasattr(self, "var_status"):
                self.var_status.set(i18("NSFW 词库：开启") if on else i18("NSFW 词库：关闭（默认隐藏）"))
        except Exception:
            pass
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
        mt = _pair_code(self.var_mt.get(), MT_CHOICES, "gal37vk")
        if mode == "asr":
            script = INIT / "batch_queue.py"
            eng = _pair_code(self.var_eng.get(), ENGINES, "cohere")
            lang = _pair_code(self.var_lang.get(), LANGS, "bi")
            fmt = _pair_code(self.var_fmt.get(), FMTS, "srt,ass")
            args = [target, "--engine", eng, "--mo", lang, "--fmt", fmt, "--same-dir", "--flat", "--par", "2", "--mt", mt, "--preset", "11", "--models", "tw"]
            args += ["--song" if self.var_song.get() else "--no-song"]
            if self.var_force.get():
                args += ["--force"]
        elif mode == "ocr_tr":
            script = INIT / "flow_ocr.py"
            om = _pair_code(self.var_ocr_mode.get(), OCR_MODES, OCR_MODES[0][1])
            of = _pair_code(self.var_ocr_fmt.get(), OCR_FMTS, OCR_FMTS[2][1])
            oo = _pair_code(self.var_ocr_out.get(), OCR_OUTPUTS, OCR_OUTPUTS[0][1])
            oe = self._ocr_engine_code()
            if oe == "glm" and om == "page":
                messagebox.showwarning("KoeSub", "GLM-OCR 暂不支持「整页识别」模式。请把字幕位置改为「对话 / 字幕轨道」，或把 OCR 模型改回 PP-OCRv6。")
                return None
            mt = _pair_code(self.var_mt.get(), OCR_MT_CHOICES, "gal37vk")
            args = [target, "--fmt", of, "--mode", om,
                    "--ocr-out", oo, "--ocr-engine", oe,
                    "--lang", self._ocr_lang_code(), "--mt", mt]
        elif mode == "ocr":
            script = INIT / "flow_ocr.py"
            om = _pair_code(self.var_ocr_mode.get(), OCR_MODES, OCR_MODES[0][1])
            of = _pair_code(self.var_ocr_fmt.get(), OCR_FMTS, OCR_FMTS[2][1])
            oo = _pair_code(self.var_ocr_out.get(), OCR_OUTPUTS, OCR_OUTPUTS[0][1])
            oe = self._ocr_engine_code()
            if oe == "glm" and om == "page":
                messagebox.showwarning("KoeSub", "GLM-OCR 暂不支持「整页识别」模式。请把字幕位置改为「对话 / 字幕轨道」，或把 OCR 模型改回 PP-OCRv6。")
                return None
            args = [target, "--no-translate", "--flat", "--fmt", of, "--mode", om,
                    "--ocr-out", oo, "--ocr-engine", oe,
                    "--lang", self._ocr_lang_code()]
        elif mode == "multi":
            script = INIT / "full_multilang.py"
            eng = self._multi_eng_code()
            src = self._multi_src_code()
            dst = self._multi_dst_code()
            lay = self._multi_layout_code()
            fmt = _pair_code(self.var_fmt.get(), FMTS, "srt,ass")
            if LS is not None:
                try:
                    LS.validate_asr(eng, src)
                except SystemExit as e:
                    messagebox.showwarning("KoeSub", str(e))
                    return None
                if lay != "src":
                    try:
                        LS.validate_mt(mt, src, dst)
                    except SystemExit as e:
                        messagebox.showwarning("KoeSub", str(e))
                        return None
            args = [target, "--asr", eng, "--src", src, "--dst", dst, "--mt", mt,
                    "--layout", lay, "--flat", "--same-dir", "--fmt", fmt]
            if self.var_force.get():
                args += ["--force"]
        else:
            track_opt = self.var_gal_track.get()
            dual_layout = _pair_code(track_opt, GAL_TRACK_CHOICES, "fuse")
            dual = dual_layout not in (None, "fuse")
            mode_cn = "双轨对比" if dual else "融合"
            if Path(target).is_dir():
                messagebox.showwarning("KoeSub", f"Galgame {mode_cn}模式一次处理一个视频文件，请选择具体视频。")
                return None
            script = INIT / "galgame_combo.py"
            backend = "moss" if self.var_gal_backend.get().startswith("MOSS") else "cohere"
            args = [target, "--backend", backend, "--mode", "dual" if dual else "fuse",
                    "--mt", mt, "--preset", "11"]
            if dual:
                args += ["--dual-layout", dual_layout]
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
        if ENV_DIAG and ENV_DIAG.get("blocked_env"):
            st = ENV_DIAG["blocked_env"]
            hint = _ENV_CHECK.repair_hint() if _ENV_CHECK else "请删除 env 后运行 scripts\\setup_env.bat 重建。"
            messagebox.showerror(
                "KoeSub - Python 环境损坏",
                "项目自带的 Python 环境（env）存在，但无法启动：\n\n"
                + (st.get("error") or "未知错误")
                + "\n\n" + hint,
            )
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
        env["SUBAUTO_DOMAIN"] = "hentai" if self._nsfw_on() else "normal"
        if getattr(self, "var_ts", None) is not None and self.var_ts.get():
            env["SUBAUTO_TS"] = "1"
            env["SUBAUTO_TS_STAMP"] = time.strftime("%Y-%m-%d-%H-%M-%S")
        else:
            env["SUBAUTO_TS"] = "0"
            env.pop("SUBAUTO_TS_STAMP", None)
        self.last_target = Path(target)
        self._clear_log()
        self._append("$ " + " ".join(cmd) + "\n\n")
        self._append("[模式] NSFW 模式（NSFW 词库）：%s（SUBAUTO_DOMAIN=%s）\n" % ("开启" if self._nsfw_on() else "关闭", env.get("SUBAUTO_DOMAIN", "")))
        self._append("[输出] %s\n\n" % ("视频同目录 + 文件名时间戳后缀 -YYYY-MM-DD-HH-MM-SS（不覆盖旧字幕）" if env.get("SUBAUTO_TS") == "1" else "视频同目录，同名覆盖旧字幕（未开时间戳）"))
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

    def _open_video_folder(self):
        """打开当前预览视频所在文件夹；未加载视频时回退到当前输入路径。"""
        vp = getattr(self, "preview_video", None)
        if vp is not None:
            p = Path(vp)
            folder = p if p.is_dir() else p.parent
            if folder.exists():
                self._open_path(folder)
                return
        raw = self.var_target.get().strip().strip('"')
        if raw:
            p = Path(raw)
            folder = p if p.is_dir() else p.parent
            if folder.exists():
                self._open_path(folder)
                return
        messagebox.showinfo("KoeSub", "还没有打开视频，无法定位视频文件夹。")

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