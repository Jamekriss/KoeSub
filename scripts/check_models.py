# -*- coding: utf-8 -*-
"""检查 KoeSub 运行所需的模型和运行时是否就绪。

支持 config.json 的两种模型路径模式：
  auto   —— 默认检查项目内 init/models 与 init/flowocr_runtime
  manual —— 检查 config.json 中 paths.models_dir / paths.flowocr_runtime 指向的目录

用法：
    python scripts/check_models.py
    python scripts/check_models.py --all
退出码 0 表示最小集合完整；1 表示缺少必需文件。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "init"))
import settings as _st  # noqa: E402

MODELS = _st.models_root()
FLOW = _st.flowocr_runtime()
CFG = ROOT / "config.json"

REQUIRED = [
    ("MOSS 模型", MODELS / "asr" / "01_MOSS" / "MOSS-Transcribe-Diarize-0.9B" / "model-00000-of-00001.safetensors",
     "见 docs/MODELS.md（MOSS 章节）"),
    ("翻译模型 Sakura-Galtransl-7B-v3.7", MODELS / "mt" / "Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf",
     "见 docs/MODELS.md（Sakura-Galtransl 章节）"),
    ("ffmpeg", MODELS / "runtime" / "ffmpeg.exe", "见 docs/MODELS.md 的「运行时二进制」"),
    ("llama-server (Vulkan)", MODELS / "runtime" / "llamacpp-vk" / "llama-server.exe",
     "见 docs/MODELS.md 的「运行时二进制」"),
]

RECOMMENDED = [
    ("翻译模型 GalTransl-7B-v2.6", MODELS / "mt" / "GalTransl-7B-v2.6-Q6_K.gguf",
     "见 docs/MODELS.md（GalTransl 章节）"),
    ("翻译模型 Hy-MT3-7B", MODELS / "mt" / "Hy-MT3-7B-Q4_K_M.gguf",
     "见 docs/MODELS.md（Hy-MT3 章节）"),
    ("C2 模型 Cohere Transcribe 2.0", MODELS / "asr" / "07.cohere-transcribe-2.0" / "model.safetensors",
     "见 docs/MODELS.md（Cohere 2.0 章节）"),
    ("Whisper large-v3", MODELS / "asr" / "02_Whisper系" / "whisper" / "large-v3" / "model.bin",
     "见 docs/MODELS.md（Whisper 章节）"),
    ("FlowOCR 运行时", FLOW / "venv" / "Scripts" / "python.exe",
     "scripts\\setup_flowocr.bat（或 config.json paths.flowocr_runtime 指向已有运行时）"),
    ("PP-OCRv6 det ONNX", FLOW / "models" / "PP-OCRv6_medium_det_onnx" / "inference.onnx",
     "见 docs/MODELS.md（OCR 章节），手动下载，不会自动下载"),
    ("PP-OCRv6 rec ONNX", FLOW / "models" / "PP-OCRv6_medium_rec_onnx" / "inference.onnx",
     "见 docs/MODELS.md（OCR 章节），手动下载，不会自动下载"),
]


def show(title: str, items: list[tuple]) -> int:
    missing = 0
    print(f"\n[{title}]")
    for name, path, hint in items:
        ok = path.exists()
        print(f"  {'OK      ' if ok else 'MISSING '} {name}")
        if not ok:
            print(f"           期望：{path}")
            print(f"           获取：{hint}")
            missing += 1
    return missing


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="同时检查推荐组件")
    args = ap.parse_args()
    print(f"配置文件：{CFG}")
    print(f"路径模式：{_st.paths_mode()}（auto=项目内自动加载；manual=按 config.json 手动路径）")
    print(f"模型目录：{MODELS}")
    print(f"OCR 运行时：{FLOW}")
    missing = show("最小可用集合", REQUIRED)
    if args.all:
        missing += show("推荐组件", RECOMMENDED)
    if missing:
        print(f"\n共缺少 {missing} 项；完整安装请阅读 docs/USAGE.md。")
        if _st.paths_mode() == "auto":
            print("提示：已有 SubAuto/其他模型目录时，可把 config.json 的 paths.mode 改为 manual 并填写绝对路径。")
        return 1
    print("\n环境检查通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())