# KoeSub

【AI翻译 · 本地语音字幕 + 硬字幕 OCR 字幕工作室】

「MOSS / Cohere 语音识别」「PP-OCRv6 硬字幕与画面文字」「本地大模型日译中」「视频预览、波形时间轴、逐句校对导出」「全程离线、不上传视频」【Windows / macOS / Linux 图形界面 + 命令行】

项目地址：https://github.com/Jamekriss/KoeSub

最新版本：https://github.com/Jamekriss/KoeSub/releases/latest

## 下载版本选择（v0.7.3）

从 v0.7.3 起提供两个**完整项目压缩包**（含源码、启动脚本、依赖环境、默认配置；不再只发 exe）。两个包均为 7-Zip 分卷（单卷约 1.9 GB），请把同一版本的**全部分卷下载到同一个文件夹**，然后用 7-Zip 打开 `.001` 解压（或右键 `.001` → 7-Zip → 提取到当前文件夹）：

- **`KoeSub-v0.7.3-Integration-Pack-With-Models.7z.001` ~ `.012`（整合版 / 带模型）**：解压即用，内含全部已下载模型：MOSS、Whisper large-v3-turbo、Cohere Transcribe 2.0（C2）、Sakura-Galtransl-7B-v3.7、llama.cpp Vulkan 运行时、PP-OCRv6 det/rec 与 FlowOCR 运行环境，以及全部番名/人物/术语词库。适合不想自己下载模型、直接使用全部功能（含韩语转中文）的用户。
- **`KoeSub-v0.7.3-No-Models.7z.001` ~ `.004`（无模型版）**：完整项目与依赖环境，但不含 `init/models` 和 `init/flowocr_runtime` 大模型（体积小很多）；解压后打开 GUI 的「模型管理」按需下载缺失模型即可。适合只需要程序、自己管理模型的用户。

> 分卷必须全部下载齐全，缺一卷无法解压。解压后的目录名可自行修改；不要覆盖旧目录里的个人 `config.json`。压缩包不包含旧版 `KoeSub.old*.exe`、日志、运行记录、字幕输出和测试素材。

## 界面截图

![生成字幕](docs/images/ui_generate.png)

![预览、时间轴与校对导出](docs/images/ui_preview.png)

![视频缩放与预览优先布局](docs/images/ui_preview_zoom.png)

![模型一键安装：复选框与下载源](docs/images/ui_models_install.png)

![桌面萌宠：Q 版透明底动态素材](docs/images/pet_anim_preview.gif)

![外观主题、字体、光标与布局](docs/images/ui_layout.png)

![关于与赞助](docs/images/ui_about.png)

## 核心功能

- 【一键字幕】语音识别 + 本地 AI 翻译，自动输出简体、繁体、简日双语、繁日双语、纯日语 SRT / ASS。
- 【硬字幕 OCR】识别画面底部、顶部、左右硬字幕与游戏屏幕字；自动按像素间隙补空格、统一「」并补齐漏引号、过滤场景 OSD 文字、超过 30 字自动换行；支持只识别不翻译，按需输出 ASS、SRT 或两者都要。
- 【视频预览与校对】界面内加载视频直接播放，带声音、静音、进度条、重播；视频、音轨与字幕共用同一条时间轴，播放时同步推进并高亮当前句；鼠标滚轮围绕光标缩放，Ctrl + / - / 0 或工具栏按钮缩放与适应，放大后左键拖拽平移、双击复位；时间轴带刻度、音频波形与字幕轨道；点击或拖动跳转定位；逐句修改时间与文本，增删字幕，手动导出 SRT / ASS；导出内容可选双语 / 简体 / 繁体 / 仅日语 / 都要，勾选「自动保存到视频目录」直接写入视频旁（不覆盖已有文件，重名自动编号），取消勾选则弹出保存对话框。
- 【Aegisub 式校对布局（v0.6.4）】上方为视频 + 音频频谱时间轴 + 手动校对，下方为全宽字幕表（# / 开始 / 结束 / 字每秒 / 样式 / 文本，中日双语分轨着色）；频谱支持 Ctrl+滚轮缩放、双击或「适应」复位；样式编辑器可分别设置 JA / 默认轨的字体、字号、粗体 / 斜体 / 下划线 / 删除线、主色 / 次色 / 边框色 / 阴影色、边框与阴影宽度、缩放、旋转、字间距、3×3 对齐、边距、不透明度与编码，实时预览并完整写入 ASS 样式表；字幕工具支持设开始 / 设结束（Ctrl+[ / Ctrl+]）、光标处拆分（Ctrl+K）、合并下一句（Ctrl+J）、上移 / 下移（Alt+↑/↓）、按开始时间排序、整体平移时间、查找替换（Ctrl+H）；按住 Ctrl 在哪个区域滚动滚轮（视频 / 字幕表 / 手动校对），就把该区域放大、另两区自动缩小（0.8×–1.8× 可反复加码）；悬停不会自动改变布局。
- 【预览流畅度（v0.6.5）】频谱 / 波形 / 字幕轨道改为位图渲染（时间轴从 3000+ 个 canvas item 降到 12 个），缩放、平移、拖动分隔条、Ctrl+滚轮放大区域不再卡顿；时间轴重绘约 2ms（原 80~120ms）；字幕时间解析缓存，播放头只在高亮句变化时更新；播放改为顺序解码，仅严重漂移才 seek；拖动时间轴时画面解码按 70ms 节流、缩放画面复用上一帧不重新解码。
- 【预览校对增强（v0.6.6）】视频区播放控制条与进度条移到视频下方（Aegisub 式：上视频、下进度条 + 控制条）；进度条支持点击 / 拖动直接跳转（拖动 60ms 节流，播放中跳转后自动续播）；视频按「铺满窗口」等比裁切显示（不留黑边，区域放大 / 窗口变化后自动重新铺满，超出部分可按住拖动平移、双击复位）；「放大视频」与 Ctrl+滚轮放大视频区现在宽高同时增大（右侧校对列收窄、下方字幕表压低，强度 0.8×–1.8×，最大接近铺满整页）；样式编辑器 3×3 对齐（小键盘 1~9）真正生效——预览图与视频画面里中日两轨各自按自己的对齐方式与边距独立定位（日文默认 8 顶部居中、中文默认 2 底部居中，拖动过 \pos 的句子仍整块跟随）；日文轨默认改用日语字体（Yu Gothic / Meiryo / MS Gothic 自动选择）、字号 42、加粗、描边 3.5、阴影 1.5、暖黄色 #FFE9A8，旧配置自动迁移（韩文字体 Malgun Gothic 与过细描边自动修正）；铺满裁切时字幕贴可见区域边缘不再被裁掉。
- 【视频缩放与校对增强（v0.6.7）】视频画面默认 100% = 完整显示整帧并等比适配视频区（contain，不裁切、不留多余黑边），视频区高度随 Ctrl+滚轮 /「放大视频」宽高同时放大（同步放开右栏与字幕表最小尺寸，最大接近整页）；Ctrl+滚轮或按钮按 12.5% 档位（100% / 112.5% / 125% / 150% / 200% / 400% 等）调整画面缩放，超过 100% 时放大画面可按住拖动平移，点击百分比标签一键回到 100%；Ctrl+回车（仿 PotPlayer 全屏）铺满 / 还原视频页；进度条紧贴视频正下方（自绘亮橙粗条 + 白点，点击 / 拖动直接跳转）；快捷键一览收进右上角「快捷键」按钮弹出的独立浮窗（不再占视频空间）。字幕表配色跟随主题：暗色主题为中性黑底白字（#333 底、#666 选中），白色主题为白底黑字 + 浅绿选中，8 套主题均逐一核对对比度；新增 Aegisub 式「平移时间（调轴）」对话框（Ctrl+I，支持 Ctrl / Shift 多选行、时间 / 帧数、延后 / 提前、应用于所有 / 所选 / 所选及后续、仅开始 / 仅结束、历史记录）；Ctrl+Z / Ctrl+Y 在编辑框内也可撤销重做；Ctrl+S 在「自动保存到视频目录」开启时直接覆盖原字幕文件（SRT / ASS 保留原样式）。
- 【v0.6.8】预览页默认布局改为按比例的三区同屏（左视频 45% 宽、右「音频频谱 + 手动校对」55%、上方 62% 高 / 下方字幕表 38%），窗口缩放 / 最大化时自动保持比例，最小窗口下按钮也不被裁切；恢复普通滚轮缩放视频画面（以鼠标为锚点，100% = 完整显示整帧），Ctrl+滚轮仍为放大视频区；修复快速连点 / 双击音频时间轴时视频不跳转的问题（双击 = 跳转 + 复位时间轴缩放）；音频时间轴点击会取消尚未执行的拖动 seek，避免旧目标覆盖新跳转；左右 / 上下分隔条手动拖动后的位置也会按比例记住；外观页「预览区分栏」改为按百分比选择（35%~60%）；OCR 像素级空格判定重写（整行汉字 + 等宽校验，不再给正常中文句乱加空格；OCR 字幕「希望我的思念 不论在什么季节」等真实空格保留）。
- 【v0.6.9】新增「术语库管理」页（侧栏 · 资源）：左侧词表导航分组列出全部术语库（表番术语、精选常量、各番固定译名、按番角色术语、翻译记忆等）、日语纠错库（全局识别纠错、ASR 带作用域纠错、OCR 全局形近字纠错）、NSFW 里番词库、翻译风格与语料、番剧 / Bangumi 数据库（标题库、补充标题对、数据源脚本）与自定义词表；默认自动加载第一张词表预览，表格支持搜索过滤、双击 / 按钮编辑、新增条目、多选删除、保存修改（保存前自动把原文件备份到 init/vocab/_backups/，保留 # 注释行与表头）、重新加载、打开当前文件 / 词表文件夹、新建自定义词表（init/vocab/custom/），超大文件自动只读预览前 800 行防止误改；「生成字幕」页新增「里番模式（NSFW 专用词库）」开关（默认关闭，状态保存到 config.json 的 gui.nsfw_mode）：开启时才设置 SUBAUTO_DOMAIN=hentai 加载 SubAuto 同步过来的里番固定译法词库 / 里番 ASR 错听修复 / 里番术语与用词偏好，关闭时强制 SUBAUTO_DOMAIN=normal，即使视频路径带「里番」字样也不会加载或污染正常番；开关旁 ⓘ 悬停提示与开启后的红色警示条均注明「禁止用于买卖等情况，本项目不承担责任」；OCR 空格判定进一步加严（拆分字形合并后字形数必须与字数严格一致），并把新算法同步到 SubAuto 的 flow_ocr.py。
- 【v0.7.0】内嵌双语硬字幕（日文行 + 中文行上下排列）OCR 自动分行：按每行是否含平假名 / 片假名判定语言（不含假名的汉字行 = 中文行，含假名哪怕夹着汉字 / 繁体字 = 日文行），同一个 cue 里同时出现日文行和中文行时自动拆成同一时间轴的日文条 + 中文条，后续清洗 / 纠错 / 空格 / 引号只作用于日文行，不再把中文行当假名文本处理、也不会再把中文行用 30 字硬换行从中间截断拼在日文后面（例：原来的「…気がつきます 你感觉到 / 了强烈的情欲」拆成干净的日文一行 + 中文一行）；同步输出 `<片名>.ja.srt`（仅日文行）与 `<片名>.zh.ocr.srt`（仅中文行），同名输出 ASS 中文行用底部 Default、日文行用顶部居中 JA 样式（字号略小、参照人工双语 ASS 排版），超过 30 字换行时会避免把「」」等收尾标点单独甩到下一行；单语字幕（纯日文 / 纯中文）保持原有行为；同一套分行逻辑已同步到 SubAuto 的 init/flow_ocr.py。默认窗口改为启动即最大化铺满工作区（不再居中 1360×860），默认三区比例固定为截图同款（左视频 57% 宽、右频谱 + 手动校对、上方 67% 高 + 下方全宽字幕表），打开即可同时看见视频、字幕表和修改框；「标准工作区」布局预设同步改为 57%。
- 【v0.7.1】修复「术语库管理」大文件搜索不到内容：番剧标题库 anime_titles.tsv（3.5 MB、40269 行）、补充标题对、翻译记忆 tm.tsv、可变短语库等大文件为防误改只预览前 800 行，之前搜索只在这 800 行里找，所以「犬夜叉」等第 800 行之后的番名匹配 0 行；现在大文件为空时仍预览前 800 行，但输入关键词后改为流式扫描整个文件全量检索并显示匹配总数（状态栏标注「已全量检索」），同时支持空格分隔的多关键词（同一行须全部命中），只读保护不变；小文件搜索同步支持多关键词。
- 【v0.7.3】新增「韩语转中文：识别 + 翻译」模式：识别可选 Whisper large-v3-turbo（默认，4 句韩语实测 CER 0）/ Whisper large-v3 / MOSS / C2 / C2 Nano；翻译可选 Sakura-Galtransl-7B-v3.7（默认）/ GalTransl-v4-4B / Hy-MT3-7B / Hy-MT3-30B / Qwen3-VL-8B / GalTransl-7B-v2.6；输出中文 SRT、韩中双语 SRT / ASS；模型管理新增 Whisper large-v3-turbo 下载项。新增 `init/full_korean.py`、`init/korean_asr.py` 与 `26.韩语转中文【可选识别+翻译】.bat`。
- 【v0.7.3 更新】Galgame OCR + ASR 双轨新增「中文对照（底部）」：沿用原样式 `Default`=ASR 中文、`Default1`=OCR 中文，两条都放底部，时间重叠时 ASR 自动抬到 OCR 上方；GUI 双轨预览优先加载双轨 ASS，四行按 ASR 顶部 / OCR 底部分别定位。桌宠新增 14 个猫猫/意境透明场景立绘（抱橘猫、摸猫、举猫、头顶猫、被猫环绕、小鸟、海边、城堡、图书馆、海洋、地下城、学校、森林、黄昏海滩），所有分身通过透明道具动态合成同步支持；重绘左右「贴边偷看」立绘，取消悬停自动缩回，只能点击抓住，每次只说一句台词；新增按时间问候（早上好 / 下午好 / 晚上好、忙什么呢）与早饭 / 午饭 / 晚饭提醒，23 点后定时提醒注意身体早休息。`KoeSub.exe` 已重新打包。
- 【v0.7.2】预览校对页对齐 Aegisub 体验：① 视频叠层支持同一时间多条字幕（双语日文条 + 中文条同时显示，各按自己样式定位），修复「魅魔中文条不显示在视频画面上」；② 下方字幕表默认固定露出 5 行（约 300 逻辑像素，启动 / 窗口缩放 / 复位都自动保持，不再每次手动拖分隔条微调）；③ 视频区宽度随视频宽高比自动匹配画布高度（视频恰好铺满，左右不再出现多余黑框），窗口缩放 / 最大化 /「100%」「适应」/Ctrl+滚轮区域复位后都自动重新贴合；④ 进度条高度不再被重复缩放吃空间，小窗口下视频区域更完整；⑤ 视频宽高比改用 OpenCV 从真实帧读取（取不到时用解码帧尺寸兜底），修正宽屏视频被当 4:3 的问题。
- 【识别过程可视化】点击开始即自动切到预览校对页；识别期间字幕逐条加到时间轴与右侧列表，最新一句同步载入校对面板，视频画面跟着当前句移动；完成后自动选中第 1 句，音轨与波形就绪即可播放、静音、拖动校对。
- 【多识别引擎】MOSS-Transcribe-Diarize（主力，省显存，免申请）、Cohere Transcribe 2.0（高速）、MOSS 快速精翻（跳过第二意见，保留精翻）、Whisper large-v3-turbo / large-v3（韩语推荐，日语音频也可对照）、Haas / Parakeet / Qwen3-ASR 可选对照。
- 【多翻译模型】Sakura-Galtransl-7B-v3.7 推荐，兼容 GalTransl、Hy-MT3、Qwen3-VL；llama.cpp 单实例管理，Vulkan / CPU 可用。
- 【歌曲处理】BGM 与人声分离、滑窗识别、歌词吸附、强制对齐、LRC / SRT / ASS 输出；是否按 OP / ED / 歌曲处理由用户勾选，默认否，不按文件名乱猜。
- 【术语与风格】内置动漫术语、角色索引、翻译记忆、歌词风格与 20 部表番系列词库；表番与成人向研究预设严格隔离。
- 【分类输出】输出目录包含识别模型、翻译模型与格式信息；单选语言直接生成视频旁同名文件；全部语言或 OCR 流程自动归档。
- 【模型管理】界面设置模型路径（默认自动跟随项目目录，复制整个文件夹到任意位置仍可用）；按项目目录里是否真的存在模型文件判断状态（8 项：Sakura 翻译模型、ffmpeg、llama.cpp Vulkan、C2 Cohere 2.0、MOSS 0.9B、PP-OCRv6 det / rec、FlowOCR 运行环境），工具栏实时显示「必装 x/3 · 全部 x/6」；缺什么就点「下载缺失项」自动勾选并下载到项目目录 init\models（OCR 模型到 init\flowocr_runtime\models），完成后自动重新检测。
- 【下载源可选与自动测速】支持魔搭 ModelScope、HF-Mirror、HuggingFace 官方；自动模式先测速选最快并支持失败回退；Sakura 仅 HuggingFace 提供时自动提示并回退 HF-Mirror / 官方。
- 【多连接加速下载组件】独立下载组件（启动器\koesub_downloader.py）：整文件切成 8MB 小块动态抢块，≥8MB 用 8 连接、≥20MB 用 16、≥256MB 用 24、≥1.5GB 用 32 连接，逐块断点续传；GitHub 资产（ffmpeg、llama.cpp Vulkan）只走加速镜像，先实测各镜像吞吐，仅高速镜像参与并行分担，慢镜像自动剔除，失败按镜像逐个回退，绝不直连 github.com；HuggingFace 系列同样按实测 MB/s 选最快源，HF-Mirror 不返回 Accept-Ranges 时以 206 响应判定分段。下载栏实时显示「进度 · 速度 MB/s · 已下载 m:ss · 还剩 m:ss」，桌宠不定时冒泡播报「已下载 x 分钟 · 还剩 x 分钟 / 已下载 x.xx GB · 还剩 x.xx GB」。
- 【多语言界面】工具栏右侧语言下拉可即时切换 9 种语言：简体中文（默认）、繁體中文、English、日本語、한국어、Español、Русский、Français、Deutsch；菜单、工具栏、页面标题、按钮、模型状态表与桌宠气泡同步切换，选择保存到 config.json 的 gui.language。
- 【外观与布局】8 套主题（专业深色 Studio、纯白 White、浅色蓝 Light、深色夜 Dark、樱花粉 Sakura、薄暮紫 Violet、森林绿 Forest、暖阳橙 Amber）：在外观页的下拉中选中即原地切换并自动保存，无需重启、不丢当前页面与已选选项；界面字体与字号可调，配置保存在 config.json 的 gui 段；看板娘艾莉西亚（金发金眼小精灵）提供 Q 版透明底动态素材：待机眨眼、识别中、成功笑脸、失败丧气脸、摸头害羞、被拎起、抱膝打盹、行走 / 奔跑 / 攀爬 / 跳跃帧；可开启置顶悬浮桌面萌宠（打开即出现在桌面，随时跑动，向左朝左走、向右朝右走、向上爬、向下跳，拖动、摸头、右键切换、隐藏、音效反馈），头顶为黑色半透明圆角气泡白字提示（下载时不定时播报已下载 / 剩余时间与容量），侧边栏头像同步变化；窗口内使用控件级金色箭头光标，按钮、下拉框、列表自动变手型，不替换系统鼠标；复选框与单选框为自绘控件，选中为强调色底对勾，未选中为暗底灰框，一眼可辨。
- 【卡片式自定义工作区】石墨黑 + 暖金专业界面，原生菜单栏、工具栏与状态栏；三套布局预设（标准工作区 / 预览优先 / 校对优先），可隐藏侧栏与快捷键卡片，视频/校对分栏可拖拽并持久化；完整快捷键、右键菜单、撤销重做、未导出标记与搜索过滤。
- 【跨平台图形界面】Tkinter 编写，Windows 提供打包 KoeSub.exe；macOS / Linux 通过 启动器/启动图形界面.sh 或 Python 启动；命令行与 BAT 入口保留在「启动器」子文件夹，根目录 KoeSub.bat 一键打开界面。
- 【兼容与容错】路径全部相对脚本 / EXE 目录推导，不写死盘符；未找到 ffmpeg / OpenCV 时仍可时间轴校对与导出；字幕时间格式错误、文本为空、文件缺失均有明确提示；关闭窗口自动停止播放并释放音频与光标。

## 图形界面快速开始

首次生成前请先运行 scripts\setup_env.bat 创建 env 与 env_cohere 依赖环境（只需一次；纯硬字幕 OCR 再运行 scripts\setup_flowocr.bat）；已有环境可跳过，也可设置环境变量 KOESUB_PYTHON 指向可用的 Python 3.11。

1. 下载并解压最新版压缩包，双击根目录 KoeSub.exe 或 KoeSub.bat 打开图形界面。

2. 在「生成字幕」选择视频或文件夹，选择处理模式：

   - 正片语音识别 + 翻译
   - 硬字幕 OCR（可只识别不翻译，输出 ASS / SRT / 全部）
   - Galgame：OCR + ASR 融合
   - 韩语转中文：识别 + 翻译（Whisper turbo / v3 / MOSS / C2 / C2 Nano × 6 种翻译模型）
   - Galgame OCR + ASR 融合或双轨

3. 在「模型管理」设置模型目录。首次使用请点「一键安装模型与运行时」：

   - 必装：Sakura 翻译模型、ffmpeg、llama.cpp Vulkan
   - 语音二选一：已有 Cohere C2 可直接使用；没有则下载 MOSS 0.9B（免申请）
   - 硬字幕 OCR 按需：PP-OCRv6 检测与识别模型（需先有 FlowOCR 环境）
   - 可选不装：Whisper large-v3、GalTransl-v2.6、Hy-MT3、Haas、CrispASR 等仅实验对照

4. 点击「开始生成字幕」立即进入「预览 · 时间轴 · 校对导出」页，实时看字幕逐条生成与视频画面；完成后自动载入成片字幕并选中第 1 句，音轨波形就绪，视频、声音与字幕同步播放校对。

5. 在预览页点播放可听声音看画面，按静音可只跑画面；滚轮或 Ctrl + / - 缩放画面，放大后拖拽平移，Ctrl + 0 或双击复位；点时间轴跳转；选中句子修改时间与文本后点「应用修改」，最后点「导出 SRT」或「导出 ASS」，在弹出的保存窗口选择位置与文件名。需要精修样式时打开「样式编辑器…」（Ctrl+T）调整 JA / 默认轨并实时预览；在视频、字幕表或手动校对区按住 Ctrl 滚动滚轮即可放大该区域、缩小另两区，离开预览页自动恢复默认分栏。

6. 需要细调参数时再使用「启动器」子文件夹内的 BAT；资源管理器右键菜单可在界面里一键安装。

## 模型与运行时说明

- 本项目不内置模型权重，但图形界面提供【用户点击触发】的一键下载，启动与命令行不会静默联网下载。
- 模型校验值、手动下载地址、各模型放置目录见 docs/MODELS.md。
- 推荐配置零冗余：Sakura + ffmpeg + llama.cpp 必装；语音识别在 C2 与 MOSS 中二选一；只做硬字幕 OCR 时才需要 PP-OCRv6 与 FlowOCR 环境。
- 下载源可在模型管理页选择：自动测速 / 魔搭 ModelScope / HF-Mirror / HuggingFace 官方；选择自动时会先实测下载吞吐并优先最快源，失败自动回退下一源；下载过程在界面内显示进度、速度、已下载与剩余时间，支持断点续传；模型放进项目目录 init\models 与 init\flowocr_runtime，状态按项目目录里是否真实存在文件判定。
- 实测下载速度（家用千兆宽带，32 连接动态分块）：Sakura 6.25GB 约 8.8 分钟（峰值 13.3MB/s，含本地合并约 2 分钟）；Cohere C2 4.29GB 峰值 93.6MB/s（魔搭 ModelScope）；ffmpeg 119.5MB 约 70 秒；llama.cpp Vulkan 31.2MB 约 6 秒。全套可选模型约半小时内落盘，无需手工找网盘。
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

模型下载实测（图形界面「下载缺失项」，32 连接动态分块，家用千兆宽带）：

- Sakura-Galtransl-7B-v3.7（6.25GB）：约 8.8 分钟，峰值 13.3MB/s，本地合并约 2 分钟
- Cohere Transcribe 2.0（4.29GB，魔搭 ModelScope）：峰值 93.6MB/s，约 1 分钟
- PP-OCRv6 det + rec（62MB + 77MB，魔搭）：约 21 秒，峰值 59.1MB/s
- ffmpeg 运行时（119.5MB，GitHub 加速镜像）：约 70 秒；llama.cpp Vulkan（31.2MB）：约 6 秒
- 以上缺失项全流程在图形界面内一次跑通，完成后自动检测为「必装 3/3 · 全部 6/6」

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
