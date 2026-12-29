# -*- coding: utf-8 -*-
"""
字幕生成器  sub.py   （配套 字幕生成.bat / 字幕回填.bat）

用法：
  1) 把视频/音频文件直接拖到 字幕生成.bat 上（可多选）
  2) 双击 字幕生成.bat 不带文件 → 进入菜单，然后拖文件进窗口回车
  3) 命令行： python sub.py a.mkv [--asr v3|turbo|v2|kt|both] [--trans none|sakura|qwen]
                           [--backfill xxx.translate.tsv]

产出（与源文件同目录）：
  <名>.ja.srt          日文字幕（给人工翻译用，最准的原文）
  <名>.translate.tsv   逐句对照表，最后一列留空，人工填中文（Excel 可直接编辑）
  <名>.ja.txt          带时间码的纯文本，方便边看边译
  <名>.zh.srt          自动翻译的中文（--trans 非 none 时才有）
  <名>.bilingual.srt   中日双语（--trans 非 none 时才有）
  <名>.compare.txt     双模型对比报告（--asr both 时才有）
"""
import os, sys, re, io, time, json, argparse, subprocess, tempfile, shutil
from paths import work_dir   # 统一临时文件规范：运行记录\...\_work
import settings as _st

def _taskkill_exe():
    """返回系统 taskkill 的运行时路径（不写死盘符）。"""
    root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or ""
    p = os.path.join(root, "System32", "taskkill.exe") if root else ""
    return p if p and os.path.isfile(p) else "taskkill"


try:
    import llama_srv as LS   # llama-server 单实例生命周期（复用/清理/Job Object 防残留）
except Exception as _e:      # pragma: no cover
    LS = None
    print("llama_srv 加载失败:", _e)

# ---------------------------------------------------------------- 路径配置
ROOT = os.path.dirname(os.path.abspath(__file__))
MODEL_ROOT = str(_st.models_root())
ASR_ROOT = os.path.join(MODEL_ROOT, "asr")        # 语音识别模型
MT_ROOT = os.path.join(MODEL_ROOT, "mt")          # 翻译模型
RUNTIME_ROOT = os.path.join(MODEL_ROOT, "runtime")  # 运行时：ffmpeg / gpu_libs / llamacpp
GPU_LIBS = os.path.join(RUNTIME_ROOT, "gpu_libs")
FFMPEG = os.path.join(RUNTIME_ROOT, "ffmpeg.exe")
CFG_PATH = os.path.join(ROOT, "config.ini")

# 动漫专名词库（从双语字幕挖掘）
sys.path.insert(0, os.path.join(ROOT, "vocab"))
try:
    if os.environ.get("SUB_NO_DICT"):
        DNAME = None
        print("词库已禁用（SUB_NO_DICT=1）")
    else:
        import dict_names as DNAME
except Exception as _e:
    DNAME = None
    print("词库未加载:", _e)

ASR_MODELS = {
    "v3":    ("large-v3",    [os.path.join(ASR_ROOT, r"02_Whisper系\whisper\large-v3")]),
    "turbo": ("large-v3-turbo", [os.path.join(ASR_ROOT, r"02_Whisper系\whisper\large-v3-turbo")]),
    "v2":    ("large-v2",    [os.path.join(ASR_ROOT, r"02_Whisper系\whisper\large-v2")]),
    "kt":    ("kotoba-v2.2", [os.path.join(ASR_ROOT, r"02_Whisper系\whisper\kotoba-v2.2")]),
    "kt2":   ("kotoba-v2.0", [os.path.join(ASR_ROOT, r"02_Whisper系\kotoba-v2.0-ct2")]),
}
SAKURA_GLOB_DIR = os.path.join(MT_ROOT, "sakura-8b-qwen3")
QWEN_GLOB_DIR = os.path.join(MT_ROOT, "qwen3-8b-gguf")
TE_DIR = os.path.join(MT_ROOT, "text_encoders")

# 翻译模型注册表： key -> (显示名, [候选路径])
MT_MODELS = {
    "sakura": ("Sakura-8B",  [SAKURA_GLOB_DIR]),
    "gal":    ("GalTransl-7B", [os.path.join(MT_ROOT, "GalTransl-7B-v2.6-Q6_K.gguf")]),
    # 2026-01 新增：GalTransl v4 (4B) 与 Sakura-Galtransl 7B v3.7
    "gal4":   ("GalTransl-v4-4B", [os.path.join(MT_ROOT, "Galtransl-v4-4B-2601【2026-01-28】.gguf")]),
    "gal37":  ("Sakura-Galtransl-7B-v3.7", [os.path.join(MT_ROOT, "Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf")]),
    # 以下两项实测不合格（吐日文原文 / 只吐 think），已停用，勿再挂进菜单：
    # "qwen":   ("Qwen3-VL-8B", [os.path.join(TE_DIR, "Qwen3-VL-8B-Instruct-Q2_K.gguf")]),
    # "qwen4b": ("Qwen3-4B",    [os.path.join(TE_DIR, "Qwen3-4B-Q4_K_M.gguf")]),
    # Hy-MT3 是 hy_v3 架构，llama_cpp 跑不了，必须走新版 llama-server
    "hymt7":  ("Hy-MT3-7B",   [os.path.join(MT_ROOT, r"Hy-MT3-7B-Q4_K_M.gguf")]),
    "hymt":   ("Hy-MT3-30B",  [os.path.join(MT_ROOT, r"Hy-MT3-30B-A3B-IQ2.gguf")]),
    # Vulkan 后端（走 llamacpp-vk 的 llama-server，把模型放进显卡）
    "gal37vk": ("Sakura-Galtransl-7B-v3.7/VK", [os.path.join(MT_ROOT, "Sakura-Galtransl-7B-v3.7【2025-08-15】.gguf")]),
    "galvk":   ("GalTransl-7B-v2.6/VK", [os.path.join(MT_ROOT, "GalTransl-7B-v2.6-Q6_K.gguf")]),
    "gal4vk":  ("GalTransl-v4-4B/VK", [os.path.join(MT_ROOT, "Galtransl-v4-4B-2601【2026-01-28】.gguf")]),
    # 实验备用：从 ComfyUI 模型目录复制过来的通用多模态模型（文本翻译走纯文本，V08 盲测零硬错、极快）
    "qwen3vl8b": ("Qwen3-VL-8B-Instruct/Q4", [os.path.join(MT_ROOT, "Qwen3VL-8B-Instruct-Q4_K_M.gguf")]),
    "qwen3vl8bvk": ("Qwen3-VL-8B-Instruct/Q4", [os.path.join(MT_ROOT, "Qwen3VL-8B-Instruct-Q4_K_M.gguf")]),
}
VKSRV = {"bin": os.path.join(RUNTIME_ROOT, "llamacpp-vk", "llama-server.exe"),
         "port": 8099, "ngl": "99", "proc": None, "handle": None}
if os.environ.get("VK_NGL"):
    VKSRV["ngl"] = os.environ["VK_NGL"]

def _vk_kill_port(port=None):
    """停止端口上的 llama-server（兼容旧调用；实际复用/清理统一由 llama_srv 管理）。"""
    port = int(port or VKSRV.get("port", 8099))
    if LS is not None:
        try:
            LS.stop_server(port=port, log=log, force=True, tag="Vulkan翻译")
        except Exception:
            pass
    VKSRV["proc"] = None
    VKSRV["handle"] = None

def _vk_start(gguf, ctx=4096):
    """确保 Vulkan llama-server 加载指定模型：同模型复用、异模型/残留先清后起、防重复启动。
    默认端口被其他程序（如外部翻译服务）占用时，自动换一个空闲端口，避免阻塞字幕流程。"""
    global VKSRV
    if LS is None:
        raise RuntimeError("llama_srv 未加载，无法管理翻译服务")
    args = ["-c", str(ctx), "-ngl", str(VKSRV["ngl"]), "-fa", "auto",
            "-t", str(max(4, (os.cpu_count() or 8) // 2)),
            "--parallel", "1", "--no-warmup"]
    port = int(VKSRV["port"])
    try:
        h = LS.ensure_server(VKSRV["bin"], gguf, port, args,
                             timeout=180, log=log, tag="Vulkan翻译")
    except RuntimeError as exc:
        msg = str(exc)
        if "被其他程序占用" not in msg:
            raise
        alt = next((p for p in range(8100, 8121) if LS.port_listener_pid(p) is None), None)
        if alt is None:
            raise
        log(f"     [Vulkan翻译] 默认端口 {port} 被其他程序占用，改用空闲端口 {alt}")
        VKSRV["port"] = alt
        h = LS.ensure_server(VKSRV["bin"], gguf, alt, args,
                             timeout=180, log=log, tag="Vulkan翻译")
    VKSRV["handle"] = h
    VKSRV["proc"] = getattr(h, "proc", None)
    return h.port

def vk_stop():
    """用完把 Vulkan 翻译服务关掉（若是复用其他存活进程的实例则保留，避免误杀）。"""
    if LS is not None:
        try:
            h = VKSRV.get("handle")
            if h is not None:
                LS.stop_server(h, log=log, tag="Vulkan翻译")
            else:
                LS.stop_server(port=VKSRV.get("port", 8099), log=log, tag="Vulkan翻译")
        except Exception:
            pass
    VKSRV["proc"] = None
    VKSRV["handle"] = None

HYMT = {"kind": "hymt", "bin": os.path.join(RUNTIME_ROOT, "llamacpp", "llama-server.exe"),
        "port": 8097, "ngl": "99", "ncpumoe": "40", "proc": None, "handle": None}
if os.environ.get("HYMT_NGL"):        # 环境变量覆盖：0=纯CPU最稳 / 99=GPU卸载更快
    HYMT["ngl"] = os.environ["HYMT_NGL"]
if os.environ.get("HYMT_NCPUMOE"):
    HYMT["ncpumoe"] = os.environ["HYMT_NCPUMOE"]

# Hy-MT3 对长 system prompt 过敏：会拖慢十倍并吐空行，必须用短提示
HYMT_SYS = ("你是资深日语字幕组翻译 把日文译成简体中文 只输出译文 "
            "不加句号感叹号 意群之间用一个空格分隔 留拟声词 英文歌词必须译成中文")
HYMT_SYS_LYRIC = ("你是日语歌词字幕翻译 把日文译成简体中文 只输出译文 "
                  "不加句号感叹号 意群之间用一个空格分隔 留拟声词 英文歌词必须译成中文")
EN_SYS = ("你是资深字幕组翻译。把英文歌词/台词翻译成自然、口语化的简体中文，"
          "英文专名按常见音译写成中文；只输出中文译文，不要保留英文，不要解释，"
          "不要输出引号、括号注释或原文。")


def _mem_free_gb():
    """Windows 下取真实可用物理内存（GB）"""
    try:
        import ctypes

        class _MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        m = _MS()
        m.dwLength = ctypes.sizeof(_MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullAvailPhys / 1024 ** 3
    except Exception:
        return None

DEFAULT_PROMPT = ""   # 术语表，可在 config.ini 里填 prompt=...

# ---------------------------------------------------------------- 小工具
def log(*a):
    print(*a, flush=True)

def find_first(paths, require=None):
    """取第一个存在的路径；require 不为空时，还要求该目录下存在指定文件。

    避免命中「只有 config/tokenizer、缺 model.bin」的残缺 CT2 权重目录：
    本机 KoeSub 的 large-v2 目录就是这种，曾导致菜单选 v2 直接加载失败，
    而完整权重在「音视频转换文字...」那个备用路径里。
    """
    for p in paths:
        if not p or not os.path.exists(p):
            continue
        if require and not os.path.exists(os.path.join(p, require)):
            continue
        return p
    return None

def first_gguf(d):
    if not os.path.isdir(d):
        return None
    cands = [os.path.join(d, n) for n in sorted(os.listdir(d))
             if n.lower().endswith(".gguf") and "mmproj" not in n.lower()]
    return find_first(cands)

def load_cfg():
    cfg = {}
    if os.path.exists(CFG_PATH):
        for line in open(CFG_PATH, encoding="utf-8"):
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip()
    return cfg

def save_cfg(d):
    with open(CFG_PATH, "w", encoding="utf-8") as f:
        f.write("# 字幕生成器配置（可手动改，保存后下次生效）\n")
        f.write("# asr   = turbo / v3 / v2 / kt / both\n")
        f.write("# trans = none / sakura / qwen\n")
        f.write("# lang  = ja / auto\n")
        f.write("# prompt= 术语提示词（会牺牲一点时间轴精度，通常留空）\n")
        f.write("# fix   = 术语纠错表，格式：错误写法=正确写法;错误2=正确2\n")
        for k, v in d.items():
            f.write(f"{k}={v}\n")

def setup_gpu():
    """把 KoeSub 自带的 CUDA/cuDNN dll 目录注入，让 ctranslate2 能用显卡"""
    if os.path.exists(GPU_LIBS):
        os.environ["PATH"] = GPU_LIBS + ";" + os.environ.get("PATH", "")
        try:
            os.add_dll_directory(GPU_LIBS)
        except Exception:
            pass

def ts_srt(t):
    if t < 0: t = 0
    h = int(t // 3600); m = int(t % 3600 // 60); s = int(t % 60); ms = int(round((t - int(t)) * 1000))
    if ms == 1000: s += 1; ms = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def ts_short(t):
    return f"{int(t//60):02d}:{t%60:06.3f}"

# ---------------------------------------------------------------- 音轨提取
def extract_audio(src, out_wav):
    ff = FFMPEG if os.path.exists(FFMPEG) else "ffmpeg"
    cmd = [ff, "-y", "-v", "error", "-i", src, "-vn", "-map", "0:a:0",
           "-ac", "1", "-ar", "16000", "-f", "wav", out_wav]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if p.returncode != 0 or not os.path.exists(out_wav):
        raise RuntimeError("ffmpeg 抽音频失败：\n" + (p.stderr or "")[-800:])

def duration_of(wav):
    ff = FFMPEG if os.path.exists(FFMPEG) else "ffmpeg"
    p = subprocess.run([ff, "-i", wav], capture_output=True, text=True, encoding="utf-8", errors="ignore")
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", p.stderr or "")
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 0.0

# ---------------------------------------------------------------- 识别
HALLUC = [
    "ご視聴ありがとうございました", "ご視聴ありがとうございます", "チャンネル登録",
    "字幕由", "本字幕由", "谢谢观看", "請不吝點贊", "訂閱", "subscribe", "Subscribe",
    "Thanks for watching", "Thank you for watching", "Amara.org",
    "MING PAO CANADA", "轉載請註明出處", "作詞", "作曲", "編曲", "歌詞提供", "提供：",
    # 片源烧录的组标/署名（BD 片常见，逐帧 OCR 会被当成台词）
    "喵萌奶茶屋", "喵萌", "LoliHouse", "SweetSub", "千夏字幕", "澄空学园", "桜都字幕", "华盟字幕",
    "仅供交流", "请勿用于商业", "請勿用於商業", "翻譯：", "翻译：", "时轴：", "時軸：",
    "后期：", "後期：", "繁化：", "特效：", "校对：", "校對：", "压制：", "壓制：",
    # 歌曲场景的典型幻觉：whisper 听到间奏/转场就编出这些
    "次回予告", "次回预告", "下集预告", "ご覧いただきありがとうございました", "ガブッ",
    # 纯音乐区间常被凭空编出告别语（实测 20.9-22.5 无台词却出「さようなら」）
    # 「おやすみなさい」同理：PV 00:00:23 那段只有音乐，却编出一句晚安
    "さようなら", "さよなら", "バイバイ", "おやすみなさい", "おやすみ", "お休みなさい",
]

def is_junk(text):
    t = text.strip()
    if len(t) < 2:
        return True
    for h in HALLUC:
        if h.lower() in t.lower():
            return True
    # 同一字符疯狂重复
    core = re.sub(r"[\s。、，,.!?！？…\-〜～]", "", t)
    # 纯假名语气词/叹气（はぁー、はっ、ふぅ…）不是台词；但不能把 1~3 个假名的真实短句
    # （どう? / でしょ / いいよ / わかった? / かも / マジ）一刀切误杀。
    _MOAN_ONLY = r"[あぁアァうぅウゥんンムフふはハヒひヘヘホホむムえぇエェおぉオォっッー]+"
    if re.fullmatch(_MOAN_ONLY, core) and len(core) <= 3 \
            and core not in ("うん", "はい", "ええ", "ああ", "いや"):
        return True
    if len(core) >= 6 and len(set(core)) <= 2:
        return True
    return False

def post_segments(raw, total_dur):
    """去幻觉 / 去重 / 合并过碎片段"""
    segs = []
    for s in raw:
        txt = s["text"].strip()
        if is_junk(txt):
            continue
        segs.append({"start": s["start"], "end": min(s["end"], total_dur or s["end"]), "text": txt,
                     "words": s.get("words") or []})
    # 去掉整段重复（幻觉循环）
    out = []
    for s in segs:
        if out and s["text"] == out[-1]["text"] and s["end"] - out[-1]["start"] < 12:
            out[-1]["end"] = max(out[-1]["end"], s["end"])
            continue
        out.append(s)
    # 合并极短碎片
    merged = []
    for s in out:
        if merged and (s["end"] - s["start"] < 0.35 or len(s["text"]) <= 2) and s["start"] - merged[-1]["end"] < 0.4:
            merged[-1]["text"] += s["text"]
            merged[-1]["end"] = s["end"]
            continue
        if merged and len(merged[-1]["text"]) <= 2 and s["start"] - merged[-1]["end"] < 0.5:
            merged[-1]["text"] += s["text"]
            merged[-1]["end"] = s["end"]
            continue
        merged.append(dict(s))
    for s in merged:
        if s["end"] - s["start"] < 0.6:
            s["end"] = s["start"] + 0.6
    # 时间轴不重叠
    for i in range(1, len(merged)):
        if merged[i]["start"] < merged[i-1]["end"]:
            merged[i-1]["end"] = merged[i]["start"]
    return merged

def load_fixes(cfg):
    """术语纠错表： config.ini 里 fix=错误写法=正确写法;错误2=正确2"""
    pairs = {}
    for item in (cfg.get("fix") or "").split(";"):
        if "=" in item:
            k, v = item.split("=", 1)
            k = k.strip()
            if k:
                pairs[k] = v.strip()
    return pairs

def apply_fix(segs, fixes):
    if not fixes:
        return segs
    for s in segs:
        for k, v in fixes.items():
            s["text"] = s["text"].replace(k, v)
    return segs

def lead_in(segs, dt=-0.18, tail=0.06):
    """字幕比人声早 0.18 秒出现、晚 0.06 秒消失（人眼最舒服的提前量）。
    TW 的 speech_pad_ms=200 其实就是这个效果，我们自己在时间轴上补。"""
    out, prev_end = [], -1.0
    for s in segs:
        t = dict(s)
        st = max(0.0, s["start"] + dt)
        if prev_end >= 0 and st < prev_end - 0.02:
            st = max(0.0, prev_end - 0.02)      # 不许压到上一句
        en = max(st + 0.25, s["end"] + tail)
        t["start"], t["end"] = round(st, 3), round(en, 3)
        out.append(t); prev_end = t["end"]
    return out

def merge_frag(segs, max_dur=1.0, max_gap=0.35):
    """半句碎片（「と絶対」/「やりたかったの」这种）并回下一句再翻译，
    否则模型只看到半句，必翻错。只并 1 秒以内、没句末标点、紧挨着的。"""
    out = []
    for s in segs:
        if out:
            p = out[-1]
            short = (p["end"] - p["start"]) <= max_dur
            no_end = not re.search(r"[。！？!?…」]$", p["text"].strip())
            if short and no_end and (s["start"] - p["end"]) <= max_gap:
                p["text"] = p["text"].rstrip(" 　") + s["text"].lstrip(" 　")
                p["end"] = s["end"]
                continue
        out.append(dict(s))
    return out

def shift_segments(segs, dt=0.0):
    """整体平移时间轴。能量法/VAD 起点普遍比真实语音早 200-300ms，
    人眼看就是「字幕先跳出来、话还没出口」。统一往后推 dt 秒。"""
    if not dt:
        return segs
    out = []
    for s in segs:
        t = dict(s)
        t["start"] = max(0.0, s["start"] + dt)
        t["end"] = max(t["start"] + 0.2, s["end"] + dt)
        out.append(t)
    return out

def split_long(segs, max_chars=34, max_dur=8.0):
    res = []
    for s in segs:
        txt, st, en = s["text"], s["start"], s["end"]
        if (len(txt) <= max_chars and en - st <= max_dur) or (en - st <= 6.5):
            # 一句字幕里其实塞了两句：前段是短独立句，后段另起（如「見たことある／去年初出場の…」）
            # VAD 分不开、whisper 又合成一条，只能按句末标记 + 字数比例把时间切开。
            cut = 0
            if en - st >= 3.0 and len(txt) >= 12:
                lim = int(len(txt) * 0.45)
                mm = None
                for mt in re.finditer(r"(ある|いた|した|てる|た|だ|る|な|よ|ね|か|わ)(?!って|と|から|ので|けど|が|し|の|ん|[\u3040-\u30ff])", txt[:lim]):
                    if mt.end() >= 4 and len(txt) - mt.end() >= 6:
                        mm = mt
                        break
                if mm:
                    cut = mm.end()
            if cut:
                a, b = txt[:cut].strip(), txt[cut:].strip()
                tot = len(a) + len(b) or 1
                d = (en - st) * len(a) / tot
                res.append({"start": st, "end": round(st + d, 3), "text": a})
                res.append({"start": round(st + d, 3), "end": en, "text": b})
                continue
            res.append(dict(s))
            continue
        parts = re.split(r"(?<=[。！？!?…、，,])", txt)
        parts = [p for p in parts if p.strip()]
        if len(parts) <= 1:
            # 无标点：优先在助词/接续处切，别把「から」切成「ら」
            _parts, _cur = [], txt
            while len(_cur) > max_chars:
                _tgt = len(_cur) // 2
                _best, _bd = None, 999
                for _m in re.finditer(r"(から|けど|けれど|のに|ので|って|ながら|を|に|は|が|で|と|も|へ|や|ね|よ|な|の)", _cur):
                    if 4 <= _m.end() <= len(_cur) - 4:
                        _d = abs(_m.end() - _tgt)
                        if _d < _bd:
                            _best, _bd = _m.end(), _d
                if _best is None:
                    _best = min(len(_cur) - 4, max(4, _tgt))
                _parts.append(_cur[:_best])
                _cur = _cur[_best:]
            _parts.append(_cur)
            parts = _parts
        total = sum(len(p) for p in parts) or 1
        cur = st
        for p in parts:
            d = (en - st) * len(p) / total
            res.append({"start": cur, "end": cur + d, "text": p.strip()})
            cur += d
    return res

def wrap_text(txt, per_line=32, max_lines=2):
    txt = txt.strip()
    if len(txt) <= per_line:
        return txt
    parts = re.split(r"(?<=[。！？!?、，,])", txt)
    lines, cur = [], ""
    for p in parts:
        if not p:
            continue
        if len(cur) + len(p) <= per_line:
            cur += p
        else:
            if cur:
                lines.append(cur)
            cur = p
            if len(lines) >= max_lines - 1:
                break
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
    return "\n".join(lines)

_MODEL_CACHE = {}

def release_models():
    """释放所有缓存的 whisper 模型。8G 卡同时驻留 large-v3 + kotoba 会让
    ctranslate2 在 CUDA 上直接崩（静默退出，无异常），必须一个用完放一个。"""
    import gc
    for k in list(_MODEL_CACHE):
        m = _MODEL_CACHE.pop(k, None)
        try:
            m.unload_model()
        except Exception:
            pass
        del m
    gc.collect()
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass

def _drop_models(keep=None):
    """切模型前释放上一个（保留 keep）"""
    import gc
    for k in list(_MODEL_CACHE):
        if k == keep:
            continue
        m = _MODEL_CACHE.pop(k, None)
        try:
            m.unload_model()
        except Exception:
            pass
        del m
    gc.collect()
    try:
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass

def transcribe(wav, key, lang, beam=5, prompt="", progress=True, vad=True):
    from faster_whisper import WhisperModel
    name, cands = ASR_MODELS[key]
    path = find_first(cands, "model.bin")
    if not path:
        raise RuntimeError(f"[{key}] 未找到含 model.bin 的完整权重：{cands}")
    setup_gpu()
    m = _MODEL_CACHE.get(key)
    if m is None:
        _drop_models(keep=None)
        log(f"  → 加载模型 {name} …")
        for dev, ct in [("cuda", "float16"), ("cuda", "int8_float16"), ("cpu", "int8")]:
            try:
                m = WhisperModel(path, device=dev, compute_type=ct, cpu_threads=max(4, (os.cpu_count() or 8)//2))
                log(f"     设备 {dev}/{ct}")
                break
            except Exception as e:
                log(f"     {dev}/{ct} 不可用：{str(e)[:80]}")
        if m is None:
            raise RuntimeError("模型加载失败")
        _MODEL_CACHE[key] = m
    t0 = time.time()
    # kotoba 系列没有 alignment heads，开 word_timestamps 会让 ctranslate2 在 CUDA 上
    # 直接访问冲突（0xC0000005，静默退出）。
    # 原生 whisper 的词级时间戳在长静音段会严重错位（实测把「去」拖到 21s），
    # 所以时间轴统一交给能量法（align_segments），不用词时间。
    # v3 开词级时间戳：每句首尾由词的真实起止决定，比能量法准得多。
    # kotoba 系列（kt/kt2）开这个会在 CUDA 上静默崩溃，只给 v3 开。
    use_wt = (key == "v3")
    it, info = m.transcribe(wav, language=lang, task="transcribe", beam_size=beam,
                            vad_filter=vad, vad_parameters=dict(min_silence_duration_ms=250,
                                                               threshold=0.35),
                            condition_on_previous_text=False,
                            initial_prompt=prompt or None,
                            no_speech_threshold=0.5 if vad else None,
                            compression_ratio_threshold=2.2,
                            word_timestamps=use_wt)
    raw = []
    last = 0
    for s in it:
        st, en = s.start, s.end
        # 用词级时间戳削掉段首/段尾静音（VAD 段常把前一句的尾巴或大段静音包进来）
        if s.words:
            ws = [w for w in s.words if w.word.strip()]
            if ws:
                st = max(s.start, ws[0].start - 0.10)
                en = min(s.end, ws[-1].end + 0.25)
        wd = [(w.start, w.end, w.word) for w in (s.words or [])] if use_wt else []
        raw.append({"start": st, "end": en, "text": s.text, "words": wd})
        if progress and time.time() - last > 2:
            print(f"\r     识别中 {s.end:6.1f}s / {info.duration:.0f}s", end="", flush=True)
            last = time.time()
    if progress:
        print("\r" + " " * 40 + "\r", end="")
    el = time.time() - t0
    return raw, el, info


def vad_regions(wav, thr=0.5):
    """silero VAD 给的逐段人声区间（秒）。这是判「有没有人在说话」的地面真值。"""
    import wave
    import numpy as np
    from faster_whisper.vad import get_speech_timestamps, VadOptions
    with wave.open(wav) as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    ts = get_speech_timestamps(a, VadOptions(threshold=thr, min_silence_duration_ms=250,
                                             speech_pad_ms=120, min_speech_duration_ms=180))
    return [(t["start"] / sr, t["end"] / sr) for t in ts]


def vad_align(segs, wav, keep_ratio=0.30, snap=0.30, rms_keep=0.035, verbose=True):
    """用 VAD 交叉验证每条字幕：
       1) 与人声区间重叠不到 keep_ratio → 这段根本没人在说话，是配乐/间奏编出来的，丢掉；
       2) 与主导人声区间首尾差超过 snap → 把首尾吸附到人声边界（解决「话都说完了字幕还挂着」）。
    能量法分不清配乐和人声，silero 能，这一段替代了靠黑名单堵幻觉的做法。
    silero 偶尔漏掉低声台词（实测「結束いのりです」整句漏检），所以 VAD 说没人、
    但这一段人声轨音量够大（rms>rms_keep）时仍然保留 —— 两者不一致时以音量为准。"""
    import wave
    import numpy as np
    regs = vad_regions(wav)
    if not regs:
        return segs
    with wave.open(wav) as w:
        sr = w.getframerate()
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

    def rms(a, b):
        seg = audio[int(max(0, a) * sr):int(b * sr)]
        return float(np.sqrt((seg ** 2).mean())) if len(seg) else 0.0

    # 绝对阈值会把「短促轻声的台词」误杀（实测「仲良くしよう」整句被吞）：
    # 用本片所有段的能量中位数做相对阈值，取二者更宽松的一个。
    thr = rms_keep
    if segs:
        try:
            import statistics as _st
            med = _st.median([rms(x["start"], x["end"]) for x in segs])
            thr = min(rms_keep, max(0.010, med * 0.40))
        except Exception:
            pass
    out, ndrop, nfix = [], 0, 0
    for s in segs:
        hits = [(rs, re_) for (rs, re_) in regs
                if min(s["end"], re_) - max(s["start"], rs) > 0.12]
        ov = sum(min(s["end"], re_) - max(s["start"], rs) for (rs, re_) in hits)
        dur = max(0.05, s["end"] - s["start"])
        if not hits or ov < keep_ratio * dur:
            if rms(s["start"], s["end"]) < thr:
                ndrop += 1
                continue
            out.append(dict(s))
            continue
        ns, ne = min(h[0] for h in hits), max(h[1] for h in hits)
        # 段首常带着上一句的尾音（重叠只有几十毫秒），不能拿它当开口点。
        # 取“确实有足够重叠”的人声片作为主导区间，否则会把整段静音留在前面。
        strong = []
        for h in hits:
            _ov = min(s["end"], h[1]) - max(s["start"], h[0])
            if _ov >= 0.45:
                strong.append(h)
        if strong:
            # 主导区间占绝对多数时用它（段首只是上一句尾音）；
            # 多句合并段则保留最早的人声片，避免把第一句切掉。
            _main = max(strong, key=lambda h: min(s["end"], h[1]) - max(s["start"], h[0]))
            _main_ov = min(s["end"], _main[1]) - max(s["start"], _main[0])
            _all_ov = sum(min(s["end"], h[1]) - max(s["start"], h[0]) for h in hits)
            if _all_ov <= 0 or _main_ov >= 0.60 * _all_ov:
                ns = _main[0]
            else:
                ns = min(h[0] for h in strong)
            ne = max(h[1] for h in hits)
        s2 = dict(s)
        if ns - s["start"] > snap:
            s2["start"] = round(max(0.0, ns - 0.12), 3); nfix += 1
        if s["end"] - ne > snap:
            s2["end"] = round(ne + 0.15, 3); nfix += 1
        out.append(s2)
    if verbose and (ndrop or nfix):
        print("[*] 人声校验：丢弃 %d 段非人声，校正 %d 处首尾" % (ndrop, nfix))
    return out


def fix_overlap(segs, gap=0.04):
    """校正后可能出现过长时间重叠（相邻两条同时显示），压掉"""
    out = [dict(s) for s in segs]
    for i in range(len(out) - 1):
        if out[i]["end"] > out[i + 1]["start"] - gap:
            out[i]["end"] = max(out[i]["start"] + 0.4, out[i + 1]["start"] - gap)
    return out


def separate_vocals(wav, out_root=None):
    """demucs 人声分离：动画 PV/剧集 BGM 重时，VAD 会把整句判成静音。
    分离出人声轨后再识别，实测能补回被伴奏盖掉的句子。
    代价：8G 卡约 1.4 倍实时（84s 音频约 2 分钟）。"""
    import glob
    root = out_root or work_dir("sub_sep")
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(root, exist_ok=True)
    py = sys.executable
    log("[2/6] 人声分离（demucs htdemucs）…")
    t0 = time.time()
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(sys.executable) + ";" + env.get("PATH", "")
    devs = ["cpu"]
    try:
        import torch as _t
        if _t.cuda.is_available():
            devs = ["cuda", "cpu"]
    except Exception:
        pass
    cands = []
    for _dev in devs:
        log("     demucs 设备：%s" % _dev)
        shutil.rmtree(root, ignore_errors=True); os.makedirs(root, exist_ok=True)
        subprocess.run([py, "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs",
                        "-d", _dev, "-o", root, wav], check=False, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cands = glob.glob(os.path.join(root, "**", "vocals.*"), recursive=True)
        if cands:
            break
        if len(devs) > 1:
            log("     %s 分离失败（显卡/驱动），改用 CPU 重试" % _dev)
    cands = glob.glob(os.path.join(root, "**", "vocals.*"), recursive=True)
    if not cands:
        log("     分离失败，回退原音轨")
        return wav
    src = cands[0]
    dst = os.path.join(root, "vocals16.wav")
    subprocess.run([FFMPEG, "-y", "-v", "quiet", "-i", src, "-ac", "1", "-ar", "16000", dst],
                   check=False)
    if not os.path.exists(dst):
        log("     转码失败，回退原音轨")
        return wav
    log("     分离完成 %.0fs → %s" % (time.time() - t0, os.path.basename(dst)))
    return dst


def snap_energy(segs, wav, sr=16000, thr_ratio=0.18, pre=0.05, tail=0.12,
                max_head=1.2, max_tail=0.6):
    """用分离后的人声轨把人声真正起止点找出来，修「字幕比人先说话 / 话没说完就消失」。
    TW/whisper 的段时间戳是按整块音频给的，块头块尾常带 0.5-3 秒静音。"""
    import wave
    import numpy as np
    try:
        with wave.open(wav, "rb") as w:
            n = w.getnframes()
            raw = w.readframes(n)
        a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    except Exception:
        return segs
    if a.size == 0:
        return segs
    hop = int(sr * 0.01)
    if a.size < hop * 4:
        return segs
    frames = a[: a.size // hop * hop].reshape(-1, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1))
    out = []
    for sg in segs:
        st, en = sg["start"], sg["end"]
        i0, i1 = int(st * 100), min(len(rms), int(en * 100))
        if i1 - i0 < 3:
            out.append(sg); continue
        seg = rms[i0:i1]
        peak = float(np.percentile(seg, 95))
        thr = max(0.004, peak * thr_ratio)
        # 起点：段内前 1.2s 里第一个持续有声的位置
        dur = en - st
        head_end = min(i1, i0 + int(max(max_head, min(4.0, dur * 0.7)) * 100))
        ns = None
        for k in range(i0, max(i0 + 1, head_end - 4)):
            if rms[k] > thr and rms[k:k + 5].min() > thr * 0.7:
                ns = k; break
        if ns is not None:
            _ns = max(st, ns / 100.0 - pre)
            if (_ns - st) >= 0.35 and en - _ns >= 0.8 and _ns - st <= dur * 0.75:
                st = _ns
        # 终点：段尾附近最后一个有声位置
        tail_start = max(i0, i1 - 100)
        ne = None
        for k in range(min(len(rms) - 1, i1 + int(max_tail * 100)), tail_start, -1):
            if rms[k] > thr:
                ne = k; break
        if ne is not None:
            _ne = ne / 100.0 + tail
            if _ne < en - 0.35:      # 尾巴静音超过 0.35s 才收，否则保留原结尾（避免字幕闪断）
                en = max(st + 0.5, _ne)
        if en - st >= 0.5:
            sg = dict(sg, start=round(st, 3), end=round(en, 3))
        out.append(sg)
    return out


def tighten_long_segments(segs, cps=6.0, pad=0.45, min_trim=1.2, require_stop=False):
    """按日语朗读速度反推长段的真实开口点。

    TW/VAD 常把前面十几秒的静音/环境声并进下一句：段尾是准的，段首却早得多。
    只处理明显超长的段（比字数估算多 1.2 秒以上），把段首推到段尾前合理时长处。
    require_stop=True 时只处理有句末标点的单句，避免把多句合并段推晚。
    """
    out = []
    for s in segs:
        s2 = dict(s)
        text = s2.get("text") or ""
        n = len(re.sub(r"\s+", "", text))
        dur = s2.get("end", 0) - s2.get("start", 0)
        if require_stop and not re.search(r"[。！？!?]$", text.strip()):
            out.append(s2)
            continue
        if n >= 4 and dur > 0:
            est = n / cps + pad
            if dur - est > min_trim:
                s2["start"] = round(max(0.0, s2["end"] - est), 3)
        out.append(s2)
    return out


def energy_regions(d, sr, thr=0.008, min_len=0.25, hop=0.02, adaptive=True):
    """按 20ms 帧能量切出语音片。
    adaptive=True 时阈值按本段底噪自适应——动画底噪/BGM 常有 0.01~0.05 的持续能量，
    固定阈值会把整段判成「一直在说话」，句子就再也切不开了。"""
    import numpy as np
    H = max(1, int(hop * sr))
    vals = []
    for i in range(0, len(d), H):
        seg = d[i:i + H]
        if not len(seg):
            break
        vals.append((i / sr, float(np.sqrt((seg ** 2).mean()))))
    if not vals:
        return []
    if adaptive and len(vals) > 10:
        base = float(np.percentile([v for _, v in vals], 20))
        thr = max(0.004, base * 1.8)
    regions, cur = [], None
    for t, r in vals:
        if r >= thr:
            if cur is None:
                cur = [t, t + hop]
            else:
                cur[1] = t + hop
        else:
            if cur is not None and t - cur[1] > 0.35:
                if cur[1] - cur[0] >= min_len:
                    regions.append((cur[0], cur[1]))
                cur = None
    if cur is not None and cur[1] - cur[0] >= min_len:
        regions.append((cur[0], cur[1]))
    return regions


def align_segments(segs, wav, key, lang="ja", verbose=True):
    """用能量语音片校正时间轴。
    VAD 会把两个人前后的几句并成一个长段（实测 21-36s 里塞了 4 句），
    段首还带着十几秒静音。这里：
      · 段内只有一片语音 → 首尾收到语音边界（解决「时轴太早」）
      · 段内有多片且段够长 → 拆开逐片重新识别（解决两句并一句）"""
    import wave
    import numpy as np
    try:
        w = wave.open(wav)
    except Exception:
        return segs
    if w.getnchannels() != 1 or w.getsampwidth() != 2:
        w.close(); return segs
    sr = w.getframerate()
    d = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    w.close()
    if not len(d):
        return segs

    regs_all = None
    out, n_split, n_tight = [], 0, 0
    for s in segs:
        a, b = max(0.0, s["start"]), min(s["end"], len(d) / sr)
        # 优先用词级时间戳：whisper 的词时间比能量更准，还能量出句间停顿
        wd = s.get("words") or []
        if len(wd) >= 2:
            groups = [[wd[0]]]
            for w in wd[1:]:
                if w[0] - groups[-1][-1][1] > 0.60:
                    groups.append([w])
                else:
                    groups[-1].append(w)
            if len(groups) > 1:
                segs_g = [{"start": g[0][0], "end": g[-1][1],
                           "text": "".join(x[2] for x in g).strip()} for g in groups]
                segs_g = [g for g in segs_g if g["text"]]
                # 词时间在长静音段会错位，把「見たことある」拆成「見」+「たことある」；
                # 单字碎片（尤其是汉字）并到下一句开头，别让它独立成条。
                merged_g = []
                for i, g in enumerate(segs_g):
                    if len(g["text"]) <= 1 and i + 1 < len(segs_g) \
                            and segs_g[i + 1]["start"] - g["end"] > 1.0:
                        segs_g[i + 1]["text"] = g["text"] + segs_g[i + 1]["text"]
                        continue
                    merged_g.append(g)
                for g in merged_g:
                    out.append({"start": max(0.0, g["start"] - 0.06),
                                "end": g["end"] + 0.20, "text": g["text"]})
                n_split += 1
                continue
            s2 = dict(s)
            s2["start"] = max(0.0, wd[0][0] - 0.06)
            s2["end"] = wd[-1][1] + 0.20
            if abs(s2["start"] - s["start"]) > 0.2 or abs(s2["end"] - s["end"]) > 0.2:
                n_tight += 1
            out.append(s2)
            continue
        if b - a < 0.3:
            out.append(dict(s)); continue
        # 只看这一段内部的能量，避免用全局语音片把段整体拉长
        loc = energy_regions(d[int(a * sr):int(b * sr)], sr, thr=0.020, min_len=0.20, hop=0.02)
        loc = [(x + a, y + a) for (x, y) in loc]
        if not loc:
            out.append(dict(s)); continue
        # 片间最大空隙
        gaps = [loc[i + 1][0] - loc[i][1] for i in range(len(loc) - 1)]
        max_gap = max(gaps) if gaps else 0.0
        if len(loc) >= 2 and max_gap > 0.60 and (s["end"] - s["start"]) > 5.0:
            # 段里可能有好几句被 VAD 连成一段。这里只把首尾收到首/末语音片：
            # 段内重识别会把真实开口前移/后移，反而破坏整条时间轴（实测整体漂 +0.3s）。
            # 被吞掉的句子交给 gap_fill —— 它带完整上下文，时间和文本都更可靠。
            s2 = dict(s)
            s2["start"] = max(a, loc[0][0] - 0.06)
            s2["end"] = loc[-1][1] + 0.20
            out.append(s2)
            n_split += 1
            continue
        if len(loc) >= 2 and (s["end"] - s["start"]) > 4.0 and \
                len(re.sub(r"\s+", "", s["text"])) >= 12:
            # 长段里可能吞了别的句子（「見たことある／去年初出場の…」被 VAD 连成一段，
            # whisper 只转写后半）。逐片识别，原文里没有的内容就是被吞掉的那句。
            # 短句（「こんにちは」）不进来：配乐会被误当人声，拆了反而错。
            import difflib
            orig = re.sub(r"\s+", "", s["text"])
            pieces, has_new = [], False
            for (pa, pb) in loc:
                if pb - pa < 0.35:
                    continue
                tmp = os.path.join(work_dir("sub_tmp"), "sl_%d_%d.wav" % (int(pa * 1000), int(pb * 1000)))
                subprocess.run([FFMPEG, "-y", "-v", "quiet", "-i", wav, "-ss", "%.3f" % pa, "-to", "%.3f" % pb,
                                "-ac", "1", "-ar", "16000", tmp], check=False)
                got = []
                if os.path.exists(tmp):
                    try:
                        gg, _, _ = transcribe(tmp, key, lang, vad=False, progress=False)
                        got = gg
                    except Exception:
                        got = []
                    finally:
                        try: os.remove(tmp)
                        except Exception: pass
                for g in got:
                    t = g["text"].strip()
                    if len(t) < 2 or is_junk(t):
                        continue
                    st2, en2 = g["start"] + pa, g["end"] + pa
                    if en2 - st2 > 12:
                        continue
                    sim = difflib.SequenceMatcher(None, re.sub(r"\s+", "", t), orig).ratio()
                    if sim > 0.50:
                        pieces.append((st2, en2, s["text"]))
                    elif len(re.sub(r"\s+", "", t)) >= 4:
                        pieces.append((st2, en2, t))
                        has_new = True
            if has_new and pieces:
                for (st2, en2, t) in pieces:
                    out.append({"start": st2, "end": en2, "text": t})
                n_split += 1
                continue
            # 没吞句：只收紧首尾
            s2 = dict(s)
            s2["start"] = max(a, loc[0][0] - 0.06)
            s2["end"] = loc[-1][1] + 0.20
            out.append(s2)
            n_tight += 1
            continue
        # 单片（或片间只是换气）→ 只收紧首尾，不扩大
        st, en = loc[0][0] - 0.06, loc[-1][1] + 0.20
        # 收紧幅度封顶：能量片漏掉句首弱音时会把开头切掉（「ちょっとごめんね」被推到 17.3）
        if st - s["start"] > 0.80:
            st = s["start"]
        if s["end"] - en > 0.80:
            en = s["end"]
        s2 = dict(s)
        s2["start"] = max(a, st)
        s2["end"] = min(max(b, en), max(s2["start"] + 0.5, en))
        if abs(s2["start"] - s["start"]) > 0.2 or abs(s2["end"] - s["end"]) > 0.2:
            n_tight += 1
        out.append(s2)
    out.sort(key=lambda x: x["start"])
    # 段尾对、段首过早：VAD/能量把前面的配乐或气声算进了同一段，
    # 字幕比台词早好几秒（实测「見たことある…」25.1 出字、30.4 才开口）。
    # 日语朗读约 6 字/秒，用字数反推这句话实际占多久，把段首推到合理位置。
    for s in out:
        n = len(re.sub(r"\s+", "", s["text"]))
        est = n / 6.0 + 0.4
        if n >= 3 and (s["end"] - s["start"]) > est + 2.5:
            s["start"] = round(max(0.0, s["end"] - est), 3)
            n_tight += 1
    if verbose and (n_tight or n_split):
        print("[*] 时间轴校正：收紧 %d 段，拆句 %d 段" % (n_tight, n_split))
    return out


def gap_fill(wav, key, segs, lang="ja", min_gap=1.2, min_rms=0.006, verbose=True):
    """VAD 漏段补扫。
    主识别用 VAD 切开后，偶尔会把整句判成静音直接丢掉（实测：一句「逃げたー!」、
    一句「結束いのりです」整段消失）。这里找出「没有任何段覆盖、但音频确实有声」的
    区间，用不切 VAD 的方式再识别一遍，把补到的段插回时间轴。"""
    import wave
    import numpy as np
    try:
        w = wave.open(wav)
    except Exception:
        return segs
    if w.getnchannels() != 1 or w.getsampwidth() != 2:
        w.close(); return segs
    sr = w.getframerate(); n = w.getnframes()
    dur = n / sr
    d = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768
    w.close()

    cov = sorted((max(0.0, s["start"]), min(dur, s["end"])) for s in segs)
    gaps, prev = [], 0.0
    for a, b in cov:
        if a - prev >= min_gap:
            gaps.append((prev, a))
        prev = max(prev, b)
    if dur - prev >= min_gap:
        gaps.append((prev, dur))

    add = []
    for a, b in gaps:
        seg = d[int(a * sr):int(b * sr)]
        if not len(seg):
            continue
        if float(np.sqrt((seg ** 2).mean())) < min_rms:
            continue
        tmp = os.path.join(work_dir("sub_tmp"), "gap_%d_%d.wav" % (int(a * 1000), int(b * 1000)))
        subprocess.run([FFMPEG, "-y", "-v", "quiet", "-i", wav, "-ss", "%.3f" % a, "-to", "%.3f" % b,
                        "-ac", "1", "-ar", "16000", tmp], check=False)
        if not os.path.exists(tmp):
            continue
        try:
            got, _, _ = transcribe(tmp, key, lang, vad=False, progress=False)
        except Exception as e:
            if verbose:
                print("    补扫失败 %.1f-%.1fs: %s" % (a, b, str(e)[:60]))
            got = []
        finally:
            try:
                os.remove(tmp)
            except Exception:
                pass
        kept = 0
        for s in got:
            st, en = s["start"] + a, s["end"] + a
            txt = s["text"].strip()
            if len(txt) < 2:
                continue
            if is_junk(txt):
                continue                              # 感谢收看/频道订阅 这类固定幻觉
            if len(set(txt.replace("ー", ""))) <= 2 and len(txt) >= 4:
                continue                              # 「あああああ」这类纯重复 → 幻觉
            if en > dur + 0.5:                       # 越过音频尾 → 幻觉
                continue
            if (en - st) > 12 and len(txt) < 15:     # 长区间只吐出短句 → 幻觉
                continue
            if any(txt[:8] == o["text"].strip()[:8] and abs(st - o["start"]) < 3.0 for o in segs):
                continue                              # 与已有段重复
            if any(txt[:8] == o["text"].strip()[:8] and abs(st - o["start"]) < 3.0 for o in add):
                continue
            # 文本高度相似 → 同一句被补了一遍（补扫会把邻近已有句再吐一次）
            try:
                import difflib
                t0 = txt.replace(" ", "")
                if any(difflib.SequenceMatcher(None, t0, o["text"].replace(" ", "")).ratio() > 0.55
                       for o in segs):
                    continue
            except Exception:
                pass
            # 与已有段时间重叠 >0.4s → 属于同一句被切开，不是漏句（多为背景音幻觉）
            if any(min(en, o["end"]) - max(st, o["start"]) > 0.4 for o in segs):
                continue
            add.append({"start": st, "end": en, "text": txt})
            kept += 1
        if verbose and kept:
            print("    补扫 %.1f-%.1fs → %d 段" % (a, b, kept))

    if not add:
        return segs
    out = sorted(segs + add, key=lambda x: x["start"])
    print("[*] 空白补扫：补回 %d 段" % len(add))
    for s in add:
        print("    + %s-%s %s" % (ts_short(s["start"]), ts_short(s["end"]), s["text"]))
    return out

# ---------------------------------------------------------------- 输出
def write_srt(segs, path, bilingual=None):
    with open(path, "w", encoding="utf-8-sig") as f:
        for i, s in enumerate(segs, 1):
            txt = s.get("text", "")
            if bilingual is not None:
                zh = bilingual[i-1].get("text", "") if i-1 < len(bilingual) else ""
                txt = (zh + "\n" + txt) if zh else txt
            f.write(f"{i}\n{ts_srt(s['start'])} --> {ts_srt(s['end'])}\n{txt}\n\n")

def ts_ass(t):
    if t < 0:
        t = 0
    h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h:d}:{m:02d}:{s:05.2f}"

def _ass_escape(x):
    x = (x or "").replace("\r", "").replace("\n", "\\N")
    return x.replace("{", "\\{").replace("}", "\\}")

# 全局 ASS 样式模板（init/ass_global_styles.txt）：所有生成 ASS 的脚本共用，想加样式只改那个文件
try:
    from ass_style import merge_ass_styles as _merge_ass_styles
except Exception:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ass_style import merge_ass_styles as _merge_ass_styles

# 歌词分层：OP/ED 中文底部+日文顶部；BGM 日文顶部+中文紧贴其下；对白仍用 Default/JA
try:
    import lyric_layout as _lyric_layout
except Exception:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lyric_layout as _lyric_layout

# 本脚本自带的基础样式：中文底部 Default、日文顶部 JA（与全局模板同名时以全局模板为准）
_ASS_BASE_STYLES = [
    "Style: Default,方正准圆_GBK,63,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,1,0,0,0,100,100,1,0,1,1,1,2,10,10,20,1",
    "Style: JA,方正准圆_GBK,45,&H00D8D8D8,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,8,10,10,30,1",
]
ASS_STYLES = "\n".join(_merge_ass_styles(_ASS_BASE_STYLES))

ASS_HEAD = """[Script Info]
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

_JP_INTERJ = {
    "何": "什么", "なに": "什么", "えっ": "诶", "え": "诶", "あっ": "啊", "あ": "啊",
    "うん": "嗯", "いや": "不", "だめ": "不行", "待て": "等等", "おい": "喂", "ねえ": "喂",
}


def _split_speakers_text(ja: str, zh: str) -> tuple[str, str]:
    """多人同段必须在 ASS 里用 \\N 换行区分（禁止挤一行）。
    规则：1) 句尾短反应词（何!?/えっ/あっ/待て…）另起一行；
          2) 同段含多句句末标点时在标点后换行。中文尽量同步断行。"""
    ja = str(ja or "").replace("\r", "")
    zh = str(zh or "").replace("\r", "")
    if "\n" in ja or "\n" in zh:
        return ja, zh
    # 1) 句尾短反应词
    m = re.match(r"^(.{8,}?)(何|なに|えっ|え|あっ|あ|うん|いや|だめ|待て|おい|ねえ)([!?！？…。]+)$", ja)
    if m:
        head, inter, punc = m.group(1), m.group(2), m.group(3)
        zh_word = _JP_INTERJ.get(inter, inter)
        ja2 = head.rstrip() + "\n" + inter + punc
        if zh:
            zm = re.search(r"(什么|啥|诶|啊|嗯|不|不行|等等|喂)[?？!！…。]*$", zh.strip())
            if zm and zm.start() > 0:
                z0 = zh.strip()
                zh2 = z0[:zm.start()].rstrip(" ，,") + "\n" + z0[zm.start():]
            else:
                zh2 = zh.strip() + "\n" + zh_word + punc
        else:
            zh2 = zh
        return ja2, zh2
    # 1b) 问句 + 道歉/搞砸（两人对话）：何があった+すみません/しくじった
    m = re.match(r"^(.{2,14}?(?:何があった|何が起きた|どうした|大丈夫か)[?？]?)((?:すみません|ごめん|申し訳|しくじ|やらか|私が|俺が).*)$", ja)
    if m:
        ja2 = m.group(1).rstrip() + "\n" + m.group(2).strip()
        if zh:
            zm = re.search(r"(对不起|抱歉|不好意思|我搞砸|搞砸了)", zh)
            if zm and zm.start() > 0:
                z0 = zh.strip()
                zh2 = z0[:zm.start()].rstrip(" ，,") + "\n" + z0[zm.start():]
            else:
                zh2 = zh.strip()
        else:
            zh2 = zh
        return ja2, zh2
    # 2) 多句：在句末标点后断行（不含无空格的省略号）
    parts = [p for p in re.split(r"(?<=[。！？!?])(?=\S)", ja) if p.strip()]
    if len(parts) >= 2:
        ja2 = "\n".join(parts)
        zparts = [p for p in re.split(r"(?<=[。！？!?])(?=\S)", zh)] if zh else []
        zh2 = "\n".join(zparts) if len(zparts) == len(parts) else zh
        return ja2, zh2
    return ja, zh


def write_ass(segs, path, bilingual=None, force_lyric=False, total_dur=None):
    """写 ASS：对白中文底部 Default / 日文顶部 JA；
    歌词自动分层（全局样式来自 init/ass_global_styles.txt）：
      OP/ED：中文底部 LyricCN，日文顶部 LyricJP
      BGM  ：日文顶部 BgmLyricJP，中文顶部紧邻其下 BgmLyricCN
    force_lyric=True（独立歌曲/PV/--song）整首按 OP/ED 歌词样式。
    返回各歌词角色计数 {'op':n,'ed':n,'bgm':n}。
    """
    title = os.path.splitext(os.path.basename(path))[0]
    refs = None
    if bilingual is not None:
        refs = [str((b or {}).get("text") or "") for b in bilingual]
    try:
        roles = _lyric_layout.detect_roles(segs, ref_texts=refs,
                                           total_dur=total_dur, force_all=force_lyric)
    except Exception:
        roles = [""] * len(segs)
    active = set()
    for _ln in ASS_STYLES.splitlines():
        if _ln.strip().lower().startswith("style:"):
            active.add(_ln.split(":", 1)[1].split(",", 1)[0].strip().lower())

    def _pick(name, fallback):
        return name if name.lower() in active else fallback

    counts = {"op": 0, "ed": 0, "bgm": 0}
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write(ASS_HEAD.format(title=title, styles=ASS_STYLES))
        for i, s in enumerate(segs, 1):
            st, en = ts_ass(s.get("start", 0)), ts_ass(s.get("end", 0))
            role = roles[i - 1] if i - 1 < len(roles) else ""
            if role in counts:
                counts[role] += 1
            if bilingual is not None:
                ja_raw = bilingual[i-1].get("text", "") if i-1 < len(bilingual) else ""
                zh_raw = s.get("text", "")
                if role not in ("op", "ed", "bgm"):
                    ja_raw, zh_raw = _split_speakers_text(ja_raw, zh_raw)
                zh = _ass_escape(zh_raw)
                ja = _ass_escape(ja_raw)
                st_zh = _pick(_lyric_layout.style_for(role, "zh", bilingual=True), "Default") if role else "Default"
                st_ja = _pick(_lyric_layout.style_for(role, "ja", bilingual=True), "JA") if role else "JA"
                if zh:
                    f.write(f"Dialogue: 0,{st},{en},{st_zh},,0,0,0,,{zh}\n")
                if ja:
                    f.write(f"Dialogue: 0,{st},{en},{st_ja},,0,0,0,,{ja}\n")
            else:
                txt = _ass_escape(s.get("text", ""))
                if txt:
                    if role:
                        lang = "ja" if _lyric_layout.has_kana(s.get("text", "")) else "zh"
                        stl = _pick(_lyric_layout.style_for(role, lang, bilingual=False), "Default")
                    else:
                        stl = "Default"
                    f.write(f"Dialogue: 0,{st},{en},{stl},,0,0,0,,{txt}\n")
    return counts

def write_lrc(segs, path, bilingual=None, title=""):
    """LRC 歌词：双语时中/日各一行、同一时间戳。"""
    def ts(t):
        t = max(0, t or 0)
        return f"[{int(t//60):02d}:{t%60:05.2f}]"
    with open(path, "w", encoding="utf-8-sig") as f:
        if title:
            f.write(f"[ti:{title}]\n")
        f.write("[by:KoeSub]\n")
        for i, s in enumerate(segs, 1):
            t = ts(s.get("start", 0))
            if bilingual is not None:
                zh = (s.get("text") or "").replace("\n", " ").strip()
                ja = (bilingual[i-1].get("text", "") if i-1 < len(bilingual) else "").replace("\n", " ").strip()
                if zh:
                    f.write(f"{t}{zh}\n")
                if ja:
                    f.write(f"{t}{ja}\n")
            else:
                txt = (s.get("text") or "").replace("\n", " ").strip()
                if txt:
                    f.write(f"{t}{txt}\n")

def print_preview(segs, bilingual=None, title="逐句字幕预览"):
    """BAT 控制台逐条打印：时间轴 -> 换行日文 -> 换行翻译。"""
    try:
        print("\n" + "=" * 52, flush=True)
        print("  " + title + "（时间轴 / 日文 / 翻译）", flush=True)
        print("=" * 52, flush=True)
        rows = list(segs or [])
        lim = int(os.environ.get("SUB_PREVIEW_LIMIT", "0") or 0)
        if lim > 0:
            rows = rows[:lim]
        for i, s in enumerate(rows, 1):
            st = ts_srt(s.get("start", 0)).replace(".", ",")
            en = ts_srt(s.get("end", 0)).replace(".", ",")
            ja = (s.get("text") or "").strip()
            zh = ""
            if bilingual is not None and i - 1 < len(bilingual):
                zh = (bilingual[i - 1].get("text") or "").strip()
            print("\n[%d] %s --> %s" % (i, st, en), flush=True)
            print(ja, flush=True)
            if zh:
                print(zh, flush=True)
        print("\n" + "=" * 52 + "\n", flush=True)
    except Exception as e:
        print("[preview] 打印失败：%s" % e, flush=True)


def write_txt(segs, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, s in enumerate(segs, 1):
            f.write(f"[{i:03d}] {ts_short(s['start'])}-{ts_short(s['end'])} {s['text']}\n")

def write_tsv(segs, path):
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write("序号\t开始\t结束\t日文原文\t中文（人工填写）\n")
        for i, s in enumerate(segs, 1):
            ja = s["text"].replace("\t", " ").replace("\n", " ")
            f.write(f"{i}\t{ts_short(s['start'])}\t{ts_short(s['end'])}\t{ja}\t\n")

def read_tsv(path):
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        lines = [l.rstrip("\n") for l in f]
    for l in lines[1:]:
        if not l.strip():
            continue
        c = l.split("\t")
        if len(c) < 5:
            c += [""] * (5 - len(c))
        def to_t(x):
            mm, ss = x.split(":"); return int(mm) * 60 + float(ss)
        rows.append({"start": to_t(c[1]), "end": to_t(c[2]), "ja": c[3].strip(), "zh": c[4].strip()})
    return rows

# ---------------------------------------------------------------- 翻译
SAKURA_SYS_ANIME = "你是一个日剧日漫翻译模型。将日文翻译成简体中文，保持原文风格。严禁输出任何解释、严禁加引号。"
SAKURA_SYS_JAV = "你是一个专业的日语中文翻译。当前翻译的是一部JAV成人影片，请优先使用成人影视语境中的含义来翻译多义词。保持原文风格，严禁输出任何解释或带引号。"

# ============ 人设/预设 ============
# 通用约定：输入是编号列表 "1.xxx\n2.xxx"，输出同样编号列表，一行一条，不加解释
_P_HEAD = ("你是一名专业的翻译家，你的任务是把日文文本翻译成简体中文。\n"
           "逐行翻译，不要合并。严格按输入的行号对应输出，"
           "输入没有的句子绝不自行添加，输入有几行就输出几行。\n")

PRESETS = {
    "0": ("默认", "你是一个专业的日译中翻译。只输出译文，不要解释，不要加引号。一行一条，保留行号。"),

    "1": ("忠实准确", _P_HEAD +
          "### 翻译原则\n"
          "忠实准确地进行翻译。原作是伟大艺术作品，允许使用直白或粗俗的描述，"
          "不应随意删减或篡改，不应回避或淡化，以保持作品的原貌。\n"
          "严禁脑补原文没有的情节、人物、心理活动。原文说了多少就译多少。"),

    "2": ("三步精修", _P_HEAD +
          "请按以下流程翻译（内部分步思考，只输出最终结果）：\n"
          "第一步 直译：逐行直译，不遗漏不增添。\n"
          "第二步 校正：从语义语境、术语、上下文、人称、故事背景角度检查直译，修正理解偏差。\n"
          "第三步 意译润色：整合成自然流畅、符合中文表达习惯的最终译文。\n"
          "### 翻译原则\n"
          "忠实准确。允许直白措辞，不回避不淡化，保持原貌。"),

    "3": ("简洁准确", _P_HEAD +
          "翻译准确自然，忠于原文，可以使用直白的措辞，不回避不淡化，保持原文的风格，"
          "忠实准确地表现作品的原貌。译文尽量简短，适合字幕阅读。"),

    "4": ("歌词专用", _P_HEAD +
          "当前翻译的是**歌词**。要求：\n"
          "1. 保留原文的意象、留白和情绪，不要解释歌词含义，不要扩写。\n"
          "2. 一行歌词就是一行译文，不要合并成整段。\n"
          "3. 允许为押韵和节奏调整语序，但不得改变原意。\n"
          "4. 严禁脑补剧情：原文没提到的人、事、时间一律不得出现。"),

    "5": ("语音转写纠错", _P_HEAD +
          "注意：源文本来自语音转写，可能包含同音错字、错误分词、断句过碎。\n"
          "翻译前先在内部按语境修正这些错误，使其符合原本的日文意思，"
          "必要时把被切碎的短句合成完整句子再翻译。\n"
          "不要输出修改说明，只需默默修正后给出译文。"),
}

# ============ 字幕组组长人设 ============
# 风格依据：本地字幕库真实样本（千夏《大室家》、澄空《朋友的妹妹只喜欢烦我》、华盟《日常》）
_FMT_RULE = (
    "\n### 标点与断句铁律（违反即不合格）\n"
    "译文里不准出现：逗号、顿号、句号、分号、冒号、感叹号。\n"
    "意群之间用**一个空格**隔开，例如「虽然如此 但是我还是想见你」。\n"
    "不要把整句连在一起写，也不要一个意群一行地断成碎片。\n"
    "需要引号时一律用「」，不能用双引号或单引号。\n"
    "只有疑问句可以在句末加 ?，其他标点一律不准加。\n"
    "省略号…、破折号—、波浪号～、☆、♪ 可原样保留。\n"
)

_LEAD = ("你是{group}的组长，带组翻了十几年。现在由你来定这部片的翻译。\n"
         "你的审片标准：\n"
         "1. 正片：短句、口语、一句一口气读完，宁可断成两句也不要长句堆砌\n"
         "2. 歌词：保留意象和节奏，一句一行，拟声词按中文习惯写\n"
         "3. 专名：一律用中文译名，查不到就按日文含义译成中文；"
         "**严禁出现罗马音、拼音或英文字母拼写的人名**，也不要用括号附注日文原文\n"
         "4. 宁可少译一个字，也不要多加原文没有的意思\n"
         "5. 不要添加原文没有的主语、称呼和语气词（你/我/耶/哦/呢/啊）；原文没主语就别补\n"
         "6. わざわざ=特意、せっかく=好不容易；のに 要译出「结果却…」的落差\n")

_EX_ZHENG = (
    "\n### 正片范例（照着这个语感）\n"
    "「况且说我非法侵入也太冤枉了」\n"
    "「给你钥匙不是这么用的」\n"
    "「这雌小鬼」\n"
    "「是个不踩我一头不臭显摆就不善罢甘休的生物」\n"
    "「要是我在换衣服该怎么办呢」\n"
)

_EX_LYRIC = (
    "\n### 歌词范例（照着这个语感）\n"
    "「把作业抛在脑后 飞奔出去」\n"
    "「加入一些关心作为秘密调料」\n"
    "「如此稀松平常的日子」\n"
    "「却是如此不可或缺」\n"
    "「任何标记符号都难以表达」\n"
)

_EX_NOTE = (
    "\n### 注释范例\n"
    "小芥子人偶（こけし）江户时代末期开始出现的日本东北地区乡土玩具\n"
)

GROUP_PRESETS = {
    "6":  ("千夏组长", _LEAD.format(group="千夏字幕组") +
           "你的风格偏轻快萌系，四字词用得多，歌词译得活。\n" + _EX_LYRIC + _EX_ZHENG + _FMT_RULE),
    "7":  ("澄空组长", _LEAD.format(group="澄空学园") +
           "你的风格极简，一句一个意群，敢用网络语和口语，绝不用长定语。\n" + _EX_ZHENG + _FMT_RULE),
    "8":  ("华盟组长", _LEAD.format(group="华盟字幕社") +
           "你是考据派，专名注释最详实，正片用词严谨不轻浮。\n" + _EX_NOTE + _EX_ZHENG + _FMT_RULE),
    "9":  ("樱都组长", _LEAD.format(group="樱都字幕组") +
           "你的风格直白不回避，该露骨就露骨，不用委婉语替换原意。\n" + _EX_ZHENG + _FMT_RULE),
    "10": ("悠哈璃羽组长", _LEAD.format(group="悠哈璃羽字幕社") +
           "你的风格清爽利落，oped 尤其讲究，歌词优先保住韵律。\n" + _EX_LYRIC + _EX_ZHENG + _FMT_RULE),
    "11": ("总审片人",
           "你是老牌字幕组的组长，常年在日本留学，日中翻译精通，做字幕十几年。"
           "你性格一丝不苟，最讨厌瞎翻译、添油加醋、漏译错译，每一句都要按原文定稿。\n\n"
           "### 铁律（违反即不合格）\n"
           "1. 原文没有的人称和所属不许补。原文没写「我/你/他/她/他的/你的/我这里」，译文就不许出现。\n"
           "2. 「信じて」只译“相信吧”或“坚信着”，原文没有“我”，绝不译成“相信我”。\n"
           "3. 看清主语、宾语和方向，不能把“想让你看”译成“我想看”，不能把“声音传达不到”译成“传不到我这里”，不能把自动词、他动词译反。\n"
           "4. 「みたい」译出“想试着…”；「やめて」译出“不再…/停止…”；「届く」译“传达/抵达”，不擅自换成“听到”。\n"
           "5. 「それだけで」译“仅仅如此/只是这样”，不要扩写成“想想”“满脑子都是你”。\n"
           "6. 不脑补原文没有的情节、心理、人物、地点或方向；不扩写，不漏译，每个实词都要译出来。\n"
           "7. 歌词一句一行，保留意象和节奏；同一句日文出现几次，必须逐字使用同一个中文译法，不能因为上下文换个说法。\n"
           "8. 专名一律用中文译名，严禁罗马音、拼音或英文字母人名，不加括号注释。\n"
           "9. 「〜てきた」表示从过去持续到现在，必须译出“一直…到现在”；技艺、学习语境里的「覚えてきた」是“练到/学到”，不是“记住”。\n"
           "10. 句首独立成分「見たことある」「知ってる」是省略主语的谓语，必须译出来（“我见过”“我知道”），不能因为后面跟着长句就整段丢掉。\n"
           "11. 句尾「〜たら」「〜ば」「〜なら」是没有主句的条件从句，译成“如果…（的话）”“如果我说…”，不要译成“当…的时候”，也不要用“表示”；后半句在下一行时，这一行只译条件部分。\n"
           "12. 句尾「って」表示引用，必须译出“说”的意思（“妈妈说…”“听说…”），不要把引语和说话人混在一起。\n"
           "13. 「〜なんて…なくていい」是“不必/不用…”的意思，必须译出否定（“不用相信…”“没必要在意…”），不能译成“说什么都行”“都没关系”。\n\n"
           "### 标点与断句铁律\n"
           "译文里不准出现逗号、顿号、句号、分号、冒号、感叹号。意群之间用一个空格隔开。"
           "需要引号时一律用「」。只有疑问句可以在句末加 ?，其他句末不加标点。"
           "省略号…、破折号—、波浪号～、☆、♪ 原样保留。\n\n"
           "### 语感示例\n"
           "「信じて」→「相信吧」\n"
           "「君に見てほしくて待っている」→「想让你看见 我一直在等」\n"
           "「待つのはやめて進むよ」→「不再等待 向前走吧」\n"
           "「遠回りしてでも信じてみたい」→「哪怕绕远路 也想试着相信」\n"
           "「強がることだけ知りすぎていた私」→「只懂得逞强的我」\n"
           "「儚い思いずっと」→「缥缈的思念 一直都在」\n"
           "「あなたに届くようにと」→「愿能传达给你」\n"
           "「声が届かない」→「声音传达不到」\n"
           "「あなたに届く」→「能传达给你」\n"
           "「それだけで涙が出る」→「仅仅如此 眼泪就会流下」\n"
           "「儚い夢」→「缥缈的梦」\n"
           "「見たことある」→「我见过」\n"
           "「一人で覚えてきた」→「一个人练到现在」\n"
           "「お母さんは怪我するからダメって」→「妈妈说会受伤 所以不行」\n"
           "「人の言葉なんて信じなくていい」→「别人的话根本不必相信」"),
}

PRESET_ORDER = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11"]

def preset_sys(key, jav=False):
    if jav:
        return SAKURA_SYS_JAV
    if key in GROUP_PRESETS:
        return GROUP_PRESETS[key][1]
    return PRESETS.get(key, PRESETS["0"])[1]

def preset_name(key):
    if key in GROUP_PRESETS:
        return GROUP_PRESETS[key][0]
    return PRESETS.get(key, ("默认",))[0]

# ============ 输出标点规范化 ============
def fmt_zh(t):
    """字幕组排版：逗号顿号冒号转空格断意群，句号感叹号删除，引号转「」，问号统一半角"""
    if not t:
        return t
    t = t.strip()
    for a, b in [('“', '「'), ('”', '」'), ('‘', '「'), ('’', '」'),
                 ('"', '「'), ('《', '「'), ('》', '」')]:
        t = t.replace(a, b)
    # 句号/感叹号：句内句读转空格（保留句子分段），句末删除；小数点保住
    t = re.sub(r"(?<=[\u4e00-\u9fffA-Za-z0-9」』）)])(?:。|！|!)(?=[\u4e00-\u9fffA-Za-z0-9「『（(])", " ", t)
    t = re.sub(r"(?<!\d)\.(?!\d)", "", t)
    t = t.replace("。", "").replace("．", "")
    t = t.replace("！", "").replace("!", "")
    # 逗号顿号分号冒号：变成空格断意群
    for ch in "，,、；;：:":
        t = t.replace(ch, " ")
    # 中文之间的空格保留（意群分隔），合并多余空格
    t = t.replace("　", " ").replace("\u00a0", " ")
    t = re.sub(r"[ \t]{2,}", " ", t)
    # 标点造成的首尾空格
    t = t.strip()
    # 问号统一半角
    t = t.replace("？", "?")
    t = re.sub(r"\?{2,}", "?", t)
    # 连续波浪号只留一个（如「好的～～」→「好的～」）；「～」作为语气拖长，不重复堆叠
    t = re.sub(r"[～~]{2,}", "～", t)
    return t.strip()

# ============ 中文意群空格 ============
# 模型偶尔会把整句中文连成一串；字幕组排版要求意群之间留空格。
# 这里只做高置信度切分：不增删任何字，只插空格。
_ROLE_WORDS = (
    "大魔法使", "圣骑士", "魔法师", "魔法使", "勇者", "战士", "僧侣",
    "剑士", "骑士", "神官", "盗贼", "弓手", "魔王",
)
_ROLE_RE_CACHE = (None, None)


def _role_re():
    """角色职业 + 已知角色名：只在「职业后面紧跟本番角色名」时断。"""
    global _ROLE_RE_CACHE
    names = set()
    if DNAME:
        for _d in (getattr(DNAME, "TERMS", {}), getattr(DNAME, "FULL", {})):
            for _v in _d.values():
                _v = str(_v).strip()
                if re.fullmatch(r"[\u4e00-\u9fff]{2,8}", _v):
                    names.add(_v)
    key = tuple(sorted(names))
    if _ROLE_RE_CACHE[0] == key:
        return _ROLE_RE_CACHE[1]
    role_pat = "|".join(map(re.escape, sorted(_ROLE_WORDS, key=len, reverse=True)))
    if names:
        name_pat = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
        pat = rf"(?<!大)(?<=[\u4e00-\u9fff])(?=(?:{role_pat})(?=(?:{name_pat})))"
    else:
        # 没有本番人名时宁可不切，避免把「实习魔法师」切成「实习 魔法师」
        pat = r"(?!)"
    _ROLE_RE_CACHE = (key, re.compile(pat))
    return _ROLE_RE_CACHE[1]


_ZH_EN_PHRASES = [
    (r"(?<![A-Za-z])party\s*time(?![A-Za-z])", "派对时间"),
    (r"(?<![A-Za-z])party\s*night(?![A-Za-z])", "派对之夜"),
    (r"(?<![A-Za-z])babyrinth(?![A-Za-z])", "宝贝迷宫"),
    (r"(?<![A-Za-z])abnormal\s*rolling(?![A-Za-z])", "异常翻滚"),
    (r"(?<![A-Za-z])labyrinth(?![A-Za-z])", "迷宫"),
    (r"(?<![A-Za-z])paradigm(?![A-Za-z])", "范式"),
    (r"(?<![A-Za-z])paradise(?![A-Za-z])", "乐园"),
    (r"(?<![A-Za-z])party(?![A-Za-z])", "派对"),
    (r"(?<![A-Za-z])pose(?![A-Za-z])", "姿势"),
    (r"(?<![A-Za-z])the(?![A-Za-z])", "那个"),
    (r"(?<![A-Za-z])night(?![A-Za-z])", "夜"),
    (r"(?<![A-Za-z])dream(?![A-Za-z])", "梦"),
    (r"(?<![A-Za-z])love(?![A-Za-z])", "爱"),
    (r"(?<![A-Za-z])yeah(?![A-Za-z])", "耶"),
    (r"(?<![A-Za-z])yes(?![A-Za-z])", "是"),
    (r"(?<![A-Za-z])no(?![A-Za-z])", "不"),
    (r"(?<![A-Za-z])oh(?![A-Za-z])", "哦"),
    (r"(?<![A-Za-z])baby(?![A-Za-z])", "宝贝"),
    (r"(?<![A-Za-z])world(?![A-Za-z])", "世界"),
    (r"(?<![A-Za-z])time(?![A-Za-z])", "时间"),
]


def localize_zh_english(t, en=None):
    """中文译文里的英文残留要中文化：固定短语优先，未知残留交给英文翻译器兜底。"""
    if not t or not re.search(r"[A-Za-z]", str(t)):
        return t
    s = str(t)
    for pat, rep in _ZH_EN_PHRASES:
        s = re.sub(pat, rep, s, flags=re.I)
    if re.search(r"[A-Za-z]", s) and en is not None:
        def _rep(m):
            w = m.group(0).strip()
            try:
                z = en(w) if callable(en) else en.en(w)
            except Exception:
                z = ""
            z = re.sub(r"[A-Za-z]+", "", z or "").strip(" ，,。.!！")
            return z or w
        s = re.sub(r"[A-Za-z][A-Za-z'’\- ]*[A-Za-z]", _rep, s)
    s = re.sub(r"[ \t]{2,}", " ", s).strip()
    return s


def respace_zh(t):
    """给中文译文补意群空格；只插入空格，不改字。"""
    if not t:
        return t
    lines = str(t).split("\n")
    out = []
    for line in lines:
        x = line.strip()
        if not x:
            out.append(x)
            continue
        x = re.sub(r"[～~]{2,}", "～", x)
        x = re.sub(r"[ \t]{2,}", " ", x)
        # 省略号后断一句（行首的省略号不断）
        x = re.sub(r"(?<=.)(…{2,})(?=[\u4e00-\u9fff])", r"\1 ", x)
        # 问号、波浪线、破折号后接新句（行首问号不处理）
        x = re.sub(r"(?<=.)(\?)(?=[\u4e00-\u9fff])", r"\1 ", x)
        x = re.sub(r"([～~])(?=[\u4e00-\u9fff])", r"\1 ", x)
        x = re.sub(r"(—{2,})(?=[\u4e00-\u9fff])", r"\1 ", x)
        # 职业 + 角色名（勇者辛美尔战士艾森…）
        x = _role_re().sub(" ", x)
        # 叫某人的名字 + 是……
        x = re.sub(r"(叫[^\s，。！？!?]{1,8})(是)", r"\1 \2", x)
        # 句末语气词后接新句（不切“啊哈哈/哎呀/好啦好啦”这类感叹）
        x = re.sub(
            r"([呢啊吧哦嘛呀哟啦])(?=(?:这|那|真|你|我|他|她|我们|你们|他们|不过|但|可|就|还|又|原来|明明|反正|所以|因为|毕竟|所|不|没|要|会|能))",
            r"\1 ", x,
        )
        # 转折/因果/递进连词
        x = re.sub(
            r"(?<=[\u4e00-\u9fff])(?=(?:但是|所以|因此|于是|然后|而且|并且|另外|同时|其实))",
            " ", x,
        )
        # 只切“也是原因/也是因为”这类真正的后半句
        x = re.sub(
            r"(?<!那)(?<!这)(?<!我)(?<!你)(?<!他)(?<!她)(?<!它)"
            r"(?<=[\u4e00-\u9fff])(?=也是(?:原因|因为|这样|那样|如此))",
            " ", x,
        )
        # 更明确的谓词/补语边界
        x = re.sub(r"(?<=了)(?=竟然|居然|结果)", " ", x)
        x = re.sub(r"(?<=见到)(?=这么|那么)", " ", x)
        x = re.sub(r"(?<=则是)(?=为)", " ", x)
        x = re.sub(r"(?<=[\u4e00-\u9fff])(?=就(?:只顾|只能|就能|就会|就要|想))", " ", x)
        # 句首引导语后断
        leads = ("听说", "据说", "我预计", "你应该知道", "我可不打算",
                 "我觉得", "我认为", "我打算")
        x = re.sub(
            r"(%s)(?=[\u4e00-\u9fff])" % "|".join(
                map(re.escape, sorted(leads, key=len, reverse=True))),
            r"\1 ", x,
        )
        # “对……来说”后断
        x = re.sub(r"(?<=来说)(?=[\u4e00-\u9fff])", " ", x)
        # “说”后接人称代词
        x = re.sub(r"(?<=说)(?=[我你他她])", " ", x)
        # 重复短语分写：好爽好爽一直好爽 → 好爽 好爽 一直好爽；去了去了 → 去了 去了
        x = re.sub(
            r"([\u4e00-\u9fff]{2,4})\1+(?=(?:一直|不停|不断|还|又|都|也|就|真的|果然|确实))",
            lambda m: " ".join([m.group(1)] * (len(m.group(0)) // len(m.group(1)))) + " ",
            x,
        )
        x = re.sub(
            r"([\u4e00-\u9fff]{2,4})\1+",
            lambda m: " ".join([m.group(1)] * (len(m.group(0)) // len(m.group(1)))),
            x,
        )
        x = re.sub(r" {2,}", " ", x).strip()
        out.append(x)
    return "\n".join(out)

class Translator:
    def __init__(self, kind="sakura", jav=False, preset="0", n_ctx=4096):
        self.kind = kind
        self.preset = preset
        self._jav = jav
        self.lyric_mode = False          # --song / 歌名命中时整段强制走歌词译法
        self._lyric_sys_cache = None
        self.llm = None
        self.sys = preset_sys(preset, jav)
        # 本地字幕组风格记忆（从推荐字幕对比沉淀）：只给 GalTransl/Sakura 系模型追加；
        # Hy-MT3 对长 system prompt 过敏，保持短提示不动。
        if kind not in ("hymt", "hymt7"):
            try:
                import style_memory as _SM
                _sfx = _SM.prompt_suffix()
                if _sfx:
                    self.sys = self.sys.rstrip() + "\n\n" + _sfx
                    log(f"     [翻译风格] 已加载本地字幕组风格记忆：{_SM.style_summary()}")
            except Exception as _se:
                log(f"     [翻译风格] 风格记忆加载失败（忽略）：{_se}")
        if kind in ("hymt", "hymt7"):
            self.sys = HYMT_SYS_LYRIC if preset in ("4",) else HYMT_SYS
            disp, cands = MT_MODELS[kind]
            gguf = find_first(cands)
            if not gguf:
                raise RuntimeError(f"找不到翻译模型 {disp}（{kind}）")
            if not os.path.isfile(HYMT["bin"]):
                raise RuntimeError(f"找不到 llama-server：{HYMT['bin']}\n"
                                   "Hy-MT3 是 hy_v3 架构，需要 llama.cpp b10005 以上的独立程序，"
                                   "下载 llama-b12864-bin-win-cpu-x64.zip 解压到 models\\runtime\\llamacpp 目录")
            self._start_hymt(gguf)
            self._gguf = gguf
        elif kind.endswith("vk") and kind[:-2] in MT_MODELS:
            disp, cands = MT_MODELS[kind]
            gguf = None
            for c in cands:
                gguf = c if os.path.isfile(c) else first_gguf(c)
                if gguf: break
            if not gguf:
                raise RuntimeError(f"找不到翻译模型 {disp}（{kind}）")
            log(f"  → 加载翻译模型 {os.path.basename(gguf)}  Vulkan/GPU …")
            t0 = time.time()
            self._vkport = _vk_start(gguf)
            log(f"     加载完成 {time.time()-t0:.1f}s（Vulkan）")
        elif kind in MT_MODELS:
            disp, cands = MT_MODELS[kind]
            gguf = None
            for c in cands:
                gguf = c if os.path.isfile(c) else first_gguf(c)
                if gguf: break
            if not gguf:
                raise RuntimeError(f"找不到翻译模型 {disp}（{kind}）")
            from llama_cpp import Llama
            log(f"  → 加载翻译模型 {os.path.basename(gguf)}  预设={PRESETS.get(preset,('?',''))[0]} …")
            t0 = time.time()
            kw = dict(model_path=gguf, n_ctx=n_ctx, verbose=False, logits_all=False)
            # galtransl 之前实测要用 GPU 才快；能上就上
            try:
                import llama_cpp
                if llama_cpp.llama_supports_gpu_offload():
                    kw.update(n_gpu_layers=-1, offload_kqv=True)
                else:
                    kw.update(n_threads=max(4, (os.cpu_count() or 8) // 2))
            except Exception:
                kw.update(n_threads=max(4, (os.cpu_count() or 8) // 2))
            self.llm = Llama(**kw)
            log(f"     加载完成 {time.time()-t0:.1f}s")

    def _start_hymt(self, gguf):
        import time as _t
        self._gguf = gguf
        if LS is None:
            raise RuntimeError("llama_srv 未加载，无法管理 Hy-MT3 服务")
        _free = _mem_free_gb()
        if _free is not None and _free < 5.0:
            log(f"     ⚠ 可用内存只有 {_free:.1f}GB，Hy-MT3 至少要 5GB 空闲，否则服务会静默崩溃")
        args = ["-c", "2048", "-t", "6", "--jinja", "-fa", "auto", "--no-warmup",
                "--parallel", "1", "-ngl", str(HYMT["ngl"]), "--n-cpu-moe", str(HYMT["ncpumoe"])]
        h = LS.ensure_server(HYMT["bin"], gguf, HYMT["port"], args,
                             timeout=900, log=log, tag="Hy-MT3")
        HYMT["handle"] = h
        HYMT["proc"] = getattr(h, "proc", None)
        if h.proc is None:
            # 复用了一个已运行的实例，没有本地 Popen 句柄
            log(f"     Hy-MT3 服务已就绪（复用 PID {h.pid}）")
        return

    def _hymt_chat(self, user, max_tokens=256):
        try:
            return self._hymt_raw(user, max_tokens)
        except Exception as e:
            log(f"\n     ⚠ Hy-MT3 服务中断（{type(e).__name__}），重启后重试 …")
            self.close()
            time.sleep(2)
            self._start_hymt(self._gguf)
            return self._hymt_raw(user, max_tokens)

    def _hymt_raw(self, user, max_tokens=256):
        import json as _json, urllib.request as _ur
        body = _json.dumps({"prompt": (f"<|im_start|>system\n{self.sys}<|im_end|>\n"
                                       f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n"),
                            "n_predict": max_tokens, "temperature": 0.25,
                            "top_p": 0.9, "repeat_penalty": 1.05,
                            "stop": ["\n\n", "</s>", "<|im_end|>"]}).encode()
        req = _ur.Request(f"http://127.0.0.1:{HYMT['port']}/completion", data=body,
                          headers={"Content-Type": "application/json"})
        with _ur.urlopen(req, timeout=900) as r:
            return _json.loads(r.read()).get("content", "")

    def close(self):
        if getattr(self, "_vkport", None):
            try:
                vk_stop()
            except Exception:
                pass
            self._vkport = None
        h = HYMT.get("handle")
        if LS is not None:
            try:
                if h is not None:
                    LS.stop_server(h, log=log, tag="Hy-MT3")
                elif HYMT.get("proc") is not None:
                    LS.stop_server(port=HYMT["port"], log=log, tag="Hy-MT3")
            except Exception:
                pass
        else:
            p = HYMT.get("proc")
            if p and p.poll() is None:
                p.terminate()
                for _ in range(20):
                    if p.poll() is not None:
                        break
                    time.sleep(0.5)
                if os.name == "nt":
                    subprocess.run([_taskkill_exe(), "/F", "/T", "/PID", str(p.pid)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        HYMT["proc"] = None
        HYMT["handle"] = None

    def _chat(self, user, max_tokens=1024, timeout=600):
        if getattr(self, "_vkport", None):
            import json as _j, urllib.request as _u
            prompt = (f"<|im_start|>system\n{self.sys}<|im_end|>\n"
                      f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n")
            # 采样参数必须和 llama_cpp 默认一致，否则同一模型会给出风格不同的译文
            body = _j.dumps({"prompt": prompt, "n_predict": max_tokens,
                             "temperature": 0.1, "top_k": 40, "top_p": 0.95,
                             "repeat_penalty": 1.0, "presence_penalty": 0.0,
                             "frequency_penalty": 0.0, "cache_prompt": True,
                             "stop": ["<|im_end|>", "<|endoftext|>"]}).encode()
            req = _u.Request(f"http://127.0.0.1:{self._vkport}/completion", data=body,
                             headers={"Content-Type": "application/json"})
            with _u.urlopen(req, timeout=timeout) as r:
                return _j.loads(r.read().decode("utf-8")).get("content", "")
        if self.kind in ("hymt", "hymt7"):
            return self._hymt_chat(user, max_tokens)
        prompt = (f"<|im_start|>system\n{self.sys}<|im_end|>\n"
                  f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n")
        r = self.llm(prompt, max_tokens=max_tokens, temperature=0.1,
                     stop=["<|im_end|>", "<|endoftext|>"], echo=False)
        out = r["choices"][0]["text"] if r and r.get("choices") else ""
        return out

    def _lyric_system(self):
        """歌词专用 system：预设提示 + 本地歌词语气规则（不混入对话风格记忆）。"""
        if self._lyric_sys_cache is not None:
            return self._lyric_sys_cache
        base = preset_sys(self.preset, getattr(self, "_jav", False))
        try:
            import style_memory as _SM
            _lf = _SM.lyric_prompt_suffix()
            if _lf:
                base = base.rstrip() + "\n\n" + _lf
                log(f"     [歌词译法] 已加载 {_SM.lyric_style_summary()}")
        except Exception as _le:
            log(f"     [歌词译法] 加载失败（忽略）：{_le}")
        self._lyric_sys_cache = base
        return base

    def _looks_like_lyric_batch(self, texts):
        """判断一批文本是否像 OP/ED/插曲：短句、几乎无句末标点、假名比例高、无敬语对话特征。"""
        if getattr(self, "lyric_mode", False):
            return True
        return _lyric_layout.looks_like_lyric_batch(texts)

    def _style_hint(self, texts):
        """取本地字幕组参照语料里最相似的译法，作为本轮翻译的语气参考。"""
        if self.kind in ("hymt", "hymt7"):
            return ""
        try:
            import style_memory as _SM
            return _SM.hint_block(list(texts))
        except Exception:
            return ""

    def __call__(self, text):
        _lyr = (self.kind not in ("hymt", "hymt7")
                and bool(getattr(self, "lyric_mode", False)))
        if _lyr:
            old_sys = self.sys
            self.sys = self._lyric_system()
            try:
                q = ("以下是一句歌词/OP/ED，请结合歌曲语境译成自然、有画面感的中文歌词，"
                     "只输出译文，不解释：\n" + text)
                return fmt_zh(clean_mt(self._chat(q, 256)))
            finally:
                self.sys = old_sys
        q = text if self.kind in ("hymt", "hymt7") else f"直接翻译以下日文：\n{text}"
        if self.kind not in ("hymt", "hymt7"):
            _hb = self._style_hint([text])
            if _hb:
                q = _hb + q
        return fmt_zh(clean_mt(self._chat(q, 256)))

    def en(self, text):
        """外文（英文/韩文等）歌词/台词专用：强制译成简体中文，不允许模型照抄原文。"""
        old_sys = self.sys
        self.sys = EN_SYS
        try:
            q = ("把下面外文（英文/韩文等）歌词/台词翻译成自然的简体中文，只输出中文译文，"
                 "不要保留原文，不要解释：\n" + text)
            for attempt in range(3):
                out = fmt_zh(clean_mt(self._chat(q, 256)))
                has_cjk = bool(re.search(r"[\u4e00-\u9fff]", out or ""))
                if not has_cjk:
                    q = ("必须译成简体中文，不许照抄原文；只输出中文译文，不要解释：\n" + text)
                    continue
                # 模型偶尔保留一个外文专名/原文词：删掉拉丁词与韩文，保证中文轨没有整句外文
                clean = re.sub(r"(?:[A-Za-z][A-Za-z0-9'’\-]*|[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]+)", "", out)
                clean = re.sub(r"\s{2,}", " ", clean).strip(" ，,、;；")
                if len(clean) >= 2:
                    return clean
                q = ("必须译成简体中文，不许照抄原文；只输出中文译文，不要解释：\n" + text)
            return ""
        finally:
            self.sys = old_sys

    def batch(self, texts):
        """批量翻译，编号对齐。失败返回空串由上层回落。"""
        if not texts:
            return []
        if self.kind == "hymt":
            # 30B MoE 批量反而慢，且编号格式会被 stop 截断，逐句
            return [self(t) for t in texts]
        if len(texts) == 1:
            return [self(texts[0])]
        _lyr = (self.kind not in ("hymt", "hymt7")
                and self._looks_like_lyric_batch(texts))
        body = "\n".join(f"{i}.{t}" for i, t in enumerate(texts, 1))
        if _lyr:
            log(f"     [歌词译法] 本批 {len(texts)} 句按 OP/ED 歌词规则翻译")
            _q = ("以下是一段歌词/OP/ED，请先通读整段理解情绪与叙事，再逐句译成自然、有画面感的中文歌词；"
                  "必须保持原行数与编号一一对应，不合并、不拆分、不解释：\n" + body
                  + f"\n\n请输出 {len(texts)} 行编号译文，格式：1.中文")
        else:
            _q = body + f"\n\n请输出 {len(texts)} 行编号译文，格式：1.中文"
            _hb = self._style_hint(texts)
            if _hb:
                _q = _hb + _q
        if _lyr:
            _old_sys = self.sys
            self.sys = self._lyric_system()
            try:
                raw = self._chat(_q, 2048)
            finally:
                self.sys = _old_sys
        else:
            # 普通台词批量：按行数收紧 n_predict（8 句约 300–500 token），并设 150s 超时；
            # 之前固定 2048 token + 600s 超时，遇到模型复读会单批卡 90–160s，看起来像“卡死”。
            _cap = min(1024, max(384, 72 * len(texts)))
            try:
                raw = self._chat(_q, _cap, timeout=150)
            except Exception:
                return []
        got = {}
        for line in raw.splitlines():
            m = re.match(r"^\s*(\d{1,3})\s*[.、)．]\s*(.+?)\s*$", line)
            if m:
                got[int(m.group(1))] = clean_mt(m.group(2))
        return [fmt_zh(got.get(i, "")) for i in range(1, len(texts) + 1)]

def clean_mt(t):
    t = (t or "").strip()
    # Hy-MT 等模型的特殊控制符：<|im end|> / <|_|> / <||> 等，绝不能进字幕
    t = re.sub(r"<\|[^>]*\|?>", "", t)
    t = re.sub(r"<\|[^>]*>", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = re.sub(r"^(?:翻译结果|翻译|中文|译文)[：:]\s*", "", t)
    # 模型自带的行号标记：第1行 / 1. / 1、
    t = re.sub(r"^第\s*\d+\s*行\s*[：:.、]?\s*", "", t)
    # Hy-MT3 30B 逐句模式偶尔吐出列表序号：'1 历经…' / '1-每天…' / '2-……'
    # 只在行首是孤立短数字+分隔时剥掉，不动正文里的数字（如"週に2回"）
    t = re.sub(r"^\s*\d{1,2}\s*[-–—]\s*", "", t)
    t = re.sub(r"^\s*\d{1,2}\s+(?=[\u4e00-\u9fff])", "", t)
    t = t.strip().strip('"“”「」『』')
    t = t.split("\n")[0].strip() if "\n" in t and len(t.split("\n")[0]) > 1 else t
    return t.strip()

_LATIN = re.compile(r"[A-Za-z]{2,}[A-Za-z0-9'’\-]*")

def _has_latin(t):
    """译文里混进罗马音/英文拼写的人名——字幕组不会这么写，判不合格"""
    return bool(_LATIN.search(t or ""))

def _strip_latin(t):
    """兜底：宁可删掉也不让罗马音进字幕"""
    t = _LATIN.sub("", t or "")
    t = re.sub(r"[「」]{2,}", "", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" 「」（）()")
    return t

def _suspicious(src, zh):
    """译文可疑：空 / 长度离谱 / 还是日文假名 / 带解释性文字 / 批量塌缩"""
    if not zh:
        return True
    if KANA.search(zh):
        return True
    if len(zh) > max(20, len(src) * 3.2):
        return True
    # 原文较长但译文只有 1-2 字（批量时模型吐"中文""译文"这类残渣）
    # 注意：6 个假名可能就是一个词（スティール→偷窃、クロスバー→横杆），不能按 6 字门槛误杀短词
    _src_core = re.sub(r"[\s。、，,.!?！？…「」『』（）()]", "", str(src or ""))
    if len(_src_core) >= 10 and len(zh) <= 2:
        return True
    if re.search(r"^(中文|译文|翻译|原文|答案)$", zh):
        return True
    if re.search(r"(翻译|译文|原文|注意|说明)[：:]", zh):
        return True
    return False

def _is_korean_text(t):
    """判断是否为韩文（歌词/台词），例如英文混唱里的低女声韩文句。"""
    s = (t or "").strip()
    if not s:
        return False
    hangul = len(re.findall(r"[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]", s))
    kana = len(re.findall(r"[\u3040-\u30ff]", s))
    cjk = len(re.findall(r"[\u4e00-\u9fff]", s))
    return hangul >= 4 and hangul > cjk * 2 and kana == 0


def _is_english_text(t):
    """判断是否为外文（英文/韩文，歌词/台词）而不是日文或中文。"""
    s = (t or "").strip()
    if not s:
        return False
    if _is_korean_text(s):
        return True
    kana = len(re.findall(r"[\u3040-\u30ff]", s))
    latin = len(re.findall(r"[A-Za-z]", s))
    cjk = len(re.findall(r"[\u4e00-\u9fff]", s))
    # 英文歌词里偶尔夹一个日文词（It's a broken story アウトロープ）仍按英文处理
    if kana and latin < kana * 2:
        return False
    return latin >= 4 and latin > cjk * 2


def _is_noise(src):
    """识别噪音：只过滤极短的单字语气；英文歌词不能当噪音丢掉。"""
    s = src.strip()
    if not s or len(s) > 14:
        return False
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", s):
        return False
    words = re.findall(r"[A-Za-z']+", s)
    # me / goo / ah / oh 这类单个短语气词才是噪音；
    # “We'll make it!”“my will”必须保留并翻译。
    if len(words) <= 1 and len(s) <= 5:
        return True
    return False

def _translate_one(tr, text, en_tr=None):
    """英文歌词优先走 Hy-MT3 英译中；没有专用引擎时才退回主翻译器。"""
    if _is_english_text(text):
        for engine in (en_tr, tr):
            fn = getattr(engine, "en", None) if engine is not None else None
            if fn:
                try:
                    out = fn(text)
                    if out:
                        return out
                except Exception:
                    continue
    return tr(text)


def _ja_sentence_parts(text):
    """按日文句末标点切句（保留标点在各自句尾），用于保证译文在分段处有空格。"""
    s = (text or "").strip()
    if not s:
        return []
    parts = [p.strip() for p in re.split(r"(?<=[。！？!?])(?=\S)", s) if p.strip()]
    return parts if len(parts) >= 2 and all(len(p) >= 2 for p in parts) else []


def _translate_ja_parts(tr, text, en_tr=None):
    """逐句翻译同一行里的多个日文句子，再用空格拼回（只用于分段处缺空格的兜底）。"""
    parts = _ja_sentence_parts(text)
    if not parts:
        return None
    outs = []
    for p in parts:
        if _is_english_text(p):
            z = _translate_one(tr, p, en_tr)
        elif DNAME:
            _pt, _tb = DNAME.protect(p)
            z, _m = DNAME.restore(tr(_pt), _tb)
            if _m:
                _p2, _t2 = DNAME.protect_plain(p)
                z, _ = DNAME.restore(tr(_p2), _t2)
        else:
            z = _translate_one(tr, p, en_tr)
        z = (z or "").strip()
        if not z:
            return None
        outs.append(z)
    return " ".join(outs)


def _unify_repeated_source(out, src_texts, tr=None, en_tr=None):
    """同一句日文在片中出现多次时强制统一译法：优先多数译法，平票取最完整（最长）的，再取最早出现的。
    不单独重译短句，避免单句丢失ずっと/语境导致漏译。"""
    import collections
    groups = {}
    for i, (raw, o) in enumerate(zip(src_texts, out)):
        if o.get("tm") or o.get("bad") or _is_noise(raw):
            continue
        key = re.sub(r"\s+", "", raw or "")
        if key:
            groups.setdefault(key, []).append(i)
    fixed = 0
    for _key, idxs in groups.items():
        if len(idxs) < 2:
            continue
        zs = [(out[i].get("text", ""), i) for i in idxs if out[i].get("text")]
        if len({z for z, _ in zs}) <= 1:
            continue
        cnt = collections.Counter(z for z, _ in zs)
        raw0 = src_texts[idxs[0]]
        def _added_pron(z):
            n = 0
            if "我" not in raw0 and "我" in z: n += 1
            if "你" not in raw0 and "你" in z: n += 1
            if "他" not in raw0 and "她" not in raw0 and ("他" in z or "她" in z): n += 1
            return n
        best = max(zs, key=lambda zi: (cnt[zi[0]], -_added_pron(zi[0]), len(zi[0]), -zi[1]))[0]
        for i in idxs:
            if out[i].get("text"):
                out[i]["text"] = best
        fixed += 1
    if fixed:
        print(f"\r     重复句统一译法：{fixed} 组", flush=True)


_PAIR_NEXT = re.compile(r"^(?:私|僕|俺|わたし|あなた|君|きみ|それ|これ|あれ|そんな|こんな|だから|だけど|でも|しかし|そして|それで|そこで)")
_PAIR_END_BAD = re.compile(r"[？?！!]\s*$")
# 条件从句结尾（缺主句，需要和下一行合起来理解）
_COND_END = re.compile(r"(?:たら|れば|なら|ば)[。…\s]*$")
# 请求/疑问结尾（常是被字幕拆开的同一句后半段）
_REQ_END = re.compile(r"(?:か|くれ|ください|もらえ|ほしい|いい|大丈夫)[。…？?\s]*$")


def _norm_len(t):
    """去掉标点/空白后的有效字数，用于检查译文是否异常缩水或膨胀。"""
    return len(re.sub(r"[\s。、，,.!?！？…・ー「」『』\"'（）()]", "", t or ""))


def _ratio_bad(src, zh):
    """批量翻译串行/漏行的硬警报：译文相对原文长度明显不成比例。
    7B 模型在长批次里会把相邻两行并成一句重排，行数仍然对得上但语义错位；
    这里一旦发现某行缩水到原文 32% 以下，就把整批退回逐句重译。"""
    sl, zl = _norm_len(src), _norm_len(zh)
    if sl < 5:
        return False
    return zl == 0 or zl < max(2, sl * 0.32) or zl > max(sl * 2.3, sl + 12)


def _needs_single_retry(src, zh):
    """批译结果里出现已知的模型偷懒/误解模式：该句单独重译一次。"""
    s = (src or "").strip()
    z = zh or ""
    if not z:
        return True
    if "見たことある" in s and "见过" not in z:
        return True
    if "覚えてきた" in s and ("练" not in z and "学" not in z):
        return True
    if s.endswith("って") and "说" not in z:
        return True
    if _COND_END.search(s) and re.search(r"(?:当.*时|表示)", z):
        return True
    return False

def _tsec(t):
    try:
        if isinstance(t, (int, float)):
            return float(t)
        s = str(t).strip().replace(',', '.')
        parts = s.split(':')
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except Exception:
        pass
    return None

def _refine_dependent_pairs(out, src_texts, tr):
    """相邻两句语义相连（下一句以代词/接续词开头）时，单独成对翻译，强制模型补全省略成分。
    解决歌词/台词被字幕切句后，下一句丢失上一句谓语（如 待っている／私はやめて…）导致误译。"""
    if not hasattr(tr, "_chat"):
        return 0
    n = len(out)
    fixed = 0
    i = 0
    while i < n - 1:
        a, b = src_texts[i], src_texts[i + 1]
        if not a or not b or _is_english_text(a) or _is_english_text(b) or out[i].get("bad") or out[i + 1].get("bad"):
            i += 1; continue
        # 参考字幕定稿/整句记忆命中的行不参与成对重译（否则会把正确译文覆盖成模型输出）
        if out[i].get("tm") or out[i + 1].get("tm") or str(out[i].get("ref_zh") or "").strip() or str(out[i + 1].get("ref_zh") or "").strip():
            i += 1; continue
        sa = re.sub(r"[\s。、，,.!?！？…・ー]", "", a)
        sb = re.sub(r"[\s。、，,.!?！？…・ー]", "", b)
        if not sb or len(sa) < 4 or _PAIR_END_BAD.search(a):
            i += 1; continue
        # 原有：下一句以代词/接续词开头，需要补全省略成分
        next_pair = bool(_PAIR_NEXT.search(sb))
        # 新增：上一行是「〜たら/〜ば/〜なら」条件从句、下一行是请求/疑问，
        # 这是同一句话被字幕拆成两行（如「先生は…言ったら」「手伝ってくれますか」）。
        split_pair = bool(_COND_END.search(sa) and _REQ_END.search(sb))
        if not (next_pair or split_pair):
            i += 1; continue
        t0 = _tsec(out[i].get("end"))
        t1 = _tsec(out[i + 1].get("start"))
        if t0 is not None and t1 is not None and not (-0.2 <= (t1 - t0) <= 1.5):
            i += 1; continue
        ta, tb = a, b
        tabs = None
        if DNAME:
            try:
                ta, tabsa = DNAME.protect(a)
                tb, tabsb = DNAME.protect(b)
                tabs = (tabsa, tabsb)
            except Exception:
                tabs = None
        if split_pair:
            # 两句合起来是一句完整的话，但必须按原行归属拆回两行：
            # 第1行的词只能进译文1，第2行的词只能进译文2（防止模型把「老师」挪到第二行）。
            q = ("把下面两句合起来理解成一句完整的话，再严格按原来的行序拆成两行输出，编号1、2。"
                 "原第1行的词只能出现在译文1，原第2行的词只能出现在译文2，"
                 "绝不能把第1行的内容挪到第2行：\n"
                 f"1.{ta}\n2.{tb}")
        else:
            q = ("下面两句语义相连。请逐句翻译成自然中文，严格按编号输出两行；"
                 "第二句必须结合第一句补全省略成分，不能漏译或改变原意：\n"
                 f"1.{ta}\n2.{tb}")
        try:
            raw = tr._chat(q, 512)
        except Exception:
            i += 1; continue
        z1 = z2 = ""
        for ln in (raw or "").splitlines():
            m = re.match(r"^\s*([12])\s*[.、)．]\s*(.+?)\s*$", ln)
            if m:
                if m.group(1) == "1" and not z1: z1 = m.group(2)
                elif m.group(1) == "2" and not z2: z2 = m.group(2)
        if not (z1 and z2):
            ls = [x.strip() for x in (raw or "").splitlines() if x.strip()]
            if len(ls) == 2:
                z1 = re.sub(r"^\s*1\s*[.、)．]\s*", "", ls[0])
                z2 = re.sub(r"^\s*2\s*[.、)．]\s*", "", ls[1])
        z1 = fmt_zh(clean_mt(z1)); z2 = fmt_zh(clean_mt(z2))
        if tabs and z1 and z2 and DNAME:
            try:
                z1, _ = DNAME.restore(z1, tabs[0])
                z2, _ = DNAME.restore(z2, tabs[1])
            except Exception:
                pass
        if z1 and z2 and DNAME:
            try:
                z1 = DNAME.cv(DNAME.post_fix(z1, a))
                z2 = DNAME.cv(DNAME.post_fix(z2, b))
            except Exception:
                pass
        ok1 = bool(z1) and not _suspicious(a, z1) and not _has_latin(z1) and len(re.sub(r"\s+", "", z1)) >= max(3, int((0.45 if split_pair else 0.58) * len(sa)))
        ok2 = bool(z2) and not _suspicious(b, z2) and not _has_latin(z2) and len(re.sub(r"\s+", "", z2)) >= max(3, int(0.48 * len(sb)))
        if ok1 and ok2:
            out[i]["text"] = respace_zh(z1)
            out[i + 1]["text"] = respace_zh(z2)
            out[i].pop("bad", None); out[i + 1].pop("bad", None)
            fixed += 1
            i += 2
        else:
            i += 1
    return fixed

def translate_segs(segs, tr, batch=6, en_tr=None):
    """批量翻译 + 自动校验重译：可疑句回落单句重翻，仍不行就保留日文并标 bad"""
    out = [dict(s) for s in segs]
    src_texts = [s.get("text", "") for s in segs]
    for _i, _s in enumerate(out):
        # 保留日文原句：ASS 歌词分层/审查即使只有中文单语版也能按原文判定歌词
        _s.setdefault("src", src_texts[_i])
        # 字幕组参考译文（或上游已定稿的 tm）直接进入整句记忆，跳过模型推理；
        # 之前即使有 365/373 句参考译文仍把整集送给模型，导致 24 分钟片翻译白耗 10 分钟。
        _rz = str(_s.get("ref_zh") or "").strip()
        if _rz and not _s.get("tm"):
            _s["tm"] = _rz
    _n_ref_skip = sum(1 for s in out if str(s.get("ref_zh") or "").strip())
    if _n_ref_skip:
        print(f"     字幕组参考译文直用 {_n_ref_skip} 句（跳过模型翻译）", flush=True)
    n = len(out)
    # 整句翻译记忆（<番剧>/zh_line.tsv）：命中即直接采用已核对译文，不调用模型，省时且稳定
    if DNAME and getattr(DNAME, "LINE_FIX", None):
        _nhit_fixed = 0
        for i, s in enumerate(out):
            _k = DNAME.norm_line_key(s.get("text", "")) if hasattr(DNAME, "norm_line_key") else re.sub(r"\s+", "", str(s.get("text", "") or ""))
            _zf = DNAME.LINE_FIX.get(_k)
            if _zf:
                out[i]["tm"] = _zf
                _nhit_fixed += 1
        if _nhit_fixed:
            print(f"\r     整句翻译记忆命中 {_nhit_fixed} 句（跳过模型）", end="", flush=True)
    # 整句词典（全局/番剧/域）命中：直接采用定稿译文，跳过模型；
    # 优先于模型和单字术语替换，避免“全局术语整句里含人名”被拆开重译。
    if DNAME:
        _nhit_gate = 0
        try:
            import lexicon_gate as _LG_T
            for i, s in enumerate(out):
                if s.get("tm") or not str(s.get("text") or "").strip():
                    continue
                _gz, _gsc = _LG_T.lookup_line(s.get("text", ""))
                if _gz:
                    out[i]["tm"] = DNAME.cv(_gz)
                    _nhit_gate += 1
            if _nhit_gate:
                print(f"\r     整句词典直用 {_nhit_gate} 句（跳过模型）", end="", flush=True)
        except Exception:
            pass
    t_start = time.time()
    idx = [i for i in range(n) if not _is_noise(out[i]["text"]) and not out[i].get("tm")]
    if len(idx) < n:
        _nn = sum(1 for i in range(n) if _is_noise(out[i]["text"]))
        _nt = sum(1 for i in range(n) if not _is_noise(out[i]["text"]) and out[i].get("tm"))
        _msg = []
        if _nn:
            _msg.append("识别噪音 %d 句" % _nn)
        if _nt:
            _msg.append("参考直用/记忆 %d 句" % _nt)
        if _msg:
            print("\r     跳过模型推理：" + " / ".join(_msg), end="", flush=True)
    done = 0
    B = max(1, batch)
    for st in range(0, len(idx), B):
        chunk_i = idx[st:st + B]
        _raw = [out[i]["text"] for i in chunk_i]
        if DNAME:
            _pr = [DNAME.protect(t) for t in _raw]
            texts = [_p for _p, _t in _pr]
            _tabs = [_t for _p, _t in _pr]
        else:
            texts, _tabs = _raw, [None]*len(_raw)
        if B == 1:
            zhs = []
            for raw, t in zip(_raw, texts):
                try:
                    zhs.append(_translate_one(tr, raw if _is_english_text(raw) else t, en_tr))
                except Exception:
                    zhs.append("")
        elif any(_is_english_text(t) for t in _raw):
            # 英文歌词不参与编号批译：模型会照抄英文，逐句强制英译中
            zhs = []
            for raw, t in zip(_raw, texts):
                try:
                    zhs.append(_translate_one(tr, raw if _is_english_text(raw) else t, en_tr))
                except Exception:
                    zhs.append("")
        else:
            try:
                zhs = tr.batch(texts)
            except Exception:
                zhs = []
            _dup = len(set(zhs)) <= max(1, len(zhs)//2)   # 批量里一半以上译文相同＝模型复读崩了
            _bad_batch = len(zhs) != len(texts) or _dup
            if not _bad_batch:
                for raw, s, z in zip(_raw, texts, zhs):
                    # 行数对得上也可能语义串行（相邻两句被并成一句后顺延），
                    # 所以还要查长度比例；任一句硬异常就把整批退回逐句重译。
                    if _suspicious(s, z) or _has_latin(z) or _ratio_bad(raw, z):
                        _bad_batch = True
                        break
            if _bad_batch:
                zhs = []
                for raw, t in zip(_raw, texts):
                    try:
                        zhs.append(_translate_one(tr, raw if _is_english_text(raw) else t, en_tr))
                    except Exception:
                        zhs.append("")
        # 专名回填：占位符 → 中文译名；标记被吞则退回直替换重翻
        if DNAME and zhs and len(zhs) == len(_tabs):
            _fixed = []
            for z, tb, raw in zip(zhs, _tabs, _raw):
                if not z:
                    _fixed.append(z); continue
                t2, miss = DNAME.restore(z, tb)
                if miss and tb:
                    try:
                        _p, _t = DNAME.protect_plain(raw)
                        t2, _ = DNAME.restore(tr(_p), _t)
                    except Exception:
                        pass
                _fixed.append(t2)
            zhs = _fixed
        # 二次校验：可疑或命中已知偷懒模式的单句再试一次
        for k, (i, zh) in enumerate(zip(chunk_i, zhs)):
            _src = out[i]["text"]
            if _suspicious(_src, zh) or _needs_single_retry(_src, zh) or _ratio_bad(_src, zh):
                try:
                    if _is_english_text(_src):
                        zh2 = _translate_one(tr, _src, en_tr)
                    elif DNAME:
                        _pt, _tb = DNAME.protect(_src)
                        zh2, _m = DNAME.restore(tr(_pt), _tb)
                        if _m:
                            _p2, _t2 = DNAME.protect_plain(_src)
                            zh2, _ = DNAME.restore(tr(_p2), _t2)
                    else:
                        zh2 = tr(_src)
                    if zh2 and not _suspicious(_src, zh2) and not _has_latin(zh2) and not _ratio_bad(_src, zh2):
                        zh = zh2
                except Exception:
                    pass
            # 仍带罗马音/英文名：删掉再清理，绝不让它进字幕
            if zh and _has_latin(zh):
                zh = _strip_latin(zh)
                if len(zh) < 2:
                    zh = ""
            if zh:
                if DNAME:
                    zh = DNAME.post_fix(zh, _src)   # 术语二次改写纠正（结合日文源句）
                    zh = DNAME.cv(zh)         # 整体字形（简/繁）
                # 日文一句话里有多个句子（。！？）而译文被模型粘成一串时，
                # 逐句重译并用空格接回，保证“识别到句子分段就有空格”。
                _parts = _ja_sentence_parts(_src)
                if _parts and zh.count(" ") < len(_parts) - 1:
                    try:
                        _zsp = _translate_ja_parts(tr, _src, en_tr)
                        if _zsp and not _suspicious(_src, _zsp) and not _has_latin(_zsp):
                            zh = _zsp
                    except Exception:
                        pass
                zh = respace_zh(zh)
                out[i]["text"] = zh
            else:
                out[i]["bad"] = True
        done += len(chunk_i)
        print(f"\r     翻译 {done}/{n}  {(time.time()-t_start):.0f}s", end="", flush=True)
    # 翻译记忆命中：直接采用字幕库里现成的译文（专名、口吻都是人写的，比模型稳）
    for i in range(n):
        if out[i].get("tm"):
            out[i]["text"] = DNAME.post_fix(out[i]["tm"], src_texts[i]) if DNAME else out[i]["tm"]
            if DNAME:
                out[i]["text"] = DNAME.cv(out[i]["text"])
            out[i]["text"] = respace_zh(out[i]["text"])
            out[i]["tm_hit"] = True
    print()
    # 长串娇喘/拟声句兜底：模型可能拒绝或原样吐回假名；这类句没有实义，绝不让假名进中文字幕
    for i in range(n):
        if out[i].get("tm"):
            continue
        _z = str(out[i].get("text", "") or "")
        if not KANA.search(_z):
            continue
        _src = src_texts[i]
        _moan_n = len(re.findall(r"[あぁアァおぉオォうぅウゥえぇエェいぃイィんンっッー〜～]", _src))
        _plain_len = max(1, len(re.sub(r"\s", "", _src)))
        if _moan_n >= 6 and _moan_n / _plain_len >= 0.35:
            out[i]["text"] = "啊啊啊…" if _moan_n >= 24 else "啊啊…"
        else:
            _strip = re.sub(r"[\u3040-\u309f\u30a0-\u30ff]+", "", _z).strip(" …，,。")
            if len(_strip) >= 2:
                out[i]["text"] = _strip
            else:
                out[i]["bad"] = True
    _npair = _refine_dependent_pairs(out, src_texts, tr)
    if _npair:
        print(f"     相连句成对翻译补全语境：{_npair} 组")
    _unify_repeated_source(out, src_texts, tr, en_tr)
    return out

# ---------------------------------------------------------------- 质量自检
KANA = re.compile(r"[\u3040-\u309f\u30a0-\u30ff]")

def report(segs, el, dur, tag, is_zh=False):
    log("")
    log(f"  [{tag}] {len(segs)} 段 / 音频 {dur:.0f}s / 耗时 {el:.1f}s / RTF {el/dur if dur else 0:.2f}")
    bad = [s for s in segs if s.get("bad")]
    kana = [s for s in segs if KANA.search(s.get("text", ""))]
    if bad:
        log(f"   ⚠ 翻译失败 {len(bad)} 段（已保留日文原文，需人工补）")
    if is_zh and kana:
        log(f"   ⚠ 译文中仍含日文假名 {len(kana)} 段（可能模型没译完）")
    return {"n": len(segs), "el": el}

def compare_report(a, b, path, na, nb):
    """两套识别结果对比：段数、字符相似度"""
    def norm(t): return re.sub(r"[\s。、，,.!?！？…・ー]", "", t)
    rows = []
    for i in range(max(len(a), len(b))):
        ta = a[i]["text"] if i < len(a) else ""
        tb = b[i]["text"] if i < len(b) else ""
        same = norm(ta) == norm(tb)
        rows.append((i + 1, a[i]["start"] if i < len(a) else 0, ta, tb, same))
    diff = sum(1 for r in rows if not r[4])
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"对比：{na}（左） vs {nb}（右）   段数 {len(a)} / {len(b)}   逐句不同 {diff} 行\n")
        f.write("=" * 90 + "\n")
        for r in rows:
            f.write(f"[{r[0]:03d}] {ts_short(r[1])}  {'=' if r[4] else '≠'}\n  左: {r[2]}\n  右: {r[3]}\n")
    log(f"   ≠ 不同行 {diff} 行 → 已写 {os.path.basename(path)}")

# ---------------------------------------------------------------- 主流程
def process(src, asr_key, trans_kind, lang, jav=False, prompt="", outdir=None, fixes=None):
    base = os.path.splitext(src)[0]
    if outdir:
        os.makedirs(outdir, exist_ok=True)
        base = os.path.join(outdir, os.path.basename(base))
    tmp = tempfile.mkdtemp(prefix="subauto_", dir=work_dir("sub_tmp"))
    wav = os.path.join(tmp, "a.wav")
    try:
        log(f"\n■ {os.path.basename(src)}")
        log("  抽取音轨…")
        extract_audio(src, wav)
        dur = duration_of(wav)
        if not lang or lang == "auto":
            lang = "ja"
        prompt = prompt or DEFAULT_PROMPT

        resA, elA, infoA = transcribe(wav, asr_key, lang, prompt=prompt)
        segsA = split_long(post_segments(resA, dur))
        if not segsA:
            log("   没检到人声（可能是唱歌/纯BGM），关闭VAD重试…")
            resA, elA, infoA = transcribe(wav, asr_key, lang, prompt=prompt, vad=False)
            segsA = split_long(post_segments(resA, dur))
        segsA = apply_fix(segsA, fixes)
        if DNAME:
            for s in segsA:
                s["text"] = DNAME.fix_ja(s["text"])
        if not segsA:
            log("   ✗ 没检测到人声（音频可能只有 BGM/静音，或模型不匹配）")
            return
        write_srt(segsA, base + ".ja.srt")
        write_txt(segsA, base + ".ja.txt")
        write_tsv(segsA, base + ".translate.tsv")
        report(segsA, elA, dur, ASR_MODELS[asr_key][0])
        log(f"   ✓ {os.path.basename(base)}.ja.srt / .ja.txt / .translate.tsv")

        if asr_key != "both" and trans_kind != "none":
            tr = Translator(trans_kind, jav=jav)
            zh = translate_segs(segsA, tr)
            write_srt(zh, base + ".zh.srt")
            # 统一双语顺序：时间轴 → 日文 → 中文翻译
            write_srt(zh, base + ".bilingual.srt", bilingual=segsA)
            report(zh, 0, dur, "译文检查", is_zh=True)
            log(f"   ✓ {os.path.basename(base)}.zh.srt / .bilingual.srt")
            print_preview(segsA, zh)
        else:
            print_preview(segsA)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def process_both(src, lang, prompt="", fixes=None):
    """双模型对比：large-v3 + turbo"""
    base = os.path.splitext(src)[0]
    tmp = tempfile.mkdtemp(prefix="subauto_", dir=work_dir("sub_tmp"))
    wav = os.path.join(tmp, "a.wav")
    try:
        log(f"\n■ {os.path.basename(src)}  【双模型对比】")
        extract_audio(src, wav)
        dur = duration_of(wav)
        res = {}
        for k in ("v3", "turbo"):
            raw, el, info = transcribe(wav, k, lang, prompt=prompt)
            segs = split_long(post_segments(raw, dur))
            if not segs:
                raw, el, info = transcribe(wav, k, lang, prompt=prompt, vad=False)
                segs = split_long(post_segments(raw, dur))
            segs = apply_fix(segs, fixes)
            res[k] = (segs, el)
            write_srt(segs, f"{base}.{k}.srt")
            report(segs, el, dur, ASR_MODELS[k][0])
        compare_report(res["v3"][0], res["turbo"][0], base + ".compare.txt",
                       "large-v3", "turbo")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def do_backfill(tsv_path, outdir=None):
    """人工翻译回填：把翻译好的 TSV 变成中文 SRT"""
    rows = read_tsv(tsv_path)
    segs = []
    ja_segs = []
    miss = 0
    for r in rows:
        zh = r["zh"]
        if not zh:
            miss += 1
            zh = r["ja"]
        segs.append({"start": r["start"], "end": r["end"], "text": zh})
        ja_segs.append({"start": r["start"], "end": r["end"], "text": r.get("ja", "")})
    out = os.path.splitext(tsv_path)[0].replace(".translate", "") + ".zh.srt"
    if outdir:
        os.makedirs(outdir, exist_ok=True)
        out = os.path.join(outdir, os.path.basename(out))
    write_srt(segs, out)
    log(f"✓ 生成 {os.path.basename(out)}  共 {len(segs)} 段" + (f"（{miss} 段中文为空，暂用日文填充）" if miss else ""))
    print_preview(ja_segs, segs, title="回填字幕逐句预览")

# ---------------------------------------------------------------- 菜单
MENU_ASR = [("turbo", "turbo   —— 快 8 倍，准确度和 large-v3 几乎一样（推荐）"),
            ("v3",    "large-v3 —— 最准，速度慢些（RTF≈0.27）"),
            ("v2",    "large-v2 —— 老版大模型，比 v3 略差"),
            ("kt",    "kotoba  —— 日语专用，干净音频强，带BGM容易崩"),
            ("kt2",   "kotoba-v2.0 CT2 —— 日语专用官方版，时间轴准但会漏词"),
            ("both",  "双模型对比 —— 同时出 large-v3 和 turbo 的 SRT + 差异报告")]

MENU_TR = [("none",    "不翻译，只出日文字幕 + 人工翻译清单"),
           ("gal37vk", "Sakura-Galtransl-7B-v3.7/VK —— 推荐（Vulkan 加速，稳定快速）"),
           ("gal",     "GalTransl-7B —— 快（1-3秒/句），整体通顺，人名易乱翻"),
           ("hymt",    "Hy-MT3-30B —— 最准但很慢（CPU 约 20秒/句，需大内存）"),
           ("sakura",  "Sakura-8B —— 中等（约 6秒/句），需先下载该模型")]

def ask_choice(title, items, default_key=None):
    log("\n" + title)
    keys = [k for k, _ in items]
    di = keys.index(default_key) if default_key in keys else 0
    for i, (k, d) in enumerate(items, 1):
        mark = " *" if i - 1 == di else "  "
        log(f"{mark}{i}) {d}")
    try:
        s = input(f"选择 [1-{len(items)}]，直接回车={items[di][0]}：").strip()
    except (EOFError, OSError):
        s = ""
    if not s:
        return items[di][0]
    if s.isdigit() and 1 <= int(s) <= len(items):
        return items[int(s) - 1][0]
    for k, _ in items:
        if s.lower() == k.lower():
            return k
    return items[di][0]

def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--asr", default=None)
    ap.add_argument("--trans", default=None)
    ap.add_argument("--lang", default=None)
    ap.add_argument("--jav", action="store_true")
    ap.add_argument("--prompt", default="")
    ap.add_argument("--outdir", default=None)
    ap.add_argument("--backfill", default=None)
    ap.add_argument("--menu", action="store_true")
    a = ap.parse_args()

    if a.backfill:
        for p in ([a.backfill] if isinstance(a.backfill, str) else a.backfill):
            do_backfill(p, a.outdir)
        return

    files = [f.strip('"') for f in a.files]
    if not files:
        log("=" * 62)
        log("  字幕生成器  —— 把 视频/音频 文件拖进本窗口，多个用空格隔开")
        log("=" * 62)
        while True:
            try:
                line = input("\n文件路径（直接回车退出）：").strip()
            except EOFError:
                return
            if not line:
                return
            for f in re.findall(r'"[^"]*"|[^\s"]+', line):
                f = f.strip('"')
                if os.path.exists(f):
                    files.append(f)
                else:
                    log(f"   忽略不存在的路径：{f}")
            if files:
                break

    cfg = load_cfg()
    asr_key = a.asr
    trans_kind = a.trans
    if not asr_key:
        asr_key = ask_choice("识别模型：", MENU_ASR, cfg.get("asr") or "turbo")
    if not trans_kind:
        trans_kind = ask_choice("翻译方式：", MENU_TR, cfg.get("trans") or "none")
    lang = a.lang or cfg.get("lang") or "ja"
    save_cfg({"asr": asr_key, "trans": trans_kind, "lang": lang,
              "prompt": a.prompt or cfg.get("prompt", ""), "fix": cfg.get("fix", "")})
    fixes = load_fixes(cfg)

    if not cfg.get("prompt") and not a.prompt:
        log("\n提示：可在 config.ini 的 prompt= 里填术语表（人名/招式名），能显著减少专有名词误识。")

    for f in files:
        if not os.path.exists(f):
            log(f"跳过（不存在）：{f}")
            continue
        try:
            if asr_key == "both":
                process_both(f, lang, a.prompt or cfg.get("prompt", ""), fixes=fixes)
            else:
                process(f, asr_key, trans_kind, lang, jav=a.jav,
                        prompt=a.prompt or cfg.get("prompt", ""), outdir=a.outdir, fixes=fixes)
        except Exception as e:
            log(f" ✗ 处理失败：{e}")
    log("\n全部完成。")
    if sys.stdin is not None and sys.stdin.isatty():
        log("按任意键关闭…")
        try:
            input()
        except EOFError:
            pass

if __name__ == "__main__":
    from paths import run_cli
    sys.exit(run_cli("旧版识别", sys.argv, main))
