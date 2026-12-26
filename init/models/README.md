# 模型目录说明

本目录不随 Git 仓库分发，启动和识别时【不会静默下载】任何模型。可在新版 GUI 的【模型】页勾选后一键下载（自动测速或指定魔搭 / HF-Mirror / HuggingFace），也可按 [`../../docs/MODELS.md`](../../docs/MODELS.md) 的官方地址手动下载，放到以下对应目录：

```text
init/models/
├─ asr/
│  ├─ 01_MOSS/MOSS-Transcribe-Diarize-0.9B/          # 必需：MOSS 主识别（整仓库）
│  ├─ 07.cohere-transcribe-2.0/                     # 推荐：Cohere 2.0（C2）
│  └─ 02_Whisper系/whisper/large-v3/                # 推荐：faster-whisper CT2
├─ mt/
│  ├─ Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf   # 必需：默认翻译 gal37vk
│  ├─ GalTransl-7B-v2.6-Q6_K.gguf                   # 推荐：gal / galvk
│  ├─ Galtransl-v4-4B-2601【2026-01-28】.gguf       # 可选：gal4vk
│  ├─ Hy-MT3-7B-Q4_K_M.gguf                         # 推荐：hymt7
│  └─ Hy-MT3-30B-A3B-IQ2.gguf                       # 可选：hymt（CPU 慢速）
├─ runtime/
│  ├─ ffmpeg.exe                                    # 必需
│  └─ llamacpp-vk/llama-server.exe + *.dll          # 必需（Vulkan 翻译服务）
├─ sep/roformer/                                    # 可选：人声分离
├─ align/Qwen3-ForcedAligner-0.6B/                  # 可选：歌词对齐
└─ ocr/japan_dict.txt                               # 可选：OCR 辅助词典
```

OCR 的 PP-OCRv6 ONNX 不在这里，而在 `init/flowocr_runtime/models/`：

```text
init/flowocr_runtime/models/
├─ PP-OCRv6_medium_det_onnx/inference.onnx + inference.yml   # 手动下载
└─ PP-OCRv6_medium_rec_onnx/inference.onnx + inference.yml   # 手动下载
```

下载完运行（只检查，不下载）：

```powershell
env\Scripts\python.exe scripts\check_models.py --all
```

换默认翻译模型：编辑根目录 `config.json` 的 `defaults.translate_model`。