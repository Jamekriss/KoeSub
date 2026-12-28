【KoeSub 使用说明（中文）】

	本文面向第一次接触 KoeSub 的用户：从安装、下载模型、运行第一个字幕，到右键批量、Galgame OCR + 语音融合、歌词对齐和常见故障排查。

	英文版：USAGE.en.md · 项目主页：README.md（../README.md） · GitHub：https://github.com/Jamekriss/KoeSub

【合规声明】

	1. 本项目仅用于个人学习、技术研究、日语学习和字幕制作辅助，严禁商业盈利、付费服务、盗版传播、侵权转载或任何违法用途。

	2. 使用者须自行确认对视频、音频、字幕与模型拥有合法权利；第三方组件与模型许可详见根目录 NOTICE.md。

【1. 它适合什么场景？】

	1. 没字幕的日语动画、PV、OP/ED
	2. Galgame 过场动画 / 录屏（画面有对话框文字，同时有语音）
	3. 想要日文原文 + 中文翻译双语字幕
	4. 想批量处理一个文件夹的视频
	5. 想对比多个识别/翻译模型，量化 CER 与字幕质量

不适合：需要云端多人协作、需要实时直播同传、或要求 100% 人工级翻译精度的生产交付（建议把 KoeSub 当高效初翻工具）。

【2. 安装前准备】

【2.1 硬件与系统】

	1. Windows 10 / 11 64 位
	2. NVIDIA 显卡（实测 RTX 3060 Ti 8GB 显存成功，推荐 8GB 显存以上）+ 已安装显卡驱动
	3. 内存 16GB 以上，虚拟内存 32GB 以上，预留 30GB 以上磁盘空间（全量模型约 30–40GB）
	4. Python 3.11（主环境）；如果要装 FlowOCR 屏幕字，另装 Python 3.12 或 3.13
	5. 可选：Git

【2.2 安装 Python】

1. 打开 Python 官网下载 3.11.x Windows installer（64-bit）。
2. 安装时勾选 【Add python.exe to PATH】。
3. 打开新的 PowerShell，确认：

	py -3.11 --version

【2.3 获取代码】

	git clone https://github.com/Jamekriss/KoeSub.git
	cd KoeSub

或者下载仓库 ZIP 并解压到任意【非 C 盘/非中文路径】（例如 「KoeSub」）。

【3. 安装运行环境】

双击：

	scripts\setup_env.bat

脚本会：

1. 创建 「env\」：主环境（Python 3.11 + PyTorch CUDA 12.1 + 依赖）。
2. 创建 「env_cohere\」：Cohere Transcribe 2.0 隔离环境（可选）。
3. 询问是否安装 FlowOCR：需要 Python 3.12/3.13，安装到 「init\flowocr_runtime\venv」。

如果只想手动执行：

	powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1
	powershell -ExecutionPolicy Bypass -File scripts\setup_env.ps1 -SkipCohere
	scripts\setup_flowocr.bat

	提示：CUDA 版本不是 12.1 时，可以自己先装对应的 PyTorch，再执行：

	「env\Scripts\python.exe -m pip install -r requirements.txt」。

【4. 手动下载并放置模型（不会自动下载）】

	KoeSub 【不内置模型，启动与识别时也不会静默下载任何模型/OCR 大文件】。需要下载时，在 GUI 的【模型】页手动勾选并点击【一键安装】，可选自动测速或指定魔搭 / HF-Mirror / HuggingFace 来源。

【4.1 最小集合（16 号 BAT 可跑）】

完整下载地址与体积见 MODELS.md，这里给出放哪里、叫什么名字：

	1. 组件：MOSS-Transcribe-Diarize 0.9B；官方地址：https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize；放到：「init\models\asr\01_MOSS\MOSS-Transcribe-Diarize-0.9B\」；文件名/要求：整仓库放入，含 「model-00000-of-00001.safetensors」
	2. 组件：Sakura-Galtransl-7B-v3.7；官方地址：https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7；放到：「init\models\mt\」；文件名/要求：重命名为 「Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf」
	3. 组件：FFmpeg；官方地址：https://www.gyan.dev/ffmpeg/builds/；放到：「init\models\runtime\ffmpeg.exe」；文件名/要求：「ffmpeg-release-essentials.zip」 里的 「bin\ffmpeg.exe」
	4. 组件：llama.cpp Vulkan；官方地址：https://github.com/ggml-org/llama.cpp/releases；放到：「init\models\runtime\llamacpp-vk\」；文件名/要求：整包解压：「llama-server.exe」 + 同目录 DLL（如 「llama-b12864-bin-win-vulkan-x64.zip」）

国内镜像：把 「huggingface.co」 换成 「hf-mirror.com」，或浏览器里手动下载。

【4.2 推荐/OCR 组件】

	1. Cohere 2.0、Whisper large-v3、GalTransl 7B、Hy-MT3 7B → MODELS.md 第 4 节，各自有目录与文件名。
	2. FlowOCR 屏幕字 OCR：
  1. 运行 「scripts\setup_flowocr.bat」 只装 「flowocr==1.2.0」 虚拟环境；
  2. 手动下载 PP-OCRv6 检测/识别各 「inference.onnx」 + 「inference.yml」，放到 「init\flowocr_runtime\models\PP-OCRv6_medium_det_onnx\」 与 「PP-OCRv6_medium_rec_onnx\」；
  3. 缺失时 「flow_ocr.py」/「galgame_combo.py」 会打印缺失文件和下载地址并退出，【不会自动联网下载】。

【4.3 检查是否齐全】

	env\Scripts\python.exe scripts\check_models.py
	env\Scripts\python.exe scripts\check_models.py --all

「check_models.py」 是只读检查，不会改文件、不会下载；缺少什么会打印期望路径和获取方法。

【4.4 配置：默认模型与模型路径双模式】

编辑根目录 「config.json」：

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

	1. 「paths.mode = "auto"」（默认）：自动使用项目内 「init\models\」 和 「init\flowocr_runtime\」；模型按 MODELS.md 的目录树放进项目即可。
	2. 「paths.mode = "manual"」：使用你已有的模型目录。「models_dir」 填 「init\models」 的完整路径（支持绝对路径；也支持相对项目根的路径），「flowocr_runtime」 填 「init\flowocr_runtime」 的完整路径，留空时自动尝试 「models_dir」 同级的 「flowocr_runtime」。Python 源码中不写死任何盘符，绝对路径只留在本机 「config.json」。
	3. 也可用环境变量临时覆盖：「KOESUB_PATHS_MODE」、「KOESUB_MODELS_DIR」、「KOESUB_FLOWOCR_RUNTIME」。
	4. 修改 「defaults.translate_model」 可切换默认翻译模型：「gal37vk」、「galvk」、「gal4vk」、「hymt7」、「hymt」 等（文件名对照见 MODELS.md 第 7 节）。
	5. 01–06、07、11、15、16、19–25 号 BAT 与右键菜单都走这个默认值（17 号有独立翻译菜单）；命令行显式 「--mt gal4vk」 优先于 「config.json」。
	6. 新增一个全新模型文件：先在 「init/sub.py」 的 「MT_MODELS」 字典添加“键 → (显示名, [相对路径])”，再在 「config.json」 填该键。
	7. 改完运行 「env\Scripts\python.exe scripts\check_models.py --all」，会打印当前模式、生效目录与每个组件是否就绪。

【5. 生成第一条字幕】

【5.1 最简单：拖拽到 BAT】

把 「E01.mp4」 拖到下面这个 BAT 上松开：

	启动器\16.正片-MOSS新引擎【日简双语】.bat

命令行等价：

	启动器\16.正片-MOSS新引擎【日简双语】.bat "videos\E01.mp4"

默认行为：

	1. 识别：MOSS-Transcribe-Diarize-0.9B
	2. 翻译：Sakura-Galtransl-7B-v3.7（Vulkan llama-server）
	3. 输出：日简双语 + 分类目录 + 视频旁 「<视频名>.ass」 副本

【5.2 选择其他语言】

	1. 语言编号：1；输出：简日双语
	2. 语言编号：2；输出：繁日双语
	3. 语言编号：3；输出：仅简体
	4. 语言编号：4；输出：仅繁体
	5. 语言编号：5；输出：仅日语
	6. 语言编号：6；输出：全部语言（简体 / 繁体 / 简日双语 / 繁日双语 / 日语，全部进分类目录）

单选（1–5）时，只在视频同目录生成同名文件：「E01.srt」 / 「E01.ass」。
选「全部语言」（6）时，按分类目录输出：

	KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]
	└─ 简体 / 繁体 / 简日双语 / 繁日双语 / 日语
	KoeSub AI翻译[...][ASS]
	└─ 简体 / 繁体 / 简日双语 / 繁日双语 / 日语
	E01.ass   ← 自动复制自 ASS\简体\E01.ass

【5.3 文件夹批量 + 右键】

1. 双击 「启动器\右键_选择模式.bat」（或运行 「scripts\install_right_click.ps1」 注册右键）。
2. 在任意文件夹空白处右键 → KoeSub 生成字幕 → 选识别引擎、语言、格式。
3. 程序会调用 「启动器\15.文件夹-右键批量【原目录+同名】.bat」 处理该文件夹下所有视频。

也可以直接拖动文件夹到 「启动器\15.文件夹-右键批量【原目录+同名】.bat」。

【6. 主要模式与 BAT 对照】

	1. 模式：正片默认；入口：「16」；识别：MOSS + 可选救援/共识；翻译：Sakura v3.7；适用：新番、剧场版
	2. 模式：正片快速；入口：「19」 / 「20」；识别：Cohere 2.0；翻译：Sakura v3.7；适用：日文发音清晰的表番
	3. 模式：MOSS 极速草稿；入口：「21」；识别：MOSS（跳过 BS/共识）；翻译：Sakura v3.7；适用：先看大意
	4. 模式：C2 极速草稿；入口：「20」；识别：Cohere 2.0（跳过 BS/共识）；翻译：Sakura v3.7；适用：快速预览
	5. 模式：屏幕字 OCR；入口：「17」；识别：FlowOCR PP-OCRv6；翻译：可选；适用：Galgame 纯文字画面
	6. 模式：OCR + MOSS 融合；入口：「22」；识别：OCR + MOSS 互补；翻译：Sakura v3.7；适用：Galgame 有文字 + 语音
	7. 模式：OCR + C2 融合；入口：「23」；识别：OCR + Cohere 2.0 互补；翻译：Sakura v3.7；适用：Galgame，C2 更快
	8. 模式：OCR + MOSS 双轨；入口：「24」；识别：OCR + MOSS 各保留；翻译：Sakura v3.7；适用：想人工比对两轨
	9. 模式：OCR + C2 双轨；入口：「25」；识别：OCR + Cohere 2.0 各保留；翻译：Sakura v3.7；适用：想人工比对两轨
	10. 模式：OP/ED 歌词；入口：「06」 / 「06B」；识别：滑窗/音乐识别；翻译：Sakura v3.7；适用：歌曲、PV
	11. 模式：歌词强制对齐；入口：「08」；识别：Qwen3-ForcedAligner；翻译：—；适用：已有日语歌词文本
	12. 模式：CPU 大模型翻译；入口：「10」；识别：—；翻译：Hy-MT3 30B；适用：没有独显或想试大模型

【6.1 OCR + ASR 融合（「22」 / 「23」）怎么选？】

	1. 画面文字和语音都有：以信息更全的一方为主；同一时间段 OCR 与语音都识别到内容时，去重合并，保留更完整的句子。
	2. 画面只有文字（Galgame 旁白/选项）：保留 OCR 文本。
	3. 画面没文字只有语音：保留 ASR 文本。
	4. 输出仍是一个 ASS/SRT（不是双轨）；「Default」 样式写最终文本。

【6.2 OCR + ASR 双轨（「24」 / 「25」 / GUI「Galgame：OCR + ASR 融合」→ 对比方式选「双轨对比」）怎么看？】

同一条时间轴同时写两条轨道，互不干扰；双轨对比不会互补择优：

	1. 顶部：ASR 语音识别（MOSS 或 C2），日文在上、中文在下；日文用原样式「DefaultTop」，中文用原样式「Default」+ 行内 \an8 顶部对齐。
	2. 底部：OCR 画面文字（FlowOCR），日文在上、中文在下；日文用原样式「Default2」，OCR 中文直接沿用原样式「Default1」（用户原有粉色/描边样式，不再自造 pink）。
	3. GUI「对比方式」直接五选一：「融合（二合一，单条字幕轨）」「中日双语-双轨对照」（最多 4 行：ASR 日/中 + OCR 日/中）、「单独日文对照」（2 行日文原文，不翻译）、「中文对照」（2 行中文：ASR 顶部、OCR 底部 Default1）、「中文对照（底部）」（2 行中文都在底部：OCR 用 Default1、ASR 用 Default；两轨时间重叠时 ASR 自动抬到 OCR 上方）。
	4. OCR 文本超过 30 字会自动按 「--linebreak 30」 换行；上方样式会按下方实际折行数自动抬高，避免长行重叠。
	5. 双轨输出分目录：双轨 ASS 简体/繁体进「[百度飞桨PP-OCRv6识别+ASR识别+翻译][ASS]」；纯语音 SRT 与简日/繁日双语 ASS 进「[ASR识别+翻译][SRT]」或「[ASS]」，不写 OCR。
	6. 视频旁同名「<视频名>.ass」是双轨简体 ASS 的副本；GUI 自动预览优先加载双轨 ASS，避免只显示 ASR-only 中文 SRT。

用播放器（PotPlayer / MPV）或 Aegisub 打开即可看到上下两组对比；样式全部沿用「init/ass_global_styles.txt」里用户原有的 Default / Default1 / Default2 / DefaultTop，不新增双轨专用样式。命令行新增「--dual-layout auto|bi|zh|zh_bottom|source」：auto/bi=最多四行，zh=中文对照两行（ASR 顶部），zh_bottom=中文对照两行都在底部（OCR Default1、ASR Default），source=原文两行。

【7. 常用命令行与参数】

	所有命令都在仓库根目录执行，使用 「env\Scripts\python.exe」。

【7.1 「init\full_moss.py」 — MOSS 主流水线】

	env\Scripts\python.exe init\full_moss.py "videos\E01.mp4" `
	  --mo 1 --fmt srt,ass --mt gal37vk --outdir "auto"

	1. 参数：「视频/音频」；说明：必填，支持 mp4/mkv/mov/avi/flac/wav 等；默认：—
	2. 参数：「--mo」；说明：语言：「1」 简日、「2」 繁日、「3」 仅简、「4」 仅繁、「5」 仅日、「6」 全部；也兼容 「sbi」/「all」 等写法；默认：「1」
	3. 参数：「--fmt」；说明：「srt」、「ass」、「lrc」、「srt,ass」；默认：「srt」
	4. 参数：「--mt」；说明：翻译模型键：「gal37vk」（Sakura v3.7 Vulkan）、「gal26」、「galvk」、「hymt7」、「hymt30」、「qwen3vl」 等，见 「sub.py」；默认：「gal37vk」
	5. 参数：「--preset」；说明：翻译质量档（「11」 默认）；默认：「11」
	6. 参数：「--batch」；说明：翻译批大小（显存小就调小）；默认：自动
	7. 参数：「--no-tr」；说明：只识别，不翻译；默认：关
	8. 参数：「--flat」；说明：强制同目录同名输出；默认：关
	9. 参数：「--outdir <目录>」；说明：覆盖输出目录（默认按分类规则）；默认：auto
	10. 参数：「--song」；说明：按歌曲/OP/ED 处理；默认：自动识别
	11. 参数：「--sep」 / 「--no-sep」；说明：强制/跳过人声分离；默认：自动
	12. 参数：「--fix "错=对;..."」；说明：临时识别纠错规则；默认：空
	13. 参数：「--vocals <wav>」；说明：复用已分离人声；默认：空
	14. 参数：「--fwguide <json>」；说明：复用 Whisper 分句导引；默认：空
	15. 参数：「--chunk <秒>」 / 「--maxlen <秒>」；说明：长片切块大小/单块上限；默认：自动

【7.2 「init\flow_ocr.py」 — 屏幕字 OCR】

【整片 OCR + 翻译（日语屏幕字）】

	env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --mt gal37vk --fmt ass

【只处理 90~150 秒，只要日文】

	env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --start 90 --end 150 --no-translate

【复用已有 OCR 结果，只重跑翻译】

	env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --reuse --mt all

【CPU 模式 + 快速精度】

	env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --device cpu --quality fast

	1. 参数：「video」；说明：视频或包含视频的文件夹；默认：必填
	2. 参数：「--start」 / 「--end」；说明：截取区间（秒，原片时间轴）；默认：「0」 / 起点+60
	3. 参数：「--duration」；说明：处理时长（优先于 「--end」）；默认：「0」
	4. 参数：「--outdir」；说明：工作目录；默认：视频同目录 「屏幕字\<片名>」
	5. 参数：「--quality」；说明：「high」 / 「default」 / 「fast」；默认：「default」
	6. 参数：「--fps」；说明：采样帧率；默认：由精度档决定
	7. 参数：「--device」；说明：「auto」 / 「gpu」 / 「cpu」；默认：「auto」
	8. 参数：「--lang」；说明：OCR 语言：「zh」 / 「ko」 / 「ru」 / 「th」 / 「auto」（默认 「zh」 对应日文主识别 + 中文注释）；默认：「zh」
	9. 参数：「--mt」；说明：翻译模型键/逗号列表/「all」；默认：「gal37vk」
	10. 参数：「--no-translate」；说明：只识别；默认：关
	11. 参数：「--reuse」；说明：复用 「_raw」 结果只翻译；默认：关
	12. 参数：「--mode」；说明：「track」（跟踪气泡/对话） / 「page」（整页）；默认：「track」
	13. 参数：「--small-text」；说明：「off」 / 「auto」 / 「on」；默认：「auto」
	14. 参数：「--rec-pad-x」；说明：识别框横向扩展（行高倍数）；默认：「0」
	15. 参数：「--no-recheck」；说明：关闭回读补字；默认：关
	16. 参数：「--extra」；说明：原样透传给 FlowOCR 的额外参数；默认：空

【7.3 「init\galgame_combo.py」 — OCR + ASR 融合/双轨】

【融合（默认）】

	env\Scripts\python.exe init\galgame_combo.py "videos\record.mp4" --backend moss
	env\Scripts\python.exe init\galgame_combo.py "videos\record.mp4" --backend cohere --no-translate

【双轨对比（Default=语音，Default1=OCR）】

	env\Scripts\python.exe init\galgame_combo.py "videos\record.mp4" --backend moss --mode dual

【复用已有 OCR / ASR 中间目录】

	env\Scripts\python.exe init\galgame_combo.py "videos\record.mp4" --backend cohere `
	  --ocr-dir "out\屏幕字\record" --asr-dir "out\asr_work"

	1. 参数：「video」；说明：视频文件；默认：必填
	2. 参数：「--backend」；说明：「moss」 / 「cohere」；默认：「moss」
	3. 参数：「--mode」；说明：「fuse」（融合） / 「dual」（双轨）；默认：「fuse」
	4. 参数：「--dual-track」；说明：等价 「--mode dual」；默认：关
	5. 参数：「--linebreak」；说明：OCR 单行最大字数，超过换行；默认：「30」
	6. 参数：「--outdir」；说明：工作缓存/审计目录；默认：视频同目录
	7. 参数：「--ocr-dir」 / 「--asr-dir」；说明：复用已有中间结果；默认：空
	8. 参数：「--mt」；说明：翻译模型；默认：「gal37vk」
	9. 参数：「--no-translate」；说明：只出日文双轨；默认：关
	10. 参数：「--fresh」；说明：强制重跑，不复用 「_work」；默认：关
	11. 参数：「--tag」；说明：输出文件名后缀；默认：「ocr_moss」 / 「ocr_c2」

【7.4 「init\full_cohere.py」 — Cohere 2.0 主流水线】

参数风格与 「full_moss.py」 基本一致，典型调用：

	env\Scripts\python.exe init\full_cohere.py "videos\E01.mp4" --mo 1 --fmt srt,ass --mt gal37vk

可通过 「--fast」 或 20 号 BAT 跳过 BS/共识。

【7.5 「init\batch_queue.py」 — 文件夹批量】

	env\Scripts\python.exe init\batch_queue.py "videos\合集" `
	  --engine moss --mo 6 --fmt srt,ass --same-dir --par 2 --rec

	1. 参数：「folder」；说明：待处理文件夹
	2. 参数：「--engine」；说明：「cohere」 / 「moss」 / 「tw」
	3. 参数：「--mo」；说明：语言：数字多选（「1」、「13」、「123」、「6」）或 「sbi」/「all」
	4. 参数：「--fmt」；说明：「srt」 / 「ass」 / 「srt,ass」 / 「lrc」 / 「all」
	5. 参数：「--mt」；说明：翻译模型
	6. 参数：「--same-dir」；说明：写到视频所在目录（此时全语言会按分类目录输出）
	7. 参数：「--flat」；说明：强制与视频同名
	8. 参数：「--par」；说明：并行分离进程数（16GB 内存建议 2）
	9. 参数：「--rec」；说明：递归子目录
	10. 参数：「--force」；说明：已完成也重跑
	11. 参数：「--no-sep」；说明：不做人声分离

【7.6 「init\lyrics_align.py」 — 歌词强制对齐】

	env\Scripts\python.exe init\lyrics_align.py "videos\OP.mp4" "videos\OP_lyrics.txt" --sep --outdir "out"

	1. 「--sep」：先用 BS-RoFormer 分离人声（歌曲建议开启）
	2. 「--outdir」：输出目录

【7.7 其他】

【重新翻译已有 ASS（只换翻译，不重跑识别）】

	env\Scripts\python.exe init\retranslate_ass.py "旧双语.ass" --out "新双语.ass" --mt gal37vk

【字幕 QA】

	env\Scripts\python.exe init\subtitle_qa.py "输出目录" --json

【翻译/识别模块单独运行】

	env_cohere\Scripts\python.exe init\cohere_asr.py --wav test.wav --out test.json --language ja

【8. 环境变量】

	1. 变量：「HF_ENDPOINT」；取值：「https://hf-mirror.com」；作用：Hugging Face 镜像
	2. 变量：「HF_TOKEN」；取值：「hf_xxx」；作用：下载需登录/同意协议的模型
	3. 变量：「SUBAUTO_MOSS_CONSENSUS」；取值：「hw」 / 「hwq」 / 空；作用：打开 MOSS 第二意见（Haas+Whisper / 再加 Qwen3）
	4. 变量：「SUBAUTO_FW_GUIDE_OFF」；取值：「1」；作用：关闭 Whisper 切句导引
	5. 变量：「SUBAUTO_FW_GUIDE_SHORT_SKIP」；取值：「0」；作用：对短 PV 也强制做切句导引
	6. 变量：「SUBAUTO_MOSS_ASR_FIX」；取值：「0」；作用：关闭本番 「asr_fix.tsv」 自动纠错
	7. 变量：「SUBAUTO_QWEN_PY」；取值：python.exe 路径；作用：指定 Qwen3 第二意见解释器
	8. 变量：「FLOWOCR_BIN」 / 「FLOWOCR_DATA_ROOT」；取值：路径；作用：使用外部 FlowOCR 可执行文件与模型目录
	9. 变量：「SUBAUTO_LEX_DIR」；取值：路径；作用：覆盖严格词库目录（默认 「init/vocab/lexicon」）
	10. 变量：「SUBAUTO_LEXICON_HINTS」；取值：「0」；作用：关闭词库提示注入
	11. 变量：「SUBAUTO_LYRIC_STYLE」；取值：「0」；作用：关闭歌词专用风格提示
	12. 变量：「SUBAUTO_ASR_DEBUG_JSON」；取值：路径；作用：导出识别中间 JSON，便于排查
	13. 变量：「LOCALSUB_DEBUG」（兼容名）；取值：「1」；作用：打开额外日志

【9. 字幕样式与自定义】

【9.1 全局 ASS 样式】

「init\ass_global_styles.txt」 定义 「Default」（语音）与 「Default1」（OCR）的字体、字号、颜色、描边。默认使用「方正准圆_GBK」；没有该字体的机器可改成「微软雅黑」或安装对应字体，否则播放器会回退字体。

常用字段：

	Style: Default,方正准圆_GBK,63,&HFFFFFF,&H000000,&H000000,&H000000,1,0,0,0,100,100,1,0,1,1,1,2,10,10,20,1
	Style: Default1,方正准圆_GBK,63,&H00FFFFFF,&H00FFFFFF,&H008E4EFE,&H00000000,0,0,0,0,100,100,2,0,1,3,0,2,15,15,30,1

【9.2 OCR 30 字自动换行】

「galgame_combo.py」 默认 「--linebreak 30」；也可在命令行改为其他值，例如 「--linebreak 24」。

【9.3 自定义术语与风格】

在 「init\vocab\series\<作品名>\」 下创建：

	1. 「terms.tsv」：「日文<TAB>中文<TAB>错误中文<TAB>类型<TAB>备注」
	2. 「asr_fix.tsv」：「错听<TAB>正解」
	3. 「style.md」：本作称谓、口吻、禁译项
	4. 「reference_pairs.tsv」：「日文<TAB>中文<TAB>备注」

格式示例见 「init\vocab\series\README.md」。不创建这些文件也能正常运行。

【10. 常见问题排查（FAQ）】

【Q1：BAT 一闪而过 / 提示找不到 Python】
在仓库根目录执行 「env\Scripts\python.exe --version」。没有 「env」 就先运行 「scripts\setup_env.bat」。BAT 假定虚拟环境在根目录 「env\」。

【Q2：「check_models.py」 报缺 ffmpeg / llama-server】
按 MODELS.md 下载并放到 「init\models\runtime\ffmpeg.exe」 与 「init\models\runtime\llamacpp-vk\llama-server.exe」。Vulkan 版需要同目录所有 DLL 一起放入。

【Q3：显存不足 / CUDA out of memory】
	1. 降低 「--batch」（例如 4 或 2）。
	2. 换更小的翻译模型（GalTransl 7B 而不是 30B）。
	3. 用 20/21 号极速草稿 BAT 跳过 BGM 分离与共识。
	4. 关闭其他占显存的程序；「llama_srv.py」 会在切换模型/退出时清理旧服务，如仍残留可在任务管理器结束 「llama-server.exe」。

【Q4：提示找不到 FlowOCR 运行时】
执行 「scripts\setup_flowocr.bat」，确认 「init\flowocr_runtime\venv\Scripts\python.exe」 存在。如果是外部安装，设置 「FLOWOCR_BIN」 和 「FLOWOCR_DATA_ROOT」。

【Q5：OCR 字体/风格和原文不一致】
OCR 只负责提取文字；样式由 「init\ass_global_styles.txt」 或 FlowOCR preset 决定。需要改字体改该文件即可。

【Q6：为什么单选语言没有分类目录？】
这是有意设计：单选（简日/繁日/简体/繁体/纯日文）时 flat 输出到视频同目录，避免一个视频旁出现很多文件夹；只有选「全部语言」（编号 6）才按 「语言/视频名.ext」 建分类目录并复制视频旁简体 ASS。

【Q7：右键菜单来自哪里？】
「启动器\右键_选择模式.bat」 是交互入口；也可用 「scripts\install_right_click.ps1」 注册资源管理器右键。卸载运行 「scripts\uninstall_right_click.ps1」。

【Q8：翻译模型能商用吗？】
不能。Sakura / GalTransl 系列是 CC BY-NC-SA 4.0；商业使用请换 Hy-MT3（Apache-2.0）并确认模型卡。

【Q9：输出字幕乱码？】
CSS/ASS/SRT 输出为 UTF-8；BAT 文件本身是 GBK + CRLF，这是为了 Windows 中文控制台兼容，不要用 UTF-8 编辑器强行转换 BAT。查看日志用 UTF-8。

【Q10：可以只用 OCR 不装 CUDA 吗？】
可以。FlowOCR 支持 CPU（「--device cpu」），翻译可用 CPU Hy-MT3；但速度慢很多。

【11. 卸载与清理】

	1. 删除 「env\」、「env_cohere\」、「init\flowocr_runtime\」 可回收 Python 环境空间。
	2. 删除模型文件可回收 30GB+；保留 「init\models\README.md」。
	3. 运行 「scripts\uninstall_right_click.ps1」 移除右键菜单。
	4. 运行记录在 「运行记录\」，可随时删除。

【12. 下一步】

	1. 想了解每个脚本怎么实现：看 ARCHITECTURE.md
	2. 想调用模块 API / 新增模型：看 DEVELOPMENT.md
	3. 想下载/放置全部模型：看 MODELS.md
	4. 想看实测数据与复现命令：看 TESTING.md
