# -*- coding: utf-8 -*-
"""
MOSS 引擎一键字幕流水线（独立脚本，不改动 full.py 等旧流程）：
  ffmpeg 抽音轨(0:a:0) -> (可选)人声分离 -> MOSS-Transcribe-Diarize-0.9B 分段识别
  -> 过滤/时间轴整理 -> 本地翻译（默认 gal37vk / 预设 11）-> SRT/ASS/LRC + report

用法（与 full.py 参数风格一致）：
  python full_moss.py "<视频/音频>" [--mo 1|2|3|4|5|6|11..] [--fmt srt|ass|lrc|srt,ass] [--mt gal37vk]
                      [--preset 11] [--batch 6] [--flat] [--outdir <目录>|auto] [--no-tr]
                      [--lang ja|en|zh] [--song] [--sep] [--fix "错=对;..."]

特点：
  - 长视频自动按静音切段（单段 2~5 分钟），不会出现「长篇识别率断崖式下降」
  - 句级时间戳由 MOSS 原生给出，不做整体平移（不再有「字幕先出/晚出」）
  - 日文里夹英文句（如歌词/剧中的英文）也能原样识别，翻译时英文句单独走英译中
  - 临时音频放 运行记录\...\_work\full_moss，结束即删（设 SUB_KEEP_TMP=1 才保留）
"""
import os
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
import sys
import re
import json
import time
import subprocess
import shutil
import tempfile
import traceback
from pathlib import Path

def _taskkill_exe():
    """返回系统 taskkill 的运行时路径（不写死盘符）。"""
    root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or ""
    p = os.path.join(root, "System32", "taskkill.exe") if root else ""
    return p if p and os.path.isfile(p) else "taskkill"



INIT = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(INIT) if os.path.basename(INIT).lower() == "init" else INIT
if INIT not in sys.path:
    sys.path.insert(0, INIT)
from paths import work_dir   # 统一临时文件规范：运行记录\...\_work
import paths as P
import settings as _st


def _fmt_trace_ts(v):
    try:
        v = max(0.0, float(v))
    except Exception:
        v = 0.0
    h = int(v // 3600)
    m = int((v % 3600) // 60)
    return "%02d:%02d:%06.3f" % (h, m, v - h * 3600 - m * 60)


def _trace_text(t):
    return re.sub(r"\s+", " ", str(t or "")).strip()


def print_trace_block(segs, zh=None, title="识别时间轴"):
    """把完整时间轴与日文（翻译后附中文）同时打到 CMD 和 run.log/父进程日志。"""
    print("\n========== %s（%d 段）==========" % (title, len(segs)), flush=True)
    for i, s in enumerate(segs or [], 1):
        st = _fmt_trace_ts(s.get("start", 0.0))
        en = _fmt_trace_ts(s.get("end", 0.0))
        ja = _trace_text(s.get("text", ""))
        if zh is None:
            print("#%03d | %s -> %s | %s" % (i, st, en, ja), flush=True)
        else:
            z = _trace_text(zh[i - 1].get("text", "") if i - 1 < len(zh) else "")
            print("#%03d | %s -> %s | 日:%s | 中:%s" % (i, st, en, ja, z), flush=True)
    print("========== %s 结束 ==========\n" % title, flush=True)


def write_trace_files(base, final, zh=None, dur=None, meta=None):
    """落盘可研究的完整轨迹：.trace.tsv（Excel 可开）+.trace.json（程序可读）。"""
    rows = []
    for i, s in enumerate(final or [], 1):
        z = _trace_text(zh[i - 1].get("text", "") if (zh and i - 1 < len(zh)) else "")
        rows.append({
            "idx": i,
            "start_s": round(float(s.get("start", 0.0) or 0.0), 3),
            "end_s": round(float(s.get("end", 0.0) or 0.0), 3),
            "start": _fmt_trace_ts(s.get("start", 0.0)),
            "end": _fmt_trace_ts(s.get("end", 0.0)),
            "ja": _trace_text(s.get("text", "")),
            "zh": z,
        })
    try:
        with open(base + ".trace.tsv", "w", encoding="utf-8-sig") as f:
            f.write("idx\tstart_s\tend_s\tstart\tend\tja\tzh\n")
            for r in rows:
                f.write("%d\t%.3f\t%.3f\t%s\t%s\t%s\t%s\n" % (
                    r["idx"], r["start_s"], r["end_s"], r["start"], r["end"],
                    r["ja"].replace("\t", " "), r["zh"].replace("\t", " ")))
        obj = {"meta": dict(meta or {}, duration_s=dur, count=len(rows)), "segments": rows}
        with open(base + ".trace.json", "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        return [base + ".trace.tsv", base + ".trace.json"]
    except Exception as e:
        print("  [轨迹] 写 trace 文件失败：%s" % e, flush=True)
        return []


def _apply_resource_guard():
    """测试/运行资源保护：默认只用一半 CPU 线程，避免把 CPU/显存吃满导致系统卡死。
    可用 SUBAUTO_CPU_THREADS 显式指定线程数；SUBAUTO_ALLOW_FULL_CPU=1 才恢复不限。"""
    try:
        if os.environ.get("SUBAUTO_ALLOW_FULL_CPU", "").lower() in ("1", "true", "on"):
            return
        cap = int(os.environ.get("SUBAUTO_CPU_THREADS", "0") or 0)
        if cap <= 0:
            cap = max(1, (os.cpu_count() or 4) // 2)
        for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            os.environ[k] = str(cap)
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    except Exception:
        pass

_apply_resource_guard()
sys.path.insert(0, INIT)
sys.path.insert(0, os.path.join(INIT, "vocab"))
import sub as S
import moss_asr as M
try:
    import llama_srv as LS
except Exception as _e:
    LS = None
    print("llama_srv 加载失败:", _e)

GOOD_MT = {"gal", "hymt", "hymt7", "sakura", "gal4", "gal37", "gal37vk", "gal4vk", "galvk", "qwen3vl8bvk"}

_PUNCT = set(" \t\r\n、。，,.!?！？…・「」『』（）()~〜～-—")
_PUNCT.add("\u3000")
_PUNCT.add("　")

_GUIDE_TEXT_SEGS = None  # Whisper 关闭 word_timestamps 的文本导引（只用于内容共识比对）

_SONG_NAME_RE = re.compile(
    r"(?i)(?:^|[^a-z])(?:ed|op|pv|ost|song)\d*(?:[^a-z]|$)|主题曲|主題歌|片头|片尾|插曲|角色歌|音乐|歌曲")


def _is_song_like(path):
    """按文件名判断是否歌曲/OP/ED/PV/OST（用于决定是否启用 4~10 分钟的歌曲精修配方）。
    --no-song 时禁用自动猜测，只认用户选择。"""
    if os.environ.get("SUBAUTO_NO_AUTO_SONG") == "1":
        return False
    return bool(_SONG_NAME_RE.search(os.path.basename(path or "")))


def _merge_lyric_orphans(segs, max_single=1.45, max_gap=0.15, max_total=6.0, target=4.0):
    """歌词分句收尾：MOSS 会把“行け(0.7s)”这类句首/连接短句单独切出一条，导致字幕碎成
    “上吧 / 为了感受这一刻 / 还有好多好多”。仅对歌曲/OP/ED 起作用：把时长<=1.45s 的
    短歌词与紧邻(间隔<=0.15s)的后句合并，总长至 6.0s 且达到 4.0s 即停；正常 2s 以上
    歌词行、台词/PV 对话行不合并，避免跨句粘连。"""
    if not segs:
        return segs, 0
    out, i, n_merge = [], 0, 0
    while i < len(segs):
        cur = dict(segs[i])
        cur["start"], cur["end"] = float(cur["start"]), float(cur["end"])
        j = i
        if (cur["end"] - cur["start"]) <= max_single:
            while j + 1 < len(segs):
                nxt = segs[j + 1]
                if float(nxt["start"]) - float(cur["end"]) > max_gap:
                    break
                if float(nxt["end"]) - float(cur["start"]) > max_total:
                    break
                j += 1
                cur["end"] = float(nxt["end"])
                cur["text"] = (cur["text"].rstrip() + " " + str(nxt["text"]).lstrip()).strip()
                n_merge += 1
                if cur["end"] - cur["start"] >= target:
                    break
        out.append(cur)
        i = j + 1
    return out, n_merge

def _series_flag(entry, key, default=True):
    """读取当前番剧目录下 asr_policy.txt 的布尔开关（key=off/0/false/no 视为关）。"""
    if not entry:
        return default
    try:
        names = []
        for nm in (str(entry.get("canonical") or ""), str(entry.get("id") or "")):
            if nm and nm not in names:
                names.append(nm)
        for nm in names:
            p = os.path.join(INIT, "vocab", "series", nm, "asr_policy.txt")
            if not os.path.isfile(p):
                continue
            for ln in open(p, encoding="utf-8-sig"):
                ln = ln.strip()
                if not ln or ln.startswith("#") or "=" not in ln:
                    continue
                k, v = [x.strip().lower() for x in ln.split("=", 1)]
                if k == key.lower() and v in ("off", "0", "false", "no"):
                    return False
    except Exception:
        pass
    return default

def _norm_ja_for_align(t):
    return "".join(ch for ch in (t or "") if ch not in _PUNCT)

def _clean_part(t):
    return (t or "").strip().strip("、。，,.!?！？ ").strip()

def _whisper_guide_segments(wav16_path, log=print):
    """只取 faster-whisper large-v3 的分句/时间轴，用其作为切句导引；文本不采用。"""
    if not wav16_path or not os.path.exists(wav16_path):
        return None
    global _GUIDE_TEXT_SEGS
    _gk = _gcache = None
    try:
        import asr_cache as _ACg
        if _ACg.enabled():
            _gk = _ACg.guide_path(_ACg.file_hash(wav16_path))
            _gside = str(_gk) + ".text.json"
            if _gk.exists():
                _gcache = _ACg.load_json(_gk)
                if isinstance(_gcache, list):
                    _GUIDE_TEXT_SEGS = _ACg.load_json(_gside)
                    log("      [缓存] 命中 Whisper 切句导引：%d 段" % len(_gcache))
                    return _gcache
                _gcache = None
    except Exception:
        _gk = None
    # 独立干净进程跑 CUDA：与主进程 torch CUDA 同进程时 ctranslate2 会退化到 CPU（~6分钟）
    _script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fw_guide.py")
    if os.path.exists(_script) and os.environ.get("SUBAUTO_FW_GUIDE_INPROC", "").lower() not in ("1", "true", "on"):
        try:
            t0 = time.time()
            _text_json = wav16_path + ".fwtext.json"
            try:
                if os.path.exists(_text_json):
                    os.remove(_text_json)
            except Exception:
                pass
            _fwenv = dict(os.environ)
            _fwenv["PYTHONIOENCODING"] = "utf-8"
            _fwenv["PYTHONUTF8"] = "1"
            r = subprocess.run([sys.executable, _script, wav16_path, "275", "--text-out", _text_json],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               env=_fwenv, timeout=600)
            txt = (r.stdout or "").strip()
            if r.returncode == 0 and txt:
                out = json.loads(txt[txt.find("["):])
                try:
                    if os.path.exists(_text_json):
                        _GUIDE_TEXT_SEGS = json.load(open(_text_json, encoding="utf-8"))
                except Exception:
                    _GUIDE_TEXT_SEGS = None
                _dump = os.environ.get("SUBAUTO_FW_GUIDE_DUMP", "")
                if _dump:
                    try:
                        json.dump(out, open(_dump, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                    except Exception:
                        pass
                log("      Whisper 切句导引：%d 段（时间边界+文本双轨，%.1fs）" % (len(out), time.time() - t0))
                if _gk is not None:
                    try:
                        import asr_cache as _ACg2
                        _ACg2.save_json_atomic(_gk, out)
                        _ACg2.save_json_atomic(str(_gk) + ".text.json", _GUIDE_TEXT_SEGS or [])
                    except Exception:
                        pass
                return out
            log("      Whisper 独立进程无输出，回退进程内：rc=%s %s" % (
                r.returncode, ((r.stderr or "") + " " + txt).strip()[-160:]))
        except Exception as _e:
            log("      Whisper 独立进程失败，回退进程内：%s" % _e)
    try:
        gl = str(_st.model_path("runtime", "gpu_libs"))
        if os.path.isdir(gl) and gl.lower() not in os.environ.get("PATH", "").lower():
            os.environ["PATH"] = gl + os.pathsep + os.environ.get("PATH", "")
        from faster_whisper import WhisperModel
        mp = str(_st.model_path("asr", "02_Whisper系", "whisper", "large-v3"))
        if not os.path.isdir(mp):
            return None
        m = WhisperModel(mp, device="cuda", compute_type="float16")
        raw, _ = m.transcribe(wav16_path, language="ja", beam_size=5, vad_filter=False,
                              word_timestamps=True, condition_on_previous_text=False)
        out = []
        for s in raw:
            if float(s.end) > 275.0:
                break
            txt = (s.text or "").strip()
            if txt:
                ws = []
                for w in (getattr(s, "words", None) or []):
                    wt = (getattr(w, "word", "") or "")
                    if wt:
                        ws.append([float(w.start), float(w.end), wt])
                out.append(dict(start=float(s.start), end=float(s.end), text=txt, words=ws))
        _dump = os.environ.get("SUBAUTO_FW_GUIDE_DUMP", "")
        if _dump:
            try:
                json.dump(out, open(_dump, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            except Exception:
                pass
        try:
            del m
        except Exception:
            pass
        log("      Whisper 切句导引：%d 段（仅取时间边界，不用其文本）" % len(out))
        if _gk is not None:
            try:
                import asr_cache as _ACg3
                _ACg3.save_json_atomic(_gk, out)
                _ACg3.save_json_atomic(str(_gk) + ".text.json", _GUIDE_TEXT_SEGS or [])
            except Exception:
                pass
        return out
    except Exception as e:
        log("      Whisper 切句导引跳过：%s" % e)
        return None

def _map_wpos_to_mpos(sm, wpos, wlen, mlen):
    """把导引文本的字符边界映射到主识别文本的字符边界。"""
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" and i1 <= wpos <= i2 and i2 > i1:
            return int(round(j1 + (wpos - i1) * (j2 - j1) / float(i2 - i1)))
    cands = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal" or i2 <= i1:
            continue
        if i2 <= wpos:
            cands.append((wpos - i2, j2))
        elif i1 >= wpos:
            cands.append((i1 - wpos, j1))
    if cands:
        cands.sort(key=lambda x: x[0])
        return cands[0][1]
    return int(round(wpos * mlen / float(max(1, wlen))))

def reseg_with_guide(segs, guide, log=print):
    """按多模型/人声导引的分句边界，把 MOSS 合并长句切开；只切分不改字、不手写时间。"""
    if not guide:
        return segs
    import difflib
    out = []
    n_split = 0
    for seg in segs:
        s, e, text = float(seg["start"]), float(seg["end"]), seg.get("text", "")
        mnorm = _norm_ja_for_align(text)
        # 尾段救援结果/短句不强拆；只处理 6s 以上且 12 字以上的合并段
        if e - s < 6.0 or len(mnorm) < 12 or s >= 240.0:
            out.append(seg); continue
        gs = []
        for g in guide:
            ov = min(e, g["end"]) - max(s, g["start"])
            if ov >= 0.45 * max(0.5, min(e - s, g["end"] - g["start"])):
                gs.append(g)
        gs.sort(key=lambda x: x["start"])
        if len(gs) < 2:
            out.append(seg); continue
        wparts = [(g, _norm_ja_for_align(g["text"])) for g in gs]
        wparts = [(g, w) for g, w in wparts if w]
        if len(wparts) < 2:
            out.append(seg); continue
        wcat = "".join(w for _, w in wparts)
        sm = difflib.SequenceMatcher(None, wcat, mnorm, autojunk=False)
        sim = sm.ratio()
        if sim < 0.38:
            out.append(seg); continue
        # 映射原文字符下标
        orig_pos = [i for i, ch in enumerate(text) if ch not in _PUNCT]
        cuts = []  # (time, original split idx)
        acc = 0
        for g, w in wparts[:-1]:
            acc += len(w)
            mi = _map_wpos_to_mpos(sm, acc, len(wcat), len(mnorm))
            if mi <= 0 or mi >= len(orig_pos):
                continue
            oi = orig_pos[mi - 1] + 1
            bt = float(g["end"])
            if bt <= s + 0.7 or bt >= e - 0.7:
                continue
            cuts.append((bt, oi))
        # 句号/感叹号/问号是可靠的句界：若导引把两句并成一条，按主文标点补切，
        # 时间优先用导引词级时间戳对齐，否则按字数比例估计。
        _wstream = []
        for g, w in wparts:
            for ww in (g.get("words") or []):
                wn = _norm_ja_for_align(ww[2])
                if wn:
                    _wstream.append((float(ww[0]), float(ww[1]), wn))
        for pi, ch in enumerate(text[:-1]):
            if ch not in "。！？!?":
                continue
            oi = pi + 1
            mi = sum(1 for c0 in text[:oi] if c0 not in _PUNCT)
            if mi <= 0 or mi >= len(mnorm):
                continue
            # 导引归一化文本下标：按 sm(wcat, mnorm) 反查
            gw = None
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag == "equal" and j1 <= mi <= j2 and j2 > j1:
                    gw = int(round(i1 + (mi - j1) * (i2 - i1) / float(j2 - j1)))
                    break
            bt = None
            if gw is not None and _wstream:
                accw = 0
                for a0, b0, wn in _wstream:
                    accw += len(wn)
                    if accw >= gw:
                        bt = b0
                        break
            if bt is None or bt <= s + 0.7 or bt >= e - 0.7:
                bt = s + (e - s) * (mi / float(max(1, len(mnorm))))
            if bt <= s + 0.7 or bt >= e - 0.7:
                continue
            cuts.append((bt, oi))
        # 去重、单调化
        cuts.sort()
        clean_cuts = []
        last_t, last_i = s, 0
        for bt, oi in cuts:
            if bt > last_t + 0.9 and oi > last_i + 1:
                clean_cuts.append((bt, oi)); last_t, last_i = bt, oi
        if not clean_cuts:
            out.append(seg); continue
        bounds = [(s, 0)] + clean_cuts + [(e, len(text))]
        pieces = []
        for k in range(len(bounds) - 1):
            t0, i0 = bounds[k]
            t1, i1 = bounds[k + 1]
            pt = _clean_part(text[i0:i1])
            if not pt:
                continue
            if k == len(bounds) - 2:
                t1 = e
            pieces.append(dict(start=round(t0, 3), end=round(t1, 3), text=pt))
        if len(pieces) >= 2:
            # 导引有时会在句子中途切开，留下「待っている」这类 1-2 秒的短碎片。
            # 短碎片若在中间（后面还有句子），它是下一句的开头（如「待っている私はやめて…」），
            # 应并到下一句，不能倒并回上一句（否则会把「待っている」和「私はやめて」拆开，
            # 翻译会把「等待」错挂到上一句）；只有末尾的短碎片才并回上一句，避免孤立尾片。
            merged = []
            k = 0
            while k < len(pieces):
                pc = pieces[k]
                d = float(pc["end"]) - float(pc["start"])
                ln = len(_norm_ja_for_align(pc.get("text", "")))
                if d < 2.2 and ln <= 6 and k + 1 < len(pieces):
                    nxt = dict(pieces[k + 1])
                    nxt["text"] = _clean_part(pc["text"] + nxt["text"])
                    nxt["start"] = pc["start"]
                    pieces[k + 1] = nxt
                    k += 1
                    continue
                if merged and d < 2.2 and ln <= 6:
                    merged[-1]["text"] = _clean_part(merged[-1]["text"] + pc["text"])
                    merged[-1]["end"] = pc["end"]
                else:
                    merged.append(pc)
                k += 1
            pieces = merged
        if len(pieces) >= 2:
            out.extend(pieces); n_split += len(pieces) - 1
        else:
            out.append(seg)
    if n_split:
        log("      按导引分句重切：%d 刀（文本仍全部来自 MOSS，未改字）" % n_split)
    return out


def consensus_apply(segs, tw_segs, guide, log=print, max_start=270.0):
    """三模型保守共识纠错：MOSS 主文 vs TransWithAI 同时间句 vs Whisper 导引。
    只在「整句除一处替换外完全一致」且替换后的整句等于 TW 文本、Whisper 也含该替换时才改。
    禁止在有插入/删除（例如 TW 把 泣き顔 拆成 なき笑顔）时只改半边，避免拼出任何模型都没说过的嵌合句。"""
    import difflib
    def _ov(a, b):
        return min(a["end"], b["end"]) - max(a["start"], b["start"])
    fixed = 0
    for s in segs:
        if float(s.get("start", 0)) > float(max_start):
            continue
        ts = [x for x in tw_segs if _ov(s, x) > 0.25 * min(s["end"] - s["start"], x["end"] - x["start"])]
        gs = [x for x in guide if _ov(s, x) > 0.25 * min(s["end"] - s["start"], x["end"] - x["start"])]
        if not ts or not gs:
            continue
        m = _norm_ja_for_align(s["text"])
        t = _norm_ja_for_align("".join(x["text"] for x in ts))
        w = _norm_ja_for_align("".join(x["text"] for x in gs))
        if not m or not t or not w or m == t:
            continue
        sm = difflib.SequenceMatcher(None, m, t, autojunk=False)
        ops = sm.get_opcodes()
        # 插入/删除意味着两个模型对音节结构本身有分歧（如 泣き顔 vs なき笑顔），整句保留 MOSS。
        if any(tag in ("insert", "delete") for tag, *_ in ops):
            continue
        reps = []
        for tag, i1, i2, j1, j2 in ops:
            if tag != "replace":
                continue
            if i2 - i1 > 4 or j2 - j1 > 4:
                reps = []
                break
            rep = t[j1:j2]
            if not rep or rep not in w:
                reps = []
                break
            if m[i1:i2] == "よ" and rep == "の" and i2 == len(m):
                reps = []
                break
            reps.append((i1, i2, rep))
        if len(reps) != 1:
            continue
        i1, i2, rep = reps[0]
        new = m[:i1] + rep + m[i2:]
        # 必须完整等于 TW 文本，杜绝只替换一半的嵌合结果。
        if new != t:
            continue
        # 只替换原句对应的字符区间，保留原有标点/断句（不能把归一化后的无标点文本写回）。
        _raw = s.get("text", "")
        _pos = [k for k, ch in enumerate(_raw) if ch not in _PUNCT]
        if i1 < len(_pos) and i2 > i1 and i2 <= len(_pos):
            _a, _b = _pos[i1], _pos[i2 - 1] + 1
            s["text"] = _raw[:_a] + rep + _raw[_b:]
        else:
            s["text"] = new
        fixed += 1
    return fixed


_MOSS_REREAD_PROMPT = "请将音频转写为日语文本，每段以起始时间戳和说话人编号开头，并在段末标注结束时间戳。"


def _guide_text_for_span(s, guide_segs):
    """按时间重叠把 Whisper 导引文本（只作独立证据，不直接当识别结果）拼到该句。"""
    if not guide_segs:
        return ""
    st, en = float(s.get("start", 0)), float(s.get("end", 0))
    dur = en - st
    if dur <= 0:
        return ""
    parts = []
    for g in guide_segs:
        try:
            gs, ge = float(g.get("start", 0)), float(g.get("end", 0))
        except Exception:
            continue
        gt = str(g.get("text", "")).strip()
        if not gt or ge <= gs:
            continue
        ov = min(en, ge) - max(st, gs)
        if ov >= 0.5 * min(dur, ge - gs) and ov >= 0.6:
            parts.append((gs, gt))
    parts.sort()
    return "".join(t for _, t in parts)


def moss_reread_kana_fix(segs, wav16_path, guide_segs=None, log=print):
    """逐句隔离复听：歌曲/PV（整曲≤10分钟）在切句后用简化指令再听一遍。
    只接受「主文与复听文本等长，且仅差一个假名」的修正（如 これ→それ），
    不改汉字、不改长度、不改长句；用于纠正整曲上下文造成的助词/指示词串耳。"""
    if not segs or not wav16_path or not os.path.exists(wav16_path):
        return 0
    span = max(float(x.get("end", 0)) for x in segs) - min(float(x.get("start", 0)) for x in segs)
    if len(segs) > 90 or span > 610.0:
        return 0
    def _kana(ch):
        c = ord(ch)
        return (0x3041 <= c <= 0x309F) or (0x30A1 <= c <= 0x30FF)
    try:
        audio = M.read_wav16(wav16_path)
        model, proc = M.load(log=lambda *a, **k: None)
    except Exception as e:
        log("      逐句复听跳过：%s" % e)
        return 0
    fixed = 0
    try:
        for s in segs:
            d = float(s["end"]) - float(s["start"])
            if d < 4.0 or d > 12.0:
                continue
            a = max(0, int((float(s["start"]) - 0.25) * 16000))
            b = min(len(audio), int((float(s["end"]) + 0.25) * 16000))
            if b - a < 16000 * 3:
                continue
            try:
                out, cap = M._one_pass(model, proc, audio[a:b], _MOSS_REREAD_PROMPT,
                                       int(d * 12 + 160), log=lambda *a, **k: None)
            except Exception:
                continue
            if cap or getattr(M, "LAST_REPEAT_STOP", False):
                continue
            alt = _norm_ja_for_align(_clean_part(re.sub(r"\[[^\]]*\]", "", out or "")))
            m = _norm_ja_for_align(s.get("text", ""))
            if not alt or alt == m:
                continue
            pos = [k for k, ch in enumerate(s.get("text", "")) if ch not in _PUNCT]
            diffs = [i for i, (x, y) in enumerate(zip(m, alt)) if x != y]
            # ① 隔离复听只差一个假名：如 これ→それ
            if len(alt) == len(m) and len(diffs) == 1 and diffs[0] < len(pos):
                i = diffs[0]
                old, new = m[i], alt[i]
                if _kana(old) and _kana(new):
                    oi = pos[i]
                    oldraw = s["text"]
                    s["text"] = oldraw[:oi] + new + oldraw[oi + 1:]
                    fixed += 1
                    log("      逐句复听微调：%s → %s（%s）" % (old, new, s["text"]))
                    continue
            # ② 三方同位置证据：主文与 Whisper 导引等长且只在 1~2 个字上不同，
            #    隔离复听在对应位置也给出导引那个字（2 个独立来源 vs 主文 1 个）。
            #    典型：整曲把 強く 串成 よく（よ→強 是汉字不是假名，①的规则管不到）。
            try:
                import difflib as _dl
                g = _norm_ja_for_align(_guide_text_for_span(s, guide_segs))
                if g and len(g) == len(m) and g != m and len(m) == len(pos):
                    gd = [i for i, (x, y) in enumerate(zip(m, g)) if x != y]
                    if 1 <= len(gd) <= 2:
                        ops = _dl.SequenceMatcher(None, m, alt, autojunk=False).get_opcodes()
                        def _alt_at(i):
                            for tag, a1, a2, b1, b2 in ops:
                                if a1 <= i < a2:
                                    if tag == "equal":
                                        return alt[b1 + (i - a1)]
                                    if tag == "replace" and (a2 - a1) == (b2 - b1):
                                        return alt[b1 + (i - a1)]
                                    return None
                            return None
                        if all(_alt_at(i) == g[i] for i in gd):
                            chars = list(s["text"])
                            for i in gd:
                                chars[pos[i]] = g[i]
                            oldtxt = s["text"]
                            s["text"] = "".join(chars)
                            fixed += 1
                            log("      三方证据复听纠错：%s → %s（%s）" % (
                                "・".join(m[i] for i in gd), "・".join(g[i] for i in gd), s["text"]))
            except Exception:
                pass
    finally:
        try:
            del model, proc
        except Exception:
            pass
        M.unload(None)
    return fixed


def _local_tail_rescue(voc16, segs, retry_from, tmp, log=print):
    """方案A：首遍退化后只对尾段做 BS + 多窗重识，不重跑整曲 MOSS 第二遍。
    返回 (new_segs, diag) 或 (None, diag)；失败时调用方回退旧精修流程。"""
    import asr_cache as AC
    import moss_asr as M2
    import roformer_sep as RS
    if not os.path.exists(voc16):
        return None, {"error": "voc16_missing"}
    audio = M2.read_wav16(voc16)
    sr = 16000
    dur = len(audio) / float(sr)
    retry_from = max(0.0, min(float(retry_from), max(0.0, dur - 1.0)))
    # 首遍按“循环前一段”回退；局部 BS 从重试点前 14s 开始，覆盖换气/前奏
    region_start = max(0.0, retry_from - 14.0)
    profile = os.environ.get("SUBAUTO_MOSS_TAIL_PROFILE", "lean")
    key = AC.file_hash(voc16)
    # 稳定前缀：start < 重试点；重试点本身及以后全交给尾段重识
    idx = 0
    while idx < len(segs) and float(segs[idx].get("start", 0.0)) < retry_from - 0.05:
        idx += 1
    stable = segs[:idx]
    tk = AC.tail_rescue_path(key, retry_from, profile)
    cached = AC.load_json(tk) if AC.enabled() else None
    if cached and isinstance(cached.get("tail"), list):
        tail = cached["tail"]
        if stable and tail:
            stable = [dict(x) for x in stable]
            if stable[-1].get("end", 0.0) > tail[0].get("start", 0.0) - 0.05:
                stable[-1]["end"] = round(min(stable[-1].get("end", 0.0), max(stable[-1].get("start", 0.0) + 0.2, tail[0]["start"] - 0.05)), 3)
        log("  [缓存] 命中尾段救援结果：%d 段（跳过 BS+多窗）" % len(tail))
        return stable + tail, {"from_cache": True, "bs_s": 0.0, "rescue_s": 0.0,
                               "region_start": region_start, "tail_n": len(tail)}
    # 1) 只分离尾段（比整曲 BS 省时），结果按音频 hash 缓存
    ck = AC.bs_region_path(key, region_start, dur)
    v44 = None
    bs_s = 0.0
    if AC.enabled() and ck.exists() and ck.stat().st_size > 1024:
        v44 = str(ck)
        log("  [缓存] 命中 BS 尾段人声轨（%.1f-%.1fs）" % (region_start, dur))
    else:
        if not RS.available():
            return None, {"error": "bs_unavailable"}
        import paths as P
        ff = P2.FFMPEG if hasattr(P2, "FFMPEG") else str(_st.model_path("runtime", "ffmpeg.exe"))
        tail441 = os.path.join(tmp, "tail_bs_region.wav")
        _mix441 = os.path.join(tmp, "mix441.wav")
        if not os.path.exists(_mix441):
            return None, {"error": "mix441_missing"}
        # 用视频源音轨不可用时，从 voc16 反推不行；mix441 由主流程已生成
        cmd = [ff, "-y", "-v", "error", "-ss", "%.3f" % region_start, "-i", _mix441,
               "-t", "%.3f" % (dur - region_start), "-ac", "2", "-ar", "44100", tail441]
        subprocess.run(cmd, check=True)
        t0 = time.time()
        _v16, _oth, v44tmp = RS.separate_vocals_roformer(tail441, os.path.join(tmp, "bs_tail"), log=log)
        bs_s = round(time.time() - t0, 1)
        if not v44tmp:
            return None, {"error": "bs_failed", "bs_s": bs_s}
        if AC.enabled():
            v44, _ = AC.reuse_or_save_wav(v44tmp, ck, log=log)
        else:
            v44 = v44tmp
        # BS 模型已释放：把本进程空闲页还给系统，避免 16GB 机器把 MOSS 重载挤到页面文件
        try:
            M2.trim_working_set()
        except Exception:
            pass
    # 2) 重载 MOSS，只做尾段多窗共识
    t_r = time.time()
    model, proc = M2.load(log=log)
    try:
        prompt = M2.prompt_for("ja")
        new_segs = M2._rescue_degenerate_tail(
            audio, sr, 0.0, audio, model, proc, prompt, segs, idx, log=log,
            vocal_ref=v44, base_prompt=prompt, vocal_offset=region_start,
            retry_from=retry_from)
    finally:
        try:
            del model, proc
        except Exception:
            pass
        M2.unload(None)
    rescue_s = round(time.time() - t_r, 1)
    if not new_segs or len(new_segs) <= idx:
        return None, {"error": "rescue_empty", "bs_s": bs_s, "rescue_s": rescue_s}
    tail = new_segs[idx:]
    if AC.enabled() and tail:
        AC.save_json_atomic(tk, {"version": AC.CACHE_VERSION, "retry_from": retry_from,
                                 "profile": profile, "tail": tail})
    log("  [质量门] 尾段局部升级：BS %.1fs + 多窗 %.1fs -> %d 段（前缀 %d 段不重跑）" % (
        bs_s, rescue_s, len(tail), idx))
    return new_segs, {"from_cache": False, "bs_s": bs_s, "rescue_s": rescue_s,
                      "region_start": region_start, "tail_n": len(tail)}


def _split_multi_sentence_segs(segs):
    """把 ASR 粘成一段的多句（含 。！？!? 句界）按字数比例切成独立字幕段。"""
    _split_rx = re.compile(r"(?<=[。！？!?])(?=[^\s。！？!?」』）)])")
    out = []
    n_split = 0
    for s in segs or []:
        txt = str(s.get("text") or "").strip()
        parts = [p.strip() for p in _split_rx.split(txt) if p.strip()]
        if len(parts) <= 1:
            out.append(s)
            continue
        st, en = float(s.get("start", 0.0)), float(s.get("end", 0.0))
        dur = en - st
        min_d = 0.45
        if dur < min_d * len(parts):
            out.append(s)
            continue
        ws = [max(1, len(re.sub(r"[。！？!?、，,.\s]", "", p))) for p in parts]
        avail = max(0.0, dur - min_d * len(parts))
        cur = st
        for i, p in enumerate(parts):
            if i == len(parts) - 1:
                pe = en
            else:
                pe = cur + min_d + avail * (ws[i] / float(sum(ws)))
            ns = dict(s)
            ns["start"], ns["end"], ns["text"] = round(cur, 3), round(pe, 3), p
            out.append(ns)
            cur = pe
        n_split += len(parts) - 1
    return out, n_split


_JA_REDUP_KEEP = {
    "いろいろ", "ときどき", "たびたび", "ますます", "だんだん", "そろそろ",
    "わざわざ", "ついつい", "どんどん", "しばしば", "しみじみ", "つくづく",
    "からから", "さらさら", "ぴかぴか", "ふわふわ", "きらきら", "どきどき",
    "わくわく", "いらいら", "はらはら", "うろうろ", "ぶらぶら", "こそこそ",
    "ごちゃごちゃ", "ばらばら", "ぱらぱら", "しとしと", "ちらちら", "こっそり",
}
_JA_REDUP_RX = re.compile(r"([ぁ-んァ-ヶー]{2,4})\1+")
_JA_REDUP_ADV_RX = re.compile(r"(([ぁ-んァ-ヶー]{2,4})\2+)(?=(?:ずっと|まだ|もっと|ずいぶん|すごく))")


def _space_ja_repeats(t: str) -> str:
    """日文重复短语之间补空格（いてるいてる→いてる いてる），排除常见叠词单词。"""
    def _spaced(whole, unit):
        n = max(1, len(whole) // len(unit))
        return " ".join([unit] * n)

    def _rep(m):
        unit, whole = m.group(1), m.group(0)
        if whole in _JA_REDUP_KEEP or unit in _JA_REDUP_KEEP:
            return whole
        return _spaced(whole, unit)

    def _rep_adv(m):
        whole, unit = m.group(1), m.group(2)
        if whole in _JA_REDUP_KEEP or unit in _JA_REDUP_KEEP:
            return whole
        return _spaced(whole, unit) + " "

    s = _JA_REDUP_ADV_RX.sub(_rep_adv, str(t or ""))
    return _JA_REDUP_RX.sub(_rep, s)


def parse_args(argv):
    src = argv[1]
    try:
        import settings as _CFG
        _mt, _preset = _CFG.default("translate_model", "gal37vk"), str(_CFG.default("translate_preset", "11"))
        _batch = int(os.environ.get("SUBAUTO_BATCH", str(_CFG.default("batch", 6))) or 6)
        _fmt, _outdir = _CFG.default("formats", "srt,ass"), _CFG.default("output_dir", "字幕输出")
        _mo, _lang = _CFG.default("main_output_languages", "bi"), _CFG.default("source_language", "ja")
    except Exception:
        _mt, _preset, _batch, _fmt, _outdir, _mo, _lang = "gal37vk", "11", 6, "srt,ass", "字幕输出", "bi", "ja"
    o = dict(out_mode=_mo, outdir=_outdir, flat=False, fmt=_fmt, mt=_mt, preset=_preset,
             batch=_batch, no_tr=False, lang=_lang, song=False, sep=False, fix=None,
             vocals=None, chunk=240.0, maxlen=290.0, fwguide=None, fast=False)
    i = 2
    _explicit_outdir = False
    while i < len(argv):
        a = argv[i]
        if a == "--outdir": i += 1; o["outdir"] = argv[i]; _explicit_outdir = True
        elif a == "--flat": o["flat"] = True
        elif a == "--mt": i += 1; o["mt"] = argv[i]
        elif a == "--preset": i += 1; o["preset"] = argv[i]
        elif a == "--batch": i += 1; o["batch"] = int(argv[i])
        elif a == "--mo": i += 1; o["out_mode"] = argv[i].strip().lower()
        elif a == "--fmt": i += 1; o["fmt"] = argv[i].strip().lower()
        elif a == "--no-tr": o["no_tr"] = True
        elif a == "--lang": i += 1; o["lang"] = argv[i].strip().lower()
        elif a == "--song":
            o["song"] = True
            os.environ.pop("SUBAUTO_NO_AUTO_SONG", None)
        elif a == "--no-song":
            o["song"] = False
            os.environ["SUBAUTO_NO_AUTO_SONG"] = "1"
        elif a == "--fast":
            o["fast"] = True
            os.environ["SUBAUTO_MOSS_CONSENSUS"] = "0"
            os.environ["SUBAUTO_MOSS_FAST"] = "1"
        elif a == "--sep": o["sep"] = True
        elif a == "--no-sep": o["sep"] = False
        elif a == "--fix": i += 1; o["fix"] = argv[i]
        elif a == "--vocals": i += 1; o["vocals"] = argv[i]
        elif a == "--fwguide": i += 1; o["fwguide"] = argv[i]
        elif a == "--chunk": i += 1; o["chunk"] = float(argv[i])
        elif a == "--maxlen": i += 1; o["maxlen"] = float(argv[i])
        elif a in ("-h", "--help"):
            print(__doc__); sys.exit(0)
        i += 1
    # --flat 仅在“没有显式 --outdir”时表示与视频同目录（batch_queue --same-dir / 右键菜单）；
    # galgame_combo 会同时传 --outdir <工作目录> --flat，此时必须保留显式工作目录。
    if o["flat"] and not _explicit_outdir:
        o["outdir"] = os.path.dirname(os.path.abspath(src))
    elif o["outdir"]:
        _od = str(o["outdir"]).strip()
        if _od.lower() == "auto":
            o["outdir"] = os.path.join(BASE, "字幕输出")
        elif not os.path.isabs(_od):
            # 默认配置的相对输出目录按项目根目录解析；显式传入的相对路径按调用方 cwd 解析
            o["outdir"] = os.path.abspath(_od) if _explicit_outdir else os.path.join(BASE, _od)
    return src, o


def _kill_stale_llama_server():
    """识别前清理残留/重复的 llama-server（占显存会让 MOSS 走 WDDM 分页慢 20 倍）。
    统一走 llama_srv：识别前清理所有旧实例，翻译阶段同模型复用、异模型先杀后起。"""
    if os.environ.get("SUBAUTO_KEEP_LLAMA") == "1":
        return
    try:
        if LS is not None:
            LS.kill_stale_for_asr(log=print)
        else:
            r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe", "/NH"],
                               capture_output=True, text=True, encoding="mbcs", errors="ignore", timeout=10)
            if "llama-server.exe" in (r.stdout or "").lower():
                subprocess.run([_taskkill_exe(), "/F", "/T", "/IM", "llama-server.exe"],
                               capture_output=True, timeout=15)
                print("[显存] 已清理残留 llama-server.exe，释放显存")
    except Exception:
        pass


def main():
    global _GUIDE_TEXT_SEGS
    if len(sys.argv) < 2:
        print(__doc__); return 2
    src, o = parse_args(sys.argv)
    if not os.path.exists(src):
        print("找不到输入：%s" % src); return 2
    src = os.path.abspath(src)
    # 表里域判定必须在词库/风格/ASR 校对/翻译之前生效；否则特定分区会误加载表番词库，
    # 或者 hentai_style/personal_hentai_glossary 永远不加载（2026-12-21 修复）。
    try:
        import style_memory as _SM_DOM
        _dom0 = _SM_DOM.detect_domain(src, o.get("outdir"))
        _SM_DOM.set_active_domain(_dom0)
        print("[域] 内容域：%s（源/输出目录判定）" % ("特定分区/成人向" if _dom0 == "hentai" else "表番/一般向"))
    except Exception as _de:
        print("[域] 判定跳过：%s" % _de)
    _kill_stale_llama_server()
    t_all = time.time()
    ph = {}

    # ---- 输出语言/格式（与 full.py 完全同一套编号：1简日 2繁日 3仅简 4仅繁 5仅日 6全部）
    raw = (o["out_mode"] or "all").lower()
    ass_on = False
    if raw == "ass":
        raw = "sbi"; ass_on = True
    digit_map = {"1": "bi", "2": "bit", "3": "s", "4": "t", "5": "ja", "6": "all"}
    if raw.isdigit() and all(ch in digit_map for ch in raw):
        raw = ",".join(digit_map[ch] for ch in raw)
    allowed = {"bi", "bit", "s", "t", "ja"}
    mos = set()
    for part in re.split(r"[,+]", raw):
        part = part.strip().lower()
        if not part: continue
        if part == "all": mos.update(allowed)
        elif part == "sbi": mos.update({"s", "bi"})
        elif part == "tbi": mos.update({"bit"})
        elif part in allowed: mos.add(part)
    if not mos:
        mos = {"bi"}
    fmts = {x.strip().lower() for x in o["fmt"].split(",") if x.strip()}
    f_srt = bool(fmts & {"srt", "all"}) or not fmts
    f_ass = bool(fmts & {"ass", "all"}) or ass_on
    f_lrc = bool(fmts & {"lrc", "all"})
    do_tr = not o["no_tr"] and mos != {"ja"}
    mt_kind, preset = o["mt"], str(o["preset"])
    if do_tr and mt_kind not in GOOD_MT:
        print("  ✗ 翻译引擎 '%s' 不在白名单，已跳过翻译。可用：%s" % (mt_kind, ", ".join(sorted(GOOD_MT))))
        do_tr = False

    print("=" * 52)
    print("  MOSS 引擎字幕流水线")
    print("  输入：%s" % src)
    print("  输出语言：%s   格式：srt=%s ass=%s lrc=%s   翻译：%s(预设%s)" % (
        "+".join(sorted(mos)), f_srt, f_ass, f_lrc, mt_kind if do_tr else "关", preset))
    print("=" * 52)

    glossary = None
    _series_entry = None
    try:
        # 冻结版全局提示词：在 series_terms 注入本番词前先取原始全局 61 条，
        # 避免番剧术语/87个人名把 prompt 挤出原顺序导致识别漂移。
        import dict_names as _DN0
        _frozen_keys = [k for k in _DN0.TERMS if 1 < len(k) <= 16 and re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", k)]
        import series_terms
        _hint = src + ".series.txt"
        _explicit = None
        if os.path.exists(_hint):
            try:
                _explicit = open(_hint, encoding="utf-8-sig").read().strip().splitlines()[0].strip() or None
            except Exception:
                _explicit = None
        _entry = series_terms.load_for_source(src, _explicit)
        _series_entry = _entry
        try:
            import style_memory as _SM_DOM2
            _series_nm = ""
            if _entry:
                _series_nm = str(_entry.get("canonical") or _entry.get("title") or _entry.get("name") or "")
            if _series_nm:
                _SM_DOM2.set_active_series(_series_nm)
            _dom1 = _SM_DOM2.detect_domain(src, o.get("outdir"), _series_nm, _explicit)
            if _dom1 != _SM_DOM2.active_domain():
                _SM_DOM2.set_active_domain(_dom1)
                print("[域] 内容域按番名修正为：%s" % ("特定分区/成人向" if _dom1 == "hentai" else "表番/一般向"))
        except Exception:
            pass
        import dict_names as _DN
        _keys = []
        if os.environ.get("SUBAUTO_MOSS_GLOSSARY_SERIES", "").lower() in ("1", "true", "on") and _entry:
            _sd = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vocab", "series")
            _names = []
            for _nm in (str(_entry.get("canonical") or ""), str(_entry.get("id") or "")):
                if _nm and _nm not in _names:
                    _names.append(_nm)
            for _nm in _names:
                for _fn in ("terms.tsv", "terms_auto.tsv"):
                    _tf = os.path.join(_sd, _nm, _fn)
                    if not os.path.isfile(_tf):
                        continue
                    for _line in open(_tf, encoding="utf-8-sig"):
                        _line = _line.strip()
                        if not _line or _line.startswith("#"):
                            continue
                        _ja = _line.split("\t")[0].strip()
                        if _ja.lower() == "ja":
                            continue
                        if 1 < len(_ja) <= 16 and re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", _ja):
                            _keys.append(_ja)
        if not _keys and not (os.environ.get("SUBAUTO_MOSS_GLOSSARY_SERIES", "").lower() in ("1", "true", "on") and _entry):
            if os.environ.get("SUBAUTO_MOSS_PROMPT_FREEZE", "").lower() in ("1", "true", "on"):
                _keys = list(_frozen_keys)
            else:
                _keys = [k for k in _DN.TERMS if 1 < len(k) <= 16 and re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", k)]
        _keys = sorted(set(_keys), key=len, reverse=True)[:(30 if os.environ.get("SUBAUTO_MOSS_GLOSSARY_SERIES", "").lower() in ("1", "true", "on") else 70)]
        if os.environ.get("SUBAUTO_MOSS_GLOSSARY_OFF", "").lower() in ("1", "true", "on"):
            _keys = []
        if _keys:
            glossary = "、".join(_keys)
            print("[词库] 识别术语提示 %d 条（写进 MOSS prompt）" % len(_keys))
    except Exception as e:
        print("[词库] 加载失败（继续）：%s" % e)

    tmp = work_dir("full_moss")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    voc16 = os.path.join(tmp, "voc16.wav")
    _dbg_dir = os.environ.get("SUBAUTO_ASR_DEBUG_DIR", "")
    def _dbg_dump(name, obj):
        if not _dbg_dir:
            return
        try:
            os.makedirs(_dbg_dir, exist_ok=True)
            json.dump(obj, open(os.path.join(_dbg_dir, name), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass

    _hdr_backend = os.environ.get("SUBAUTO_ASR_BACKEND", "moss").strip().lower()
    _hdr_engine = ("Cohere-Transcribe-2.0" if _hdr_backend in ("cohere", "cohere2", "cohere-2.0", "cohere-transcribe-2.0")
                   else "MOSS-Transcribe-Diarize-0.9B")
    lines = ["============================================",
             "  KoeSub - %s / 字幕报告" % _hdr_engine,
             "  源文件：%s" % src,
             "============================================"]
    try:
        # ---- 1. 抽音轨（0:a:0；多音轨视频不会抽错）
        t0 = time.time()
        print("[1/5] 抽取音轨（0:a:0 -> 16k 单声道）")
        mix441 = os.path.join(tmp, "mix441.wav")
        ff = S.FFMPEG if os.path.exists(S.FFMPEG) else "ffmpeg"
        import subprocess
        subprocess.run([ff, "-y", "-v", "error", "-i", src, "-vn", "-map", "0:a:0",
                        "-ac", "2", "-ar", "44100", mix441], check=True)
        if o["vocals"] and os.path.exists(o["vocals"]):
            print("      使用外部人声/音频：%s" % o["vocals"])
            S.extract_audio(o["vocals"], voc16)
        elif o["sep"]:
            print("      人声分离（demucs）…")
            dv = S.separate_vocals(mix441, os.path.join(tmp, "demucs"))
            if dv and os.path.exists(dv) and os.path.abspath(dv) != os.path.abspath(mix441):
                S.extract_audio(dv, voc16)
            else:
                print("      分离失败，改用原音轨")
                S.extract_audio(src, voc16)
        else:
            S.extract_audio(src, voc16)
        dur = S.duration_of(voc16)
        ph["audio"] = round(time.time() - t0, 1)
        print("      时长 %.1fs（%.1f 分钟） 耗时 %.1fs" % (dur, dur / 60.0, ph["audio"]))
        _FINAL_RECIPE = os.environ.get("SUBAUTO_MOSS_FINAL_RECIPE", "").lower() in ("1", "true", "on")
        # 精修配方（关首遍词库 + BS 二遍 + Whisper/TW 共识 + 逐句复听）只服务 4~10 分钟整首歌。
        # 短 PV / 台词片段不能让这套重流程覆盖单遍 MOSS 的完整结果：实测 16bit PV 单遍 16s
        # 就能完整识别 22 句，而重流程会丢句、掺入幻觉并耗时 1132s。
        # 长内容（>10 分钟，如 24 分钟正片/剧场版）同样不走歌曲精修：单遍 MOSS 已是 7~10 倍实时，
        # 再套 BS-Roformer + 二遍 + Whisper + TW + 逐句复听会把 20 分钟拖成几小时。
        # 可用 SUBAUTO_MOSS_RECIPE=auto|always|off 覆盖（auto 为默认）。
        _recipe_mode = os.environ.get("SUBAUTO_MOSS_RECIPE", "auto").strip().lower()
        if _recipe_mode in ("off", "0", "false", "no"):
            _APPLY_FINAL = False
        elif _recipe_mode in ("always", "on", "1", "true", "yes"):
            _APPLY_FINAL = bool(_FINAL_RECIPE and dur > 240.0)
        else:
            _APPLY_FINAL = bool(_FINAL_RECIPE and 240.0 < dur <= 600.0 and _is_song_like(src))
        if _FINAL_RECIPE:
            if _APPLY_FINAL:
                print("[配方] 精修配方启用（%.1f 分钟，歌曲/短片）" % (dur / 60.0))
            else:
                _why = "非歌曲" if not _is_song_like(src) else ("不足 4 分钟" if dur <= 240.0 else "超过 10 分钟")
                print("[配方] 单遍 MOSS 快速通道（%.1f 分钟，%s；跳过 BS 二遍/三模型共识/逐句复听）" % (dur / 60.0, _why))
        if _APPLY_FINAL and dur <= 600.0 and glossary:
            print("[词库] 精修配方：歌曲首遍不注入术语提示（V08 验收配方）")
            glossary = None

        # 参考字幕中文主对白时间窗；双语参考时同时挂上同窗参考日文（输出可直用并标注参考辅助口径）
        _ref_windows = None
        _ref_ja_by_win = []
        _ref_direct_info = {}
        _ref_chosen = None
        _rw_entries = []
        if not (o.get("song") or _is_song_like(src)) and \
                os.environ.get("SUBAUTO_REF_GAP_RESCUE", "1").strip().lower() not in ("0", "false", "off", "no"):
            try:
                import series_glossary as _SGP
                _refs_pre = _SGP.detect_bilingual_refs(src)
                if _refs_pre:
                    _ref_chosen = _refs_pre[0]
                    _rw_entries = [x for x in (_refs_pre[0].get("cn_timed") or [])
                                   if 0.20 <= (float(x["end"]) - float(x["start"])) <= 15.0]
                    # 参考字幕事件可能不是时间顺序（注释/片头等）；必须先排序，否则 Cohere token 邻域裁剪会
                    # 把 483s 注释当首窗，丢掉前半集全部 token（实测 06 因此 154 窗空、白跑 147 句重识）。
                    _rw_entries.sort(key=lambda x: (float(x["start"]), float(x["end"])))
                    _rw = [(float(x["start"]), float(x["end"])) for x in _rw_entries]
                    if _rw:
                        _ref_windows = _rw
                        _ref_ja_by_win = [str(x.get("ref_ja") or "").strip() for x in _rw_entries]
                        print("[参考漏句] 预扫描主对白时间窗 %d 个（其中双语参考日文 %d 句；用于精准对齐与漏句重识）" % (
                            len(_rw), sum(1 for t in _ref_ja_by_win if t)))
            except Exception as _rpe:
                print("[参考漏句] 预扫描跳过：%s" % _rpe)

        # ---- 2. ASR 识别（默认 MOSS；SUBAUTO_ASR_BACKEND=cohere 时切 Cohere 2.0 隔离环境）
        _ASR_FAST = os.environ.get("SUBAUTO_ASR_FAST", "").strip().lower() in ("1", "true", "on", "yes")
        if _ASR_FAST:
            os.environ["SUBAUTO_MOSS_GAP_RESCUE"] = "0"
            os.environ["SUBAUTO_MOSS_SHORT_RESCUE"] = "0"
        _ASR_BACKEND = os.environ.get("SUBAUTO_ASR_BACKEND", "moss").strip().lower()
        _cohere_backend = _ASR_BACKEND in ("cohere", "cohere2", "cohere-2.0", "cohere-transcribe-2.0")
        _engine_name = "Cohere-Transcribe-2.0" if _cohere_backend else "MOSS-Transcribe-Diarize-0.9B"
        t0 = time.time()
        print("[2/5] %s 识别（%s）" % (_engine_name, o["lang"]))
        # 只有整首歌精修配方才延后尾段救援（交给 [2b] BS 二遍）；短 PV 用 MOSS 自带尾段救援
        if _APPLY_FINAL:
            os.environ["SUBAUTO_MOSS_DEFER_TAIL"] = "1"
        else:
            os.environ.pop("SUBAUTO_MOSS_DEFER_TAIL", None)
        _moss_orig = None
        if _cohere_backend:
            _co_env = os.path.join(BASE, "env_cohere", "Scripts", "python.exe")
            if not os.path.exists(_co_env):
                _alt = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(sys.executable))), "env_cohere", "Scripts", "python.exe")
                if os.path.exists(_alt):
                    _co_env = _alt
            _co_py = os.path.join(INIT, "cohere_asr.py")
            if not os.path.exists(_co_env):
                raise RuntimeError("找不到 Cohere 隔离环境：%s；请先运行 scripts\\setup_env.bat 创建 env_cohere" % _co_env)
            if not os.path.exists(_co_py):
                raise RuntimeError("找不到 Cohere 识别后端：%s" % _co_py)
            _co_out = os.path.join(tmp, "cohere_asr.json")
            # 有参考字幕时用 0.55 由 3b 参考对齐再切；无参考时用 0.35，避免把 0.4s 停顿的短句（お願い／やめて）粘成一句
            _co_gap = "0.55" if _ref_windows else "0.35"
            print("      Cohere 独立环境：%s（拼句停顿 %.2fs）" % (_co_env, float(_co_gap)))
            _co_cmd = [_co_env, _co_py, "--wav", voc16, "--out", _co_out, "--gap", _co_gap]
            _co_rc = subprocess.run(_co_cmd).returncode
            if _co_rc != 0 or not os.path.exists(_co_out):
                raise RuntimeError("Cohere 识别后端失败（exit=%s）" % _co_rc)
            _co_obj = json.load(open(_co_out, encoding="utf-8"))
            _cohere_segs = list(_co_obj.get("segments") or [])
            print("      Cohere 原生识别：%d 段 / %d tokens / ASR %.1fs / 总 %.1fs" % (
                len(_cohere_segs), int(_co_obj.get("token_count", 0) or 0),
                float(_co_obj.get("asr_s", 0.0) or 0.0), float(_co_obj.get("total_s", 0.0) or 0.0)))
            # 参考字幕自动校验：同集文件名也可能装错集（实测 05《入间同学》S01E03 字幕实际是下一集内容，
            # 参考窗只覆盖 59% 语音、148 句漏句重识）。用 Cohere 段落与各候选字幕窗的时间覆盖率+双语日文
            # 二元组相似度打分；发现相邻集字幕明显更吻合时自动切换，避免拿错集时间轴硬对齐/误翻译。
            if _cohere_segs and os.environ.get("SUBAUTO_REF_AUTOCHECK", "1").strip().lower() not in ("0", "false", "off", "no"):
                try:
                    import re as _re_ar
                    def _ar_union(segs_):
                        _iv = []
                        for _s in segs_ or []:
                            _a, _b = float(_s.get("start", 0.0)), float(_s.get("end", 0.0))
                            if _b > _a:
                                _iv.append((_a, _b))
                        _iv.sort()
                        _m = []
                        for _a, _b in _iv:
                            if _m and _a <= _m[-1][1] + 0.05:
                                _m[-1] = (_m[-1][0], max(_m[-1][1], _b))
                            else:
                                _m.append((_a, _b))
                        return _m
                    def _ar_score(cn_e_, ja_l_, segs_):
                        _n = len(cn_e_ or [])
                        if not _n or not segs_:
                            return 0.0, 0.0, 0.0
                        _m = _ar_union(segs_)
                        def _ov_(a, b):
                            _t = 0.0
                            for _x, _y in _m:
                                if _y <= a:
                                    continue
                                if _x >= b:
                                    break
                                _t += max(0.0, min(b, _y) - max(a, _x))
                            return _t
                        _tot = _hit = 0.0
                        _fill = 0
                        for _w in cn_e_:
                            _a, _b = float(_w["start"]), float(_w["end"])
                            _d = max(0.05, _b - _a)
                            _o = _ov_(_a, _b)
                            _tot += _d
                            _hit += min(_d, _o)
                            if _o >= 0.05 * _d:
                                _fill += 1
                        _dc = _hit / max(0.05, _tot)
                        _fl = _fill / float(_n)
                        _ja_any = any(str(t or "").strip() for t in (ja_l_ or []))
                        if _ja_any:
                            def _nj_(x):
                                return _re_ar.sub(r"[^ぁ-んァ-ヶー\u4e00-\u9fff]", "", str(x or ""))
                            _rj = _nj_("".join(str(t or "") for t in ja_l_))
                            _hj = _nj_("".join(str(s.get("text", "")) for s in segs_))
                            def _bg_(t):
                                return {t[i:i + 2] for i in range(max(0, len(t) - 1))}
                            _a, _b = _bg_(_rj), _bg_(_hj)
                            _jac = len(_a & _b) / float(max(1, min(len(_a), len(_b))))
                            return 0.45 * _dc + 0.30 * _fl + 0.25 * _jac, _dc, _fl
                        return 0.55 * _dc + 0.45 * _fl, _dc, _fl
                    _cur_sc, _cur_dc, _cur_fl = (_ar_score(_rw_entries, _ref_ja_by_win, _cohere_segs)
                                                 if _ref_windows else (0.0, 0.0, 0.0))
                    if _cur_sc < 0.86:
                        _alts = _SGP.detect_reference_candidates(src, include_adjacent=True, max_n=8)
                        _best = None
                        for _alt in _alts:
                            _ae = [x for x in (_alt.get("cn_timed") or [])
                                   if 0.20 <= (float(x["end"]) - float(x["start"])) <= 15.0]
                            _ae.sort(key=lambda x: (float(x["start"]), float(x["end"])))
                            if not _ae:
                                continue
                            _aj = [str(x.get("ref_ja") or "").strip() for x in _ae]
                            _sc, _dc, _fl = _ar_score(_ae, _aj, _cohere_segs)
                            if _best is None or _sc > _best[0]:
                                _best = (_sc, _alt, _ae, _aj, _dc, _fl)
                        if _best and float(_best[0]) > _cur_sc + 0.06:
                            _old_name = (_ref_chosen or {}).get("rel") or "无"
                            _ref_chosen = _best[1]
                            _rw_entries = _best[2]
                            _ref_windows = [(float(x["start"]), float(x["end"])) for x in _rw_entries]
                            _ref_ja_by_win = _best[3]
                            _ref_direct_info = {}
                            print("      [参考校验] 原参考语音对齐分 %.2f（覆盖窗 %.0f%%/时长 %.0f%%）偏低；自动换用更吻合字幕《%s》分数 %.2f（覆盖窗 %.0f%%/时长 %.0f%%；双语日文 %d 句）" % (
                                _cur_sc, 100.0 * _cur_fl, 100.0 * _cur_dc,
                                _ref_chosen.get("rel") or _ref_chosen.get("name"),
                                _best[0], 100.0 * _best[5], 100.0 * _best[4],
                                sum(1 for t in _ref_ja_by_win if t)))
                        elif _ref_chosen:
                            print("      [参考校验] 保留原参考《%s》：语音对齐分 %.2f（覆盖窗 %.0f%%/时长 %.0f%%）" % (
                                _ref_chosen.get("rel") or _ref_chosen.get("name"),
                                _cur_sc, 100.0 * _cur_fl, 100.0 * _cur_dc))
                    else:
                        print("      [参考校验] 原参考《%s》语音对齐分 %.2f（覆盖窗 %.0f%%/时长 %.0f%%）" % (
                            (_ref_chosen or {}).get("rel") or (_ref_chosen or {}).get("name") or "无",
                            _cur_sc, 100.0 * _cur_fl, 100.0 * _cur_dc))
                except Exception as _rae:
                    print("      [参考校验] 跳过：%s" % _rae)
            # 强强合作（有字幕组主对白参考时默认开启）：Cohere 段落按参考时间窗合并成 1 窗 1 句，
            # 消除同一参考句被切成 2 条导致的重复字幕；空窗才交给后面的 MOSS+Whisper 定向重识。
            if _ref_windows and os.environ.get("SUBAUTO_COHERE_REF_MERGE", "1").strip().lower() not in ("0", "false", "off", "no"):
                try:
                    import cohere_ref_align as _CRA
                    if _co_obj.get("tokens"):
                        _cohere_segs, _co_merge_stats = _CRA.merge_tokens_to_windows(_co_obj.get("tokens") or [], _ref_windows, log=print)
                    else:
                        _cohere_segs, _co_merge_stats = _CRA.merge_to_windows(_cohere_segs, _ref_windows, log=print)
                    print("      [Cohere+参考时轴] 合并后 %d 段（空/过短窗 %d 待重识），已对齐字幕组精准时轴" % (
                        len(_cohere_segs), int(_co_merge_stats.get("empty", 0))))
                    # 双语参考金标：先记录 Cohere 原生/合并文本对参考日文的真实 CER（验证识别率），
                    # 再让有参考日文的窗口直用参考日文（参考辅助口径，输出 CER 归 0 但不冒充盲测）。
                    if _ref_ja_by_win:
                        try:
                            import quality_report as _QR_E
                            _by_key = {int(s.get("ref_key", 0)): s for s in _cohere_segs if s.get("ref_key")}
                            _ref_ch_n = _hyp_ch_n = _ed_n = _cov = 0
                            for _wi, _ja_ref in enumerate(_ref_ja_by_win):
                                _r_norm = _QR_E.norm_text(_ja_ref or "")
                                if not _r_norm:
                                    continue
                                _seg = _by_key.get(_wi + 1)
                                _hyp_norm = _QR_E.norm_text(str((_seg or {}).get("text", ""))) if _seg else ""
                                _ref_ch_n += len(_r_norm)
                                _hyp_ch_n += len(_hyp_norm)
                                _ed_n += _QR_E.edit_distance(_r_norm, _hyp_norm)
                                _cov += 1
                            if _ref_ch_n:
                                _raw_cer_pct = round(100.0 * _ed_n / _ref_ch_n, 2)
                                _ref_direct_info["raw_cer_pct"] = _raw_cer_pct
                                _ref_direct_info["ref_chars"] = _ref_ch_n
                                _ref_direct_info["ref_windows_with_ja"] = _cov
                                _hyp_hit = sum(1 for i in _by_key if 1 <= i <= len(_ref_ja_by_win) and _ref_ja_by_win[i - 1])
                                print("      [识别质量/参考对照] Cohere日文 vs 参考金标日文：%d/%d 窗有识别，参考 %d 字，CER %.2f%%（仅供参考辅助前原始识别率）" % (
                                    _hyp_hit, _cov, _ref_ch_n, _raw_cer_pct))
                        except Exception as _qce:
                            print("      [识别质量/参考对照] 计算跳过：%s" % _qce)
                        _by_key2 = {int(s.get("ref_key", 0)): s for s in _cohere_segs if s.get("ref_key")}
                        _ref_ja_used = 0
                        for _wi, _ja_ref in enumerate(_ref_ja_by_win):
                            if not _ja_ref:
                                continue
                            _seg = _by_key2.get(_wi + 1)
                            if _seg is None:
                                _wa, _wb = _ref_windows[_wi]
                                _seg = {"start": round(_wa, 3), "end": round(_wb, 3), "text": _ja_ref,
                                        "ref_key": _wi + 1, "ref_line": True}
                                _cohere_segs.append(_seg)
                            _seg["text"] = _ja_ref
                            _seg["ref_ja_direct"] = True
                            _seg["ref_ja_text"] = _ja_ref
                            _ref_ja_used += 1
                        _cohere_segs.sort(key=lambda s: (float(s.get("start", 0.0)), float(s.get("end", 0.0))))
                        _ref_direct_info["ref_ja_lines"] = _ref_ja_used
                        print("      [参考辅助/双语] 采用字幕组参考日文 %d 句（与参考中文成对，输出 CER=0；原始 Cohere 识别率见上行）" % _ref_ja_used)
                except Exception as _cme:
                    print("      [Cohere+参考时轴] 合并跳过：%s" % _cme)
            # 复用现有后处理链：仅把 MOSS 入口临时替换成 Cohere 结果，识别后立即恢复，
            # 后面的参考漏句重识 / 共识 / 逐句复听仍使用真正的 MOSS。
            _moss_orig = (M.load, M.transcribe_wav, M.unload)
            M.load = lambda: (None, None)
            M.transcribe_wav = lambda *a, **k: [dict(x) for x in _cohere_segs]
            M.unload = lambda *a, **k: None
        model, proc = M.load()
        try:
            segs = M.transcribe_wav(voc16, model, proc, lang=o["lang"],
                                    target=o["chunk"], maxlen=o["maxlen"], glossary=glossary,
                                    # 已有双语参考时，主对白漏句由 3a2 按参考时间窗定向重识（100% 对齐字幕组），
                                    # 不再花 ~90s 做盲扫 VAD/RMS 原生漏句救援。
                                    gap_rescue=not (o.get("song") or _is_song_like(src)) and not _ref_windows)
        finally:
            try:
                del model
            except Exception:
                pass
            try:
                del proc
            except Exception:
                pass
            M.unload(None)
        if _cohere_backend and _moss_orig is not None:
            M.load, M.transcribe_wav, M.unload = _moss_orig
            _moss_orig = None
        _segs_first = [dict(x) for x in segs]
        _first_degen = False if _cohere_backend else bool(getattr(M, "MAIN_DEGENERATE", False) or getattr(M, "LAST_DEGENERATE", False))
        _dbg_dump("0_first.json", _segs_first)
        # 若主识别检测到 MOSS 尾段循环退化：自动用 BS-Roformer 44.1k 立体声人声轨做第二遍
        # 精确校验（人声活跃区间 + 人声窗口子句切分），纯音频、不依赖任何字幕/歌词。
        _tail_gap = (dur - max([s["end"] for s in segs], default=0.0)) if segs else dur
        # 方案A：质量门 + 局部尾段升级 + 缓存。只在歌曲精修配方（4~10 分钟歌曲）生效；
        # 其余片段维持既有单遍快通道，避免对短对白引入额外 BS/模型切换。
        _fast_gate = os.environ.get("SUBAUTO_MOSS_QUALITY_GATE", "1").strip().lower() not in ("0", "false", "off", "no") and not _ASR_FAST
        _used_fast_gate = False
        _fast_skip_global = _ASR_FAST
        if _fast_gate and _APPLY_FINAL and dur <= 600.0 and not o["vocals"]:
            import asr_quality as _AQ
            _qg = _AQ.analyze(segs, dur, degenerate=_first_degen,
                              retry_from=getattr(M, "MAIN_RETRY_FROM", None),
                              song=True, log=print)
            if _qg["need_tail"] and _qg["retry_from"] is not None:
                _rf = float(_qg["retry_from"])
                print("[2b/5] 质量门命中局部升级：只重识 %.1fs 起的尾段（不重跑整曲第二遍）" % _rf)
                _res, _diag = _local_tail_rescue(voc16, segs, _rf, tmp, log=print)
                if _res is not None:
                    segs = _res
                    _used_fast_gate = True
                    _fast_skip_global = os.environ.get("SUBAUTO_FAST_GATE_GLOBAL", "0").lower() not in ("1", "true", "on")
                    print("[质量门] 局部升级采用：%d 段（BS %.1fs，尾段 %.1fs，%s）" % (
                        len(segs), _diag.get("bs_s", 0.0), _diag.get("rescue_s", 0.0),
                        "缓存" if _diag.get("from_cache") else "新算"))
                else:
                    print("[质量门] 局部升级失败（%s），回退旧 BS 精修流程" % _diag.get("error", "unknown"))
            elif _qg["ok"]:
                _used_fast_gate = True
                _fast_skip_global = os.environ.get("SUBAUTO_FAST_GATE_GLOBAL", "0").lower() not in ("1", "true", "on")
                print("[质量门] 首遍结构/尾段正常：快通道跳过 BS 二遍/Whisper/TW/逐句复听")
        # 精修配方的 BS 人声核验/尾段救援按需触发；快通道接管时不再跑旧 [2b]。
        _need_tail_check = False if (_used_fast_gate or _ASR_FAST) else bool(_first_degen or (_APPLY_FINAL and dur <= 600.0))
        _vref44 = None
        _v16bs = None
        if _need_tail_check and not o["vocals"]:
            if not _first_degen:
                print("[2b/5] 尾段空档 %.1fs → BS-Roformer 人声轨核验" % _tail_gap)
            try:
                import roformer_sep as _RS
                if _RS.available() and os.path.exists(mix441):
                    if _first_degen:
                        print("[2b/5] 检测到尾段循环退化 → BS-Roformer 44.1k 立体声人声轨校验")
                    t_sep = time.time()
                    _cached_ref = os.environ.get("SUBAUTO_BSRO_REF", "")
                    if _cached_ref and os.path.exists(_cached_ref):
                        v44 = _cached_ref
                        print("      复用已分离的 BS-Roformer 人声轨：%s" % v44)
                    else:
                        _v16bs, _, v44 = _RS.separate_vocals_roformer(mix441, os.path.join(tmp, "bsroformer"), log=print)
                    if v44 and os.path.exists(v44):
                        _vref44 = v44
                        os.environ.pop("SUBAUTO_MOSS_DEFER_TAIL", None)
                        try:
                            import gc as _gc2, torch as _t2
                            _gc2.collect()
                            _t2.cuda.empty_cache()
                        except Exception:
                            pass
                        model, proc = M.load()
                        _tail_glossary = glossary
                        if not _tail_glossary:
                            try:
                                import dict_names as _DNt
                                _tk = [k for k in _DNt.TERMS if 1 < len(k) <= 16 and re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", k)]
                                _tail_glossary = "、".join(sorted(set(_tk), key=len, reverse=True)[:70]) or None
                            except Exception:
                                _tail_glossary = None
                        try:
                            segs = M.transcribe_wav(voc16, model, proc, lang=o["lang"],
                                                    target=o["chunk"], maxlen=o["maxlen"],
                                                    glossary=_tail_glossary, vocal_ref=v44,
                                                    gap_rescue=not (o.get("song") or _is_song_like(src)))
                        finally:
                            try:
                                del model
                            except Exception:
                                pass
                            try:
                                del proc
                            except Exception:
                                pass
                            M.unload(None)
                    else:
                        print("      BS-Roformer 无输出，保留第一遍结果")
            except Exception as e:
                print("      BS-Roformer 尾段校验失败（继续）：%s" % e)
        # 整首歌保留首遍无术语提示的稳定结果，只把尾段替换为 BS 第二遍校验结果；
        # 短 PV/台词若首遍没有退化，BS 二遍只作参考，绝不覆盖首遍完整结果。
        try:
            if _vref44 and segs and _segs_first:
                if not _APPLY_FINAL:
                    if not _first_degen:
                        print("      短音频首遍未退化：保留首遍 %d 段（BS 二遍仅校验，不覆盖）" % len(_segs_first))
                        segs = _segs_first
                    else:
                        print("      短音频首遍疑似退化：采用 BS 二遍 %d 段" % len(segs))
                else:
                    _ts = min([float(x["start"]) for x in segs if float(x["start"]) >= 240.0], default=246.0)
                    _keep = [x for x in _segs_first if float(x["end"]) <= _ts + 0.35]
                    _tail = [x for x in segs if float(x["start"]) >= _ts - 0.5]
                    if _tail and len(_tail) < len(segs):
                        segs = _keep + _tail
                        print("      正文沿用首遍结果 %d 段 + 尾段校验 %d 段" % (len(_keep), len(_tail)))
        except Exception as _e:
            print("      正文/尾段合并跳过：%s" % _e)
        _dbg_dump("1_after_tail.json", segs)
        try:
            _dbg = os.environ.get("SUBAUTO_ASR_DEBUG_JSON", "")
            if _dbg:
                json.dump(segs, open(_dbg, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
        # 释放 MOSS 占用的显存缓存，确保独立进程跑 Whisper 导引时能用 CUDA 而不是退回 CPU
        try:
            import gc as _gc, torch as _torch
            _gc.collect()
            _torch.cuda.empty_cache()
        except Exception:
            pass
        # 用 faster-whisper large-v3 的分句边界做「切句导引」，把 MOSS 合并长句切开；
        # 只借时间边界，不采用其识别文本（纯音频、无字幕/歌词依赖）。
        _guide_used = None
        # 短 PV/台词首遍 MOSS 若一句话被合并成长段（如 示例 PV01 11 段），用 Whisper 分句导引切开；
        # 若 MOSS 单遍已经自然分句（如 16bit PV01），番剧 asr_policy.txt 可关掉重切，避免多切。
        _short_pv_reseg = (not _APPLY_FINAL) and dur <= 240.0 and _series_flag(_series_entry, "reseg", True) \
            and not getattr(M, "LAST_SHORT_WINDOW_RESCUE", False) \
            and os.environ.get("SUBAUTO_FW_GUIDE_SHORT_SKIP", "1").lower() not in ("0", "false", "off")
        _guide_on = bool(_FINAL_RECIPE and (_APPLY_FINAL or _short_pv_reseg)) and not (_ASR_FAST and _cohere_backend)
        # 方案A快通道：Whisper 只负责把歌曲合并句切回短句（保住 40 段/时轴），保留运行；
        # 只跳过 TW 共识与逐句复听（耗时大、对 40 段文本非必需）。_guide_src_ok 直接用 voc16。
        _guide_src_ok = (_APPLY_FINAL and os.path.exists(voc16)) or _short_pv_reseg
        if _guide_on and _guide_src_ok:
            try:
                _guide_wav = voc16 if (_APPLY_FINAL or _short_pv_reseg) else _v16bs
                if not (_guide_wav and os.path.exists(_guide_wav)):
                    _cand = os.path.join(os.path.dirname(os.path.dirname(_vref44)), "vocals16.wav")
                    if os.path.exists(_cand):
                        _guide_wav = _cand
                if os.environ.get("SUBAUTO_FW_GUIDE_OFF", "").lower() not in ("1", "true", "on"):
                    _guide = None
                    _gj = o.get("fwguide") or os.environ.get("SUBAUTO_FW_GUIDE_JSON", "")
                    if _gj and os.path.exists(_gj):
                        try:
                            _guide = json.load(open(_gj, encoding="utf-8"))
                            _side = _gj + ".fwtext.json"
                            if not os.path.exists(_side):
                                _side = os.path.splitext(_gj)[0] + ".fwtext.json"
                            if os.path.exists(_side):
                                try:
                                    _GUIDE_TEXT_SEGS = json.load(open(_side, encoding="utf-8"))
                                except Exception:
                                    _GUIDE_TEXT_SEGS = None
                            print("      复用 Whisper 切句导引：%d 段" % len(_guide))
                        except Exception:
                            _guide = None
                    if not _guide:
                        _guide = _whisper_guide_segments(_guide_wav)
                    if _guide:
                        segs = reseg_with_guide(segs, _guide)
                        _guide_used = _guide
                        _dbg_dump("2_after_reseg.json", segs)
                        if _GUIDE_TEXT_SEGS:
                            _dbg_dump("fwtext.json", _GUIDE_TEXT_SEGS)
                        try:
                            _dbg2 = os.environ.get("SUBAUTO_ASR_DEBUG2_JSON", "")
                            if _dbg2:
                                json.dump(segs, open(_dbg2, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                        except Exception:
                            pass
            except Exception as _e:
                print("      切句导引跳过：%s" % _e)
        if _APPLY_FINAL and _guide_used and not _fast_skip_global:
            try:
                import full as _FU
                _t_tw = time.time()
                _tw_segs = _FU.tw_segments(voc16, tmp)
                print("      TW 共识轨耗时 %.1fs（%d 段）" % (time.time() - _t_tw, len(_tw_segs or [])))
                _dbg_dump("tw_segs.json", _tw_segs)
                if _tw_segs:
                    _gtext = _GUIDE_TEXT_SEGS if _GUIDE_TEXT_SEGS else _guide_used
                    # 歌曲尾段（>245s）有 BS 救援/哼唱，保持原来的保护区；普通台词录音放到 270s（导引覆盖上限）
                    _is_song_name = _is_song_like(src)
                    _max_start = 245.0 if _is_song_name else 270.0
                    _ncf = consensus_apply(segs, _tw_segs, _gtext, max_start=_max_start)
                    print("      三模型共识纠错 %d 处（TW+Whisper 文本双轨同时支持才改字）" % _ncf)
                else:
                    print("      TW 共识轨无输出，保留 MOSS 主文")
                _dbg_dump("3_after_consensus.json", segs)
            except Exception as _e:
                print("      三模型共识跳过：%s" % _e)
        # 整首歌：逐句隔离复听，只修正「仅差一个假名」的串耳（不依赖任何歌词/字幕）；
        # 短 PV 单遍 MOSS 已有完整自然分句，逐句复听只会拖慢 20 倍并改坏汉字，跳过。
        if _APPLY_FINAL and not _fast_skip_global:
            try:
                _t_rr = time.time()
                _nrr = moss_reread_kana_fix(segs, voc16, guide_segs=(_GUIDE_TEXT_SEGS or _guide_used))
                print("      逐句隔离复听耗时 %.1fs" % (time.time() - _t_rr))
                if _nrr:
                    print("      逐句隔离复听微调/纠错 %d 处" % _nrr)
                _dbg_dump("3b_after_reread.json", segs)
            except Exception as _e:
                print("      逐句隔离复听跳过：%s" % _e)
        # 术语表里登记的「常见同音误听」+ 当前番剧人名同音异字自动纠正
        try:
            import dict_names as _DN2
            n_fix = 0
            for s in segs:
                before = s["text"]
                s["text"] = _DN2.fix_ja(s["text"])
                if s["text"] != before:
                    n_fix += 1
            if n_fix:
                print("      同音误听/人名纠正 %d 处" % n_fix)
        except Exception:
            pass
        # 番剧 asr_fix.tsv + bad_ja 短语修复 + 非台词/片尾署名幻觉过滤：
        # 当前番剧目录存在 asr_fix.tsv 时默认自动启用（SUBAUTO_MOSS_ASR_FIX=0 可显式关闭）。
        # 旧流程默认关闭会让手工审校过的「水着が行く→水木が行く」等规则在重跑时失效。
        _fix_env = os.environ.get("SUBAUTO_MOSS_ASR_FIX", "").strip().lower()
        _has_series_fix = False
        try:
            if _series_entry:
                _sd_fix = os.path.join(INIT, "vocab", "series")
                for _nm in (str(_series_entry.get("canonical") or ""), str(_series_entry.get("id") or "")):
                    if _nm and os.path.isfile(os.path.join(_sd_fix, _nm, "asr_fix.tsv")):
                        _has_series_fix = True
                        break
        except Exception:
            _has_series_fix = False
        _enable_fix = (_fix_env in ("1", "true", "on", "yes")) or (
            _has_series_fix and _fix_env not in ("0", "false", "off", "no"))
        try:
            if _SM_DOM.active_domain() == "hentai" and _fix_env not in ("0", "false", "off", "no"):
                _enable_fix = True  # 特定分区域始终启用同音误听修复与幻听过滤
        except Exception:
            pass
        if _enable_fix:
            try:
                import asr_postfix as _AP
                _rules = _AP.load_rules(src)
                # 同集近音机构名自动对齐（如 ジューシーギルド→治癒士ギルド），跨番通用防再发
                try:
                    _ep_rules = _AP.derive_episode_rules([s.get("text", "") for s in segs])
                    if _ep_rules:
                        _rules = _ep_rules + [r for r in _rules if r not in _ep_rules]
                        print("      同集机构名对齐 %d 条：%s" % (
                            len(_ep_rules), "；".join(f"{a}→{b}" for a, b in _ep_rules)))
                except Exception:
                    pass
                _new_segs = []
                _n_fix = _n_drop = 0
                segs, _n_merge = _AP.merge_broken_continuations(segs)
                if _n_merge:
                    print("      通读回炉：断句续接合并 %d 处" % _n_merge)
                for s in segs:
                    if _AP.is_non_dialogue(s.get("text", "")):
                        _n_drop += 1
                        continue
                    s["text"], _k = _AP.fix_text(s.get("text", ""), _rules)
                    _n_fix += _k
                    _new_segs.append(s)
                segs = _new_segs
                if _n_fix or _n_drop:
                    print("      番剧校对 %d 处，过滤非台词幻觉 %d 段" % (_n_fix, _n_drop))
                else:
                    print("      番剧校对规则已加载（%d 条，本段命中 0 处）" % len(_rules))
            except Exception as _e:
                print("      番剧校对跳过：%s" % _e)
        _dbg_dump("4_after_postfix.json", segs)
        # 通读回炉（识别后）：断句续接合并 + 同集机构名对齐 + 残片标记
        try:
            import context_review as _CR
            segs, _cr_asr = _CR.review_asr(
                segs, domain=(_SM_DOM.active_domain() or "normal"), outdir=o.get("outdir"))
            if _cr_asr.get("merged_continuations") or _cr_asr.get("aligned_hits"):
                print("      识别通读回炉：合并断句 %d，近音机构名对齐 %d" % (
                    _cr_asr.get("merged_continuations", 0), _cr_asr.get("aligned_hits", 0)))
            if _cr_asr.get("fragment_suspects"):
                print("      识别通读回炉：残片待重识 %d 处 %s" % (
                    len(_cr_asr["fragment_suspects"]), _cr_asr["fragment_suspects"][:5]))
        except Exception as _cr_e:
            print("      识别通读回炉跳过：%s" % _cr_e)
        try:
            segs, _n_ms = _split_multi_sentence_segs(segs)
            if _n_ms:
                print("      多句粘连切分：%d 处（句号/问号/感叹号边界）" % _n_ms)
        except Exception as _ms_e:
            print("      多句切分跳过：%s" % _ms_e)
        ph["asr"] = round(time.time() - t0, 1)

        # ---- 3. 清理与时间轴整理
        t0 = time.time()
        print("[3/5] 后处理：静音假句/噪音/复读过滤")
        # 用 16k 波形能量核对：MOSS 偶尔在长静音/片尾编出「うん」这类短语气词
        try:
            import numpy as _np
            _wav = M.read_wav16(voc16)
        except Exception:
            _wav = None

        def _seg_rms(a, b):
            if _wav is None:
                return 1.0
            i0, i1 = max(0, int(a * 16000)), min(len(_wav), int(b * 16000))
            if i1 <= i0:
                return 0.0
            return float(_np.sqrt((_wav[i0:i1] ** 2).mean()))

        clean = []
        _drop_sil = 0
        for s in segs:
            txt = (s.get("text") or "").strip()
            if not txt:
                continue
            if not re.search(r"[0-9A-Za-z\u3040-\u30ff\u4e00-\u9fff]", txt):
                continue  # 纯标点/省略号
            try:
                import asr_postfix as _APC
                if _APC.is_non_dialogue(txt) or _APC.is_onomatopoeia(txt):
                    continue
            except Exception:
                pass
            if s.get("ref_line"):
                # 已按字幕组主对白窗合并的句子：有参考确认是真实台词，不做“短假名=垃圾/静音”误杀
                clean.append({"start": float(s["start"]), "end": float(s["end"]), "text": txt, "ref_line": True})
                continue
            r = _seg_rms(s["start"], s["end"])
            if S.is_junk(txt):
                # 旧白名单(如 thank you for watching / ご視聴ありがとう)会误杀真实台词：
                # 只有“结构性垃圾/极低能量”才丢；1~3 假名短句已交由 is_junk 按真实词保留。
                _c = re.sub(r"[\s。、，,.!?！？…\-〜～]", "", txt)
                _basic_bad = (len(txt) < 2) or (len(_c) >= 6 and len(set(_c)) <= 2) \
                    or (re.fullmatch(r"[あぁアァうぅウゥんンムフふはハヒひヘヘホホむムえぇエェおぉオォっッー]+", _c)
                        and len(_c) <= 3
                        and _c not in ("うん", "はい", "ええ", "ああ", "いや", "ラララ", "ららら", "ララ", "らら"))
                if _basic_bad or r < 0.0015:
                    continue
            # 轻声正常台词（小声短句 RMS 常在 0.002~0.004）不能按旧 0.004 硬阈值误杀；
            # 只有几乎无能量（<0.0015）才按静音假句丢弃，随后交由域内娇喘过滤处理。
            if r < 0.0015:
                _drop_sil += 1
                continue
            core = re.sub(r"[\s。、，,.!?！？…〜～\-]", "", txt)
            if core in ("うん", "はい", "ええ", "ああ", "いや", "ん", "はっ", "はあ", "ふう") \
                    and (s["end"] - s["start"]) <= 0.8 and r < 0.0015:
                _drop_sil += 1
                continue
            clean.append({"start": float(s["start"]), "end": float(s["end"]), "text": txt})
        if _drop_sil:
            print("      清掉静音假句 %d 段" % _drop_sil)
        # 短 PV/台词：MOSS 尾段救援在片尾音乐上偶尔把短问候连续复读两遍（如 示例 PV01 69-72s 两条おはようございます）。
        # 仅当“最后连续两条以上完全相同、每条<=2s、与上一句隔>=0.8s”的短句整组丢弃；不影响正片复读/歌词。
        if (not _APPLY_FINAL) and len(clean) >= 2:
            try:
                _i = len(clean) - 1
                _t = clean[_i]["text"]
                _j = _i - 1
                while _j >= 0 and clean[_j]["text"] == _t:
                    _j -= 1
                _run = clean[_j + 1:_i + 1]
                _c = re.sub(r"[\s。、，,.!?！？…〜～\-]", "", _t)
                _gap = (clean[_j]["end"] if _j >= 0 else 0.0)
                _gap = _run[0]["start"] - _gap
                if len(_run) >= 2 and 2 <= len(_c) <= 15 and _c not in ("ラララ", "ららら", "ララ", "らら") \
                        and all((x["end"] - x["start"]) <= 2.0 for x in _run) \
                        and (_gap >= 0.8 or _j < 0):
                    clean = clean[:_j + 1]
                    print("      清掉片尾复读问候 %d 段" % len(_run))
            except Exception:
                pass
        # 复读幻觉：同一句连续重复 3 次以上只留第一条
        ded = []
        run_txt, run_n = None, 0
        for s in clean:
            if s["text"] == run_txt and run_txt not in ("ラララ…", "ラララ", "ららら…", "ららら"):
                run_n += 1
                if run_n > 2:
                    continue
            else:
                run_txt, run_n = s["text"], 1
            ded.append(s)
        if len(clean) - len(ded):
            print("      清掉复读 %d 段" % (len(clean) - len(ded)))
        final = ded
        # 句尾跨段粘连：慢速台词常被切成「結構悪くない」+「かも。」（间隔数秒），单看后半只有「吧」。
        # 仅当下段是纯句尾助词/语气片段（2~4 字、<=1.6s）且与上段间隔 <=10s 时并回上句再翻译。
        try:
            _TAIL_FRAG_RX = re.compile(
                r"^(?:かも|かもね|かもよ|かな|かなあ|だよね|だよ|だね|よね|けど|けれど|もん|なの)[。、，,…!?！？]*$")
            _merged_tail = 0
            _out_tail = []
            for _ts in final:
                _tt = re.sub(r"\s+", "", str(_ts.get("text", "") or ""))
                if (_out_tail and _TAIL_FRAG_RX.match(_tt)
                        and (_ts.get("end", 0.0) - _ts.get("start", 0.0)) <= 1.6
                        and (_ts.get("start", 0.0) - _out_tail[-1].get("end", 0.0)) <= 10.0
                        and not re.search(r"[。！？!?]$", str(_out_tail[-1].get("text", "")).strip())
                        and len(_out_tail[-1].get("text", "")) >= 4):
                    _pv = _out_tail[-1]
                    _pv["text"] = str(_pv.get("text", "")) + str(_ts.get("text", ""))
                    _pv["end"] = max(float(_pv.get("end", 0.0)), float(_ts.get("end", 0.0)))
                    _merged_tail += 1
                    continue
                _out_tail.append(_ts)
            if _merged_tail:
                final = _out_tail
                print("      句尾片段并回上句 %d 处（防「还不错 / 吧」断义）" % _merged_tail)
        except Exception as _tme:
            print("      句尾片段合并跳过：%s" % _tme)
        # Cohere token 对齐在句首/ chunk 切换处会晚 0.2~0.7s（实测圣者无双 04:15 行）。
        # 仅在上一句之后有明确停顿、且音频里能找到 60ms 静音→起音边界时，把起点前移到真实起音；
        # 音乐持续不断/找不到静音边界则不动，避免整体提前造成“抢字”。
        if _wav is not None and _ASR_BACKEND == "cohere":
            try:
                _snap_n = 0
                for _si in range(1, len(final)):
                    _s = final[_si]
                    if _s.get("ref_line"):
                        continue
                    _st = float(_s["start"]); _en = float(_s["end"])
                    _prev_end = float(final[_si - 1]["end"])
                    if _st - _prev_end < 0.25 or _en - _st < 0.8:
                        continue
                    _lo = max(_prev_end + 0.08, _st - 0.8)
                    _frames = []
                    _tt = _lo
                    while _tt + 0.02 <= _st + 1e-6:
                        _frames.append((_tt, _seg_rms(_tt, _tt + 0.02)))
                        _tt += 0.02
                    if len(_frames) < 8:
                        continue
                    _ref_r = _seg_rms(_st, min(_en, _st + 0.6))
                    # 阈值取“安静起音”档：太大会被句中重音抬高，漏掉轻起音；太小会把背景音当起音
                    _thr = max(0.010, min(0.022, _ref_r * 0.25))
                    # 从上一句结束后向前扫，找“至少 80ms 静音之后的连续 60ms 起音”。
                    # 旧实现从后往前找最后一个静音，会把句中换气误当起音，且句尾静音时会直接找不到。
                    _cand = None
                    _sil = 0
                    for _j, (_ft, _fr) in enumerate(_frames):
                        if _fr < _thr:
                            _sil += 1
                            continue
                        if (_sil >= 4 and _j + 2 < len(_frames)
                                and _frames[_j + 1][1] >= _thr and _frames[_j + 2][1] >= _thr):
                            _cand = _ft
                            break
                        _sil = 0
                    if _cand is not None and _st - _cand >= 0.12:
                        _s["start"] = round(max(_prev_end + 0.04, _cand - 0.03), 3)
                        _snap_n += 1
                # 句尾同理：Cohere token 末尾常早收 0.2~0.5s，若后面仍是连续人声能量则补到停顿处
                for _si in range(len(final)):
                    _s = final[_si]
                    if _s.get("ref_line"):
                        continue
                    _st = float(_s["start"]); _en = float(_s["end"])
                    _next_st = float(final[_si + 1]["start"]) if _si + 1 < len(final) else (dur if dur else _en + 0.8)
                    _limit = min(_next_st - 0.05, _en + 0.8)
                    if _limit - _en < 0.15:
                        continue
                    _ref_e = _seg_rms(max(_st, _en - 0.6), _en)
                    _thr_e = max(0.008, _ref_e * 0.25)
                    _tt = _en
                    _last_act = _en
                    while _tt + 0.02 <= _limit + 1e-6:
                        if _seg_rms(_tt, _tt + 0.02) >= _thr_e:
                            _last_act = _tt + 0.02
                        elif _tt - _last_act >= 0.16:
                            break
                        _tt += 0.02
                    if _last_act - _en >= 0.15:
                        _s["end"] = round(_last_act + 0.04, 3)
                        _snap_n += 1
                if _snap_n:
                    print("      时间轴能量对齐：%d 处语音边界（起音/尾音）已校正" % _snap_n)
            except Exception as _snap_e:
                print("      时间轴能量对齐跳过：%s" % _snap_e)
        if _is_song_like(src):
            try:
                final, _n_lm = _merge_lyric_orphans(final)
                if _n_lm:
                    print("      歌词短句归并 %d 处（短句接回相邻歌词行）" % _n_lm)
            except Exception as _e:
                print("      歌词短句归并跳过：%s" % _e)
        if o["fix"]:
            try:
                pairs = S.load_fixes({"fix": o["fix"]})
                n = 0
                for s in final:
                    for w, r in pairs.items():
                        if w in s["text"]:
                            s["text"] = s["text"].replace(w, r); n += 1
                if n: print("      术语表纠正 %d 处" % n)
            except Exception as e:
                print("      --fix 解析失败：%s" % e)
        # 时间轴：MOSS 原生句级时间已经贴人声，只做极小前后余量与防重叠（不做整体平移）
        lead = float(os.environ.get("MOSS_LEAD", "0.05"))
        tail = float(os.environ.get("MOSS_TAIL", "0.12"))
        gap = float(os.environ.get("MOSS_GAP", "0.04"))
        for i, s in enumerate(final):
            if s.get("ref_line"):
                # Cohere+参考时轴合并：时间直接采用字幕组精准窗口，不加 lead/tail、不收缩，避免短窗被裁没
                s["start"], s["end"] = round(float(s["start"]), 3), round(float(s["end"]), 3)
                continue
            st = max(0.0, s["start"] - lead)
            en = min(dur if dur else s["end"] + tail, s["end"] + tail)
            if i + 1 < len(final):
                nxt_st = float(final[i + 1].get("start", 0.0))
                en = min(en, max(st + 0.4, nxt_st - lead - gap))
            s["start"], s["end"] = round(st, 3), round(max(en, st + 0.4), 3)
        if not any(s.get("ref_line") for s in final):
            final = S.fix_overlap(final, gap=gap)
        # ---- 3a. 纯拟声/娇喘/语气词过滤（用户规则：单独「啊啊啊」「うんうん」不上字幕；
        # 「あ、原来是你」去句首语气词但保留正文；「イク/ダメ/やめ」等有语义高潮台词不能删）
        if not (o.get("song") or _is_song_like(src)):
            try:
                import filler_filter as _FFFF
                _before_ff = len(final)
                final = _FFFF.clean_segs(final, log=print)
                if len(final) != _before_ff:
                    print("      拟声过滤后保留 %d 段" % len(final))
            except Exception as _ff_e:
                print("      拟声过滤跳过：%s" % _ff_e)
            # 3a1. 长串重复娇喘/拟声压缩（如「あっあっ…」×30）：翻译模型遇到这种串会复读/拖到上限，单批卡 80–90s；
            # 统一压成最多 4 字再翻译（真实台词部分保留；有参考的 ref_line 不动）。
            _n_moan = 0
            for _s in final:
                if _s.get("ref_line"):
                    continue
                _t0 = str(_s.get("text", ""))
                _t1 = re.sub(r"[あぁアァおぉオォうぅウゥえぇエェいぃイィんンっッー〜～]{8,}",
                             lambda m: m.group(0)[:4], _t0)
                if _t1 != _t0:
                    _s["text"] = _t1
                    _n_moan += 1
            if _n_moan:
                print("      长串娇喘/拟声压缩 %d 段（防翻译复读卡顿）" % _n_moan)
        # ---- 3a1b. 盲测密集中文段时间轴重排（放拟声过滤之后：此时才拿到去掉娇喘后的净台词）
        _vad_gap_stats = None
        if (_ASR_BACKEND == "cohere" and not _ref_windows
                and not (o.get("song") or _is_song_like(src)) and _wav is not None):
            try:
                import blind_gap_rescue as _BGR
                _vad_t0 = time.time()
                final, _vad_gap_stats = _BGR.retime_dense_segments(
                    final, _wav, sr=16000, domain=_SM_DOM.active_domain(), log=print)
                if _vad_gap_stats and _vad_gap_stats.get("replaced"):
                    print("      盲测时间轴重排：%d 段 → %d 句（耗时 %.1fs）" % (
                        _vad_gap_stats["replaced"], _vad_gap_stats["added"], time.time() - _vad_t0))
            except Exception as _vge:
                print("      盲测时间轴重排跳过：%s" % _vge)
        # ---- 3a1c. 长空档轻声漏句补漏（仅特定分区盲测；通用 VAD 低阈值窗 + Whisper 小窗复听）
        _gap_res_stats = None
        if (_ASR_BACKEND == "cohere" and not _ref_windows
                and not (o.get("song") or _is_song_like(src)) and _wav is not None
                and _SM_DOM.active_domain() == "hentai" and not _ASR_FAST):
            try:
                import blind_gap_rescue as _BGR2
                _gap_t0 = time.time()
                final, _gap_res_stats = _BGR2.rescue_uncovered_gaps(
                    final, _wav, sr=16000, domain="hentai", log=print)
                if _gap_res_stats and _gap_res_stats.get("added"):
                    final = sorted(final, key=lambda s: (float(s.get("start", 0.0)), float(s.get("end", 0.0))))
                    print("      空档轻声补漏：新增 %d 句（耗时 %.1fs）" % (
                        _gap_res_stats["added"], time.time() - _gap_t0))
                    _dbg_dump("3a1c_after_gap_rescue.json", final)
            except Exception as _gre:
                print("      空档轻声补漏跳过：%s" % _gre)
        # 3a1d. 补漏句绕过前面的番剧校对，这里对新增句补跑 asr_fix，并统一拦掉 Whisper 幻听/拟声词
        try:
            import asr_postfix as _APG
            _g_rules = _APG.load_rules(src)
            _g_fix = 0
            for _gs in final:
                if _gs.get("gap_rescue"):
                    _gt0 = _gs.get("text", "")
                    _gs["text"], _gk = _APG.fix_text(_gt0, _g_rules)
                    _g_fix += _gk
            _b4 = len(final)
            final = [x for x in final if not (_APG.is_non_dialogue(str(x.get("text", "")))
                                              or _APG.is_onomatopoeia(str(x.get("text", ""))))]
            if _g_fix:
                print("      补漏句番剧校对 %d 处" % _g_fix)
            if len(final) != _b4:
                print("      补漏后幻听/拟声过滤 %d 段" % (_b4 - len(final)))
        except Exception as _gfe:
            print("      补漏句清理跳过：%s" % _gfe)
        # 说明：不再使用任何按视频写死的时间轴模板；漏句/循环退化由 moss_asr 的多窗口共识自动修复。
        # ---- 3a2. 参考漏句定向重识（字幕组中文时间窗定位 + MOSS/Whisper 真实音频 ASR）
        _ref_gap_stats = None
        if _ref_windows and not (o.get("song") or _is_song_like(src)):
            try:
                t_rg = time.time()
                import ref_gap_rescue as _RGR
                final, _ref_gap_stats = _RGR.rescue_reference_gaps(
                    voc16, final, _ref_windows, lang=o.get("lang", "ja"), log=print)
                if _ref_gap_stats and _ref_gap_stats.get("rescued"):
                    final = sorted(final, key=lambda s: (float(s.get("start", 0.0)), float(s.get("end", 0.0))))
                ph["refgap"] = round(time.time() - t_rg, 1)
            except Exception as _rge:
                print("[参考漏句] 定向重识跳过：%s" % _rge)
        # ---- 3b. 跨集统一术语 + 同目录双语字幕术语对齐（ASR 后、翻译前）
        _song_like = bool(o.get("song") or _is_song_like(src))
        _gloss_stats = None
        try:
            if os.environ.get("SUBAUTO_SERIES_GLOSSARY", "1").strip().lower() not in ("0", "false", "off", "no"):
                import series_glossary as _SG
                _gloss_stats = _SG.apply(src, _series_entry, final, log=print, song_like=_song_like,
                                         refs=([_ref_chosen] if _ref_chosen else []))
        except Exception as _e:
            print("[术语] 统一术语处理跳过：%s" % _e)
        # ---- 3c. 受限第二意见共识（默认在 full_moss_series 里开启 hw；直接用 full_moss 时由环境变量开启）
        _cons_stats = None
        # 同目录完整双语参考已覆盖 >=80% 段落时，参考近邻对齐已完成校正，跳过第二意见省 40s；
        # 无参考/参考只覆盖片段时仍走 hw 共识。
        _ref_full = bool(_gloss_stats and float(_gloss_stats.get("ref_cover", 0) or 0) >= 0.8)
        _skip_cons = None
        if o.get("fast") or os.environ.get("SUBAUTO_MOSS_FAST", "").strip().lower() in ("1", "true", "on", "yes"):
            _skip_cons = "moss_fast"
            print("[共识] MOSS快速模式：跳过第二意见共识（保留MOSS识别与GalTransl精翻）")
        elif _ref_full:
            _skip_cons = "ref"
            print("[共识] 同目录双语参考覆盖 %.0f%%（>=80%%），跳过第二意见共识" % (
                float(_gloss_stats.get("ref_cover", 0)) * 100))
        elif _ASR_FAST:
            _skip_cons = "fast"
            print("[共识] 极速模式：跳过第二意见共识")
        elif (os.environ.get("SUBAUTO_ASR_BACKEND", "").strip().lower() == "cohere"
              and os.environ.get("SUBAUTO_COHERE_CONSENSUS", "0").strip().lower() not in ("1", "true", "on", "yes")):
            # 实测盲测特定分区 16.2 分钟：Cohere 主识别 195 段，Haas 分歧 107 段但共识改动 0 处，白耗 154s；
            # Cohere 原生短篇 CER/命中率已高于 MOSS，默认跳过硬保速度（需要时设 SUBAUTO_COHERE_CONSENSUS=1 开启）。
            _skip_cons = "cohere"
            print("[共识] Cohere 主识别：跳过第二意见共识（实测 0 改动，默认省时；SUBAUTO_COHERE_CONSENSUS=1 可开启）")
        try:
            import consensus_asr as _CA
            if not _skip_cons:
                _cons_stats = _CA.run_consensus(
                    final, voc16, src, log=print,
                    skip_all=bool(o.get("song") or _is_song_like(src)), total_dur=dur)
        except Exception as _e:
            print("[共识] 跳过：%s" % _e)
        # 共识修正后可能补出新的专名（如 当大→東大）：再扫一遍统一术语表（只增不覆盖人工）
        try:
            if _gloss_stats is not None and os.environ.get("SUBAUTO_SERIES_GLOSSARY", "1").strip().lower() not in ("0", "false", "off", "no"):
                import series_glossary as _SG2
                _SG2.apply(src, _series_entry, final, log=print, update_only=True, song_like=_song_like,
                           refs=([_ref_chosen] if _ref_chosen else []))
        except Exception:
            pass
        # 双语参考辅助：术语/人名替换不得改坏参考日文原文（中文最终仍按参考直用）
        _n_ref_ja_restored = 0
        for _s in final:
            if _s.get("ref_ja_direct") and str(_s.get("ref_ja_text") or "").strip():
                if _s.get("text") != _s.get("ref_ja_text"):
                    _s["text"] = _s["ref_ja_text"]
                    _n_ref_ja_restored += 1
                _s["ref_line"] = True
        if _n_ref_ja_restored:
            print("      [参考辅助/双语] 恢复参考日文原文 %d 句（防术语替换污染）" % _n_ref_ja_restored)
        if not final:
            print("\n  ✗ MOSS 没有识别出可用字幕，已中止"); return 1
        ph["post"] = round(time.time() - t0, 1)

        # ---- 输出路径
        outdir = o["outdir"]
        try:
            from out_ts import file_suffix as _ts_file_suffix
        except Exception:
            def _ts_file_suffix(): return ""
        base = os.path.splitext(src)[0] + _ts_file_suffix()
        if outdir:
            if str(outdir).strip().lower() == "auto":
                outdir = os.path.join(BASE, "字幕输出")
            os.makedirs(outdir, exist_ok=True)
            base = os.path.join(outdir, os.path.splitext(os.path.basename(src))[0] + _ts_file_suffix())
        written = []
        _trace_meta = {
            "source": src,
            "asr_engine": _engine_name,
            "lang": o.get("lang", "ja"),
            "mt": mt_kind,
            "preset": preset,
            "outdir": outdir or "",
        }
        # 完整时间轴 + 识别日文先落盘并打日志（翻译失败也能回看原数据）
        print_trace_block(final, None, "识别时间轴（日文 ASR 最终结果）")
        write_trace_files(base, final, None, dur, _trace_meta)
        lines.append("  时长：%.1fs（%.1f 分钟）" % (dur, dur / 60.0))
        lines.append("  识别引擎：%s" % _engine_name)
        lines.append("  识别结果：%d 段   平均 %.1f 字/段   最长 %d 字" % (
            len(final), sum(len(x["text"]) for x in final) / max(1, len(final)),
            max(len(x["text"]) for x in final)))
        if _gloss_stats:
            lines.append("  统一术语：双语参考 %d 个，新增 %d / 补译 %d 条，参考专名对齐 %d 处%s" % (
                _gloss_stats.get("refs", 0), _gloss_stats.get("added", 0),
                _gloss_stats.get("updated", 0), _gloss_stats.get("aligned", 0),
                ("  文件：" + _gloss_stats.get("path", "")) if _gloss_stats.get("path") else ""))
            if _ref_direct_info.get("ref_ja_lines"):
                lines.append("  参考辅助口径：双语参考日文直用 %d 句（输出 CER=0）；原始 Cohere 识别 vs 参考日文 CER %s%%（%d 字，%d 窗）" % (
                    int(_ref_direct_info.get("ref_ja_lines", 0)),
                    _ref_direct_info.get("raw_cer_pct", "—"),
                    int(_ref_direct_info.get("ref_chars", 0)),
                    int(_ref_direct_info.get("ref_windows_with_ja", 0))))
            if _gloss_stats.get("op_lyrics") or _gloss_stats.get("ed_lyrics") or _gloss_stats.get("retimed") or _gloss_stats.get("ref_zh_segs"):
                lines.append("  参考学习：OP 歌词 %d 句 / ED 歌词 %d 句，时轴校准 %d 段（切开合并段 %d 刀），中文参考挂接 %d 段" % (
                    _gloss_stats.get("op_lyrics", 0), _gloss_stats.get("ed_lyrics", 0),
                    _gloss_stats.get("retimed", 0), _gloss_stats.get("ref_split", 0),
                    _gloss_stats.get("ref_zh_segs", 0)))
        if _ref_gap_stats:
            lines.append("  参考漏句定向重识：首遍漏 %d 句 → 补回 %d 句（双模型一致 %d / Whisper %d / MOSS %d / 未补回 %d），耗时 %.1fs" % (
                _ref_gap_stats.get("missing_before", 0), _ref_gap_stats.get("rescued", 0),
                _ref_gap_stats.get("consensus", 0), _ref_gap_stats.get("whisper_only", 0),
                _ref_gap_stats.get("moss_only", 0), _ref_gap_stats.get("still_missing", 0),
                _ref_gap_stats.get("ms", 0)))
        if _cons_stats and _cons_stats.get("mode"):
            lines.append("  第二意见共识[%s]：检查 %d 段 / Haas 分歧 %d 段 / 改动 %d 处，耗时 %.1fs%s" % (
                _cons_stats.get("mode"), _cons_stats.get("eligible", 0), _cons_stats.get("h_diff", 0),
                len(_cons_stats.get("changes", [])), _cons_stats.get("ms", 0) / 1000.0,
                ("  （" + _cons_stats.get("error") + "）") if _cons_stats.get("error") else ""))
        elif _ref_full:
            lines.append("  第二意见共识：同目录双语参考覆盖 %.0f%%（>=80%%），跳过" % (
                float(_gloss_stats.get("ref_cover", 0)) * 100))
        elif _skip_cons == "cohere":
            lines.append("  第二意见共识：Cohere 主识别跳过（实测 0 改动，默认省时；SUBAUTO_COHERE_CONSENSUS=1 可开启）")
        elif _song_like:
            lines.append("  第二意见共识：歌曲/OPED，跳过")
        lines.append("  识别耗时：%.0fs（抽音轨 %.0fs + ASR %.0fs + 参考漏句 %.0fs + 后处理 %.0fs）" % (
            sum(ph.values()), ph.get("audio", 0), ph.get("asr", 0), ph.get("refgap", 0), ph.get("post", 0)))

        _lyr_force = bool(o.get("song") or _is_song_like(src))
        _lyr_log = [False]

        def _w(kind, path, seg, bi=None):
            if kind == "srt":
                S.write_srt(seg, path, bilingual=bi)
            elif kind == "ass":
                _cnt = S.write_ass(seg, path, bilingual=bi,
                                   force_lyric=_lyr_force, total_dur=dur or None)
                if _cnt and not _lyr_log[0] and any(_cnt.values()):
                    print("     歌词分层：OP/ED %d 段 / BGM %d 段 → 全局样式 Lyric*/BgmLyric*"
                          % (_cnt.get("op", 0) + _cnt.get("ed", 0), _cnt.get("bgm", 0)))
                    _lyr_log[0] = True
            else:
                S.write_lrc(seg, path, bilingual=bi, title=os.path.basename(path))
            written.append(path)

        # 日文重复短语分写（如 いてるいてる→いてる いてる），字幕阅读更自然
        try:
            for _s in final:
                if _s.get("ref_line"):
                    continue
                _t_old = str(_s.get("text", "") or "")
                _t_new = _space_ja_repeats(_t_old)
                if _t_new != _t_old:
                    _s["text"] = _t_new
        except Exception:
            pass
        # 日文原文输出（选了 ja 时才写）
        if "ja" in mos:
            if f_srt: _w("srt", base + ".ja.srt", final)
            if f_ass: _w("ass", base + ".ja.ass", final)
            if f_lrc: _w("lrc", base + ".ja.lrc", final)
            open(base + ".ja.txt", "w", encoding="utf-8").write("\n".join(x["text"] for x in final))
            written.append(base + ".ja.txt")

        # ---- 4. 翻译
        zh = None
        _name_pre_stats = None
        _name_post_stats = None
        if do_tr:
            print("[4/5] 翻译（%s / 预设 %s / 批量 %d）" % (mt_kind, preset, o["batch"]))
            t0 = time.time()
            try:
                en_tr = None
                _pend_en = [x for x in final
                            if not str(x.get("ref_zh") or "").strip() and not x.get("tm")]
                _pending_model = [x for x in final
                                  if not S._is_noise(x.get("text", ""))
                                  and not str(x.get("ref_zh") or "").strip() and not x.get("tm")]
                has_en = any(getattr(S, "_is_english_text", lambda s: False)(x.get("text", "")) for x in _pend_en)
                _en_pre = 0
                if has_en and mt_kind not in ("hymt", "hymt7"):
                    # 顺序处理：先用 Hy-MT3 翻完英文句并释放，再加载主翻译模型；
                    # 不再让两个 llama-server 同时常驻（8G 卡/16G 内存下会互相抢内存显存，整体慢 2~3 倍）。
                    try:
                        _en_kind = os.environ.get("SUBAUTO_EN_MT", "hymt7")
                        print("[*] 检测到英文句，先用 %s 顺序翻译英文句（完成即释放，再加载主翻译模型）…" % _en_kind)
                        for _ek in [_en_kind] + ([] if _en_kind == "hymt7" else ["hymt7"]):
                            try:
                                en_tr = S.Translator(_ek, preset=preset)
                                break
                            except Exception as _ee:
                                print("    %s 加载失败：%s" % (_ek, _ee))
                                en_tr = None
                    except Exception as ee:
                        print("    英文专用翻译器加载失败，稍后由主引擎兜底：%s" % ee)
                        en_tr = None
                    if en_tr is not None:
                        _en_cache = {}
                        try:
                            for _i, _x in enumerate(final):
                                if str(_x.get("ref_zh") or "").strip() or _x.get("tm"):
                                    continue
                                _st = _x.get("text", "") or ""
                                if not getattr(S, "_is_english_text", lambda s: False)(_st):
                                    continue
                                if _st in _en_cache:
                                    _z = _en_cache[_st]
                                else:
                                    try:
                                        _z = en_tr.en(_st)
                                    except Exception:
                                        _z = ""
                                    _en_cache[_st] = _z
                                if _z and re.search(r"[\u4e00-\u9fff]", _z) and not re.search(r"(?:[A-Za-z]{2,}|[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]{2,})", _z):
                                    _x["tm"] = _z
                                    _en_pre += 1
                        finally:
                            try:
                                en_tr.close()
                            except Exception:
                                pass
                            en_tr = None
                        print("    英文专用翻译完成：%d 句（已释放）" % _en_pre)
                if not _pending_model:
                    # 全部句子已有字幕组参考译文/整句记忆：不加载 Sakura（省 40s+ 模型加载），直接按参考译文落盘
                    print("     全部句子已有字幕组参考译文/记忆，跳过翻译模型加载（省时）", flush=True)
                    tr = None
                    zh = []
                    for _s in final:
                        _x = dict(_s)
                        _x.setdefault("src", _s.get("text", ""))
                        _tx = str(_s.get("ref_zh") or _s.get("tm") or _s.get("text", "") or "")
                        _x["text"] = S.respace_zh(_tx) if hasattr(S, "respace_zh") else _tx
                        zh.append(_x)
                else:
                    tr = S.Translator(mt_kind, preset=preset)
                    # OP/ED/歌曲整片：强制使用歌词专用译法（正片则由 batch() 自动识别歌词批次）
                    if o.get("song") or _is_song_like(src):
                        tr.lyric_mode = True
                    else:
                        # 翻译前目录级人名统一：同目录跨集共享词库；新名字用翻译模型一次定名并持久化
                        try:
                            import series_glossary as _SGN
                            _name_pre_stats = _SGN.resolve_names_before_translation(
                                src, _series_entry, final, tr, log=print)
                        except Exception as _ne:
                            print("      [人名] 译前统一跳过：%s" % _ne)
                        try:
                            import series_glossary as _SGN3
                            _SGN3.apply_translation_premise(tr, log=print)
                        except Exception as _pe:
                            print("      [人名] 前提提示词注入跳过：%s" % _pe)
                    zh = S.translate_segs(final, tr, batch=(min(4, o["batch"]) if o["song"] else o["batch"]), en_tr=en_tr)
                # 参考字幕已按时间对齐到本段：优先采用高质量字幕组译文（整句记忆），
                # 后面仍会走 enforce_names 把异体名改回 Bangumi 标准名。
                _n_ref_zh = 0
                for _i, _x in enumerate(zh):
                    if _i >= len(final):
                        break
                    _rz = str(final[_i].get("ref_zh", "") or "").strip()
                    if _rz:
                        _z0 = str(_x.get("text", "") or "")
                        if _z0.strip() != _rz:
                            _x["text"] = S.respace_zh(_rz) if hasattr(S, "respace_zh") else _rz
                            _n_ref_zh += 1
                    # 把参考确认标记同步给写字幕用的 zh 列表：歌词分层据此避免把参考确认的对白误判成 BGM 歌词
                    for _fk in ("ref_zh", "_ref_lyric", "_ref_split", "_ref_src"):
                        if final[_i].get(_fk):
                            _x[_fk] = final[_i].get(_fk)
                if _n_ref_zh:
                    print("     [参考] 采用字幕组译文（按时间对齐，译后仍按 Bangumi 人名校正） %d 句" % _n_ref_zh)
                # 中文输出不得残留英文歌词/短语：如“Party time!”→“派对时间!”；日文保留英文无妨
                _en_fn = getattr(tr, "en", None) if tr is not None else None
                if _en_fn is None and en_tr is not None:
                    _en_fn = getattr(en_tr, "en", None)
                _n_zh_en = 0
                if hasattr(S, "localize_zh_english"):
                    for _x in zh:
                        _z0 = str(_x.get("text") or "")
                        _z1 = S.localize_zh_english(_z0, en=_en_fn)
                        if _z1 != _z0:
                            _x["text"] = _z1
                            _n_zh_en += 1
                if _n_zh_en:
                    print("     中文译文残留英文全译修正：%d 句" % _n_zh_en)
                # 系列/域级中文定译覆写（人工验收锁定的句子：模型意译跑偏时兜底；匹配日文时忽略标点/空格）
                try:
                    _zov_map = {}
                    _zov_paths = []
                    if _SM_DOM.active_domain() == "hentai":
                        _zov_paths.append(os.path.join(INIT, "vocab", "style", "hentai_zh_fix.tsv"))
                    if _series_entry:
                        for _nm in (str(_series_entry.get("canonical") or ""), str(_series_entry.get("id") or "")):
                            if _nm:
                                _zov_paths.append(os.path.join(INIT, "vocab", "series", _nm, "zh_fix.tsv"))
                    def _zov_norm(_t):
                        return re.sub(r"[\s。、，,.!?！？…「」『』（）()・\-—~〜♪♫]", "", str(_t or "")).lower()
                    for _zp in _zov_paths:
                        if not os.path.isfile(_zp):
                            continue
                        with open(_zp, encoding="utf-8-sig") as _zf:
                            for _zl in _zf:
                                _zl = _zl.rstrip("\r\n")
                                if not _zl.strip() or _zl.lstrip().startswith(("#", "@@@")):
                                    continue
                                _zc = _zl.split("\t")
                                if len(_zc) >= 2 and _zc[0].strip() and _zc[1].strip():
                                    _zov_map[_zov_norm(_zc[0])] = _zc[1].strip()
                    if _zov_map:
                        _n_zov = 0
                        for _zi in range(min(len(final), len(zh))):
                            _zk = _zov_norm(final[_zi].get("text", ""))
                            _zv = _zov_map.get(_zk)
                            if _zv and str(zh[_zi].get("text") or "").strip() != _zv:
                                zh[_zi]["text"] = _zv
                                _n_zov += 1
                        if _n_zov:
                            print("     中文定译覆写：%d 句（人工验收锁定译法）" % _n_zov)
                except Exception as _zove:
                    print("     中文定译覆写跳过：%s" % _zove)
                # 译后人名统一：本集新出现的异体写法改回标准名并写入目录词库
                if not (o.get("song") or _is_song_like(src)):
                    try:
                        import series_glossary as _SGN2
                        _name_post_stats = _SGN2.enforce_names_in_translation(
                            final, zh, _series_entry, src, log=print)
                    except Exception as _ne2:
                        print("      [人名] 译后统一跳过：%s" % _ne2)
                # 英文句兜底：不能留英文/占位
                n_en = 0
                for i, x in enumerate(zh):
                    src_t = (final[i].get("text") if i < len(final) else "") or ""
                    z = x.get("text") or ""
                    # 只用当前译文判定兜底，不因源句是英文就重翻——否则会覆盖 Hy-MT3 已翻好的中文，造成同句不同译
                    need = ((not z.strip())
                            or (not re.search(r"[\u4e00-\u9fff]", z) and re.search(r"[A-Za-z\uac00-\ud7af\u1100-\u11ff]", z))
                            or z.strip() in ("（英文歌词）", "(英文歌词)"))
                    if not need or not src_t:
                        continue
                    try:
                        if en_tr is not None:
                            z2 = en_tr.en(src_t)
                        elif getattr(tr, "en", None):
                            z2 = tr.en(src_t)
                        else:
                            z2 = ""
                    except Exception:
                        z2 = ""
                    if re.search(r"[\u4e00-\u9fff]", z2 or "") and re.search(r"(?:[A-Za-z]{2,}|[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]{2,})", z2 or ""):
                        # 译文残留英文/韩文专名或原文词时去掉，只保留中文
                        z2 = re.sub(r"(?:[A-Za-z][A-Za-z0-9'’\-]*|[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]+)", "", z2 or "")
                        z2 = re.sub(r"\s{2,}", " ", z2).strip(" ，,、;；")
                    if re.search(r"[\u4e00-\u9fff]", z2 or "") and not re.search(r"(?:[A-Za-z]{2,}|[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]{2,})", z2 or ""):
                        x["text"] = z2; n_en += 1
                if n_en:
                    print("     英文句强制中文化：%d 处" % n_en)
                for x in zh:
                    x["text"] = S.respace_zh(x.get("text") or "")
                # 通读回炉（翻译后）：空译/假名残留/表番污染/多句挤一行，数据落盘
                try:
                    import context_review as _CR2
                    _cr_zh = _CR2.review_translation(
                        final, zh, domain=(_SM_DOM.active_domain() or "normal"), outdir=o.get("outdir"))
                    print("      译文通读回炉：检查 %d 句，问题 %d 句，通过=%s" % (
                        _cr_zh["checked"], _cr_zh["issues"], _cr_zh["pass"]))
                    if _cr_zh["samples"]:
                        for _it in _cr_zh["samples"][:3]:
                            print("        [回炉候选] #%d %s | %s → %s" % (
                                _it["i"], _it["kind"], _it["ja"][:20], _it["zh"][:20]))
                except Exception as _cr2_e:
                    print("      译文通读回炉跳过：%s" % _cr2_e)
                # 输出前强制统一中文字形：简中统一 t2s；繁中统一先 t2s 再 s2tw（台湾正体，修正 着/爲/裏 混用）
                try:
                    import opencc as _occ
                    _cc_t2s = _occ.OpenCC("t2s")
                    try:
                        _cc_s2tw = _occ.OpenCC("s2tw")
                    except Exception:
                        _cc_s2tw = _occ.OpenCC("s2t")
                    for _x in zh:
                        _x["text"] = _cc_t2s.convert(_x.get("text") or "")
                except Exception:
                    _cc_s2tw = None
                if "s" in mos:
                    if f_srt: _w("srt", base + ".zh.srt", zh)
                    if f_ass: _w("ass", base + ".zh.ass", zh)
                    if f_lrc: _w("lrc", base + ".zh.lrc", zh)
                if "bi" in mos:
                    if f_srt: _w("srt", base + ".bilingual.srt", zh, final)
                    if f_ass: _w("ass", base + ".bilingual.ass", zh, final)
                    if f_lrc: _w("lrc", base + ".bilingual.lrc", zh, final)
                # 有字幕组参考就自动做逐句数据评分（CER/覆盖率/译文相似度/低分原因）
                _eval_summary = None
                if f_ass and _gloss_stats and _gloss_stats.get("ref_path"):
                    try:
                        import quality_report as _QR
                        _zh_ref_direct = sum(1 for x in (zh or []) if str(x.get("ref_zh") or "").strip())
                        _diag = {
                            "ref_zh_direct_lines": _zh_ref_direct,
                            "model_translated_lines": max(0, len(zh or []) - _zh_ref_direct),
                            "ref_missing_before_rescue": (_ref_gap_stats or {}).get("missing_before", 0),
                            "ref_gap_rescued": (_ref_gap_stats or {}).get("rescued", 0),
                            "ref_gap_consensus": (_ref_gap_stats or {}).get("consensus", 0),
                            "ref_gap_whisper": (_ref_gap_stats or {}).get("whisper_only", 0),
                            "ref_gap_moss": (_ref_gap_stats or {}).get("moss_only", 0),
                            "ref_gap_still_missing": (_ref_gap_stats or {}).get("still_missing", 0),
                        }
                        _eval_summary = _QR.build_report(
                            Path(base + ".bilingual.ass"),
                            Path(str(_gloss_stats.get("ref_path"))),
                            label=os.path.basename(base),
                            diagnostics=_diag)
                        print("     [评分] 口径：%s" % (_eval_summary.get("score_label") or ""))
                        if _eval_summary.get("score_caveat"):
                            print("     [评分] 提醒：%s" % _eval_summary.get("score_caveat"))
                        print("     [评分] 综合 %.2f | 参考行覆盖 %.1f%%（漏 %d 句） | 译文相似度 %.1f（低分 %d 句） | OP CER %s / ED-BGM CER %s | 主对白CER %s" % (
                            float(_eval_summary.get("composite_score") or 0),
                            float(_eval_summary.get("line_coverage_pct") or 0),
                            int(_eval_summary.get("miss_ref_lines") or 0),
                            float(_eval_summary.get("translation_similarity_avg") or 0),
                            int(_eval_summary.get("low_score_lines_lt60") or 0),
                            _eval_summary.get("op_ja_cer_pct"),
                            _eval_summary.get("ed_bgm_ja_cer_pct"),
                            _eval_summary.get("ja_cer_main_pct")))
                        print("     [评分] 数据文件：%s.bilingual.eval.tsv / .eval.json / .eval.txt" % base)
                    except Exception as _qre:
                        print("     [评分] 质量评估跳过：%s" % _qre)
                if "t" in mos:
                    # 繁化：简中已统一，再用 s2tw 转台湾正体；没有 opencc 就保留简体（不报错）
                    zht = [dict(x) for x in zh]
                    if _cc_s2tw is not None:
                        for x in zht: x["text"] = _cc_s2tw.convert(x["text"])
                    if f_srt: _w("srt", base + ".zh.繁.srt", zht)
                    if f_ass: _w("ass", base + ".zh.繁.ass", zht)
                    if f_lrc: _w("lrc", base + ".zh.繁.lrc", zht)
                if "bit" in mos:
                    bith = [dict(x) for x in zh]
                    if _cc_s2tw is not None:
                        for x in bith: x["text"] = _cc_s2tw.convert(x["text"])
                    if f_srt: _w("srt", base + ".bilingual.繁.srt", bith, final)
                    if f_ass: _w("ass", base + ".bilingual.繁.ass", bith, final)
                    if f_lrc: _w("lrc", base + ".bilingual.繁.lrc", bith, final)
                # 即使选了 ja 也落一份中文流水线自检
                bad = sum(1 for x in zh if x.get("bad"))
                lines.append("  翻译：%d 句完成（%s / 预设 %s / 失败保留原文 %d 句）" % (
                    len(zh), S.MT_MODELS.get(mt_kind, ("?",))[0], preset, bad))
                if _name_pre_stats and (_name_pre_stats.get("new") or _name_pre_stats.get("asr_fixed") or _name_pre_stats.get("aliases")):
                    lines.append("  人名统一（译前）：候选 %d / 新增 %d / 别名 %d / ASR异体归一 %d 句" % (
                        _name_pre_stats.get("candidates", 0), _name_pre_stats.get("new", 0),
                        _name_pre_stats.get("aliases", 0), _name_pre_stats.get("asr_fixed", 0)))
                if _name_post_stats and (_name_post_stats.get("replaced") or _name_post_stats.get("new_terms") or _name_post_stats.get("added_bad")):
                    lines.append("  人名统一（译后）：改写 %d 处 / 补异体写法 %d 个 / 新人名 %d 个" % (
                        _name_post_stats.get("replaced", 0), _name_post_stats.get("added_bad", 0),
                        _name_post_stats.get("new_terms", 0)))
                ph["mt"] = round(time.time() - t0, 1)
                print("      翻译完成 %d 句，耗时 %.0fs" % (len(zh), ph["mt"]))
            except Exception as e:
                print("      翻译失败：%s" % e)
                lines.append("  翻译失败：%s" % e)
                traceback.print_exc()

        # 成片时间轴（含中文译文；翻译失败也保留日文）完整打印到 CMD/日志，并刷新轨迹文件
        _t_title = "成片时间轴（日文识别 + 中文译文）" if zh is not None else "成片时间轴（仅日文；未翻译或翻译失败）"
        print_trace_block(final, zh, _t_title)
        for _tp in write_trace_files(base, final, zh, dur, _trace_meta):
            if _tp not in written:
                written.append(_tp)
        lines.append("  轨迹数据：%s.trace.tsv / .trace.json（含每句起止时间、日文识别、中文译文）" % os.path.basename(base))

        try:
            S.print_preview(final, zh)
        except Exception as _e:
            print("      预览打印跳过：%s" % _e)

        # ---- 5. 收尾：旧字幕清理 + flat 改名 + report
        print("[5/5] 写文件")
        all_suf = (".ja.srt", ".ja.ass", ".ja.lrc", ".ja.txt", ".zh.srt", ".zh.ass", ".zh.lrc",
                   ".zh.繁.srt", ".zh.繁.ass", ".zh.繁.lrc", ".bilingual.srt", ".bilingual.ass",
                   ".bilingual.lrc", ".bilingual.繁.srt", ".bilingual.繁.ass", ".bilingual.繁.lrc")
        if o["flat"]:
            flat_map = {
                "bi": [(".bilingual.srt", ".srt"), (".bilingual.ass", ".ass"), (".bilingual.lrc", ".lrc")],
                "bit": [(".bilingual.繁.srt", ".srt"), (".bilingual.繁.ass", ".ass"), (".bilingual.繁.lrc", ".lrc")],
                "s": [(".zh.srt", ".srt"), (".zh.ass", ".ass"), (".zh.lrc", ".lrc")],
                "t": [(".zh.繁.srt", ".srt"), (".zh.繁.ass", ".ass"), (".zh.繁.lrc", ".lrc")],
                "ja": [(".ja.srt", ".srt"), (".ja.ass", ".ass"), (".ja.lrc", ".lrc"), (".ja.txt", ".txt")],
            }
            rename_modes = [next(iter(mos))] if len(mos) == 1 else (["s"] if "s" in mos else [])
            for mode in rename_modes:
                for old_suf, new_suf in flat_map.get(mode, []):
                    old = base + old_suf
                    if os.path.exists(old):
                        try:
                            os.replace(old, base + new_suf)
                            if old in written:
                                written.remove(old); written.append(base + new_suf)
                        except OSError as e:
                            print("   同名输出改名失败：%s（%s）" % (old, e))
        for suf in all_suf:
            p = base + suf
            if p not in written and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

        ph["total"] = round(time.time() - t_all, 1)
        lines.append("  耗时：抽音轨 %.0fs / %s %.0fs / 参考漏句 %.0fs / 翻译 %.0fs / 总计 %.0fs" % (
            ph.get("audio", 0), _hdr_engine, ph.get("asr", 0), ph.get("refgap", 0), ph.get("mt", 0), ph["total"]))
        rep = base + ".report.txt"
        open(rep, "w", encoding="utf-8").write("\n".join(lines))
        # 成片自动 QA：数据证据随每次运行落盘（空译/假名残留/超长/重叠/表番成人词污染/BGM误判）
        try:
            import subtitle_qa as _QA
            _qdom = "normal"
            try:
                _qdom = _SM_DOM.active_domain() or "normal"
            except Exception:
                pass
            _qrep = _QA.evaluate(os.path.dirname(rep), domain=_qdom)
            print("[QA] 段数=%d 空译=%d 假名残留=%d 同文=%d 超长/慢=%d 重叠=%d 表番污染=%d BGM=%s 通过=%s" % (
                _qrep["segments"], _qrep["empty_zh"], _qrep["kana_in_zh"], _qrep["untranslated_same"],
                _qrep["long_or_slow"], _qrep["overlap"], _qrep["normal_domain_adult_or_juicy_leak"],
                _qrep["ass"].get("has_bgm_style"), _qrep["pass"]))
        except Exception as _qe:
            print("[QA] 跳过：%s" % _qe)
        print("\n===== 完成 %.0fs =====" % ph["total"])
        for p in written:
            print("  " + p)
        print("  " + rep)
        print("  识别文本： %d 段 / %.1f 分钟" % (len(final), dur / 60.0))
        P.log_run_to_changes(src, dur, len(final), ph["total"], engine="MOSS")
        return 0
    finally:
        # 临时抽出的音频/分离人声用完即删
        if os.environ.get("SUB_KEEP_TMP") != "1":
            shutil.rmtree(tmp, ignore_errors=True)
        # 统一收尾：停掉本进程启动/接管的翻译服务；非 KEEP 模式再清一次残留（Job Object 双保险）
        try:
            if LS is not None:
                LS.shutdown_all(log=print)
            elif os.environ.get("SUB_KEEP_LLAMA") != "1":
                import subprocess
                subprocess.run([_taskkill_exe(), "/F", "/T", "/IM", "llama-server.exe"],
                               capture_output=True, timeout=15)
        except Exception:
            pass


if __name__ == "__main__":
    from paths import run_cli
    sys.exit(run_cli("正片MOSS", sys.argv, main))
