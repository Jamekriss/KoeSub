# -*- coding: utf-8 -*-
"""KoeSub 多语言能力表：GUI/BAT/后端共用，只展示当前引擎真正支持的语言。

原则：
- 不把“模型不支持的语言”摆进下拉框，避免用户选完才报错；
- 未安装的语言包不展示（OCR/翻译模型按本机文件检测）；
- Whisper 支持 100 种语言（含自动检测）；Cohere C2 支持官方 14 种；MOSS 仅开放已验证的 4 种。
"""
from __future__ import annotations

import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"

# Whisper 100 语言：code -> 中文名
WHISPER_LANGS = {
    "af": "南非荷兰语", "am": "阿姆哈拉语", "ar": "阿拉伯语", "as": "阿萨姆语",
    "az": "阿塞拜疆语", "ba": "巴什基尔语", "be": "白俄罗斯语", "bg": "保加利亚语",
    "bn": "孟加拉语", "bo": "藏语", "br": "布列塔尼语", "bs": "波斯尼亚语",
    "ca": "加泰罗尼亚语", "cs": "捷克语", "cy": "威尔士语", "da": "丹麦语",
    "de": "德语", "el": "希腊语", "en": "英语", "es": "西班牙语",
    "et": "爱沙尼亚语", "eu": "巴斯克语", "fa": "波斯语", "fi": "芬兰语",
    "fo": "法罗语", "fr": "法语", "gl": "加利西亚语", "gu": "古吉拉特语",
    "ha": "豪萨语", "haw": "夏威夷语", "he": "希伯来语", "hi": "印地语",
    "hr": "克罗地亚语", "ht": "海地克里奥尔语", "hu": "匈牙利语", "hy": "亚美尼亚语",
    "id": "印度尼西亚语", "is": "冰岛语", "it": "意大利语", "ja": "日语",
    "jw": "爪哇语", "ka": "格鲁吉亚语", "kk": "哈萨克语", "km": "高棉语",
    "kn": "卡纳达语", "ko": "韩语", "la": "拉丁语", "lb": "卢森堡语",
    "ln": "林加拉语", "lo": "老挝语", "lt": "立陶宛语", "lv": "拉脱维亚语",
    "mg": "马尔加什语", "mi": "毛利语", "mk": "马其顿语", "ml": "马拉雅拉姆语",
    "mn": "蒙古语", "mr": "马拉地语", "ms": "马来语", "mt": "马耳他语",
    "my": "缅甸语", "ne": "尼泊尔语", "nl": "荷兰语", "nn": "新挪威语",
    "no": "挪威语", "oc": "奥克语", "pa": "旁遮普语", "pl": "波兰语",
    "ps": "普什图语", "pt": "葡萄牙语", "ro": "罗马尼亚语", "ru": "俄语",
    "sa": "梵语", "sd": "信德语", "si": "僧伽罗语", "sk": "斯洛伐克语",
    "sl": "斯洛文尼亚语", "sn": "绍纳语", "so": "索马里语", "sq": "阿尔巴尼亚语",
    "sr": "塞尔维亚语", "su": "巽他语", "sv": "瑞典语", "sw": "斯瓦希里语",
    "ta": "泰米尔语", "te": "泰卢固语", "tg": "塔吉克语", "th": "泰语",
    "tk": "土库曼语", "tl": "他加禄语", "tr": "土耳其语", "tt": "鞑靼语",
    "uk": "乌克兰语", "ur": "乌尔都语", "uz": "乌兹别克语", "vi": "越南语",
    "yi": "意第绪语", "yo": "约鲁巴语", "zh": "中文", "yue": "粤语",
}

# Cohere Transcribe 2.0 官方 14 语言
COHERE_LANGS = ["ar", "de", "el", "en", "es", "fr", "it", "ja", "ko", "nl", "pl", "pt", "vi", "zh"]
# MOSS 0.9B：目前只开放实测/模型提示词覆盖的 4 种，避免冷门语种乱码
MOSS_LANGS = ["zh", "ja", "ko", "en"]

TARGETS = {
    "zh-Hans": "简体中文",
    "zh-Hant": "繁体中文",
    "ja": "日语",
    "ko": "韩语",
    "en": "英语",
    "fr": "法语",
    "de": "德语",
    "es": "西班牙语",
    "pt": "葡萄牙语",
    "it": "意大利语",
    "ru": "俄语",
    "ar": "阿拉伯语",
    "vi": "越南语",
    "th": "泰语",
    "id": "印度尼西亚语",
    "tr": "土耳其语",
    "nl": "荷兰语",
    "pl": "波兰语",
    "uk": "乌克兰语",
    "hi": "印地语",
}

LAYOUTS = {
    "src": "只要原文",
    "dst": "只要译文",
    "bi_src_top": "双语：原文在上，译文在下",
    "bi_dst_top": "双语：译文在上，原文在下",
}

OCR_PACKS = {
    # pack key 与 flow_ocr.py --lang 一致；zh 模型覆盖中日英等多语种
    "zh": {"label": "中文 / 日文 / 英文 / 多语种（PP-OCRv6）",
           "langs": ["zh", "ja", "en", "de", "fr", "es", "pt", "it", "tr", "id"]},
    "ko": {"label": "韩语（PP-OCRv5 韩语专用）", "langs": ["ko"]},
    "ru": {"label": "俄语（PP-OCRv5 俄语专用）", "langs": ["ru"]},
    "th": {"label": "泰语（PP-OCRv5 泰语专用）", "langs": ["th"]},
}
OCR_MODEL_DIRS = {
    "zh": MODELS / "flowocr_runtime" / "models" / "PP-OCRv6_medium_rec_onnx",
    "ko": MODELS / "flowocr_runtime" / "models" / "korean_PP-OCRv5_mobile_rec_onnx",
    "ru": MODELS / "flowocr_runtime" / "models" / "eslav_PP-OCRv5_mobile_rec_onnx",
    "th": MODELS / "flowocr_runtime" / "models" / "th_PP-OCRv5_mobile_rec_onnx",
}
# 兼容 runtime 实际位置（KoeSub 可能是独立目录或链接到 SubAuto）
_ALT_FLOWOCR_MODELS = HERE / "flowocr_runtime" / "models"


def _ocr_pack_exists(pack: str) -> bool:
    for base in (OCR_MODEL_DIRS[pack], _ALT_FLOWOCR_MODELS / OCR_MODEL_DIRS[pack].name):
        try:
            if base.is_dir() and any(base.iterdir()):
                return True
        except Exception:
            pass
    return False


def ocr_packs_installed() -> list[str]:
    out = []
    for k in ("zh", "ko", "ru", "th"):
        if _ocr_pack_exists(k):
            out.append(k)
    return out


def asr_langs(engine: str) -> list[str]:
    """返回引擎支持的源语言 code；'auto' 仅 Whisper 支持。"""
    eng = str(engine or "").lower()
    if eng in ("v3", "turbo"):
        return ["auto"] + list(WHISPER_LANGS.keys())
    if eng in ("c2", "cohere", "c2nano", "cohere-nano"):
        return list(COHERE_LANGS)
    if eng == "moss":
        return list(MOSS_LANGS)
    return ["auto"]


def lang_label(code: str) -> str:
    code = str(code or "")
    if code == "auto":
        return "自动检测"
    if code in TARGETS:
        return TARGETS[code]
    if code == "zh-Hans":
        return "简体中文"
    if code == "zh-Hant":
        return "繁体中文"
    if code in WHISPER_LANGS:
        return WHISPER_LANGS[code]
    return code


def asr_lang_label(code: str) -> str:
    if code == "auto":
        return "自动检测"
    if code == "zh":
        return "中文"
    if code in WHISPER_LANGS:
        return WHISPER_LANGS[code]
    return code


def target_label(code: str) -> str:
    if code == "zh-Hans":
        return "简体中文"
    if code == "zh-Hant":
        return "繁体中文"
    return TARGETS.get(code, code)


def layout_label(code: str) -> str:
    return LAYOUTS.get(code, code)


# 翻译模型 key -> 模型文件名前缀（忽略大小写；按本机 models/mt 下实际文件检测）
MT_MODEL_FILES = {
    "gal37vk": "sakura-galtransl-7b-v3.7",
    "gal4vk": "galtransl-v4-4b",
    "galvk": "galtransl-7b-v2.6",
    "hymt7": "hy-mt3-7b",
    "hymt": "hy-mt3-30b",
    "qwen3vl8bvk": "qwen3vl-8b",
}


def mt_models_for(src: str, dst: str) -> list[str]:
    """返回本机已安装的翻译模型 key（按固定顺序）；不因语言方向隐藏模型。"""
    mt_root = MODELS / "mt"
    try:
        names = [p.name.lower() for p in mt_root.glob("*.gguf") if p.is_file()]
    except Exception:
        names = []
    installed = []
    for key, prefix in MT_MODEL_FILES.items():
        if any(n.startswith(prefix) for n in names):
            installed.append(key)
    return installed


def validate_asr(engine: str, src: str) -> None:
    if src == "auto":
        if str(engine).lower() not in ("v3", "turbo"):
            raise SystemExit("该识别引擎不支持自动检测语言，请明确选择源语言（或改用 Whisper）。")
        return
    if src not in asr_langs(engine):
        raise SystemExit("识别引擎 %s 不支持源语言 %s，可选：%s" % (
            engine, src, ", ".join(asr_langs(engine))))


def validate_mt(mt: str, src: str, dst: str) -> None:
    if mt not in mt_models_for(src, dst):
        raise SystemExit("翻译模型 %s 未安装（当前可用：%s）" % (mt, ", ".join(mt_models_for(src, dst)) or "无"))