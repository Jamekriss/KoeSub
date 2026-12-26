【KoeSub Models & Directory Guide (English)】

	【KoeSub ships no models and never auto-downloads any model or OCR file.】 Download manually from the official URLs below, put files in the exact directory and rename them as specified. Then run 「scripts\check_models.py --all」.

	Chinese: MODELS.md · Licenses: NOTICE.md（../NOTICE.md）

【1. Minimal vs Recommended vs Full】

	1. Tier：【Minimal】；Manual downloads：MOSS 0.9B + Sakura-Galtransl-7B-v3.7 + ffmpeg + llama.cpp Vulkan；What works：BAT 16: MOSS + translation + classified output
	2. Tier：【Recommended】；Manual downloads：Minimal + Cohere 2.0 + Whisper large-v3 + GalTransl 7B + Hy-MT3 7B + FlowOCR venv + PP-OCRv6 ONNX；What works：BAT 19/20, 17, 22–25, most modes
	3. Tier：【Full】；Manual downloads：Recommended + optional models/tools (Haas, CrispASR, BS-Roformer, Qwen3-Aligner, TW, etc.)；What works：All experiments, lyrics, comparison

After environment setup:

	env\Scripts\python.exe scripts\check_models.py --all

This is 【read-only】 — it never downloads or modifies files.

To change the default translation model (e.g. 「gal37vk」 → 「gal4vk」), output languages, or output directory, edit 【「config.json」】 at the repository root (Section 8). Do not edit BAT files.

【2. Expected directory tree】

	KoeSub/
	└─ init/
	   ├─ models/
	   │  ├─ asr/
	   │  │  ├─ 01_MOSS/
	   │  │  │  └─ MOSS-Transcribe-Diarize-0.9B/             # required (~1.9GB, entire repo)
	   │  │  ├─ 02_Whisper系/whisper/large-v3/               # recommended (~3GB, CT2)
	   │  │  ├─ 03_Qwen3系/                                  # optional
	   │  │  ├─ 04_Haas系/                                   # optional
	   │  │  ├─ 05_NVIDIA_Parakeet系/                        # optional
	   │  │  ├─ 06_其他模型/                                 # optional
	   │  │  ├─ 07.cohere-transcribe-2.0/                    # recommended (~4GB, C2)
	   │  │  └─ 00_工具/CrispASR/crispasr.exe                # optional
	   │  ├─ mt/
	   │  │  ├─ Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf  # required (gal37vk, ~5.8GB)
	   │  │  ├─ GalTransl-7B-v2.6-Q6_K.gguf                  # recommended (gal/galvk, ~6.3GB)
	   │  │  ├─ Galtransl-v4-4B-2601【2026-01-28】.gguf      # recommended optional (gal4vk, ~3.3GB)
	   │  │  ├─ Hy-MT3-7B-Q4_K_M.gguf                        # recommended (hymt7, ~5.1GB)
	   │  │  ├─ Hy-MT3-30B-A3B-IQ2.gguf                      # optional (hymt, ~13GB, CPU)
	   │  │  └─ Qwen3VL-8B-Instruct-Q4_K_M.gguf              # optional
	   │  ├─ runtime/
	   │  │  ├─ ffmpeg.exe                                   # required
	   │  │  ├─ gpu_libs/                                    # optional CUDA 12 DLLs
	   │  │  ├─ llamacpp/llama-server.exe + *.dll            # optional CPU backend
	   │  │  └─ llamacpp-vk/llama-server.exe + *.dll         # required Vulkan backend
	   │  ├─ sep/roformer/                                   # optional vocal separation
	   │  ├─ align/Qwen3-ForcedAligner-0.6B/                 # optional lyric alignment
	   │  └─ ocr/japan_dict.txt                              # optional OCR dictionary
	   ├─ flowocr_runtime/                                   # optional screen-text OCR
	   │  ├─ venv/                                           # created by setup_flowocr.bat (deps only)
	   │  └─ models/
	   │     ├─ PP-OCRv6_medium_det_onnx/
	   │     │  ├─ inference.onnx
	   │     │  └─ inference.yml
	   │     └─ PP-OCRv6_medium_rec_onnx/
	   │        ├─ inference.onnx
	   │        └─ inference.yml
	   └─ vendor_tf/                                         # optional, not shipped; env uses transformers==5.27.1 + torch>=2.6

「init/models/」 and 「init/flowocr_runtime/」 are ignored by Git.

【3. Required components (minimal set)】

【3.1 MOSS-Transcribe-Diarize 0.9B】

	1. Page: https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize
	2. Mirror: 「https://hf-mirror.com/OpenMOSS-Team/MOSS-Transcribe-Diarize」
	3. Target: 「init\models\asr\01_MOSS\MOSS-Transcribe-Diarize-0.9B\」
	4. Download the whole repository; the folder must contain 「model-00000-of-00001.safetensors」, 「config.json」, tokenizer files, and 「modeling_moss_transcribe_diarize.py」.
	5. License: see model card.

【3.2 Sakura-Galtransl-7B-v3.7 (default 「gal37vk」)】

	1. Page: https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7
	2. Download the GGUF file from the Files tab (~5.8GB).
	3. Place and 【rename】 to: 「init\models\mt\Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf」
	4. License: 【CC BY-NC-SA 4.0 (non-commercial)】.
	5. 「init\sub.py」 「MT_MODELS["gal37vk"]」 looks for this exact filename. To use another name, choose another key in 「config.json」 or edit the candidate list in 「sub.py」.

【3.3 FFmpeg】

	1. Download: https://www.gyan.dev/ffmpeg/builds/ (「ffmpeg-release-essentials.zip」) or https://ffmpeg.org/download.html
	2. Put 「bin\ffmpeg.exe」 at 「init\models\runtime\ffmpeg.exe」.

【3.4 llama.cpp Vulkan build】

	1. Releases: https://github.com/ggml-org/llama.cpp/releases
	2. Pick a Windows x64 build (e.g. 「b12864」 or newer):
	3. Vulkan: 「llama-b12864-bin-win-vulkan-x64.zip」
	4. CPU: 「llama-b12864-bin-win-cpu-x64.zip」
	5. Extract the 【entire contents】 (「llama-server.exe」, 「llama.dll」, 「ggml-*.dll」, 「ggml-vulkan.dll」, …) into:
	6. Vulkan → 「init\models\runtime\llamacpp-vk\」
	7. CPU → 「init\models\runtime\llamacpp\」
	8. Verify: 「init\models\runtime\llamacpp-vk\llama-server.exe --version」
	9. Hy-MT3 requires 「b10005+」; use b12864 or newer.

【4. Recommended components】

【4.1 Cohere Transcribe 2.0 (C2 ASR)】

	1. Page: https://huggingface.co/CohereLabs/cohere-transcribe-2.0
	2. Target: 「init\models\asr\07.cohere-transcribe-2.0\」 (keep repository structure; must include 「model.safetensors」, 「config.json」, 「alignment_tokenizer/」).
	3. License: Apache-2.0. Public repository, no HuggingFace login or access request required; tick C2 on the 「模型」 page for one-click download via the speed-tested source.
	4. Runtime: uses the separate 「env_cohere」 created by 「scripts\setup_env.ps1」.

【4.2 faster-whisper large-v3】

	1. Page: https://huggingface.co/Systran/faster-whisper-large-v3
	2. Target: 「init\models\asr\02_Whisper系\whisper\large-v3\」 (keep 「model.bin」, 「config.json」, 「tokenizer.json」, 「vocabulary.txt」, …).
	3. Used for segmentation guidance, second-opinion consensus, gap rescue.

【4.3 GalTransl-7B-v2.6 (「gal」 / 「galvk」)】

	1. Page: https://huggingface.co/SakuraLLM/GalTransl-7B-v2.6
	2. File 「GalTransl-7B-v2.6-Q6_K.gguf」 → 「init\models\mt\GalTransl-7B-v2.6-Q6_K.gguf」.

【4.4 Hy-MT3-7B (「hymt7」)】

	1. Page: https://huggingface.co/tencent/Hy-MT3-7B-GGUF
	2. File 「Hy-MT3-7B-Q4_K_M.gguf」 → 「init\models\mt\Hy-MT3-7B-Q4_K_M.gguf」
	3. 30B: https://huggingface.co/tencent/Hy-MT3-30B-A3B-GGUF → rename quantized file to 「Hy-MT3-30B-A3B-IQ2.gguf」 (about 13GB, CPU-only, slow).

【4.5 FlowOCR screen-text OCR】

【Step 1: runtime only (no model download)】

	scripts\setup_flowocr.bat

Creates 「init\flowocr_runtime\venv」 and installs 「flowocr==1.2.0」; it downloads no model.

【Step 2: manually download 4 PP-OCRv6 files】

	1. Detection repo: https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_det_onnx
	2. 「https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_det_onnx/resolve/main/inference.onnx」
	3. 「https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_det_onnx/resolve/main/inference.yml」
	4. Target: 「init\flowocr_runtime\models\PP-OCRv6_medium_det_onnx\」
	5. Recognition repo: https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx
	6. 「https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx/resolve/main/inference.onnx」
	7. 「https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx/resolve/main/inference.yml」
	8. Target: 「init\flowocr_runtime\models\PP-OCRv6_medium_rec_onnx\」
	9. Mirror: replace 「huggingface.co」 with 「hf-mirror.com」.
	10. Licenses: FlowOCR GPL-3.0-or-later; PP-OCRv6 models Apache-2.0.

【No auto-download:】 「init\flow_ocr.py」 checks these 4 files before launching and exits with missing paths + URLs. This prevents FlowOCR from fetching anything on first run.

【5. Optional components】

	1. 【Haas + CrispASR】: https://github.com/third-intelligence/Haas-ASR and https://github.com/CrispStrobe/CrispASR → place 「haas-ja-v1.0-f16.gguf」 under 「asr\04_Haas系\Haas-ja-v1.0\」 and 「crispasr.exe」 under 「asr\00_工具\CrispASR\」. Enable with 「SUBAUTO_MOSS_CONSENSUS=hw」.
	2. 【Qwen3-ASR】: Hugging Face → 「asr\03_Qwen3系\...」; experimental, separate environment via 「SUBAUTO_QWEN_PY」, enable 「SUBAUTO_MOSS_CONSENSUS=hwq」.
	3. 【BS-Roformer】: weights at 「init\models\sep\roformer\weights\model_bs_roformer_ep_317_sdr_12.9755_fp16.ckpt」, code at 「init\models\sep\roformer\bsroformer\」; missing files are skipped gracefully.
	4. 【Demucs】: 「env\Scripts\python.exe -m pip install demucs」.
	5. 【Qwen3-ForcedAligner-0.6B】: https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B → 「init\models\align\Qwen3-ForcedAligner-0.6B\」.
	6. 【TransWithAI / kotoba / GalTransl-v4 / Qwen3-VL】: see Chinese MODELS.md Section 5.5 for exact target names; the filename convention is identical.

【6. Check (read-only)】

	env\Scripts\python.exe scripts\check_models.py
	env\Scripts\python.exe scripts\check_models.py --all

Exit code 0 = all present; 1 = missing items with expected paths and section references.

【7. Filename quick reference】

	1. 「config.json」 「translate_model」：「gal37vk」 / 「gal37」；File under 「init/models/mt/」：「Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf」
	2. 「config.json」 「translate_model」：「galvk」 / 「gal」；File under 「init/models/mt/」：「GalTransl-7B-v2.6-Q6_K.gguf」
	3. 「config.json」 「translate_model」：「gal4vk」 / 「gal4」；File under 「init/models/mt/」：「Galtransl-v4-4B-2601【2026-01-28】.gguf」
	4. 「config.json」 「translate_model」：「hymt7」；File under 「init/models/mt/」：「Hy-MT3-7B-Q4_K_M.gguf」
	5. 「config.json」 「translate_model」：「hymt」；File under 「init/models/mt/」：「Hy-MT3-30B-A3B-IQ2.gguf」
	6. 「config.json」 「translate_model」：「qwen3vl8bvk」；File under 「init/models/mt/」：「Qwen3VL-8B-Instruct-Q4_K_M.gguf」

【8. Defaults and model paths: edit root 「config.json」】

	{
	  "paths": {
	    "mode": "auto",
	    "models_dir": "",
	    "flowocr_runtime": ""
	  },
	  "defaults": {
	    "translate_model": "gal37vk",
	    "formats": "srt,ass",
	    "output_dir": "字幕输出"
	  }
	}

	1. 【Two path modes】: 「paths.mode = "auto"」 (default) uses the project's own 「init\models\」 and 「init\flowocr_runtime\」. With 「paths.mode = "manual"」, put the full path of your existing 「init\models」 folder in 「paths.models_dir」 (relative to the project root is also accepted) and optionally an existing 「init\flowocr_runtime」 in 「paths.flowocr_runtime」 (blank tries a sibling 「flowocr_runtime」 next to 「models_dir」). Python sources never hard-code a drive letter; absolute paths live only in your local 「config.json」. Temporary overrides: 「KOESUB_PATHS_MODE」, 「KOESUB_MODELS_DIR」, 「KOESUB_FLOWOCR_RUNTIME」. Run 「scripts\check_models.py --all」 to print the active paths.
	2. 「translate_model」: key from the table above; applies to BATs 01–06, 07, 11, 15, 16, 19–25, and the right-click menu. BAT 17 has its own translation menu.
	3. 「asr_engine」: 「cohere」 or 「moss」 for batch/right-click defaults; BATs 22–25 still choose their engine explicitly.
	4. 「main_output_languages」 / 「batch_output_languages」: 「bi」, 「bit」, 「s」, 「t」, 「ja」, 「all」, 「sbi」.
	5. 「formats」, 「output_dir」, 「batch」: defaults used by the main pipelines.
	6. 「translate_preset」: leave at 「11」 unless you know the presets in 「sub.py」.
	7. Explicit CLI flags (「--mt」, 「--preset」, …) override 「config.json」 for one-off runs.
	8. Model 【filenames】 are not changed here — this file selects which already-placed model key to use.
	9. Model weights are 【never bundled or auto-downloaded】; init\models is not part of the repository.
equirements.txt pins 	ransformers==5.14.1 for PyTorch 2.5.x + MOSS compatibility.

【9. Licenses】

Sakura-Galtransl / GalTransl: CC BY-NC-SA 4.0 (non-commercial). FlowOCR: GPL-3.0-or-later. Hy-MT3 / Cohere 2.0 / PP-OCRv6: Apache-2.0. Others: see NOTICE.md（../NOTICE.md）.
