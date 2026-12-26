【KoeSub File Map (English)】

	Explains every directory and file: what it is, when it is used, and how to invoke it.

	Chinese: FILE_MAP.md · Home: README.en.md（../README.en.md）

【1. Repository root】

	1. File / directory：「README.md」 / 「README.en.md」；Purpose：Chinese (default) and English project home pages
	2. File / directory：「LICENSE」；Purpose：MIT for project code
	3. File / directory：「NOTICE.md」；Purpose：Third-party models/runtimes and licenses
	4. File / directory：「.gitignore」；Purpose：Excludes envs, models, logs, personal glossaries, subtitle/video outputs
	5. File / directory：「requirements*.txt」；Purpose：Main, Cohere, FlowOCR, and dev dependencies
	6. File：「KoeSub.bat」；Purpose：One-click GUI launcher in the repo root（runs 「启动器/KoeSub_GUI.py」）
	7. Directory：「启动器/」；Purpose：GUI script plus all 28 detailed BAT entry points grouped out of the root
	8. File：「启动器/KoeSub_GUI.py」；Purpose：Tkinter GUI: pick video/folder, mode, engine, format, live logs
	9. File：「启动器/右键_选择模式.bat」；Purpose：Explorer right-click / drag entry for engine, language, format selection
	10. File / directory：「docs/」；Purpose：Usage, architecture, development, models, testing, file map (ZH/EN)
	11. File / directory：「scripts/」；Purpose：Environment setup, model checks, right-click registration
	12. File / directory：「init/」；Purpose：Python source, configs, prompts, blank glossary templates, model directory

【The 28 BAT entry points (under 「启动器」)】

	1. BAT：「01」；Purpose：Legacy TW recognition + GalTransl translation, S+J
	2. BAT：「01B」；Purpose：TW precise track + Whisper v3 short-sentence recall
	3. BAT：「02」 / 「03」；Purpose：TW recognition, Simplified / Traditional only
	4. BAT：「04」；Purpose：TW recognition, interactive output options
	5. BAT：「05」；Purpose：Skip separation; Whisper large-v3 direct recognition
	6. BAT：「06」 / 「06B」；Purpose：OP/ED songs: sliding-window recognition + lyric timing snap / TW variant
	7. BAT：「07」；Purpose：Folder batch: parallel separation, sequential ASR/translation
	8. BAT：「08」；Purpose：Forced alignment for existing Japanese lyrics
	9. BAT：「09」；Purpose：Backfill TSV edits into SRT
	10. BAT：「10」；Purpose：Hy-MT3 30B CPU translation
	11. BAT：「11」–「14」；Purpose：Legacy menu / sub.py / wizard / song entries
	12. BAT：「15」；Purpose：Folder batch + right-click, per-language/format output
	13. BAT：「16」；Purpose：【Default】: MOSS + Sakura, S+J
	14. BAT：「17」；Purpose：FlowOCR screen text + translation
	15. BAT：「18」；Purpose：Comparison preview video (optional reference/mask)
	16. BAT：「19」 / 「20」；Purpose：Cohere 2.0 standard / fast draft
	17. BAT：「21」；Purpose：MOSS fast draft
	18. BAT：「22」 / 「23」；Purpose：OCR + MOSS / OCR + C2 【fusion】
	19. BAT：「24」 / 「25」；Purpose：OCR + MOSS / OCR + C2 【dual-track】 (「Default」 ASR, 「Default1」 OCR)

【2. 「scripts/」】

	1. File：「setup_env.bat」 / 「setup_env.ps1」；Purpose：Create 「env」, 「env_cohere」, install PyTorch CUDA 12.1 + deps
	2. File：「setup_flowocr.bat」；Purpose：Create 「init/flowocr_runtime/venv」, install 「flowocr==1.2.0」
	3. File：「check_models.py」；Purpose：Read-only model/runtime/OCR completeness check; missing items print expected paths and 「docs/MODELS.en.md」 section; 【never downloads】
	4. File：「check_models.py」；Purpose：Read-only completeness check for minimal/recommended sets
	5. File：「check_paths.py」；Purpose：Fails if Python source contains drive-letter absolute paths
	6. File：「install_right_click.ps1」 / 「uninstall_right_click.ps1」；Purpose：Register/remove Explorer right-click menu

【3. 「init/」 top-level configs】

	1. File：「config.json」 (repo root)；Purpose：【Primary config】: default translation model key, preset, ASR engine, output languages/formats/dir, batch, OCR label/wrap. Read by 「init/settings.py」
	2. File：「settings.py」；Purpose：Loads root 「config.json」, exposes 「get()/default()」, falls back to built-in defaults
	3. File：「config.ini」；Purpose：Legacy compatibility config for 「sub.py」
	4. File：「profiles.ini」；Purpose：Hardware/translation presets (「--preset 11」)
	5. File：「ass_global_styles.txt」；Purpose：ASS style template (「Default」 speech, 「Default1」 OCR)
	6. File：「prompts/proofread_leader.md」；Purpose：Proofreading prompt template

【4. 「init/」 pipelines and recognition】

	1. File：「full_moss.py」；Purpose：MOSS main pipeline CLI
	2. File：「full_cohere.py」；Purpose：Cohere 2.0 main pipeline CLI
	3. File：「full_moss_series.py」；Purpose：Series/episode MOSS entry used by 「galgame_combo.py」
	4. File：「full.py」；Purpose：Legacy TW/multi-model recognition, comparison, lyric options
	5. File：「flow_ocr.py」；Purpose：FlowOCR screen-text pipeline (sampling, OCR, timing, translation, ASS)
	6. File：「flow_recheck.py」；Purpose：OCR recheck/re-read helper
	7. File：「galgame_combo.py」；Purpose：OCR + ASR fusion/dual-track
	8. File：「batch_queue.py」；Purpose：Folder batch queue + classified output
	9. File：「moss_asr.py」；Purpose：MOSS loading, chunked transcription, rescue
	10. File：「cohere_asr.py」；Purpose：Cohere 2.0 recognition (「env_cohere」)
	11. File：「cohere_ref_align.py」；Purpose：C2 to reference timing alignment
	12. File：「consensus_asr.py」；Purpose：Limited second-opinion consensus
	13. File：「asr_combo.py」；Purpose：C2 + Haas + TW/V2 strong-combination experiment
	14. File：「fw_consensus.py」 / 「fw_guide.py」；Purpose：Separate-process Whisper for consensus / segmentation guide
	15. File：「qwen_consensus.py」；Purpose：Qwen3-ASR second opinion (「hwq」)
	16. File：「asr_cache.py」；Purpose：Recognition cache
	17. File：「asr_quality.py」；Purpose：Quality gate (repetition/degeneration/tail)
	18. File：「gap_vad.py」, 「blind_gap_rescue.py」, 「overlap_rescue.py」, 「ref_gap_rescue.py」；Purpose：Gap and overlap rescue
	19. File：「ref_align.py」；Purpose：Reference subtitle/lyric alignment
	20. File：「asr_postfix.py」, 「filler_filter.py」；Purpose：Post-ASR fixes, continuation merge, filler filter
	21. File：「subtitle_qa.py」, 「quality_report.py」；Purpose：Subtitle QA and quality reports
	22. File：「lyrics_align.py」, 「lyric_layout.py」, 「song.py」；Purpose：Forced alignment, lyric layout, legacy song flow
	23. File：「retranslate_ass.py」；Purpose：Re-translate existing ASS only
	24. File：「wizard.py」；Purpose：Legacy interactive wizard
	25. File：「hymt_batch.py」, 「hymt_srv.py」, 「hymt_tr.py」；Purpose：Hy-MT3 helpers
	26. File：「timed_run.py」；Purpose：Subprocess timing/log wrapper
	27. File：「_make_bats.py」；Purpose：Developer helper to generate BAT files

【5. 「init/」 translation and export】

	1. File：「sub.py」；Purpose：Core library: model registry, translation, prompts, SRT/ASS/LRC, legacy CLI
	2. File：「llama_srv.py」；Purpose：「llama-server.exe」 single-instance/port/Job Object lifecycle
	3. File：「subtitle_export.py」；Purpose：【Output contract】: model tags, classified folders, SRT/ASS export, dual ASS, ASS copy
	4. File：「ass_style.py」；Purpose：Load/merge global ASS styles
	5. File：「paths.py」；Purpose：Run/work dirs, logs, 「run_cli」
	6. File：「style_memory.py」, 「style_learn.py」；Purpose：Style memory retrieval/learning
	7. File：「series_glossary.py」；Purpose：Per-series names/terms/reference pairs
	8. File：「context_review.py」, 「context_llm_review.py」；Purpose：Context review helpers
	9. File：「compare_video.py」；Purpose：Comparison preview renderer
	10. File：「roformer_sep.py」, 「sep_one.py」；Purpose：BS-Roformer separation helpers

【6. 「init/vocab/」】

	1. File：「dict_names.py」；Purpose：Generic dictionary interface with bundled anime terms
	2. File：「lexicon_gate.py」；Purpose：Scoped TSV lexicon gate (missing files = empty)
	3. File：「series_terms.py」；Purpose：Per-series term/character loading
	4. File：「anime_title_lookup.py」；Purpose：Series title/alias index loader (bundled 「titles/」 index)
	5. File：「character_lookup.py」；Purpose：Character lookup helper CLI
	6. File：「tm.py」；Purpose：Translation memory/near-match loader (「out/tm.tsv」)
	7. File：「asr_fix_all.tsv」；Purpose：Global ASR fix entry (extend as needed; bundled fixes also in 「lexicon/asr_fixes.tsv」)
	8. File：「style/global_style.md」；Purpose：Global translation style rules (bundled)
	9. File：「style/lyrics_style.md」；Purpose：Lyric/BGM style rules (bundled)
	10. File：「style/reference_pairs.tsv」；Purpose：Global reference pairs (bundled)
	11. File：「series/」；Purpose：Per-series terms/characters/reference pairs (20 public TV anime bundled, extendable)
	12. File：「titles/anime_series.json」, 「titles/alias_index.json」；Purpose：Bundled title/alias indexes
	13. File：「out/tm.tsv」；Purpose：Bundled translation memory (~18MB)
	14. File：「style/.research/」；Purpose：Hidden adult-oriented research presets, loaded only when adult domain is explicitly selected, strictly separated from general anime vocabulary/style/terms

Bundled data folders: 「lexicon/」, 「characters/」, 「ext/」, 「sources/」. Excluded large artifacts: 「cache/」, 「out/pairs*.jsonl」.

【7. Models and runtime outputs】

	1. 「init/models/README.md」 — minimal model tree and manual download instructions; weights are not in Git.
	2. 「init/flowocr_runtime/」 — created by setup script; not in Git.
	3. 「运行记录/」, 「字幕输出/」, 「测试素材/」, 「KoeSub AI翻译[...].../」 — runtime artifacts, ignored by Git.

【8. Where to change X】

	1. Goal：Default translation model/prompt；File：「init/sub.py」
	2. Goal：Output folder/language classification；File：「init/subtitle_export.py」
	3. Goal：OCR wrap width/styles；File：「init/galgame_combo.py」, 「init/ass_global_styles.txt」
	4. Goal：Recognition/rescue/consensus；File：「init/full_moss.py」, 「consensus_asr.py」, 「blind_gap_rescue.py」
	5. Goal：Right-click/batch；File：「启动器\右键_选择模式.bat」, 「init/batch_queue.py」
	6. Goal：Setup/model guide；File：「scripts/setup_env.*」, 「scripts/check_models.py」, 「docs/MODELS.en.md」
	7. Goal：Default model/output；File：root 「config.json」 (loaded by 「init/settings.py」)
	8. Goal：Documentation；File：「README.md」, 「docs/*.md」
