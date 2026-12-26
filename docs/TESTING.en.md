【KoeSub Benchmarks & Reproduction (English)】

	Real test results from the development environment and commands to reproduce them. Use your own legally owned clips.

	Chinese: TESTING.md · Usage: USAGE.en.md

Environment: Windows 11 x64, NVIDIA RTX 4060 Laptop 8GB, 16GB RAM, Python 3.11.1, PyTorch 2.6.0 + CUDA 12.4, MOSS / faster-whisper / llama.cpp Vulkan / FlowOCR 1.2.0.

【1. Native ASR CER】

【1.1 Method】

	1. Three clips with human Japanese references: OP (~201 chars), ED (~144 chars), PV (~211 chars).
	2. Disable all glossaries, hotwords, prompts, and series post-processing; run raw recognition only.
	3. Remove punctuation/spaces before CER. Report both raw output and output after collapsing consecutive duplicate lines.

【1.2 Results】

	1. Model / mode：【MOSS raw (collapse duplicates)】；OP：【21.4%】；ED：【2.8%】；PV：13.7%；Average：【12.6%】
	2. Model / mode：MOSS raw (no collapse)；OP：21.4%；ED：2.8%；PV：64.9%；Average：29.7%
	3. Model / mode：Haas-ja-v1.0-f16 GGUF；OP：33.8%；ED：8.3%；PV：12.8%；Average：18.3%
	4. Model / mode：Haas-ja-v1.0-q8_0 GGUF；OP：34.3%；ED：8.3%；PV：12.8%；Average：18.5%
	5. Model / mode：Parakeet ONNX INT8 whole-chunk；OP：27.9%；ED：11.8%；PV：19.0%；Average：19.6%
	6. Model / mode：Qwen3-ASR-1.7B；OP：49.8%；ED：6.2%；PV：11.8%；Average：22.6%
	7. Model / mode：【MOSS full pipeline (with glossary/post-processing, reference)】；OP：【17.4%】；ED：【0.0%】；PV：【1.9%】；Average：【6.4%】

Takeaways:

1. MOSS has the lowest average raw CER and clear leads on OP/ED.
2. Duplicate folding + glossaries/post-processing reduce PV CER from 64.9% → 13.7% → 1.9%.
3. Default to MOSS and use other engines as limited second opinions, not replacements.
4. Alternative models have specific weaknesses (omissions, merged timestamps, name errors).

【1.3 Reproducing】

	env\Scripts\python.exe init\subtitle_qa.py "<output_dir>" --json

For raw CER: call 「moss_asr.transcribe_wav(..., glossary=None, gap_rescue=False)」 (or the relevant engine entry), disable all post-processing, then compute character edit distance after stripping punctuation/spaces.

【2. End-to-end speed】

	1. Task：24-min episode: MOSS single pass + translation；Environment：RTX 4060 8GB；Time：~6.8 min (408s)；Notes：280 segments
	2. Task：24-min episode: full production mode；Environment：RTX 4060 8GB；Time：~9.4 min (563s)；Notes：278 segments
	3. Task：3-min Galgame: OCR + Cohere 2.0 fusion；Environment：RTX 4060 8GB；Time：~37s；Notes：translation cached
	4. Task：20-sec clip: MOSS all-language output；Environment：same；Time：< 1 min；Notes：5 categories + ASS copy

【3. Style-memory effect】

Same 278-segment episode compared with human Chinese reference:

	1. Metric：Exact match；Baseline：4.9%；With style/glossary memory：【28.4%】
	2. Metric：Fuzzy ≥ 80；Baseline：14.1%；With style/glossary memory：【39.4%】
	3. Metric：Mean character similarity；Baseline：47.5；With style/glossary memory：【64.0】

The repository bundles these functional style/glossary files, so new users get this baseline immediately; extend them with per-series terms as described in USAGE section 9 for further gains.

【4. OCR & dual-track regression】

	1. 3-minute Galgame clip (voice + dialogue box text)
	2. Ran OCR + Cohere 2.0 fusion (BAT 23) and OCR + MOSS dual-track (BAT 24)
	3. Results:
	4. Dual-track ASS Simplified/Traditional（Default=ASR, Default1=OCR）goes to 「KoeSub AI翻译[百度飞桨PP-OCRv6识别+ASR识别+翻译][ASS]」.
	5. Pure ASR SRT and bilingual ASS go to 「KoeSub AI翻译[ASR识别+翻译][SRT]」 or 「[ASS]」 without the OCR label.
	6. 「<video>.ass」 next to the video is byte-identical to the dual-track ASS Simplified.
	7. Dual-track ASS contains 65 Dialogue lines: 41 「Default」 (ASR), 24 「Default1」 (OCR).
	8. OCR lines over 30 characters wrapped with 「\N」.

	ffmpeg -ss 00:00:00 -t 180 -i "input.mp4" -c copy "测试素材\clip_3min.mp4"
	启动器\23.正片-Galgame【OCR+C2融合】.bat "测试素材\clip_3min.mp4"

【5. Contract checks】

	env\Scripts\python.exe -m compileall -q init scripts
	env\Scripts\python.exe scripts\check_paths.py
	env\Scripts\python.exe scripts\check_models.py
	env\Scripts\python.exe scripts\check_models.py --all

	env\Scripts\python.exe -c "import sys; sys.path.insert(0,'init'); import subtitle_export as E; print(E.make_model_tag('', 'MOSS-Transcribe-Diarize-0.9B', 'Sakura-Galtransl-7B-v3.7-VK')); print(E.catalog_root_name('ASS', E.make_model_tag('百度飞桨PP-OCRv6','Cohere-Transcribe-2.0','Sakura-Galtransl-7B-v3.7-VK')))"

【6. Known failure modes】

	1. Symptom：Repeated line in long MOSS output；Cause：loop hallucination；Mitigation：duplicate folding + quality gate + local re-recognition
	2. Symptom：Missing lines in BGM/chorus；Cause：weak vocals；Mitigation：vocal separation or reference-based rescue
	3. Symptom：Wrong kanji for names；Cause：homophones；Mitigation：add terms to 「init/vocab/series/<series>/terms.tsv」
	4. Symptom：OCR misses vertical/stylized text；Cause：complex layout；Mitigation：「--quality high」, 「--small-text on」, higher FPS
	5. Symptom：8GB GPU OOM in translation；Cause：7B Q6 + long context；Mitigation：lower 「--batch」, use Q4 model, close other GPU apps
	6. Symptom：Unstable style；Cause：small local model；Mitigation：add 「style.md」 and reference pairs, or use a bigger model

【7. RTX 3060 Ti 8GB + 16GB RAM + 32GB page file regression（2026-12-24）】
	1. Environment：Windows 11 x64, RTX 3060 Ti 8192 MiB VRAM, 16GB RAM, 32GB Windows page file.
	2. All 28 BAT files and the right-click menu BAT were run individually; manual path mode was used during regression, then config.json was restored to auto before commit.
	3. Typical 10-second clip time：Cohere 2.0 90–130 s, MOSS 150–170 s, OCR 60–110 s, OCR + C2 dual-track about 160 s.
	4. BAT 10 Hy-MT3 30B CPU single sentence：model load about 61 s, translation about 121 s, total about 189 s, output OK.
	5. Fixes verified：--flat output beside video; explicit --outdir retained for galgame work cache; Cohere gap threshold 0.35 s splits 0.4 s short utterances（clip10 5 lines 青葉 / お願い / やめて。/ こんなこと / どうして）; short clips no longer misclassified as OP/ED lyrics; dual-track folders split by model source in both KoeSub and SubAuto.

【8. Submit your benchmarks】

Include GPU/VRAM/RAM, model name and quantization, clip duration/type, whether glossaries were enabled, and CER/scoring method.
