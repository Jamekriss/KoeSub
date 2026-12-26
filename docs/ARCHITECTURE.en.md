【KoeSub Architecture & Implementation (English)】

	Explains what each module does, how data flows, how models are invoked, and how output folders are produced. For developers, troubleshooters, and integrators.

	Chinese: ARCHITECTURE.md · Usage: USAGE.en.md · Development: DEVELOPMENT.en.md

【1. Five main pipelines】

	Video / audio input
	  ├─ ASR: MOSS / Cohere 2.0 / TW / Whisper / Haas / Qwen3
	  ├─ OCR: FlowOCR + PP-OCRv6 (on-screen text)
	  └─ Forced alignment: Qwen3-ForcedAligner (lyrics)
	          │
	          ▼
	  Fusion / dual-track / gap rescue / limited consensus
	          │
	          ▼
	  Local LLM translation (llama-server single-instance manager)
	          │
	          ▼
	  subtitle_export.py: S / T / S+J / T+J / J, SRT / ASS / LRC
	  classified folders + Simplified ASS copy beside video

	1. Pipeline：MOSS main；Entry：「init/full_moss.py」；BAT：16, 21
	2. Pipeline：Cohere 2.0 main；Entry：「init/full_cohere.py」；BAT：19, 20
	3. Pipeline：OCR only；Entry：「init/flow_ocr.py」；BAT：17
	4. Pipeline：OCR + ASR fusion/dual；Entry：「init/galgame_combo.py」；BAT：22–25
	5. Pipeline：Legacy TW / songs；Entry：「init/full.py」, 「init/song.py」；BAT：01–06B, 14
	6. Pipeline：Folder batch；Entry：「init/batch_queue.py」；BAT：07, 15

【2. Layering】

【2.1 Entry layer (root BAT files)】

BAT files only:

1. locate the repo root and 「env\Scripts\python.exe」;
2. show Chinese menus / receive dropped paths or right-click arguments;
3. invoke 「init\*.py」, keeping console encoding GBK (936) so Chinese paths work.

No business logic lives in BAT files.

【2.2 Orchestration layer (「init/」)】

	1. File：「full_moss.py」；Responsibility：MOSS pipeline: audio extraction, vocal separation, recognition, guide/resegmentation, consensus, rescue, glossary/post-processing, translation, export
	2. File：「full_cohere.py」；Responsibility：Cohere 2.0 pipeline with matching parameters
	3. File：「full_moss_series.py」；Responsibility：Per-episode/series MOSS entry used by 「galgame_combo.py」
	4. File：「flow_ocr.py」；Responsibility：Runs FlowOCR subprocess, parses tracks/timing, translates, exports
	5. File：「galgame_combo.py」；Responsibility：Runs OCR + ASR, fuses or writes dual-track
	6. File：「batch_queue.py」；Responsibility：Scans folders, queues work, parallel separation, sequential ASR/translation, classified export
	7. File：「lyrics_align.py」, 「song.py」, 「lyric_layout.py」；Responsibility：Song recognition, forced alignment, lyric layout
	8. File：「retranslate_ass.py」；Responsibility：Re-translate existing bilingual ASS without re-running ASR
	9. File：「compare_video.py」；Responsibility：Render side-by-side comparison preview

【2.3 Recognition layer】

	1. File：「moss_asr.py」；Engine：MOSS-Transcribe-Diarize 0.9B；Notes：Primary; model at 「init/models/asr/01_MOSS/MOSS-Transcribe-Diarize-0.9B」; uses optional 「init/vendor_tf」 if present, otherwise 「env」 transformers==5.27.1 (with torch>=2.6)
	2. File：「cohere_asr.py」；Engine：Cohere Transcribe 2.0；Notes：Runs in isolated 「env_cohere」
	3. File：「full.py」；Engine：TransWithAI / faster-whisper；Notes：Legacy multi-model ASR/comparison and TW consensus
	4. File：「consensus_asr.py」；Engine：Haas + Whisper (+ Qwen3)；Notes：Limited second-opinion consensus
	5. File：「asr_combo.py」；Engine：C2 + Haas + TW；Notes：Strong-combination experiment entry
	6. File：「fw_consensus.py」, 「fw_guide.py」；Engine：faster-whisper；Notes：Separate-process Whisper for consensus and segmentation guide
	7. File：「blind_gap_rescue.py」, 「overlap_rescue.py」, 「ref_gap_rescue.py」, 「gap_vad.py」；Engine：Gap rescue；Notes：VAD/overlap/reference-based recovery of missed lines

【Why separate processes?】 After MOSS loads, torch and ctranslate2 DLL/CUDA contexts in one process can conflict, causing faster-whisper to silently fall back to CPU or crash. 「fw_consensus.py」 and 「cohere_asr.py」 run via 「subprocess」 and release VRAM on exit.

【2.4 Translation layer】

	1. File：「sub.py」；Responsibility：Model registry (「MODELS」, 「HYMT」, 「VKSRV」), translation calls, prompt assembly, SRT/ASS helpers, legacy CLI
	2. File：「llama_srv.py」；Responsibility：「llama-server.exe」 single-instance lifecycle: reuse same model, stop old process before switching, Job Object cleanup
	3. File：「style_memory.py」；Responsibility：Loads global/series style files and reference pairs
	4. File：「series_glossary.py」, 「vocab/series_terms.py」；Responsibility：Per-series names, terms, reference pairs; no cross-series leakage
	5. File：「asr_postfix.py」, 「filler_filter.py」；Responsibility：Post-ASR corrections and filler/duplicate filtering
	6. File：「context_review.py」, 「context_llm_review.py」；Responsibility：Optional context review
	7. File：「quality_report.py」, 「subtitle_qa.py」；Responsibility：Quality statistics and subtitle checks

【2.5 Export layer】

「subtitle_export.py」 defines the 【output contract】:

	1. model tag = OCR model + ASR model + translation model labels;
	2. folder = 「KoeSub AI翻译[<model tag>][<SRT|ASS>]」;
	3. language subfolders = 「简体」, 「繁体」, 「简日双语」, 「繁日双语」, 「日语」;
	4. all-language mode (「--mo 6」) creates classified folders;
	5. single-language mode stays flat next to the video;
	6. after ASS export, 「ASS\简体\<video>.ass」 is copied to 「<video dir>\<video>.ass」.

Key functions: 「make_model_tag」, 「catalog_root_name」, 「category_paths」, 「publish_single_track」, 「publish_dual_track」, 「publish_asr_catalog」, 「write_dual_ass」, 「wrap_ass_line」.

【2.6 Support layer】

	1. File：「paths.py」；Responsibility：Unified 「运行记录/」, work dirs, logging, 「run_cli」
	2. File：「ass_style.py」；Responsibility：Loads 「init/ass_global_styles.txt」
	3. File：「timed_run.py」；Responsibility：Subprocess timing/log wrapper
	4. File：「asr_cache.py」；Responsibility：ASR result cache
	5. File：「wizard.py」；Responsibility：Legacy interactive wizard
	6. File：「hymt_batch.py」, 「hymt_tr.py」, 「hymt_srv.py」；Responsibility：Hy-MT3 helpers

【3. Data flow (MOSS example)】

1. 【Audio extraction】: ffmpeg extracts track 「0:a:0」 to 44.1k stereo and 16k mono WAV.
2. 【Optional vocal separation】: Demucs or BS-Roformer; falls back to the original audio if unavailable.
3. 【MOSS recognition】: 「moss_asr.transcribe_wav」; long audio is chunked around 170s and merged.
4. 【Post-ASR】:
	1. collapse consecutive duplicate lines (loop hallucinations);
	2. gap rescue (VAD/overlap/blind/ref-based);
	3. optional Whisper segmentation guide to split over-long MOSS segments;
	4. optional limited consensus (Haas + Whisper / Qwen3);
	5. sentence re-reading for songs/short PVs;
	6. glossary corrections (「dict_names.fix_ja」 + 「asr_fix.tsv」 + series terms).
5. 【Translation】:
	7. build prompt from system prompt + global style + series terms + TM + context;
	8. 「llama_srv.ensure_server」 reuses or starts a server;
	9. batched requests, retries/fallback;
	10. OpenCC conversion and terminology post-fix.
6. 【Export】: SRT/ASS/LRC, classified folders, Simplified ASS copy.

【3.1 Why chunk MOSS?】

Long audio increases VRAM usage and repetition hallucinations. Chunks around 170 seconds are merged with guide/alignment; PVs under 4 minutes use a refined recipe. Limits are tuned for 8GB VRAM GPUs.

【3.2 Why consensus does not make text worse】

「consensus_asr.py」 enforces:

1. a replacement must be supported by at least two independent second opinions;
2. it must pass pronunciation similarity (pykakasi/kana), length, and glossary-protection checks;
3. it never changes timing, adds/removes lines, or touches lyrics;
4. every change is logged for audit.

【3.3 OCR pipeline】

1. 「flow_ocr.py」 runs FlowOCR in 「init/flowocr_runtime/venv」 (or 「FLOWOCR_BIN」):
	1. frame sampling according to 「--quality」/「--fps」;
	2. detection + recognition;
	3. 「tracks」 links text boxes across frames;
	4. 「export」 produces timed SRT/JSON;
	5. 「timing」 writes timing verification JSON.
2. 「galgame_combo.py」:
	6. 【fuse】: when OCR and ASR overlap, keeps the more complete text and deduplicates;
	7. 【dual】: writes both on the same timeline as 「Default」 (ASR) and 「Default1」 (OCR).
3. Lines over 「--linebreak」 (default 30) are wrapped.

【3.4 Output rule】

	lang_dir = {"s": "简体", "t": "繁体", "sj": "简日双语", "tj": "繁日双语", "ja": "日语"}
	root = f"KoeSub AI翻译[{asr_label}识别+{mt_label}翻译][{fmt.upper()}]"
	dst = video_dir / root / lang_dir[lang] / f"{video_stem}.{fmt}"
	# if fmt == "ass" and lang == "s": copy to video_dir / f"{video_stem}.ass"

【4. llama-server lifecycle & VRAM management】

「llama_srv.py」 solves three issues:

1. 【Reuse】: same model key reuses a healthy server; switching model stops the old process first.
2. 【Orphans】: Windows Job Object with 「KILL_ON_JOB_CLOSE」 terminates child processes when the main process exits or crashes.
3. 【Port conflicts】: probes model/port health and logs to 「运行记录」.

Model registry in 「sub.py」 contains Vulkan models (「VKSRV」) and Hy-MT3 (「HYMT」). Model filenames preserve Chinese brackets/dates for compatibility; downloader renames files accordingly.

【5. Configuration】

	1. 「config.json」 — primary config read by 「init/settings.py」 (default translation model key, preset, ASR engine, output languages/formats/dir, batch, OCR label/wrap). CLI flags override it.
	2. 「init/config.ini」 — legacy compatibility config for 「sub.py」 (every key has a code fallback; missing file is safe).
	3. 「init/profiles.ini」 — hardware/translation presets (「--preset 11」, etc.).
	4. 「init/vocab/」 — bundled functional data: 「style/」 (global/tone/lyric style + reference pairs), 「series/」 (per-series terms), 「lexicon/」 (gated TSVs), 「characters/」 (SQLite/JSONL character and term index), 「titles/」 (title/alias indexes), 「ext/」 (JA-ZH reference resources), 「out/tm.tsv」 and 「out/tm_ext.tsv」 (translation memory). Runtime works out of the box; optional files still degrade to empty dictionaries. Huge caches (「vocab/cache/」) and intermediate 「out/pairs*.jsonl」 are excluded.
	5. 「init/prompts/proofread_leader.md」 — proofreading prompt template.
	6. 「init/ass_global_styles.txt」 — ASS styles for 「Default」/「Default1」.

【6. Performance & resources】

	1. 【VRAM】: MOSS (~2GB) + 7B GGUF (~5–6GB) run sequentially on 8GB cards; caches are released before translation.
	2. 【Disk】: 「运行记录/」 keeps intermediate audio/frames/JSON/logs; a 24-min episode can use 1–3GB. Safe to delete.
	3. 【CPU】: ffmpeg and FlowOCR CPU mode are CPU-heavy; 「--par 2」 is safe for 16GB RAM.
	4. 【Cache】: reruns reuse intermediate WAV/OCR/ASR unless 「--fresh」 or 「--force」.

【7. Known boundaries】

1. MOSS may repeat lines on heavy BGM/chorus segments; duplicate folding and consensus mitigate but do not eliminate this.
2. OCR depends on font clarity; low resolution, stylized fonts, or vertical text may miss lines.
3. Local 7B translation models still need human proofreading for names and hard sentences; glossaries help consistency.
4. Windows-only design (BAT, taskkill, Job Objects, DLL loading); Linux/macOS need adaptation.

【8. Extension points】

	1. 【New ASR engine】: put model under 「init/models/asr/」, implement 「available/load/transcribe_wav/unload」, return 「[{start,end,text}]」; add label to 「subtitle_export.ASR_MODEL_LABELS」.
	2. 【New translation model】: add GGUF to 「init/models/mt/」, register in 「sub.py」, add label to 「MT_MODEL_LABELS」.
	3. 【New format】: extend 「subtitle_export.py」 and 「--fmt」 parsing.
	4. 【New BAT】: copy an existing BAT and change parameters only.
	5. 【New glossary】: drop files under 「init/vocab/series/<series>/」.

See DEVELOPMENT.en.md for API details.
