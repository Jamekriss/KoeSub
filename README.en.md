# KoeSub

【AI Translation · Local Speech Subtitles + Hardcoded Subtitle OCR Studio】

「MOSS / Cohere speech recognition」「PP-OCRv6 hardcoded and on-screen text OCR」「Local LLM Japanese to Chinese translation」「Video preview, waveform timeline, cue editing and export」「Fully offline, no video upload」【GUI for Windows / macOS / Linux + command line】

Repository: https://github.com/Jamekriss/KoeSub

Latest release: https://github.com/Jamekriss/KoeSub/releases/latest

## Which package to download (v0.7.3)

Starting with v0.7.3, KoeSub is distributed as **two complete project archives** (source, launchers, bundled Python environments and default config — not just an EXE). Both are 7-Zip split archives (~1.9 GB per volume). Download **all volumes of one variant into the same folder**, then open the `.001` file with 7-Zip and extract:

- **`KoeSub-v0.7.3-Integration-Pack-With-Models.7z.001` … `.012` (Integration Pack With Models)** — ready to run after extraction. Includes every bundled model: MOSS, Whisper large-v3-turbo, Cohere Transcribe 2.0 (C2), Sakura-Galtransl-7B-v3.7, llama.cpp Vulkan runtime, PP-OCRv6 det/rec and the FlowOCR runtime, plus all title/character/terminology databases. Recommended if you do not want to download models separately and want every mode (including Korean → Chinese).
- **`KoeSub-v0.7.3-No-Models.7z.001` … `.004` (No-Models)** — the complete project and Python environments without `init/models` and the `init/flowocr_runtime` model bundle (much smaller). After extracting, use "Model Manager" in the GUI to download only the models you need.

> All volumes are required; a missing volume cannot be extracted. The archives exclude old `KoeSub.old*.exe`, logs, run records, subtitle outputs and test media. The GUI in the Integration Pack also contains the editable model directory, so users can add or replace models later.

## Screenshots

![Generate subtitles](docs/images/ui_generate.png)

![Preview, timeline and proofreading](docs/images/ui_preview.png)

![Video zoom and preview-first workspace](docs/images/ui_preview_zoom.png)

![One-click model installer with three-source speed test](docs/images/ui_models_install.png)

![Themes, typography, cursor and workspace layout](docs/images/ui_layout.png)

![About and donation](docs/images/ui_about.png)

## Features

- 【One-click subtitles】Speech recognition plus local AI translation; outputs Simplified Chinese, Traditional Chinese, Chinese-Japanese bilingual, Traditional Chinese-Japanese bilingual and Japanese-only SRT / ASS.
- 【Hardcoded subtitle OCR】Detects bottom, top, left and right hardcoded subtitles and game screen text; inserts spaces from pixel gaps, normalizes 「」 quotes and restores missing quote marks, filters scene OSD text, wraps lines over 30 characters; supports OCR-only mode with ASS, SRT or both.
- 【Video preview and proofreading】Plays the selected video inside the GUI with audio, mute, progress bar and replay; video, audio and subtitles share one timeline and advance in sync with the current cue highlighted; mouse-wheel zoom around the cursor, Ctrl + / - / 0 or toolbar zoom and fit, drag to pan when zoomed and double-click to reset; timeline shows ticks, audio waveform and cue blocks; click or drag to seek; edit cue start, end and text, add or delete cues; export SRT / ASS with content options Bilingual / Simplified / Traditional / Japanese only / All, and an "Auto-save to video folder" option that writes next to the video without overwriting existing files (auto-numbered on conflict), or opens a save dialog when unchecked.
- 【Live recognition view】Starting a job jumps straight to the preview and proofreading page; new cues are added to the timeline and cue list one by one, the latest cue is loaded into the editor, and the video follows the current cue; on completion the first cue is selected while audio and waveform are ready for synchronized playback.
- 【Korean to Chinese (v0.7.3)】New “韩语转中文：识别 + 翻译” mode: ASR choices are Whisper large-v3-turbo (default; CER 0 on the 4-line Korean test), Whisper large-v3, MOSS, C2 and C2 Nano; translation choices are Sakura-Galtransl-7B-v3.7 (default), GalTransl-v4-4B, Hy-MT3-7B, Hy-MT3-30B, Qwen3-VL-8B and GalTransl-7B-v2.6; outputs Chinese SRT and Korean-Chinese bilingual SRT / ASS. The model manager adds Whisper large-v3-turbo. New files: `init/full_korean.py`, `init/korean_asr.py` and `26.韩语转中文【可选识别+翻译】.bat`.
- 【Recognition engines】MOSS-Transcribe-Diarize (default, low VRAM, no application needed), Cohere Transcribe 2.0 (fast), MOSS fast quality mode (skips second-opinion consensus while keeping quality translation), Whisper large-v3-turbo / large-v3 (recommended for Korean), optional Haas / Parakeet / Qwen3-ASR comparisons.
- 【Translation models】Sakura-Galtransl-7B-v3.7 recommended; supports GalTransl, Hy-MT3 and Qwen3-VL; single-instance llama.cpp management with Vulkan / CPU.
- 【Songs】BGM / vocal separation, sliding-window recognition, lyric alignment and LRC / SRT / ASS export. Song / OP / ED mode is chosen by the user and defaults to off, never guessed from filename.
- 【Terminology and style memory】Anime terminology, character index, translation memory, lyric style rules and 20 TV series glossaries; TV and adult research presets are strictly isolated.
- 【Categorized output】Output folder names include recognition model, translation model and format; single-language runs write same-name files beside the video; all-language and OCR runs use categorized folders.
- 【Model manager】Configure model paths in the GUI (automatic relative path by default, the whole folder can be copied anywhere), inspect 8 model components, download missing models and runtimes with one click.
- 【Download sources】ModelScope, HF-Mirror and HuggingFace official; automatic mode probes real throughput, picks the fastest source and falls back on failure; Sakura falls back to HF-Mirror / HuggingFace when not listed on ModelScope.
- 【Multi-connection accelerated downloader】Standalone component (启动器\koesub_downloader.py): files are split into 8 MB blocks grabbed dynamically by 8 / 16 / 24 / 32 connections depending on size (≥8 MB / ≥20 MB / ≥256 MB / ≥1.5 GB) with per-block resume. GitHub assets (ffmpeg, llama.cpp Vulkan) only go through acceleration mirrors: each mirror is speed-tested first, only fast mirrors share the load, slow ones are dropped, failures fall back mirror by mirror, and github.com is never contacted directly. The download bar shows progress, MB/s, elapsed and remaining time, and the desktop pet periodically bubbles 「已下载 x 分钟 · 还剩 x 分钟 / 已下载 x.xx GB · 还剩 x.xx GB」.
- 【Appearance and layout】Eight themes (Studio dark, Pure White, Light Blue, Dark Night, Sakura Pink, Dusk Violet, Forest Green, Warm Amber): picking one in the Appearance page applies it in place and saves immediately, with no restart and no loss of the current page or selected options; selectable UI font and size, preferences stored in the gui section of config.json; Alicia, the blonde gold-eyed elf mascot, with Q-style transparent idle / working / happy smile / sad expressions, optional always-on-top desktop pet (drag, right-click to switch or hide) synced with the sidebar avatar; per-widget gold arrow cursor with hand cursor on buttons, comboboxes and lists, never replacing system cursors.
- 【Card-based customizable workspace】Graphite-and-gold professional UI with native menu bar, toolbar and status bar; three workspace presets (Standard, Preview-first, Proofreading-first), hideable sidebar and shortcut card, draggable video/proofreading split persisted across restarts; full shortcuts, context menus, undo/redo, dirty marker and search filter.
- 【Cross-platform GUI】Built with Tkinter; Windows ships KoeSub.exe; macOS / Linux use 启动器/启动图形界面.sh or Python; command-line BAT entries live in the 启动器 subfolder while root KoeSub.bat opens the GUI.
- 【Robustness】All paths derive from the script / EXE directory, no hardcoded drive letters; without ffmpeg or OpenCV the timeline proofreading and export still work; invalid time formats, empty text and missing files show clear messages; closing the window stops playback and releases audio and cursor.

## GUI Quick Start

Before the first run, execute scripts\setup_env.bat once to create the env and env_cohere Python environments (for OCR-only use also run scripts\setup_flowocr.bat). Skip if already configured, or set KOESUB_PYTHON to an existing Python 3.11 environment.

1. Download and extract the latest archive, then run KoeSub.exe or KoeSub.bat in the root folder.

2. In 「生成字幕」 select a video or folder and choose a mode:

   - Full speech recognition + translation
   - Hardcoded subtitle OCR (OCR only, output ASS / SRT / both)
   - Galgame OCR + ASR fusion or dual-track

3. Open 「模型管理」 to set model paths. For first use click 「一键安装模型与运行时」:

   - Required: Sakura translation model, ffmpeg, llama.cpp Vulkan
   - Speech recognition, choose one: existing Cohere C2, or download MOSS 0.9B (no application needed)
   - Hardcoded subtitle OCR, optional: PP-OCRv6 detection and recognition models (requires FlowOCR runtime)
   - Optional: Whisper large-v3, GalTransl-v2.6, Hy-MT3, Haas, CrispASR and other experimental comparisons

4. Click 「开始生成字幕」; the GUI immediately opens the preview and proofreading page, shows cues appearing live, and on completion loads the final subtitle, selects the first cue and prepares audio / waveform for synchronized video, audio and subtitle playback.

5. In the preview page press Play for video with audio, toggle mute, click the timeline to seek, select a cue, edit times and text, click 「应用修改」, then 「导出 SRT」 or 「导出 ASS」 and choose the destination in the save dialog.

6. For fine-grained parameters use the BAT files in the 启动器 subfolder; the Explorer right-click menu can be installed from the GUI.

## Models and Runtimes

- Model weights are not bundled, but the GUI offers user-triggered one-click downloads; startup and command line never download silently.
- See docs/MODELS.en.md for checksums, official URLs and target directories.
- Recommended minimal set: Sakura + ffmpeg + llama.cpp required; choose either C2 or MOSS for speech recognition; PP-OCRv6 and FlowOCR runtime only if hardcoded subtitle OCR is needed.
- Download source options in the model page: Auto (latency probe, fastest first), ModelScope, HF-Mirror, HuggingFace official, with automatic fallback.
- Root config.json contains paths, defaults and gui sections (theme, font, font size, mascot, cursor, download source).

## Command Line Quick Start

Requirements: Windows 10 / 11 x64; 8GB VRAM and 16GB RAM recommended, with 32GB page file. On macOS / Linux install Python 3.11+, Tk and ffmpeg manually.

Windows setup:

```
scripts\setup_env.bat
```

Check models and environment (read-only, no download):

```
env\Scripts\python.exe scripts\check_models.py --all
```

Full MOSS recognition and translation:

```
env\Scripts\python.exe init\full_moss.py "videos\E01.mp4" --mo 1 --fmt srt,ass --mt gal37vk --fix 1
```

OCR only, same-name SRT and ASS output:

```
env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --no-translate --flat --fmt srt,ass --mode page
```

Recognition only, Japanese output:

```
env\Scripts\python.exe init\full_moss.py "videos\E01.mp4" --mo 5 --fmt srt --no-tr
```

Start the GUI from source:

```
env\Scripts\python.exe 启动器\KoeSub_GUI.py
```

Linux / macOS:

```
bash 启动器/启动图形界面.sh
```

## Output Rules

- Single language selection writes a same-name SRT or ASS beside the video, without categorized folders.
- All languages or OCR flows create categorized folders such as 「KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\简体\1.srt」.
- Speech-only folder labels contain only recognition and translation models, without OCR.
- OCR + ASR fusion and dual-track include OCR labels according to the flow; the same-name ASS beside the video is copied from Simplified Chinese ASS.
- Manual exports from the GUI default to 「original_name_edited.srt / .ass」 and never overwrite automatically generated subtitles.

## Measured Results

Native ASR comparison against Japanese reference, CER after removing punctuation and spaces, lower is better:

- MOSS raw: OP 21.4%, ED 2.8%, PV 13.7%, average 12.6%
- Haas-ja-v1.0-f16 GGUF: OP 33.8%, ED 8.3%, PV 12.8%, average 18.3%
- Parakeet ONNX INT8: OP 27.9%, ED 11.8%, PV 19.0%, average 19.6%
- Qwen3-ASR-1.7B: OP 49.8%, ED 6.2%, PV 11.8%, average 22.6%
- MOSS production pipeline with terminology and post-processing: OP 17.4%, ED 0.0%, PV 1.9%, average 6.4%

End-to-end speed on RTX 4060 8GB laptop, Windows 11:

- 24-minute episode, MOSS single pass plus translation: about 6.8 minutes, 408 seconds, 280 cues
- 24-minute episode, full production mode: about 9.4 minutes, 563 seconds, 278 cues
- 3-minute Galgame clip, OCR + C2 fusion: about 37 seconds with cached translation
- 20-second clip, MOSS all-language categorized output: under 1 minute
- MOSS fast quality mode skips second-opinion consensus while keeping quality translation, noticeably faster than full production mode

Model download measurements (GUI "Download missing items", 32-connection dynamic segmentation, home gigabit line):

- Sakura-Galtransl-7B-v3.7 (6.25GB): about 8.8 minutes, peak 13.3MB/s, local merge about 2 minutes
- Cohere Transcribe 2.0 (4.29GB, ModelScope): peak 93.6MB/s, about 1 minute
- PP-OCRv6 det + rec (62MB + 77MB, ModelScope): about 21 seconds, peak 59.1MB/s
- ffmpeg runtime (119.5MB, GitHub mirror): about 70 seconds; llama.cpp Vulkan (31.2MB): about 6 seconds
- All missing items completed in one GUI run, then auto-detected as "3/3 required · 6/6 all ready"

Translation style memory on the same 278-cue episode against human reference subtitles:

- Exact match rate: 4.9% without memory, 28.4% with memory
- Approximate score 80 or above: 14.1% without memory, 39.4% with memory
- Average character similarity: 47.5 without memory, 64.0 with memory

## Hardware Advice

- 4GB VRAM: switch translation to gal4vk (about 3.3GB), use MOSS 0.9B for recognition; do not run OCR and ASR together; close browsers and games.
- 6GB VRAM: gal4vk or hymt7; run one task at a time; test a 10-second to 5-minute clip first.
- 8GB VRAM (3060 Ti / 3060 / 4060) with 16GB RAM and 32GB page file: tested tier, 24-minute episode takes about 7 to 10 minutes; default gal37vk works.
- 12GB or more VRAM with 32GB RAM: larger translation models and safer parallel batches.
- CPU only: only recommend Hy-MT3 30B CPU translation (slow) or hardcoded subtitle OCR; ASR will be slow.

## Common Entries

- Root KoeSub.exe / KoeSub.bat: open the GUI (recommended).
- 启动器\16.正片-MOSS新引擎【日简双语】.bat: MOSS recognition + Sakura translation.
- 启动器\19.正片-Cohere2.0【高速识别+翻译】.bat: Cohere 2.0 recognition + translation.
- 启动器\17.屏幕字-galgame【OCR+翻译】.bat: screen text OCR + translation.
- 启动器\15.文件夹-右键批量【原目录+同名】.bat: folder batch and right-click menu.
- 启动器\06.音乐-OPED【滑窗识别+歌词吸附】.bat: OP / ED lyrics.
- 启动器\08.歌词对齐【强制对齐+文本100%】.bat: forced alignment.
- 启动器\10.翻译-HyMT3【30B+纯CPU】.bat: CPU translation without GPU.
- Entering 0 / 20 / 30 after an option makes following options use default 1; the right-click menu lets the user select song mode (default off, choose 2 for song). Full BAT reference: docs/FILE_MAP.en.md.

## Directory Layout

- KoeSub.exe: packaged Windows GUI (source in 启动器\KoeSub_GUI.py).
- KoeSub.bat: Windows GUI launcher, prefers bundled env, then EXE, then system Python.
- 启动器\: GUI source, compatible launch scripts, all BAT files and right-click scripts.
- init\: recognition, OCR, translation, subtitle export, glossaries and prompts.
- config.json: main configuration with paths, defaults and gui sections.
- docs\: usage, models, architecture, development, testing, file map and GUI screenshots.
- scripts\: setup, environment check, right-click registration and packaging.
- init\models\ and init\flowocr_runtime\: model and FlowOCR runtime directories, not distributed in Git.

Per-file details: docs/FILE_MAP.en.md.

## Environment Variables

- HF_ENDPOINT: Hugging Face mirror, for example https://hf-mirror.com
- HF_TOKEN: download gated or agreement-required models
- LOCALSUB_DEBUG: set to 1 for verbose debug logs
- SUBAUTO_MOSS_CONSENSUS: second opinion, hw for Haas + Whisper, hwq adds Qwen3
- SUBAUTO_FW_GUIDE_OFF: set to 1 to disable Whisper segmentation guide
- SUBAUTO_QWEN_PY: Python interpreter for Qwen3 second opinion
- FLOWOCR_BIN and FLOWOCR_DATA_ROOT: external FlowOCR executable and model directory
- KOESUB_PATHS_MODE, KOESUB_MODELS_DIR, KOESUB_FLOWOCR_RUNTIME: override config.json paths

## Documentation

- Usage: docs/USAGE.en.md
- Architecture: docs/ARCHITECTURE.en.md
- Development and API: docs/DEVELOPMENT.en.md
- Models: docs/MODELS.en.md
- Testing and CER: docs/TESTING.en.md
- File map: docs/FILE_MAP.en.md
- License notices: NOTICE.md
- Chinese: README.md and docs in Chinese

## Search Keywords

Chinese: AI翻译、AI翻译模型、AI本地翻译、AI本地翻译模型、本地AI翻译、离线翻译、AI字幕、AI字幕生成、日语字幕生成、动画字幕、动漫字幕、新番字幕、字幕组工具、Galgame字幕、屏幕字识别、OCR字幕、硬字幕提取、硬字幕OCR、日语语音识别、本地ASR、字幕翻译、日译中、字幕自动翻译、批量字幕、视频预览字幕校对、开源字幕工具、KoeSub.

English: AI translation, AI translation model, local AI translation, local AI translation model, offline translation, AI subtitle generator, anime subtitle generator, Japanese subtitle generator, Japanese ASR, speech recognition, OCR subtitle, hardcoded subtitle extraction, Galgame subtitle, local LLM translation, llama.cpp translation, SRT ASS generator, subtitle editor, fansub toolkit, batch subtitle translation, open-source subtitle tool, KoeSub.

## Third-Party Models and Licenses

- Project code uses MIT License, see LICENSE.
- Model weights are not distributed with the repository and follow their original licenses.
- FlowOCR: GPL-3.0-or-later, executed as a separate process, see NOTICE.md.
- Sakura-Galtransl and GalTransl: CC BY-NC-SA 4.0, non-commercial only.
- Hy-MT3: Apache-2.0; Cohere Transcribe 2.0: Apache-2.0.
- MOSS-Transcribe-Diarize: see model card.
- llama.cpp: MIT; FFmpeg: according to build license.
- PaddleOCR PP-OCRv6 ONNX and PP-OCRv6 models follow PaddlePaddle and original model licenses.
- Read NOTICE.md and each model page before use.

## Disclaimer and Terms

1. This project is for personal study, technical research, Japanese learning and fansub assistance only; it does not provide videos, model weights, bypass tools or infringing content.
2. Commercial use, paid services, resale, piracy distribution, infringing reposts, circumvention of copyright protection and illegal use are strictly prohibited.
3. Users must ensure they have legal rights to videos, audio, subtitles, images and models they process; users bear all copyright, content and legal responsibility.
4. Third-party resources such as models, anime metadata, dictionaries and reference corpora belong to their respective owners; contact the maintainer if content is inappropriate.
5. Adult-oriented research presets are stored separately for ASR noise, colloquial speech and translation robustness research only; disabled by default and isolated from TV glossaries; never distribute to minors or use illegally.
6. Provided as is, without guarantee of recognition or translation accuracy and without professional advice.

## Contributing

1. When opening an issue include Python version, GPU model, executed BAT or command, full error output and GUI screenshot.
2. For new model integration see 「新增识别引擎与翻译模型」 in docs/DEVELOPMENT.md.
3. Run before submitting:

```
env\Scripts\python.exe -m compileall init scripts
env\Scripts\python.exe scripts\check_models.py
```

## Credits

Thanks to OpenMOSS, Cohere Labs, SakuraLLM, Tencent Hunyuan, Qwen, PaddlePaddle, FlowOCR, llama.cpp, faster-whisper, FFmpeg, OpenCC, Aegisub and all fansub and open-source contributors.

## Donate

If KoeSub helps you, a voluntary donation supports maintenance; it does not affect any feature.

![Alipay donate](docs/images/donate_alipay_small.png)

Author: Jamekriss · Issues: https://github.com/Jamekriss/KoeSub/issues