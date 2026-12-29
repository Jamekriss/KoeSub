> ✨ **如果这个项目帮到了你，欢迎 Star、在 B 站三连，或把新版界面截图分享给同样做字幕的朋友。艾莉西亚会在桌面等你回来。**

# KoeSub · v0.7.3「V5 完全体」

**本地 AI 字幕工作室 × 会陪你一整天的桌面萌宠艾莉西亚**

「MOSS / Cohere 语音识别」「PP-OCRv6 硬字幕与画面文字」「本地大模型日译中」「视频预览 · 波形时间轴 · 逐句校对」「Galgame 双轨五模式」「11 位分身 + 14 个猫猫场景」「全程离线、不上传视频」

[![Bilibili 演示视频](https://img.shields.io/badge/Bilibili-演示视频-BV1Ck2LzQEya-00A1D6?style=for-the-badge&logo=bilibili&logoColor=white)](https://www.bilibili.com/video/BV1Ck2LzQEya/)
[![Release](https://img.shields.io/badge/Release-v0.7.3-FFB000?style=for-the-badge)](https://github.com/Jamekriss/KoeSub/releases/latest)
[![使用说明](https://img.shields.io/badge/Docs-使用说明-2F81F7?style=for-the-badge)](docs/USAGE.md)

## 🎬 先看片：KoeSub V5 宣传片

[▶ 观看《KoeSub V5 完全体》宣传片（MP4，67 秒，1080p，自然口播解说）](https://github.com/Jamekriss/KoeSub/releases/download/v0.7.3/KoeSub_V5_Demo.mp4) · [Bilibili 演示视频 BV1Ck2LzQEya](https://www.bilibili.com/video/BV1Ck2LzQEya/)

> 全程只用真实界面实拍，不叠加任何生成文案或合成画面；轻声口语解说：生成页五种对比方式 → 生成 → 预览/波形 → 缩放 → 校对修改与自动保存 → 调轴 → 日志 → 桌面上的艾莉西亚。

![KoeSub v0.7.3 V5 完全体](docs/images/hero_banner.png)

> **这次不是小修小补，是整条体验链路的跃迁。**  
> 从「能用」到「一眼惊艳」：字幕、桌宠、陪伴、交互、校对、打包、文档全部重做。  
> 视频演示 → **[https://www.bilibili.com/video/BV1Ck2LzQEya/](https://www.bilibili.com/video/BV1Ck2LzQEya/)**

---

## 为什么这次是 V5 完全体？

![V5 升级全景](docs/images/v5_upgrade.png)

| 升级 | 这一版到底变了什么 |
| --- | --- |
| **双轨字幕 · 五模式** | Galgame OCR + ASR 对比方式升级为 5 项：`融合（二合一，单条字幕轨）`、`中日双语-双轨对照`、`单独日文对照`、`中文对照`、`中文对照（底部）`。沿用原来的 `Default` / `Default1` / `Default2` / `DefaultTop` 样式，`Default1` 仍是 OCR 翻译，`Default` 仍是 ASR 翻译；行与行各有轨道，不再互相遮挡。 |
| **艾莉西亚 · 14 个场景** | 新增抱橘猫、摸奶牛猫和布偶猫、高举布偶猫和橘猫、头顶橘猫、被三只猫环绕、森林小鸟与布偶猫、海边沙滩与猫咪，以及城堡花园、图书馆与橘猫、海洋浅滩、地下城探险、学校教室、森林树桩、黄昏海滩。透明立绘、无 AI 标注，全部 11 位分身同步支持。 |
| **24h 人性化陪伴** | 早上问安、下午好、晚上好；会问「忙什么呢 / 干什么呢」；按时间提醒早饭、午饭、晚饭；23 点后温柔提醒注意身体、早点休息。 |
| **贴边偷看重制** | 左右两款全新透明立绘，严格保持艾莉西亚人设；**不再悬停就消失**，必须点击抓住才会害羞地结束；每次偷看只说一句台词，不再 5～6 句复读。 |
| **软件工作流再进化** | 新增「韩语转中文：识别 + 翻译」；预览校对补齐 12.5% 档位缩放、逐句修改即时应用、自动保存状态、`Ctrl+I` 调轴对话框与完整运行日志。 |
| **发布形态与门面升级** | `KoeSub.exe` + `带模型整合包` + `无模型包` 三种获取方式；新版界面截图、艾莉西亚图鉴、README 与使用说明全面换新。 |

---

## 下载（v0.7.3）

> ⚡ **优先推荐：迅雷网盘下载（GitHub 分卷上传较慢）**
>
> - 链接：<https://pan.xunlei.com/s/VP9zfq2_kaACfsf22YBTdezVA1>
> - 提取码：`nh7p`
>
> 网盘版与 Release 分卷内容一致；GitHub 分卷仍在陆续上传，能上 GitHub 的话也可以继续用下方 Release 链接。

| 版本 | 文件 | 说明 |
| --- | --- | --- |
| **程序主文件** | [`KoeSub.exe`](https://github.com/Jamekriss/KoeSub/releases/download/v0.7.3/KoeSub.exe) | 约 125 MB，单文件双击启动；适合已有 KoeSub 目录 / 模型 / 运行环境的用户更新。 |
| **整合版（带核心模型）** | `KoeSub-v0.7.3-Integration-Pack-With-Models.7z.001` 起的全部分卷（以 Release 资产列表为准） | 解压即用：源码、启动脚本、`env` / `env_cohere`、MOSS、Whisper large-v3-turbo、Cohere C2 2.0、Sakura-Galtransl-7B-v3.7、llama.cpp Vulkan、PP-OCRv6 det/rec、FlowOCR 运行环境、术语词库与新版文档。 |
| **无模型版** | `KoeSub-v0.7.3-No-Models.7z.001` 起的全部分卷（以 Release 资产列表为准） | 完整程序、依赖环境、脚本、词库与文档，不含 `init\models` 与 `init\flowocr_runtime` 大模型；解压后进「模型管理」按需下载。 |

> 分卷请**全部下载到同一个文件夹**，用 [7-Zip](https://www.7-zip.org/) 打开 `.001` 解压。缺一卷无法解压。压缩包不含旧日志、运行记录、字幕输出与测试素材；`config.json` 为干净默认配置；解压后的目录名可以随意改。

---

## 桌面萌宠才是核心：艾莉西亚

桌面上不只是一个悬浮立绘：**可摸头、可拎起、可换装、可召唤 11 位分身、可抱猫、可去 14 个场景、会按时间关心你**。右键桌宠打开完整菜单，所有互动一层直达。

![桌面萌宠已开启](docs/images/pet_desktop.png)

### 24 小时，她一直记得你

- **早上**：早上好～今天也要元气满满
- **下午 / 晚上**：下午好 / 晚上好，忙什么呢？干什么呢？
- **07:00 早饭 / 11:30 午饭 / 17:30 晚饭**：按时提醒，不催不吵
- **23:00 之后**：注意身体、早些休息，深夜每两小时温柔提醒一次

### 右键菜单 · 14 个猫猫与意境场景

`右键桌宠 → 互动 → 猫猫与意境场景`

![猫猫与意境场景右键菜单](docs/images/pet_menu_scene.png)

| 猫猫互动 | 意境场景 |
| --- | --- |
| 抱橘猫、摸奶牛猫和布偶猫、高举布偶猫和橘猫、头顶橘猫、被三只猫环绕、森林小鸟与布偶猫、海边沙滩与猫咪 | 城堡花园、图书馆与橘猫、海洋浅滩、地下城探险、学校教室、森林树桩、黄昏海滩 |

![14 场景图鉴](docs/images/alicia_scenes.png)

### 13 套服装 + 12 种袜子搭配

`右键桌宠 → 互动 → 换装（选中保持 20 分钟）`

![换装右键菜单](docs/images/pet_menu_outfit.png)

![13 套服装](docs/images/pet_outfits.png)

蓝白洋装、海边泳装、软绵绵睡衣、蓝白女仆装、魔法少女、樱花和服、学院制服、老师装、OL 职业装、战斗服、巫女装、忍者装、哥特萝莉；袜子 / 丝袜独立搭配。选中后至少保持 20 分钟，不会被自动换装立刻打断。

### 11 位分身：一起热闹的桌宠小剧场

`右键桌宠 → 分身`，可单独召唤、随机 ACGN 人设、全员集合、一键收回。

![分身右键菜单](docs/images/pet_menu_clones.png)

![艾莉西亚与 11 位分身](docs/images/pet_clones.png)

每一位分身都能**独立换装、换发色、换瞳色、换袜子、换动作**，也能抱猫、去 14 个场景，有自己的语录库。

![分身换装右键菜单](docs/images/clone_menu_outfit.png)

### 左右贴边偷看：有左有右，能被主人抓住

不再「鼠标一悬停就缩回去」。她从左 / 右屏幕边缘悄悄探头，说一句台词；**必须点击抓住**，才会害羞地躲回去。每次只说一句，不再复读。

![左右偷看与陪伴](docs/images/alicia_stage.png)

---

## 新版界面：每一步都看得懂

### 1. 生成字幕：四张模式卡片，一个入口

![Galgame 生成页](docs/images/ui_generate_galgame.png)

| 模式卡片 | 用途 | 下拉 / 选项说明 |
| --- | --- | --- |
| **正片：语音识别 + 精翻** | 动画 / 剧集 / 电影，识别后本地 LLM 精翻 | 识别引擎、翻译模型、输出语言、字幕格式 |
| **硬字幕 / 画面 OCR：只识别不翻译** | 内嵌字幕、屏幕字、Galgame 文字 | 「输出内容」：`单独中文` / `日文 + 中文（双语硬字幕）`；可输出 ASS、SRT 或两者 |
| **Galgame：OCR + ASR 融合** | 游戏画面文字 + 语音双路融合 | 「对比方式」五项见下表 |
| **多语言：识别 + 翻译** | 日语 / 韩语等 → 中文，含「韩语转中文」 | 源语言、翻译到、字幕排布（`双语：原文在上，译文在下` 等） |

![正片 ASR 生成页](docs/images/ui_generate_asr.png)

### 2. Galgame 对比方式：五个选项

![Galgame 五项对比方式下拉](docs/images/ui_generate_galgame_modes.png)

| 选项 | 效果 |
| --- | --- |
| **融合（二合一，单条字幕轨）** | OCR 文本与 ASR 文本合成一条轨，最省画面空间 |
| **中日双语-双轨对照** | 日文轨 + 中文轨对照，各用原样式定位，行与行互不遮挡 |
| **单独日文对照** | 只显示日文轨，适合对照原台词 / 学日语 |
| **中文对照** | 只显示中文轨（OCR 翻译 + ASR 翻译各行其道） |
| **中文对照（底部）** | **本轮新增**：沿用原样式 `Default`（ASR 翻译）与 `Default1`（OCR 翻译）都放到底部；时间重叠时 ASR 自动抬到 OCR 上方，不用抬眼低眼来回找 |

### 3. OCR 输出与多语言

![OCR 生成页](docs/images/ui_generate_ocr.png)

![OCR 下拉选项](docs/images/ui_generate_ocr_options.png)

![多语言生成页](docs/images/ui_generate_multi.png)

---

## 真正干活的地方：预览 · 校对 · 缩放 · 自动保存 · 调轴 · 日志

这一版把「生成完之后」的体验做完整了：所有改动即时可见，状态实时反馈。

![预览校对页](docs/images/ui_preview.png)

### 逐句校对：改完就应用，应用就自动保存

- 选中句子 → 在右侧「手动校对」改文本 / 开始 / 结束 → 点「应用修改」或按回车
- 视频画面、下方字幕表同步更新；开着「自动保存到视频目录」时直接写回原字幕文件，底部状态栏显示「已自动保存」
- 支持设开始 / 设结束、光标处拆分、合并下一句、新增 / 删除、复制文本、查找替换

![校对修改并自动保存](docs/images/ui_preview_edit.png)

### 放大缩小：12.5% 一档，画面真正铺满

- 视频画面默认 100% 完整显示整帧；`+` / `−` 或 `Ctrl + 滚轮` 按 12.5% 档位缩放（112.5% / 125% / 150% / 200% / 400%）
- 超过 100% 可按住拖动平移；点百分比数字或「适应」一键回 100%；`Ctrl+回车` 铺满 / 还原
- 视频区、音频频谱、手动校对区可以各自放大（Ctrl+滚轮 / 放大按钮），其余区自动让位

![视频缩放到 125%](docs/images/ui_preview_zoom.png)

### 调轴：Ctrl+I 打开完整平移时间对话框

- 支持时间 / 帧数、延后 / 提前、所有行 / 所选行 / 所选及后续、只改开始 / 只改结束
- 带历史记录，可反复调整后回退重来

![平移时间（调轴）对话框](docs/images/ui_preview_shift.png)

### 运行日志：每一步耗时清清楚楚

- 从抽音轨、识别、术语匹配、LLM 纠错、翻译到输出，阶段数与耗时全部写在日志页
- 支持复制日志、清空日志、打开输出目录、终端运行完整检查

![运行日志](docs/images/ui_log.png)

### 样式编辑器：沿用你的 ASS 样式，不乱改

![样式编辑器](docs/images/ui_style_editor.png)

`Default`、`Default1`、`LyricCN`、`LyricJP`、`ASRJA`、`ASRZH`、`OCRJA`、`pink` 等样式原样保留；字体、字号、主色 / 次色 / 边框色 / 阴影色、描边、阴影、对齐、边距、不透明度与编码均可调，实时预览并写回 ASS。

---

## 模型管理 · 术语库 · 外观布局 · 关于

![模型管理](docs/images/ui_models_install.png)

- 模型全部跟随项目目录，复制整个文件夹到任意磁盘仍可用；工具栏实时显示「必装 x/3 · 全部 x/6」
- 下载源：自动测速 / ModelScope / HF-Mirror / HuggingFace，多连接分块、断点续传、失败回退

![术语库管理](docs/images/ui_glossary.png)

- 侧栏「术语库管理」可浏览、搜索、编辑、新增、删除、保存；原文件自动备份，超大词表全量流式检索

![外观与布局](docs/images/ui_layout.png)

- 8 套主题即时切换：Studio / White / Light / Dark / Sakura / Violet / Forest / Amber
- 9 种界面语言、界面字体与字号、三套布局预设、侧栏显示、预览分栏比例、金色箭头光标

![关于 KoeSub](docs/images/ui_about.png)

---

## 快速开始

1. 下载并解压整合版（或只下 `KoeSub.exe` 覆盖已有目录）。
2. 双击根目录 `KoeSub.exe`（或 `KoeSub.bat`）打开图形界面。
3. 在「生成字幕」拖入视频 / 文件夹，选择模式与下拉选项。
4. 点「开始生成字幕」：自动跳到「预览 · 时间轴 · 校对导出」，边生成边看字幕逐条出现。
5. 生成完成后逐句校对、缩放画面、调轴、导出 SRT / ASS；桌面萌宠开关在外观与布局页。

完整说明见 **[docs/USAGE.md](docs/USAGE.md)**（新界面各下拉、艾莉西亚玩法、快捷键、模型、常见问题）。

---

## 艾莉西亚怎么玩？

| 操作 | 效果 |
| --- | --- |
| **左键单击** | 摸摸头，害羞 + 气泡台词 |
| **按住拖动** | 拎起来换位置，松手站稳；位置会记住 |
| **右键** | 打开完整菜单：互动、场景、换装、表情、动作、分身、大小、隐藏 / 退出 |
| **右键 → 互动 → 喝茶 / 咖啡 / 吃小蛋糕** | 端茶、喝咖啡、吃蛋糕的完整小动画 |
| **右键 → 互动 → 猫猫与意境场景** | 14 个透明立绘场景，随时换心情 |
| **右键 → 互动 → 换装** | 13 套服装 + 袜子 / 丝袜，选中保持 20 分钟 |
| **右键 → 分身** | 召唤 11 位分身；分身右键还可独立换装 / 发色 / 瞳色 / 场景 |
| **贴边偷看** | 左右边缘探头说一句台词；点击抓住才结束，悬停不会消失 |
| **时间陪伴** | 早上 / 下午 / 晚上问安，三餐提醒，23 点后注意休息 |
| **桌面缩放** | 右键 → 大小（小 / 中 / 大），或隐藏桌面萌宠 |

> 所有桌宠立绘均为**透明底、保持同一人设**，不添加 AI 标注水印。

---

## v0.7.3 更新清单（本轮重点）

- **Galgame 中文对照（底部）**：沿用 `Default`（ASR 中文）与 `Default1`（OCR 中文）原样式，两条都在底部；时间重叠时 ASR 上移避让；GUI 双轨预览优先加载双轨 ASS。
- **桌宠 14 场景 + 三猫道具**：抱橘猫、摸奶牛猫和布偶猫、高举布偶猫和橘猫、头顶橘猫、被三只猫环绕、森林小鸟与布偶猫、海边沙滩与猫咪，以及城堡 / 图书馆 / 海洋 / 地下城 / 学校 / 森林 / 黄昏海滩；所有分身通过透明道具动态合成同步支持。
- **偷看重做**：左右两款立绘重绘；取消悬停缩回，必须点击抓住；每次只说一句台词。
- **时间关怀**：早上好 / 下午好 / 晚上好 + 忙什么呢 / 干什么呢；早饭 / 午饭 / 晚饭提醒；23 点后注意身体、早休息。
- **韩语转中文**：Whisper large-v3-turbo（默认）/ large-v3 / MOSS / C2 / C2 Nano × Sakura / GalTransl / Hy-MT3 / Qwen3-VL；输出中文 SRT、韩中双语 SRT / ASS；新增 `26.韩语转中文【可选识别+翻译】.bat`。
- **预览校对细节**：12.5% 档位缩放、逐句修改即时应用、自动保存状态提示、`Ctrl+I` 调轴对话框、运行日志页。
- **发布**：`KoeSub.exe` 最新版；带核心模型整合包（9 卷，约 17 GB）；无模型包（2 卷，约 2.7 GB）；本 README、docs/USAGE.md 与全部界面截图重做。

---

## 目录结构

```text
KoeSub/
├─ KoeSub.exe               # 图形界面主程序
├─ KoeSub.bat               # 批处理入口
├─ 启动器/                  # GUI、桌宠、分身、下载器与各 BAT 流程
├─ init/                    # 模型、FlowOCR 运行时、术语与句库
├─ env/ env_cohere/         # 依赖环境（整合包含）
├─ docs/                    # USAGE.md 与新版界面截图
├─ scripts/                 # 环境安装与维护脚本
└─ 运行记录/ 字幕输出/      # 运行时自动生成
```

---

## 开发与运行

```bash
# 已有 Python 3.11 环境
python 启动器/KoeSub_GUI.py

# 重新装环境（Windows）
scripts\setup_env.bat
scripts\setup_flowocr.bat
```

- 图形界面：Python + Tkinter，Windows 打包 `KoeSub.exe`；macOS / Linux 用 `启动器/启动图形界面.sh`。
- 路径全部相对程序目录推导，不写死盘符；不联网也能完成识别、翻译、校对与导出。
- 本项目仅供学习与个人字幕制作交流，请勿用于商业转卖；使用和分享请遵守当地法律法规与作品版权。

---

## 链接

- **Bilibili 演示视频**：https://www.bilibili.com/video/BV1Ck2LzQEya/
- **GitHub**：https://github.com/Jamekriss/KoeSub
- **Releases**：https://github.com/Jamekriss/KoeSub/releases
- **Issues**：https://github.com/Jamekriss/KoeSub/issues
- **使用说明**：[docs/USAGE.md](docs/USAGE.md)

