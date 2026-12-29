# -*- coding: utf-8 -*-
"""屏幕字（galgame 对话框 / 人名 / 提示框）识别 + 翻译，带原片时间轴。

这是和「正片语音识别」并列的另一种场景：**画面上的字**，不靠音轨。
识别内核用 FlowOCR（PP-OCRv6，本地 ONNX），运行时和模型都放在本目录下，
不依赖外部那套 AI Tools Auto 的安装。

用法：
  python flow_ocr.py "视频.mp4"                       # 前 60 秒：识别 + 翻译
  python flow_ocr.py "视频.mp4" --start 90 --duration 60
  python flow_ocr.py "视频.mp4" --start 90 --end 150 --no-translate   # 只要日文
  python flow_ocr.py "视频.mp4" --mt all                              # 四款模型并排对比
  python flow_ocr.py "视频.mp4" --mt gal37vk,hymt7                    # 指定几款
  python flow_ocr.py "视频.mp4" --reuse --mt all                      # 不重识别，只重翻译
  python flow_ocr.py "视频.mp4" --device cpu --quality fast

产物（默认在 视频同目录\\屏幕字\\<片名>\\）：
  <名>.ja.srt        日文（原片时间轴）
  <名>.zh.srt        中文（第一款模型；多模型时另存 .zh.<模型>.srt）
  <名>.双语.ass      中文主字幕 + 日文小字，可直接挂视频看（多模型同样多份）
  <名>.csv           逐条起止/时长/日文/各模型译文，方便做对比表
  <名>-时轴核验.txt   逐条核验报告（起点前/后、终点前/后是否和画面对得上）
  <名>-raw/          FlowOCR 原始产物（观测、分轨、原位 ASS）

翻译完成后，最终字幕还会按媒体库分类规范额外写一份到视频同目录（subtitle_export.py）：
  KoeSub AI翻译[百度飞桨PP-OCRv6识别+翻译模型全名翻译][SRT]\\{简体,繁体,简日双语,繁日双语}\\<视频名>.srt
  ...同模型链[ASS]\\{简体,繁体,简日双语,繁日双语}\\<视频名>.ass
并把简体 ASS 复制到视频同目录 <视频名>.ass，方便直接挂载观看。
原有的「屏幕字\\<片名>\\」目录保持不变。
"""
from __future__ import annotations

import argparse
import csv
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
import settings as _st
RUNTIME = _st.flowocr_runtime()
FFMPEG_DIR = _st.model_path("runtime")

if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from ass_style import merge_ass_styles   # 全局 ASS 样式模板（init/ass_global_styles.txt）
from paths import start_run, work_dir, log_line   # 统一运行记录 / 临时文件规范
from subtitle_export import (
    publish_single_track, OCR_MODEL_LABEL, mt_label, make_model_tag,
)   # 最终分类字幕：KoeSub AI翻译[模型链][SRT]/[ASS]

# 可选：通过环境变量指向独立的 FlowOCR 发行版（默认使用 init/flowocr_runtime）
EXT_BIN = Path(os.environ["FLOWOCR_BIN"]) if os.environ.get("FLOWOCR_BIN") else None
EXT_DATA = Path(os.environ["FLOWOCR_DATA_ROOT"]) if os.environ.get("FLOWOCR_DATA_ROOT") else None

VIDEO_EXT = {".mp4", ".mkv", ".m4v", ".avi", ".mov", ".webm", ".flv", ".wmv", ".ts", ".m2ts"}

# 翻译模型：键名对应 init\sub.py 的 Translator(kind)
MT_LABEL = {
    "gal37vk": "Galtransl-7B-v3.7 VK",
    "gal37":   "Galtransl-7B-v3.7",
    "galvk":   "GalTransl-7B-v2.6 VK",
    "gal":     "GalTransl-7B-v2.6",
    "gal4vk":  "GalTransl-v4-4B VK",
    "gal4":    "GalTransl-v4-4B",
    "hymt7":   "Hy-MT3-7B",
    "hymt":    "Hy-MT3-30B",
}
# --mt all：四款并排跑。都走独立服务进程，每款跑完即关，显存不会叠加
MT_ALL = ["gal37vk", "galvk", "gal4vk", "hymt7"]


def parse_mt(spec: str) -> list[str]:
    s = (spec or "").strip()
    if not s or s.lower() in ("none", "off"):
        return []
    if s.lower() == "all":
        return list(MT_ALL)
    out = []
    for part in re.split(r"[,，;；\s]+", s):
        if part and part not in out:
            out.append(part)
    return out


# 命令行 -> 模块入口
ENTRY = {
    "ocr": "flowocr.extract.supervisor:main",
    "tracks": "flowocr.analyze.build_tracks:main",
    "export": "flowocr.output.export:main",
    "render": "flowocr.output.render:main",
    "timing": "flowocr.output.timing_check:main",
}


def _live_ts(x) -> str:
    try:
        ms = int(round(max(0.0, float(x)) * 1000.0))
    except Exception:
        ms = 0
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    ms %= 1000
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def log(msg: str = ""):
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        print(msg.encode("gbk", "replace").decode("gbk", "replace"), flush=True)
    log_line(msg)


def resolve_runtime():
    """返回 (python 解释器, 模型目录, 调用方式)。优先用搬进来的运行时。"""
    if (RUNTIME / "venv" / "Scripts" / "python.exe").exists():
        return (RUNTIME / "venv" / "Scripts" / "python.exe", RUNTIME / "models", "module")
    for base in (RUNTIME / "venv",):
        py = base / "bin" / "python"
        if py.exists():
            return (py, RUNTIME / "models", "module")
    env_bin = os.environ.get("FLOWOCR_BIN", "").strip()
    if env_bin:
        p = Path(env_bin)
        if (p / "flowocr-ocr.exe").exists():
            return (p / "flowocr-ocr.exe", None, "exe")
    if EXT_BIN is not None and (EXT_BIN / "flowocr-ocr.exe").exists():
        return (EXT_BIN / "flowocr-ocr.exe", EXT_DATA, "exe")
    raise SystemExit(
        "[错误] 找不到 FlowOCR 运行时：请运行 scripts\\setup_flowocr.bat 安装到 init\\flowocr_runtime，"
        "或设置环境变量 FLOWOCR_BIN / FLOWOCR_DATA_ROOT。"
    )


def command(rt, key: str, args: list[str]) -> list[str]:
    exe, _models, how = rt
    if how == "module":
        mod, fn = ENTRY[key].split(":")
        code = f"import sys;from {mod} import {fn} as m;sys.exit(m())"
        return [str(exe), "-c", code] + args
    # exe 模式：flowocr-ocr.exe / flowocr-tracks.exe ...
    name = {"ocr": "flowocr-ocr", "tracks": "flowocr-tracks", "export": "flowocr-export",
            "render": "flowocr-render", "timing": "flowocr-timing-check"}[key]
    fname = name + (".exe" if os.name == "nt" else "")
    return [str(exe.parent / fname)] + args


def build_env(rt, device: str) -> dict:
    exe, models, how = rt
    env = dict(os.environ)
    if models is not None:
        env["FLOWOCR_MODELS"] = str(models)
        env["FLOWOCR_DATA_ROOT"] = str(models.parent)
    env["PATH"] = os.pathsep.join([str(FFMPEG_DIR), str(exe.parent), env.get("PATH", "")])
    env["PYTHONIOENCODING"] = "utf-8:replace"
    # 子进程（FlowOCR / ffmpeg）的临时文件也收进本次运行目录的 _work，不散落到 %TEMP%
    _tmp = work_dir("flowocr_tmp")
    for _k in ("TMP", "TEMP", "TMPDIR"):
        env[_k] = _tmp
    # 资源保护：显式 CPU 时只用一半核
    if device == "cpu":
        half = max(2, (os.cpu_count() or 8) // 2)
        for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            env.setdefault(k, str(half))
    return env


EXTRA_REC_MODELS = {
    "ko": "korean_PP-OCRv5_mobile_rec_onnx",
    "ru": "eslav_PP-OCRv5_mobile_rec_onnx",
    "th": "th_PP-OCRv5_mobile_rec_onnx",
}


def ensure_ocr_models(models_dir, lang: str = "zh") -> None:
    """OCR 模型只允许用户手动下载；缺失时立即报错并给出下载地址，不触发任何自动下载。"""
    if not models_dir:
        return
    base = Path(models_dir)
    need = [
        ("PP-OCRv6_medium_det_onnx", "inference.onnx"),
        ("PP-OCRv6_medium_det_onnx", "inference.yml"),
        ("PP-OCRv6_medium_rec_onnx", "inference.onnx"),
        ("PP-OCRv6_medium_rec_onnx", "inference.yml"),
    ]
    if lang in EXTRA_REC_MODELS:
        need.append((EXTRA_REC_MODELS[lang], "inference.onnx"))
        need.append((EXTRA_REC_MODELS[lang], "inference.yml"))
    miss = [f"{sub}/{fn}" for sub, fn in need if not (base / sub / fn).is_file()]
    if not miss:
        return
    raise SystemExit(
        "[错误] 缺少 PP-OCRv6 ONNX 模型文件，KoeSub 不会自动下载：\n  "
        + "\n  ".join(f"{base / m}" for m in miss)
        + "\n请按 docs/MODELS.md「OCR 识别（屏幕字 / Galgame）」手动下载：\n"
        + "  https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_det_onnx\n"
        + "  https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx\n"
        + "把各自仓库里的 inference.onnx 与 inference.yml 放入以上对应目录后重试。"
    )


def ffmpeg_exe() -> str:
    for p in (FFMPEG_DIR / "ffmpeg.exe", FFMPEG_DIR / "ffmpeg"):
        if p.exists():
            return str(p)
    return shutil.which("ffmpeg") or "ffmpeg"


def probe_duration(video: str) -> float:
    out = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", video], capture_output=True,
                         text=True, encoding="utf-8", errors="replace").stderr
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", out)
    if not m:
        return 0.0
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def probe_size(video: str) -> tuple[int, int]:
    out = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", video], capture_output=True,
                         text=True, encoding="utf-8", errors="replace").stderr
    m = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", out)
    return (int(m.group(1)), int(m.group(2))) if m else (1920, 1080)


def run(cmd: list[str], env: dict, quiet=False) -> int:
    if not quiet:
        log("  $ " + " ".join(f'"{c}"' if " " in c else c for c in cmd[2 if len(cmd) > 2 and cmd[1] == "-c" else 1:]))
    t0 = time.time()
    p = subprocess.run(cmd, env=env, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        log(f"    -> 退出码 {p.returncode}，{time.time() - t0:.1f}s")
    return p.returncode


# ---------------- SRT ----------------

_SRT_TIME = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)")


def _sec(t) -> float:
    h, mi, s, ms = t
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / (1000 if len(ms) == 3 else 100)


def parse_srt(path: Path) -> list[dict]:
    if not path.exists():
        return []
    raw = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    cues = []
    for block in re.split(r"\n{2,}", raw.strip()):
        lines = [x for x in block.split("\n") if x.strip()]
        if len(lines) < 2:
            continue
        idx = 1 if re.fullmatch(r"\d+", lines[0].strip()) else 0
        m = _SRT_TIME.findall(lines[idx]) if idx < len(lines) else []
        if len(m) != 2:
            continue
        cues.append({"start": _sec(m[0]), "end": _sec(m[1]),
                     "text": " ".join(lines[idx + 1:]).strip(),
                     "lines": [x.strip() for x in lines[idx + 1:] if x.strip()]})
    cues.sort(key=lambda c: c["start"])
    for c in cues:
        c["_raw_lines"] = [x.strip() for x in c.get("lines") or [] if x.strip()]
        c["text"] = " ".join(c["lines"]).strip()
    return cues


def _wrap_quote(body: str) -> str:
    """给台词补成对引号：缺开补「，缺闭补」；已有引号不重复套。"""
    x = (body or "").strip()
    if not x:
        return x
    if not x.startswith(("「", "“", "『", '"')):
        x = "「" + x
    if not x.endswith(("」", "”", "』", '"')):
        x = x + "」"
    return x


def _merge_name_line(c: dict):
    """SRT 里人名单独一行时，收成「紫乃「台词」」；顺便去掉行间多余空格。"""
    ls = c.get("lines") or []
    if len(ls) >= 2:
        head = ls[0].strip()
        body = " ".join(ls[1:]).strip()
        if (len(head) <= 8 and not re.search(r"[。、，,.!！?？…「」“”『』]", head)
                and re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", head)):
            c["text"] = head + _wrap_quote(body)
            return
    c["text"] = " ".join(ls) if ls else c["text"]


def _has_cjk(s) -> bool:
    return bool(re.search(r"[\u3040-\u30ff\u3400-\u9fff]", s or ""))


def _has_kana(s) -> bool:
    return bool(re.search(r"[\u3040-\u30ff]", s or ""))


def _line_lang(text: str) -> str:
    """按假名判定一行 OCR 文字的语言：含平假名 / 片假名 → 日文；不含假名但有汉字 → 中文；其它 → ""。

    依据：中文行不会出现平假名 / 片假名；日文行哪怕夹着汉字（甚至繁体字、只有一两个假名）也一定带假名。"""
    t = (text or "").strip()
    if not t:
        return ""
    if _has_kana(t):
        return "ja"
    if re.search(r"[\u3400-\u9fff]", t):
        return "zh"
    return ""


# 中文句子高频虚词/特征字（简繁都收）。日文汉字人名/职员表（如 小池竜暉、須賀達郎）通常一个都不含，
# 用于“顶部日文+底部中文”模式下把底部中文行与底部日文汉字署名区分开。
_ZH_HINT_RE = re.compile(
    r"[的了吗嘛呢吧啊呀哦啦这這那哪谁誰们們你我他她它是还没沒不就都也还還很太把被让讓给給"
    r"和与與到从從对對为為说說看想要会會能可别別再又只才已经經過着著得地怎么麼什么什麼"
    r"将將但卻因所以而且或者如果虽然雖无無有在去来來去说說話时時後后里裡上下来來出进進]"
)


def split_bilingual_cues(cues: list[dict], log=print):
    """把「日文行 + 中文行」上下排列的双语硬字幕拆成两条独立字幕（同一时间轴：日文一条、中文一条）。

    只有同一个 cue 里同时出现日文行（带假名）和中文行（纯汉字、无假名）时才拆；
    单语字幕（纯日文 / 纯中文）保持原样。返回 (cues, 拆分处数)。"""
    out, n_split = [], 0
    for c in cues:
        lines = [str(x).strip() for x in (c.get("_raw_lines") or c.get("lines") or []) if str(x).strip()]
        if len(lines) <= 1:
            d = dict(c)
            if d.get("lang") not in ("ja", "zh"):
                txt = d.get("text") or (lines[0] if lines else "")
                # 日语 OCR 里纯英文行（Hurray hurray / Play ball / show your sun）属于日文原文轨
                d["lang"] = _line_lang(txt) or ("ja" if re.search(r"[A-Za-z]", txt) else None)
            d.pop("_raw_lines", None)
            out.append(d)
            continue
        ja_lines, zh_lines = [], []
        last = None
        for ln in lines:
            k = _line_lang(ln)
            if not k and re.search(r"[A-Za-z]", ln):
                k = "ja"          # 纯英文歌词/夹英文行归到日文原文
            if k == "ja":
                ja_lines.append(ln); last = "ja"
            elif k == "zh":
                zh_lines.append(ln); last = "zh"
            else:
                # 纯符号行（如单独一行的「」等）跟随上一行语言；开头就是符号则默认归日文
                if last == "zh":
                    zh_lines.append(ln)
                else:
                    ja_lines.append(ln)
        np = c.get("_np")
        if ja_lines and zh_lines:
            cj = dict(c); cj["lines"] = ja_lines; cj["text"] = " ".join(ja_lines); cj["lang"] = "ja"
            cj.pop("_raw_lines", None); _merge_name_line(cj)
            if np and not cj["text"].startswith(np):
                cj["text"] = np + _wrap_quote(cj["text"])
            cz = dict(c); cz.pop("_np", None); cz["lines"] = zh_lines
            cz["text"] = "\n".join(zh_lines) if len(zh_lines) > 1 else zh_lines[0]; cz["lang"] = "zh"
            cz.pop("_raw_lines", None)
            out.extend([cj, cz]); n_split += 1
        elif zh_lines:
            d = dict(c); d["lines"] = zh_lines
            d["text"] = "\n".join(zh_lines) if len(zh_lines) > 1 else zh_lines[0]; d["lang"] = "zh"
            d.pop("_raw_lines", None); out.append(d)
        else:
            d = dict(c); d["lines"] = ja_lines; d["text"] = " ".join(ja_lines); d["lang"] = "ja"
            d.pop("_raw_lines", None); _merge_name_line(d)
            if np and not d["text"].startswith(np):
                d["text"] = np + _wrap_quote(d["text"])
            out.append(d)
    if n_split:
        log("[双语] 检测到日文行 + 中文行双行硬字幕：按假名判定拆成独立字幕 %d 处（日文行、中文行各自成条，不再混在一起）" % n_split)
    return out, n_split


def _ev_box(e):
    b = e.get("box") or [0, 0, 0, 0]
    return ((float(b[0]) + float(b[2])) / 2, (float(b[1]) + float(b[3])) / 2,
            float(b[2]) - float(b[0]), float(b[3]) - float(b[1]))


def _median(vals):
    vals = sorted(vals)
    return vals[len(vals) // 2] if vals else 0.0


def filter_main_scene_ui(cues: list[dict], tracks_path: Path, log=print) -> list[dict]:
    """按主轨事件框与主字幕语言过滤场景里的 OSD/器材文字（如 VHS 的 AUTO REVERSE / REC / B）。
    只在主轨以中日文（CJK）字幕为主时启用；按几何（宽度、居中、所在字幕行）判断非 CJK 小字，
    不会动 CJK 字幕，所以顶部/底部/左右各位置的字幕仍保留。"""
    if not cues or not tracks_path.exists():
        return cues
    try:
        d = json.loads(tracks_path.read_text(encoding="utf-8"))
    except Exception:
        return cues
    mt = next((t for t in d.get("tracks", []) if t.get("kind") == "main"), None)
    tcs = (mt or {}).get("cues") or []
    evs = {e.get("id"): e for e in d.get("events", []) if isinstance(e, dict)}
    if not tcs:
        return cues
    all_evs = []
    for tc in tcs:
        for i in tc.get("events", []):
            e = evs.get(i)
            if e and (e.get("text") or "").strip():
                all_evs.append(e)
    cjk = [e for e in all_evs if _has_cjk(e.get("text", ""))]
    if len(all_evs) < 3 or len(cjk) < max(3, int(len(all_evs) * 0.35)):
        return cues
    mh = _median([_ev_box(e)[3] for e in cjk])
    mw = _median([_ev_box(e)[2] for e in cjk])
    mcx = _median([_ev_box(e)[0] for e in cjk])
    W = float((d.get("size") or [1920, 1080])[0] or 1920)
    # 主字幕行（按 CJK 行的 y 中心聚类）
    rows = []
    for e in sorted(cjk, key=lambda x: _ev_box(x)[1]):
        cy = _ev_box(e)[1]
        if rows and abs(cy - rows[-1][-1]) <= 0.55 * mh:
            rows[-1].append(cy)
        else:
            rows.append([cy])
    row_centers = [sum(r) / len(r) for r in rows if len(r) >= 2]
    if not row_centers:
        row_centers = [sum(r) / len(r) for r in rows]
    drop_all = []
    out = []
    for idx, c in enumerate(cues):
        tc = None
        if len(tcs) == len(cues):
            tc = tcs[idx]
        else:
            tc = min(tcs, key=lambda x: abs(x.get("t_start", 0) / 1e6 - float(c.get("start", 0))))
        # FlowOCR 会明确标出同一行里被重复检出的半句小框（如整行事件 244 同时带
        # hide/partial=[245]）。这些事件不能参与拼句，否则整行 + 半句会被拼成重复句。
        tc_hide = set(tc.get("hide") or []) | set(tc.get("partial") or [])
        ce = [evs[i] for i in (tc.get("events") or [])
              if i in evs and i not in tc_hide and (evs[i].get("text") or "").strip()]
        ce = _dedupe_ocr_events(ce)
        if not ce:
            out.append(c)
            continue
        has_cjk = any(_has_cjk(e.get("text", "")) for e in ce)
        keep, dropped = [], []
        for e in ce:
            tx = (e.get("text") or "").strip()
            if _has_cjk(tx):
                keep.append((tx, e))
                continue
            cx, cy, w, h = _ev_box(e)
            near_row = any(abs(cy - y) <= 0.55 * mh for y in row_centers)
            geom_ok = (w >= 0.45 * mw and abs(cx - mcx) <= 0.18 * W and near_row and len(tx) >= 3)
            if (not has_cjk) and geom_ok:
                keep.append((tx, e))
            else:
                dropped.append(tx)
        if dropped:
            drop_all.extend(dropped)
        if keep:
            kept_events = _dedupe_ocr_events([e for _, e in keep])
            # 同一轨 cue 里可能包含「先出现一行、随后又叠加另一行」的事件：
            # 例如 12:58.93 先只有下行「这样的话…」，13:02.4 上行「旧一些…」才出现，
            # 13:04.72 下行消失、上行单独留到 13:08.3。旧逻辑直接取所有事件拼成一条
            # 并从最早开始时间一直放到最晚结束时间，导致 12:58 就多出上行文字，后面又重复一条。
            # 这里按事件起止边界切段：每段只包含该时刻真正在屏幕上的事件。
            bounds = sorted({round(float(e.get(k, 0)) / 1e6, 4)
                             for e in kept_events for k in ("t_start", "t_end")
                             if float(e.get(k, 0) or 0) > 0})
            segs = []
            for a, b in zip(bounds, bounds[1:]):
                if b - a < 0.04:
                    continue
                active = [e for e in kept_events
                          if float(e.get("t_start", 0)) / 1e6 <= a + 0.003
                          and float(e.get("t_end", 0)) / 1e6 >= b - 0.003]
                if not active:
                    continue
                row_lines, last_cy, last_h = [], None, None
                for e in _dedupe_ocr_events(active):
                    tx = str(e.get("text") or "").strip()
                    if not tx:
                        continue
                    bx = e.get("box") or [0, 0, 0, 0]
                    cy = (float(bx[1]) + float(bx[3])) / 2.0
                    hh = max(1.0, float(bx[3]) - float(bx[1]))
                    if row_lines and last_cy is not None and abs(cy - last_cy) <= max(4.0, 0.5 * min(hh, last_h or hh)):
                        row_lines[-1] = row_lines[-1] + " " + tx
                    else:
                        for ln in tx.splitlines():
                            if ln.strip():
                                row_lines.append(ln.strip())
                    last_cy, last_h = cy, hh
                if not row_lines:
                    continue
                segs.append((a, b, "\n".join(row_lines), row_lines, active))
            if not segs:
                continue
            for a, b, seg_text, seg_lines, active in segs:
                nc = dict(c)
                nc["start"], nc["end"] = a, b
                nc["text"] = seg_text
                nc["lines"] = list(seg_lines)
                nc["_raw_lines"] = list(seg_lines)
                nc["_ocr_events"] = active
                out.append(nc)
    if drop_all:
        log("[区域过滤] 去掉场景/OSD 非字幕文字 %d 处：%s" % (
            len(drop_all), " / ".join(dict.fromkeys(drop_all))[:160]))
    # 合并同一句被移动框拆出的重复 cue
    merged = []
    for c in out:
        if merged:
            pv = merged[-1]
            same = _norm(c.get("text", "")) == _norm(pv.get("text", ""))
            near = float(c.get("start", 0)) - float(pv.get("end", 0)) <= 0.35
            if same and near:
                pv["end"] = max(float(pv["end"]), float(c.get("end", 0)))
                if len(c.get("text", "")) > len(pv.get("text", "")):
                    pv["text"] = c["text"]
                    pv["lines"] = list(c.get("lines") or [c["text"]])
                    pv["_raw_lines"] = list(c.get("_raw_lines") or [c["text"]])
                    if c.get("_ocr_events"):
                        pv["_ocr_events"] = c["_ocr_events"]
                continue
        merged.append(c)
    return merged


def top_bottom_bilingual_cues(tracks_path: Path, log=print) -> list[dict]:
    """专用「顶部日文 + 底部中文」双语识别模式。

    直接从 OCR 全部事件按画面区域筛选，不受主轨/场景文字混入影响：
      - 顶部日文：含假名，位于画面上部（中心 y <= 38%H）、居中、宽度足够；
        且必须与底部中文在时间上重叠才保留（排除球衣名字、招牌、OP 职员表等误识别）。
      - 底部中文：无假名、含汉字，位于画面下部（中心 y >= 68%H）、居中、宽度足够。
    然后按每个事件自己的起止时间切段，保证某一行还没出现时不会被提前拼进字幕。"""
    if not tracks_path.exists():
        return []
    try:
        d = json.loads(tracks_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    W, H = (d.get("size") or [1920, 1080])[:2]
    W, H = float(W or 1920), float(H or 1080)
    ja_cands, zh_cands = [], []
    for e in d.get("events", []):
        tx = (e.get("text") or "").strip()
        bx = e.get("box") or []
        if not tx or len(bx) < 4:
            continue
        x0, y0, x1, y1 = [float(v) for v in bx[:4]]
        w, h = x1 - x0, y1 - y0
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        if w < 0.14 * W or abs(cx - W / 2.0) > 0.22 * W:
            continue
        t0 = float(e.get("t_start", 0) or 0) / 1e6
        t1 = float(e.get("t_end", 0) or 0) / 1e6
        if t1 <= t0:
            t1 = t0 + 0.05
        ee = dict(e, _t0=t0, _t1=t1)
        _en_phrase = bool(re.search(r"[A-Za-z]{2,}[^\nA-Za-z]+[A-Za-z]{2,}", tx))
        if cy <= 0.38 * H and len(tx) >= 2 and (_has_kana(tx) or _en_phrase):
            ja_cands.append(ee)
        elif _ZH_HINT_RE.search(tx) and re.search(r"[\u3400-\u9fff]", tx):
            if cy >= 0.68 * H:
                zh_cands.append(ee)

    def _overlap_dur(a, b):
        return min(a["_t1"], b["_t1"]) - max(a["_t0"], b["_t0"])

    def _event_rows(evs):
        rows = []
        for e in evs:
            for ln in str(e.get("text") or "").splitlines():
                ln = ln.strip()
                if ln and (not rows or _norm(ln) != _norm(rows[-1])):
                    rows.append(ln)
        return rows

    # 顶部日文逐条找与它重叠最久的底部中文进行配对；单独出现的顶部场景字全部丢弃
    pair_cues, used_zh, used_ja = [], set(), set()
    for je in ja_cands:
        best, best_ov = -1, 0.0
        for i, ze in enumerate(zh_cands):
            ov = _overlap_dur(je, ze)
            if ov > best_ov:
                best, best_ov = i, ov
        if best < 0 or best_ov < 0.10:
            continue
        ze = zh_cands[best]
        used_zh.add(best)
        used_ja.add(id(je))
        rows = _event_rows([je, ze])
        if not rows:
            continue
        pair_cues.append({"start": min(je["_t0"], ze["_t0"]),
                          "end": max(je["_t1"], ze["_t1"]),
                          "text": "\n".join(rows), "lines": list(rows), "_raw_lines": list(rows),
                          "_ocr_events": [je, ze]})
    # 顶部纯英文歌词（Hurray hurray / Play ball 等，没有对应中文或日文假名）也保留在日文原文轨
    for je in ja_cands:
        if id(je) in used_ja:
            continue
        tx = str(je.get("text") or "").strip()
        if _has_kana(tx):
            continue
        if not re.search(r"[A-Za-z]{2,}[^\nA-Za-z]+[A-Za-z]{2,}", tx):
            continue
        rows = _event_rows([je])
        if not rows:
            continue
        pair_cues.append({"start": je["_t0"], "end": je["_t1"],
                          "text": "\n".join(rows), "lines": list(rows), "_raw_lines": list(rows),
                          "_ocr_events": [je]})

    # 未配对日文的底部中文（含普通对话/OVA 那类两行先后变化的硬字幕）按事件边界切段，
    # 取每段中点真正活跃的事件，避免下一行还没出现就被拼进来。
    rest = [z for i, z in enumerate(zh_cands) if i not in used_zh]
    rest_cues = []
    if rest:
        bounds = sorted({round(t, 2) for e in rest for t in (e["_t0"], e["_t1"])})
        for a, b in zip(bounds, bounds[1:]):
            if b - a < 0.04:
                continue
            mid = (a + b) / 2.0
            active = [e for e in rest if e["_t0"] <= mid < e["_t1"]]
            if not active:
                continue
            active = _dedupe_ocr_events(active)
            rows, last_cy, last_h = [], None, None
            for e in active:
                tx = str(e.get("text") or "").strip()
                if not tx:
                    continue
                bx = e.get("box") or [0, 0, 0, 0]
                cy = (float(bx[1]) + float(bx[3])) / 2.0
                hh = max(1.0, float(bx[3]) - float(bx[1]))
                if rows and last_cy is not None and abs(cy - last_cy) <= max(4.0, 0.5 * min(hh, last_h or hh)):
                    rows[-1] = rows[-1] + " " + tx
                else:
                    for ln in tx.splitlines():
                        if ln.strip():
                            rows.append(ln.strip())
                last_cy, last_h = cy, hh
            if not rows:
                continue
            rest_cues.append({"start": a, "end": b, "text": "\n".join(rows),
                              "lines": list(rows), "_raw_lines": list(rows), "_ocr_events": active})

    out = sorted(pair_cues + rest_cues, key=lambda c: (c["start"], c["end"]))
    # 合并相邻同文本/子集碎片段（事件起止相差 0.1~0.4s 时会产生碎片）
    final = []
    for c in out:
        if final:
            pv = final[-1]
            p_lines = {_norm(x) for x in (pv.get("text") or "").splitlines() if _norm(x)}
            c_lines = {_norm(x) for x in (c.get("text") or "").splitlines() if _norm(x)}
            near = c["start"] - pv["end"] <= 0.20
            if near and p_lines and c_lines:
                if p_lines == c_lines:
                    pv["end"] = max(pv["end"], c["end"])
                    continue
                if p_lines <= c_lines:
                    pv["end"] = max(pv["end"], c["end"])
                    pv["text"], pv["lines"], pv["_raw_lines"] = c["text"], list(c["lines"]), list(c["_raw_lines"])
                    pv["_ocr_events"] = c.get("_ocr_events") or pv.get("_ocr_events")
                    continue
                if c_lines <= p_lines:
                    pv["end"] = max(pv["end"], c["end"])
                    continue
        final.append(c)
    log("[双语顶部] 识别顶部日文 %d 条、底部中文 %d 条，切分后 %d 条" % (len(ja_cands), len(zh_cands), len(final)))
    return final


def balance_ocr_quotes(cues: list[dict], log=print) -> list[dict]:
    """按 cue 平衡直角引号：OCR 漏掉行首/行尾引号时补上（每条字幕自洽）。"""
    n = 0
    for c in cues:
        t = (c.get("text") or "").strip()
        if not t:
            continue
        op, cl = t.count("「"), t.count("」")
        if op == cl:
            continue
        nt = t
        if op > cl:
            nt = t + "」" * (op - cl)
        else:
            nt = "「" * (cl - op) + t
        c["text"] = nt
        n += 1
    if n:
        log(f"[引号] 自动补齐 {n} 条漏掉的引号")
    return cues

def normalize_ocr_quotes(t: str) -> str:
    """OCR 输出统一引号：英文/弯双引号 -> 中文直角引号「」。"""
    if not t:
        return t
    t = t.replace("“", "「").replace("”", "」").replace("＂", '"').replace("〝", "「").replace("〞", "」")
    if '"' in t:
        out = []
        for ch in t:
            if ch == '"':
                if out.count("「") > out.count("」"):
                    out.append("」")
                else:
                    out.append("「")
            else:
                out.append(ch)
        t = "".join(out)
        if t.endswith("「"):
            t = t[:-1] + "」"
    return t


def _fix_ja_ascii_paren(t: str) -> str:
    """日文行里夹英文注释（如「信じれば（show your sun)」）统一成半角括号，并在前面保留一个空格。"""
    if not t or not re.search(r"[\u3040-\u30ff]", t):
        return t
    return re.sub(r"([^\s])\s*[（(]\s*([A-Za-z][^（）()]*?)\s*[）)]", r"\1 (\2)", t)


def _dedup_key(c: dict):
    """同一时间码 + 归一化文本（忽略引号/空白/标点差异）的去重键。"""
    tx = re.sub(r"[^\w\u3040-\u30ff\u3400-\u9fff]+", "", str(c.get("text") or ""), flags=re.UNICODE)
    try:
        return (round(float(c.get("start", 0.0)), 2), round(float(c.get("end", 0.0)), 2), tx)
    except Exception:
        return (0.0, 0.0, tx)


def enforce_non_overlap(cues: list[dict], log=print, min_gap: float = 0.02) -> list[dict]:
    """保证字幕时轴单调不重叠：下一条开始前至少留 min_gap 秒，结束上一条。

    同一时间区间的日文/中文双语条视为一组同步裁剪，不能把同一句的两条互相压成 0 秒。"""
    if len(cues) < 2:
        return cues
    groups, order = {}, []
    for c in cues:
        try:
            s = float(c.get("start", 0.0)); e = float(c.get("end", s))
        except Exception:
            continue
        key = (round(s, 2), round(e, 2))
        if key not in groups:
            groups[key] = [s, e, []]
            order.append(key)
        groups[key][2].append(c)
    order.sort(key=lambda k: (groups[k][0], groups[k][1]))
    fixed = 0
    for i in range(len(order) - 1):
        g = groups[order[i]]
        ng = groups[order[i + 1]]
        ns = float(ng[0])
        if g[1] > ns - min_gap and ns > g[0]:
            ne = ns - min_gap
            if ne <= g[0] + 0.01:
                ne = g[0] + 0.01
            for c in g[2]:
                c["end"] = round(ne, 3)
            g[1] = ne
            fixed += 1
    out = []
    for k in order:
        out.extend(groups[k][2])
    if fixed:
        log(f"[时轴] 修正 {fixed} 处时间重叠（上一条结束压到下一条开始前 {int(min_gap * 1000)}ms）")
    return out


def _collapse_duplicate_text(text: str) -> str:
    """兜底去掉句内被重复拼接的片段（如 `A B B` / `A B B B` / `BB`）。

    只折叠「相邻完全相同的 4 字以上片段」，不会碰 哈哈哈、不要不要 这类短重复；
    覆盖整行框 + 半句框拼接造成的 `琉璃江和奈琴 都藏着重大的秘密 都藏着重大的秘密`。
    """
    s = str(text or "").strip()
    if len(s) < 8:
        return text
    changed = 0
    while changed < 4:
        before = s
        # 1) 以空白分隔的尾部重复：`前缀 B B` 或 `B B`
        m = re.match(r"^(.*?)(?:\s+)(\S{4,})(?:\s+)\2$", s, flags=re.S)
        if m:
            b = m.group(2)
            # 英文/数字重复（hurray hurray、Don't Shake）可能是原歌词，不折叠；只折叠中日文重复
            if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", b):
                pre = m.group(1).strip()
                s = (pre + " " + b).strip() if pre else b
        if s == before:
            # 2) 无空格尾部重复：`前缀BB`，从长到短找完全相同后缀
            max_l = min(80, len(s) // 2)
            for L in range(max_l, 3, -1):
                if s[-2 * L:-L] == s[-L:] and re.search(r"[\u3040-\u30ff\u3400-\u9fff]", s[-L:]):
                    s = s[:-L].rstrip()
                    break
        if s == before:
            break
        changed += 1
    return s if s else text


def dedupe_ocr_cues(cues: list[dict], log=print) -> list[dict]:
    """去掉同一时间码、仅引号/标点写法不同的重复 OCR 条（保留文字更完整的一条）。"""
    out, seen, removed = [], {}, 0
    collapsed = 0
    for c in sorted(cues, key=lambda x: (float(x.get("start", 0.0)), float(x.get("end", 0.0)))):
        old_tx = str(c.get("text") or "")
        new_tx = _collapse_duplicate_text(old_tx)
        if new_tx != old_tx:
            c["text"] = new_tx
            if c.get("lines"):
                c["lines"] = _collapse_duplicate_text(" ".join(c["lines"])).splitlines()
            collapsed += 1
        k = _dedup_key(c)
        if not k[2]:
            continue
        if k in seen:
            prev = seen[k]
            if len(str(c.get("text") or "")) > len(str(prev.get("text") or "")):
                prev.update(c)
            removed += 1
            continue
        seen[k] = c
        out.append(c)
    if collapsed:
        log("[去重] 折叠句内重复片段 %d 处" % collapsed)
    if removed:
        log("[去重] 去掉重复 OCR 条 %d 条" % removed)
    return out


_WIDE_RE = re.compile(r"[\u3400-\u9fff]")
# 允许补空格的整行可以带这些全角/常见标点；遇到英文/假名仍整行放弃
_OCR_PUNCT_OK = set("，。！？、；：…—「」『』（）《》〈〉“”‘’·,.!?~～-－\"'")


def _ocr_glyph_boxes(roi, strict=False, use_rim=True):
    """在一行字幕裁剪里找字符外框（按列投影）。

    - use_rim=False 时直接用「高亮白字填充」做列投影：白字本身是纯白，背景/描边比它暗就能干净切开，
      不受彩色/红色描边影响（彩色描边灰度不低，原来的深色描边条件会让半行字直接消失）。
    - use_rim=True 是旧做法（亮白 & 紧邻深色描边），用作白底/白色背景场景的兜底；
    - strict=True 时提高白字阈值：白底/浅色背景会把相邻字的白色连成一块，需要更严的纯白阈值。
    返回 (glyphs, h) 或 None。"""
    import numpy as np
    mn = roi.min(axis=2)
    gray = roi.mean(axis=2)
    p99 = float(np.percentile(mn, 99.5))
    if p99 < 170:
        return None
    h = mn.shape[0]
    if strict:
        th = max(165.0, min(245.0, p99 - 8.0))
    else:
        th = max(165.0, min(238.0, p99 - 35.0))
    mask = mn > th
    if use_rim:
        k = max(3, int(round(h * 0.10)) | 1)
        rim = cv2.dilate((gray < 95).astype(np.uint8), np.ones((k, k), np.uint8)) > 0
        mask = mask & rim
    if int(mask.sum()) < 20:
        return None
    xs = np.where(mask.any(axis=0))[0]
    if xs.size < 2:
        return None
    runs = []
    a = b = int(xs[0])
    for x in xs[1:]:
        x = int(x)
        if x > b + 1:
            runs.append((a, b))
            a = x
        b = x
    runs.append((a, b))
    # 不要在这里按固定像素把相邻列合并：窄体字幕的字间距只有 2~3px，
    # 固定 merge_gap=3px 会把「让我看看」并成一个 200px 大块，导致整行被放弃。
    # 左右偏旁被拆开的碎块交给 _merge_split_glyphs 按「窄块 + 紧邻 + 合计≈一字宽」合并。
    return runs, h


def _glyph_segments_for_row(roi, n_wide, n_all=None, trim_front=False, trim_back=False):
    """把一行的列投影整理成恰好 n_wide 个汉字字框。

    偏旁碎块先链式合并，再剥掉句首/句尾标点和极窄的中间标点，连字按宽块拆开。
    先按原阈值尝试；原阈值因浅色背景粘连切不够字数时，再换 strict 阈值重试。
    两种阈值都凑不出严格 n_wide 个汉字字框就返回 None（整行放弃）。"""
    import numpy as np
    n_all = int(n_all or n_wide)
    # 先试「纯白字填充」掩码（不依赖深色描边），再回退旧的「白字+深色描边」掩码
    for use_rim in (False, True):
      for strict in (False, True):
        res = _ocr_glyph_boxes(roi, strict=strict, use_rim=use_rim)
        if not res:
            continue
        runs, h = res
        if len(runs) < 2:
            continue
        span = runs[-1][1] - runs[0][0] + 1
        if span <= 0:
            continue
        pitch0 = span / float(max(n_all, 1))
        minw = max(3, int(round(0.07 * pitch0)))
        runs = [r for r in runs if (r[1] - r[0] + 1) >= minw]
        if len(runs) < 2:
            continue
        glyphs = _merge_split_glyphs(runs, pitch0)
        glyphs = _merge_split_glyphs(glyphs, pitch0)
        if len(glyphs) < 2:
            continue
        cs = [(a + b) / 2.0 for a, b in glyphs]
        dcs = [cs[i + 1] - cs[i] for i in range(len(cs) - 1)]
        pitch = float(np.median(dcs)) if dcs else pitch0
        if pitch <= 0:
            pitch = pitch0
        # 从两端剥掉句首/句尾标点：比汉字窄的端点字框；如果原文没识别出句首标点
        # （OCR 可能漏掉引号）但画面里确实有，也要按多出来的字框剥掉；极窄端点（<0.6 字距）
        # 即使字数暂时偏少也先剥（例如句尾问号占框同时有连字被并宽）。中间窄块保留，
        # 后面若凑不出严格字数会整行放弃（避免把偏旁碎块误当标点而错位补空格）
        while len(glyphs) > 1 and (
            (len(glyphs) > n_wide and (glyphs[0][1] - glyphs[0][0] + 1) < 0.78 * pitch)
            or (glyphs[0][1] - glyphs[0][0] + 1) < 0.60 * pitch
        ):
            glyphs = glyphs[1:]
        while len(glyphs) > 1 and (
            (len(glyphs) > n_wide and (glyphs[-1][1] - glyphs[-1][0] + 1) < 0.78 * pitch)
            or (glyphs[-1][1] - glyphs[-1][0] + 1) < 0.60 * pitch
        ):
            glyphs = glyphs[:-1]
        guard = 0
        while len(glyphs) < n_wide and guard < 32:
            guard += 1
            idx = max(range(len(glyphs)), key=lambda i: glyphs[i][1] - glyphs[i][0] + 1)
            a, b = glyphs[idx]
            w = b - a + 1
            if w < 1.65 * pitch:
                break
            mid = (a + b) // 2
            glyphs[idx:idx + 1] = [(a, mid), (mid + 1, b)]
        if len(glyphs) == n_wide:
            return glyphs, h
    return None


def _merge_split_glyphs(glyphs, pitch):
    """左右/上下偏旁被缝隙拆成两块或三块的（如「知」「们」），合并回去。

    只有「至少一块本身偏窄（残缺偏旁）」且「紧邻 + 合计不超过一字宽」才合并，
    连续多个窄碎块会链式并回同一个字，不会把两个完整相邻汉字并到一起。"""
    out = []
    i = 0
    while i < len(glyphs):
        a, b = glyphs[i]
        while i + 1 < len(glyphs):
            na, nb = glyphs[i + 1]
            cur_w = b - a + 1
            nxt_w = nb - na + 1
            if (na - b - 1) > 0.20 * pitch:
                break
            if (nb - a + 1) > 1.20 * pitch:
                break
            if cur_w >= 0.75 * pitch and nxt_w >= 0.75 * pitch:
                break
            b = nb
            i += 1
        out.append((a, b))
        i += 1
    return out


_CTC_SPACE_MIN_P = 0.004
_CTC_RUNTIME = {"tried": False, "sess": None, "labels": None, "iname": None}
_WORD_CH_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")
# 参与“词/字间空格”判定的字符：假名、汉字，以及英文字母/数字。
# 不能因为一行里夹了「G点」「3P」「2人」就把整行空格识别直接放弃。
_SPACE_WORD_CH_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaffA-Za-z0-9]")


def _load_rec_labels(yml_path):
    """读取 PP-OCRv6 rec 的 inference.yml 字表（格式同 FlowOCR recdecode.load_labels）。"""
    txt = Path(yml_path).read_text(encoding="utf-8").splitlines()
    i = next(k for k, ln in enumerate(txt) if ln.strip() == "character_dict:")
    item = "  - "
    chars = []
    for ln in txt[i + 1:]:
        if not ln.startswith(item):
            break
        v = ln[len(item):]
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
            v = v[1:-1].replace("''", "'")
        chars.append(v)
    return ("blank", *chars, " ")


def _ctc_rec_runtime():
    """加载 FlowOCR 自带的 rec 完整 logits 模型（不是 argmax2），用于读取空格类概率。"""
    if _CTC_RUNTIME["tried"]:
        return _CTC_RUNTIME
    _CTC_RUNTIME["tried"] = True
    try:
        import onnxruntime as _ort
        base = Path(RUNTIME)
        cand = base / "models" / "PP-OCRv6_medium_rec_onnx"
        onnx = cand / "inference.onnx"
        if not onnx.is_file():
            hits = sorted((base / "models").rglob("inference.onnx"))
            hits = [p for p in hits if "rec" in str(p.parent).lower()]
            if not hits:
                return _CTC_RUNTIME
            onnx = hits[0]
            cand = onnx.parent
        labels = _load_rec_labels(cand / "inference.yml")
        sess = _ort.InferenceSession(str(onnx), providers=["CPUExecutionProvider"])
        _CTC_RUNTIME.update(sess=sess, labels=labels, iname=sess.get_inputs()[0].name)
    except Exception:
        _CTC_RUNTIME.update(sess=None, labels=None, iname=None)
    return _CTC_RUNTIME


def _rec_chw(crop):
    """把一行裁剪做成 PP-OCRv6 rec 输入：高压到 48、等比缩宽、右侧零填、[-1,1] 归一化。"""
    import numpy as np
    import math
    import cv2 as _cv2
    h, w = crop.shape[:2]
    tw = min(3200, int(48 * max(320.0 / 48.0, w * 1.0 / h)))
    rw = max(1, min(tw, int(math.ceil(48.0 * w / h))))
    img = _cv2.resize(crop, (rw, 48), interpolation=_cv2.INTER_LINEAR)
    arr = (img.astype(np.float32) / 255.0 - 0.5) / 0.5
    x = np.zeros((1, 3, 48, tw), dtype=np.float32)
    x[0, :, :, :rw] = arr.transpose(2, 0, 1)
    return x


def _ctc_spaces(text: str, cap, ev: dict):
    """用识别模型自己的空格类概率判断原片是否有空格。

    不依赖字色 / 描边 / 字体 / 背景：模型在裁剪图上逐时间步给出每个字符（含空格）的概率，
    只要对齐出的两个相邻汉字之间存在空格峰值，就在原文对应位置补空格。
    返回补好空格的文本；模型不可用或无法对齐时返回 None（由旧像素法兜底）。
    """
    if not text or len(text) < 4:
        return None
    # 不再按“只允许汉字+固定标点”整行拒绝：带英文/数字（G点、3P）、
    # 音符/特殊符号的行同样能用 CTC 空格概率判断；真正的插入位置仍由
    # _SPACE_WORD_CH_RE 限定在词字符之间，标点旁不会插。
    if any(ch.isspace() for ch in text):
        return None
    rt = _ctc_rec_runtime()
    sess, labels = rt.get("sess"), rt.get("labels")
    if sess is None or not labels:
        return None
    box = ev.get("box")
    if not box:
        return None
    t0 = float(ev.get("t_full_sampled") or ev.get("t_full") or ev.get("t_us") or 0) / 1e6
    import cv2 as _cv2
    ok, im = False, None
    for dt in (0.05, 0.15, -0.05):
        try:
            cap.set(_cv2.CAP_PROP_POS_MSEC, max(0.0, t0 + dt) * 1000.0)
            ok, im = cap.read()
        except Exception:
            ok = False
        if ok and im is not None:
            break
    if not ok or im is None:
        return None
    try:
        import numpy as np
        x0, y0, x1, y1 = [int(v) for v in box]
        pad_y = max(2, int(round((y1 - y0) * 0.04)))
        x0 = max(0, x0)
        y0 = max(0, y0 - pad_y)
        x1 = min(im.shape[1], x1)
        y1 = min(im.shape[0], y1 + pad_y)
        crop = im[y0:y1, x0:x1]
        if crop.size < 10:
            return None
        out = sess.run(None, {rt["iname"]: _rec_chw(crop)})[0][0]
        if out.ndim != 2 or out.shape[1] != len(labels):
            return None
        # inference.onnx 已经带 softmax；万一是裸 logits 就补一次 softmax
        if float(out.max()) > 1.01 or float(out.min()) < -0.001:
            z = out - out.max(axis=1, keepdims=True)
            e = np.exp(z)
            out = e / e.sum(axis=1, keepdims=True)
        ids = out.argmax(axis=-1)
        keep = np.ones(len(ids), dtype=bool)
        keep[1:] = ids[1:] != ids[:-1]
        keep &= ids != 0
        sel = np.nonzero(keep)[0]
        if len(sel) < 2:
            return None
        space_id = len(labels) - 1
        nonspace = []  # [timestep, char, space_before]
        pending_space = False
        for i in sel:
            ch = labels[int(ids[i])]
            if ch == " ":
                pending_space = True
            else:
                nonspace.append((int(i), ch, pending_space))
                pending_space = False
        if len(nonspace) < 2:
            return None
        dec_ns = "".join(ch for _, ch, _ in nonspace)
        target = text
        # 对齐模型解出的字符 -> 原文下标（多数完全一致；标点/异体字用 SequenceMatcher）
        mapping = {}
        if dec_ns == target:
            mapping = {j: j for j in range(len(target))}
        else:
            import difflib
            sm = difflib.SequenceMatcher(None, dec_ns, target, autojunk=False)
            for a, b, size in sm.get_matching_blocks():
                for t in range(size):
                    mapping[a + t] = b + t
        spaces_at = set()
        for j in range(len(nonspace) - 1):
            if j not in mapping or (j + 1) not in mapping:
                continue
            ta, tb = mapping[j], mapping[j + 1]
            if tb != ta + 1:
                continue
            if not (_SPACE_WORD_CH_RE.match(target[ta]) and _SPACE_WORD_CH_RE.match(target[tb])):
                continue
            has_space = nonspace[j + 1][2]
            if not has_space:
                # 模型没有把空格标成最高概率时，低峰值可能是窄字（如“入”“一”）留白
                # 或解码字符不一致造成的对齐假峰；只在解码结果与原文完全一致且峰值
                # 足够高时才采信，否则交给下面的字形几何判断。
                if dec_ns != target:
                    continue
                i0, i1 = nonspace[j][0], nonspace[j + 1][0]
                if i1 <= i0:
                    continue
                pk = float(out[i0:i1 + 1, space_id].max())
                if pk < _CTC_SPACE_MIN_P:
                    continue
            spaces_at.add(tb)
        if not spaces_at:
            return text
        res = target
        for k in sorted(spaces_at, reverse=True):
            if 0 < k < len(res):
                res = res[:k] + " " + res[k:]
        return res
    except Exception:
        return None


def _space_boundaries(s, base_len):
    """把带空格字符串的空格位置转成「第 n 个非空格字符之前」的边界下标。"""
    out, n = set(), 0
    for ch in s or "":
        if ch == " ":
            if 0 < n < base_len:
                out.add(n)
        else:
            n += 1
    return out


def _pixel_spaces(text: str, cap, ev: dict) -> str:
    """模型空格概率 + 字形几何双重判断，取两者共识/并集；都不确定就原样返回。

    - CTC 模型：不依赖字体/颜色/描边，识别模型自己预测空格；
    - 几何兜底：针对模型偶尔漏掉的小空格（粗体/宽描边），按字框真实缝隙补；
    两者都只会在原文相邻汉字之间插入，不改字、不改标点。
    """
    if not text or " " in text:
        return text
    ct = _ctc_spaces(text, cap, ev)
    lg = _pixel_spaces_legacy(text, cap, ev)
    cands = set()
    for v in (ct, lg):
        if v and v.replace(" ", "") == text:
            cands |= _space_boundaries(v, len(text))
    if not cands:
        return text
    res = text
    for k in sorted(cands, reverse=True):
        if 0 < k < len(res) and not res[k - 1].isspace() and not res[k].isspace():
            # 只在两个词字符之间插，标点旁不插
            if _SPACE_WORD_CH_RE.match(res[k - 1]) and _SPACE_WORD_CH_RE.match(res[k]):
                res = res[:k] + " " + res[k:]
    return res


def _pixel_spaces_legacy(text: str, cap, ev: dict) -> str:
    """按原片画面判断这一行原片是不是有意打了空格，只在有把握时补。

    做法：把一行字幕切成字符外框、量出排字步距 pitch。
    汉字紧排时相邻字中心距≈pitch；原片打了空格的间隙中心距≈1.35~2.6*pitch。
    只要出现残缺字形或“既不是紧排也不是一个空格”的间距，整行放弃（宁可漏补，不乱补）。
    整行允许带标点（会跳过标点旁的间距，不把标点当空格）；含假名/英文的行保持 OCR 原文。"""
    import numpy as np
    if not text or len(text) < 4 or not cap or not cap.isOpened():
        return text
    if " " in text:
        return text
    if not all(_WIDE_RE.match(ch) or ch in _OCR_PUNCT_OK or (ch.isascii() and ch.isalnum()) for ch in text):
        return text
    box = ev.get("box")
    if not box:
        return text
    t0 = float(ev.get("t_full_sampled") or ev.get("t_full") or ev.get("t_us") or 0) / 1e6
    ok = False
    im = None
    for dt in (0.05, 0.15, -0.05):
        try:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, t0 + dt) * 1000.0)
            ok, im = cap.read()
        except Exception:
            ok = False
        if ok and im is not None:
            break
    if not ok or im is None:
        return text
    try:
        x0, y0, x1, y1 = [int(v) for v in box]
        pad = 4
        x0 = max(0, x0 - pad)
        y0 = max(0, y0 - pad)
        x1 = min(im.shape[1], x1 + pad)
        y1 = min(im.shape[0], y1 + pad)
        roi = im[y0:y1, x0:x1]
        if roi.size < 10:
            return text
        n = len(text)
        wide_idx = [i for i, ch in enumerate(text) if _WIDE_RE.match(ch)]
        n_wide = len(wide_idx)
        if n_wide < 4:
            return text
        res = _glyph_segments_for_row(roi, n_wide, n, text[0] in _OCR_PUNCT_OK, text[-1] in _OCR_PUNCT_OK)
        if not res:
            return text
        glyphs, h = res
        # 合并碎块/拆开连字后汉字字框数已严格 == n_wide，字形与汉字一一对应
        cs = [(a + b) / 2.0 for a, b in glyphs]
        ws = [b - a + 1 for a, b in glyphs]
        dcs = [cs[i + 1] - cs[i] for i in range(len(cs) - 1)]
        pitch = float(np.median(dcs))
        if pitch <= 0 or not (0.5 * h <= pitch <= 1.6 * h):
            return text
        # 每个汉字字形都必须是完整字（窄块=残缺/拆裂，排版判断不可信）
        for i, w in enumerate(ws):
            if w < 0.45 * pitch or w > 1.35 * pitch:
                return text
        # 同一个镜头里大多数是紧排字，用这一行的「正常字缝中位数」当基线，
        # 不再用固定 0.24*pitch：粗体宽描边字幕的正常字缝只有 3~5px，空格可能只有 8~10px，
        # 固定门槛会把真空格全部拒掉；而偶尔因笔画宽窄产生的 6~7px 小缝又会被判成空格。
        base_gaps = []
        for i in range(len(dcs)):
            if wide_idx[i + 1] == wide_idx[i] + 1:
                base_gaps.append(glyphs[i + 1][0] - glyphs[i][1] - 1)
        base_gap = float(np.median(base_gaps)) if base_gaps else 4.0
        gw_med = float(np.median(ws)) if ws else 0.0
        cand = []
        for i, d in enumerate(dcs):
            # 中间夹着标点的两个汉字不参与判断（标点旁的间距会偏小/偏大）
            if wide_idx[i + 1] != wide_idx[i] + 1:
                continue
            r = d / pitch
            gap = glyphs[i + 1][0] - glyphs[i][1] - 1
            # 紧排的中心距≈1.0*pitch；空格≈1.15~2.6*pitch（窄体/粗体可能只到 1.15）。
            # 中心距只作初筛，再用「明显大于本行正常字缝」确认，避免把紧排字误判成空格。
            if 0.65 <= r <= 1.10:
                continue
            if 1.10 < r <= 2.60:
                if (gap >= max(4.0, 0.20 * pitch)
                        and gap >= 1.5 * max(base_gap, 1.0)
                        and (gap - base_gap) >= max(3.0, 0.10 * pitch)
                        and gw_med > 0
                        and abs(ws[i] - gw_med) <= 0.20 * gw_med
                        and abs(ws[i + 1] - gw_med) <= 0.20 * gw_med):
                    cand.append(i)
                continue
            return text
        if not cand:
            return text
        out = text
        for i in reversed(cand):
            k = wide_idx[i + 1]  # 汉字字框与原文汉字一一对应，间隙 i 落在两个相邻汉字之间
            if k <= 0 or k >= len(out):
                continue
            if out[k] == " " or out[k - 1] == " ":
                continue
            if _WIDE_RE.match(out[k]) and _WIDE_RE.match(out[k - 1]):
                out = out[:k] + " " + out[k:]
        return out
    except Exception:
        return text


def _dedupe_ocr_events(evs: list[dict]) -> list[dict]:
    """去掉同一行被重复检测出的「整框事件 + 半句小框事件」。

    例：一整行「琉璃江和奈琴都藏着重大的秘密」（大框）同时又被检出右半句
    「都藏着重大的秘密」（小框），若两框都参与拼句，就会拼成
    「…秘密 都藏着重大的秘密」。只保留整框事件，半句小框丢弃。
    """
    def _norm(t):
        return re.sub(r"\s+", "", str(t or ""))

    def _area(e):
        b = e.get("box") or [0, 0, 0, 0]
        return max(0, b[2] - b[0]) * max(0, b[3] - b[1])

    usable = [e for e in evs if isinstance(e, dict) and _norm(e.get("text"))]
    kept = []
    for e in sorted(usable, key=_area, reverse=True):
        bx = e.get("box")
        tx = _norm(e.get("text"))
        dup = False
        if bx and len(bx) >= 4:
            for k in kept:
                kb = k.get("box")
                if not kb or len(kb) < 4:
                    continue
                inside = (kb[0] - 4 <= bx[0] and kb[1] - 4 <= bx[1]
                          and bx[2] <= kb[2] + 4 and bx[3] <= kb[3] + 4)
                if inside and tx in _norm(k.get("text")):
                    dup = True
                    break
        if not dup:
            kept.append(e)
    # 同一行里的多个 OCR 片段按「行」聚合后再从左到右排：
    # 不能直接按 box 顶边 y 排序——同一行的两个字框只要顶边差 2px（如「哟」y=979、
    # 「琉璃江」y=977），就会把后半句排到前面，拼出「琉璃江 哟」这种倒序。
    def _cy_h(e):
        b = e.get("box") or [0, 0, 0, 0]
        return (float(b[1]) + float(b[3])) / 2.0, max(1.0, float(b[3]) - float(b[1]))
    rows = []
    for e in sorted(kept, key=lambda x: _cy_h(x)[0]):
        cy, h = _cy_h(e)
        if rows and abs(cy - rows[-1]["cy"]) <= max(4.0, 0.5 * min(h, rows[-1]["h"])):
            row = rows[-1]
            row["items"].append(e)
            row["cy"] = sum(_cy_h(x)[0] for x in row["items"]) / len(row["items"])
            row["h"] = max(row["h"], h)
        else:
            rows.append({"cy": cy, "h": h, "items": [e]})
    out = []
    for row in rows:
        out.extend(sorted(row["items"], key=lambda e: ((e.get("box") or [0, 0])[0], (e.get("box") or [0, 0])[2])))
    return out


def pixel_space_cues(cues: list[dict], video: Path, log=print) -> list[dict]:
    """按原片画面给 OCR 行补「原片确实打了空格」的位置（宁缺毋滥；无 OpenCV 则原样返回）。"""
    if not cues:
        return cues
    try:
        import cv2 as _cv2
    except Exception:
        return cues
    global cv2
    cv2 = _cv2
    cap = _cv2.VideoCapture(str(video))
    if not cap.isOpened():
        log("[空格] 视频打不开，跳过补空格")
        return cues
    n = 0
    try:
        for c in cues:
            evs = _dedupe_ocr_events(c.get("_ocr_events") or [])
            if not evs:
                continue
            if c.get("lang") == "ja" and evs:
                # 双语硬字幕：日文行只能用含假名的日文事件；不能把中文行事件拼回日文行
                kana_evs = [e for e in evs if _has_kana((e.get("text") or "").strip())]
                if kana_evs:
                    evs = kana_evs
                elif _has_kana(c.get("text", "")):
                    continue
            elif c.get("lang") == "zh" and evs:
                # 中文行只取无假名的 OCR 事件，避免误用上方日文行的像素框测空格
                zh_evs = [e for e in evs if not _has_kana((e.get("text") or "").strip())]
                if zh_evs:
                    evs = zh_evs
            if not evs:
                continue
            if len(evs) == 1:
                nt = _pixel_spaces(c.get("text", ""), cap, evs[0])
            else:
                rows, last_cy, last_h = [], None, None
                for e in evs:
                    tx = (e.get("text") or "").strip()
                    if c.get("lang") != "zh":
                        tx = clean_ocr_ja(fix_ja_text(tx))
                    tx = _pixel_spaces(tx, cap, e).strip()
                    if not tx:
                        continue
                    bx = e.get("box") or [0, 0, 0, 0]
                    cy = (float(bx[1]) + float(bx[3])) / 2.0
                    hh = max(1.0, float(bx[3]) - float(bx[1]))
                    if rows and last_cy is not None and abs(cy - last_cy) <= max(4.0, 0.5 * min(hh, last_h or hh)):
                        rows[-1] = rows[-1] + " " + tx
                    else:
                        rows.append(tx)
                    last_cy, last_h = cy, hh
                nt = "\n".join(rows)
            if nt != c.get("text", ""):
                c["text"] = nt
                n += 1
    finally:
        cap.release()
    if n:
        log(f"[空格] 按识别模型空格概率给 {n} 条字幕补了空格")
    return cues


def wrap_ocr_text(text: str, max_len: int = 30) -> str:
    """按 max_len 换行，但保留 OCR 原有的分行。
    之前会把所有换行压成空格再硬切 30 字，导致原本上下两行（如
    「旧一些的是我去世丈夫留下的钥匙」/「这样的话这把是屋子的万能钥匙」）
    被拼成一句，并在「万能钥/匙」这种字中间断行，GUI 还会把第一行误当原文送到顶部。
    现在：先按原换行逐行处理；单行超长时按行数均分，避免最后一行只剩一个字。"""
    s = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    paras = [p.strip() for p in s.split("\n") if p.strip()]
    if not paras:
        return ""
    if not max_len or max_len <= 0:
        return "\n".join(paras)
    closing = "」』）)】》〉、。，．,.!！?？…‥ー～〜"
    out = []
    for para in paras:
        if len(para) <= max_len:
            out.append(para)
            continue
        n_lines = (len(para) + max_len - 1) // max_len
        target = (len(para) + n_lines - 1) // n_lines
        cur = ""
        for ch in para:
            if len(cur) >= target and not (ch in closing and len(cur) < max_len):
                if cur.strip():
                    out.append(cur.rstrip())
                cur = "" if ch == " " else ch
            else:
                cur += ch
        if cur.strip():
            out.append(cur.strip())
    return "\n".join(x for x in out if x)


def wrap_ocr_cues(cues: list[dict], max_len: int = 30) -> list[dict]:
    return [dict(c, text=wrap_ocr_text(c.get("text", ""), max_len)) for c in cues]


def _wrap_chars() -> int:
    try:
        import settings as _CFG
        n = int(_CFG.get("ocr.wrap_chars", 30) or 30)
        return max(1, n)
    except Exception:
        return 30


def write_srt(cues: list[dict], path: Path):
    def ts(t):
        ms = int(round(max(0.0, t) * 1000))
        return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
    with path.open("w", encoding="utf-8-sig") as f:
        for i, c in enumerate(cues, 1):
            f.write(f"{i}\n{ts(c['start'])} --> {ts(c['end'])}\n{c['text']}\n\n")


def _esc(s: str) -> str:
    return (s or "").replace("\r", "").replace("\n", "\\N").replace("{", "\\{").replace("}", "\\}")


def write_bilingual_ass(cues_ja: list[dict], cues_zh: list[dict], path: Path, size=(1920, 1080)):
    w, h = size
    # 脚本自带 ZH/JA 两个基础样式；其余全局样式统一来自 init/ass_global_styles.txt（ass_style.py 读取）
    base_styles = [
        f"Style: ZH,Microsoft YaHei,{int(h * 0.040)},&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3,0,2,40,40,{int(h * 0.045)},1",
        f"Style: JA,Microsoft YaHei,{int(h * 0.026)},&H00D2D2D2,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,2,40,40,{int(h * 0.105)},1",
    ]
    style_lines = "\n".join(merge_ass_styles(base_styles))
    head = f"""[Script Info]
Title: {path.stem}
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
PlayResX: {w}
PlayResY: {h}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{style_lines}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def ts(t):
        hh = int(t // 3600); mm = int(t % 3600 // 60); ss = t % 60
        return f"{hh:d}:{mm:02d}:{ss:05.2f}"
    with path.open("w", encoding="utf-8-sig") as f:
        f.write(head)
        for i, ja in enumerate(cues_ja):
            zh = cues_zh[i] if i < len(cues_zh) else None
            st, en = ts(ja["start"]), ts(ja["end"])
            if zh and zh.get("text"):
                f.write(f"Dialogue: 0,{st},{en},ZH,,0,0,0,,{_esc(zh['text'])}\n")
            if ja.get("text"):
                f.write(f"Dialogue: 0,{st},{en},JA,,0,0,0,,{_esc(ja['text'])}\n")


# ---------------- 观测 / 核验 ----------------

def write_ocr_ass(cues: list[dict], path: Path, size=(1920, 1080), bilingual: bool = False):
    """OCR 单轨 ASS：只用识别原文，不翻译（同名输出 ASS 用）。

    bilingual=True（识别到日文行 + 中文行双语硬字幕）：中文行用底部 Default 样式、日文行用上方 JA 样式，
    两条字幕各占一行位置，不会叠在一起。"""
    w, h = size
    base_styles = [
        f"Style: Default,Microsoft YaHei,{int(h * 0.040)},&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3,0,2,40,40,{int(h * 0.045)},1",
    ]
    style_lines = "\n".join(merge_ass_styles(base_styles))
    if bilingual:
        # 双语硬字幕的日文行：沿用当前生效的 Default 样式（字体/描边/颜色），字号略小、放屏幕顶部居中（对齐 111.ass 的 JA 样式）
        eff = next((ln for ln in style_lines.splitlines() if ln.startswith("Style: Default,")), "")
        fld = eff.split(",")
        if len(fld) >= 23:
            try:
                fs = int(float(fld[2]))
            except Exception:
                fs = int(h * 0.040)
            ja = list(fld)
            ja[0] = "JA"
            ja[2] = str(max(12, int(fs * 0.88)))
            ja[18] = "8"
            ja[21] = str(max(10, int(h * 0.033)))
            base_styles.append("Style: " + ",".join(ja))
            style_lines = "\n".join(merge_ass_styles(base_styles))
    head = f"""[Script Info]
Title: {path.stem}
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
PlayResX: {w}
PlayResY: {h}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{style_lines}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def ts(t):
        hh = int(t // 3600); mm = int(t % 3600 // 60); ss = t % 60
        return f"{hh:d}:{mm:02d}:{ss:05.2f}"
    with path.open("w", encoding="utf-8-sig") as f:
        f.write(head)
        for c in cues:
            if c.get("text"):
                st = "JA" if (bilingual and c.get("lang") == "ja") else "Default"
                f.write(f"Dialogue: 0,{ts(c['start'])},{ts(c['end'])},{st},,0,0,0,,{_esc(c['text'])}\n")


def _wanted_flat_fmts(raw: str) -> list[str]:
    raw = str(raw or "").strip().lower()
    if not raw:
        return []
    if raw in ("all", "both", "srt,ass", "ass,srt", "ass+srt", "srt+ass"):
        return ["srt", "ass"]
    out = []
    for x in raw.replace("/", ",").replace("+", ",").split(","):
        x = x.strip()
        if x in ("srt", "ass") and x not in out:
            out.append(x)
    return out


def load_obs(path: Path) -> dict[float, list[dict]]:
    by_t: dict[float, list[dict]] = {}
    if not path.exists():
        return by_t
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('{"_meta"'):
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("t_us") is None:
                continue
            by_t.setdefault(round(r["t_us"] / 1e6, 3), []).append(r)
    return dict(sorted(by_t.items()))


def _norm(s: str) -> str:
    s = re.sub(r"[\s　]+", "", s or "")
    return re.sub(r"[「」『』（）()【】…‥・、。，．,.!！?？\-—―ー~〜]", "", s)


def sim(a: str, b: str) -> float:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def verify(cues, obs, fps):
    times = list(obs.keys())
    step = 1.0 / max(fps, 0.1)
    rows, offsets = [], []
    for c in cues:
        s, e, text = c["start"], c["end"], c["text"]
        after = [t for t in times if s - 0.02 <= t <= s + step * 1.6]
        before = [t for t in times if s - step * 1.6 <= t < s - 0.02]
        tail = [t for t in times if e - step * 1.6 <= t <= e + 0.02]
        post = [t for t in times if e + 0.02 < t <= e + step * 1.6]

        def best(ts):
            v = 0.0
            for t in ts:
                for b in obs[t]:
                    v = max(v, sim(text, b.get("text", "")))
            return v

        s_after, s_before, s_tail, s_post = best(after), best(before), best(tail), best(post)
        first_hit = next((t for t in after
                          if any(sim(text, b.get("text", "")) >= 0.72 for b in obs[t])), None)
        off = None if first_hit is None else round(first_hit - s, 3)
        if off is not None:
            offsets.append(off)
        rows.append({"start": s, "end": e, "dur": round(e - s, 3), "text": text,
                     "start_after": round(s_after, 2), "start_before": round(s_before, 2),
                     "end_tail": round(s_tail, 2), "end_after": round(s_post, 2),
                     "offset": off,
                     "ok": bool(s_after >= 0.72 and s_before < 0.62 and s_post < 0.72)})
    med = sorted(offsets)[len(offsets) // 2] if offsets else None
    return rows, med


def write_report(path: Path, rows, med, win, info):
    lines = ["屏幕字识别 · 时间轴核验", "=" * 46,
             f"素材：{info['video']}",
             f"窗口：{win[0]:.2f}s – {win[1]:.2f}s（{win[1] - win[0]:.1f}s）",
             f"采样：{info['fps']} fps   用时：{info['wall']}s（{info['rt']}x 实时）   设备：{info['device']}",
             f"cue：{len(rows)} 条"]
    if info.get("note"):
        lines.append(info["note"])
    if rows:
        durs = [r["dur"] for r in rows]
        gaps = [rows[i + 1]["start"] - rows[i]["end"] for i in range(len(rows) - 1)]
        lines.append(f"覆盖：{rows[0]['start']:.2f}s – {rows[-1]['end']:.2f}s；"
                     f"单条中位 {sorted(durs)[len(durs) // 2]:.2f}s，最长 {max(durs):.2f}s")
        if gaps:
            lines.append(f"相邻空档 >2s：{sum(1 for g in gaps if g > 2)} 处，最大 {max(gaps):.2f}s")
    if med is not None:
        lines.append(f"起点偏差中位：{med:+.2f}s（正=字幕偏晚，负=偏早）")
    lines.append(f"逐条通过：{sum(1 for r in rows if r['ok'])}/{len(rows)}")
    lines.append("")
    lines.append("  起(s)    止(s)  时长  起前 起后 终前 终后  偏差  判定  文本")
    for r in rows:
        off = ("%+.2f" % r["offset"]) if r["offset"] is not None else "  -  "
        flag = "OK" if r["ok"] else "查"
        lines.append("  %7.2f %7.2f %5.2f %4.2f %4.2f %4.2f %4.2f %6s %4s  %s" % (
            r["start"], r["end"], r["dur"], r["start_before"], r["start_after"],
            r["end_tail"], r["end_after"], off, flag, r["text"]))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------- 人名 / 术语 ----------------

def load_terms(video: Path):
    """按番剧加载术语（同名同音字人名自动纠正靠它）。失败不影响主流程。"""
    try:
        sys.path.insert(0, str(HERE / "vocab"))
        sys.path.insert(0, str(HERE))
        import series_terms
        entry = series_terms.load_for_source(str(video))
        return entry
    except Exception as e:
        log(f"[词库] 跳过（{e}）")
        return None


def fix_ja_text(text: str):
    try:
        import dict_names as D
        return D.fix_ja(text)
    except Exception:
        return text


FIX_XLSX = HERE / "vocab" / "纠错表.xlsx"


def _load_fix_xlsx(sheet: str, video: Path, tag: str) -> dict[str, str]:
    """从统一 xlsx 读纠错表。表头：错/原文 | 对/译文 | 适用范围 | 说明。
    适用范围='全局' 或 当前片名（去扩展名）才生效；空/ALL/全片 也当全局。
    视频专属行覆盖全局行（后读覆盖先读）。读不到 xlsx 时回退到旧 tsv。
    """
    fixes: dict[str, str] = {}
    stem = video.stem
    if FIX_XLSX.exists():
        try:
            import openpyxl
            wb = openpyxl.load_workbook(FIX_XLSX, read_only=True, data_only=True)
            if sheet in wb.sheetnames:
                ws = wb[sheet]
                rows = list(ws.iter_rows(values_only=True))
                # 两遍：先全局，再视频专属，保证专属覆盖全局
                for want_scope in ("global", "video"):
                    for r in rows[1:]:
                        if not r or len(r) < 2 or r[0] is None or r[1] is None:
                            continue
                        key, val = str(r[0]).strip(), str(r[1]).strip()
                        if not key or not val or key.startswith("#"):
                            continue
                        scope = str(r[2]).strip() if len(r) > 2 and r[2] is not None else ""
                        is_global = scope in ("", "全局", "ALL", "all", "全片", "*")
                        is_video = scope == stem or scope == video.name
                        if want_scope == "global" and not is_global:
                            continue
                        if want_scope == "video" and not is_video:
                            continue
                        fixes[key] = val
                n = len(fixes)
                if n:
                    log(f"[{tag}] 纠错表.xlsx/{sheet}：{n} 条（全局+本片）")
            wb.close()
            return fixes
        except Exception as e:
            log(f"[{tag}] 读 {FIX_XLSX.name} 失败，回退 tsv：{e}")
    # 回退：xlsx 全局纠错表（优先） + 旧 tsv 机制
    xlsxs = ([HERE / "vocab" / "ocr_fix_global.xlsx", video.parent / f"{stem}.ocr_fix.xlsx"]
             if sheet == "OCR纠错" else
             [HERE / "vocab" / "trans_fix_global.xlsx", video.parent / f"{stem}.trans_fix.xlsx"])
    for p in xlsxs:
        if not p.exists():
            continue
        try:
            if str(HERE / "vocab") not in sys.path:
                sys.path.insert(0, str(HERE / "vocab"))
            from xlsx_io import read_table as _xrt
            rows = _xrt(p)
            n = 0
            for r in rows:
                if len(r) < 2:
                    continue
                a, b = str(r[0]).strip(), str(r[1]).strip()
                if a and b and a != b:
                    fixes[a] = b
                    n += 1
            if n:
                log(f"[{tag}] {p.name}：{n} 条")
        except Exception as e:
            log(f"[{tag}] {p.name} 读取失败：{e}")
    tsvs = ([HERE / "vocab" / "ocr_fix_global.tsv", video.parent / f"{stem}.ocr_fix.tsv"]
            if sheet == "OCR纠错" else
            [HERE / "vocab" / "trans_fix_global.tsv", video.parent / f"{stem}.trans_fix.tsv"])
    for p in tsvs:
        if not p.exists():
            continue
        try:
            n = 0
            for line in p.read_text(encoding="utf-8-sig").splitlines():
                if not line.strip() or line.lstrip().startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) < 2 or not parts[0].strip() or not parts[1].strip():
                    continue
                fixes[parts[0].strip()] = parts[1].strip()
                n += 1
            if n:
                log(f"[{tag}] {p.name}：{n} 条")
        except Exception as e:
            log(f"[{tag}] {p.name} 读取失败：{e}")
    return fixes


def load_ocr_fix(video: Path) -> dict[str, str]:
    return _load_fix_xlsx("OCR纠错", video, "纠错表")


def apply_ocr_fix(cues: list[dict], fixes: dict[str, str]) -> int:
    if not fixes:
        return 0
    n = 0
    for c in cues:
        if c.get("lang") == "zh":
            continue
        t = c.get("text", "")
        for bad, good in fixes.items():
            if bad in t:
                t = t.replace(bad, good)
                n += 1
        c["text"] = t
    return n


def load_trans_fix(video: Path) -> dict[str, str]:
    """统一 xlsx 的「译文纠错」sheet：日文原文片段 → 正确中文整句。
    用途：批译脱离上下文导致的误译（如「どれくらいになるの」被译成"射多少"）。
    """
    return _load_fix_xlsx("译文纠错", video, "译文纠错表")


def apply_trans_fix(src_cues: list[dict], zh_cues: list[dict], fixes: dict[str, str]) -> int:
    """按日文原文匹配，把误译的中文整句替换成纠错表里的正确译文。"""
    if not fixes:
        return 0
    n = 0
    for src, zh in zip(src_cues, zh_cues):
        ja = src.get("text", "")
        for key, good in fixes.items():
            if key in ja:
                zh["text"] = good
                n += 1
                break
    return n


def clean_ocr_ja(t: str) -> str:
    """屏幕字 OCR 的语言级小修（不是某一部番的专名，换成别的片也成立）：
    - 破折号常被读成汉字「一」：…一 / 一… → …
    - 小写假名误读：でゅっくり → でゆっくり
    - 形近字：最れない → 取れない、翌白/今白 → 翌日/今日
    """
    if not t:
        return t
    if "「" not in t and "一…" in t:      # 开引号常被读成「一」
        t = t.replace("一…", "「…", 1)
    t = re.sub(r"[…‥]\s*一", "…", t)
    t = re.sub(r"一\s*[…‥]", "…", t)
    fixes = [
        ("でゅっくり", "でゆっくり"),
        ("最れない", "取れない"),
        ("最りたい", "取りたい"),
        ("翌白", "翌日"),
        ("今白", "今日"),
        ("毎白", "毎日"),
        ("白にでも", "日にでも"),
        ("白々", "日々"),
        ("天丈夫", "大丈夫"),
    ]
    for a, b in fixes:
        t = t.replace(a, b)
    return t


def attach_nameplates(cues, tracks_path: Path):
    """把说话人名（名牌轨）并进 cue 文本：紫乃「……」"""
    if not tracks_path.exists():
        return cues
    try:
        d = json.loads(tracks_path.read_text(encoding="utf-8"))
    except Exception:
        return cues
    plates = []
    for t in d.get("tracks", []):
        label = str(t.get("label") or "")
        kind = str(t.get("kind") or "")
        if label in ("nameplate", "np") or kind == "nameplate":
            ev = {e["id"]: e for e in d.get("events", [])}
            for c in t.get("cues") or []:
                txt = " ".join(ev[i].get("text", "") for i in c.get("events", []) if i in ev).strip()
                if txt and len(txt) <= 12:
                    plates.append({"start": c["t_start"] / 1e6, "end": c["t_end"] / 1e6, "text": txt})
    if not plates:
        return cues
    for c in cues:
        best, best_ov = None, 0.0
        for p in plates:
            ov = min(c["end"], p["end"]) - max(c["start"], p["start"])
            if ov > best_ov:
                best, best_ov = p, ov
        if best and best_ov >= min(1.0, 0.5 * (c["end"] - c["start"])):
            if c["text"].startswith(best["text"]):      # SRT 里已经带人名了，别再套一层
                continue
            c["text"] = best["text"] + _wrap_quote(c["text"])
            c["_np"] = best["text"]      # 名牌前缀留给双语拆分时挂到日文行上
    return cues


# ---------------- 整页模式（漫画气泡 / 静态说明页） ----------------

def _jacc(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _cluster_blocks(items: list[dict]) -> list[list[dict]]:
    """把一页里的文本框按邻近关系聚成块（一个气泡 / 一栏文字）"""
    blocks: list[list[dict]] = []
    for it in sorted(items, key=lambda d: (d["box"][1], d["box"][0])):
        x1, y1, x2, y2 = it["box"]
        h = max(1, y2 - y1)
        placed = False
        for blk in blocks:
            bx1 = min(b["box"][0] for b in blk)
            bx2 = max(b["box"][2] for b in blk)
            by1 = min(b["box"][1] for b in blk)
            by2 = max(b["box"][3] for b in blk)
            ov = min(y2, by2) - max(y1, by1)
            gap = max(0, max(bx1 - x2, x1 - bx2))
            if ov > 0.3 * min(h, by2 - by1) and gap < 1.2 * h:
                blk.append(it)
                placed = True
                break
        if not placed:
            blocks.append([it])
    return blocks


def _block_text(blk: list[dict]) -> str:
    x1 = min(b["box"][0] for b in blk)
    x2 = max(b["box"][2] for b in blk)
    y1 = min(b["box"][1] for b in blk)
    y2 = max(b["box"][3] for b in blk)
    vertical = (y2 - y1) > 1.5 * max(1, x2 - x1)
    if vertical:                      # 竖排：从右往左串列
        cols = sorted(blk, key=lambda b: -b["box"][0])
        return "".join(b["text"] for b in cols)
    rows = sorted(blk, key=lambda b: (round(b["box"][1] / 8), b["box"][0]))
    return " ".join(b["text"] for b in rows)


def _order_blocks(blocks: list[list[dict]]) -> list[list[dict]]:
    """阅读顺序：页面顶部的标题先走，其余按列从右往左、列内从上往下"""
    if not blocks:
        return blocks
    def bx(blk):
        return min(b["box"][0] for b in blk), max(b["box"][2] for b in blk)
    def by(blk):
        return min(b["box"][1] for b in blk), max(b["box"][3] for b in blk)

    left = min(bx(b)[0] for b in blocks)
    right = max(bx(b)[1] for b in blocks)
    top = min(by(b)[0] for b in blocks)
    bottom = max(by(b)[1] for b in blocks)
    width = max(1, right - left)
    height = max(1, bottom - top)

    head = [b for b in blocks if by(b)[1] < top + 0.1 * height]
    rest = [b for b in blocks if b not in head]
    head.sort(key=lambda b: (by(b)[0], bx(b)[0]))

    rest.sort(key=lambda b: (bx(b)[0] + bx(b)[1]) / 2)
    cols, cur, prev = [], [], None
    for blk in rest:
        c = (bx(blk)[0] + bx(blk)[1]) / 2
        if prev is not None and c - prev > 0.12 * width:
            cols.append(cur)
            cur = []
        cur.append(blk)
        prev = c
    if cur:
        cols.append(cur)
    cols.sort(key=lambda c: -sum((bx(b)[0] + bx(b)[1]) / 2 for b in c) / len(c))
    out = list(head)
    for col in cols:
        out += sorted(col, key=lambda b: by(b)[0])
    return out


def page_cues(obs_path: Path) -> list[dict]:
    """不按轨，直接按「页」出字幕：整页文字一起读，翻页即换条"""
    snaps = load_obs(obs_path)
    times = sorted(snaps)
    pages: list[dict] = []
    cur = None
    sig: set[str] = set()
    for t in times:
        items = [b for b in snaps[t] if b.get("box") and len(b.get("text", "")) >= 2]
        if not items:
            continue
        new_sig = {b["text"] for b in items}
        if cur is None or _jacc(sig, new_sig) < 0.55:
            cur = {"t0": t, "t1": t, "items": {}}
            pages.append(cur)
        cur["t1"] = t
        for b in items:
            txt = b["text"]
            dup = None
            for old in cur["items"]:
                if old == txt or difflib.SequenceMatcher(None, old, txt).ratio() >= 0.9:
                    dup = old
                    break
            if dup is None:
                cur["items"][txt] = {"box": b["box"], "text": txt}
            elif len(txt) > len(dup):        # 同一句的两种读数，留更长的
                cur["items"].pop(dup, None)
                cur["items"][txt] = {"box": b["box"], "text": txt}
        sig = new_sig

    # 每个块真正出现在画面上的区间：拿文本前 12 个字去每个采样点里找
    page_norm = {t: _norm("".join(b.get("text", "") for b in snaps[t])) for t in times}

    def presence(txt: str):
        key = _norm(txt)[:12]
        if not key:
            return None, None
        hit = [t for t in times if key in page_norm[t]]
        return (hit[0], hit[-1]) if hit else (None, None)

    cues = []
    for pg in pages:
        items = list(pg["items"].values())
        if not items:
            continue
        blocks = _cluster_blocks(items)
        # 阅读顺序：先顶部标题，其余按列从右往左
        blocks = _order_blocks(blocks)
        t0 = float(pg["t0"])
        t1 = min(float(pg["t1"]) + 0.5, t0 + 30) if pg["t1"] > pg["t0"] else t0 + 1.0
        texts = [x for x in (_block_text(blk).strip() for blk in blocks) if x]
        if not texts:
            continue
        spans = [presence(t) for t in texts]
        known = [(a, b) for a, b in spans if a is not None]
        same = len(set(known)) == 1 and len(texts) > 1
        if not same and known and (t1 - t0) > 1.5:
            # 都在整页窗口里几乎全程停留 → 静态页，均分；否则按各自真实出现区间
            long_lived = sum(1 for a, b in known if (b - a) >= 0.8 * (t1 - t0))
            same = long_lived >= 0.6 * len(known)
        if same and (t1 - t0) > 1.5:
            # 静态页：几块字同时在场，没有各自的真实上屏时刻，按阅读顺序把这一页时间均分
            step = (t1 - t0) / len(texts)
            for i, txt in enumerate(texts):
                cues.append({"start": round(t0 + i * step, 3), "end": round(t0 + (i + 1) * step, 3),
                             "text": txt, "split": True})
        else:
            for txt, (a, b) in zip(texts, spans):
                s = float(a) if a is not None else t0
                e = min(float(b) + 0.55, s + 30) if b is not None else t1
                if e - s < 0.6:
                    e = s + 0.6
                cues.append({"start": round(s, 3), "end": round(e, 3), "text": txt})
    return cues


# ---------------- 主流程 ----------------

def merge_models(video: Path, outdir: Path, stem: str, models: list[str]):
    """多模型分进程跑完后，汇总成一张对比表，并把第一款存成默认文件名"""
    ja = parse_srt(outdir / f"{stem}.ja.srt")
    got = {}
    for k in models:
        p = outdir / f"{stem}.zh.{k}.srt"
        if p.exists():
            got[k] = parse_srt(p)
    if not ja or not got:
        return
    fk = next(iter(got))
    write_srt(got[fk], outdir / f"{stem}.zh.srt")
    write_bilingual_ass(ja, got[fk], outdir / f"{stem}.双语.ass", probe_size(str(video)))
    try:
        tag = make_model_tag(ocr=OCR_MODEL_LABEL, mt=mt_label(fk))
        publish_single_track(video, got[fk], ja, log_fn=log, model_tag=tag)
    except Exception as e:
        log(f"[分类输出] 失败（不影响屏幕字目录产物）：{e}")

    with (outdir / f"{stem}.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["序号", "起点", "终点", "时长", "日文"] + [MT_LABEL.get(k, k) for k in got])
        for i, c in enumerate(ja):
            row = [i + 1, f"{c['start']:.3f}", f"{c['end']:.3f}", f"{c['end'] - c['start']:.2f}", c["text"]]
            row += [zh[i]["text"] if i < len(zh) else "" for zh in got.values()]
            w.writerow(row)

    lines = []
    for i, c in enumerate(ja):
        lines.append(f"{i + 1:02d}  {c['start']:8.2f}-{c['end']:8.2f}  {c['text']}")
        for k, zh in got.items():
            t = zh[i]["text"] if i < len(zh) else ""
            lines.append(f"     [{MT_LABEL.get(k, k)}] {t}")
        lines.append("")
    (outdir / f"{stem}-译文对比.txt").write_text("\n".join(lines), encoding="utf-8")
    log(f"[对比] {len(got)} 款译文 → {stem}-译文对比.txt")


# ---------------- GLM-OCR Q8 引擎（llama.cpp Vulkan + mmproj） ----------------
_GLM_MODEL_DIR = RUNTIME / "models" / "智普GLM-OCR-Q8"
_GLM_GGUF = _GLM_MODEL_DIR / "[261207]GLM-OCR-Q8_0.gguf"
_GLM_MMPROJ = _GLM_MODEL_DIR / "[261207]mmproj-GLM-OCR-Q8_0.gguf"
_GLM_PORT = 18080
_GLM_SERVER = None
_GLM_HAS_CJK = re.compile(r"[\u3400-\u9fff]")
_GLM_HAS_KANA = re.compile(r"[\u3040-\u30ff]")
# GLM-OCR 在空白/无字裁剪区容易返回的英文占位词或 Markdown 幻觉（如 "markdown"、"# 講師"）。
_GLM_HALLUC_WORDS = {
    "markdown", "markdown format", "text", "ocr", "image", "output", "result",
    "table", "json", "html", "code", "none", "null", "no text", "text recognition",
}
# 顶部/左侧职员表常见词：只在行很短且整行像职务/姓名时过滤，避免误伤正常对白。
_GLM_STAFF_WORDS = (
    "撮影監督", "監督", "編集", "CGディレクター", "ディレクター", "プロデューサー",
    "制作", "製作", "音楽", "主題歌", "脚本", "絵コンテ", "演出", "作画", "美術",
    "色彩", "撮影", "キャスト", "声の出演", "制作協力", "協力", "著作", "制作委員会",
)


def _glm_is_junk_line(ln: str, top: bool = False) -> bool:
    """判断一行 GLM 输出是否是幻觉/职员表/异常符号，不应进入字幕。"""
    s = str(ln or "").strip()
    if not s or len(s) <= 1:
        return True
    if s.startswith("#") or s.startswith("```") or s.strip("| -:") == "":
        return True
    if s.count("|") >= 2:
        return True
    low = re.sub(r"\s+", " ", s).strip("`*_> ").lower()
    if low in _GLM_HALLUC_WORDS or low.startswith("markdown"):
        return True
    if re.fullmatch(r"[\W_]+", s, flags=re.UNICODE):
        return True
    if top:
        # 顶部裁切区要求像“日文原文”：必须含假名，或纯英文多词行；纯汉字短行（职员表/标签）直接丢弃。
        has_kana = bool(_GLM_HAS_KANA.search(s))
        has_latin = bool(re.search(r"[A-Za-z]", s))
        has_cjk = bool(_GLM_HAS_CJK.search(s))
        if not has_kana:
            # 纯英文歌词（至少两个单词，如 Hurray hurray）允许；单个英文词多半是幻觉。
            # 纯汉字短行（职员表姓名「小野寺正明」「撮影監督」、中文 UI 标签）不当作顶部日文，
            # 避免顶部裁切里的职员表/中文标签混进日文轨。
            if has_latin and not has_cjk and len(re.findall(r"[A-Za-z]+", s)) >= 2 and len(s) >= 4:
                pass
            else:
                return True
        # 职员表关键词：仅过滤长度 <= 14 的短行，避免挡掉正常长对白。
        if len(s) <= 14 and any(w in s for w in _GLM_STAFF_WORDS):
            return True
    return False


def glm_available():
    return _GLM_GGUF.is_file() and _GLM_MMPROJ.is_file()


def glm_server_bin():
    for name in ("llamacpp-vk", "llamacpp"):
        p = FFMPEG_DIR / name / "llama-server.exe"
        if p.is_file():
            return p
    return None


def _glm_ensure_server(log=print):
    global _GLM_SERVER
    if _GLM_SERVER is not None:
        return _GLM_SERVER
    binp = glm_server_bin()
    if binp is None:
        raise RuntimeError("找不到 llama-server.exe（init/models/runtime/llamacpp-vk）")
    if not glm_available():
        raise RuntimeError(f"找不到 GLM-OCR 模型：{_GLM_MODEL_DIR}")
    import llama_srv
    _GLM_SERVER = llama_srv.ensure_server(
        str(binp), str(_GLM_GGUF), _GLM_PORT,
        ["--mmproj", str(_GLM_MMPROJ), "-ngl", "99", "-c", "4096", "--no-warmup"],
        timeout=180.0, log=log, tag="GLM-OCR")
    return _GLM_SERVER


def _glm_stop_server(log=print):
    global _GLM_SERVER
    if _GLM_SERVER is None:
        return
    try:
        import llama_srv
        llama_srv.stop_server(_GLM_SERVER, log=log, tag="GLM-OCR")
    except Exception:
        pass
    _GLM_SERVER = None


def _glm_clean_text(text):
    if not text:
        return ""
    t = str(text).replace("\r\n", "\n").replace("\r", "\n")
    lines = []
    for ln in t.split("\n"):
        ln = re.sub(r"[ \t]+", " ", ln).strip()
        if not ln:
            continue
        if ln.upper() in ("[NO_TEXT]", "NO_TEXT", "无文字", "没有文字"):
            continue
        lines.append(ln)
    return "\n".join(lines).strip().strip("`").strip()


def _glm_filter_full(text):
    out = []
    for ln in (text or "").split("\n"):
        ln = ln.strip()
        if _glm_is_junk_line(ln, top=False):
            continue
        if not (_GLM_HAS_CJK.search(ln) or _GLM_HAS_KANA.search(ln) or re.search(r"[A-Za-z]", ln)):
            continue
        out.append(ln)
    return "\n".join(out)


def _glm_filter_top_ja(text):
    out = []
    for ln in (text or "").split("\n"):
        ln = ln.strip()
        if _glm_is_junk_line(ln, top=True):
            continue
        if not (_GLM_HAS_CJK.search(ln) or _GLM_HAS_KANA.search(ln) or re.search(r"[A-Za-z]", ln)):
            continue
        out.append(ln)
    return "\n".join(out)


def _glm_filter_bottom_zh(text):
    out = []
    for ln in (text or "").split("\n"):
        ln = ln.strip()
        if _glm_is_junk_line(ln, top=False):
            continue
        if _GLM_HAS_KANA.search(ln):
            continue
        if not _GLM_HAS_CJK.search(ln):
            continue
        if len(re.sub(r"\s+", "", ln)) < 4:
            continue
        out.append(ln)
    return "\n".join(out)


def _glm_ocr_img(img_bgr, timeout=120):
    import base64
    import cv2
    import requests
    ok, buf = cv2.imencode(".jpg", img_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    if not ok:
        raise RuntimeError("JPEG encode failed")
    b64 = base64.b64encode(buf.tobytes()).decode("ascii")
    payload = {
        "model": "glm-ocr",
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
                {"type": "text", "text": "Text Recognition:"},
            ],
        }],
        "temperature": 0.0,
        "max_tokens": 256,
    }
    r = requests.post(f"http://127.0.0.1:{_GLM_PORT}/v1/chat/completions",
                      json=payload, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    return ((data.get("choices") or [{}])[0].get("message", {}).get("content", "") or "").strip()


def _glm_ocr_frame(frame, out_mode):
    import cv2
    h, w = frame.shape[:2]
    if w > 960:
        nh = max(1, int(round(h * 960.0 / w)))
        frame = cv2.resize(frame, (960, nh), interpolation=cv2.INTER_AREA)
        h, w = frame.shape[:2]
    if out_mode == "bi_tb":
        # 顶部日文只取屏幕上方居中区域：x 20%~88%，避开左上角竖排职员表（撮影監督/編集/CGディレクター等），
        # 否则职员表会被当成“顶部日文”混进对白。底部中文只取下方居中字幕带。
        top = frame[int(h * 0.0):int(h * 0.14), int(w * 0.20):int(w * 0.88)]
        bot = frame[int(h * 0.82):int(h * 0.985), int(w * 0.22):int(w * 0.86)]
        lines = []
        if top.size:
            lines.append(_glm_filter_top_ja(_glm_clean_text(_glm_ocr_img(top))))
        if bot.size:
            lines.append(_glm_filter_bottom_zh(_glm_clean_text(_glm_ocr_img(bot))))
        return "\n".join(x for x in lines if x)
    return _glm_filter_full(_glm_clean_text(_glm_ocr_img(frame)))


def glm_extract_cues(video: Path, start: float, end: float, fps: float,
                     out_mode: str, cache_path: Path, log=print):
    """用 GLM-OCR Q8 抽帧识别，合并连续相同文本成 cues（返回 cue 列表）。"""
    import cv2
    _glm_ensure_server(log=log)
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f"打不开视频：{video}")
    dur = max(0.0, end - start)
    n_steps = max(1, int(round(dur * fps)))
    timestamps = [start + i / fps for i in range(n_steps)]
    log(f"[GLM-OCR] 抽帧 {len(timestamps)} 帧（{fps:g} fps，{dur:.1f}s）…")
    frames = []
    last_log = 0.0
    prev_sig, prev_text, n_call, n_skip = None, "", 0, 0
    import numpy as np
    for idx, t in enumerate(timestamps):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        # 静止画面（galgame 对话/静态字幕）不重复送 OCR，沿用上一帧文本；
        # 字幕文字一变化，像素差会远超阈值，不会漏句。
        sig = cv2.cvtColor(cv2.resize(frame, (160, 90)), cv2.COLOR_BGR2GRAY)
        if prev_sig is not None:
            diff = cv2.absdiff(sig, prev_sig)
            frac = float(np.count_nonzero(diff > 12)) / float(diff.size)
            if frac < 0.0015:
                text = prev_text
                n_skip += 1
                frames.append({"t": round(t, 3), "text": text})
                if t - last_log >= 5.0 or idx == len(timestamps) - 1:
                    last_log = t
                    preview = text.replace("\n", " / ") if text else "(空)"
                    log(f"  [GLM] {idx + 1}/{len(timestamps)} {t:.1f}s  {preview}")
                prev_sig = sig
                continue
        try:
            text = _glm_ocr_frame(frame, out_mode)
            n_call += 1
        except Exception as e:
            log(f"  [GLM] {t:.2f}s OCR 出错：{e}")
            text = prev_text
        prev_sig, prev_text = sig, text
        frames.append({"t": round(t, 3), "text": text})
        if t - last_log >= 5.0 or idx == len(timestamps) - 1:
            last_log = t
            preview = text.replace("\n", " / ") if text else "(空)"
            log(f"  [GLM] {idx + 1}/{len(timestamps)} {t:.1f}s  {preview}")
    cap.release()
    log(f"[GLM-OCR] 抽帧完成：实际送识别 {n_call} 帧，静止复用 {n_skip} 帧")

    def _key(x):
        return re.sub(r"[\s\u3000]+", "", x or "")

    raw_cues = []
    cur = None
    for fr in frames:
        key = _key(fr["text"])
        if cur is not None and key and key == cur["key"]:
            cur["end"] = fr["t"] + 1.0 / fps
            cur["n"] += 1
            continue
        if cur is not None and cur["key"]:
            raw_cues.append(cur)
        if key:
            cur = {"key": key, "text": fr["text"], "start": fr["t"],
                   "end": fr["t"] + 1.0 / fps, "n": 1}
        else:
            cur = None
    if cur is not None and cur["key"]:
        raw_cues.append(cur)

    clean = []
    for c in raw_cues:
        s, e = max(start, c["start"]), min(end, c["end"])
        if e - s < 0.2:
            continue
        if c["n"] <= 1 and (e - s) < 0.45:
            continue
        clean.append({"start": round(s, 3), "end": round(e, 3),
                      "text": c["text"], "frames": c["n"]})

    def _norm(t):
        t = _key(t)
        return (t.replace("（", "(").replace("）", ")")
                 .replace("？", "?").replace("！", "!")
                 .replace("～", "~").replace("〜", "~"))

    merged = []
    for c in clean:
        if not merged:
            merged.append(c)
            continue
        prev = merged[-1]
        gap = c["start"] - prev["end"]
        sim = difflib.SequenceMatcher(None, _norm(prev["text"]), _norm(c["text"])).ratio()
        if gap <= 0.6 and sim >= 0.86:
            if c["frames"] > prev["frames"]:
                prev["text"] = c["text"]
            prev["end"] = c["end"]
            prev["frames"] += c["frames"]
        else:
            merged.append(c)

    cues = []
    for c in merged:
        lines = [x.strip() for x in c["text"].split("\n") if x.strip()]
        if not lines:
            continue
        cues.append({"start": c["start"], "end": c["end"],
                     "text": "\n".join(lines), "lines": list(lines),
                     "_raw_lines": list(lines)})
    try:
        cache_path.write_text(json.dumps({"fps": fps, "out_mode": out_mode, "cues": cues},
                                         ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return cues


def process_one(video: Path, args, rt, env) -> int:
    try:
        from out_ts import file_suffix as _ts_suffix, folder_suffix as _ts_folder
    except Exception:
        def _ts_suffix(): return ""
        def _ts_folder(): return ""
    stem = re.sub(r'[\\/:*?"<>|]+', "_", video.stem)[:70]
    if args.outdir:
        outdir = Path(args.outdir)
        if not getattr(args, "flat", False):
            outdir = outdir / _ts_folder() if _ts_folder() else outdir
    else:
        outdir = video.parent / "屏幕字" / (stem + _ts_folder())
    rawdir = outdir / "_raw"
    outdir.mkdir(parents=True, exist_ok=True)
    rawdir.mkdir(parents=True, exist_ok=True)
    tag = "screen"

    dur = probe_duration(str(video))
    start = max(0.0, float(args.start or 0))
    # 0/0 = 跑全片（BAT 里"起点/时长都回车=全片"的承诺靠这里兑现）
    # 旧逻辑把 duration=0 当成"未指定"回退到 start+60，导致长片只识别前 60 秒
    if args.duration and float(args.duration) > 0:
        end = start + float(args.duration)
    elif args.end and float(args.end) > 0:
        end = float(args.end)
    else:
        end = dur if dur else (start + 60.0)
    if dur:
        end = min(end, dur)

    log("")
    log("=" * 62)
    log(f"素材：{video.name}")
    log(f"窗口：{start:.2f}s – {end:.2f}s（{end - start:.1f}s）")
    log(f"输出：{outdir}")
    log("=" * 62)

    # 多模型：每款单开一个进程，跑完即退，避免 Vulkan 服务反复重启把进程带崩
    models = [] if args.no_translate else parse_mt(args.mt)
    if len(models) > 1 and not os.environ.get("FLOWOCR_CHILD"):
        bad = []
        for i, k in enumerate(models):
            if k not in MT_LABEL:
                log(f"[对比] 跳过未知模型 {k}")
                continue
            child = [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), str(video),
                     "--start", f"{start:g}", "--duration", f"{end - start:g}",
                     "--mt", k, "--quality", args.quality, "--small-text", args.small_text,
                     "--device", args.device, "--outdir", str(outdir),
                     "--ocr-engine", str(getattr(args, "ocr_engine", "v6") or "v6"),
                     "--ocr-out", str(getattr(args, "ocr_out", "auto") or "auto"),
                     "--mode", str(getattr(args, "mode", "track") or "track")]
            if args.fps:
                child += ["--fps", str(args.fps)]
            if args.rec_pad_x:
                child += ["--rec-pad-x", str(args.rec_pad_x)]
            if i > 0 or args.reuse:
                child.append("--reuse")
            log("")
            log(f"[对比] {i + 1}/{len(models)}：{MT_LABEL[k]}")
            kid_env = dict(os.environ)
            kid_env["FLOWOCR_CHILD"] = "1"
            if subprocess.call(child, env=kid_env) != 0:
                bad.append(k)
        kept = [k for k in models if k not in bad]
        merge_models(video, outdir, stem, kept)
        if bad:
            log(f"[对比] 失败 {len(bad)} 款：{', '.join(bad)}")
        return 0 if len(kept) == len(models) else 1

    obs_path = rawdir / f"{tag}.jsonl"
    tracks_path = rawdir / f"{tag}-tracks.json"
    _engine = str(getattr(args, "ocr_engine", "v6") or "v6").lower()
    _ocr_out0 = str(getattr(args, "ocr_out", "auto") or "auto").lower()
    out_mode0 = _ocr_out0 if _ocr_out0 in ("bi", "bi_tb", "zh", "ja") else "bi"

    if _engine == "glm":
        if args.mode == "page":
            log("[失败] GLM-OCR 暂不支持整页模式（page），请改用对话/字幕轨道模式或切换 PP-OCRv6")
            return 1
        _glm_fps = float(args.fps) if args.fps else (2.0 if args.quality == "default" else 1.0)
        cache = rawdir / f"{tag}-glm.json"
        reuse = bool(args.reuse) and cache.exists()
        if reuse:
            log("[识别] 复用已有 GLM-OCR 缓存，跳过 OCR（--reuse）")
            try:
                cues = json.loads(cache.read_text(encoding="utf-8")).get("cues", [])
            except Exception as e:
                log(f"[失败] GLM 缓存读取失败：{e}")
                return 1
            wall = 0.0
        else:
            t0 = time.time()
            try:
                cues = glm_extract_cues(video, start, end, _glm_fps, out_mode0, cache, log=log)
            except Exception as e:
                log(f"[失败] GLM-OCR 识别出错：{e}")
                _glm_stop_server(log=log)
                return 1
            wall = time.time() - t0
            _glm_stop_server(log=log)
        if not cues:
            log("[失败] 没有识别到屏幕字")
            return 1
        srt = rawdir / f"{tag}-main.srt"
    else:
        cmd = command(rt, "ocr", [str(video), "--out", str(obs_path),
                                  "--start", f"{start:g}", "--end", f"{end:g}",
                                  "--quality", args.quality, "--device", args.device,
                                  "--workers", "1", "--progress-every", "60", "--ocr-lang", args.lang])
        if args.fps:
            cmd += ["--fps", str(args.fps)]
        if args.small_text:
            cmd += ["--small-text", args.small_text]
        if args.rec_pad_x:
            cmd += ["--rec-pad-x", str(args.rec_pad_x)]
        if args.extra:
            import shlex
            cmd += shlex.split(args.extra)
        # 主轨 SRT 有两个可能的名字（flowocr-export 版本差异）。
        # 注意：必须在识别/导出之后再定 srt 指向——首次运行时两个都还不存在，
        # 提前锁死成 main-full.srt 会导致识别明明成功却读不到 SRT、误报「没有识别到屏幕字」。
        srt_main = rawdir / f"{tag}-main.srt"
        srt_full = rawdir / f"{tag}-main-full.srt"
        def pick_srt() -> Path:
            for p in (srt_main, srt_full):
                if p.exists() and p.stat().st_size > 0:
                    return p
            return srt_main
        reuse = bool(args.reuse) and obs_path.exists() and tracks_path.exists() and pick_srt().exists()
        if reuse:
            log("[识别] 复用已有 _raw 产物，跳过 OCR（--reuse）")
            wall = 0.0
        else:
            t0 = time.time()
            if run(cmd, env) != 0:
                log("[失败] 识别阶段出错")
                return 1
            wall = time.time() - t0

        if not reuse:
            if run(command(rt, "tracks", [str(obs_path), "--outdir", str(rawdir), "--tag", tag]), env) != 0:
                log("[失败] 分轨阶段出错")
                return 1

            run(command(rt, "export", [str(tracks_path), "--outdir", str(rawdir), "--main"]), env)
            run(command(rt, "render", [str(tracks_path), "--preset", "default",
                                       "--outdir", str(rawdir), "--force"]), env, quiet=True)
            run(command(rt, "timing", [str(tracks_path), "--json", str(rawdir / f"{tag}-timing.json")]), env, quiet=True)

        srt = pick_srt()   # 识别/导出后再选，确保拿到这次真正生成的那份
        if args.mode == "page":
            cues = page_cues(obs_path)
        else:
            cues = parse_srt(srt)
            if cues:
                cues = attach_nameplates(cues, tracks_path)
        if not cues:
            log("[失败] 没有识别到屏幕字")
            return 1

    entry = load_terms(video)
    _is_ja_ocr = args.lang in ("zh", "auto")     # zh 模型覆盖日文；ko/ru/th 走各自语言包
    for c in cues:
        if _is_ja_ocr:
            c["text"] = clean_ocr_ja(fix_ja_text(c["text"]))

    # 回读补字：det 框把行首行尾切掉时（「そうとか」只读到「か」），放宽裁剪重读一遍
    if _is_ja_ocr and not args.no_recheck and args.mode != "page" and _engine != "glm":
        rc_out = rawdir / f"{tag}-recheck.json"
        rc_cmd = [str(rt[0]), "-X", "utf8", str(HERE / "flow_recheck.py"),
                  "--video", str(video), "--obs", str(obs_path), "--srt", str(srt), "--out", str(rc_out)]
        if run(rc_cmd, env, quiet=True) == 0 and rc_out.exists():
            try:
                data = json.loads(rc_out.read_text(encoding="utf-8"))
                n = 0
                for item in data.get("cues", []):
                    i = item.get("i")
                    if isinstance(i, int) and 0 <= i < len(cues) and item.get("text") != cues[i]["text"]:
                        cues[i]["text"] = item["text"]
                        n += 1
                log(f"[回读] 补字 {data.get('changed', 0)} 处，更新 {n} 条")
            except Exception as e:
                log(f"[回读] 结果读取失败：{e}")

    for c in cues:                       # 回读带回来的原文再洗一次形近字
        if _is_ja_ocr:
            c["text"] = clean_ocr_ja(c["text"])

    # OCR 输出内容：bi=中日双语（日文底部+中文底部，同一画面/轨道）；bi_tb=专用“顶部日文+底部中文”双语识别；
    # zh=中文单独；ja=日文单独；auto=兼容旧行为
    _ocr_out = str(getattr(args, "ocr_out", "auto") or "auto").lower()
    out_mode = _ocr_out if _ocr_out in ("bi", "bi_tb", "zh", "ja") else "auto"
    # 智能过滤场景/器材 OSD（不误伤自动检测到的底部/顶部/左右 CJK 字幕）
    if out_mode == "bi_tb":
        # 独立模式：只取“顶部日文 + 底部中文”，直接按全部 OCR 事件几何筛选，
        # 不经过主轨拼接，避免场景名牌/OP 职员表被当成日文原文。
        # GLM-OCR 在识别阶段已按顶部/底部双区域裁切并过滤，这里直接用其 cues。
        if _engine != "glm":
            cues = top_bottom_bilingual_cues(tracks_path, log=log) if args.mode != "page" else []
        if not cues:
            log("[失败] 没有识别到顶部日文 / 底部中文字幕")
            return 1
        if _is_ja_ocr:
            for c in cues:
                c["text"] = clean_ocr_ja(fix_ja_text(c["text"]))
    elif args.mode != "page" and tracks_path.exists():
        cues = filter_main_scene_ui(cues, tracks_path, log=log)
        if not cues:
            log("[失败] 区域过滤后没有字幕")
            return 1
        if _is_ja_ocr:
            for c in cues:
                c["text"] = clean_ocr_ja(fix_ja_text(c["text"]))

    # 双语硬字幕（日文行 + 中文行上下排列）：按假名判定拆成独立的日文行 / 中文行
    if _is_ja_ocr:
        cues, _n_bi = split_bilingual_cues(cues, log=log)
        for c in cues:
            if c.get("lang") == "zh":
                continue
            c["text"] = clean_ocr_ja(fix_ja_text(c["text"]))

    # 用户/全局纠错表最后应用：专名、形近字、语义误识（如 三人で→二人で）
    nfix = apply_ocr_fix(cues, load_ocr_fix(video))
    if nfix:
        log(f"[纠错表] 应用 {nfix} 处替换")
    if args.mode != "page" and _is_ja_ocr and _engine != "glm":
        cues = pixel_space_cues(cues, video, log=log)
    if _is_ja_ocr:
        for c in cues:
            # 引号规范必须覆盖中文行：双语硬字幕拆出的 zh 条此前被 continue 跳过，
            # 导致画面里的 “ ” 原样漏出且单边引号不补齐（应统一成「」）。
            c["text"] = normalize_ocr_quotes(_fix_ja_ascii_paren(c["text"]))
        cues = balance_ocr_quotes(cues, log=log)
    cues = dedupe_ocr_cues(cues, log=log)
    cues = enforce_non_overlap(cues, log=log)

    ja_cues = [c for c in cues if c.get("lang") == "ja"]
    zh_ocr_cues = [c for c in cues if c.get("lang") == "zh"]
    bilingual = bool(ja_cues and zh_ocr_cues)
    ocr_only = bool(args.no_translate)
    if ocr_only or out_mode in ("auto", "bi_tb"):
        if out_mode == "zh":
            zh_only = [c for c in cues if c.get("lang") == "zh"]
            if zh_only:
                cues = zh_only
                ja_cues, zh_ocr_cues, bilingual = [], list(cues), False
        elif out_mode in ("bi", "bi_tb"):
            jz = [c for c in cues if c.get("lang") in ("ja", "zh")]
            if jz:
                cues = jz
                ja_cues = [c for c in cues if c.get("lang") == "ja"]
                zh_ocr_cues = [c for c in cues if c.get("lang") == "zh"]
                bilingual = bool(ja_cues and zh_ocr_cues)
        elif out_mode == "ja":
            ja_only = [c for c in cues if c.get("lang") == "ja"]
            zh_other = [c for c in cues if c.get("lang") == "zh"]
            if ja_only and zh_other:
                cues = ja_only
            ja_cues = list(cues)
            zh_ocr_cues, bilingual = [], False
    if not ocr_only and out_mode == "ja":
        # OCR+翻译模式明确要“日文单独”：只保留日文原文，不翻译
        ja_only = [c for c in cues if c.get("lang") == "ja"]
        zh_other = [c for c in cues if c.get("lang") == "zh"]
        if ja_only and zh_other:
            cues = ja_only
        ja_cues = list(cues)
        zh_ocr_cues, bilingual = [], False
    src_cues = ja_cues if bilingual else cues      # 参与翻译的日文原文（双语时说只翻日文行）
    _no_tr = ocr_only or out_mode == "ja"
    out_cues = wrap_ocr_cues(cues, _wrap_chars()) if _no_tr else cues
    for c in cues:
        try:
            _tx = str(c.get("text", "")).strip().replace("\n", " ")
            if _tx:
                log("[LIVE] %s --> %s | %s" % (_live_ts(c.get("start", 0.0)), _live_ts(c.get("end", 0.0)), _tx))
        except Exception:
            pass
    if bilingual:
        if _no_tr:
            write_srt(wrap_ocr_cues(ja_cues, _wrap_chars()), outdir / f"{stem}.ja.srt")
            write_srt(wrap_ocr_cues(zh_ocr_cues, _wrap_chars()), outdir / f"{stem}.zh.ocr.srt")
        else:
            write_srt(ja_cues, outdir / f"{stem}.ja.srt")
            write_srt(zh_ocr_cues, outdir / f"{stem}.zh.ocr.srt")
    else:
        _src_tag = "zh" if (_ocr_out in ("zh", "bi_tb") and zh_ocr_cues and not ja_cues) else (args.lang if args.lang in ("ko", "ru", "th") else ("ja" if _ocr_out == "ja" else "ja"))
        write_srt(out_cues, outdir / f"{stem}.{_src_tag}.srt")

    # 同名直出（OCR 只识别模式）：在视频旁写 <视频名>.ass / <视频名>.srt
    if getattr(args, "flat", False):
        fmts = _wanted_flat_fmts(getattr(args, "fmt", "")) or ["ass"]
        for ext in fmts:
            outp = video.parent / f"{video.stem}{_ts_suffix()}.{ext}"
            if ext == "srt":
                write_srt(out_cues, outp)
            else:
                write_ocr_ass(out_cues, outp, probe_size(str(video)), bilingual=bilingual)
            log(f"[同名输出] {outp}")

    # OCR+翻译模式选“日文单独”：直接把日文原文写到视频旁（不翻译）
    if not ocr_only and out_mode == "ja":
        fmts = _wanted_flat_fmts(getattr(args, "fmt", "")) or ["ass"]
        for ext in fmts:
            outp = video.parent / f"{video.stem}{_ts_suffix()}.{ext}"
            if ext == "srt":
                write_srt(out_cues, outp)
            else:
                write_ocr_ass(out_cues, outp, probe_size(str(video)), bilingual=False)
            log(f"[同名输出] {outp}")

    zh_by_model = {}
    models = [] if _no_tr else parse_mt(args.mt)
    if _no_tr:
        log("[翻译] 已跳过（--no-translate）" if ocr_only else "[翻译] 已跳过（输出内容=日文单独）")
    else:
        from sub import Translator, translate_segs
        trans_fixes = load_trans_fix(video)
        for k in models:
            if k not in MT_LABEL:
                log(f"[翻译] 跳过未知模型 {k}（可用：{' / '.join(MT_LABEL)}）")
                continue
            log(f"[翻译] {MT_LABEL[k]}（{k}，共 {len(src_cues)} 句）")
            t1 = time.time()
            tr = None
            try:
                tr = Translator(k, jav=True)
                # OCR+翻译也接入 ASR 同款番剧人名库流程：
                # 译前用当前角色库/目录词库统一人名并把新定名写回本番独立词库；
                # 译后再把译文里的异体写法/新人名沉淀回目录词库，后续集数继续复用。
                try:
                    import series_glossary as _SGN
                    _SGN.resolve_names_before_translation(str(video), entry, src_cues, tr, log=log)
                    _SGN.apply_translation_premise(tr, log=log)
                except Exception as _ne:
                    log(f"[人名] OCR 译前人名统一跳过：{_ne}")
                zh = translate_segs(src_cues, tr)
                for i, c in enumerate(zh):
                    c["start"], c["end"] = src_cues[i]["start"], src_cues[i]["end"]
                    # 原句有引号、译文丢了收尾时补上，双语 ASS 里别出现半个括号
                    src, dst_t = src_cues[i]["text"], c.get("text", "")
                    if src.rstrip().endswith("」") and not dst_t.rstrip().endswith("」"):
                        c["text"] = dst_t.rstrip() + "」"
                n_tf = apply_trans_fix(src_cues, zh, trans_fixes)
                if n_tf:
                    log(f"[译文纠错] {k}：修正 {n_tf} 句")
                try:
                    import series_glossary as _SGN2
                    _SGN2.enforce_names_in_translation(src_cues, zh, entry, str(video), log=log)
                except Exception as _ne2:
                    log(f"[人名] OCR 译后人名统一跳过：{_ne2}")
                zh_by_model[k] = zh
                log(f"[翻译] {k} 完成，用时 {time.time() - t1:.0f}s")
            except Exception as e:
                log(f"[翻译] {k} 失败：{e}")
            finally:
                if tr is not None:
                    try:
                        tr.close()
                    except Exception:
                        pass
                    del tr
                import gc
                gc.collect()
                time.sleep(1)       # 换模型前让显存/端口缓一下

    # 第一款模型同时占「默认」文件名，后面每款再各存一份
    child_mode = bool(os.environ.get("FLOWOCR_CHILD"))
    if zh_by_model:
        k0, zh0 = next(iter(zh_by_model.items()))
        if not child_mode:
            write_srt(zh0, outdir / f"{stem}.zh.srt")
            write_bilingual_ass(src_cues, zh0, outdir / f"{stem}.双语.ass", probe_size(str(video)))
            try:
                tag = make_model_tag(ocr=("智普GLM-OCR-Q8" if _engine == "glm" else OCR_MODEL_LABEL), mt=mt_label(k0))
                if out_mode == "zh":
                    publish_single_track(video, zh0, src_cues, log_fn=log, model_tag=tag,
                                         cats=("简体", "繁体"), same_dir_cat="简体")
                elif out_mode == "bi":
                    publish_single_track(video, zh0, src_cues, log_fn=log, model_tag=tag,
                                         cats=("简日双语", "繁日双语"), same_dir_cat="简日双语")
                else:
                    publish_single_track(video, zh0, src_cues, log_fn=log, model_tag=tag)
            except Exception as e:
                log(f"[分类输出] 失败（不影响屏幕字目录产物）：{e}")
        for k, zh in zh_by_model.items():
            if len(zh_by_model) == 1 and not child_mode:
                break
            write_srt(zh, outdir / f"{stem}.zh.{k}.srt")
            write_bilingual_ass(src_cues, zh, outdir / f"{stem}.双语.{k}.ass", probe_size(str(video)))

    fps = args.fps or (2.0 if args.quality == "default" else 1.0)
    if args.mode == "page":
        rows = [{"start": c["start"], "end": c["end"], "dur": c["end"] - c["start"], "text": c["text"],
                 "offset": None, "ok": True, "start_before": 0.0, "start_after": 0.0,
                 "end_tail": 0.0, "end_after": 0.0} for c in cues]
        med = None
    else:
        rows, med = verify(cues, load_obs(obs_path), fps)
    info = {"video": str(video), "fps": fps, "wall": round(wall, 1),
            "rt": round((end - start) / wall, 2) if wall else "-", "device": args.device,
            "note": "整页模式：按页切条，起止取自页面出现的首末采样点" if args.mode == "page" else ""}
    write_report(outdir / f"{stem}-时轴核验.txt", rows, med, (start, end), info)

    with (outdir / f"{stem}.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        head = ["序号", "起点", "终点", "时长", "起点偏差", "日文"]
        head += [MT_LABEL[k] for k in zh_by_model] if zh_by_model else ["中文"]
        w.writerow(head)
        for i, r in enumerate(rows):
            line = [i + 1, f"{r['start']:.3f}", f"{r['end']:.3f}", f"{r['dur']:.2f}",
                    "" if r["offset"] is None else f"{r['offset']:+.3f}", r["text"]]
            if zh_by_model:
                line += [zh[i]["text"] if i < len(zh) else "" for zh in zh_by_model.values()]
            else:
                line.append("")
            w.writerow(line)

    log("")
    log(f"识别 {len(cues)} 条，用时 {wall:.0f}s"
        + (f"（{(end - start) / wall:.2f}x 实时）" if wall else "（复用上次识别，未重跑 OCR）")
        + (f"，起点偏差中位 {med:+.2f}s" if med is not None else ""))
    if entry:
        log(f"番剧：{entry.get('canonical')} ({entry.get('id')})")
    first = next(iter(zh_by_model.values()), [])
    for i, c in enumerate(cues[:5]):
        z = first[i]["text"] if i < len(first) else ""
        log(f"  {c['start']:7.2f} → {c['end']:7.2f}  {c['text']}" + (f"   | {z}" if z else ""))
    if len(zh_by_model) > 1:
        log(f"翻译对比：{len(zh_by_model)} 款（{', '.join(zh_by_model)}），见 {stem}.csv")
    log(f"产物：{outdir}")
    return 0


def main(argv=None):
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="屏幕字（galgame 对话框）识别 + 翻译")
    ap.add_argument("video", help="视频文件，或装着视频的文件夹")
    ap.add_argument("--start", type=float, default=0.0, help="起始秒（原片时间轴）")
    ap.add_argument("--end", type=float, default=0.0, help="结束秒（默认 起点+60）")
    ap.add_argument("--duration", type=float, default=0.0, help="跑多少秒（优先于 --end）")
    ap.add_argument("--outdir", default="", help="输出目录（默认 视频同目录\\屏幕字\\片名）")
    ap.add_argument("--quality", default="default", choices=["high", "default", "fast"])
    ap.add_argument("--fps", type=float, default=0.0, help="采样帧率（默认跟精度档）")
    ap.add_argument("--device", default="auto", help="auto / gpu / cpu")
    ap.add_argument("--lang", default="zh", choices=["zh", "ko", "ru", "th", "auto"],
                    help="zh 模型已覆盖日文（默认）")
    try:
        import settings as _CFG
        _def_mt = _CFG.default("translate_model", "gal37vk")
    except Exception:
        _def_mt = "gal37vk"
    ap.add_argument("--mt", default=_def_mt,
                    help="翻译模型，可逗号并列或 all："
                         "gal37vk / gal37 / galvk / gal / gal4vk / gal4 / hymt7 / hymt")
    ap.add_argument("--no-translate", action="store_true", help="只识别，不翻译")
    ap.add_argument("--flat", "--same-dir", dest="flat", action="store_true",
                    help="在视频同目录输出同名 <视频名>.ass / <视频名>.srt（配合 --fmt）")
    ap.add_argument("--fmt", default="ass", help="同名输出格式：ass / srt / srt,ass（默认 ass）")
    ap.add_argument("--reuse", action="store_true", help="复用已有 _raw 识别结果，只重跑翻译")
    ap.add_argument("--small-text", default="auto", choices=["off", "auto", "on"],
                    help="小字补检（默认 auto；on 更慢更全）")
    ap.add_argument("--rec-pad-x", type=float, default=0.0, help="识别框横向外扩倍数（行高计）")
    ap.add_argument("--extra", default="", help="透传给 FlowOCR 的额外参数，整串原样加在命令后面")
    ap.add_argument("--mode", default="track", choices=["track", "page"],
                    help="track=对话/字幕按出现时间成条（galgame）；page=整页成条（漫画气泡/说明页）")
    ap.add_argument("--ocr-out", choices=["auto", "zh", "bi", "bi_tb", "ja"], default="auto",
                    help="OCR 输出内容：auto=自动；bi=中日双语（日文底部+中文底部，同一画面/轨道）；bi_tb=双语识别（顶部日文+底部中文，独立区域筛选）；zh=中文单独；ja=日文单独")
    ap.add_argument("--ocr-engine", choices=["v6", "glm"], default="v6",
                    help="OCR 引擎：v6=PaddleOCR PP-OCRv6（默认，快）；glm=智普 GLM-OCR Q8（识别率/空格更好，较慢）")
    ap.add_argument("--no-recheck", action="store_true", help="关闭回读补字")
    args = ap.parse_args(argv)

    run = None
    if not os.environ.get("FLOWOCR_CHILD"):
        run = start_run("屏幕字", Path(args.video).name, argv=(argv if argv is not None else sys.argv),
                        extra=(f"参数：窗口={args.start:g}+{args.duration:g}秒 模式={args.mode} "
                               f"翻译={args.mt} 设备={args.device} 精度={args.quality}")
                        )
        log(f"[运行记录] {run.dir}")

    rt = resolve_runtime()
    if args.ocr_engine == "glm":
        if not glm_available():
            log(f"[错误] 找不到 GLM-OCR Q8 模型：{_GLM_MODEL_DIR}")
            if run:
                run.finish(1, "缺少 GLM-OCR 模型")
            return 1
        if glm_server_bin() is None:
            log("[错误] 找不到 llama-server.exe（init/models/runtime/llamacpp-vk）")
            if run:
                run.finish(1, "缺少 llama-server")
            return 1
        log("[环境] OCR 引擎：智普 GLM-OCR Q8（llama.cpp Vulkan）")
    else:
        if len(rt) >= 2 and rt[2] == "module":
            ensure_ocr_models(rt[1], args.lang)
    env = build_env(rt, args.device)
    log(f"[环境] 运行时：{rt[0]}")
    log(f"[环境] 模型：{rt[1]}")

    src = Path(args.video)
    if src.is_dir():
        # 递归子目录（整季分文件夹也能一次跑完）；跳过已经存在的“屏幕字”输出目录
        files = sorted(p for p in src.rglob("*")
                       if p.is_file() and p.suffix.lower() in VIDEO_EXT and "屏幕字" not in p.parts)
    elif src.exists():
        files = [src]
    else:
        log(f"[错误] 找不到 {src}")
        if run:
            run.finish(1, "找不到输入")
        return 1
    if not files:
        log("[错误] 没有视频文件")
        if run:
            run.finish(1, "没有视频文件")
        return 1

    fail = 0
    for f in files:
        try:
            if process_one(f, args, rt, env) != 0:
                fail += 1
        except KeyboardInterrupt:
            raise
        except Exception as e:
            fail += 1
            log(f"[失败] {f.name}：{e}")
    log("")
    log(f"完成：{len(files) - fail}/{len(files)}" + (f"（失败 {fail}）" if fail else ""))
    rc = 1 if fail else 0
    if run:
        run.finish(rc, f"完成 {len(files) - fail}/{len(files)}" + (f"，失败 {fail}" if fail else ""))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
