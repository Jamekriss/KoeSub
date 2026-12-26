# KoeSub

【AI翻译 · 本地语音字幕 + 硬字幕 OCR 字幕工作室】

「MOSS / Cohere 语音识别」「PP-OCRv6 硬字幕与画面文字」「本地大模型日译中」「视频预览、波形时间轴、逐句校对导出」「全程离线、不上传视频」【Windows / macOS / Linux 图形界面 + 命令行】

项目地址：https://github.com/Jamekriss/KoeSub

最新版本：https://github.com/Jamekriss/KoeSub/releases/latest

## 界面截图

![生成字幕](docs/images/ui_generate.png)

![预览、时间轴与校对导出](docs/images/ui_preview.png)

![视频缩放与预览优先布局](docs/images/ui_preview_zoom.png)

![模型一键安装与三源测速](docs/images/ui_models_install.png)

![外观主题、字体、光标与布局](docs/images/ui_layout.png)

![关于与赞助](docs/images/ui_about.png)

## 核心功能

- 【一键字幕】语音识别 + 本地 AI 翻译，自动输出简体、繁体、简日双语、繁日双语、纯日语 SRT / ASS。
- 【硬字幕 OCR】识别画面底部、顶部、左右硬字幕与游戏屏幕字；自动按像素间隙补空格、统一「」并补齐漏引号、过滤场景 OSD 文字、超过 30 字自动换行；支持只识别不翻译，按需输出 ASS、SRT 或两者都要。
- 【视频预览与校对】界面内加载视频直接播放，带声音、静音、进度条、重播；鼠标滚轮围绕光标缩放，Ctrl + / - / 0 或工具栏按钮缩放与适应，放大后左键拖拽平移、双击复位；音频波形 + 字幕时间轴逐条显示；点击或拖动时间轴跳转定位；逐句修改时间与文本，增删字幕，手动导出 SRT / ASS，不覆盖原标题字幕。
- 【识别过程可视化】识别期间持续读取最新字幕结果与日志时间轴，字幕一条条加到时间轴，视频画面跟着当前字幕移动。
- 【多识别引擎】MOSS-Transcribe-Diarize（主力，省显存，免申请）、Cohere Transcribe 2.0（高速）、MOSS 快速精翻（跳过第二意见，保留精翻）、Whisper / Haas / Parakeet / Qwen3-ASR 可选对照。
- 【多翻译模型】Sakura-Galtransl-7B-v3.7 推荐，兼容 GalTransl、Hy-MT3、Qwen3-VL；llama.cpp 单实例管理，Vulkan / CPU 可用。
- 【歌曲处理】BGM 与人声分离、滑窗识别、歌词吸附、强制对齐、LRC / SRT / ASS 输出；是否按 OP / ED / 歌曲处理由用户勾选，默认否，不按文件名乱猜。
- 【术语与风格】内置动漫术语、角色索引、翻译记忆、歌词风格与 20 部表番系列词库；表番与成人向研究预设严格隔离。
- 【分类输出】输出目录包含识别模型、翻译模型与格式信息；单选语言直接生成视频旁同名文件；全部语言或 OCR 流程自动归档。
- 【模型管理】界面设置模型路径（默认自动跟随项目目录，复制整个文件夹到任意位置仍可用），检测 8 项模型状态，一键下载缺失模型与运行时。
- 【下载源可选与自动测速】支持魔搭 ModelScope、HF-Mirror、HuggingFace 官方；自动模式先测速选最快并支持失败回退，显示下载进度与速度，支持断点续传；Sakura 仅 HuggingFace 提供时自动提示并回退 HF-Mirror / 官方。
- 【外观与布局】7 套主题（专业深色 Studio、浅色蓝、深色夜、樱花粉、薄暮紫、森林绿、暖阳橙）、界面字体与字号可调、配置保存在 config.json 的 gui 段；金发金眼精灵看板娘头像与立绘、窗口内金色箭头光标，移出或关闭自动恢复系统光标。
- 【卡片式自定义工作区】石墨黑 + 暖金专业界面，原生菜单栏、工具栏与状态栏；三套布局预设（标准工作区 / 预览优先 / 校对优先），可隐藏侧栏与快捷键卡片，视频/校对分栏可拖拽并持久化；完整快捷键、右键菜单、撤销重做、未导出标记与搜索过滤。
- 【跨平台图形界面】Tkinter 编写，Windows 提供打包 KoeSub.exe；macOS / Linux 通过 启动器/启动图形界面.sh 或 Python 启动；命令行与 BAT 入口保留在「启动器」子文件夹，根目录 KoeSub.bat 一键打开界面。
- 【兼容与容错】路径全部相对脚本 / EXE 目录推导，不写死盘符；未找到 ffmpeg / OpenCV 时仍可时间轴校对与导出；字幕时间格式错误、文本为空、文件缺失均有明确提示；关闭窗口自动停止播放并释放音频与光标。

## 图形界面快速开始

1. 下载并解压最新版压缩包，双击根目录 KoeSub.exe 或 KoeSub.bat 打开图形界面。

2. 在「生成字幕」选择视频或文件夹，选择处理模式：

   - 正片语音识别 + 翻译
   - 硬字幕 OCR（可只识别不翻译，输出 ASS / SRT / 全部）
   - Galgame OCR + ASR 融合或双轨

3. 在「模型管理」设置模型目录。首次使用请点「一键安装模型与运行时」：

   - 必装：Sakura 翻译模型、ffmpeg、llama.cpp Vulkan
   - 语音二选一：已有 Cohere C2 可直接使用；没有则下载 MOSS 0.9B（免申请）
   - 硬字幕 OCR 按需：PP-OCRv6 检测与识别模型（需先有 FlowOCR 环境）
   - 可选不装：Whisper large-v3、GalTransl-v2.6、Hy-MT3、Haas、CrispASR 等仅实验对照

4. 点击「开始生成字幕」，任务输出、停止与进度都在界面内显示；完成后自动进入「预览 · 时间轴 · 校对导出」页。

5. 在预览页点播放可听声音看画面，按静音可只跑画面；滚轮或 Ctrl + / - 缩放画面，放大后拖拽平移，Ctrl + 0 或双击复位；点时间轴跳转；选中句子修改时间与文本后点「应用修改」，最后点「导出 SRT」或「导出 ASS」。

6. 需要细调参数时再使用「启动器」子文件夹内的 BAT；资源管理器右键菜单可在界面里一键安装。

## 模型与运行时说明

- 本项目不内置模型权重，但图形界面提供【用户点击触发】的一键下载，启动与命令行不会静默联网下载。
- 模型校验值、手动下载地址、各模型放置目录见 docs/MODELS.md。
- 推荐配置零冗余：Sakura + ffmpeg + llama.cpp 必装；语音识别在 C2 与 MOSS 中二选一；只做硬字幕 OCR 时才需要 PP-OCRv6 与 FlowOCR 环境。
- 下载源可在模型管理页选择：自动测速 / 魔搭 ModelScope / HF-Mirror / HuggingFace 官方；选择自动时会先测试小文件延迟并优先最快源，失败自动回退下一源。
- 配置文件为根目录 config.json；界面主题、字体、字号、看板娘、光标与下载源保存在 gui 段，手动路径保存在 paths 段，默认参数保存在 defaults 段。

## 命令行快速开始

要求：Windows 10 / 11 x64；推荐 8GB 以上显存、16GB 以上内存、32GB 虚拟内存；macOS / Linux 需自行安装 Python 3.11+、Tk、ffmpeg。

Windows 安装环境：

```
scripts\setup_env.bat
```

检查模型与环境（只读，不下载）：

```
env\Scripts\python.exe scripts\check_models.py --all
```

整片 MOSS 识别与翻译：

```
env\Scripts\python.exe init\full_moss.py "videos\E01.mp4" --mo 1 --fmt srt,ass --mt gal37vk --fix 1
```

OCR 只识别不翻译并同名输出 SRT 与 ASS：

```
env\Scripts\python.exe init\flow_ocr.py "videos\record.mp4" --no-translate --flat --fmt srt,ass --mode page
```

只识别不翻译输出纯日语：

```
env\Scripts\python.exe init\full_moss.py "videos\E01.mp4" --mo 5 --fmt srt --no-tr
```

启动图形界面（Python 源码方式）：

```
env\Scripts\python.exe 启动器\KoeSub_GUI.py
```

Linux / macOS：

```
bash 启动器/启动图形界面.sh
```

## 字幕输出规则

- 单选单个语言（简体、繁体、简日、繁日、纯日语）：在视频同目录生成同名 SRT 或 ASS，不建分类目录。
- 选中「全部语言」或 OCR 流程：生成按模型与语言分类的目录，例如「KoeSub AI翻译[MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\简体\1.srt」。
- 纯 ASR 目录标签只写识别模型与翻译模型，不带 OCR。
- OCR + ASR 融合与双轨按对应流程写入 OCR 标签；视频旁同名 ASS 复制自简体 ASS。
- 图形界面手动校对导出的文件默认使用「原字幕名_edited.srt / .ass」，不覆盖自动生成的原字幕。

## 实测数据

原生 ASR 对比，有日文参考，去标点空格后的 CER，越低越好：

- MOSS 裸识别：OP 21.4%，ED 2.8%，PV 13.7%，平均 12.6%
- Haas-ja-v1.0-f16 GGUF：OP 33.8%，ED 8.3%，PV 12.8%，平均 18.3%
- Parakeet ONNX INT8：OP 27.9%，ED 11.8%，PV 19.0%，平均 19.6%
- Qwen3-ASR-1.7B：OP 49.8%，ED 6.2%，PV 11.8%，平均 22.6%
- MOSS 正式流水线（带术语与后处理）：OP 17.4%，ED 0.0%，PV 1.9%，平均 6.4%

端到端速度，RTX 4060 8GB 笔记本，Windows 11：

- 24 分钟正片，MOSS 单遍识别 + 翻译：约 6.8 分钟，408 秒，280 句
- 24 分钟正片，完整生产模式：约 9.4 分钟，563 秒，278 句
- 3 分钟 Galgame 片段，OCR + C2 融合：约 37 秒（复用缓存翻译）
- 20 秒片段，MOSS 全语言分类输出：1 分钟内
- MOSS 快速精翻：跳过第二意见共识，保留精翻流水线，速度明显快于完整生产模式

翻译风格记忆效果，同一集 278 句对比人工参考字幕：

- 完全一致率：无记忆 4.9%，加载记忆 28.4%
- 近似 80 分以上比例：无记忆 14.1%，加载记忆 39.4%
- 平均字符相似度：无记忆 47.5，加载记忆 64.0

## 硬件建议

- 4GB 显存：翻译改用 gal4vk（约 3.3GB），识别用 MOSS 0.9B；不要同时 OCR 与 ASR；关闭浏览器与游戏。
- 6GB 显存：翻译用 gal4vk 或 hymt7；一次只跑一个任务；先用 10 秒到 5 分钟短片段试跑。
- 8GB 显存（3060 Ti / 3060 / 4060）+ 16GB 内存 + 32GB 虚拟内存：实测档位，24 分钟正片约 7 到 10 分钟；默认 gal37vk 可用。
- 12GB 以上显存 + 32GB 内存：可换更大翻译模型，批量并行更稳。
- 无独显纯 CPU：只推荐 Hy-MT3 30B CPU 翻译（很慢）或硬字幕 OCR；ASR 会很慢。

## 常用入口

- 根目录 KoeSub.exe / KoeSub.bat：打开图形界面（推荐）。
- 启动器\16.正片-MOSS新引擎【日简双语】.bat：MOSS 识别 + Sakura 翻译。
- 启动器\19.正片-Cohere2.0【高速识别+翻译】.bat：Cohere 2.0 识别 + 翻译。
- 启动器\17.屏幕字-galgame【OCR+翻译】.bat：屏幕字 OCR + 翻译。
- 启动器\15.文件夹-右键批量【原目录+同名】.bat：文件夹批量与右键菜单。
- 启动器\06.音乐-OPED【滑窗识别+歌词吸附】.bat：OP / ED 歌词。
- 启动器\08.歌词对齐【强制对齐+文本100%】.bat：强制对齐。
- 启动器\10.翻译-HyMT3【30B+纯CPU】.bat：无显卡可用的大模型翻译。
- 选项菜单输入 0 / 20 / 30 等可让后续选项全部走默认值 1；右键菜单可选择是否歌曲（默认否，选 2 才是歌曲）。完整 BAT 说明见 docs/FILE_MAP.md。

## 目录结构

- KoeSub.exe：Windows 图形界面打包程序（源码见 启动器\KoeSub_GUI.py）。
- KoeSub.bat：Windows 图形界面启动脚本，优先使用自带 env，其次 EXE，最后系统 Python。
- 启动器\：图形界面源码、兼容启动脚本、全部分项 BAT 与右键菜单脚本。
- init\：识别、OCR、翻译、字幕导出、词库与提示词。
- config.json：主配置，含 paths、defaults、gui 三段。
- docs\：使用说明、模型说明、架构、开发、测试、文件地图与界面截图。
- scripts\：安装、环境检查、右键注册、打包脚本。
- init\models\ 与 init\flowocr_runtime\：模型与 FlowOCR 环境目录，不随仓库分发。

逐文件说明见 docs/FILE_MAP.md。

## 环境变量

- HF_ENDPOINT：Hugging Face 镜像，例如 https://hf-mirror.com
- HF_TOKEN：仅个别受权限限制仓库需要；本项目的 C2、MOSS、PP-OCRv6 与 Sakura 均可在 GUI 内免登录直接下载
- LOCALSUB_DEBUG：设为 1 打印更多调试日志
- SUBAUTO_MOSS_CONSENSUS：第二意见，hw 为 Haas + Whisper，hwq 再加 Qwen3
- SUBAUTO_FW_GUIDE_OFF：设为 1 关闭 Whisper 切句导引
- SUBAUTO_QWEN_PY：指定 Qwen3 第二意见解释器
- FLOWOCR_BIN 与 FLOWOCR_DATA_ROOT：指定外部 FlowOCR 可执行文件与模型目录
- KOESUB_PATHS_MODE、KOESUB_MODELS_DIR、KOESUB_FLOWOCR_RUNTIME：覆盖 config.json 的路径设置

## 文档导航

- 使用说明：docs/USAGE.md
- 架构与实现：docs/ARCHITECTURE.md
- 开发与 API：docs/DEVELOPMENT.md
- 模型下载与目录：docs/MODELS.md
- 测试报告与 CER 数据：docs/TESTING.md
- 文件地图：docs/FILE_MAP.md
- 第三方许可与合规说明：NOTICE.md
- English：README.en.md、docs/USAGE.en.md、docs/ARCHITECTURE.en.md、docs/DEVELOPMENT.en.md、docs/MODELS.en.md、docs/TESTING.en.md、docs/FILE_MAP.en.md

## 搜索关键词

中文：AI翻译、AI翻译模型、AI本地翻译、AI本地翻译模型、本地AI翻译、离线翻译、AI字幕、AI字幕生成、日语字幕生成、动画字幕、动漫字幕、新番字幕、字幕组工具、Galgame字幕、屏幕字识别、OCR字幕、硬字幕提取、硬字幕OCR、日语语音识别、本地ASR、字幕翻译、日译中、字幕自动翻译、批量字幕、视频预览字幕校对、开源字幕工具、KoeSub。

English：AI translation, AI translation model, local AI translation, local AI translation model, offline translation, AI subtitle generator, anime subtitle generator, Japanese subtitle generator, Japanese ASR, speech recognition, OCR subtitle, hardcoded subtitle extraction, Galgame subtitle, local LLM translation, llama.cpp translation, SRT ASS generator, subtitle editor, fansub toolkit, batch subtitle translation, open-source subtitle tool, KoeSub.

## 第三方模型与许可

- 本项目代码采用 MIT License，见 LICENSE。
- 模型权重不随仓库分发，遵循各自原许可。
- FlowOCR：GPL-3.0-or-later，独立进程调用，详见 NOTICE.md。
- Sakura-Galtransl 与 GalTransl：CC BY-NC-SA 4.0，禁止商用。
- Hy-MT3：Apache-2.0；Cohere Transcribe 2.0：Apache-2.0。
- MOSS-Transcribe-Diarize：以模型卡为准。
- llama.cpp：MIT；FFmpeg：按构建版本许可。
- PaddleOCR PP-OCRv6 ONNX 与 PP-OCRv6 模型：遵循 PaddlePaddle 与模型原许可。
- 使用前请阅读 NOTICE.md 与各模型主页。

## 免责声明与使用条款

1. 本项目仅用于个人学习、技术研究、日语学习与字幕制作辅助，不提供影视资源、模型权重、破解能力或侵权内容。
2. 严禁将本项目用于商业盈利、付费服务、售卖、盗版传播、侵权转载、规避版权保护或任何违法违规用途。
3. 使用者必须自行确认对处理的视频、音频、字幕、图片及模型拥有合法权利；因使用或滥用本项目产生的版权、内容与法律责任由使用者自行承担。
4. 模型、动画与角色元数据、词典与参考语料等第三方资源归各自权利人所有；如权利人认为内容不当，请联系仓库维护者处理。
5. 成人向与特定分区研究预设独立存放，仅用于 ASR 噪声、口语与翻译鲁棒性研究，默认不加载，与表番词库严格隔离；禁止向未成年人传播或用于非法用途。
6. 本项目按「现状」提供，不保证识别与翻译结果完全正确，不构成任何专业建议。

## 参与贡献

1. 提 Issue 请附 Python 版本、GPU 型号、执行的 BAT 或命令、完整报错与界面截图。
2. 新模型适配参考 docs/DEVELOPMENT.md 的「新增识别引擎与翻译模型」。
3. 提交前运行：

```
env\Scripts\python.exe -m compileall init scripts
env\Scripts\python.exe scripts\check_models.py
```

## 致谢

感谢 OpenMOSS、Cohere Labs、SakuraLLM、腾讯混元、Qwen、PaddlePaddle、FlowOCR、llama.cpp、faster-whisper、FFmpeg、OpenCC、Aegisub 与所有字幕组和开源社区贡献者。

## 打赏支持

如果 KoeSub 帮到了您，欢迎扫码打赏支持作者持续维护；完全自愿，不影响任何功能。

![支付宝打赏](docs/images/donate_alipay_small.png)

作者：Jamekriss · 问题反馈：https://github.com/Jamekriss/KoeSub/issues