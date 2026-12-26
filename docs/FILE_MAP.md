【KoeSub 文件地图（中文）】

	本文逐个说明仓库里的目录与文件：它是什么、什么时候会用到、怎么调用。第一次阅读代码或排查故障时从这里查最快。

	English: FILE_MAP.en.md · 项目主页：README.md（../README.md）

【1. 仓库根目录】

	1. 文件 / 目录：「README.md」；说明：中文主页：项目定位、亮点、实测数据、快速开始、文档索引
	2. 文件 / 目录：「README.en.md」；说明：英文主页
	3. 文件 / 目录：「LICENSE」；说明：MIT 许可（本项目代码）
	4. 文件 / 目录：「NOTICE.md」；说明：第三方模型、运行时与许可说明
	5. 文件 / 目录：「.gitignore」；说明：排除虚拟环境、模型权重、运行记录、个人词库、成品字幕与音视频
	6. 文件 / 目录：「requirements.txt」；说明：主环境 Python 依赖
	7. 文件 / 目录：「requirements-cohere.txt」；说明：Cohere 2.0 隔离环境依赖
	8. 文件 / 目录：「requirements-flowocr.txt」；说明：FlowOCR 隔离环境依赖
	9. 文件 / 目录：「requirements-dev.txt」；说明：开发依赖（pytest/ruff，可选）
	10. 文件：「KoeSub.bat」；说明：根目录一键启动图形界面（调用 「启动器/KoeSub_GUI.py」）
	11. 文件 / 目录：「启动器/」；说明：图形界面脚本与 28 个详细 BAT 入口集中存放，避免根目录堆满 BAT
	12. 文件：「启动器/KoeSub_GUI.py」；说明：Tkinter 图形界面：选视频/文件夹、模式、引擎、输出格式、实时日志
	13. 文件：「启动器/右键_选择模式.bat」；说明：资源管理器右键 / 拖拽入口：选识别引擎、语言、格式
	14. 文件 / 目录：「docs/」；说明：使用、架构、开发、模型、测试、文件地图（中英文）
	15. 文件 / 目录：「scripts/」；说明：环境安装、模型下载、检查脚本、右键注册
	16. 文件 / 目录：「init/」；说明：全部 Python 源码、配置、提示词、空白词库模板与模型目录

【28 个一键 BAT（位于「启动器」）】

	BAT 均为 GBK 编码 + CRLF，Windows 双击运行；接收视频/文件夹路径作为第一个参数。

	1. BAT：「启动器\01.正片-日简双语【TW识别+GalTransl】.bat」；作用：旧版 TW（TransWithAI）识别 + GalTransl 翻译，日简双语
	2. BAT：「启动器\01B.正片-二合一【TW精准+v3短句补漏】.bat」；作用：TW 精准轨 + Whisper v3 短句补漏
	3. BAT：「启动器\02.正片-纯简体【TW识别+GalTransl】.bat」；作用：TW 识别，仅简体中文
	4. BAT：「启动器\03.正片-纯繁体【TW识别+GalTransl】.bat」；作用：TW 识别，仅繁体中文
	5. BAT：「启动器\04.正片-自选输出【TW识别+GalTransl】.bat」；作用：TW 识别，交互选择输出语言/格式
	6. BAT：「启动器\05.正片-快速不分离【large-v3 直识】.bat」；作用：跳过人声分离，Whisper large-v3 直接识别
	7. BAT：「启动器\06.音乐-OPED【滑窗识别+歌词吸附】.bat」；作用：OP/ED/歌曲：滑窗识别、歌词时间轴吸附
	8. BAT：「启动器\06B.音乐-TW识别【TransWithAI源+我们拆句】.bat」；作用：音乐用 TW 识别，内部拆句
	9. BAT：「启动器\07.整文件夹-批量【并行分离+串行识别】.bat」；作用：文件夹批量：并行人声分离、串行识别翻译
	10. BAT：「启动器\08.歌词对齐【强制对齐+文本100%】.bat」；作用：已有日语歌词文本，用强制对齐生成时间轴
	11. BAT：「启动器\09.字幕回填【tsv回填成srt】.bat」；作用：将人工修改的 TSV 回填成 SRT
	12. BAT：「启动器\10.翻译-HyMT3【30B+纯CPU】.bat」；作用：Hy-MT3 30B 纯 CPU 翻译（无独显可用）
	13. BAT：「启动器\11.菜单版-自选引擎【full.py】.bat」；作用：旧版交互菜单，调用 「full.py」
	14. BAT：「启动器\12.旧版-字幕生成【sub.py】.bat」；作用：旧版入口，调用 「sub.py」
	15. BAT：「启动器\13.旧版-流水线向导【wizard.py】.bat」；作用：旧版交互向导
	16. BAT：「启动器\14.旧版-歌曲字幕【song.py】.bat」；作用：旧版歌曲字幕流程
	17. BAT：「启动器\15.文件夹-右键批量【原目录+同名】.bat」；作用：文件夹批量 + 右键菜单，按语言/格式输出，支持分类目录
	18. BAT：「启动器\16.正片-MOSS新引擎【日简双语】.bat」；作用：【默认推荐】：MOSS 识别 + Sakura 翻译，日简双语
	19. BAT：「启动器\17.屏幕字-galgame【OCR+翻译】.bat」；作用：FlowOCR 屏幕字 OCR + 翻译
	20. BAT：「启动器\18.对比预览视频【可选参考+打码】.bat」；作用：生成字幕对比预览视频（可叠加参考字幕/打码）
	21. BAT：「启动器\19.正片-Cohere2.0【高速识别+翻译】.bat」；作用：Cohere 2.0 识别 + 翻译
	22. BAT：「启动器\20.正片-Cohere2.0极速草稿【跳过BS与共识】.bat」；作用：C2 极速草稿：跳过 BS 分离与共识
	23. BAT：「启动器\21.正片-MOSS极速草稿【跳过BS补漏与共识】.bat」；作用：MOSS 极速草稿
	24. BAT：「启动器\22.正片-Galgame【OCR+MOSS融合】.bat」；作用：OCR + MOSS 【融合】（自动取更全文本）
	25. BAT：「启动器\23.正片-Galgame【OCR+C2融合】.bat」；作用：OCR + C2 【融合】
	26. BAT：「启动器\24.正片-Galgame【OCR+MOSS双轨对比】.bat」；作用：OCR + MOSS 【双轨】：「Default」=语音，「Default1」=OCR
	27. BAT：「启动器\25.正片-Galgame【OCR+C2双轨对比】.bat」；作用：OCR + C2 【双轨】

【2. 「scripts/」】

	1. 文件：「setup_env.bat」；说明与用法：双击安装主环境/Cohere/可选 FlowOCR；调用 「setup_env.ps1」
	2. 文件：「setup_env.ps1」；说明与用法：创建 「env」、「env_cohere」 并安装 PyTorch CUDA 12.1 与依赖
	3. 文件：「setup_flowocr.bat」；说明与用法：创建 「init/flowocr_runtime/venv」 并安装 「flowocr==1.2.0」
	4. 文件：「check_models.py」；说明与用法：只读检查模型/运行时/OCR 是否齐全；缺项打印期望路径与 「docs/MODELS.md」 章节；【不下载】
	5. 文件：「check_paths.py」；说明与用法：扫描 「*.py」 是否残留盘符绝对路径（CI/发布前检查）
	6. 文件：「install_right_click.ps1」；说明与用法：注册当前用户资源管理器右键菜单
	7. 文件：「uninstall_right_click.ps1」；说明与用法：移除右键菜单

【3. 「init/」 顶层配置】

	1. 文件：「config.json」（仓库根目录）；说明：【主配置】：默认翻译模型键、预设、ASR 引擎、输出语言/格式/目录、批大小、OCR 标签与换行字数；由 「init/settings.py」 读取
	2. 文件：「settings.py」；说明：读取根目录 「config.json」，提供 「get()/default()」，缺文件时回退内置默认值
	3. 文件：「config.ini」；说明：旧版兼容配置（「sub.py」 使用，缺文件可运行）
	4. 文件：「profiles.ini」；说明：硬件档位/翻译预设（「--preset 11」 等）
	5. 文件：「ass_global_styles.txt」；说明：全局 ASS 样式模板（「Default」 语音、「Default1」 OCR）
	6. 文件：「prompts/proofread_leader.md」；说明：校对组长提示词模板（识别校对 + 翻译终审）

【4. 「init/」 流程与识别脚本】

	1. 文件：「full_moss.py」；说明：MOSS 主流水线（CLI；「--mo/--fmt/--mt/--preset/--batch/--no-tr/--outdir/--song/--sep/--fix」 等）
	2. 文件：「full_cohere.py」；说明：Cohere 2.0 主流水线（参数兼容 MOSS）
	3. 文件：「full_moss_series.py」；说明：分集/系列 MOSS 入口，被 「galgame_combo.py」 复用
	4. 文件：「full.py」；说明：旧版 TW/多模型识别与对比入口（「--models/--asr/--recall/--lyrics」 等）
	5. 文件：「flow_ocr.py」；说明：FlowOCR 屏幕字 OCR 流程：抽帧、OCR、时间轴、翻译、ASS 生成
	6. 文件：「flow_recheck.py」；说明：OCR 回读补字/复检辅助（依赖 FlowOCR 环境）
	7. 文件：「galgame_combo.py」；说明：OCR + ASR 融合/双轨：`--backend moss
	8. 文件：「batch_queue.py」；说明：文件夹批量队列（「--engine/--mo/--fmt/--same-dir/--par/--rec/--force」）
	9. 文件：「moss_asr.py」；说明：MOSS 模型加载、分块识别、漏句救援接口
	10. 文件：「cohere_asr.py」；说明：Cohere 2.0 识别（在 「env_cohere」 运行；「--wav/--out/--language/--gap」）
	11. 文件：「cohere_ref_align.py」；说明：C2 识别结果与参考文本的时间对齐辅助
	12. 文件：「consensus_asr.py」；说明：受限第二意见共识（Haas + Whisper / 可选 Qwen3）
	13. 文件：「asr_combo.py」；说明：C2 + Haas + TW/V2 强组合识别实验入口
	14. 文件：「fw_consensus.py」；说明：独立进程 Whisper 第二意见转写（JSON 输入输出）
	15. 文件：「fw_guide.py」；说明：独立进程 Whisper 切句导引
	16. 文件：「qwen_consensus.py」；说明：Qwen3-ASR 第二意见（可选 「hwq」）
	17. 文件：「asr_cache.py」；说明：识别结果缓存
	18. 文件：「asr_quality.py」；说明：识别质量门（重复/退化/尾段判断）
	19. 文件：「gap_vad.py」；说明：VAD 漏句检测
	20. 文件：「blind_gap_rescue.py」；说明：盲区漏句救援（按能量/VAD 找漏句）
	21. 文件：「overlap_rescue.py」；说明：重叠/低置信片段救援
	22. 文件：「ref_align.py」；说明：参考字幕/歌词与识别结果对齐
	23. 文件：「ref_gap_rescue.py」；说明：按参考时间窗定向补识
	24. 文件：「asr_postfix.py」；说明：识别后处理：纠错规则、断句合并、非台词过滤
	25. 文件：「filler_filter.py」；说明：重复语气/填充词过滤（按作用域）
	26. 文件：「subtitle_qa.py」；说明：字幕质量检查 CLI（「python init/subtitle_qa.py <outdir> --json」）
	27. 文件：「quality_report.py」；说明：质量统计与 Excel 报告（可选 「pywin32」 按钮）
	28. 文件：「lyrics_align.py」；说明：歌词强制对齐 CLI（「视频 歌词.txt [--sep] [--outdir]」）
	29. 文件：「lyric_layout.py」；说明：歌词分层/样式布局
	30. 文件：「song.py」；说明：旧版歌曲字幕流程
	31. 文件：「retranslate_ass.py」；说明：已有 ASS 只重翻译（不重识别）
	32. 文件：「wizard.py」；说明：旧版交互向导
	33. 文件：「hymt_batch.py」；说明：Hy-MT3 批量翻译辅助
	34. 文件：「hymt_srv.py」；说明：Hy-MT3 服务启动/健康检查
	35. 文件：「hymt_tr.py」；说明：Hy-MT3 单文件翻译入口
	36. 文件：「timed_run.py」；说明：子进程计时/日志包装（「python init/timed_run.py ...」）
	37. 文件：「_make_bats.py」；说明：开发辅助：生成/更新 BAT 菜单脚本（可选）

【5. 「init/」 翻译与导出脚本】

	1. 文件：「sub.py」；说明：核心库：模型注册表、翻译调用、提示词、SRT/ASS/LRC 读写、旧版 CLI
	2. 文件：「llama_srv.py」；说明：「llama-server.exe」 单实例/端口/Job Object 生命周期管理
	3. 文件：「subtitle_export.py」；说明：【输出契约】：模型标签、分类目录、SRT/ASS 导出、双轨 ASS、视频旁简体 ASS 副本
	4. 文件：「ass_style.py」；说明：读取/合并 「ass_global_styles.txt」
	5. 文件：「paths.py」；说明：统一运行目录、临时目录、日志与 「run_cli」
	6. 文件：「style_memory.py」；说明：本地风格记忆与参考句对检索
	7. 文件：「style_learn.py」；说明：从参考字幕学习风格/句对
	8. 文件：「series_glossary.py」；说明：按作品加载/提取术语、人名与参考句对
	9. 文件：「context_review.py」；说明：上下文审校辅助
	10. 文件：「context_llm_review.py」；说明：用 LLM 做上下文审校（可选）
	11. 文件：「compare_video.py」；说明：生成字幕对比预览视频（参考字幕/打码）
	12. 文件：「roformer_sep.py」；说明：BS-Roformer 人声分离（可选）
	13. 文件：「sep_one.py」；说明：单文件人声分离入口（调用 「full.py」）

【6. 「init/vocab/」 词典与记忆模板】

	1. 文件：「dict_names.py」；说明：通用词典接口与内置动漫术语：「set_lang/cv/fix_ja/protect/restore/post_fix」 等
	2. 文件：「lexicon_gate.py」；说明：严格“刀闸”词库门闸（按作用域加载 TSV，缺文件自动为空）
	3. 文件：「series_terms.py」；说明：按作品加载术语/角色/参考句对
	4. 文件：「anime_title_lookup.py」；说明：作品名/别名索引加载（内置 「titles/」 索引）
	5. 文件：「character_lookup.py」；说明：角色表查询辅助 CLI
	6. 文件：「tm.py」；说明：翻译记忆/近音纠错加载（「out/tm.tsv」 可选）
	7. 文件：「asr_fix_all.tsv」；说明：全局识别纠错入口（可按需追加，内置词库同时在 「lexicon/asr_fixes.tsv」）
	8. 文件：「style/global_style.md」；说明：全局翻译风格规则（已内置）
	9. 文件：「style/lyrics_style.md」；说明：歌词/BGM 专用风格规则（已内置）
	10. 文件：「style/reference_pairs.tsv」；说明：全局参考句对（已内置）
	11. 文件：「series/」；说明：按作品术语/角色/参考句对目录（已内置 20 部公开表番，可继续追加）
	12. 文件：「titles/anime_series.json」；说明：作品索引（已内置）
	13. 文件：「titles/alias_index.json」；说明：别名索引（已内置）
	14. 文件：「out/tm.tsv」；说明：翻译记忆（已内置，约 18MB）
	15. 文件：「vocab/lexicon/」、「vocab/characters/」、「vocab/ext/」；说明：内置严格词库、角色索引、日中对照扩展资源
	16. 文件：「vocab/cache/」、「vocab/out/pairs*.jsonl」；说明：大体积可选缓存/中间语料（不入 Git，可用构建脚本重建）
	17. 文件：「style/.research/」；说明：成人向通用研究预设（隐藏目录，仅在成人域显式加载，与表番词库/风格/术语严格隔离）

【7. 「init/models/」 与 「init/flowocr_runtime/」】

模型与运行时【不入 Git】，只保留说明：

	1. 「init/models/README.md」：最小目录树与下载命令
	2. 「init/models/asr/」、「mt/」、「runtime/」、「sep/」、「align/」、「ocr/」：运行时生成/用户放置
	3. 「init/flowocr_runtime/」：由 「scripts/setup_flowocr.bat」 创建

完整路径与下载链接见 MODELS.md。

【8. 运行产物（均不入 Git）】

	1. 目录：「运行记录/」；说明：每次运行的日志、临时音频、识别/OCR 中间 JSON
	2. 目录：「字幕输出/」；说明：部分流程的中间字幕/审计输出
	3. 目录：「测试素材/」；说明：用户自备测试视频（建议）
	4. 目录：视频同目录 「KoeSub AI翻译[...][SRT/ASS]/」；说明：最终分类字幕
	5. 目录：视频同目录 「<视频名>.ass」；说明：自动复制的简体 ASS，方便直接观看

【9. 快速定位：我想改 X 去哪里？】

	1. 想改什么：默认翻译模型/提示词；改哪里：「init/sub.py」（模型表、「preset_sys」）
	2. 想改什么：输出目录名/语言分类；改哪里：「init/subtitle_export.py」（「PROJECT_NAME」、「category_paths」）
	3. 想改什么：OCR 行宽/样式；改哪里：「init/galgame_combo.py」（「--linebreak」）、「init/ass_global_styles.txt」
	4. 想改什么：识别流程/救援/共识；改哪里：「init/full_moss.py」、「init/consensus_asr.py」、「init/blind_gap_rescue.py」
	5. 想改什么：右键菜单/批量；改哪里：「启动器\右键_选择模式.bat」、「init/batch_queue.py」
	6. 想改什么：安装/模型说明；改哪里：「scripts/setup_env.*」、「scripts/check_models.py」、「docs/MODELS.md」
	7. 想改什么：默认模型/输出设置；改哪里：根目录 「config.json」（由 「init/settings.py」 读取）
	8. 想改什么：文档；改哪里：「README.md」、「docs/*.md」
