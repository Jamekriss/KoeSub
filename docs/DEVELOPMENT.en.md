【KoeSub Development & API Guide (English)】

	For contributors and integrators: development setup, module APIs, data structures, adding engines/models, testing, and release checklist.

	Chinese: DEVELOPMENT.md · Architecture: ARCHITECTURE.en.md

【1. Development environment】

	scripts\setup_env.bat
	env\Scripts\Activate.ps1
	pip install -r requirements-dev.txt
	env\Scripts\python.exe -m compileall -q init scripts
	env\Scripts\python.exe scripts\check_paths.py

Conventions:

	1. Python 3.11 (main env), Python 3.12/3.13 (FlowOCR venv).
	2. Use 「pathlib.Path」 / 「os.path.join」; 【never hardcode drive letters or absolute paths】 in Python. 「scripts/check_paths.py」 enforces this.
	3. Python files are UTF-8; BAT files are GBK + CRLF.
	4. Output folder names and ASS style names are user-facing contracts; update docs/tests when changing.
	5. Never commit 「运行记录/」, model weights, personal glossaries, videos, or finished subtitles.

【2. Data convention】

All ASR/translation modules use 「list[dict]」:

	seg = {
	    "start": 12.34,       # seconds, float
	    "end": 15.67,         # seconds, float
	    "text": "こんにちは",   # text
	    # optional: src / score / style / speaker / note
	}

「zh_segs」, 「ja_segs」, 「asr_zh」, 「ocr_zh」 all follow this convention. Times are seconds; export helpers format them.

【3. Core module APIs】

	import sys
	from pathlib import Path
	sys.path.insert(0, str(Path("init").resolve()))

【3.1 「paths.py」】

	from paths import start_run, work_dir, log_line, run_cli

	run = start_run("正片MOSS", "E01.mp4", argv=sys.argv)
	work = work_dir("asr")
	log_line("start recognition")

	1. Function：「start_run(kind, target, argv, extra)」；Purpose：Create/reuse run folder, write 「run.log」
	2. Function：「work_dir(sub)」；Purpose：Create and return a work subdirectory
	3. Function：「log_line(msg)」；Purpose：Print and log
	4. Function：「run_cli(kind, argv, fn, extra)」；Purpose：Wrap a CLI entry with timing and logging

【3.2 「subtitle_export.py」】

	from subtitle_export import make_model_tag, catalog_root_name, write_dual_ass
	from pathlib import Path

	tag = make_model_tag(ocr="", asr="MOSS-Transcribe-Diarize-0.9B", mt="Sakura-Galtransl-7B-v3.7-VK")
	print(catalog_root_name("SRT", tag))
	# KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]

	write_dual_ass(asr_zh, ocr_zh, Path("out_dual.ass"), title="E01", ocr_max_len=30)

「publish_single_track(video, zh_segs, ja_segs, log_fn, model_tag)」 creates S/T/S+J/T+J outputs in 「[SRT]」 and 「[ASS]」 classified folders and copies the Simplified ASS next to the video.

【3.3 「moss_asr.py」】

	import moss_asr

	if moss_asr.available():
	    model, proc = moss_asr.load(print)
	    segs = moss_asr.transcribe_wav(
	        path="vocals16.wav", model=model, proc=proc, lang="ja",
	        target=170.0, maxlen=220.0, log=print, glossary=None,
	        vocal_ref=None, gap_rescue=False,
	    )
	    moss_asr.unload(model)

Model path is fixed at 「init/models/asr/01_MOSS/MOSS-Transcribe-Diarize-0.9B」. Do not load faster-whisper in the same process (CUDA conflict); use 「fw_consensus.py」 as a subprocess.

【3.4 「cohere_asr.py」】

Run in 「env_cohere」:

	env_cohere\Scripts\python.exe init\cohere_asr.py --wav vocals16.wav --out c2.json --language ja --gap 0.42

Output JSON: 「{"segments": [{"start": 1.23, "end": 4.56, "text": "..."}]}」.

【3.5 Translation 「sub.py」 + 「llama_srv.py」】

	import sub as S

	tr = S.Translator("gal37vk", preset="11")
	try:
	    text = tr("こんにちは")                 # single line
	    segs = [{"start": 1.0, "end": 2.5, "text": "ありがとう"}]
	    S.translate_segs(segs, tr, batch=8)     # batch translation
	finally:
	    tr.close()                              # stop server and release VRAM

Direct server management:

	from llama_srv import ensure_server, stop_server, shutdown_all

	handle = ensure_server(
	    bin_path=r"init\models\runtime\llamacpp-vk\llama-server.exe",
	    gguf=r"init\models\mt\Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf",
	    port=8089, server_args=["-c", "4096", "--no-warmup"],
	    timeout=120, log=print, tag="gal37vk",
	)
	stop_server(handle, 8089, print)
	shutdown_all(print)

【3.6 Style memory 「style_memory.py」】

	import style_memory as SM

	SM.set_active_series("series_name")
	block = SM.prompt_suffix("series_name")   # "" when no data
	examples = SM.retrieve_examples(["こんにちは"], "series_name", top_k=3)

【3.7 Post-processing】

	import dict_names as DN

	DN.set_lang("s")                 # s = Simplified, t = Traditional
	fixed = DN.fix_ja("wrong text")
	protected, table = DN.protect("守護者")
	text, missing = DN.restore(translated, table)

	import asr_postfix as AP
	rules = AP.load_rules(src="E01.mp4")
	segs = AP.merge_broken_continuations(segs)

【3.8 OCR 「flow_ocr.py」】

Use CLI for normal operation; reusable helpers include 「parse_srt」, 「write_bilingual_ass」, 「load_terms」, 「apply_ocr_fix」, 「apply_trans_fix」, 「resolve_runtime」.

【3.9 Fusion 「galgame_combo.py」】

	from galgame_combo import load_ocr_segments, load_asr_segments, fuse_segments

	ocr = load_ocr_segments(ocr_dir, "E01")
	asr = load_asr_segments(asr_dir, "E01", allow_fallback=True)
	fused = fuse_segments(ocr, asr, backend="moss", overlays=None)

Dual-track mode bypasses 「fuse_segments」 and calls 「write_dual_ass」.

【4. Adding an ASR engine】

1. Place the model under 「init/models/asr/<category>/」; document source and license in 「docs/MODELS.en.md」.
2. Create 「init/my_asr.py」 with 「available()」, 「load()」, 「transcribe_wav()」, 「unload()」, returning 「[{start,end,text}]」.
3. Call it from 「full_moss.py」 or a new 「full_xxx.py」.
4. Add the label to 「subtitle_export.ASR_MODEL_LABELS」.
5. Add a check entry to 「scripts/check_models.py」 and update README.

【5. Adding a translation model】

1. Place the GGUF in 「init/models/mt/」 with a stable filename.
2. Register it in 「sub.py」 (「VKSRV["models"]」 for Vulkan, 「HYMT」 for Hy-MT3-style, or CPU 「MT_MODELS」).
3. Add its label to 「subtitle_export.MT_MODEL_LABELS」.
4. Set 「defaults.translate_model」 in root 「config.json」 to the new key to make it the default for all BATs (「init/settings.py」 supplies argparse defaults; explicit 「--mt」 still overrides).
5. Verify with 「scripts/check_models.py」 and a short test clip.

【6. Adding a BAT entry】

1. Copy an existing BAT (keep GBK/CRLF).
2. Keep root detection (「set "PY=%~dp0env\Scripts\python.exe"」 and 「cd /d "%~dp0"」).
3. Call the existing Python entry; do not put logic in BAT.
4. Register it in 「docs/FILE_MAP.en.md」 and README table.

【7. Testing】

	env\Scripts\python.exe -m compileall -q init scripts
	env\Scripts\python.exe scripts\check_paths.py
	env\Scripts\python.exe scripts\check_models.py --all

	env\Scripts\python.exe -c "import sys; sys.path.insert(0,'init'); import subtitle_export; print(subtitle_export.make_model_tag('','MOSS-Transcribe-Diarize-0.9B','Sakura-Galtransl-7B-v3.7-VK'))"

End-to-end check:

1. Create a 3-minute clip under 「测试素材\」.
2. Run BAT 「16」, 「19」, 「17」, 「22」, 「23」, 「24」, 「25」.
3. Confirm 8 classified files + byte-identical 「<video>.ass」 next to the video.
4. Regression-test 「init\lyrics_align.py」 and 「init\retranslate_ass.py」.

【8. Release checklist】

	1. [ ] 「git status」 contains no models, logs, test videos, personal glossaries, 「Changes.txt」, 「AGENTS.txt」
	2. [ ] 「scripts/check_paths.py」 passes (no absolute paths in Python)
	3. [ ] both Chinese and English docs updated
	4. [ ] 「compileall」 passes
	5. [ ] README clone URL matches the repository
	6. [ ] 「NOTICE.md」 lists third-party licenses
	7. [ ] release zip excludes 「env/」, 「init/models/」, 「init/flowocr_runtime/」

【9. Style guidelines】

	1. Small functions with single responsibility; entries only parse args and orchestrate.
	2. Every new function has a short docstring explaining inputs/outputs.
	3. No cloud APIs, no telemetry, no registry writes except the explicit right-click installer.
	4. Error messages tell users what is missing and how to fix it.
	5. Update docs when changing output folders, styles, or model labels.

【11. Model path resolution API (「init/settings.py」)】

Every entry script must obtain model/runtime paths from 「settings」; never hard-code drive letters in Python sources:

	import settings as ST

	ST.paths_mode()          # -> "auto" or "manual" (override with KOESUB_PATHS_MODE)
	ST.models_root()         # -> Path: model root (auto: init/models; manual: paths.models_dir from config.json)
	ST.model_path("runtime", "ffmpeg.exe")   # -> Path: join under the model root
	ST.flowocr_runtime()     # -> Path: FlowOCR runtime (auto: init/flowocr_runtime; manual: paths.flowocr_runtime first)
	ST.paths_summary()       # -> {"mode", "models_dir", "flowocr_runtime"} for logs/check scripts
	ST.default("translate_model")            # -> read a defaults field from config.json

	1. In 「paths.mode="manual"」, 「models_dir」 / 「flowocr_runtime」 may be absolute or relative to the project root; 「~」 and environment variables are expanded.
	2. Precedence: explicit environment variables (「KOESUB_MODELS_DIR」 / 「KOESUB_FLOWOCR_RUNTIME」 / 「KOESUB_PATHS_MODE」) > manual values in 「config.json」 > project defaults.
	3. Follow 「scripts/check_models.py」 when adding scripts: call 「ST.model_path(...)」 and print the resolved path in error messages.
