【KoeSub 模型下载与目录说明（中文）】

	【KoeSub 不内置模型，也不会自动下载任何模型或 OCR 大文件。】 请按本文给出的官方地址手动下载，并放到指定目录、改成指定文件名。放好后运行 「scripts\check_models.py --all」 检查。

	English: MODELS.en.md · 许可汇总：NOTICE.md（../NOTICE.md）

【1. 先看这里：最小可用 vs 推荐完整】

	1. 档位：【最小可用】；需要手动下载：MOSS 0.9B + Sakura-Galtransl-7B-v3.7 + ffmpeg + llama.cpp Vulkan；能跑什么：16 号 BAT：MOSS 识别 + 翻译 + 分类输出
	2. 档位：【推荐完整】；需要手动下载：最小集合 + Cohere 2.0 + Whisper large-v3 + GalTransl 7B + Hy-MT3 7B + FlowOCR 运行环境 + PP-OCRv6 ONNX；能跑什么：19/20、17、22–25 等绝大部分模式
	3. 档位：【全功能】；需要手动下载：推荐 + 可选模型/工具（Haas、CrispASR、BS-Roformer、Qwen3-Aligner、TW 等）；能跑什么：所有实验/歌词/对比功能

安装完环境后只需要：

	env\Scripts\python.exe scripts\check_models.py --all

它【只检查、不下载、不修改】。缺什么会打印期望路径和本文对应章节。

如果想改默认使用的翻译模型（例如 「gal37vk」 → 「gal4vk」）或默认输出语言/输出目录，编辑仓库根目录 【「config.json」】（见第 8 节），不要改 BAT。

【2. 完整目录树（下载后应长这样）】

	KoeSub/
	└─ init/
	   ├─ models/
	   │  ├─ asr/
	   │  │  ├─ 01_MOSS/
	   │  │  │  └─ MOSS-Transcribe-Diarize-0.9B/             # 必需（约 1.9GB，整仓库放入）
	   │  │  ├─ 02_Whisper系/
	   │  │  │  ├─ whisper/
	   │  │  │  │  ├─ large-v3/                              # 推荐（约 3GB，faster-whisper CT2）
	   │  │  │  │  ├─ large-v3-turbo/                        # 可选
	   │  │  │  │  └─ kotoba-v2.2/                           # 可选
	   │  │  │  ├─ kotoba-v2.0-ct2/                          # 可选
	   │  │  │  ├─ pengzhendong-large-v2-ct2/                # 可选
	   │  │  │  ├─ anime-whisper-ct2/                        # 可选
	   │  │  │  └─ tw/                                       # 可选（TransWithAI，含 infer.exe）
	   │  │  ├─ 03_Qwen3系/                                  # 可选（第二意见/实验）
	   │  │  ├─ 04_Haas系/                                   # 可选（第二意见）
	   │  │  ├─ 05_NVIDIA_Parakeet系/                        # 可选
	   │  │  ├─ 06_其他模型/                                 # 可选
	   │  │  ├─ 07.cohere-transcribe-2.0/                    # 推荐（约 4GB，C2）
	   │  │  └─ 00_工具/CrispASR/crispasr.exe                # 可选
	   │  ├─ mt/
	   │  │  ├─ Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf  # 必需（默认翻译 gal37vk，约 5.8GB）
	   │  │  ├─ GalTransl-7B-v2.6-Q6_K.gguf                  # 推荐（gal / galvk，约 6.3GB）
	   │  │  ├─ Galtransl-v4-4B-2601【2026-01-28】.gguf      # 推荐可选（gal4vk，约 3.3GB）
	   │  │  ├─ Hy-MT3-7B-Q4_K_M.gguf                        # 推荐（hymt7，约 5.1GB）
	   │  │  ├─ Hy-MT3-30B-A3B-IQ2.gguf                      # 可选（hymt，约 13GB，CPU 慢速）
	   │  │  └─ Qwen3VL-8B-Instruct-Q4_K_M.gguf              # 可选（qwen3vl8bvk，约 5GB）
	   │  ├─ runtime/
	   │  │  ├─ ffmpeg.exe                                   # 必需
	   │  │  ├─ gpu_libs/                                    # 可选 CUDA 12 DLL
	   │  │  ├─ llamacpp/llama-server.exe + *.dll            # 可选（CPU / 非 VK 模型）
	   │  │  └─ llamacpp-vk/llama-server.exe + *.dll         # 必需（Vulkan 翻译服务）
	   │  ├─ sep/roformer/                                   # 可选（人声分离）
	   │  ├─ align/Qwen3-ForcedAligner-0.6B/                 # 可选（歌词强制对齐）
	   │  └─ ocr/japan_dict.txt                              # 可选（OCR 辅助词典）
	   ├─ flowocr_runtime/                                   # 可选（屏幕字 OCR）
	   │  ├─ venv/                                           # scripts\setup_flowocr.bat 创建（只装依赖，不含模型）
	   │  └─ models/
	   │     ├─ PP-OCRv6_medium_det_onnx/
	   │     │  ├─ inference.onnx                            # 手放
	   │     │  └─ inference.yml                             # 手放
	   │     └─ PP-OCRv6_medium_rec_onnx/
	   │        ├─ inference.onnx                            # 手放
	   │        └─ inference.yml                             # 手放
	   └─ vendor_tf/                                         # 可选，不随仓库分发；默认用 env 的 transformers==5.27.1 + PyTorch 2.6.x

	大小均为参考值，以官方页面实际文件为准。「init/models/」 与 「init/flowocr_runtime/」 都在 「.gitignore」 中，不会提交到 Git。

【3. 必需组件（最小集合 = 16 号 BAT 可跑）】

【3.1 MOSS-Transcribe-Diarize 0.9B（语音识别主力）】

	1. 下载：https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize
	2. 镜像：「https://hf-mirror.com/OpenMOSS-Team/MOSS-Transcribe-Diarize」
	3. 放到：「init\models\asr\01_MOSS\MOSS-Transcribe-Diarize-0.9B\」
	4. 方法：把仓库全部文件（「model-00000-of-00001.safetensors」、「config.json」、tokenizer、「modeling_moss_transcribe_diarize.py」 等）下载后放进该目录；目录中必须能看到 「model-00000-of-00001.safetensors」。
	5. 许可：以模型卡为准。

【3.2 Sakura-Galtransl-7B-v3.7（默认翻译 「gal37vk」）】

	1. 下载：https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7
	2. 在仓库的文件页下载 GGUF（通常约 5.8GB）。
	3. 放到并【重命名】为：「init\models\mt\Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf」
	4. 许可：【CC BY-NC-SA 4.0（禁止商用）】。
	5. 说明：「init\sub.py」 的 「MT_MODELS["gal37vk"]」 按这个文件名查找；不想改名就改 「config.json」 选别的已放好的模型键，或改 「sub.py」 的候选列表。

【3.3 FFmpeg】

	1. 下载：https://www.gyan.dev/ffmpeg/builds/ （「ffmpeg-release-essentials.zip」）或 https://ffmpeg.org/download.html
	2. 解压后把 「bin\ffmpeg.exe」 放到：「init\models\runtime\ffmpeg.exe」
	3. 验证：「init\models\runtime\ffmpeg.exe -version」

【3.4 llama.cpp Vulkan 版（Vulkan 翻译服务必需）】

	1. 发布页：https://github.com/ggml-org/llama.cpp/releases
	2. 找 Windows x64 构建（例如 「b12864」 或更新）：
	3. Vulkan：「llama-b12864-bin-win-vulkan-x64.zip」
	4. CPU：「llama-b12864-bin-win-cpu-x64.zip」
	5. 解压【整个目录内容】（「llama-server.exe」、「llama.dll」、「ggml-*.dll」、「ggml-vulkan.dll」 等）到：
	6. Vulkan → 「init\models\runtime\llamacpp-vk\」
	7. CPU → 「init\models\runtime\llamacpp\」
	8. 验证：「init\models\runtime\llamacpp-vk\llama-server.exe --version」
	9. 注意：Hy-MT3 需要 「b10005」 以上版本，建议直接用 b12864 或更新构建。

【4. 推荐组件】

【4.1 Cohere Transcribe 2.0（C2 语音识别）】

	1. 下载：https://huggingface.co/CohereLabs/cohere-transcribe-2.0
	2. 放到：「init\models\asr\07.cohere-transcribe-2.0\」（保留仓库目录结构，至少包含 「model.safetensors」、「config.json」、「alignment_tokenizer/」）
	3. 许可：Apache-2.0。公开仓库，【无需登录或申请】，在 GUI 的【模型】页勾选 C2 一键下载即可（魔搭 / HF-Mirror / HuggingFace 自动测速与回退）。
	4. 依赖：由 「scripts\setup_env.ps1」 创建的 「env_cohere」 虚拟环境提供，不要装进主 「env」。

【4.2 faster-whisper large-v3】

	1. 下载：https://huggingface.co/Systran/faster-whisper-large-v3
	2. 放到：「init\models\asr\02_Whisper系\whisper\large-v3\」（保留 「model.bin」、「config.json」、「tokenizer.json」、「vocabulary.txt」 等）
	3. 用途：切句导引、第二意见共识、漏句救援。

【4.3 GalTransl-7B-v2.6（「gal」 / 「galvk」）】

	1. 下载：https://huggingface.co/SakuraLLM/GalTransl-7B-v2.6
	2. 文件：「GalTransl-7B-v2.6-Q6_K.gguf」
	3. 放到：「init\models\mt\GalTransl-7B-v2.6-Q6_K.gguf」
	4. 许可：CC BY-NC-SA 4.0。

【4.4 Hy-MT3-7B（「hymt7」）】

	1. 下载：https://huggingface.co/tencent/Hy-MT3-7B-GGUF
	2. 文件：「Hy-MT3-7B-Q4_K_M.gguf」
	3. 放到：「init\models\mt\Hy-MT3-7B-Q4_K_M.gguf」
	4. 许可：Apache-2.0。
	5. 30B 版本：https://huggingface.co/tencent/Hy-MT3-30B-A3B-GGUF ，下载量化文件并重命名为 「Hy-MT3-30B-A3B-IQ2.gguf」（约 13GB，纯 CPU 很慢，配合 10 号 BAT）。

【4.5 FlowOCR 屏幕字 OCR（运行环境 + 手动放 PP-OCRv6）】

【第一步：只装运行环境（不下载模型）】

	scripts\setup_flowocr.bat

它会创建 「init\flowocr_runtime\venv」 并安装 「flowocr==1.2.0」（见 「requirements-flowocr.txt」），不会下载任何模型。

【第二步：手动下载 PP-OCRv6 ONNX（检测 + 识别，共 4 个文件）】

	1. 检测模型仓库：https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_det_onnx
	2. 直链：「https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_det_onnx/resolve/main/inference.onnx」
	3. 直链：「https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_det_onnx/resolve/main/inference.yml」
	4. 放到：「init\flowocr_runtime\models\PP-OCRv6_medium_det_onnx\」
	5. 识别模型仓库：https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx
	6. 直链：「https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx/resolve/main/inference.onnx」
	7. 直链：「https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx/resolve/main/inference.yml」
	8. 放到：「init\flowocr_runtime\models\PP-OCRv6_medium_rec_onnx\」
	9. 国内镜像把域名 「huggingface.co」 换成 「hf-mirror.com」。
	10. 许可：FlowOCR 为 GPL-3.0-or-later；PP-OCRv6 模型为 Apache-2.0。

【不会自动下载】：「init\flow_ocr.py」 在启动前会检查上述 4 个文件，缺任何一个就打印缺失路径和下载地址并退出。FlowOCR 自身首次运行可能联网补模型，本项目的预检查会阻止走到那一步；运行环境也不开启自动拉取。

【5. 可选组件】

【5.1 Haas-ja-v1.0 + CrispASR（第二意见）】

	1. Haas-ASR：https://github.com/third-intelligence/Haas-ASR
	2. CrispASR：https://github.com/CrispStrobe/CrispASR（下载 Windows 版 「crispasr.exe」）
	3. 放到：
	4. 「init\models\asr\04_Haas系\Haas-ja-v1.0\haas-ja-v1.0-f16.gguf」
	5. 「init\models\asr\00_工具\CrispASR\crispasr.exe」
	6. 启用：「set SUBAUTO_MOSS_CONSENSUS=hw」

【5.2 Qwen3-ASR 系列（实验）】

	1. https://huggingface.co/Qwen （搜索 Qwen3-ASR）
	2. 放到 「init\models\asr\03_Qwen3系\Qwen3-ASR-1.7B-JA-Anime-Galgame\」 等对应目录
	3. 需要单独的 「qwen-asr」 环境；设置 「SUBAUTO_QWEN_PY」 指向该解释器，「SUBAUTO_MOSS_CONSENSUS=hwq」 启用。最小安装无需配置。

【5.3 BS-Roformer / Demucs（人声分离）】

	1. BS-Roformer 权重：「init\models\sep\roformer\weights\model_bs_roformer_ep_317_sdr_12.9755_fp16.ckpt」（约 305MB）
	2. 代码目录：「init\models\sep\roformer\bsroformer\」
	3. 缺失时 KoeSub 会跳过 BS 分离或改用原音轨，不阻断识别。
	4. Demucs 可选：「env\Scripts\python.exe -m pip install demucs」（旧版 「full.py」 与 「--sep」 用）。

【5.4 Qwen3-ForcedAligner 0.6B（歌词强制对齐）】

	1. 下载：https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B
	2. 放到：「init\models\align\Qwen3-ForcedAligner-0.6B\」（整仓库放入）

【5.5 旧版/其他识别与翻译】

	1. TransWithAI（TW）：https://github.com/TransWithAI/Faster-Whisper-TransWithAI-ChickenRice ，按原仓库说明放到 「init\models\asr\02_Whisper系\tw\」（含 「infer.exe」）
	2. kotoba-whisper：https://huggingface.co/kotoba-tech/kotoba-whisper-v2.0 （CT2 版本放到 「asr\02_Whisper系\kotoba-v2.0-ct2\」）
	3. GalTransl v4 4B：在 https://huggingface.co/SakuraLLM 查找 GGUF，重命名为 「Galtransl-v4-4B-2601【2026-01-28】.gguf」 放到 「init\models\mt\」（对应键 「gal4vk」 / 「gal4」）
	4. Qwen3-VL 8B：在 Hugging Face 搜索 「Qwen3-VL-8B-Instruct-GGUF」，选 Q4_K_M，重命名为 「Qwen3VL-8B-Instruct-Q4_K_M.gguf」 放到 「init\models\mt\」（键 「qwen3vl8bvk」）

	可选模型文件名如与 「sub.py」 候选列表不一致：重命名为上面列出的名字，或修改 「sub.py」 中 「MT_MODELS」 的候选路径，或直接在 「config.json」 选择已存在的键。

【6. 下载后检查（只读，不下载）】

	env\Scripts\python.exe scripts\check_models.py
	env\Scripts\python.exe scripts\check_models.py --all

输出会逐项列出 「OK」 / 「MISSING」、期望路径和去本文哪一节下载。退出码 0 表示齐全，1 表示有缺失。

【7. 文件命名规则速查】

	1. 「config.json」 里 「translate_model」：「gal37vk」 / 「gal37」；「init/models/mt/」 下需要的文件名：「Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf」
	2. 「config.json」 里 「translate_model」：「galvk」 / 「gal」；「init/models/mt/」 下需要的文件名：「GalTransl-7B-v2.6-Q6_K.gguf」
	3. 「config.json」 里 「translate_model」：「gal4vk」 / 「gal4」；「init/models/mt/」 下需要的文件名：「Galtransl-v4-4B-2601【2026-01-28】.gguf」
	4. 「config.json」 里 「translate_model」：「hymt7」；「init/models/mt/」 下需要的文件名：「Hy-MT3-7B-Q4_K_M.gguf」
	5. 「config.json」 里 「translate_model」：「hymt」；「init/models/mt/」 下需要的文件名：「Hy-MT3-30B-A3B-IQ2.gguf」
	6. 「config.json」 里 「translate_model」：「qwen3vl8bvk」；「init/models/mt/」 下需要的文件名：「Qwen3VL-8B-Instruct-Q4_K_M.gguf」

【8. 改默认模型 / 模型路径：只改根目录 「config.json」】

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
	  },
	  "ocr": {
	    "engine": "flowocr",
	    "recognizer": "PaddlePaddle PP-OCRv6",
	    "wrap_chars": 30
	  }
	}

	1. 【模型路径双模式】：「paths.mode = "auto"」（默认）自动使用本项目 「init\models\」 与 「init\flowocr_runtime\」；「paths.mode = "manual"」 时把你的 「init\models」 完整路径填进 「paths.models_dir」（也支持相对项目根路径），「paths.flowocr_runtime」 填已有的 「init\flowocr_runtime」（留空则找 「models_dir」 同级的 「flowocr_runtime」）。Python 源码不写死盘符，绝对路径只放在本机 「config.json」；也可用环境变量 「KOESUB_PATHS_MODE」 / 「KOESUB_MODELS_DIR」 / 「KOESUB_FLOWOCR_RUNTIME」 临时覆盖。改完运行 「scripts\check_models.py --all」 查看生效目录。
	2. 改 「translate_model」：例如改成 「gal4vk」（需已放好 「Galtransl-v4-4B-2601【2026-01-28】.gguf」），之后运行 【01–06、07、11、15、16、19–25 号和右键菜单】 都会用新默认模型；「17 号 BAT」 有自己的翻译模型选择菜单。
	3. 改 「asr_engine」：「cohere」 或 「moss」，影响批量/右键默认引擎（22–25 号仍以文件名/MOSS/C2 模式为准）。
	4. 改 「main_output_languages」 / 「batch_output_languages」：「bi」 简日、「bit」 繁日、「s」 仅简、「t」 仅繁、「ja」 仅日、「all」 全部、「sbi」 简日+仅简。
	5. 改 「formats」 / 「output_dir」 / 「batch」：默认输出格式、输出根目录、翻译批大小。
	6. 「translate_preset」 默认 「11」；不要随意改，除非了解 「sub.py」 里的预设定义。
	7. 命令行显式传 「--mt」、「--preset」 等仍会覆盖本文件（方便临时测试）。
	8. 模型文件本身的名字不在这里改；本文件只选“用哪个已放好的模型键”。本仓库【不会自动下载任何模型】；「init\models」 目录不随仓库分发，请按上文表格手动放置。依赖中已固定 「transformers==5.27.1」+「torch==2.6.0(cu124)」 以兼容 MOSS 模型。

【9. 许可提醒】

	1. 【Sakura-Galtransl / GalTransl：CC BY-NC-SA 4.0，禁止商用。】
	2. 【FlowOCR：GPL-3.0-or-later】（独立 venv 子进程调用；分发请保留许可与源码链接）。
	3. 【Hy-MT3 / Cohere 2.0 / PP-OCRv6：Apache-2.0。】
	4. 【MOSS / Qwen3 / 其他模型】：以各自模型卡为准。
	5. 完整列表见 NOTICE.md（../NOTICE.md）。
