<div align="center">

# KoeSub

**The most complete local speech-subtitle + hard-subtitle OCR studio for anime**

MOSS / Cohere speech recognition · PP-OCRv6 hard-subtitle & on-screen OCR · local LLM Japanese translation · one-click SRT / ASS export · fully offline

[![Release](https://img.shields.io/github/v/release/Jamekriss/KoeSub?style=flat-square&label=Release&color=2ea44f)](https://github.com/Jamekriss/KoeSub/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Jamekriss/KoeSub/total?style=flat-square&label=Downloads&color=2ea44f)](https://github.com/Jamekriss/KoeSub/releases)
[![Stars](https://img.shields.io/github/stars/Jamekriss/KoeSub?style=flat-square&label=Stars&color=ffb400)](https://github.com/Jamekriss/KoeSub/stargazers)
[![License](https://img.shields.io/github/license/Jamekriss/KoeSub?style=flat-square&label=License&color=2ea44f)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D4?style=flat-square&logo=windows&logoColor=white)](#download)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](docs/USAGE.en.md)
![Offline](https://img.shields.io/badge/Offline-Local%20AI-6f42c1?style=flat-square)

[English](README.en.md) | [简体中文](README.md) · [GUI Quick Start](#gui-quick-start) · [Download](#download) · [GitHub](https://github.com/Jamekriss/KoeSub)

</div>

## GUI Quick Start

1. Download and extract the latest `KoeSub-v*.zip`; place models as described in `docs/USAGE.en.md` (no models are bundled and nothing is downloaded automatically).

2. Double-click `KoeSub.bat` in the root folder to open the GUI: pick a video or folder → choose a mode (speech recognition + translation / OCR-only hard-subtitle extraction / Galgame OCR + ASR fusion) → choose engine and output format → click Start.

3. The original 28 BAT files now live together in the `启动器\` subfolder for advanced users; install the Explorer right-click menu from the GUI or run `scripts\install_right_click.ps1` (entry: `启动器\右键_选择模式.bat`).

4. The GUI shows live logs, supports stopping a task and opening the output folder without keeping a terminal window around.

## Download

1. GitHub Releases (latest): https://github.com/Jamekriss/KoeSub/releases/latest

Keywords: subtitle generator, speech to text, speech recognition, ASR, hardcoded subtitle extractor, hardsub OCR, anime subtitles, Japanese translation, offline translation, local AI, Galgame OCR, visual novel translator, MOSS, Cohere, Whisper alternative, SRT, ASS, batch subtitles, Windows subtitle tool.

【Disclaimer and Terms of Use】

1. This project is provided only for personal learning, technical research, Japanese study and subtitle production assistance. It does not provide or host any video content, model weights, piracy tools or infringing material.

2. Commercial use, paid services, resale, piracy distribution, unauthorized reposting, circumvention of copyright protection and any illegal use are strictly prohibited.

3. Users must confirm that they have lawful rights to every video, audio file, subtitle, image and model they process. Users bear full responsibility for copyright, content and legal consequences arising from use or misuse.

4. Models, anime metadata, character metadata, dictionaries and reference corpora belong to their respective rights holders. This repository keeps local indexes only for technical research; rights holders may contact the maintainer for removal.

5. Adult-oriented research presets are isolated in a hidden directory for ASR noise, colloquial speech and translation robustness research only. They are disabled by default and strictly separated from general anime vocabulary, style and terminology; distribution to minors or any illegal use is prohibited.

6. The project is provided “as is”, without warranty of correctness or fitness for any purpose, and does not constitute professional or legal advice.

【Documentation】

1. Usage: docs/USAGE.en.md

2. Architecture: docs/ARCHITECTURE.en.md

3. Development and API: docs/DEVELOPMENT.en.md

4. Model downloads: docs/MODELS.en.md

5. Benchmark report: docs/TESTING.en.md

6. File map: docs/FILE_MAP.en.md

7. Third-party licenses and compliance: NOTICE.md

Chinese documentation: docs/USAGE.md, docs/ARCHITECTURE.md, docs/DEVELOPMENT.md, docs/MODELS.md, docs/TESTING.md, docs/FILE_MAP.md.

【What KoeSub does】

1. Hear Japanese: MOSS-Transcribe-Diarize 0.9B as default; Cohere Transcribe 2.0, TransWithAI, faster-whisper, Haas, Qwen3-ASR and Parakeet as alternatives or second opinions.

2. Read the screen: FlowOCR + PP-OCRv6 recognizes hard subtitles, game dialogue boxes and on-screen notes.

3. Translate to Chinese: local GGUF models through llama.cpp, including Sakura-Galtransl, GalTransl, Hy-MT3 and Qwen3-VL, with context, glossary, style memory and translation memory.

4. Export subtitles: Simplified Chinese, Traditional Chinese, Simplified+Japanese, Traditional+Japanese and Japanese only; SRT, ASS and LRC; Simplified ASS is copied beside the video for direct playback.

5. Handle songs: vocal and BGM separation, sliding-window ASR, lyric layout styles, forced alignment and LRC, SRT, ASS export.

6. Measure quality: CER evaluation, multi-model consistency checks, subtitle QA and comparison preview video.

【Highlights】

1. MOSS primary ASR: natural Japanese segmentation and accurate timing; average CER 12.6% on the 3-clip mix, better than Haas 18.3%, Parakeet 19.6% and Qwen3-ASR 22.6%.

2. Multi-engine consensus: optional Haas, Whisper or Qwen3 second opinion; text changes only when models agree and pass sound-alike, length and terminology protection checks.

3. Screen OCR: FlowOCR with PaddleOCR PP-OCRv6 ONNX reads bottom, top or side hard subtitles and on-screen game text; restores spaces from pixel gaps, normalizes quotes to 「」 and balances missing quotes, filters scene/equipment OSD text, wraps lines over 30 characters, and supports OCR-only output as same-name ASS, SRT or both without translation.

4. OCR and ASR dual-track: one ASS file uses style Default for ASR and style Default1 for OCR; supports fusion deduplication or non-merging dual-track comparison.

5. Local LLM translation: single-instance llama-server manager with Vulkan and CPU support; switching models releases VRAM automatically.

6. Terminology and style memory: built-in anime glossary, character index, strict lexicon, translation memory, lyric style, reference pairs and 20 public TV anime series vocabularies; adult research presets are isolated in a hidden directory and never mixed with general anime domain data.

7. Classified output: folder names include project name, recognition model, translation model and format, for example KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT].

8. Windows friendly: one-click `KoeSub.bat` GUI in the root folder, with the 28 detailed BAT presets neatly grouped under `启动器\`; GUI and right-click menu select engine (including MOSS fast translation and OCR-only), song handling (off by default), language, format, forced rerun and comparison preview; append 0 to an option (such as 70) to accept defaults for all following options.

9. Reproducible evaluation: CER calculation, conflict checks, QA reports and preview video scripts.

【Benchmark results】

1. Raw ASR comparison, reference Japanese, CER after removing punctuation and spaces, lower is better.

① MOSS raw: OP 21.4%, ED 2.8%, PV 13.7%, average 12.6%.

② Haas-ja-v1.0-f16 GGUF: OP 33.8%, ED 8.3%, PV 12.8%, average 18.3%.

③ Parakeet ONNX INT8: OP 27.9%, ED 11.8%, PV 19.0%, average 19.6%.

④ Qwen3-ASR-1.7B: OP 49.8%, ED 6.2%, PV 11.8%, average 22.6%.

⑤ MOSS production pipeline, terms and post-processing: OP 17.4%, ED 0.0%, PV 1.9%, average 6.4%.

2. End-to-end speed on an RTX 4060 8GB laptop, Windows 11.

① 24-minute episode, MOSS single pass plus translation: about 6.8 minutes, 408 seconds, 280 lines.

② 24-minute episode, full production mode: about 9.4 minutes, 563 seconds, 278 lines.

③ 3-minute Galgame clip, OCR + C2 fusion: about 37 seconds with cached translation.

④ 20-second clip, MOSS all-language classified output: under 1 minute.

3. Style memory effect, same 278-line episode against human reference.

① Exact match: 4.9% without memory, 28.4% with memory.

② Near match at 80 or above: 14.1% without memory, 39.4% with memory.

③ Average character similarity: 47.5 without memory, 64.0 with memory.

4. Tested machine: NVIDIA RTX 3060 Ti 8GB VRAM + 16GB RAM + 32GB virtual memory, Windows 11 x64; all BAT scripts and the right-click menu were verified.

【Subtitle output layout】

Assume the video is 1.mp4 and the user selects all languages with pure ASR. Category folders use ASR model and translation model names, without OCR.

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\简体\1.srt

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\繁体\1.srt

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\简日双语\1.srt

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\繁日双语\1.srt

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][ASS]\简体\1.ass

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][ASS]\繁体\1.ass

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][ASS]\简日双语\1.ass

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][ASS]\繁日双语\1.ass

1.ass is copied from the Simplified ASS beside 1.mp4 for direct playback.

【Output rules】

1. Selecting one language, such as Simplified, Traditional, Simplified+Japanese, Traditional+Japanese or Japanese only, writes a same-named SRT or ASS beside the video without category folders.

2. Category folders are created only when all languages or an OCR workflow is selected.

3. Pure ASR folders contain only the ASR model and translation model, never OCR.

4. OCR + ASR fusion, BAT 22 and 23: OCR and ASR are combined into one subtitle; the folder uses KoeSub AI翻译[百度飞桨PP-OCRv6识别+MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][ASS].

5. OCR + ASR dual-track, BAT 24 and 25: dual-track ASS Simplified and Traditional use the full OCR + ASR + translation label; pure ASR SRT and Simplified+Japanese or Traditional+Japanese ASS use only the ASR + translation label, without OCR.

6. In dual-track mode, 1.ass beside the video is copied from the dual-track Simplified ASS.

【Quick start】

【Step 1: Prepare】

1. OS: Windows 10 or Windows 11 x64.

2. Tested configuration: RTX 3060 Ti 8GB VRAM + 16GB RAM + 32GB virtual memory; 8GB+ VRAM and 16GB+ RAM recommended.

3. Install Python 3.11 from python.org and check Add python.exe to PATH.

4. Install the GPU driver; CUDA faster-whisper requires a driver supporting CUDA 12.1.

5. Install Git, optional, for cloning.

【Step 2: Get the project】

git clone https://github.com/Jamekriss/KoeSub.git

cd KoeSub

【Step 3: Install environment】

scripts\setup_env.bat

The script creates the following environments.

① env: main environment with Python 3.11, PyTorch CUDA 12.1 and runtime dependencies.

② env_cohere: isolated Cohere Transcribe 2.0 environment, optional.

③ init\flowocr_runtime\venv: FlowOCR screen OCR environment, optional, Python 3.12 or 3.13.

【Step 4: Download models manually】

1. No models are bundled, and nothing is downloaded automatically.

2. Open docs/MODELS.en.md and download from the official Hugging Face or GitHub URLs listed there.

3. Place files in the specified directories and rename them as documented.

4. Minimum set for BAT 16.

① MOSS-Transcribe-Diarize 0.9B: place under init\models\asr\01_MOSS\MOSS-Transcribe-Diarize-0.9B\ and keep the whole repository.

② Sakura-Galtransl-7B-v3.7: place under init\models\mt\ and rename to Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf.

③ FFmpeg: place at init\models\runtime\ffmpeg.exe.

④ llama.cpp Vulkan: extract the whole package to init\models\runtime\llamacpp-vk\, including llama-server.exe and all DLLs.

5. OCR screen text, BAT 17 and 22 to 25, additionally needs four PP-OCRv6 files.

① init\flowocr_runtime\models\PP-OCRv6_medium_det_onnx\: inference.onnx and inference.yml.

② init\flowocr_runtime\models\PP-OCRv6_medium_rec_onnx\: inference.onnx and inference.yml.

6. When files are missing, the program prints download hints and exits; it never downloads automatically.

【Step 5: Check environment】

env\Scripts\python.exe scripts\check_models.py --all

Check only, no download. Continue when the environment check passes.

【Step 6: Configure model paths】

Edit config.json in the repository root.

{
	"paths": {
		"mode": "auto",
		"models_dir": "",
		"flowocr_runtime": ""
	},
	"defaults": {
		"translate_model": "gal37vk",
		"translate_preset": "11",
		"formats": "srt,ass",
		"output_dir": "字幕输出"
	}
}

Path modes.

① auto, default and recommended: uses init\models\ and init\flowocr_runtime\ inside the project; place models there.

② manual, for existing model directories: set models_dir to an absolute path of an existing init\models, relative paths are also accepted; set flowocr_runtime to an existing init\flowocr_runtime, or leave it empty to try a sibling flowocr_runtime next to models_dir.

③ No Python source contains a hard-coded drive letter; absolute paths exist only in your local config.json. Keep auto when sharing or committing.

④ Temporary environment overrides: KOESUB_PATHS_MODE, KOESUB_MODELS_DIR, KOESUB_FLOWOCR_RUNTIME.

⑤ After editing, run env\Scripts\python.exe scripts\check_models.py --all to inspect the active mode and all component paths.

【Step 7: Generate the first subtitle】

1. Easiest: drag the video onto 启动器\16.正片-MOSS新引擎【日简双语】.bat.

2. Command line:

启动器\16.正片-MOSS新引擎【日简双语】.bat "videos\E01.mp4"

3. Batch folder: drag a folder onto 启动器\15.文件夹-右键批量【原目录+同名】.bat, or right-click in the folder and choose KoeSub 生成字幕.

【Common BAT scripts】

1. 启动器\16.正片-MOSS新引擎【日简双语】.bat: MOSS ASR plus Sakura translation, recommended for main episodes.

2. 启动器\19.正片-Cohere2.0【高速识别+翻译】.bat: Cohere 2.0 with optional second opinion, faster.

3. 20 and 21: fast drafts that skip BGM separation and consensus.

4. 启动器\17.屏幕字-galgame【OCR+翻译】.bat: screen OCR and translation only.

5. 22 and 23: OCR + MOSS or C2 fusion, automatically taking the more complete text.

6. 24 and 25: OCR + MOSS or C2 dual-track, kept separate for comparison, no merging.

7. 启动器\15.文件夹-右键批量【原目录+同名】.bat: folder batch and right-click menu.

8. 启动器\06.音乐-OPED【滑窗识别+歌词吸附】.bat: OP and ED lyrics.

9. 启动器\08.歌词对齐【强制对齐+文本100%】.bat: Qwen3-ForcedAligner forced alignment.

10. 启动器\10.翻译-HyMT3【30B+纯CPU】.bat: large CPU translation when no GPU is available.

11. Full descriptions of all 28 BAT scripts: docs/FILE_MAP.en.md.

【Common commands】

1. Full-episode MOSS ASR and translation, equivalent to BAT 16:

env\Scripts\python.exe init\full_moss.py "videos\E01.mp4" --mo 1 --fmt srt,ass --mt gal37vk --fix 1

2. OCR screen text and translation:

env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --mo 1 --fmt ass --mt gal37vk

3. OCR + C2 dual-track comparison:

env\Scripts\python.exe init\galgame_combo.py --ocr-c2-play "videos\record.mp4"

4. ASR only, Japanese output:

env\Scripts\python.exe init\full_moss.py "videos\E01.mp4" --mo 5 --fmt srt --no-tr

5. Read-only environment check, no download:

env\Scripts\python.exe scripts\check_models.py --all

See docs/USAGE.en.md for full CLI arguments and docs/DEVELOPMENT.en.md for API usage.

【Hardware and low-VRAM advice】

1. Verified environment: NVIDIA RTX 3060 Ti 8GB VRAM + 16GB RAM + 32GB virtual memory, Windows 11 x64; all BAT scripts and the right-click menu were verified.

2. 4GB VRAM + 16GB RAM + 32GB virtual memory: switch translation to gal4vk, 4B, about 3.3GB; use MOSS 0.9B or a lightweight ASR; do not run OCR and ASR together; close browsers and games.

3. 6GB VRAM + 16GB RAM + 32GB virtual memory: use gal4vk or hymt7, 7B Q4, about 5.1GB; run one task at a time; test with a 10-second to 5-minute clip first.

4. 8GB VRAM, such as 3060 Ti, 3060 or 4060, with 16GB RAM and 32GB virtual memory: tested tier; a 24-minute episode takes about 7 to 10 minutes; gal37vk works by default; close other GPU applications during OCR and ASR fusion.

5. 12GB+ VRAM with 32GB RAM: larger translation models and batch parallelism are more stable; suitable for 30B quantized models.

6. CPU only: only Hy-MT3 30B CPU translation, BAT 10, very slow, or OCR; ASR will be very slow.

【Smaller models for small VRAM】

1. Switch translation first, most effective: change translate_model in config.json from gal37vk to gal4vk, about 3.3GB; see docs/MODELS.en.md section 4.5.

2. Switch ASR: default cohere uses more VRAM; on low VRAM use moss, about 1.9GB, or choose MOSS, Haas or Parakeet in the BAT menu.

3. Disable second opinions and fusion: do not run Haas + Whisper consensus or OCR + ASR simultaneously.

4. Increase virtual memory: with 16GB RAM, set the Windows page file to 32GB.

5. Test a short clip first: use a 10-second to 3-minute clip to check peak VRAM before processing a full episode.

【Project layout】

1. README.md and README.en.md: Chinese default and English documentation.

2. LICENSE: MIT for project code.

3. NOTICE.md: third-party models, components, licenses and compliance notes.

4. requirements files: dependency lists.

5. Root BAT files: 28 one-click entry points, GBK encoded, double-click on Windows.

6. config.json: main configuration for path mode, default translation model, output languages and output directory.

7. docs\: usage, architecture, development, models, testing and file map.

8. scripts\: setup, environment check and right-click registration.

9. init\full_moss.py: main MOSS pipeline.

10. init\full_cohere.py: main Cohere 2.0 pipeline.

11. init\flow_ocr.py: screen OCR pipeline.

12. init\galgame_combo.py: OCR + ASR fusion and dual-track.

13. init\batch_queue.py: folder batch and right-click menu.

14. init\sub.py: translation, model registry and subtitle utilities.

15. init\llama_srv.py: single-instance llama-server manager.

16. init\paths.py: unified logs and temporary paths.

17. init\subtitle_export.py: classified subtitle export and model labels.

18. init\vocab\: anime terms, characters, series vocabulary, lyric styles and translation memory.

19. init\prompts\: translation and review prompts.

20. init\settings.py: config.json loader and dual-mode path resolver.

21. init\config.ini and profiles.ini: legacy configuration and hardware presets.

22. init\models\: model directory, not shipped, see docs/MODELS.en.md.

23. init\flowocr_runtime\: FlowOCR isolated runtime, not shipped.

See docs/FILE_MAP.en.md for every file.

【Environment variables】

1. HF_ENDPOINT: Hugging Face mirror, for example https://hf-mirror.com.

2. HF_TOKEN: token for gated models.

3. LOCALSUB_DEBUG: set to 1 for more debug logs.

4. SUBAUTO_MOSS_CONSENSUS: second opinion; hw means Haas + Whisper, hwq adds Qwen3.

5. SUBAUTO_FW_GUIDE_OFF: set to 1 to disable Whisper segmentation guidance.

6. SUBAUTO_QWEN_PY: Python interpreter for the Qwen3 second opinion.

7. FLOWOCR_BIN and FLOWOCR_DATA_ROOT: external FlowOCR executable and model directory.

8. KOESUB_PATHS_MODE, KOESUB_MODELS_DIR, KOESUB_FLOWOCR_RUNTIME: override path settings in config.json.

See docs/USAGE.en.md and docs/DEVELOPMENT.en.md for the complete list.

【Third-party models and licenses】

1. Project code uses the MIT License, see LICENSE.

2. Model weights are not distributed in this repository and follow their own licenses.

① FlowOCR: GPL-3.0-or-later, invoked as a separate process, see NOTICE.md.

② Sakura-Galtransl and GalTransl: CC BY-NC-SA 4.0, non-commercial only.

③ Hy-MT3: Apache-2.0.

④ Cohere Transcribe 2.0: Apache-2.0.

⑤ MOSS-Transcribe-Diarize: per model card.

⑥ llama.cpp: MIT; FFmpeg: per build license.

3. Read NOTICE.md and each model page before use.

【Contributing】

1. When opening an Issue, include Python version, GPU model, executed BAT or command, and the full error.

2. See “Adding ASR engines and translation models” in docs/DEVELOPMENT.en.md.

3. Run checks before submitting:

env\Scripts\python.exe -m compileall init scripts

env\Scripts\python.exe scripts\check_models.py

【Search keywords】

Chinese: AI翻译, AI翻译模型, AI本地翻译, AI本地翻译模型, 本地AI翻译, 离线翻译, AI字幕, AI字幕生成, 日语字幕生成, 动画字幕, 动漫字幕, 新番字幕, 字幕组工具, Galgame字幕, 屏幕字识别, OCR字幕, 日语语音识别, 本地ASR, 字幕翻译, 日译中, 字幕自动翻译, 批量字幕, 开源字幕工具, KoeSub.

English: AI translation, AI translation model, local AI translation, local AI translation model, offline translation, AI subtitle generator, anime subtitle generator, Japanese subtitle generator, Japanese ASR, speech recognition, OCR subtitle, Galgame subtitle, local LLM translation, llama.cpp translation, SRT ASS generator, fansub toolkit, batch subtitle translation, open-source subtitle tool, KoeSub.

【Star and share】

If KoeSub saves you translation time, please Star the repository, share it with friends who make subtitles or watch anime, and submit model comparison data or adaptation PRs.

GitHub project: https://github.com/Jamekriss/KoeSub

【Acknowledgements】

Thanks to OpenMOSS, Cohere Labs, SakuraLLM, Tencent Hunyuan, Qwen, PaddlePaddle, FlowOCR, llama.cpp, faster-whisper, FFmpeg, OpenCC, and all fansub groups and open-source contributors.
