【KoeSub 实测报告与复现方法（中文）】

	本文汇总 KoeSub 在开发环境中的真实测试结果，并给出复现命令。测试使用本地视频片段，不包含任何受版权保护的素材；请自备合法测试视频。

	English: TESTING.en.md · 使用说明：USAGE.md

测试环境：

	1. Windows 11 x64
	2. NVIDIA RTX 4060 Laptop GPU，8GB 显存
	3. 内存 16GB
	4. Python 3.11.1（主环境），PyTorch 2.5.1 + CUDA 12.1
	5. MOSS / faster-whisper / llama.cpp Vulkan / FlowOCR 1.2.0

【1. ASR 原生识别 CER 对比】

【1.1 方法】

	1. 选取 3 个带人工日文参考的片段：OP（约 201 字）、ED（约 144 字）、PV（约 211 字）。
	2. 关闭所有词库、热词、术语提示、系列后处理；只运行模型原生识别。
	3. CER 计算前统一去掉标点与空白；模型输出连续重复行时，同时记录「原样」与「折叠连续重复」两种口径。

【1.2 结果】

	1. 模型 / 模式：【MOSS 裸识别（折叠连续重复）】；OP：【21.4%】；ED：【2.8%】；PV：13.7%；3 段平均：【12.6%】
	2. 模型 / 模式：MOSS 裸识别（原样，不折叠）；OP：21.4%；ED：2.8%；PV：64.9%；3 段平均：29.7%
	3. 模型 / 模式：Haas-ja-v1.0-f16 GGUF；OP：33.8%；ED：8.3%；PV：12.8%；3 段平均：18.3%
	4. 模型 / 模式：Haas-ja-v1.0-q8_0 GGUF；OP：34.3%；ED：8.3%；PV：12.8%；3 段平均：18.5%
	5. 模型 / 模式：Parakeet ONNX INT8 整段；OP：27.9%；ED：11.8%；PV：19.0%；3 段平均：19.6%
	6. 模型 / 模式：Qwen3-ASR-1.7B；OP：49.8%；ED：6.2%；PV：11.8%；3 段平均：22.6%
	7. 模型 / 模式：【MOSS 正式流水线（带术语/后处理，参考项）】；OP：【17.4%】；ED：【0.0%】；PV：【1.9%】；3 段平均：【6.4%】

结论：

1. MOSS 裸识别综合 CER 最低，且在 OP、ED 上明显领先；PV 上 Haas/Qwen3 略低 1–2 个百分点，但差距很小。
2. MOSS 的重复幻觉可以被「折叠连续重复行」和术语/后处理显著修正（PV 64.9% → 13.7% → 1.9%）。
3. 因此 KoeSub 默认选 MOSS 作为主识别，并把其他模型作为【受限第二意见】而不是替代品。
4. 备选模型各有短板（漏句、时间轴合并、专名错误），不建议盲目切换。

【1.3 复现思路】

	# 准备带日文参考的片段与参考文本后，可使用项目中的 CER/对比脚本
	env\Scripts\python.exe init\compare_video.py --help
	env\Scripts\python.exe init\subtitle_qa.py "<输出目录>" --json

	若要复现裸模型 CER：直接调用 「moss_asr.transcribe_wav(..., glossary=None, gap_rescue=False)」 或对应模型入口，关闭所有后处理，再按「去标点空白 + 字符编辑距离 / 参考字数」计算。

【2. 端到端速度】

	1. 任务：24 分钟正片：MOSS 单遍 + 翻译；环境：RTX 4060 8GB；耗时：约 6.8 分钟（408s）；备注：280 段
	2. 任务：24 分钟正片：完整生产模式（风格记忆/后处理）；环境：RTX 4060 8GB；耗时：约 9.4 分钟（563s）；备注：278 段
	3. 任务：3 分钟 Galgame：OCR + Cohere 2.0 融合；环境：RTX 4060 8GB；耗时：约 37 秒；备注：复用翻译缓存
	4. 任务：20 秒片段：MOSS 全语言分类；环境：同上；耗时：< 1 分钟；备注：5 类字幕 + 视频旁简体 ASS

	速度受显卡、显存带宽、视频码率、字幕密度影响，以上仅为参考。

【3. 翻译风格记忆效果】

同一 24 分钟正片（278 句），对比人工参考中文字幕：

	1. 指标：完全一致率；基线（无风格记忆）：4.9%；加载本地风格/术语记忆：【28.4%】
	2. 指标：近似 ≥ 80 分比例；基线（无风格记忆）：14.1%；加载本地风格/术语记忆：【39.4%】
	3. 指标：平均字符相似度；基线（无风格记忆）：47.5；加载本地风格/术语记忆：【64.0】

说明：风格记忆来自 「init/vocab/style/」 与 「init/vocab/series/<作品>/」 中的通用口吻规则、术语表和参考句对。仓库已内置这批功能性词库数据，新用户首次运行即可加载；如需进一步提升，可按 USAGE.md 第 9 节继续追加自己的作品术语。

【4. OCR 与双轨输出回归】

【4.1 测试内容】

	1. 3 分钟 Galgame 片段（有语音 + 屏幕对话框文字）
	2. 运行 OCR + Cohere 2.0 融合（23 号 BAT）
	3. 运行 OCR + MOSS 双轨对比（24 号 BAT）

【4.2 结果】

	1. 双轨 ASS 简体/繁体（Default=语音，Default1=OCR）：写入「KoeSub AI翻译[百度飞桨PP-OCRv6识别+ASR识别+翻译][ASS]」的 简体/繁体。
	2. 纯语音 SRT（简体/繁体/简日双语/繁日双语）与简日/繁日双语 ASS：写入「KoeSub AI翻译[ASR识别+翻译]」的对应 [SRT]/[ASS] 目录，不写 OCR。
	3. 视频同目录自动生成 「<视频名>.ass」，内容与双轨 ASS 简体字节一致。
	4. 双轨 ASS 共 65 条 Dialogue：「Default」（语音）41 条，「Default1」（OCR）24 条。
	5. OCR 长行按 30 字自动 「\N」 换行；「Default」 / 「Default1」 样式互不干扰。

【4.3 复现命令】

	# 截取 3 分钟测试片段到 测试素材
	ffmpeg -ss 00:00:00 -t 180 -i "input.mp4" -c copy "测试素材\clip_3min.mp4"

	# OCR + C2 融合
	启动器\23.正片-Galgame【OCR+C2融合】.bat "测试素材\clip_3min.mp4"

	# 查看输出
	Get-ChildItem "测试素材" -Recurse | Where-Object { $_.Name -match "clip_3min" }

【5. 输出契约测试】

	# 1) 语法检查
	env\Scripts\python.exe -m compileall -q init scripts

	# 2) 模型/运行时检查
	env\Scripts\python.exe scripts\check_models.py

	# 3) 分类导出单元检查（不加载大模型）
	env\Scripts\python.exe -c "import sys; sys.path.insert(0,'init'); import subtitle_export as E; print(E.make_model_tag('', 'MOSS-Transcribe-Diarize-0.9B', 'Sakura-Galtransl-7B-v3.7-VK')); print(E.catalog_root_name('ASS', E.make_model_tag('百度飞桨PP-OCRv6','Cohere-Transcribe-2.0','Sakura-Galtransl-7B-v3.7-VK')))"

	# 4) 配置读取与只读模型检查（不下载）
	env\Scripts\python.exe -c "import sys; sys.path.insert(0,'init'); import settings; print(settings.default('translate_model'))"
	env\Scripts\python.exe scripts\check_models.py --all

【6. 已知失败案例与限制】

	1. 现象：MOSS 长片偶发重复同一句；原因：纯音频长上下文循环；缓解：连续重复折叠 + 质量门 + 局部重识
	2. 现象：纯 BGM/合唱段漏句；原因：人声弱/被伴奏盖住；缓解：开启人声分离（BS-Roformer/Demucs）或参考字幕救援
	3. 现象：角色名同音异字；原因：模型听音写汉字；缓解：在 「init/vocab/series/<作品>/terms.tsv」 添加术语
	4. 现象：OCR 竖排/花字漏识别；原因：字体/背景复杂；缓解：「--quality high」、「--small-text on」、提高采样帧率
	5. 现象：8GB 显卡翻译 OOM；原因：7B Q6 + 长上下文；缓解：降低 「--batch」、换 Q4 模型、关闭其他显存占用
	6. 现象：翻译风格不稳定；原因：本地小模型；缓解：加 「style.md」、参考句对，或换更大模型

【7. RTX 3060 Ti 8GB + 16GB 内存 + 32GB 虚拟内存回归（2026-12-24）】

【7.1 环境】
	1. Windows 11 x64
	2. NVIDIA RTX 3060 Ti，8192 MiB 显存
	3. 内存 16GB，Windows 页面文件 32GB
	4. 发布前配置：config.json 使用 manual 指向已有模型目录逐项测试；最终提交恢复为 auto

【7.2 BAT 回归结果】
	1. 01、01B、02、03、04、05、06、06B、07、08、09、10、11、12、13、14、15、16、17、18、19、20、21、22、23、24、25 与右键菜单 BAT 全部实测。
	2. 10 秒测试片段典型耗时：Cohere 2.0 约 90–130 秒；MOSS 约 150–170 秒；OCR 约 60–110 秒；OCR + C2 双轨约 160 秒。
	3. 10 号 Hy-MT3 30B 纯 CPU 单句：模型加载约 61 秒，翻译约 121 秒，总计约 189 秒，输出成功。
	4. 13 号交互向导流水线成功输出字幕；测试包装器停在最终 pause 超时属于测试脚本行为，BAT 本身交互正常。

【7.3 本次修复并验证的问题】
	1. 右键菜单与 15 号文件夹批量：full_moss.py 的 --flat 未把输出切到视频同目录，导致写到 init\字幕输出；已修复并重测通过。
	2. full_moss.py：--flat 同时带显式 --outdir 时（galgame_combo 工作目录）保留显式目录；修复 OCR+ASR 双轨 ASR 复用结果路径。
	3. Cohere C2 拼句：0.4 秒停顿的「お願い／やめて」被并成一句；无参考字幕时停顿阈值从 0.42 秒改为 0.35 秒，clip10 重测为 5 句：青葉 / お願い / やめて。/ こんなこと / どうして。
	4. 短片段对白被误判 OP/ED 歌词：lyric_layout 增加总字数小于 24 不按歌词处理；clip10 译文恢复对白风格。
	5. 双轨分类目录：双轨 ASS 使用 OCR+ASR 模型标签；纯 ASR 的 SRT 与双语 ASS 使用仅 ASR 模型标签；SubAuto 与 KoeSub 同步修复并单测、实测通过。
	6. 18 号对比预览：空参考字幕参数导致崩溃，已修复。
	7. 15 号 BAT 原文件仅 LF 换行导致 cmd 解析失败，已转为 CRLF（保持 GBK）。

【8. 如何提交你的测试结果】

欢迎在 Issue / PR 中附上：

	1. GPU 型号与显存、内存
	2. 模型名称与量化等级
	3. 测试片段时长与类型（正片 / OP / ED / Galgame）
	4. 是否使用术语表/风格记忆
	5. CER 或人工评分表（注明计算口径）

我们会把可复现的数据补充到本页。
