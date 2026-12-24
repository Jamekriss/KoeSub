【KoeSub 开发与 API 文档（中文）】

	本文面向二次开发者：环境搭建、模块 API 调用方式、输入输出数据结构、如何新增识别/翻译引擎、测试与发布流程。

	English: DEVELOPMENT.en.md · 架构说明：ARCHITECTURE.md

【1. 开发环境】

	# 1) 运行安装脚本（会创建 env / env_cohere / flowocr venv）
	scripts\setup_env.bat

	# 2) 激活主环境
	env\Scripts\Activate.ps1
	pip install -r requirements-dev.txt

	# 3) 字节码编译检查（不需要模型）
	env\Scripts\python.exe -m compileall -q init scripts

约定：

	1. 代码为 Python 3.11（主环境）与 Python 3.12/3.13（FlowOCR venv）。
	2. Windows 路径一律用 「pathlib.Path」 或 「os.path.join」；禁止在源码里写死盘符（「scripts/check_paths.py」 可扫描）。
	3. 所有 Python 文件使用 UTF-8；BAT 使用 GBK + CRLF。
	4. 输出目录名、样式名属于用户可见契约，改动需同步文档和测试。
	5. 提交前确保无 「运行记录/」、模型、「init/vocab/cache/」、大中间语料 「out/pairs*.jsonl」、视频、字幕成品进入 Git；功能性词库随仓库分发。

【2. 数据约定】

所有识别/翻译模块统一使用如下分段结构（list[dict]）：

	seg = {
	    "start": 12.34,     # 秒，float
	    "end": 15.67,       # 秒，float
	    "text": "こんにちは",  # 文本
	    # 可选键：src / score / style / speaker / note
	}

	1. 「zh_segs」、「ja_segs」、「asr_zh」、「ocr_zh」 都是 「list[dict]」。
	2. 时间单位秒；导出 SRT/ASS 时由 「sub.ts_srt」 / 「sub.ts_ass」 格式化。
	3. 文本为纯文本，换行使用 「\N」 由导出层处理。

【3. 核心模块 API】

	以下示例假设已把 「init/」 加入 「sys.path」：

	import sys
	from pathlib import Path
	sys.path.insert(0, str(Path("init").resolve()))

【3.1 路径与运行记录 「paths.py」】

	from paths import start_run, work_dir, log_line, run_cli

	# 开始一次运行（自动建 运行记录/<类型>/<时间戳>_<目标>/）
	run = start_run("正片MOSS", "E01.mp4", argv=sys.argv)
	work = work_dir("asr")        # 本次运行的子工作目录
	log_line("开始识别")

	1. 函数：「start_run(kind, target, argv, extra)」；作用：创建/复用运行目录，写入 「run.log」，返回 「Run」 对象
	2. 函数：「work_dir(sub)」；作用：返回本次运行下的子目录（自动创建）
	3. 函数：「log_line(msg)」；作用：同时输出到控制台与 「run.log」
	4. 函数：「run_cli(kind, argv, fn, extra)」；作用：包装 CLI 入口：计时、异常归档、写运行记录

【3.2 分类导出 「subtitle_export.py」】

	from subtitle_export import (
	    make_model_tag, catalog_root_name, category_paths,
	    publish_single_track, write_dual_ass, wrap_ass_line,
	)
	from pathlib import Path

	video = Path(r"videos\E01.mp4")
	tag = make_model_tag(ocr="", asr="MOSS-Transcribe-Diarize-0.9B", mt="Sakura-Galtransl-7B-v3.7-VK")
	print(catalog_root_name("SRT", tag))
	# KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]

	# 双轨 ASS：Default=语音，Default1=OCR，OCR 超 30 字换行
	write_dual_ass(asr_zh, ocr_zh, Path("out_dual.ass"), title="E01", ocr_max_len=30)

「publish_single_track(video, zh_segs, ja_segs, log_fn, model_tag)」 会：

	1. 根据 「zh_segs」/「ja_segs」 生成简体、繁体、简日双语、繁日双语；
	2. 写出 「KoeSub AI翻译[<tag>][SRT]」 与 「[ASS]」 分类目录；
	3. 把简体 ASS 复制到视频旁边。

【3.3 MOSS 识别 「moss_asr.py」】

	import moss_asr

	if moss_asr.available():
	    model, proc = moss_asr.load(print)
	    segs = moss_asr.transcribe_wav(
	        path="vocals16.wav", model=model, proc=proc, lang="ja",
	        target=170.0, maxlen=220.0, log=print, glossary=None,
	        vocal_ref=None, gap_rescue=False,
	    )
	    # segs -> [{"start":..., "end":..., "text":...}]
	    moss_asr.unload(model)

	1. 模型目录固定为 「init/models/asr/01_MOSS/MOSS-Transcribe-Diarize-0.9B」。
	2. 「glossary」 可传术语/提示列表；「gap_rescue=True」 开启漏句救援。
	3. 不要在主进程里同时加载 faster-whisper（CUDA 冲突）；用 「fw_consensus.py」 子进程。

【3.4 Cohere 2.0 识别 「cohere_asr.py」】

必须在 「env_cohere」 环境运行：

	env_cohere\Scripts\python.exe init\cohere_asr.py --wav vocals16.wav --out c2.json --language ja --gap 0.42

输出 JSON：

	{"segments": [{"start": 1.23, "end": 4.56, "text": "日本語の台詞"}]}

【3.5 翻译服务 「sub.py」 + 「llama_srv.py」】

	import sub as S

	tr = S.Translator("gal37vk", preset="11")   # 启动或复用 llama-server / 翻译模型
	try:
	    out = tr("こんにちは")                  # 单句翻译
	    segs = [{"start": 1.0, "end": 2.5, "text": "ありがとう"}]
	    S.translate_segs(segs, tr, batch=8)     # 批量翻译，结果写回 seg["text"] / seg["zh"]
	finally:
	    tr.close()                              # 释放服务与显存

「llama_srv.py」 也可单独调用：

	from llama_srv import ensure_server, stop_server, shutdown_all

	handle = ensure_server(
	    bin_path=r"init\models\runtime\llamacpp-vk\llama-server.exe",
	    gguf=r"init\models\mt\Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf",
	    port=8089, server_args=["-c", "4096", "--no-warmup"],
	    timeout=120, log=print, tag="gal37vk",
	)
	# ... 调用 OpenAI 兼容接口 ...
	stop_server(handle, 8089, print)
	shutdown_all(print)

【3.6 风格记忆 「style_memory.py」】

	import style_memory as SM

	SM.set_active_series("作品名")
	blocks = SM.prompt_suffix("作品名")        # 返回提示词块，无数据时返回 ""
	examples = SM.retrieve_examples(["こんにちは"], "作品名", top_k=3)

【3.7 后处理 「asr_postfix.py」 / 「dict_names.py」】

	import dict_names as DN

	DN.set_lang("s")                  # s=简体, t=繁体
	fixed = DN.fix_ja("誤聴した文")    # 识别后纠错
	protected, table = DN.protect("守護者")
	text, miss = DN.restore(translated, table)

	import asr_postfix as AP

	rules = AP.load_rules(src="E01.mp4")
	segs = AP.merge_broken_continuations(segs)
	for s in segs:
	    s["text"] = AP.fix_text(s["text"], rules)

【3.8 OCR 「flow_ocr.py」】

	from flow_ocr import resolve_runtime, command
	rt = resolve_runtime()  # (python/exe, models_dir, mode)

正常使用请走 CLI（见 USAGE.md）；模块内函数 「parse_srt」、「write_bilingual_ass」、「load_terms」、「apply_ocr_fix」 可直接复用。

【3.9 OCR + ASR 融合 「galgame_combo.py」】

	from galgame_combo import fuse_segments, load_ocr_segments, load_asr_segments

	ocr = load_ocr_segments(ocr_dir, "E01")
	asr = load_asr_segments(asr_dir, "E01", allow_fallback=True)
	fused = fuse_segments(ocr, asr, backend="moss", overlays=None)

「--mode dual」 不走 「fuse_segments」，直接调用 「write_dual_ass」。

【4. 新增识别引擎】

1. 在 「init/models/asr/<分类>/」 放置模型，并在 「docs/MODELS.md」 记录来源与许可。
2. 新建 「init/my_asr.py」，实现：

	def available() -> bool: ...
	def load(log=print): ...
	def transcribe_wav(wav, model, proc, lang="ja", **kw) -> list[dict]: ...
	def unload(model): ...

3. 在 「full_moss.py」 或新的 「full_xxx.py」 中调用；输出统一为 「[{start,end,text}]」。
4. 在 「subtitle_export.ASR_MODEL_LABELS」 增加模型标签（用于输出目录）。
5. 在 「scripts/check_models.py」 增加检查项，在 README 表格增加说明。

【5. 新增翻译模型】

1. 把 GGUF 放到 「init/models/mt/」，按稳定文件名命名。
2. 在 「sub.py」 的模型注册表增加：

	VKSRV["models"]["mykey"] = {
	    "label": "My-Model-7B",
	    "file": "My-Model-7B-Q4_K_M.gguf",
	    "preset": "11",
	    "ctx": 4096,
	    "ngl": 99,
	}

3. 在 「subtitle_export.MT_MODEL_LABELS」 增加中文标签，如 「"mykey": "My-Model-7B"」。
4. 在仓库根目录 「config.json」 把 「defaults.translate_model」 设为 「mykey」 即可成为所有 BAT 的默认模型；「init/settings.py」 用 「settings.default("translate_model")」 读取，入口脚本只把配置值当 argparse 默认值，命令行显式 「--mt」 优先。
5. 用 「scripts\check_models.py」 与一次最小测试视频验证。

	若模型架构较新（如 Hy-MT3 的 「hy_v3」），需要新版 「llama-server」 而不是旧 「llama-cpp-python」；参考 「sub.py」 中 「HYMT」 启动参数。

【6. 新增 BAT 入口】

1. 复制一个现有 BAT（保持 GBK/CRLF）。
2. 修改 「title」 与菜单提示，保留仓库根路径推导：
   「set "PY=%~dp0env\Scripts\python.exe"」、「cd /d "%~dp0"」。
3. 调用现有 Python 入口，不要在 BAT 里写复杂逻辑。
4. 在 「docs/FILE_MAP.md」 与 「README.md」 的入口表登记。

【7. 测试】

	# 语法检查（不加载模型）
	env\Scripts\python.exe -m compileall -q init scripts

	# 模型/运行时检查
	env\Scripts\python.exe scripts\check_models.py

	# 轻量接口自测（不加载大模型）
	env\Scripts\python.exe -c "import sys; sys.path.insert(0,'init'); import subtitle_export, paths, dict_names; print(subtitle_export.make_model_tag('','MOSS-Transcribe-Diarize-0.9B','Sakura-Galtransl-7B-v3.7-VK'))"

	# 配置文件与 OCR 模型预检查（只读，不下载）
	env\Scripts\python.exe -c "import sys; sys.path.insert(0,'init'); import settings; print(settings.load())"

真实端到端测试建议：

1. 截取 3 分钟测试片段放到 「测试素材\」；
2. 分别跑 16、19、17、22、23、24、25 号 BAT；
3. 检查输出目录 8 个文件、视频旁 「1.ass」 与 「简体\1.ass」 字节一致；
4. 用 「init\lyrics_align.py」 与 「init\retranslate_ass.py」 做回归。

【8. 发布检查清单】

	1. [ ] 「git status」 不含模型、运行记录、测试视频、「init/vocab/cache/」、「Changes.txt」、「AGENTS.txt」
	2. [ ] 「docs/」 中英文档都已更新
	3. [ ] 「scripts/check_models.py --all」 通过，且仓库内无任何自动下载模型的脚本
	4. [ ] 「python -m compileall -q init scripts」 无错误
	5. [ ] 「README.md」 的克隆地址与仓库名一致
	6. [ ] 「NOTICE.md」 第三方许可无遗漏
	7. [ ] release 打包不包含 「env/」、「init/models/」、「init/flowocr_runtime/」

【9. 代码风格】

	1. 函数短小、单一职责；入口函数只做参数解析与流程编排。
	2. 新代码必须有中文 docstring / 注释说明用途；公共函数写清参数与返回值。
	3. 不引入云 API、不收集遥测、不写注册表（除显式右键安装脚本）。
	4. 错误信息面向用户：说明缺什么、怎么补，而不是只抛异常堆栈。
	5. 修改输出目录/样式/模型标签时，同步更新 「TESTING.md」 与 「USAGE.md」。

【10. 常见开发问题】

【Q：改了 「sub.py」 模型注册，BAT 里还是旧模型？】
BAT 可能显式传了 「--mt gal37vk」，检查对应 BAT 或 「subtitle_export.MT_MODEL_LABELS」。

【Q：「llama-server」 启动失败？】
确认 「llamacpp-vk」 目录下 DLL 齐全，端口未被占用，模型文件名与 「sub.py」 注册一致；查看 「运行记录\」 下的日志。

【Q：FlowOCR 调用报找不到模块？】
确认使用 「init\flowocr_runtime\venv\Scripts\python.exe」 且已执行 「scripts\setup_flowocr.bat」；或设置 「FLOWOCR_BIN」。

【Q：怎么贡献模型对比数据？】
按 「TESTING.md」 的表格格式提交 Issue/PR，注明 GPU、模型版本、采样片段长度与是否使用词库。

【11. 模型路径解析 API（「init/settings.py」）】

所有入口脚本都应通过 「settings」 获取模型/运行时路径，禁止在 Python 源码中写盘符绝对路径：

	import settings as ST

	ST.paths_mode()          # -> "auto" 或 "manual"（受 KOESUB_PATHS_MODE 覆盖）
	ST.models_root()         # -> Path：模型根目录（auto=项目内 init/models；manual=config.json 的 paths.models_dir）
	ST.model_path("runtime", "ffmpeg.exe")   # -> Path：模型根目录下拼接子路径
	ST.flowocr_runtime()     # -> Path：FlowOCR 运行时目录（auto=init/flowocr_runtime；manual 优先 paths.flowocr_runtime）
	ST.paths_summary()       # -> {"mode", "models_dir", "flowocr_runtime"}，给日志/检查脚本用
	ST.default("translate_model")            # -> 读取 config.json 的 defaults 字段

	1. 「paths.mode="manual"」 时 「models_dir」 / 「flowocr_runtime」 可填绝对路径或相对项目根路径；支持 「~」 与环境变量展开。
	2. 优先级：显式环境变量（「KOESUB_MODELS_DIR」 / 「KOESUB_FLOWOCR_RUNTIME」 / 「KOESUB_PATHS_MODE」） > 「config.json」 的 manual 配置 > 项目内默认路径。
	3. 新增脚本时按 「scripts/check_models.py」 的方式使用 「ST.model_path(...)」；新增模型检查项也要显示解析后的路径，方便用户排查。
