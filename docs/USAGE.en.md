【KoeSub Usage Guide (English)】

	For first-time users: installation, model download, first subtitle, right-click batch processing, Galgame OCR + ASR fusion, lyric alignment, and troubleshooting.

	Chinese: USAGE.md · Home: README.en.md（../README.en.md） · GitHub: https://github.com/Jamekriss/KoeSub

【Compliance notice】

	1. This project is provided only for personal learning, technical research, Japanese study and subtitle production assistance. Commercial use, paid services, piracy distribution, unauthorized reposting or any illegal use is strictly prohibited.

	2. Users must confirm that they have lawful rights to every video, audio file, subtitle and model they process. See NOTICE.md for third-party licenses.

【1. What is it good for?】

	1. Japanese anime / PV / OP / ED without subtitles
	2. Galgame cutscenes / recordings (dialogue box text plus voice)
	3. Bilingual subtitles (Japanese + Chinese)
	4. Batch processing an entire folder
	5. Comparing ASR / translation models and measuring CER

Not intended for cloud collaboration, live simultaneous interpretation, or 100% human-grade delivery. Treat KoeSub as a fast, controllable first-pass tool.

【2. Before installation】

【2.1 Hardware】

	1. Windows 10/11 64-bit
	2. NVIDIA GPU, tested on RTX 3060 Ti 8GB VRAM, 8GB+ VRAM recommended, with current driver
	3. 16GB+ RAM, 32GB virtual memory, 30GB+ free disk
	4. Python 3.11 for the main environment; Python 3.12 or 3.13 for FlowOCR
	5. Git optional

【2.2 Install Python】

Download Python 3.11 x64 for Windows, check 【Add python.exe to PATH】, then:

	py -3.11 --version

【2.3 Get the code】

	git clone https://github.com/Jamekriss/KoeSub.git
	cd KoeSub

Avoid non-ASCII paths for the installation directory.

【3. Install environments】

Double-click 「scripts\setup_env.bat」, or run:

	powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1
	powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1 -SkipCohere
	scripts\setup_flowocr.bat

Created environments:

	1. 「env\」 — main environment (Python 3.11, PyTorch CUDA 12.1, runtime dependencies)
	2. 「env_cohere\」 — isolated Cohere Transcribe 2.0 environment
	3. 「init\flowocr_runtime\venv\」 — FlowOCR environment

If you use a different CUDA version, install PyTorch manually first and then run 「env\Scripts\python.exe -m pip install -r requirements.txt」.

【4. Download and place models manually (no auto-download)】

	KoeSub 【ships no weights and never silently auto-downloads any model or OCR file at startup or recognition】. Downloads only start when you tick items on the GUI 【Models】 page and click 【One-click install】; auto speed test or a fixed ModelScope / HF-Mirror / HuggingFace source can be chosen. 「setup_*.bat」 only installs Python dependencies; 「scripts\check_models.py」 is read-only.

【4.1 Minimal set (enough for BAT 16)】

Full URLs/sizes: MODELS.en.md.

	1. Component：MOSS-Transcribe-Diarize 0.9B；Source：https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize；Place at：「init\models\asr\01_MOSS\MOSS-Transcribe-Diarize-0.9B\」；Name / requirement：whole repo, incl. 「model-00000-of-00001.safetensors」
	2. Component：Sakura-Galtransl-7B-v3.7；Source：https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7；Place at：「init\models\mt\」；Name / requirement：rename to 「Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf」
	3. Component：FFmpeg；Source：https://www.gyan.dev/ffmpeg/builds/；Place at：「init\models\runtime\ffmpeg.exe」；Name / requirement：「bin\ffmpeg.exe」 from essentials zip
	4. Component：llama.cpp Vulkan；Source：https://github.com/ggml-org/llama.cpp/releases；Place at：「init\models\runtime\llamacpp-vk\」；Name / requirement：whole build: 「llama-server.exe」 + DLLs (e.g. 「llama-b12864-bin-win-vulkan-x64.zip」)

Mirror in mainland China: replace 「huggingface.co」 with 「hf-mirror.com」.

【4.2 Recommended / OCR components】

	1. Cohere 2.0, Whisper large-v3, GalTransl 7B, Hy-MT3 7B → Section 4 of MODELS.en.md for folders and filenames.
	2. FlowOCR screen-text OCR:
  1. run 「scripts\setup_flowocr.bat」 (installs 「flowocr==1.2.0」 only);
  2. manually download PP-OCRv6 det/rec 「inference.onnx」 + 「inference.yml」 into 「init\flowocr_runtime\models\PP-OCRv6_medium_det_onnx\」 and 「PP-OCRv6_medium_rec_onnx\」;
  3. if missing, 「flow_ocr.py」 / 「galgame_combo.py」 print the missing files and URLs and exit — 【they do not download】.

【4.3 Verify】

	env\Scripts\python.exe scripts\check_models.py
	env\Scripts\python.exe scripts\check_models.py --all

The checker is read-only and prints expected paths plus the relevant docs section.

【4.4 Configuration: defaults and the two model-path modes】

Edit the root 「config.json」:

	{
	  "paths": {
	    "mode": "auto",
	    "models_dir": "",
	    "flowocr_runtime": ""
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
	    "source_language": "ja"
	  }
	}

	1. 「paths.mode = "auto"」 (default): uses 「init\models\」 and 「init\flowocr_runtime\」 inside the project; place models there as shown in MODELS.en.md.
	2. 「paths.mode = "manual"」: uses your existing model folders. Set 「models_dir」 to the full path of an 「init\models」 folder (absolute path or relative to the project root) and 「flowocr_runtime」 to an 「init\flowocr_runtime」 folder; if 「flowocr_runtime」 is blank, a sibling 「flowocr_runtime」 next to 「models_dir」 is tried. No Python source file hard-codes a drive letter; absolute paths stay only in your local 「config.json」.
	3. Temporary environment overrides: 「KOESUB_PATHS_MODE」, 「KOESUB_MODELS_DIR」, 「KOESUB_FLOWOCR_RUNTIME」.
	4. 「defaults.translate_model」 accepts any installed key such as 「gal37vk」, 「galvk」, 「gal4vk」, 「hymt7」, 「hymt」 (file names in section 7 of MODELS.en.md).
	5. BATs 01–06, 07, 11, 15, 16, 19–25 and the right-click menu use these defaults (BAT 17 has its own translation menu). Explicit 「--mt gal4vk」 overrides 「config.json」.
	6. For a brand-new model file, add a 「key -> (display name, [relative path])」 entry to 「MT_MODELS」 in 「init/sub.py」, then put the key in 「config.json」.
	7. After editing, run 「env\Scripts\python.exe scripts\check_models.py --all」 to print the active mode, resolved directories, and component readiness.

【5. First subtitle】

【5.1 Drag and drop】

Drag 「E01.mp4」 onto 「启动器\16.正片-MOSS新引擎【日简双语】.bat」.

Or:

	启动器\16.正片-MOSS新引擎【日简双语】.bat "videos\E01.mp4"

Default: MOSS-Transcribe-Diarize-0.9B + Sakura-Galtransl-7B-v3.7 Vulkan + Simplified+Japanese output.

【5.2 Language selection】

	1. Language ID：1；Output：Simplified + Japanese
	2. Language ID：2；Output：Traditional + Japanese
	3. Language ID：3；Output：Simplified only
	4. Language ID：4；Output：Traditional only
	5. Language ID：5；Output：Japanese only
	6. Language ID：6；Output：All (Simplified / Traditional / S+J / T+J / Japanese)

Single-language mode 「1」–「5」 writes 「<video>.srt」 / 「<video>.ass」 next to the video.
Mode 「6」 creates classified folders:

	KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]
	└─ 简体 / 繁体 / 简日双语 / 繁日双语 / 日语
	KoeSub AI翻译[...][ASS]
	└─ 简体 / 繁体 / 简日双语 / 繁日双语 / 日语
	E01.ass   ← copied from ASS\简体\E01.ass

【5.3 Folder batch + right-click】

1. Run 「启动器\右键_选择模式.bat」 or 「scripts\install_right_click.ps1」.
2. Right-click in a folder → KoeSub 生成字幕 → choose engine, language, format.
3. Or drag a folder onto 「启动器\15.文件夹-右键批量【原目录+同名】.bat」.

【6. Main modes】

	1. Mode：Default；Entry：「16」；ASR：MOSS + optional rescue/consensus；Translation：Sakura v3.7；Use case：TV anime, films
	2. Mode：Fast；Entry：「19」 / 「20」；ASR：Cohere 2.0；Translation：Sakura v3.7；Use case：Clean speech
	3. Mode：MOSS draft；Entry：「21」；ASR：MOSS, skip BS/consensus；Translation：Sakura v3.7；Use case：Quick preview
	4. Mode：C2 draft；Entry：「20」；ASR：Cohere 2.0, skip BS/consensus；Translation：Sakura v3.7；Use case：Quick preview
	5. Mode：OCR only；Entry：「17」；ASR：FlowOCR PP-OCRv6；Translation：Optional；Use case：Galgame text-only screens
	6. Mode：OCR + MOSS fused；Entry：「22」；ASR：OCR + MOSS complementary；Translation：Sakura v3.7；Use case：Galgame with voice + text
	7. Mode：OCR + C2 fused；Entry：「23」；ASR：OCR + Cohere 2.0；Translation：Sakura v3.7；Use case：Same, faster
	8. Mode：OCR + MOSS dual；Entry：「24」；ASR：OCR + MOSS both kept；Translation：Sakura v3.7；Use case：Manual compare
	9. Mode：OCR + C2 dual；Entry：「25」；ASR：OCR + Cohere 2.0 both kept；Translation：Sakura v3.7；Use case：Manual compare
	10. Mode：OP/ED lyrics；Entry：「06」 / 「06B」；ASR：Sliding-window/music；Translation：Sakura v3.7；Use case：Songs, PV
	11. Mode：Forced alignment；Entry：「08」；ASR：Qwen3-ForcedAligner；Translation：—；Use case：Existing Japanese lyrics
	12. Mode：CPU translation；Entry：「10」；ASR：—；Translation：Hy-MT3 30B；Use case：No dGPU / experiments

【6.1 Fusion vs dual-track】

	1. 【Fusion (「22」/「23」)】: keeps one track. When OCR and ASR overlap, chooses the more complete sentence and removes duplicates; text-only or voice-only segments are kept.
	2. 【Dual (「24」/「25」)】: keeps both on the same timeline. 「Default」 = ASR, 「Default1」 = OCR, no comparison or dropping. OCR lines over 30 characters are wrapped (「--linebreak 30」).
	3. Dual output folders: dual-track ASS Simplified/Traditional goes to 「[百度飞桨PP-OCRv6识别+ASR识别+翻译][ASS]」; pure ASR SRT and bilingual ASS go to 「[ASR识别+翻译][SRT]」 or 「[ASS]」 without the OCR label. The ASS beside the video is a copy of the dual-track Simplified ASS.

Styles are defined in 「init\ass_global_styles.txt」.

【7. CLI reference】

Run from the repository root with 「env\Scripts\python.exe」.

【7.1 「init\full_moss.py」】

	env\Scripts\python.exe init\full_moss.py "videos\E01.mp4" --mo 1 --fmt srt,ass --mt gal37vk --outdir auto

	1. Parameter：input；Description：Video or audio；Default：required
	2. Parameter：「--mo」；Description：「1」 S+J, 「2」 T+J, 「3」 S, 「4」 T, 「5」 J, 「6」 all; also 「sbi」/「all」；Default：「1」
	3. Parameter：「--fmt」；Description：「srt」, 「ass」, 「lrc」, 「srt,ass」；Default：「srt」
	4. Parameter：「--mt」；Description：「gal37vk」, 「gal26」, 「galvk」, 「hymt7」, 「hymt30」, 「qwen3vl8bvk」… (see 「sub.py」)；Default：「gal37vk」
	5. Parameter：「--preset」；Description：Translation style preset；Default：「11」
	6. Parameter：「--batch」；Description：Translation batch size；Default：auto
	7. Parameter：「--no-tr」；Description：Recognition only；Default：off
	8. Parameter：「--flat」；Description：Flat same-directory output；Default：off
	9. Parameter：「--outdir」；Description：Override working/output dir；Default：auto
	10. Parameter：「--song」 / 「--sep」 / 「--no-sep」；Description：Song handling / vocal separation；Default：auto
	11. Parameter：「--fix "wrong=right;..."」；Description：Temporary ASR fixes；Default：empty
	12. Parameter：「--vocals」, 「--fwguide」；Description：Reuse separated vocals / Whisper guide；Default：empty
	13. Parameter：「--chunk」, 「--maxlen」；Description：Chunk length / max unit length；Default：auto

【7.2 「init\flow_ocr.py」】

	env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --mt gal37vk --fmt ass
	env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --start 90 --end 150 --no-translate
	env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --reuse --mt all
	env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --device cpu --quality fast

	1. Parameter：video；Description：Video file or folder；Default：required
	2. Parameter：「--start」 / 「--end」 / 「--duration」；Description：Time range in seconds；Default：0 / +60 / 0
	3. Parameter：「--outdir」；Description：Working directory；Default：「<video dir>\屏幕字\<stem>」
	4. Parameter：「--quality」；Description：「high」 / 「default」 / 「fast」；Default：「default」
	5. Parameter：「--fps」；Description：Sampling FPS；Default：per quality
	6. Parameter：「--device」；Description：「auto」 / 「gpu」 / 「cpu」；Default：「auto」
	7. Parameter：「--lang」；Description：「zh」 / 「ko」 / 「ru」 / 「th」 / 「auto」；Default：「zh」
	8. Parameter：「--mt」；Description：Model key, comma list, or 「all」；Default：「gal37vk」
	9. Parameter：「--no-translate」 / 「--reuse」；Description：Recognition only / reuse OCR；Default：off
	10. Parameter：「--mode」；Description：「track」 or 「page」；Default：「track」
	11. Parameter：「--small-text」；Description：「off」 / 「auto」 / 「on」；Default：「auto」
	12. Parameter：「--rec-pad-x」；Description：Horizontal padding (line-height multiples)；Default：「0」
	13. Parameter：「--no-recheck」；Description：Disable recheck；Default：off
	14. Parameter：「--extra」；Description：Extra args passed to FlowOCR；Default：empty

【7.3 「init\galgame_combo.py」】

	env\Scripts\python.exe init\galgame_combo.py "videos\record.mp4" --backend moss
	env\Scripts\python.exe init\galgame_combo.py "videos\record.mp4" --backend cohere --no-translate
	env\Scripts\python.exe init\galgame_combo.py "videos\record.mp4" --backend moss --mode dual
	env\Scripts\python.exe init\galgame_combo.py "videos\record.mp4" --backend cohere --ocr-dir out\ocr --asr-dir out\asr

	1. Parameter：video；Description：Input video；Default：required
	2. Parameter：「--backend」；Description：「moss」 / 「cohere」；Default：「moss」
	3. Parameter：「--mode」；Description：「fuse」 / 「dual」；Default：「fuse」
	4. Parameter：「--dual-track」；Description：Alias of 「--mode dual」；Default：off
	5. Parameter：「--linebreak」；Description：OCR wrap width；Default：「30」
	6. Parameter：「--outdir」, 「--ocr-dir」, 「--asr-dir」；Description：Output / reuse dirs；Default：auto
	7. Parameter：「--mt」, 「--no-translate」, 「--fresh」, 「--tag」；Description：As named；Default：—

【7.4 「init\full_cohere.py」】

Same style as 「full_moss.py」:

	env\Scripts\python.exe init\full_cohere.py "videos\E01.mp4" --mo 1 --fmt srt,ass --mt gal37vk

【7.5 「init\batch_queue.py」】

	env\Scripts\python.exe init\batch_queue.py "videos\合集" --engine moss --mo 6 --fmt srt,ass --same-dir --par 2 --rec

	1. Parameter：folder；Description：Folder to process
	2. Parameter：「--engine」；Description：「cohere」 / 「moss」 / 「tw」
	3. Parameter：「--mo」；Description：「1」, 「13」, 「123」, 「6」, 「sbi」, 「all」
	4. Parameter：「--fmt」；Description：「srt」, 「ass」, 「srt,ass」, 「lrc」, 「all」
	5. Parameter：「--mt」；Description：Translation model
	6. Parameter：「--same-dir」；Description：Write to each video's folder; all-language gets classified folders
	7. Parameter：「--flat」；Description：Force same-name output
	8. Parameter：「--par」；Description：Parallel separation processes (2 for 16GB RAM)
	9. Parameter：「--rec」, 「--force」, 「--no-sep」；Description：Recursive / rerun / skip separation

【7.6 「init\lyrics_align.py」】

	env\Scripts\python.exe init\lyrics_align.py "videos\OP.mp4" "videos\OP_lyrics.txt" --sep --outdir out

【7.7 Others】

	env\Scripts\python.exe init\retranslate_ass.py "old.ass" --out "new.ass" --mt gal37vk
	env\Scripts\python.exe init\subtitle_qa.py "out_dir" --json
	env_cohere\Scripts\python.exe init\cohere_asr.py --wav test.wav --out test.json --language ja

【8. Environment variables】

	1. Variable：「HF_ENDPOINT」；Value：「https://hf-mirror.com」；Purpose：Hugging Face mirror
	2. Variable：「HF_TOKEN」；Value：「hf_xxx」；Purpose：Gated model download
	3. Variable：「SUBAUTO_MOSS_CONSENSUS」；Value：「hw」 / 「hwq」 / empty；Purpose：Second-opinion consensus
	4. Variable：「SUBAUTO_FW_GUIDE_OFF」；Value：「1」；Purpose：Disable Whisper segmentation guide
	5. Variable：「SUBAUTO_MOSS_ASR_FIX」；Value：「0」；Purpose：Disable series 「asr_fix.tsv」
	6. Variable：「SUBAUTO_QWEN_PY」；Value：python.exe path；Purpose：Qwen3 interpreter
	7. Variable：「FLOWOCR_BIN」, 「FLOWOCR_DATA_ROOT」；Value：paths；Purpose：External FlowOCR
	8. Variable：「SUBAUTO_LEX_DIR」；Value：path；Purpose：Override lexicon directory
	9. Variable：「SUBAUTO_LEXICON_HINTS」；Value：「0」；Purpose：Disable lexicon hints
	10. Variable：「SUBAUTO_LYRIC_STYLE」；Value：「0」；Purpose：Disable lyric style prompt
	11. Variable：「SUBAUTO_ASR_DEBUG_JSON」；Value：path；Purpose：Dump ASR debug JSON

【9. Styles and customization】

【9.1 Global ASS styles】

Edit 「init\ass_global_styles.txt」. Default font is 方正准圆_GBK; replace it with a font installed on your machine if needed.

【9.2 OCR wrapping】

Use 「--linebreak 30」 (default) or another width.

【9.3 Per-series glossary / style】

Create 「init\vocab\series\<series>\」:

	1. 「terms.tsv」: 「ja<TAB>zh<TAB>bad_zh<TAB>type<TAB>note」
	2. 「asr_fix.tsv」: 「wrong<TAB>correct」
	3. 「style.md」: tone, names, forbidden translations
	4. 「reference_pairs.tsv」: 「ja<TAB>zh<TAB>note」

All optional. See 「init\vocab\series\README.md」.

【10. FAQ】

【BAT closes immediately / Python not found】 — Run 「env\Scripts\python.exe --version」; if 「env」 is missing, run 「scripts\setup_env.bat」.

【Missing ffmpeg / llama-server】 — Place them at 「init\models\runtime\ffmpeg.exe」 and 「init\models\runtime\llamacpp-vk\llama-server.exe」 (with all DLLs).

【CUDA out of memory】 — Lower 「--batch」, use a smaller translation model, use draft BAT 「20」/「21」, close other GPU apps.

【FlowOCR runtime missing】 — Run 「scripts\setup_flowocr.bat」, or set 「FLOWOCR_BIN」 / 「FLOWOCR_DATA_ROOT」.

【Why no classified folders for single-language mode?】 — Intentional: single-language selection writes flat next to the video; only “All languages” (ID 6) creates classified folders and copies the Simplified ASS.

【Can I use Sakura/GalTransl commercially?】 — No; they are CC BY-NC-SA 4.0. Use Hy-MT3 (Apache-2.0) and verify the model card.

【Garbled BAT?】 — BAT files are intentionally GBK + CRLF; do not convert them to UTF-8.

【OCR without CUDA?】 — Yes: 「--device cpu」; translation can use CPU Hy-MT3, but much slower.

【11. Uninstall / cleanup】

	1. Remove 「env\」, 「env_cohere\」, 「init\flowocr_runtime\」 to reclaim Python environments.
	2. Remove model files to reclaim 30GB+; keep 「init\models\README.md」.
	3. Run 「scripts\uninstall_right_click.ps1」 to remove the right-click menu.
	4. 「运行记录/」 can be deleted at any time.

【12. Next steps】

	1. ARCHITECTURE.en.md — implementation details
	2. DEVELOPMENT.en.md — APIs and extension guide
	3. MODELS.en.md — full model tree and links
	4. TESTING.en.md — benchmarks and reproduction
