<div align="center">

# KoeSub

**本地最全能的语音字幕 + 硬字幕 OCR 一站式字幕工作室**

MOSS / Cohere 语音识别 · PP-OCRv6 硬字幕与画面文字 · 本地大模型日译中 · 一键导出 SRT / ASS · 全程离线

[![Release](https://img.shields.io/github/v/release/Jamekriss/KoeSub?style=flat-square&label=Release&color=2ea44f)](https://github.com/Jamekriss/KoeSub/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Jamekriss/KoeSub/total?style=flat-square&label=Downloads&color=2ea44f)](https://github.com/Jamekriss/KoeSub/releases)
[![Stars](https://img.shields.io/github/stars/Jamekriss/KoeSub?style=flat-square&label=Stars&color=ffb400)](https://github.com/Jamekriss/KoeSub/stargazers)
[![License](https://img.shields.io/github/license/Jamekriss/KoeSub?style=flat-square&label=License&color=2ea44f)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D4?style=flat-square&logo=windows&logoColor=white)](#下载地址)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](docs/USAGE.md)
![Offline](https://img.shields.io/badge/Offline-Local%20AI-6f42c1?style=flat-square)

[中文](README.md) | [English](README.en.md) · [图形界面快速开始](#图形界面快速开始) · [下载地址](#下载地址) · [GitHub 项目](https://github.com/Jamekriss/KoeSub)

</div>

## 图形界面快速开始

1. 下载并解压最新版 `KoeSub-v*.zip`，先按 `docs/USAGE.md` 放好模型（不内置模型，不会自动下载）。

2. 双击根目录 `KoeSub.bat` 打开图形界面：选择视频或文件夹 → 选择处理模式（正片语音识别 + 翻译 / 硬字幕 OCR 只识别 / Galgame OCR + ASR 融合）→ 选择引擎与输出格式 → 点击「开始生成字幕」。

3. 原来的 28 个独立 BAT 已统一收进 `启动器\` 子文件夹，需要细调参数时再进入使用；资源管理器右键菜单可在图形界面里一键安装，右键入口是 `启动器\右键_选择模式.bat`。

4. 图形界面支持实时日志、停止任务、打开输出目录；识别中途会自动给出进度，无需盯着命令行窗口。

## 下载地址

1. GitHub Releases（最新版）：https://github.com/Jamekriss/KoeSub/releases/latest

关键词：字幕生成、语音识别、语音转字幕、ASR、硬字幕提取、硬字幕 OCR、动画字幕、动漫字幕、日语翻译、本地离线翻译、Galgame OCR、视觉小说翻译、MOSS、Cohere、Whisper 替代、SRT、ASS、批量字幕、Windows 字幕工具。

【免责声明与使用条款】

1. 本项目仅用于个人学习、技术研究、日语学习与字幕制作辅助，不提供任何影视资源、模型权重、破解能力或侵权内容。

2. 严禁将本项目用于商业盈利、付费服务、售卖、盗版传播、侵权转载、规避版权保护或任何违法违规用途。

3. 使用者必须自行确认对处理的视频、音频、字幕、图片及模型拥有合法权利；因使用或滥用本项目产生的版权、内容与法律责任由使用者自行承担。

4. 模型、动画与角色元数据、词典与参考语料等第三方资源归各自权利人所有，本项目仅做本地索引与技术研究；如权利人认为内容不当，请联系仓库维护者处理。

5. 成人向与特定分区研究预设独立存放在隐藏目录，仅用于 ASR 噪声、口语与翻译鲁棒性研究，默认不加载，且与表番词库、风格和术语严格隔离；禁止向未成年人传播或用于非法用途。

6. 本项目按“现状”提供，不保证识别与翻译结果完全正确，不构成任何专业建议。

【文档导航】

1. 使用说明：docs/USAGE.md

2. 架构与实现：docs/ARCHITECTURE.md

3. 开发与 API：docs/DEVELOPMENT.md

4. 模型下载与目录：docs/MODELS.md

5. 测试报告与 CER 数据：docs/TESTING.md

6. 文件地图：docs/FILE_MAP.md

7. 第三方许可与合规说明：NOTICE.md

英文文档：docs/USAGE.en.md、docs/ARCHITECTURE.en.md、docs/DEVELOPMENT.en.md、docs/MODELS.en.md、docs/TESTING.en.md、docs/FILE_MAP.en.md。

【项目能做什么】

1. 听出日语：主力 MOSS-Transcribe-Diarize 0.9B；备选 Cohere Transcribe 2.0、TransWithAI、faster-whisper、Haas、Qwen3-ASR、Parakeet。

2. 看懂画面：FlowOCR + PP-OCRv6 识别硬字幕、游戏对话框与屏幕注释。

3. 翻成中文：llama.cpp 运行本地 GGUF 模型（Sakura-Galtransl、GalTransl、Hy-MT3、Qwen3-VL），带上下文、术语表、风格记忆与翻译记忆。

4. 输出字幕：简体、繁体、简日双语、繁日双语、纯日语；支持 SRT、ASS、LRC；简体 ASS 自动复制到视频旁，播放器可直接挂载。

5. 处理歌曲：BGM 与人声分离、滑窗识别、歌词分层样式、强制对齐、LRC 与 SRT、ASS 导出。

6. 量化质量：CER 评测、多模型一致性检查、字幕 QA、对比预览视频。

【核心亮点】

1. MOSS 主力识别：日语断句自然、时间轴准确；3 段混合片段平均 CER 12.6%，优于 Haas 18.3%、Parakeet 19.6%、Qwen3-ASR 22.6%。

2. 多引擎交叉验证：可选 Haas、Whisper、Qwen3 第二意见；只有多模型共识且通过近音、长度、术语保护时才改字，避免越改越错。

3. 屏幕字 OCR：FlowOCR 调用 PaddleOCR PP-OCRv6 ONNX 识别画面底部、顶部或左右硬字幕与游戏画面文字；按画面像素间隙自动补空格，统一「」引号并补齐漏掉的引号，过滤场景/器材 OSD 文字；超过 30 字自动换行；支持只识别不翻译，同名输出 ASS、SRT 或两者都要。

4. OCR 与 ASR 双轨：同一份 ASS 里 Default 样式是语音识别，Default1 样式是 OCR；可融合去重，也可双轨对照不互补。

5. 本地大模型翻译：单实例 llama-server 管理，支持 Vulkan 与 CPU；切换模型自动清理显存。

6. 术语与风格记忆：内置动漫术语、角色索引、严格词库、翻译记忆、歌词风格与参考句对、20 部公开表番系列词库；成人向研究预设隔离在隐藏目录，表番与成人域不混用。

7. 分类归档：目录名包含项目名、识别模型、翻译模型与格式，例如「KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]」。

8. Windows 友好：根目录 `KoeSub.bat` 一键打开图形界面，28 个细分配置 BAT 收在 `启动器\` 子文件夹；图形界面与右键菜单可选引擎（含 MOSS 快速精翻与 OCR 只识别）、是否按歌曲处理（默认否）、语言、格式、强制重跑与对比预览；选项后加 0 可让后续选项全部走默认值 1。

9. 可复现评测：自带 CER 计算、冲突检查、QA 报告与预览视频生成脚本。

【实测数据】

1. 原生 ASR 对比，有日文参考，去标点空格后的 CER，越低越好。

① MOSS 裸识别：OP 21.4%，ED 2.8%，PV 13.7%，平均 12.6%。

② Haas-ja-v1.0-f16 GGUF：OP 33.8%，ED 8.3%，PV 12.8%，平均 18.3%。

③ Parakeet ONNX INT8：OP 27.9%，ED 11.8%，PV 19.0%，平均 19.6%。

④ Qwen3-ASR-1.7B：OP 49.8%，ED 6.2%，PV 11.8%，平均 22.6%。

⑤ MOSS 正式流水线，带术语与后处理：OP 17.4%，ED 0.0%，PV 1.9%，平均 6.4%。

2. 端到端速度，RTX 4060 8GB 笔记本，Windows 11。

① 24 分钟正片，MOSS 单遍识别加翻译：约 6.8 分钟，408 秒，280 句。

② 24 分钟正片，完整生产模式：约 9.4 分钟，563 秒，278 句。

③ 3 分钟 Galgame 片段，OCR + C2 融合：约 37 秒，复用缓存翻译。

④ 20 秒片段，MOSS 全语言分类输出：1 分钟内。

3. 翻译风格记忆效果，同一集 278 句，对比人工参考字幕。

① 完全一致率：无记忆 4.9%，加载记忆 28.4%。

② 近似 80 分以上比例：无记忆 14.1%，加载记忆 39.4%。

③ 平均字符相似度：无记忆 47.5，加载记忆 64.0。

4. 实测通过机器：NVIDIA RTX 3060 Ti 8GB 显存 + 16GB 内存 + 32GB 虚拟内存，Windows 11 x64；全部 BAT 与右键菜单已逐项跑通。

【字幕输出目录结构】

假设视频为 1.mp4，选择「全部语言」且纯 ASR 时，目录使用 ASR 模型与翻译模型命名，不带 OCR。

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\简体\1.srt

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\繁体\1.srt

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\简日双语\1.srt

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\繁日双语\1.srt

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][ASS]\简体\1.ass

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][ASS]\繁体\1.ass

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][ASS]\简日双语\1.ass

KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][ASS]\繁日双语\1.ass

1.ass 自动复制自 ASS 简体，放在 1.mp4 同目录，方便直接观看。

【输出规则】

1. 单选单个语言，例如简体、繁体、简日、繁日、纯日语时：只在视频同目录生成同名 SRT 或 ASS，不建分类目录。

2. 只有选中「全部语言」或 OCR 流程时，才生成按模型与语言分类的目录。

3. 纯 ASR 目录只写 ASR 模型与翻译模型，不带 OCR 字样。

4. OCR + ASR 融合，对应 22、23 号 BAT：字幕同时使用 OCR 与 ASR，目录写成「KoeSub AI翻译[百度飞桨PP-OCRv6识别+MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][ASS]」。

5. OCR + ASR 双轨，对应 24、25 号 BAT：双轨 ASS 的简体与繁体使用「OCR + ASR + 翻译」完整标签；纯语音 SRT 四类与简日、繁日双语 ASS 使用「ASR + 翻译」标签，不带 OCR。

6. 视频旁的 1.ass 在双轨模式下复制自双轨简体 ASS。

【快速开始】

1. 系统要求：Windows 10 或 Windows 11 x64。

2. 实测环境：RTX 3060 Ti 8GB 显存 + 16GB 内存 + 32GB 虚拟内存；推荐 8GB 显存以上、16GB 内存以上。

3. 安装 Python 3.11，使用 python.org 官方安装包，勾选 Add python.exe to PATH。

4. 安装显卡驱动；CUDA 版 faster-whisper 需要支持 CUDA 12.1 的驱动。

5. 安装 Git，可选，用于克隆仓库。

【第二步：获取项目】

git clone https://github.com/Jamekriss/KoeSub.git

cd KoeSub

【第三步：安装环境】

scripts\setup_env.bat

脚本会创建以下目录。

① env：主环境，Python 3.11 + PyTorch CUDA 12.1 + 运行依赖。

② env_cohere：Cohere Transcribe 2.0 隔离环境，可选。

③ init\flowocr_runtime\venv：FlowOCR 屏幕字环境，可选，需要 Python 3.12 或 3.13。

【第四步：手动下载模型】

1. 本项目不内置模型，也不会自动下载模型或 OCR 大文件。

2. 打开 docs/MODELS.md，按表格里的官方 Hugging Face 或 GitHub 地址手动下载。

3. 下载后放到指定目录，并按文档改名。

4. 最小可用集合，16 号 BAT 即可跑。

① MOSS-Transcribe-Diarize 0.9B：放到 init\models\asr\01_MOSS\MOSS-Transcribe-Diarize-0.9B\，保留整仓库文件。

② Sakura-Galtransl-7B-v3.7：放到 init\models\mt\，重命名为「Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf」。

③ FFmpeg：放到 init\models\runtime\ffmpeg.exe。

④ llama.cpp Vulkan：解压整个包到 init\models\runtime\llamacpp-vk\，包含 llama-server.exe 与全部 DLL。

5. OCR 屏幕字，对应 17 号与 22 至 25 号 BAT，需要额外下载 PP-OCRv6 四个文件。

① init\flowocr_runtime\models\PP-OCRv6_medium_det_onnx\：inference.onnx 与 inference.yml。

② init\flowocr_runtime\models\PP-OCRv6_medium_rec_onnx\：inference.onnx 与 inference.yml。

6. 文件缺失时程序会提示下载地址并退出，不会联网自动拉取。

【第五步：检查环境】

env\Scripts\python.exe scripts\check_models.py --all

只检查、不下载；看到「环境检查通过」即可开始。

【第六步：配置模型路径】

编辑根目录 config.json。

{
	"paths": {
		"mode": "auto",
		"models_dir": "",
		"flowocr_runtime": ""
	},
	"defaults": {
		"translate_model": "gal37vk",
		"translate_preset": "11",
		"formats": "srt,ass",
		"output_dir": "字幕输出"
	}
}

路径模式说明。

① auto，默认，推荐：自动使用项目内 init\models\ 与 init\flowocr_runtime\，模型放进项目即可。

② manual，已有模型目录时使用：models_dir 填现有 init\models 的绝对路径，也支持相对项目根路径；flowocr_runtime 填现有 init\flowocr_runtime 路径，留空时尝试 models_dir 同级的 flowocr_runtime。

③ 所有 Python 源码不写死盘符；绝对路径只存在于你本机 config.json；分享或提交项目时保持 auto。

④ 临时覆盖环境变量：KOESUB_PATHS_MODE、KOESUB_MODELS_DIR、KOESUB_FLOWOCR_RUNTIME。

⑤ 修改后运行 env\Scripts\python.exe scripts\check_models.py --all 查看当前生效模式与每个组件路径。

【第七步：生成第一条字幕】

1. 最简单：把视频拖到「启动器\16.正片-MOSS新引擎【日简双语】.bat」上。

2. 命令行：

启动器\16.正片-MOSS新引擎【日简双语】.bat "videos\E01.mp4"

3. 批量处理文件夹：把文件夹拖到「启动器\15.文件夹-右键批量【原目录+同名】.bat」，或在文件夹空白处右键选择「KoeSub 生成字幕」。

【常用 BAT】

1. 启动器\16.正片-MOSS新引擎【日简双语】.bat：MOSS 识别 + Sakura 翻译，正片默认推荐。

2. 启动器\19.正片-Cohere2.0【高速识别+翻译】.bat：Cohere 2.0 + 可选第二意见，速度较快。

3. 20 与 21：极速草稿，跳过 BGM 分离与共识。

4. 启动器\17.屏幕字-galgame【OCR+翻译】.bat：仅屏幕字 OCR + 翻译。

5. 22 与 23：OCR + MOSS 或 C2 融合，自动取更全文本。

6. 24 与 25：OCR + MOSS 或 C2 双轨，不互补，分轨对照。

7. 启动器\15.文件夹-右键批量【原目录+同名】.bat：文件夹批量与右键菜单。

8. 启动器\06.音乐-OPED【滑窗识别+歌词吸附】.bat：OP/ED 歌词。

9. 启动器\08.歌词对齐【强制对齐+文本100%】.bat：Qwen3-ForcedAligner 强制对齐。

10. 启动器\10.翻译-HyMT3【30B+纯CPU】.bat：无显卡可用的大模型翻译。

11. 完整 28 个 BAT 说明：docs/FILE_MAP.md。

【常用命令行】

1. 整片 MOSS 识别与翻译，等价 16 号 BAT：

env\Scripts\python.exe init\full_moss.py "videos\E01.mp4" --mo 1 --fmt srt,ass --mt gal37vk --fix 1

2. OCR 屏幕字与翻译：

env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --mo 1 --fmt ass --mt gal37vk

3. OCR + C2 双轨对比：

env\Scripts\python.exe init\galgame_combo.py --ocr-c2-play "videos\record.mp4"

4. 只识别不翻译，输出日语：

env\Scripts\python.exe init\full_moss.py "videos\E01.mp4" --mo 5 --fmt srt --no-tr

5. 检查运行环境，只读，不下载：

env\Scripts\python.exe scripts\check_models.py --all

参数完整说明见 docs/USAGE.md 的「命令行参数」；API 调用见 docs/DEVELOPMENT.md。

【硬件与小显存建议】

1. 实测通过环境：NVIDIA RTX 3060 Ti 8GB 显存 + 16GB 内存 + 32GB 虚拟内存，Windows 11 x64；全部 BAT 与右键菜单逐项跑通。

2. 4GB 显存 + 16GB 内存 + 32GB 虚拟内存：翻译改用 gal4vk，4B，约 3.3GB；识别用 MOSS 0.9B 或轻量 ASR；不要同时开 OCR 与语音识别；关闭浏览器和游戏。

3. 6GB 显存 + 16GB 内存 + 32GB 虚拟内存：翻译用 gal4vk 或 hymt7，7B Q4，约 5.1GB；一次只跑一个任务；先用 10 秒到 5 分钟短片段试跑。

4. 8GB 显存，例如 3060 Ti、3060、4060，加 16GB 内存与 32GB 虚拟内存：实测档位；24 分钟正片约 7 到 10 分钟；默认 gal37vk 可用；OCR 与 ASR 融合时关闭其他占显存程序。

5. 12GB 以上显存加 32GB 内存：可用更大翻译模型，批量并行更稳，适合 30B 级量化模型。

6. 无独显纯 CPU：只推荐 Hy-MT3 30B CPU 翻译，10 号 BAT，很慢，或 OCR；ASR 会很慢。

【小显存换小模型】

1. 换翻译模型最有效：config.json 的 translate_model 从 gal37vk 改为 gal4vk，约 3.3GB；下载与命名见 docs/MODELS.md 第 4.5 节。

2. 换识别模型：默认 cohere 较吃显存；低显存改为 moss，约 1.9GB，或在 BAT 菜单选 MOSS、Haas、Parakeet。

3. 关闭第二意见与融合：不要同时启 Haas + Whisper 共识或 OCR + ASR 同时推理。

4. 增大虚拟内存：16GB 内存建议 Windows 页面文件设为 32GB。

5. 先短片段试跑：用 10 秒到 3 分钟片段确认显存峰值，再处理整集。

【项目结构】

1. README.md 与 README.en.md：中文，默认，与英文说明。

2. LICENSE：MIT，本项目代码。

3. NOTICE.md：第三方模型、组件许可与合规提示。

4. requirements 开头的依赖清单文件：依赖列表。

5. 根目录全部 BAT 文件：28 个一键入口，GBK 编码，Windows 双击。

6. config.json：主配置，模型路径模式、默认翻译模型、输出语言、输出目录。

7. docs\：使用、架构、开发、模型、测试、文件地图。

8. scripts\：安装、环境检查、右键注册。

9. init\full_moss.py：MOSS 主流水线。

10. init\full_cohere.py：Cohere 2.0 主流水线。

11. init\flow_ocr.py：屏幕字 OCR 流水线。

12. init\galgame_combo.py：OCR + ASR 融合与双轨。

13. init\batch_queue.py：文件夹批量与右键菜单。

14. init\sub.py：翻译、模型注册表、字幕生成工具库。

15. init\llama_srv.py：llama-server 单实例管理。

16. init\paths.py：统一运行记录与临时文件路径。

17. init\subtitle_export.py：分类字幕输出与模型标签。

18. init\vocab\：动漫术语、角色、系列词库、歌词风格与翻译记忆。

19. init\prompts\：翻译与校对提示词。

20. init\settings.py：读取根目录 config.json 与双模式路径解析。

21. init\config.ini 与 profiles.ini：旧版兼容配置与硬件预设。

22. init\models\：模型目录，不随仓库分发，见 docs/MODELS.md。

23. init\flowocr_runtime\：FlowOCR 隔离环境，不随仓库分发。

逐文件说明见 docs/FILE_MAP.md。

【环境变量】

1. HF_ENDPOINT：Hugging Face 镜像，例如 https://hf-mirror.com。

2. HF_TOKEN：下载需要登录或同意协议的模型。

3. LOCALSUB_DEBUG：设为 1 打印更多调试日志。

4. SUBAUTO_MOSS_CONSENSUS：第二意见，hw 为 Haas + Whisper，hwq 再加 Qwen3。

5. SUBAUTO_FW_GUIDE_OFF：设为 1 关闭 Whisper 切句导引。

6. SUBAUTO_QWEN_PY：指定 Qwen3 第二意见解释器。

7. FLOWOCR_BIN 与 FLOWOCR_DATA_ROOT：指定外部 FlowOCR 可执行文件与模型目录。

8. KOESUB_PATHS_MODE、KOESUB_MODELS_DIR、KOESUB_FLOWOCR_RUNTIME：覆盖 config.json 的路径设置。

完整列表见 docs/USAGE.md 与 docs/DEVELOPMENT.md。

【第三方模型与许可】

1. 本项目代码采用 MIT License，见 LICENSE。

2. 模型权重不随仓库分发，各自遵循原许可。

① FlowOCR：GPL-3.0-or-later，独立进程调用，详见 NOTICE.md。

② Sakura-Galtransl 与 GalTransl：CC BY-NC-SA 4.0，禁止商用。

③ Hy-MT3：Apache-2.0。

④ Cohere Transcribe 2.0：Apache-2.0。

⑤ MOSS-Transcribe-Diarize：以模型卡为准。

⑥ llama.cpp：MIT；FFmpeg：按构建版本许可。

3. 使用前阅读 NOTICE.md 与各模型主页。

【参与贡献】

1. 提 Issue 请附 Python 版本、GPU 型号、执行的 BAT 或命令、完整报错。

2. 新模型适配参考 docs/DEVELOPMENT.md 的「新增识别引擎与翻译模型」。

3. 提交前运行检查：

env\Scripts\python.exe -m compileall init scripts

env\Scripts\python.exe scripts\check_models.py

【搜索关键词】

中文：AI翻译、AI翻译模型、AI本地翻译、AI本地翻译模型、本地AI翻译、离线翻译、AI字幕、AI字幕生成、日语字幕生成、动画字幕、动漫字幕、新番字幕、字幕组工具、Galgame字幕、屏幕字识别、OCR字幕、日语语音识别、本地ASR、字幕翻译、日译中、字幕自动翻译、批量字幕、开源字幕工具、KoeSub。

English: AI translation, AI translation model, local AI translation, local AI translation model, offline translation, AI subtitle generator, anime subtitle generator, Japanese subtitle generator, Japanese ASR, speech recognition, OCR subtitle, Galgame subtitle, local LLM translation, llama.cpp translation, SRT ASS generator, fansub toolkit, batch subtitle translation, open-source subtitle tool, KoeSub.

【Star 与分享】

如果 KoeSub 帮你省下翻译时间，欢迎点 Star、分享给做字幕和补番的朋友，也欢迎提交模型对比数据与适配 PR。

GitHub 项目地址：https://github.com/Jamekriss/KoeSub

【致谢】

感谢 OpenMOSS、Cohere Labs、SakuraLLM、腾讯混元、Qwen、PaddlePaddle、FlowOCR、llama.cpp、faster-whisper、FFmpeg、OpenCC 以及所有字幕组和开源社区贡献者。
