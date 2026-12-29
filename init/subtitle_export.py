# -*- coding: utf-8 -*-
"""OCR/ASR 相关字幕的最终分类落盘（用户媒体库规范）。

视频 `1.mp4` 同目录下输出（目录名包含项目名 + 识别模型 + 翻译模型，便于区分）：
  KoeSub AI翻译[百度飞桨PP-OCRv6识别+MOSS-Transcribe-Diarize-0.9B识别+Sakura-Galtransl-7B-v3.7-VK翻译][SRT]\简体\1.srt
  ...\繁体\1.srt
  ...\简日双语\1.srt
  ...\繁日双语\1.srt
  ... 同模型链 [ASS]：简体/繁体/简日双语/繁日双语\1.ass
同时在视频同目录复制一份简体 ASS 为 `1.ass`，播放器打开视频即可直接加载。

约定：
- 单轨模式（OCR+语音融合、单独屏幕字 OCR）：四类都从同一条中文主字幕 + 日文原句派生。
- 双轨模式（OCR+MOSS/C2 双轨对比）：
    * ASS 简体/繁体 = 双轨对比本体（最多 4 行：顶部 ASR 日文/中文用原有 DefaultTop/Default，底部 OCR 日文/中文用原有 Default2/Default1；OCR 中文沿用全局粉色 Default1，OCR 超30字换行）；
    * SRT 及 简日双语/繁日双语 = 以 Default 语音轨为主的标准单轨（日文+中文双语时中/日各一行）；
    * OCR 独立轨仍保存在工作输出目录的 .ocr.zh.srt / .ocr.ja.srt 里。
- 只有 ASR 的“全部语言”（--mo 6 / all）才走分类目录；单选简体/繁体/简日/繁日/日语时保持视频同目录 flat 同名输出。
- 简繁统一：简体先 t2s，繁体再 s2tw（台湾正体）；没有 opencc 时繁体退回简体，不报错。
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

try:
    from out_ts import file_suffix as _out_file_suffix, folder_suffix as _out_folder_suffix
except Exception:
    try:
        from .out_ts import file_suffix as _out_file_suffix, folder_suffix as _out_folder_suffix
    except Exception:
        def _out_file_suffix(): return ""
        def _out_folder_suffix(): return ""


def _ts_file_suffix() -> str:
    try:
        return str(_out_file_suffix() or "")
    except Exception:
        return ""


def _ts_folder_suffix() -> str:
    try:
        return str(_out_folder_suffix() or "")
    except Exception:
        return ""


PROJECT_NAME = "KoeSub AI翻译"
CATEGORIES = ("简体", "繁体", "简日双语", "繁日双语")

OCR_MODEL_LABEL = "百度飞桨PP-OCRv6"
ASR_MODEL_LABELS = {
    "moss": "MOSS-Transcribe-Diarize-0.9B",
    "cohere": "Cohere-Transcribe-2.0",
    "tw": "TransWithAI",
}
MT_MODEL_LABELS = {
    "gal37vk": "Sakura-Galtransl-7B-v3.7-VK",
    "gal37": "Sakura-Galtransl-7B-v3.7",
    "galvk": "GalTransl-7B-v2.6-VK",
    "gal": "GalTransl-7B-v2.6",
    "gal4vk": "GalTransl-v4-4B-VK",
    "gal4": "GalTransl-v4-4B",
    "hymt7": "Hy-MT3-7B",
    "hymt": "Hy-MT3-30B",
    "qwen3vl8bvk": "Qwen3-VL-8B-Instruct-Q4",
    "qwen3vl8b": "Qwen3-VL-8B-Instruct-Q4",
}

# 双轨对比沿用用户原有样式（全局模板 init/ass_global_styles.txt 优先，这里只是缺失时的兜底）。
# 布局：顶部 ASR 日文→中文用 DefaultTop / Default；底部 OCR 日文→中文用 Default2 / Default1。
# 不再自造 ASRJA/ASRZH/ASRZH_Top/OCRJA/pink；OCR 的粉色就是原 Default1。
DUAL_STYLE_BASE = [
    "Style: Default,方正准圆_GBK,63,&HFFFFFF,&H000000,&H000000,&H000000,1,0,0,0,100,100,1,0,1,1,1,2,10,10,20,1",
    "Style: Default1,方正准圆_GBK,63,&H00FFFFFF,&H00FFFFFF,&H008E4EFE,&H00000000,0,0,0,0,100,100,2,0,1,3,0,2,15,15,30,1",
    "Style: Default2,方正准圆_GBK,55,&HFFFFFF,&H000000,&H000000,&H000000,1,0,0,0,100,100,1,0,1,1,1,2,10,10,20,1",
    "Style: DefaultTop,方正准圆_GBK,63,&H00FFFFFF,&H00000000,&H00000000,&H00000000,-1,0,0,0,100,100,1,0,1,1,0,8,10,10,20,1",
]
# 兼容旧导入名（仅兜底展示，均为用户原样式）
DUAL_STYLE_DEFAULT = DUAL_STYLE_BASE[0]
DUAL_STYLE_DEFAULT1 = DUAL_STYLE_BASE[1]
DUAL_ASS_HEAD = """[Script Info]
Title: {title}
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{styles}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _dual_ass_styles() -> str:
    """读全局 ASS 模板，双轨直接沿用 Default/Default1/Default2/DefaultTop 原样式。"""
    try:
        from ass_style import merge_ass_styles
    except Exception:
        from .ass_style import merge_ass_styles  # type: ignore
    return "\n".join(merge_ass_styles(DUAL_STYLE_BASE))


def safe_folder_part(text: str) -> str:
    """清理 Windows 文件夹非法字符，保留模型名里的 + - . 等可读符号。"""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", str(text or ""))
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s or "未知模型"


def mt_label(key: str) -> str:
    k = str(key or "").strip().lower()
    return MT_MODEL_LABELS.get(k, str(key or "GalTransl").strip() or "GalTransl")


def make_model_tag(ocr: str = "", asr: str = "", mt: str = "") -> str:
    """生成目录中的模型链文本，例如：
    百度飞桨PP-OCRv6识别+Cohere-Transcribe-2.0识别+Sakura-Galtransl-7B-v3.7-VK翻译
    """
    parts = []
    if ocr:
        o = str(ocr).strip()
        parts.append(o if o.endswith("识别") else f"{o}识别")
    if asr:
        a = str(asr).strip()
        parts.append(a if a.endswith("识别") else f"{a}识别")
    if mt:
        m = str(mt).strip()
        parts.append(m if m.endswith("翻译") else f"{m}翻译")
    return safe_folder_part("+".join(parts)) if parts else ""


def _project_prefix(model_tag: str = "") -> str:
    tag = safe_folder_part(model_tag) if str(model_tag or "").strip() else ""
    return f"{PROJECT_NAME}[{tag}]" if tag else PROJECT_NAME


def catalog_root_name(fmt: str, model_tag: str = "") -> str:
    return f"{_project_prefix(model_tag)}[{str(fmt).upper()}]{_ts_folder_suffix()}"


def wrap_ass_line(text: str, max_len: int = 30) -> str:
    """按用户给出的 PS1 规则，每 max_len 字插入 \\N；保护 {...} 标签，清理首尾/连续 \\N。"""
    s = str(text or "").replace("\r", "").replace("\n", "\\N")
    s = re.sub(r"(?:\\N)+", lambda _m: "\\N", s).strip()
    if not s or max_len is None or int(max_len) <= 0:
        return s.strip()
    max_len = int(max_len)
    out = []
    for seg in s.split("\\N"):
        seg = seg.strip()
        if not seg:
            continue
        tokens = re.findall(r"\{[^}]*\}|.", seg)
        line, visible = "", 0
        for tok in tokens:
            if tok.startswith("{") and tok.endswith("}"):
                line += tok
                continue
            if visible >= max_len:
                out.append(line.rstrip())
                line, visible = "", 0
            line += tok
            visible += 1
        if line.strip():
            out.append(line.rstrip())
    return "\\N".join(x for x in out if x.strip())


def write_dual_ass(asr_zh, ocr_zh, path: Path, title: str, ocr_max_len: int = 30,
                   asr_ja=None, ocr_ja=None, layout: str = "bi"):
    """写双轨对比 ASS（全部沿用用户原有样式）。

    样式映射（不新增样式名）：
      - ASR 日文：DefaultTop（顶部，原样式 Alignment=8）
      - ASR 中文：Default + 行内 {\\an8}（字体/颜色/描边保持原 Default，仅顶部对齐）
      - OCR 日文：Default2（底部，原样式）
      - OCR 中文：Default1（底部，用户原有粉色/描边样式，原样不动）

    layout:
      - "bi"（默认）：每轨日文在上、中文在下，共最多 4 行：
          顶部 ASR 日文 → ASR 中文，底部 OCR 日文 → OCR 中文（Default1）。
      - "zh"：中文对照 2 行；顶部 ASR 中文（Default+\\an8），底部 OCR 中文（Default1）。
      - "zh_bottom"：中文对照（底部）2 行；ASR 中文用 Default、OCR 中文用 Default1，
          两条都贴底部；若同一时间重叠，Default 临时抬高到 Default1 上方避免叠字。
      - "source"：只写原文 2 行；顶部 ASR 日文（DefaultTop），底部 OCR 日文（Default2）。
    OCR 行超过 ocr_max_len 自动插入 \\N；ASR 行保持原样。
    """
    import sub as S
    layout = str(layout or "bi").strip().lower()
    if layout not in ("bi", "zh", "zh_bottom", "source"):
        layout = "bi"
    asr_ja = list(asr_ja) if asr_ja is not None else []
    ocr_ja = list(ocr_ja) if ocr_ja is not None else []
    asr_zh = list(asr_zh or [])
    ocr_zh = list(ocr_zh or [])
    TOP_ALIGN = "{\\an8}"

    def _txt(seg, wrap=False):
        t = wrap_ass_line(seg.get("text", ""), max_len=ocr_max_len) if wrap else str(seg.get("text", ""))
        t = S._ass_escape(t)
        nlines = max(1, len(t.split("\\N")))
        return t, nlines

    def _add(events, seg, layer, style, wrap=False, margin_v: int = 0, top_align: bool = False):
        txt, nlines = _txt(seg, wrap=wrap)
        if not txt.strip():
            return 0
        if top_align:
            txt = TOP_ALIGN + txt
        events.append((float(seg.get("start", 0)), float(seg.get("end", 0)), layer, style,
                       txt, int(margin_v or 0)))
        return nlines

    events = []
    if layout == "zh":
        for s in asr_zh:
            _add(events, s, 0, "Default", top_align=True)
        for s in ocr_zh:
            _add(events, s, 1, "Default1", wrap=True)
    elif layout == "zh_bottom":
        # 用户原有 BAT 风格：Default=ASR 翻译、Default1=OCR 翻译，两条都放底部。
        # 先算出 OCR 每句的折行数；ASR 与 OCR 时间重叠时，把 ASR 抬到 OCR 上方（仍在底部区域）。
        ocr_blocks = []
        for s in ocr_zh:
            t, n = _txt(s, wrap=True)
            if t.strip():
                ocr_blocks.append((float(s.get("start", 0)), float(s.get("end", 0)), n))
            _add(events, s, 1, "Default1", wrap=True)
        for s in asr_zh:
            a_s, a_e = float(s.get("start", 0)), float(s.get("end", 0))
            overlap_heights = [n for o_s, o_e, n in ocr_blocks if a_s < o_e and o_s < a_e]
            mv = (30 + max(overlap_heights) * 78 + 12) if overlap_heights else 20
            _add(events, s, 0, "Default", margin_v=mv)
    elif layout == "source":
        for s in (asr_ja or asr_zh):
            _add(events, s, 0, "DefaultTop")
        for s in (ocr_ja or ocr_zh):
            _add(events, s, 1, "Default2", wrap=True)
    else:  # bi：四行（缺哪轨就少哪行）；按下方实际折行数动态抬高上方样式，避免长行重叠
        asr_ja_lines = {}
        for s in asr_ja:
            n = _add(events, s, 0, "DefaultTop")
            if n:
                asr_ja_lines[(float(s.get("start", 0)), float(s.get("end", 0)))] = n
        for s in asr_zh:
            key = (float(s.get("start", 0)), float(s.get("end", 0)))
            n_j = asr_ja_lines.get(key, 0)
            mv = (20 + n_j * 78 + 8) if n_j else 20
            _add(events, s, 1, "Default", margin_v=mv, top_align=True)
        ocr_zh_lines = {}
        for s in ocr_zh:
            t, n = _txt(s, wrap=True)
            if t.strip():
                key = (float(s.get("start", 0)), float(s.get("end", 0)))
                ocr_zh_lines[key] = n
            _add(events, s, 3, "Default1", wrap=True)
        for s in ocr_ja:
            key = (float(s.get("start", 0)), float(s.get("end", 0)))
            n_zh = ocr_zh_lines.get(key, 0)
            mv = (30 + n_zh * 78 + 12) if n_zh else 30
            _add(events, s, 2, "Default2", wrap=True, margin_v=mv)

    events.sort(key=lambda x: (x[0], x[2], x[1]))
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(DUAL_ASS_HEAD.format(title=title, styles=_dual_ass_styles()))
        for st, en, layer, style, txt, mv in events:
            f.write(f"Dialogue: {layer},{S.ts_ass(st)},{S.ts_ass(en)},{style},,0,0,{mv},,{txt}\n")
    return len(events)


def _opencc_pair():
    try:
        import opencc
        try:
            c_s2tw = opencc.OpenCC("s2tw")
        except Exception:
            c_s2tw = opencc.OpenCC("s2t")
        return opencc.OpenCC("t2s"), c_s2tw
    except Exception:
        return None, None


def make_simp(segs):
    """返回简体副本（不改原列表）。"""
    t2s, _ = _opencc_pair()
    out = []
    for s in segs:
        d = dict(s)
        if t2s is not None:
            d["text"] = t2s.convert(str(d.get("text") or ""))
        out.append(d)
    return out


def make_trad(segs):
    """返回繁体（台湾正体）副本（不改原列表）。"""
    t2s, s2tw = _opencc_pair()
    out = []
    for s in segs:
        d = dict(s)
        txt = str(d.get("text") or "")
        if t2s is not None:
            txt = t2s.convert(txt)
        if s2tw is not None:
            txt = s2tw.convert(txt)
        d["text"] = txt
        out.append(d)
    return out


def category_paths(video, model_tag: str = ""):
    """返回用户规范下 8 个最终字幕文件路径（目录带项目名+模型链+格式）。"""
    video = Path(video).expanduser().resolve()
    stem = video.stem + _ts_file_suffix()
    base = video.parent
    paths = {}
    for fmt, ext in (("SRT", ".srt"), ("ASS", ".ass")):
        root = base / catalog_root_name(fmt, model_tag)
        for cat in CATEGORIES:
            paths[(fmt, cat)] = root / cat / f"{stem}{ext}"
    return paths


def _mkdirs(paths):
    for p in paths.values():
        p.parent.mkdir(parents=True, exist_ok=True)


def copy_simplified_ass(video, paths=None, model_tag: str = "", log_fn=None, category: str = "简体"):
    """把分类目录里的 ASS（默认简体）复制到视频同目录 `<视频名>.ass`，方便直接挂载观看。"""
    video = Path(video).expanduser().resolve()
    if paths is None:
        paths = category_paths(video, model_tag=model_tag)
    src = paths[("ASS", category)]
    dst = video.parent / f"{video.stem}{_ts_file_suffix()}.ass"
    if not src.exists():
        if log_fn:
            log_fn(f"[分类输出] 未找到简体 ASS，跳过视频旁副本：{src}")
        return None
    try:
        shutil.copyfile(src, dst)
        if log_fn:
            log_fn(f"[视频旁副本] {dst.name} ← {src}")
        return dst
    except Exception as e:
        if log_fn:
            log_fn(f"[视频旁副本] 复制失败：{e}")
        return None


def publish_single_track(video, zh_segs, ja_segs, log_fn=None, model_tag: str = "", cats=None, same_dir_cat=None):
    """OCR+语音融合 / 单独屏幕字 OCR：单条中文主字幕 + 日文原句 → 分类文件 + 视频旁 ASS。

    cats 为空时生成全部（简体/繁体/简日双语/繁日双语）；GUI『输出内容』可选只写中文或只写中日双语。"""
    import sub as S
    paths = category_paths(video, model_tag=model_tag)
    _mkdirs(paths)
    zh_s = make_simp(zh_segs)
    zh_t = make_trad(zh_s)
    want = set(cats) if cats else {"简体", "繁体", "简日双语", "繁日双语"}

    # 简体 / 繁体：纯中文
    if "简体" in want:
        S.write_srt(zh_s, paths[("SRT", "简体")])
        S.write_ass(zh_s, paths[("ASS", "简体")])
    if "繁体" in want:
        S.write_srt(zh_t, paths[("SRT", "繁体")])
        S.write_ass(zh_t, paths[("ASS", "繁体")])
    # 简日 / 繁日：中文 + 日文（ASS Default 中文 / JA 日文；SRT 日文在上、中文在下，沿用项目双语约定）
    if "简日双语" in want:
        S.write_srt(zh_s, paths[("SRT", "简日双语")], bilingual=ja_segs)
        S.write_ass(zh_s, paths[("ASS", "简日双语")], bilingual=ja_segs)
    if "繁日双语" in want:
        S.write_srt(zh_t, paths[("SRT", "繁日双语")], bilingual=ja_segs)
        S.write_ass(zh_t, paths[("ASS", "繁日双语")], bilingual=ja_segs)
    copy_cat = same_dir_cat or (("简体" if "简体" in want else None) or ("简日双语" if "简日双语" in want else None) or next(iter(want)))
    copy_simplified_ass(video, paths, log_fn=log_fn, category=copy_cat)
    if log_fn:
        root_name = _project_prefix(model_tag)
        log_fn(f"[分类输出] 已按分类目录写字幕（{root_name}[SRT]/[ASS] × 简体/繁体/简日双语/繁日双语）：")
        for cat in CATEGORIES:
            log_fn(f"  {paths[('SRT', cat)]}")
            log_fn(f"  {paths[('ASS', cat)]}")
    return paths


def publish_dual_track(video, asr_zh, ocr_zh, asr_ja, ocr_ja=None, ocr_max_len: int = 30,
                       layout: str = "bi", log_fn=None, model_tag: str = "", asr_model_tag: str = ""):
    """OCR+语音双轨对比：双轨 ASS 用 OCR+ASR 标签；纯 ASR 的 SRT/双语 ASS 用 ASR-only 标签。

    - model_tag：双轨 ASS 简体/繁体（ASR 顶部 DefaultTop/Default，OCR 底部 Default2/Default1）的模型链，包含 OCR+ASR+翻译
    - asr_model_tag：纯语音的 SRT / 简日繁日双语 ASS 的模型链，只包含 ASR+翻译（不写 OCR）
    - layout：bi=每轨日上中下最多 4 行；zh=中文对照 2 行（ASR 顶、OCR 底）；zh_bottom=中文对照（底部，Default=ASR、Default1=OCR）；source=原文 2 行
    """
    import sub as S
    dual_paths = category_paths(video, model_tag=model_tag)
    asr_paths = category_paths(video, model_tag=asr_model_tag) if asr_model_tag else dual_paths
    _mkdirs(dual_paths)
    _mkdirs(asr_paths)
    stem = Path(video).stem

    asr_s = make_simp(asr_zh)
    asr_t = make_trad(asr_s)
    ocr_s = make_simp(ocr_zh)
    ocr_t = make_trad(ocr_s)

    # 简体 / 繁体 ASS：双轨对比本体（ASR 顶部 / OCR 粉色底部）→ OCR+ASR 标签目录
    write_dual_ass(asr_s, ocr_s, dual_paths[("ASS", "简体")], title=stem, ocr_max_len=ocr_max_len,
                   asr_ja=asr_ja, ocr_ja=ocr_ja, layout=layout)
    write_dual_ass(asr_t, ocr_t, dual_paths[("ASS", "繁体")], title=stem, ocr_max_len=ocr_max_len,
                   asr_ja=asr_ja, ocr_ja=ocr_ja, layout=layout)

    # 简体 / 繁体 SRT：Default 语音轨中文 → ASR-only 标签目录
    S.write_srt(asr_s, asr_paths[("SRT", "简体")])
    S.write_srt(asr_t, asr_paths[("SRT", "繁体")])

    # 简日 / 繁日：Default 语音轨中文 + 日文 → ASR-only 标签目录
    S.write_srt(asr_s, asr_paths[("SRT", "简日双语")], bilingual=asr_ja)
    S.write_srt(asr_t, asr_paths[("SRT", "繁日双语")], bilingual=asr_ja)
    S.write_ass(asr_s, asr_paths[("ASS", "简日双语")], bilingual=asr_ja)
    S.write_ass(asr_t, asr_paths[("ASS", "繁日双语")], bilingual=asr_ja)
    copy_simplified_ass(video, dual_paths, log_fn=log_fn)

    if log_fn:
        log_fn(f"[分类输出] 双轨文件已按分类目录写字幕：")
        log_fn(f"  双轨 ASS（ASR 顶部 / OCR 粉色底部，layout={layout}）→ {_project_prefix(model_tag)}[ASS] 简体/繁体")
        for cat in ("简体", "繁体"):
            log_fn(f"    {dual_paths[('ASS', cat)]}")
        log_fn(f"  纯语音 SRT/双语 → {_project_prefix(asr_model_tag or model_tag)}[SRT]/[ASS] 简体/繁体/简日双语/繁日双语")
        for cat in CATEGORIES:
            log_fn(f"    {asr_paths[('SRT', cat)]}")
        for cat in ("简日双语", "繁日双语"):
            log_fn(f"    {asr_paths[('ASS', cat)]}")
        log_fn("  说明：双轨 ASS 简体/繁体=顶部 ASR、底部 OCR（粉色），每轨日文在上中文在下；SRT 与 ASR 双语文件以语音轨为主，归入 ASR 识别标签目录。")
    return asr_paths


def publish_asr_catalog(video, model_tag: str = "", formats=("srt", "ass"), log_fn=None):
    """ASR 全部语言（--mo 6）完成后，把视频目录中的平铺变体归入分类目录，并复制简体 ASS 到视频旁。

    依赖 full.py / full_moss.py / full_cohere.py 在 --flat --mo 6 下产出的文件名：
      简体：<stem>.<ext>（或 <stem>.zh.<ext>）
      繁体：<stem>.zh.繁.<ext>
      简日双语：<stem>.bilingual.<ext>
      繁日双语：<stem>.bilingual.繁.<ext>
      日语：<stem>.ja.<ext>
    """
    video = Path(video).expanduser().resolve()
    stem = video.stem + _ts_file_suffix()
    base = video.parent
    prefix = _project_prefix(model_tag)

    fmts = []
    for f in formats or []:
        k = str(f).strip().lower()
        if k == "all":
            for x in ("srt", "ass", "lrc"):
                if x not in fmts:
                    fmts.append(x)
        elif k in ("srt", "ass", "lrc") and k not in fmts:
            fmts.append(k)
    if not fmts:
        fmts = ["srt", "ass"]

    moved = []
    for fmt in fmts:
        ext = "." + fmt
        target_root = base / catalog_root_name(fmt, model_tag)
        src_map = {
            "简体": [base / f"{stem}{ext}", base / f"{stem}.zh{ext}"],
            "繁体": [base / f"{stem}.zh.繁{ext}"],
            "简日双语": [base / f"{stem}.bilingual{ext}"],
            "繁日双语": [base / f"{stem}.bilingual.繁{ext}"],
            "日语": [base / f"{stem}.ja{ext}"],
        }
        for cat, cands in src_map.items():
            src = next((p for p in cands if p.exists()), None)
            if src is None:
                continue
            dst = target_root / cat / f"{stem}{ext}"
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(str(src), str(dst))
            except OSError:
                shutil.move(str(src), str(dst))
            moved.append(dst)

    ass_zh = base / catalog_root_name("ASS", model_tag) / "简体" / f"{stem}.ass"
    dst_ass = None
    if ass_zh.exists():
        dst_ass = base / f"{stem}.ass"
        try:
            shutil.copyfile(ass_zh, dst_ass)
        except Exception as e:
            if log_fn:
                log_fn(f"[视频旁副本] 复制失败：{e}")
            dst_ass = None

    if log_fn:
        log_fn(f"[分类输出] ASR全语言已归入分类目录：{prefix}[SRT]/[ASS]" + ("/[LRC]" if "lrc" in fmts else ""))
        for src in moved:
            log_fn(f"  {src}")
        if dst_ass is not None:
            log_fn(f"[视频旁副本] {dst_ass.name} ← {ass_zh}")
        if not moved:
            log_fn("  （未发现可归类的字幕文件，请检查子进程输出）")
    return {"moved": moved, "root_ass": dst_ass}