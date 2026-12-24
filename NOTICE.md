【使用范围与免责声明】

1. KoeSub 仅用于个人学习、技术研究、日语学习和字幕制作辅助，不提供任何影视资源、模型权重、破解能力或侵权内容。

2. 严禁将本项目用于商业盈利、付费服务、售卖、盗版传播、侵权转载、规避版权保护或任何违法违规用途。

3. 使用者必须自行确认对处理的视频、音频、字幕、图片及模型拥有合法权利；因使用或滥用本项目产生的版权、内容与法律责任由使用者自行承担。

4. 本仓库的 Bangumi 动漫标题与角色索引来自公开动漫资料整理，其中可能包含 Bangumi 数据库本身收录的各类作品条目；这些条目是通用资料索引，不代表项目作者的测试记录。

5. 成人向通用风格与固定译法研究预设隔离在 init/vocab/style/.research 隐藏目录，默认不加载，只在显式指定成人域时启用，并与表番词库、风格、术语严格分离；禁止向未成年人传播或用于非法用途。

6. 本项目按“现状”提供，不保证识别与翻译结果完全正确，不构成任何专业或法律建议。

【第三方组件与模型许可说明】

KoeSub 的项目代码采用 MIT License（见 「LICENSE」）。本仓库【不包含】模型权重、二进制运行时或第三方源码；它们通过官方渠道单独下载，并遵循各自许可。请在下载和使用前阅读对应模型卡与仓库协议。

本仓库随附的 「init/vocab/」 词库/术语库/翻译记忆来自项目作者对公开字幕与公开番剧资料（Bangumi、Wikipedia、萌娘百科等）的整理与校验，仅用于提升字幕识别与翻译一致性；如涉及第三方资料，请遵循原资料许可并自行确认使用范围。

	1. 组件：MOSS-Transcribe-Diarize 0.9B；用途：日语语音识别主力；许可：以模型卡为准；来源：https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize
	2. 组件：Cohere Transcribe 2.0；用途：语音识别（C2 管线）；许可：Apache-2.0；来源：https://huggingface.co/CohereLabs/cohere-transcribe-2.0
	3. 组件：faster-whisper / Whisper large-v3；用途：分句导引 / 第二意见 / 备用识别；许可：MIT（代码）；模型以模型卡为准；来源：https://github.com/SYSTRAN/faster-whisper · https://huggingface.co/Systran/faster-whisper-large-v3
	4. 组件：TransWithAI ChickenRice；用途：日语语音识别（TW 管线）；许可：以原仓库为准；来源：https://github.com/TransWithAI/Faster-Whisper-TransWithAI-ChickenRice
	5. 组件：Haas-ASR（Haas-ja-v1.0）；用途：可选第二意见；许可：以原仓库为准；来源：https://github.com/third-intelligence/Haas-ASR
	6. 组件：CrispASR；用途：运行 Haas GGUF 的推理器；许可：以原仓库为准；来源：https://github.com/CrispStrobe/CrispASR
	7. 组件：FlowOCR 1.2.0；用途：屏幕字 OCR 运行时；许可：【GPL-3.0-or-later】；来源：https://github.com/caca2331/FlowOCR
	8. 组件：PaddleOCR PP-OCRv6 ONNX；用途：OCR 检测/识别模型；许可：Apache-2.0；来源：https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_det_onnx · https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx
	9. 组件：Sakura-Galtransl-7B-v3.7；用途：日译中翻译；许可：【CC BY-NC-SA 4.0（禁止商用）】；来源：https://huggingface.co/SakuraLLM/Sakura-GalTransl-7B-v3.7
	10. 组件：GalTransl-7B-v2.6；用途：日译中翻译；许可：【CC BY-NC-SA 4.0（禁止商用）】；来源：https://huggingface.co/SakuraLLM/GalTransl-7B-v2.6
	11. 组件：GalTransl v4 4B；用途：日译中翻译；许可：以模型卡为准；来源：https://huggingface.co/SakuraLLM
	12. 组件：Hy-MT3-7B / 30B-A3B；用途：多语翻译；许可：Apache-2.0；来源：https://huggingface.co/tencent/Hy-MT3-7B-GGUF
	13. 组件：Qwen3-ASR / Qwen3-ForcedAligner / Qwen3-VL；用途：可选识别、强制对齐、翻译；许可：以模型卡为准；来源：https://huggingface.co/Qwen
	14. 组件：llama.cpp；用途：GGUF 推理运行时；许可：MIT；来源：https://github.com/ggml-org/llama.cpp
	15. 组件：FFmpeg；用途：音视频处理；许可：按其构建版本（LGPL/GPL）；来源：https://ffmpeg.org / https://www.gyan.dev/ffmpeg/builds/
	16. 组件：OpenCC；用途：简繁转换；许可：Apache-2.0；来源：https://github.com/BYVoid/OpenCC
	17. 组件：BS-Roformer / Demucs（可选）；用途：人声分离；许可：以原项目为准；来源：见 docs/MODELS.md

【合规提示】

1. 【FlowOCR 为 GPL-3.0-or-later】：KoeSub 只通过独立虚拟环境/独立进程调用 FlowOCR，不复制、不静态链接其源码；如你修改 FlowOCR 或将其内嵌分发，请遵循 GPL 要求。
2. 【Sakura / GalTransl 模型为非商用许可】：如用于商业用途，请更换为 Apache-2.0 的 Hy-MT3 或自行确认授权。
3. 请只处理你有权处理的视频和字幕，遵守当地法律与平台规则。
