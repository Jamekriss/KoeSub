【KoeSub 架构与实现详解（中文）】

	本文解释 KoeSub 每个模块负责什么、数据如何流动、模型如何被调用、输出目录如何生成。适合想修改代码、排查故障或二次开发的读者。

	English: ARCHITECTURE.en.md · 使用说明：USAGE.md · 开发文档：DEVELOPMENT.md

【1. 总览：五条主流水线】

	                  ┌──────────────────────────────┐
	                  │       视频 / 音频输入         │
	                  └──────────────┬───────────────┘
	                                 │
	          ┌──────────────────────┼────────────────────────┐
	          ▼                      ▼                        ▼
	   ┌────────────┐        ┌──────────────┐         ┌──────────────┐
	   │ 语音识别ASR │        │ 屏幕字 OCR    │         │ 歌词强制对齐  │
	   │ MOSS/C2/TW │        │ FlowOCR v6   │         │ Qwen3-Aligner│
	   └─────┬──────┘        └──────┬───────┘         └──────┬───────┘
	         │                      │                        │
	         ▼                      ▼                        │
	   ┌─────────────────────────────────────┐              │
	   │     融合 / 双轨 / 救援 / 共识纠错     │              │
	   │ full_moss.py / galgame_combo.py     │              │
	   └─────┬───────────────────────────────┘              │
	         │                                              │
	         ▼                                              ▼
	   ┌──────────────────────────────────────────────────────────┐
	   │             本地 LLM 翻译（llama-server 单实例）           │
	   │ Sakura-Galtransl / GalTransl / Hy-MT3 / Qwen3-VL          │
	   └──────────────────────────┬───────────────────────────────┘
	                              ▼
	   ┌──────────────────────────────────────────────────────────┐
	   │     字幕导出 subtitle_export.py：简/繁/双语/纯日          │
	   │     SRT / ASS / LRC；分类目录 + 视频旁简体 ASS            │
	   └──────────────────────────────────────────────────────────┘

主入口对应关系：

	1. 流水线：MOSS 正片；入口脚本：「init/full_moss.py」；典型 BAT：16、21
	2. 流水线：Cohere 2.0 正片；入口脚本：「init/full_cohere.py」；典型 BAT：19、20
	3. 流水线：OCR 屏幕字；入口脚本：「init/flow_ocr.py」；典型 BAT：17
	4. 流水线：OCR + ASR 融合/双轨；入口脚本：「init/galgame_combo.py」；典型 BAT：22–25
	5. 流水线：旧版 TW / 歌曲；入口脚本：「init/full.py」、「init/song.py」；典型 BAT：01–06B、14
	6. 流水线：文件夹批量；入口脚本：「init/batch_queue.py」；典型 BAT：07、15

【2. 目录与模块分层】

【2.1 入口层（仓库根目录 BAT）】

BAT 只做三件事：

1. 定位仓库根目录与 「env\Scripts\python.exe」；
2. 显示中文菜单/接收拖入路径或右键参数；
3. 调用 「init\*.py」，保证控制台编码为 GBK（936），避免中文路径乱码。

BAT 不含业务逻辑；修改流程请改 Python 脚本，不要直接改 BAT（除菜单文案）。

【2.2 流程编排层（「init/」）】

	1. 文件：「full_moss.py」；职责：MOSS 主流程：音轨提取、人声分离、识别、切句导引、共识、救援、术语/后处理、翻译、导出
	2. 文件：「full_cohere.py」；职责：Cohere 2.0 主流程，参数与 MOSS 对齐，适合快速正片
	3. 文件：「full_moss_series.py」；职责：批量/系列 MOSS 入口
	4. 文件：「flow_ocr.py」；职责：调用 FlowOCR 子进程，解析轨迹与时间轴，翻译并导出
	5. 文件：「galgame_combo.py」；职责：调 「flow_ocr.py」 + 「full_moss_series.py」/「full_cohere.py」，做融合去重或双轨输出
	6. 文件：「batch_queue.py」；职责：扫描文件夹、排队、并行人声分离、串行识别/翻译、调用分类导出
	7. 文件：「lyrics_align.py」、「song.py」、「lyric_layout.py」；职责：歌曲识别、强制对齐与歌词分层样式
	8. 文件：「retranslate_ass.py」；职责：不重识别，只替换已有双语 ASS 的中文翻译
	9. 文件：「compare_video.py」；职责：生成字幕对比预览视频（可选参考 + 打码）

【2.3 识别层】

	1. 文件：「moss_asr.py」；引擎：MOSS-Transcribe-Diarize 0.9B；说明：主力；加载 「init/models/asr/01_MOSS/MOSS-Transcribe-Diarize-0.9B」；把 「init/vendor_tf」 插入 「sys.path」（存在时优先用自带 transformers）
	2. 文件：「cohere_asr.py」；引擎：Cohere Transcribe 2.0；说明：在 「env_cohere」 独立环境运行，避免依赖冲突
	3. 文件：「full.py」；引擎：TransWithAI / faster-whisper；说明：旧版多模型识别、对比与 TW 共识
	4. 文件：「consensus_asr.py」；引擎：Haas + Whisper (+ Qwen3)；说明：第二意见共识：只在多模型同段一致且满足保护条件时改字
	5. 文件：「asr_combo.py」；引擎：C2 + Haas + TW；说明：强组合识别实验入口
	6. 文件：「fw_consensus.py」、「fw_guide.py」；引擎：faster-whisper；说明：独立进程跑 Whisper，供共识与切句导引调用
	7. 文件：「blind_gap_rescue.py」、「overlap_rescue.py」、「ref_gap_rescue.py」、「gap_vad.py」；引擎：漏句救援；说明：基于 VAD/重叠/参考文本发现并补回漏识别片段

【为什么独立进程？】 主进程加载 MOSS 后，torch 与 ctranslate2 的 DLL/CUDA 上下文可能冲突，导致 faster-whisper 静默退化到 CPU 甚至崩溃。「fw_consensus.py」、「cohere_asr.py」 都通过 「subprocess」 独立运行，退出后显存立即释放。

【2.4 翻译层】

	1. 文件：「sub.py」；职责：模型注册表（「MODELS」/「HYMT」/「VKSRV」）、翻译服务调用、提示词拼装、SRT/ASS 基础生成
	2. 文件：「llama_srv.py」；职责：「llama-server.exe」 单实例管理：同模型复用、切模型先终止旧进程、Windows Job Object 兜底清理
	3. 文件：「llama_srv.py」 + 「sub.py」；职责：通过本地 HTTP/OpenAI 兼容接口调用 GGUF 模型
	4. 文件：「style_memory.py」；职责：读取 「init/vocab/style/」 与系列风格文件，拼翻译提示
	5. 文件：「series_glossary.py」、「vocab/series_terms.py」；职责：按作品加载术语、角色名、参考句对，避免跨作品污染
	6. 文件：「asr_postfix.py」、「filler_filter.py」；职责：识别后纠错、重复语气/口头禅过滤
	7. 文件：「context_review.py」、「context_llm_review.py」；职责：上下文审校（可选）
	8. 文件：「quality_report.py」、「subtitle_qa.py」；职责：质量统计与字幕检查

【2.5 输出层】

「subtitle_export.py」 负责【所有分类目录命名与复制规则】：

	1. 模型标签：识别模型 + 翻译模型，例如 「MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译」；
	2. 目录格式：「KoeSub AI翻译[<模型链>][<SRT|ASS>]」；
	3. 语言子目录：「简体」、「繁体」、「简日双语」、「繁日双语」、「日语」；
	4. 语言选择为「全部」时（「--mo 6」 / 右键 5），生成分类目录；
	5. 单选时保持 flat 同目录同名，避免过度嵌套；
	6. 生成 ASS 后把 「ASS\简体\<video>.ass」 复制到视频同目录 「<video>.ass」。

关键函数：

	from subtitle_export import (
	    PROJECT_NAME,            # "KoeSub AI翻译"
	    make_model_tag,          # 由 asr/mt/ocr 生成模型标签
	    catalog_root_name,       # 生成目录名
	    publish_single_track,    # 单轨字幕分类导出
	    publish_dual_track,      # OCR/ASR 双轨分类导出
	)

	输出目录用【中文方括号】与中文子目录名，是面向中文用户的稳定契约；修改 「subtitle_export.py」 时请同步更新测试与文档。

【2.6 支持层】

	1. 文件：「paths.py」；职责：统一计算 「ROOT/运行记录/字幕输出/测试素材」；所有临时文件进 「运行记录」，不污染仓库
	2. 文件：「ass_style.py」；职责：读取 「init/ass_global_styles.txt」 并合并 ASS 样式
	3. 文件：「timed_run.py」；职责：子进程计时、编码与日志包装
	4. 文件：「asr_cache.py」；职责：识别结果缓存（避免重复跑同视频）
	5. 文件：「compare_video.py」；职责：生成左右对比预览
	6. 文件：「wizard.py」；职责：旧版交互式向导
	7. 文件：「hymt_batch.py」、「hymt_tr.py」、「hymt_srv.py」；职责：Hy-MT3 批量/单文件/服务入口

【3. 主流程数据流（以 MOSS 为例）】

	输入视频
	  │
	  ├─[1] ffmpeg 抽音频 → 16k mono wav / 44.1k wav
	  │
	  ├─[2] 人声分离（可选）
	  │      Demucs 或 BS-Roformer（roformer_sep.py）→ vocals.wav
	  │      显存不足或已分离时可跳过（--no-sep）
	  │
	  ├─[3] MOSS 识别（moss_asr.py）
	  │      → 原始分段 segments[{start,end,text}]
	  │      → 长片按窗口切块（默认约 170s/块），逐块识别后合并
	  │
	  ├─[4] 识别后处理
	  │      ├─ 连续重复行折叠（处理循环幻觉）
	  │      ├─ 可疑段救援（gap/overlap/blind_gap/ref_gap）
	  │      ├─ Whisper 切句导引（可选，重切 MOSS 长段）
	  │      ├─ 第二意见共识（可选，Haas+Whisper/Qwen3）
	  │      ├─ 逐句复听（歌曲/短 PV，可选）
	  │      └─ 术语纠错（dict_names.fix_ja + asr_fix + series terms）
	  │
	  ├─[5] 翻译
	  │      ├─ 组装提示词：系统提示 + 全局风格 + 系列术语 + 翻译记忆 + 上下文
	  │      ├─ llama_srv.ensure(model) 启动或复用 llama-server
	  │      ├─ 分批请求，解析结果，重试/回退
	  │      └─ 简繁转换（OpenCC）与术语后处理
	  │
	  └─[6] 导出（subtitle_export.py）
	         ├─ 生成 SRT / ASS / LRC 文本
	         ├─ 按语言与格式写分类目录
	         └─ 复制简体 ASS 到视频旁边

【3.1 为什么 MOSS 要切块？】

MOSS-Transcribe-Diarize 0.9B 对长音频的显存占用与重复幻觉会随长度增长。「full_moss.py」 对超过阈值的视频按约 170 秒切块；块边界交给 Whisper 导引/文本对齐校正，避免时间轴漂移。短于 4 分钟的 PV 使用精修配方，开启切句导引与复听。

【3.2 共识纠错为什么不会越改越错？】

「consensus_asr.py」 的约束：

1. 只在至少两个独立第二意见给出相同替换时考虑改字；
2. 候选替换必须通过近音（pykakasi/假名）、长度差、术语保护检查；
3. 不改变时间轴、不增删行、不碰歌词；
4. 修改写入审计日志，可回滚。

因此它是「受限第二意见」，不是让另一个模型重写整句。

【3.3 OCR 流水线细节】

1. 「flow_ocr.py」 调用 「init/flowocr_runtime/venv」 中的 FlowOCR（或 「FLOWOCR_BIN」）：
	1. 抽帧（「--fps」，根据 「--quality」）；
	2. OCR 检测/识别；
	3. 「tracks」 将同一文本框跨帧串成 track；
	4. 「export」 导出带开始/结束时间的 SRT / JSON；
	5. 「timing」 输出时轴检查 JSON。
2. 「galgame_combo.py」 再将其与 ASR 日文结果合并：
	6. 【融合模式】：同一时间段若 OCR 与 ASR 都有文本，按包含关系/长度/置信度选更全者，其余去重；
	7. 【双轨模式】：同一时间轴写两条 Dialogue，「Default」=ASR，「Default1」=OCR，不做互补。
3. 行长度超过 「--linebreak」（默认 30 字）插入换行。

【3.4 输出分类规则】

	# 伪代码（与 subtitle_export.py 一致）
	lang_dir = {"s": "简体", "t": "繁体", "sj": "简日双语", "tj": "繁日双语", "ja": "日语"}
	root = f"KoeSub AI翻译[{asr_label}识别+{mt_label}翻译][{fmt.upper()}]"
	dst = video_dir / root / lang_dir[lang] / f"{video_stem}.{fmt}"
	# 若 fmt == "ass" 且 lang == "s"：复制到 video_dir / f"{video_stem}.ass"

【4. llama-server 生命周期与显存治理】

「llama_srv.py」 解决三个问题：

1. 【重复启动】：同一模型复用已监听端口；不同模型先优雅终止旧进程，再启动新进程。
2. 【残留进程】：使用 Windows Job Object 设置 「KILL_ON_JOB_CLOSE」，主进程退出/崩溃时子进程自动结束。
3. 【端口冲突】：按模型键与端口探测可用性，日志写入 「运行记录」。

模型注册表示例（「sub.py」 顶部）：

	VKSRV = {
	    "bin": models/runtime/llamacpp-vk/llama-server.exe,
	    "models": {
	        "gal37vk": (model=Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf, ...),
	        "galvk":   (model=GalTransl-7B-v2.6-Q6_K.gguf, ...),
	    },
	}
	HYMT = {
	    "bin": models/runtime/llamacpp/llama-server.exe,
	    "models": {"hymt7": ..., "hymt30": ...},
	}

	模型文件名含中文括号与日期是历史兼容命名；请手动下载并重命名为上述名称。下载地址与目录见 MODELS.md；换默认模型键改根目录 「config.json」。

【5. 配置系统】

【5.1 「config.json」（主配置）与 「init/config.ini」（旧版兼容）】

	1. 根目录 「config.json」：主配置，由 「init/settings.py」 读取。控制默认翻译模型键（「defaults.translate_model」）、翻译预设、默认 ASR 引擎、输出语言、输出格式、输出目录、批大小、源语言，以及 OCR 标签/换行字数。入口脚本只写默认值，命令行参数优先。
	2. 「init/config.ini」：旧版兼容配置（「sub.py」 等使用），所有键都有代码默认值，缺文件也能启动。

【5.2 「init/profiles.ini」】

按硬件/场景定义翻译与识别档位，「--preset 11」 等编号即对应此文件中的 profile。

【5.3 词典与风格目录】

	init/vocab/
	├─ style/
	│  ├─ global_style.md          # 全局口吻/格式规则（已内置）
	│  ├─ lyrics_style.md          # 歌词/BGM 专用规则（已内置）
	│  └─ reference_pairs.tsv      # 全局参考句对（已内置）
	├─ series/
	│  └─ <作品名>/
	│     ├─ terms.tsv
	│     ├─ asr_fix.tsv
	│     ├─ style.md
	│     └─ reference_pairs.tsv
	├─ lexicon/                    # 严格“刀闸”词库（已内置，TSV）
	├─ out/tm.tsv                  # 翻译记忆（已内置）
	├─ ext/                       # 日中对照句库等扩展参考资源（已内置）
	├─ titles/                     # 作品别名索引（已内置）
	└─ characters/                 # 角色/术语索引（已内置 SQLite + JSONL）

数据原则：【运行时所需的功能性词库随仓库分发】（「style/」、「series/」、「lexicon/」、「characters/」、「titles/」、「ext/」、「out/tm.tsv」 等），可直接生效；仅排除 「vocab/cache/」（约 1.5GB 第三方归档缓存）、「out/pairs.jsonl」（约 340MB 中间语料）、测试视频、运行日志与模型权重。缺少可选文件时各模块仍会自动降级为空词典，不影响主流程。

【6. 性能与资源】

	1. 【显存】：MOSS（约 2GB）+ 7B GGUF（Q4/Q6 约 5–6GB）在 8GB 卡上串行运行；翻译前会释放 MOSS/Whisper 缓存。
	2. 【磁盘】：「运行记录/」 保存中间音频、抽帧、JSON 和日志；一次 24 分钟正片约 1–3GB，可定期清理。
	3. 【CPU】：ffmpeg 抽音频和 FlowOCR CPU 模式最吃 CPU；批量处理 「--par 2」 对 16GB 内存较稳。
	4. 【缓存】：相同视频再次运行会复用中间 WAV/OCR/ASR（除非 「--fresh」 或 「--force」）。

【7. 已知边界】

1. MOSS 裸识别偶发重复行/幻觉，已用折叠和共识缓解，但极端 BGM/合唱段仍可能出错。
2. 屏幕字 OCR 依赖字体清晰度；低分辨率、花字、竖排可能漏字，可用 「--quality high」 或 「--recheck」。
3. 翻译模型为本地 7B 级 GGUF，专名与长难句仍建议人工校对；术语表能显著提升一致性但不是万能。
4. 仅支持 Windows 10/11（BAT、「taskkill」、Job Object、DLL 路径均按 Windows 设计）；Linux/macOS 需要自行适配。

【8. 扩展点速查】

	1. 新增识别引擎：在 「sub.py」/「full_moss.py」 增加模型注册与调用函数；输出统一 「[{start,end,text}]」。
	2. 新增翻译模型：在 「sub.py」 模型表增加条目与启动参数；确保 「llama_srv.py」 可管理。
	3. 新增输出格式：在 「subtitle_export.py」 增加渲染函数，并更新 「--fmt」 解析。
	4. 新增 BAT：复制一个现有 BAT，改菜单文案与参数即可；不要改业务代码。
	5. 新增词库：放 「init/vocab/series/<作品名>/」，无需改代码。

更具体的接口签名与调用示例见 DEVELOPMENT.md。
