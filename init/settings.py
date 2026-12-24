# -*- coding: utf-8 -*-
"""KoeSub 主配置读取：根目录 config.json。

所有默认路径都以本文件所在仓库为基准，使用相对路径；不写死盘符。
找不到 config.json 或字段缺失时回退到内置默认值。

模型路径支持两种模式（config.json 的 paths.mode）：
  - auto   ：自动加载项目内 init/models 与 init/flowocr_runtime（默认，开箱即用）
  - manual ：按 paths.models_dir / paths.flowocr_runtime 的手动路径加载（可为绝对路径）
高级用户也可用环境变量 KOESUB_PATHS_MODE / KOESUB_MODELS_DIR / KOESUB_FLOWOCR_RUNTIME 覆盖。
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"

_DEFAULTS = {
    "project": {"name": "KoeSub"},
    "paths": {
        "mode": "auto",
        "models_dir": "",
        "flowocr_runtime": "",
    },
    "defaults": {
        "translate_model": "gal37vk",
        "translate_preset": "11",
        "asr_engine": "cohere",
        "main_output_languages": "bi",
        "batch_output_languages": "sbi",
        "formats": "srt,ass",
        "output_dir": "字幕输出",
        "batch": 6,
        "source_language": "ja",
    },
    "ocr": {
        "engine": "flowocr",
        "recognizer": "PaddlePaddle PP-OCRv6",
        "wrap_chars": 30,
    },
}


def _merge(base, extra):
    out = dict(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load():
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return _merge(_DEFAULTS, data)
    except Exception:
        pass
    return dict(_DEFAULTS)


_CONFIG = None


def get(key, default=None):
    """按点号读取，如 get('defaults.translate_model')。"""
    global _CONFIG
    if _CONFIG is None:
        _CONFIG = load()
    cur = _CONFIG
    for part in str(key).split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def default(name, fallback=None):
    return get("defaults." + name, fallback)


def project_name():
    return get("project.name", "KoeSub")


def paths_mode():
    """返回 'auto' 或 'manual'。"""
    raw = os.environ.get("KOESUB_PATHS_MODE", "").strip() or str(get("paths.mode", "auto") or "auto").strip()
    return "manual" if raw.lower() in ("manual", "custom", "absolute", "手动") else "auto"


def _resolve_raw(raw):
    """把配置里的路径展开为 Path；相对路径以项目根目录为基准。空值返回 None。"""
    s = str(raw or "").strip().strip('"')
    if not s:
        return None
    p = Path(os.path.expandvars(os.path.expanduser(s)))
    if not p.is_absolute():
        p = ROOT / p
    return p


def models_root():
    """返回模型根目录（其下有 asr/、mt/、runtime/、sep/、align/、ocr/ 等）。"""
    env = os.environ.get("KOESUB_MODELS_DIR", "").strip()
    in_manual = paths_mode() == "manual"
    raw = env or (get("paths.models_dir", "") if in_manual else "")
    p = _resolve_raw(raw)
    if p is not None:
        return p
    return ROOT / "init" / "models"


def model_path(*parts):
    """按模型根目录拼接路径，例如 model_path('runtime', 'ffmpeg.exe')。"""
    return models_root().joinpath(*parts)


def flowocr_runtime():
    """返回 FlowOCR 运行时目录（其下有 venv/ 与 models/PP-OCRv6_*）。"""
    env = os.environ.get("KOESUB_FLOWOCR_RUNTIME", "").strip()
    in_manual = paths_mode() == "manual"
    raw = env or (get("paths.flowocr_runtime", "") if in_manual else "")
    p = _resolve_raw(raw)
    if p is not None:
        return p
    default = ROOT / "init" / "flowocr_runtime"
    mr = models_root()
    # 手动指向已有 SubAuto 的 init/models 时，自动识别同级的 flowocr_runtime
    sibling = mr.parent / "flowocr_runtime"
    if sibling != default and sibling.exists():
        return sibling
    return default


def paths_summary():
    """返回当前生效的路径模式，供检查脚本与启动日志显示。"""
    return {
        "mode": paths_mode(),
        "models_dir": str(models_root()),
        "flowocr_runtime": str(flowocr_runtime()),
    }