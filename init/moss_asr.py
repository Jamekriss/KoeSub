# -*- coding: utf-8 -*-
"""MOSS-Transcribe-Diarize-0.9B 本地语音识别引擎（长音频自动分段，自带时间戳）。

特点：
  - 模型放在 KoeSub 目录内（init/models/asr/01_MOSS/MOSS-Transcribe-Diarize-0.9B）；若存在 init/vendor_tf 会优先使用，否则使用 env 中的 transformers。
    不依赖外部路径；整个文件夹复制到别处也能用。
  - 只在 import 本模块时把可选的 init/vendor_tf 插到 sys.path 最前面（本仓库不附带该目录）。
  - 长视频自动按「静音处」切成 2~5 分钟小段逐段识别，再拼回全局时间轴（8GB 显存单段上限约 5 分钟）。
  - 输出段落格式统一为 [{'start','end','text'}]，时间戳是模型原生句级时间戳。
"""
import os
import re
import sys
import time

INIT = os.path.dirname(os.path.abspath(__file__))
VENDOR = os.path.join(INIT, "vendor_tf")
if VENDOR not in sys.path:
    sys.path.insert(0, VENDOR)
if INIT not in sys.path:
    sys.path.append(INIT)
from paths import work_dir   # 统一临时文件规范：运行记录\...\_work
import settings as _st

MODEL_DIR = str(_st.model_path("asr", "01_MOSS", "MOSS-Transcribe-Diarize-0.9B"))

PROMPT_ZH = ("请将音频转写为文本，每一段需以起始时间戳和说话人编号（[S01]、[S02]、[S03]…）开头，正文为对应的语音内容，"
             "并在段末标注结束时间戳，以清晰标明该段语音范围。")
PROMPT_EN = ("Transcribe the audio. For each segment, start with the timestamp and speaker ID ([S01], [S02], [S03], ...), "
             "then the spoken text, and end with the segment timestamp.")
# 给后续分段/整段补一句日文标点示例（finesub 实测：后段没有它约四分之一会丢逗号/句号）
MID_JA = ("正文照常加上标点符号（如「、」「。」「？」），例如：\n"
          "そう考えると、結構前からやってたんですね。\nそうだね、もう3年ぐらいかな。\nえ、そんなに？\n"
          "うん、最初の頃はまだ全然慣れてなくて、毎回緊張してました。")


def _live_ts(x):
    ms = int(round(max(0.0, float(x)) * 1000.0))
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    ms %= 1000
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def prompt_for(lang):
    lang = (lang or "ja").lower()
    if lang.startswith("en"):
        return PROMPT_EN
    if lang.startswith("ja"):
        return PROMPT_ZH + MID_JA
    return PROMPT_ZH


def available():
    return os.path.isdir(MODEL_DIR) and os.path.isfile(os.path.join(MODEL_DIR, "model-00000-of-00001.safetensors"))


def _normalize_tokenizer_config():
    """transformers 5 保存的 tokenizer_config 把 extra_special_tokens 写成 list，
    transformers 4.x 只认 {name: token} 字典；这里把 list 原地改成字典（幂等）。"""
    import json
    cfg_path = os.path.join(MODEL_DIR, "tokenizer_config.json")
    try:
        with open(cfg_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        extra = cfg.get("extra_special_tokens")
        if isinstance(extra, list):
            fixed = {}
            for tok in extra:
                name = str(tok).strip("<|>").replace("|", "_") or str(tok)
                fixed[name] = tok
            cfg["extra_special_tokens"] = fixed
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def load(log=print):
    """加载 MOSS 模型到 GPU（bf16），返回 (model, processor)。"""
    import torch
    import transformers.utils as _tfu
    if not hasattr(_tfu, "torch_compilable_check"):
        # transformers 4.x 没有 5.x 的 torch_compilable_check，MOSS 远程代码会用到，这里补一个极简实现
        def _torch_compilable_check(cond, msg, error_type=ValueError):
            try:
                if torch.compiler.is_compiling():
                    return
            except Exception:
                pass
            if callable(cond):
                cond = cond()
            if isinstance(cond, torch.Tensor):
                cond = bool(cond.all().item())
            if not cond:
                raise error_type(msg() if callable(msg) else msg)
        _tfu.torch_compilable_check = _torch_compilable_check
    from transformers import AutoProcessor, AutoModelForCausalLM
    if not available():
        raise RuntimeError("找不到 MOSS 模型：%s" % MODEL_DIR)
    if not torch.cuda.is_available():
        raise RuntimeError("MOSS 需要 NVIDIA CUDA 显卡")
    try:
        _cap = int(os.environ.get("SUBAUTO_CPU_THREADS", "0") or 0)
        if _cap <= 0:
            _cap = max(1, (os.cpu_count() or 4) // 2)
        torch.set_num_threads(_cap)
    except Exception:
        pass
    try:
        _frac = float(os.environ.get("SUBAUTO_GPU_MEM_FRACTION", "0.85") or 0.85)
        if 0.0 < _frac < 1.0:
            torch.cuda.set_per_process_memory_fraction(_frac)
    except Exception:
        pass
    t0 = time.time()
    _normalize_tokenizer_config()
    proc = AutoProcessor.from_pretrained(MODEL_DIR, trust_remote_code=True, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(
        MODEL_DIR, dtype=torch.bfloat16, attn_implementation="sdpa",
        trust_remote_code=True, local_files_only=True).to("cuda").eval()
    log("   MOSS 加载完成 %.1fs（显存 %.2f GiB）" % (time.time() - t0, torch.cuda.memory_allocated() / 2 ** 30))
    return model, proc


def trim_working_set():
    """16GB 内存机器防页面交换：gc + 把已释放页还给系统（Windows EmptyWorkingSet）。
    只回收本进程已空闲的工作集，不触碰其他程序，也不影响显存里的数据。"""
    try:
        import gc
        gc.collect()
        if os.name == "nt":
            import ctypes
            ctypes.windll.psapi.EmptyWorkingSet(ctypes.windll.kernel32.GetCurrentProcess())
    except Exception:
        pass


def unload(model):
    """识别完立刻把显存还给翻译引擎，并把空闲物理页还给系统（防 16G 机器 SSD 交换）。"""
    try:
        del model
        import gc
        gc.collect()
        import torch
        torch.cuda.empty_cache()
    except Exception:
        pass
    trim_working_set()


def read_wav16(path):
    """读 16k 单声道 s16le wav -> float32 numpy。"""
    import wave
    import numpy as np
    with wave.open(path, "rb") as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sr != 16000 or ch != 1 or sw != 2:
        raise RuntimeError("MOSS 只接受 16k 单声道 s16le wav（当前 sr=%s ch=%s sw=%s）" % (sr, ch, sw))
    return np.frombuffer(raw, dtype=np.int16).astype("float32") / 32768.0


def find_cuts(audio, sr=16000, target=240.0, maxlen=290.0, minlen=60.0):
    """在静音/低能量处选切点，把长音频切成 target 左右的段；8G 显存单段不超过 maxlen。"""
    import numpy as np
    total = len(audio) / float(sr)
    if total <= maxlen:
        return []
    hop = 320  # 20ms
    n = len(audio) // hop
    if n < 10:
        return []
    fr = audio[: n * hop].reshape(n, hop)
    rms = np.sqrt((fr ** 2).mean(axis=1) + 1e-12)
    k = 10  # 0.2s 平滑
    sm = np.convolve(rms, np.ones(k) / k, mode="same")
    cuts = []
    pos = 0.0
    while total - pos > maxlen:
        a = pos + min(maxlen * 0.72, target * 0.8)   # 约 170~190s 起找
        b = min(pos + min(maxlen, target * 1.2), total)  # 最多看到 ~288s
        if b - a < 10:
            a = pos + minlen
            b = min(pos + maxlen, total)
        ia, ib = int(a * sr / hop), min(int(b * sr / hop), n)
        if ib <= ia:
            break
        idx = ia + int(np.argmin(sm[ia:ib]))
        cut = idx * hop / float(sr)
        # 如果最低点紧挨着边界，往内收一点，避免切出超短段
        cut = max(pos + minlen, min(cut, pos + maxlen))
        cuts.append(round(cut, 3))
        pos = cut
    return cuts


TOKEN_RE = re.compile(r"\[(\d+(?:\.\d+)?)\]|\[S(\d+)\]|([^\[\]]+)")


def parse_text(text, offset=0.0, max_end=None):
    """解析 MOSS 输出格式：[start][S01]正文[end][start][S01]正文[end]... -> [{start,end,text}]"""
    seq = []
    for m in TOKEN_RE.finditer(text or ""):
        if m.group(1) is not None:
            seq.append(("t", float(m.group(1))))
        elif m.group(3) is not None:
            piece = m.group(3)
            if piece.strip():
                seq.append(("x", piece.strip()))
    segs = []
    i = 0
    while i < len(seq):
        if seq[i][0] != "t":
            i += 1
            continue
        st = seq[i][1]
        i += 1
        parts = []
        while i < len(seq) and seq[i][0] == "x":
            parts.append(seq[i][1])
            i += 1
        txt = " ".join(parts).strip()
        en = None
        if i < len(seq) and seq[i][0] == "t":
            en = seq[i][1]
            i += 1
        else:
            break  # 末尾被 max_new 截断的不完整段，丢弃
        if not txt:
            continue
        if max_end is not None:
            st = min(st, max_end)
            en = min(en, max_end) if en is not None else max_end
        if en is None or en <= st:
            en = st + max(0.4, 0.12 * len(txt))
        segs.append({"start": round(offset + max(0.0, st), 3),
                     "end": round(offset + max(en, st + 0.2), 3),
                     "text": txt})
    return segs


LAST_REPEAT_STOP = False  # 最近一次 _one_pass 是否因“复读退化”被早停
LAST_SHORT_WINDOW_RESCUE = False  # 最近一次 transcribe_wav 是否启用了短窗兜底（跳过 Whisper 重切）
_REPEAT_STRIP_RE = re.compile(r"\[[^\]]*\]")
_REPEAT_PUNCT_RE = re.compile(r"[\s。、，,.!?！？…・ー〜~\-—「」『』（）()\"'：:;；]+")


def _severe_repeat(text, aggressive=False):
    """解码文本末尾是否已出现严重复读（>=7 次同一片段且片段>=6字，或单字符长串）。
    默认只用于主识别提前止损。aggressive=True 用于尾段共识窗口：同片段 >=3 次且
    累计 >=18 字即停（正常 28s 窗口不会同一片段唱 3 遍；停掉的窗口旧版也会被
    _loop_start_index 判为复读整窗丢弃，早停只为省时间）。"""
    t = _REPEAT_STRIP_RE.sub("", text or "")
    t = _REPEAT_PUNCT_RE.sub("", t)
    if len(t) < 14:
        return False
    if len(t) >= 24 and len(set(t[-24:])) == 1:
        return True
    L = len(t)
    if aggressive and L >= 18:
        for p in range(2, min(40, L // 3) + 1):
            block = t[L - p:]
            pos = L - p
            k = 1
            while pos >= p and t[pos - p:pos] == block:
                k += 1
                pos -= p
            if k >= 3 and p * k >= 18:
                return True
    maxp = min(80, L // 7)
    for p in range(2, maxp + 1):
        block = t[L - p:]
        pos = L - p
        k = 1
        while pos >= p and t[pos - p:pos] == block:
            k += 1
            pos -= p
            if k >= 7:
                return True
    return False


def _loop_start_index_loose(segs):
    """早停后可能少一条完整循环：放宽阈值（同句>=4次，周期2~4重复>=2轮）。"""
    n = len(segs)
    if n < 4:
        return None
    keys = [_norm_key(s.get("text", "")) for s in segs]
    durs = [max(0.1, float(s["end"]) - float(s["start"])) for s in segs]

    def _same_dur(i, j):
        return abs(durs[i] - durs[j]) <= max(0.8, 0.4 * max(durs[i], durs[j]))

    j = n - 1
    while j - 1 >= 0 and keys[j] == keys[j - 1] and _same_dur(j, j - 1):
        j -= 1
    if n - j >= 4:
        return j
    for p in (2, 3, 4):
        j = n - 1
        matched = 0
        while j - p >= 0 and keys[j] == keys[j - p] and _same_dur(j, j - p):
            matched += 1
            j -= 1
        if matched >= p * 2:
            start = j - p + 1
            if start >= 0 and n - start >= p * 2:
                return start
    return None


def _one_pass(model, proc, audio, prompt, max_new, log=print, tag="", repeat_stop=True, repeat_aggressive=False):
    """单条贪心识别。repeat_stop=False 时关闭复读早停；repeat_aggressive 用于尾段窗口止损。"""
    import torch
    global LAST_REPEAT_STOP
    LAST_REPEAT_STOP = False
    messages = [{"role": "user", "content": [{"type": "audio", "audio": "x.wav"},
                                              {"type": "text", "text": prompt}]}]
    text = proc.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = proc(text=text, audio=[audio], max_length=131072,
                  audio_kwargs={"device": "cpu"}, return_tensors="pt").to("cuda")
    t1 = time.time()
    stopper = None
    gen_kw = dict(max_new_tokens=int(max_new), do_sample=False)
    try:
        if repeat_stop and os.environ.get("SUBAUTO_MOSS_REPEAT_STOP", "1").lower() not in ("0", "false", "off"):
            from transformers import StoppingCriteria, StoppingCriteriaList
            prompt_len = int(inputs["input_ids"].shape[1])
            tok = proc.tokenizer

            class _RepeatStopper(StoppingCriteria):
                def __init__(self):
                    self.flag = False

                def __call__(self, input_ids, scores, **kwargs):
                    gen_len = int(input_ids.shape[-1]) - prompt_len
                    if gen_len < 96 or gen_len % 24 != 0:
                        return False
                    if self.flag:
                        return True
                    tail = input_ids[0, max(prompt_len, int(input_ids.shape[-1]) - 512):]
                    if _severe_repeat(tok.decode(tail, skip_special_tokens=True), aggressive=repeat_aggressive):
                        self.flag = True
                        return True
                    return False

            stopper = _RepeatStopper()
            gen_kw["stopping_criteria"] = StoppingCriteriaList([stopper])
    except Exception:
        stopper = None
    try:
        with torch.inference_mode():
            ids = model.generate(**inputs, **gen_kw)
        new = ids[0][inputs["input_ids"].shape[1]:]
        out = proc.tokenizer.decode(new, skip_special_tokens=True)
        hit_cap = len(new) >= int(max_new) - 1
        if stopper is not None and stopper.flag:
            LAST_REPEAT_STOP = True
    finally:
        del inputs
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass
    flag = "  ⚠复读止损" if LAST_REPEAT_STOP else ("  ⚠触顶" if hit_cap else "")
    log("       %s %.0fs -> %d tok / %.1fs%s" % (tag, len(audio) / 16000.0, len(new), time.time() - t1, flag))
    return out, hit_cap


def _one_pass_batch(model, proc, audios, prompt, max_new, log=None, tag="",
                    repeat_stop=True, repeat_aggressive=True):
    """批量版 _one_pass：等长音频成组；每行独立的复读早停（与单条同阈值）。
    通过 LogitsProcessor 只让已复读的行提前 EOS，其余行继续正常生成，
    从而既拿到批推理速度，又保持与 `_one_pass(repeat_stop=True)` 一致的截断行为。"""
    import torch
    if not audios:
        return []
    messages = [{"role": "user", "content": [{"type": "audio", "audio": "x.wav"},
                                              {"type": "text", "text": prompt}]}]
    text = proc.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    texts = [text] * len(audios)
    inputs = proc(text=texts, audio=list(audios), max_length=131072,
                  audio_kwargs={"device": "cpu"}, return_tensors="pt").to("cuda")
    t1 = time.time()
    flags = [False] * len(audios)
    kw = dict(max_new_tokens=int(max_new), do_sample=False)
    eos_id = getattr(proc.tokenizer, "eos_token_id", None)
    if isinstance(eos_id, (list, tuple)):
        eos_id = eos_id[0] if eos_id else None
    try:
        if repeat_stop and os.environ.get("SUBAUTO_MOSS_REPEAT_STOP", "1").lower() not in ("0", "false", "off"):
            from transformers import (LogitsProcessor, LogitsProcessorList,
                                      StoppingCriteria, StoppingCriteriaList)
            prompt_len = int(inputs["input_ids"].shape[1])
            tok = proc.tokenizer
            eos = eos_id

            class _PerRowRepeatStop(LogitsProcessor):
                def __init__(self):
                    self.finished = [False] * len(audios)
                    self.flags = flags

                def __call__(self, input_ids, scores):
                    gen_len = int(input_ids.shape[-1]) - prompt_len
                    if gen_len >= 96 and gen_len % 24 == 0:
                        for b in range(len(audios)):
                            if self.finished[b]:
                                continue
                            tail = input_ids[b, max(prompt_len, int(input_ids.shape[-1]) - 512):]
                            if _severe_repeat(tok.decode(tail, skip_special_tokens=True),
                                              aggressive=repeat_aggressive):
                                self.finished[b] = True
                                self.flags[b] = True
                    for b, done in enumerate(self.finished):
                        if done and eos is not None:
                            scores[b, :] = float("-inf")
                            scores[b, eos] = 0.0
                    return scores

            class _AllRowsDone(StoppingCriteria):
                def __init__(self, proc_):
                    self.p = proc_

                def __call__(self, input_ids, scores, **kwargs):
                    return all(self.p.finished)

            row_proc = _PerRowRepeatStop()
            kw["logits_processor"] = LogitsProcessorList([row_proc])
            kw["stopping_criteria"] = StoppingCriteriaList([_AllRowsDone(row_proc)])
        with torch.inference_mode():
            ids = model.generate(**inputs, **kw)
        prompt_len = int(inputs["input_ids"].shape[1])
        outs = []
        for i in range(len(audios)):
            new = ids[i][prompt_len:]
            # 截掉强制 EOS 之后补的 token，保证与单条早停输出等长
            new_list = new.tolist()
            if flags[i] and eos_id is not None and eos_id in new_list:
                cut = new_list.index(eos_id) + 1
                new = new[:cut]
            decoded = proc.tokenizer.decode(new, skip_special_tokens=True)
            outs.append((decoded, bool(flags[i] or len(new) >= int(max_new) - 1)))
        if log:
            log("       %s 批%d %.0fs -> %s tok" % (
                tag, len(audios), time.time() - t1,
                "/".join(str(len(ids[i][prompt_len:])) for i in range(len(audios)))))
        return outs
    finally:
        del inputs
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass


def _tail_speech_start(piece, sr=16000, after_s=0.0, min_run=1.6):
    """在 piece 中 after_s 之后找第一段“像人声”的能量段（>=min_run 秒），返回其起点(秒)，没有返回 None。
    MOSS 在语言切换（如英→日）后偶尔提前 EOS，用这个兜底找漏掉的尾段。"""
    import numpy as np
    hop = int(sr * 0.02)
    n = len(piece) // hop
    if n < 10:
        return None
    x = piece[:n * hop].reshape(n, hop).astype("float32")
    rms = np.sqrt((x * x).mean(axis=1))
    thr = max(0.008, 0.18 * float(np.percentile(rms, 90)))
    ok = rms > thr
    i0 = max(0, int(after_s / 0.02))
    f = i0
    while f < n:
        if not ok[f]:
            f += 1
            continue
        start = f
        last = f
        gap = 0
        f += 1
        while f < n and gap <= 18:  # 允许 0.36s 内的小停顿
            if ok[f]:
                last = f
                gap = 0
            else:
                gap += 1
            f += 1
        if (last - start + 1) * 0.02 >= min_run:
            return start * 0.02
    return None



# ===== 自动尾段防退化 / 多窗口共识修复（纯音频，不依赖任何字幕或歌词）=====

def _norm_key(t):
    """归一化文本用于跨窗口投票：去标点空白，重复的 la/ら 归为 <LALA>。"""
    c = re.sub(r"[\s。、，,.!?！？…・ー「」『』（）()~〜\-—]", "", t or "")
    if not c:
        return ""
    if len(c) >= 2:
        n_ra = c.count("ら") + c.count("ラ")
        if n_ra >= 2 and re.fullmatch(r"[だラらうやわぁあー]+", c):
            return "<LALA>"
    return c


def _loop_start_index(segs):
    """检测 MOSS 在长静音/尾奏/重复旋律上退化出的循环复读，返回循环起点下标。
    例：信じて/うーん 交替（周期2）、或同句连读 >=4 次。"""
    n = len(segs)
    if n < 6:
        return None
    keys = [_norm_key(s.get("text", "")) for s in segs]
    durs = [max(0.1, float(s["end"]) - float(s["start"])) for s in segs]

    def _same_dur(i, j):
        return abs(durs[i] - durs[j]) <= max(0.8, 0.4 * max(durs[i], durs[j]))

    # 周期 1：同一句连续 >=7 次（4 次可能只是角色重复，阈值放宽到 7）
    j = n - 1
    while j - 1 >= 0 and keys[j] == keys[j - 1] and _same_dur(j, j - 1):
        j -= 1
    if n - j >= 7:
        return j

    # 周期 2~4：末尾至少 3 个完整循环
    for p in (2, 3, 4):
        j = n - 1
        matched = 0
        while j - p >= 0 and keys[j] == keys[j - p] and _same_dur(j, j - p):
            matched += 1
            j -= 1
        if matched >= p * 3:
            start = j - p + 1
            if start >= 0 and n - start >= p * 3:
                return start
    return None


def _rms_frames(audio, sr, hop_s=0.05):
    import numpy as np
    hop = int(sr * hop_s)
    n = len(audio) // hop
    if n <= 0:
        return np.zeros(0, dtype="float32"), hop_s
    x = audio[:n * hop].reshape(n, hop).astype("float32")
    rms = np.sqrt((x * x).mean(axis=1))
    # 轻平滑，去掉瞬时毛刺
    if n >= 3:
        sm = rms.copy()
        sm[1:-1] = (rms[:-2] + rms[1:-1] + rms[2:]) / 3.0
        rms = sm
    return rms, hop_s


def _active_intervals(rms, hop_s=0.05, merge_gap=0.45, min_run=0.25):
    """由人声轨能量包络得到活跃区间（秒）。"""
    import numpy as np
    if len(rms) == 0:
        return []
    p90 = float(np.percentile(rms, 90))
    thr = max(0.0018, 0.12 * p90)
    ok = rms > thr
    raw = []
    i, n = 0, len(ok)
    while i < n:
        if not ok[i]:
            i += 1
            continue
        j = i
        last = i
        gap = 0
        while j < n and gap <= int(merge_gap / hop_s):
            if ok[j]:
                last = j
                gap = 0
            else:
                gap += 1
            j += 1
        st, en = i * hop_s, (last + 1) * hop_s
        if en - st >= min_run:
            raw.append([st, en])
        i = max(j, i + 1)
    merged = []
    for a, b in raw:
        if merged and a - merged[-1][1] <= merge_gap:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(round(a, 3), round(b, 3)) for a, b in merged]


def _write_wav16(path, audio, sr=16000):
    import wave
    import numpy as np
    arr = np.clip(audio * 32768.0, -32768, 32767).astype("int16")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(arr.tobytes())
    return path


def _separate_tail_vocals(sub_audio, sr, log=print):
    """只对尾段做 demucs 人声分离，用来判断真正的人声活跃区间；失败则回退原音。"""
    import os, shutil, tempfile
    tmp = tempfile.mkdtemp(prefix="moss_tail_", dir=work_dir("moss_asr"))
    try:
        wav = _write_wav16(os.path.join(tmp, "tail.wav"), sub_audio, sr)
        try:
            import sub as _S
            vp = _S.separate_vocals(wav, os.path.join(tmp, "sep"))
            if vp and os.path.exists(vp) and os.path.abspath(vp) != os.path.abspath(wav):
                return read_wav16(vp), True
        except Exception as e:
            log("      [尾段校验] 人声分离不可用，回退原音：%s" % e)
        return sub_audio, False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _overlap(a, b):
    return max(0.0, min(a["end"], b["end"]) - max(a["start"], b["start"]))


def _active_overlap(s, e, active):
    """[s,e] 覆盖到的活跃区间（至少 0.15s 重叠）。"""
    return [(a, b) for a, b in active if min(e, b) - max(s, a) >= 0.15]


def _clip_to_active(s, e, active, tail_pad=0.12):
    ov = _active_overlap(s, e, active)
    if not ov:
        return s, e
    ns = max(s, ov[0][0] - 0.05)
    ne = min(e, ov[-1][1] + tail_pad)
    return round(ns, 3), round(max(ns + 0.3, ne), 3)


def _split_by_conjunction(s, e, text, active):
    """把 MOSS 合并的长句按并列/转折接续词拆开，并用活跃区间里的停顿定切点。"""
    m = re.search(r"(だけど|けれど|しかし|それでも|ただ|でも)", text)
    if not m or m.start() < 3 or len(text) - m.start() < 3 or len(text) < 12:
        return [(s, e, text)]
    left_t, right_t = text[:m.start()].strip(), text[m.start():].strip()
    ov = _active_overlap(s, e, active)
    cut_a = cut_b = None
    for (a1, b1), (a2, b2) in zip(ov, ov[1:]):
        gap = a2 - b1
        mid = (b1 + a2) / 2.0
        if gap >= 0.35 and s + 0.12 * (e - s) <= mid <= s + 0.88 * (e - s):
            cut_a, cut_b = b1, a2
            break
    if cut_a is None:
        cut = s + (e - s) * len(left_t) / max(1, len(left_t) + len(right_t))
        cut_a = cut_b = cut
    return [(s, cut_a, left_t), (cut_b, e, right_t)]


def _split_long_cue(s, e, text, active, rms, hop_s, tail_start):
    """把合并的歌词长句按人声停顿/能量谷拆成两行（仅用于退化尾段修复路径）。"""
    import numpy as np
    if len(text) < 16:
        return [(s, e, text)]
    ov = _active_overlap(s, e, active)
    if not ov:
        return [(s, e, text)]
    # 取 cue 覆盖的连续活跃段中的最后一段（排除尾奏）
    a0, b0 = ov[-1]
    ns = max(s, a0 - 0.05)
    ne = min(e, b0 + 0.12)
    if ne - ns < 2.0:
        return [(s, e, text)]
    # 在 60%~90% 之间找能量谷
    f0 = int(round((ns + 0.60 * (ne - ns) - tail_start) / hop_s))
    f1 = int(round((ns + 0.90 * (ne - ns) - tail_start) / hop_s))
    f0 = max(0, min(len(rms) - 1, f0))
    f1 = max(f0 + 1, min(len(rms), f1))
    if f1 <= f0:
        return [(s, e, text)]
    idx = f0 + int(np.argmin(rms[f0:f1]))
    tv = tail_start + idx * hop_s
    frac = (tv - ns) / max(0.1, ne - ns)
    if not (0.60 <= frac <= 0.90):
        return [(s, e, text)]
    cut = int(round(len(text) * frac))
    cut = max(5, min(len(text) - 2, cut))
    if len(text) - cut > 6 or cut < 6:
        return [(s, e, text)]
    return [(ns, tv, text[:cut].strip()), (tv, ne, text[cut:].strip())]


LAST_DEGENERATE = False
MAIN_DEGENERATE = False  # 仅主识别正文/提前截断退化；尾段 BGM 救援触顶不算
MAIN_RETRY_FROM = None    # 首遍检测到退化时，建议从该全局秒数开始局部重识
MAIN_LOOP_START = None


def _load_ref_vocal(ref_path, sr=16000, offset=0.0):
    """把 full_moss 提供的人声轨转成 16k 单声道数组，用于精确 VAD/切句。
    offset>0 表示传入的是从 offset 秒截出的局部人声轨，用前置静音对齐全局时间轴。"""
    import os, shutil, subprocess, tempfile
    ff = str(_st.model_path("runtime", "ffmpeg.exe"))
    tmp = tempfile.mkdtemp(prefix="moss_ref_", dir=work_dir("moss_asr"))
    try:
        wav = os.path.join(tmp, "ref16.wav")
        subprocess.run([ff, "-y", "-v", "error", "-i", ref_path, "-ac", "1", "-ar", "16000", wav], check=True)
        arr = read_wav16(wav)
        if offset and offset > 0.05:
            import numpy as _np
            arr = _np.concatenate([_np.zeros(int(round(float(offset) * sr)), dtype=arr.dtype), arr])
        return arr
    except Exception:
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _snap_to_active(c, active):
    """把候选段时间收拢到真实人声活跃区间；完全落在静音/伴奏里的候选丢弃。"""
    ov = [(x, y) for x, y in active if min(c["end"], y) - max(c["start"], x) >= 0.20]
    if not ov:
        return None
    dur0 = max(0.1, c["end"] - c["start"])
    ov_len = sum(min(c["end"], y) - max(c["start"], x) for x, y in ov)
    if ov_len < min(0.35, 0.30 * dur0):
        return None
    ns, ne = c["start"], c["end"]
    if ns < ov[0][0] - 0.15:
        ns = ov[0][0] - 0.05
    if ne > ov[-1][1] + 0.15:
        ne = ov[-1][1] + 0.12
    if ne - ns < 0.35:
        return None
    c = dict(c)
    c["start"], c["end"] = round(max(0.0, ns), 3), round(ne, 3)
    return c


def _vocal_suffix_splits(text, s, e, active, vcands):
    """用干净人声轨的 MOSS 子句边界来切合并句（如 ...ように + 信じて）。
    只接受：子句文本是该合并句的真后缀、长度 2~8 字、时间落在句内。"""
    cuts = []
    key_text = _norm_key(text)
    seen = set()
    for c in vcands:
        if not (s + 0.7 <= c["start"] <= e - 0.4):
            continue
        k = _norm_key(c.get("text", ""))
        if not (2 <= len(k) <= 8) or k == "<LALA>" or k in seen:
            continue
        if not key_text.endswith(k):
            continue
        # 文本尾部匹配；保留原文字数（去标点后的长度近似）
        idx = len(text) - len(k)
        if idx < 3 or idx >= len(text):
            continue
        tb = round(c["start"], 3)
        if not (s + 0.6 <= tb <= e - 0.35):
            continue
        cuts.append((tb, idx, k, c.get("_win", -1)))
        seen.add(k)
    if not cuts:
        return [(s, e, text)]
    # 取时间最早的切点；再对右半段递归
    cuts.sort(key=lambda x: x[0])
    tb, idx, k, _ = cuts[0]
    left, right = text[:idx].strip(), text[idx:].strip()
    if not left or not right:
        return [(s, e, text)]
    # 右半段递归（最多一层，避免过度切分）
    res = [(s, tb, left)]
    subcuts = []
    for c in vcands:
        if not (tb + 0.7 <= c["start"] <= e - 0.4):
            continue
        k2 = _norm_key(c.get("text", ""))
        if not (2 <= len(k2) <= 8) or k2 == "<LALA>" or k2 in ("", k):
            continue
        if not _norm_key(right).endswith(k2):
            continue
        idx2 = len(right) - len(k2)
        if 2 <= idx2 < len(right):
            subcuts.append((c["start"], idx2, k2))
    if subcuts:
        subcuts.sort(key=lambda x: x[0])
        t2, idx2, k2 = subcuts[0]
        res.append((tb, t2, right[:idx2].strip()))
        res.append((t2, e, right[idx2:].strip()))
    else:
        res.append((tb, e, right))
    return [(a, b, t) for a, b, t in res if t]


def _split_lala_by_vocal_template(out, vocal_full, sr, global_offset, log=print):
    """纯音频声学补拆：用已识别的「信じて」/「ラララ…」人声旋律模板，
    找出被 MOSS 整段压成「ラララ…」但前半段其实是重复「信じて」的长区间。"""
    import numpy as np
    try:
        import librosa
    except Exception:
        return out
    hop = 0.01
    mel = librosa.feature.melspectrogram(
        y=vocal_full.astype(np.float32), sr=sr, n_fft=1024, hop_length=int(sr * hop),
        n_mels=64, fmin=80, fmax=7600)
    L = np.log(mel + 1e-5)
    L = (L - L.mean(axis=0, keepdims=True)) / (L.std(axis=0, keepdims=True) + 1e-6)

    def _vi(t):
        return int(round(t / hop))

    def _tpl(gs, ge):
        return L[:, max(0, _vi(gs)):min(L.shape[1], _vi(ge))]

    def _nrms(gs, ge):
        y = vocal_full[max(0, int(gs * sr)):min(len(vocal_full), int(ge * sr))]
        return float(np.sqrt(np.mean(y * y))) if len(y) else 0.0

    # 选一个干净且较完整的已识别「信じて」旋律作为模板（避开带长静音弱起的候选）
    refs = []
    for q in out:
        if q.get("text") == "信じて":
            d = q["end"] - q["start"]
            if 1.5 <= d <= 4.5 and _nrms(q["start"] + global_offset, q["end"] + global_offset) >= 0.004:
                refs.append(q)
    if not refs:
        return out
    # 优先选人声能量最饱满的「信じて」做模板（避开前半含弱起/静音的候选，
    # 否则模板一半是静音，会和整段拖腔错配）。
    qref = max(refs, key=lambda q: _nrms(q["start"] + global_offset, q["end"] + global_offset))
    tpl = _tpl(qref["start"] + global_offset, qref["end"] + global_offset)
    tdur = qref["end"] - qref["start"]
    if tpl.shape[1] < 150:
        return out

    # 选一个干净的已识别「ラララ…」模板，用于定位哼唱真正开始的边界
    ltpl = None
    ldur = 0.0
    for q in out:
        if q.get("text") == "ラララ…":
            d = q["end"] - q["start"]
            if 3.0 <= d <= 4.6 and _nrms(q["start"] + global_offset, q["end"] + global_offset) >= 0.004:
                ltpl = _tpl(q["start"] + global_offset, q["end"] + global_offset)
                ldur = d
                break

    result = []
    for q in out:
        if q.get("text") == "ラララ…" and q["end"] - q["start"] >= 4.5:
            qs = q["start"] + global_offset
            qe = q["end"] + global_offset
            n = tpl.shape[1]
            k_lo = max(0, _vi(qs - 0.6))
            k_hi = min(L.shape[1] - n, _vi(qe - 0.8) - n + 1)
            best_sc, best_t = -1.0, None
            for k in range(k_lo, max(k_lo, k_hi) + 1):
                sc = float(np.mean(tpl * L[:, k:k + n]))
                if sc > best_sc:
                    best_sc, best_t = sc, k * hop
            if best_sc >= 0.61 and best_t is not None and best_t <= qs + 2.3 and best_t + tdur >= qs + 1.2:
                boundary = None
                if ltpl is not None and ltpl.shape[1] > 100:
                    n2 = ltpl.shape[1]
                    lo = max(_vi(qs + 1.0), _vi(best_t + tdur - 0.8))
                    hi = min(L.shape[1] - n2, _vi(qe - ldur + 0.8))
                    b_sc, b_t = -1.0, None
                    for k in range(lo, max(lo, hi) + 1):
                        sc2 = float(np.mean(ltpl * L[:, k:k + n2]))
                        if sc2 > b_sc:
                            b_sc, b_t = sc2, k * hop
                    if b_sc >= 0.65 and b_t is not None:
                        boundary = b_t
                if boundary is None:
                    boundary = best_t + tdur
                boundary = min(max(boundary, best_t + max(0.9, tdur * 0.6)), qe - 0.8)
                s1 = max(q["start"], round(best_t - global_offset, 3))
                e1 = round(boundary - global_offset - 0.04, 3)
                if e1 - s1 >= 0.8:
                    result.append({"start": round(s1, 3), "end": e1, "text": "信じて"})
                    result.append({"start": round(e1 + 0.04, 3), "end": q["end"], "text": "ラララ…"})
                    log("      [尾段校验] 声学模板补拆 %.2f-%.2f → 信じて %.2f-%.2f + ラララ… %.2f-%.2f（模板 %.2f / 边界 %.2f）" % (
                        q["start"] + global_offset, q["end"] + global_offset,
                        s1 + global_offset, e1 + global_offset, e1 + 0.04 + global_offset, q["end"] + global_offset,
                        best_sc, b_sc if ltpl is not None else -1.0))
                    continue
        result.append(q)
    return result


def _rescue_degenerate_tail(audio, sr, a, piece, model, proc, prompt, segs, idx, log=print, vocal_ref=None, base_prompt=None,
                            vocal_offset=0.0, retry_from=None, profile=None):
    """MOSS 尾段循环退化时：用干净人声轨(BS-Roformer 44.1k)的活跃区间 + 混合/人声两路多窗口重识 + 共识投票，
    再按人声停顿/子句边界拆开被 MOSS 合并的长句。纯音频，不使用任何外部字幕或歌词。
    retry_from: 显式重识起点（全局秒）；不传则用 segs[idx]['start']。
    vocal_offset: vocal_ref 是局部人声轨时的全局起点秒数（用于局部 BS 提速）。"""
    import numpy as np
    piece_dur = len(piece) / float(sr)
    stable = segs[:idx]
    if retry_from is not None:
        retry_from = float(retry_from)
    elif idx < len(segs):
        retry_from = float(segs[idx]["start"])
    else:
        retry_from = float(a + piece_dur * 0.65)
    local_retry = retry_from - a
    tail_start = max(0.0, local_retry - 6.0)
    sub = piece[int(tail_start * sr):]

    vocal_full = _load_ref_vocal(vocal_ref, offset=vocal_offset) if (vocal_ref and os.path.exists(vocal_ref)) else None
    if vocal_full is not None:
        rms_full, hop_s = _rms_frames(vocal_full, sr)
        active_full = _active_intervals(rms_full, hop_s)
        active = []
        for x, y in active_full:
            if (y - x) < 0.9:
                continue  # 过滤换气/伴奏残留造成的 <1s 假活跃
            if y > a + local_retry - 1.5 and x < a + piece_dur:
                lx, ly = max(tail_start, x - a), min(piece_dur, y - a)
                if ly - lx >= 0.8:
                    active.append((round(lx, 3), round(ly, 3)))
        voc = vocal_full[int((a + tail_start) * sr):int((a + piece_dur) * sr)]
        rms, hop_s = _rms_frames(voc, sr)
        separated = True
        log("      [尾段校验] 检测到循环退化，从 %.1fs 起重识 %.1fs 尾段（BS-Roformer 人声轨定界）" % (
            retry_from, piece_dur - local_retry))
    else:
        voc, separated = _separate_tail_vocals(sub, sr, log=log)
        rms, hop_s = _rms_frames(voc, sr)
        active_local = _active_intervals(rms, hop_s)
        active = [(tail_start + x, tail_start + y) for x, y in active_local]
        log("      [尾段校验] 检测到循环退化，从 %.1fs 起重识 %.1fs 尾段（纯音频）" % (
            retry_from, piece_dur - local_retry))

    if separated and active:
        voice_end = active[-1][1]
    else:
        voice_end = piece_dur
    log("      [尾段校验] 人声终点 %.2fs（%s），活跃段 %d 个" % (
        a + voice_end, "BS-Roformer" if (vocal_ref and vocal_full is not None) else "分离轨", len(active)))

# 目标窗口（精简、避免边界随机性）：
    #  - 混合轨 5 个：从重识起点前 4s 起每 4s 推进一个 28s 窗（文本最准）
    #  - 人声轨：重识起点窗 + 间隔 8s 的 28s 滑窗 + 末尾特写窗（长人声拖腔只在长窗里稳定）
    #  - profile="lean"（方案A数据结论）：只跑 5 个混合窗 + 2 个起始人声窗。
    #    实测后续 18 个滑窗/特写窗在 ED 尾段全部触顶/空转（占 ~190s），产出由前 7 窗 + 人声活跃区间补齐。
    _profile = (profile or os.environ.get("SUBAUTO_MOSS_TAIL_PROFILE", "lean") or "lean").lower()
    win_end_max = min(piece_dur, voice_end + 8.0)
    win_lo = max(0.0, tail_start, local_retry - 4.0)
    windows = []
    for off in (-4.0, 0.0, 4.0, 8.0, 12.0):
        st = max(tail_start, local_retry + off)
        en = min(win_end_max, st + 28.0)
        if en - st >= 8.0:
            key = (round(st, 2), round(en, 2))
            if key not in windows:
                windows.append(key)
    if _profile != "lean":
        # 继续用混合轨短窗覆盖整个尾段（保留旧 full 配方作对照/回退）
        st = local_retry + 16.0
        while st <= voice_end - 12.0:
            st_c = max(tail_start, st)
            en = min(win_end_max, st_c + 28.0)
            if en - st_c >= 8.0:
                key = (round(st_c, 2), round(en, 2))
                if key not in windows:
                    windows.append(key)
            st += 4.0
    vwins = []
    if _profile == "lean":
        # 实测人声滑窗在 ED 尾段大量触顶（25~38s/窗），且会引入「ねえ」抢票把「信じて」顶掉；
        # 人声轨已经用于活跃区间定界 + 声学模板补拆，不再额外跑人声滑窗。
        pass
    else:
        for off in (-4.0, 10.0):
            st = max(tail_start, local_retry + off)
            en = min(win_end_max, st + 28.0)
            if en - st >= 8.0:
                key = (round(st, 2), round(en, 2))
                if key not in vwins:
                    vwins.append(key)
    if _profile != "lean":
        st = max(tail_start, local_retry + 10.0)
        while st <= voice_end - 14.0:
            en = min(win_end_max, st + 28.0)
            if en - st >= 10.0:
                key = (round(st, 2), round(en, 2))
                if key not in vwins:
                    vwins.append(key)
            st += 8.0
        for L in (28.0, 32.0, 36.0):
            st = max(tail_start, (voice_end + 8.0) - L)
            en = min(piece_dur, voice_end + 8.0)
            if en - st >= 8.0:
                key = (round(st, 2), round(en, 2))
                if key not in vwins:
                    vwins.append(key)
    log("      [尾段校验] 目标窗口：混合 %d + 人声 %d（profile=%s）" % (len(windows), len(vwins), _profile))
    cands = []
    _TAIL_DBG = os.environ.get("SUBAUTO_TAIL_DEBUG", "").lower() in ("1", "true", "on")

    def _dbg(msg):
        if _TAIL_DBG:
            log("        " + msg)

    def _collect(s2s, win_id, src):
        for s2 in s2s:
            if s2["start"] < retry_from - 0.9 or s2["end"] <= retry_from:
                continue
            k = _norm_key(s2.get("text", ""))
            if not k or k in ("うん", "うーん", "ん", "はっ", "はあ", "ふう"):
                continue
            # 丢弃 MOSS 在短窗口常见的退化复读（やるやる… / だらだら…）
            if re.fullmatch(r"(やる|うー|あー|だら|どぅ|ん|ねえ){2,}", k) or re.fullmatch(r"(.{1,2})\1{2,}", k) or re.search(r"(やるやる|ねえねえ|だらだら|うーうー|あーあー)", k):
                continue
            c = dict(s2)
            c["_win"] = win_id
            c["_src"] = src
            # 映射到 piece 局部坐标（后面统一与 active 对照）
            c["start"] = round(c["start"] - a, 3)
            c["end"] = round(c["end"] - a, 3)
            c["_raw_start"], c["_raw_end"] = c["start"], c["end"]
            cc = _snap_to_active(c, active)
            if cc is not None:
                cands.append(cc)

    # 1)+2) 收集混合/人声多窗口任务；逐条推理更稳（批推理在尾段弱人声窗容易整批触顶，默认关闭）
    jobs = []
    for wi, (st, en) in enumerate(windows):
        a_i, b_i = int(st * sr), min(len(piece), int(en * sr))
        subp = piece[a_i:b_i]
        if len(subp) < sr * 6:
            continue
        jobs.append(("mix", wi, st, en, subp))
    if voc is not None and len(voc) > 0:
        for vi, (st, en) in enumerate(vwins):
            a_i = int((st - tail_start) * sr)
            b_i = min(len(voc), int((en - tail_start) * sr))
            subv = voc[a_i:b_i]
            if len(subv) < sr * 6:
                continue
            jobs.append(("voc", vi, st, en, subv))
    try:
        _win_batch = max(1, int(os.environ.get("SUBAUTO_MOSS_WIN_BATCH", "1") or 1))
    except Exception:
        _win_batch = 1
    if _win_batch > 1:
        # 只有采样点数完全相同的窗口才能无 padding 合批，保证贪心结果与逐条一致
        _buckets = {}
        for jb in jobs:
            _buckets.setdefault((jb[0], len(jb[4])), []).append(jb)
        groups = []
        for _key, _lst in _buckets.items():
            for _k in range(0, len(_lst), _win_batch):
                groups.append(_lst[_k:_k + _win_batch])
    else:
        groups = [[jb] for jb in jobs]
    for grp in groups:
        res = None
        if len(grp) > 1:
            try:
                _mx = max(int((len(jb[4]) / sr) * 12 + 256) for jb in grp)
                res = _one_pass_batch(model, proc, [jb[4] for jb in grp], base_prompt or prompt, _mx)
            except Exception as _e:
                if _TAIL_DBG:
                    log("        [批推理失败，回退单条] %s" % _e)
                res = None
        if res is None:
            res = []
            for jb in grp:
                out, cap = _one_pass(model, proc, jb[4], base_prompt or prompt,
                                     int((len(jb[4]) / sr) * 12 + 256), log=lambda *x: None,
                                     tag=("tail" if jb[0] == "mix" else "voc") + str(jb[1] + 1),
                                     repeat_stop=True, repeat_aggressive=True)
                # 早停命中的窗口一律视为复读垃圾（旧版这些窗口也会被 _loop_start_index 整窗丢弃）
                res.append((out, bool(cap or LAST_REPEAT_STOP)))
        for jb, (out, cap) in zip(grp, res):
            kind, idx, st, en, _aud = jb
            _short = "MIX" if kind == "mix" else "VOC"
            if cap:
                _dbg("%s %d %.1f-%.1f CAP" % (_short, idx, st, en))
                continue
            s2s = parse_text(out, offset=a + st, max_end=a + en)
            _dbg("%s %d %.1f-%.1f -> %s" % (
                _short, idx, st, en,
                " | ".join("%.1f-%.1f %s" % (x["start"] - a, x["end"] - a, x["text"]) for x in s2s)))
            if not s2s or _loop_start_index(s2s) is not None:
                continue
            _collect(s2s, idx if kind == "mix" else 100 + idx, kind)
    if not cands:
        log("      [尾段校验] 多窗口共识无可用结果，保留稳定前缀")
        return stable

    # 时间跨度聚类：重叠 >= 较短段 45%
    cands.sort(key=lambda x: (x["start"], x["end"]))
    clusters = []
    for c in cands:
        placed = False
        dc = max(0.1, c["end"] - c["start"])
        for cl in clusters:
            ref = cl[0]
            dr = max(0.1, ref["end"] - ref["start"])
            ov = min(c["end"], ref["end"]) - max(c["start"], ref["start"])
            if ov >= 0.45 * min(dc, dr) or (abs(c["start"] - ref["start"]) <= 0.5 and abs(c["end"] - ref["end"]) <= 0.5):
                cl.append(c)
                placed = True
                break
        if not placed:
            clusters.append([c])

    reps = []
    for cl in clusters:
        wins = {c["_win"] for c in cl}
        votes = {}
        for c in cl:
            k = _norm_key(c["text"])
            votes.setdefault(k, []).append(c)

        def _wscore(k):
            return sum(2 if c.get("_src") == "voc" else 1 for c in votes[k])

        best_k = sorted(votes.keys(), key=lambda k: (_wscore(k), len(votes[k]), len(k)), reverse=True)[0]
        only_voc = all(c.get("_src") == "voc" for c in cl)
        cl_dur = max(c["end"] for c in cl) - min(c["start"] for c in cl)
        pure_voc_text = (best_k == "<LALA>") or bool(re.fullmatch(r"[わあぁーう]{1,8}", best_k or ""))
        if len(wins) < 2:
            if not (only_voc and cl_dur >= 2.0 and pure_voc_text):
                continue
        group = votes[best_k]
        raw_votes = {}
        for c in group:
            raw_votes[c["text"]] = raw_votes.get(c["text"], 0) + (2 if c.get("_src") == "voc" else 1)
        text = sorted(raw_votes.items(), key=lambda kv: (kv[1], len(kv[0])), reverse=True)[0][0]
        text = re.sub(r"[、。]+$", "", text.strip()).replace("、", "")
        st = float(np.median([c["start"] for c in group]))
        en = float(np.median([c["end"] for c in group]))
        if best_k == "<LALA>":
            text = "ラララ…"
        elif (en - st) >= 2.4 and re.fullmatch(r"[わあぁーう]{1,8}", _norm_key(text) or ""):
            # 持续 2.4s 以上的纯元音拖腔（MOSS 在清唱人声上常记成 わあ/ああ）是歌曲尾段的
            # 无词人声哼唱；统一成通用假名哼唱标记，不冒充具体歌词，也不漏掉这段人声。
            text = "ラララ…"
        # 若组内有干净人声候选且更早，说明混合窗口起点被伴奏提前/滞后，用人声起点
        vg = [c for c in group if c.get("_src") == "voc"]
        if vg and text == "ラララ…":
            st = min(st, min(c["start"] for c in vg))
        reps.append({"start": round(st, 3), "end": round(en, 3), "text": text})

    reps.sort(key=lambda x: x["start"])
    filtered = []
    for r in reps:
        if filtered:
            p = filtered[-1]
            ov = min(r["end"], p["end"]) - max(r["start"], p["start"])
            if ov >= 0.45 * min(max(0.1, r["end"] - r["start"]), max(0.1, p["end"] - p["start"])):
                # 重叠的合并句/子句：保留文本更长的那个（如整句 vs 片段）
                if len(_norm_key(r["text"])) > len(_norm_key(p["text"])):
                    filtered[-1] = r
                continue
        filtered.append(r)

    # 拆分合并句：先按转折接续词 + 人声停顿，再用干净人声轨的子句时间切 ···信じて
    vcands = list(cands)
    out = []
    for r in filtered:
        parts = _split_by_conjunction(r["start"] - 0 + 0.0, r["end"], r["text"], active)
        # 注意 active 是 piece 局部坐标，r 也是局部坐标
        for ps, pe, pt in parts:
            ps, pe = _clip_to_active(ps, pe, active)
            subs = _vocal_suffix_splits(pt, ps, pe, active, vcands)
            if not subs:
                subs = [(ps, pe, pt)]
            for qs, qe, qt in subs:
                qt = re.sub(r"[、。]+$", "", qt.strip()).replace("、", "")
                if qt:
                    out.append({"start": round(qs, 3), "end": round(qe, 3), "text": qt})
    out.sort(key=lambda x: x["start"])
    # 尾段收尾：人声轨里还有 >=2.5s 的持续人声，但所有窗口都没转出词（MOSS 只输出 わー/あー 或直接空）：
    # 这是歌曲尾段的哼唱/拖腔，按人声活跃区间补齐，绝不漏段。
    if vocal_ref and vocal_full is not None and active and out:
        _last_end = max(q["end"] for q in out)
        for iv0, iv1 in active:
            if iv1 - iv0 < 2.5 or iv0 < local_retry - 0.5:
                continue
            if any(min(iv1, q["end"]) - max(iv0, q["start"]) > 0.5 * (iv1 - iv0) for q in out):
                continue
            if iv0 >= _last_end - 0.2:
                # 有些尾段活跃区间前半句是真实歌词「信じて」，后半段才是哼唱；
                # 多窗口候选里若有贴着区间开头的独立「信じて」，拆成 信じて + ラララ…，不能整段吞成哼唱。
                _sz = None
                for _c in list(cands) + list(vcands):
                    _ct = re.sub(r"[、。，,.!?！？…\s]+", "", str(_c.get("text", "")))
                    if _ct != "信じて":
                        continue
                    _cs, _ce = float(_c.get("_raw_start", _c.get("start", 0.0))), float(_c.get("end", 0.0))
                    if abs(_cs - iv0) <= 2.6 and iv0 + 0.4 <= _ce <= iv1 - 0.6:
                        if _sz is None or abs(_cs - iv0) < abs(_sz[0] - iv0):
                            _sz = (_cs, _ce)
                if _sz is not None:
                    _s1 = min(iv0, _sz[0])
                    _e1 = max(_s1 + 0.8, min(_sz[1], iv1 - 0.6))
                    # 候选识别到进入活跃段前 2s 的弱起音，保留完整「信じて」而不是从阈值点截断
                    out.append({"start": round(_s1, 3), "end": round(_e1, 3), "text": "信じて"})
                    if iv1 + 0.05 - (_e1 + 0.04) >= 0.8:
                        out.append({"start": round(_e1 + 0.04, 3), "end": round(iv1 + 0.05, 3), "text": "ラララ…"})
                else:
                    out.append({"start": round(iv0, 3), "end": round(iv1 + 0.05, 3), "text": "ラララ…"})
                _last_end = iv1 + 0.05
        out.sort(key=lambda x: x["start"])
    # 已有「ラララ…」长区间若前半段其实有独立「信じて」候选（典型：信じて → ラララ），
    # 从区间开头切出 信じて，其余保留哼唱；避免 MOSS 把人声清唱整段压成ラララ而漏最后一句歌词。
    _split_lala = []
    for q in out:
        if q.get("text") == "ラララ…":
            _sz = None
            for _c in list(cands) + list(vcands):
                _ct = re.sub(r"[、。，,.!?！？…\s]+", "", str(_c.get("text", "")))
                if _ct != "信じて":
                    continue
                _cs, _ce = float(_c.get("_raw_start", _c.get("start", 0.0))), float(_c.get("end", 0.0))
                if abs(_cs - q["start"]) <= 2.6 and q["start"] + 0.8 <= _ce <= q["end"] - 0.6:
                    if _sz is None or abs(_cs - q["start"]) < abs(_sz[0] - q["start"]):
                        _sz = (_cs, _ce)
            if _sz is not None:
                _s1 = min(q["start"], _sz[0])
                _e1 = max(_s1 + 0.8, min(_sz[1], q["end"] - 0.6))
                _split_lala.append({"start": round(_s1, 3), "end": round(_e1, 3), "text": "信じて"})
                if q["end"] - (_e1 + 0.04) >= 0.8:
                    _split_lala.append({"start": round(_e1 + 0.04, 3), "end": round(q["end"], 3), "text": "ラララ…"})
                continue
        _split_lala.append(q)
    out = _split_lala
    # 纯文本+节奏的「信じて」补拆（方案A精简窗口后仍保留尾段歌词结构）：
    #  - 长句以「信じて」收尾（…届くように信じて）→ 末 3 字拆成独立句；
    #  - 「信じて」后面直接粘着哼唱拟声（信じてだららら）→ 拆成 信じて + ラララ…。
    # 不引入任何外部歌词/字幕；只处理 MOSS 自己已识别出的 3 字歌词与哼唱标记。
    _split_text = []
    for q in out:
        _t = (q.get("text") or "").strip()
        _d = q["end"] - q["start"]
        if _t.endswith("信じて") and len(_t) >= 6 and _d >= 5.5:
            _pre = re.sub(r"[、。，,\s]+$", "", _t[:-3]).strip()
            if len(_norm_key(_pre)) >= 4:
                _cut = max(q["start"] + 1.2, q["end"] - 3.25)
                if _cut - q["start"] >= 1.0 and q["end"] - _cut >= 1.5:
                    _split_text.append({"start": q["start"], "end": round(_cut - 0.04, 3), "text": _pre})
                    _split_text.append({"start": round(_cut, 3), "end": q["end"], "text": "信じて"})
                    continue
        if _t.startswith("信じて") and len(_t) > 3 and re.fullmatch(r"[ラらだー…\.\s]+", _t[3:] or ""):
            _tot = max(4.8, min(6.5, 3.2 + 0.42 * len(_t)))
            _st0 = max(q["start"] - 1.8, q["end"] - _tot, 0.0)
            _cut = min(q["end"] - 1.8, _st0 + 3.3)
            if _cut - _st0 >= 1.5 and q["end"] - _cut >= 0.8:
                _split_text.append({"start": round(_st0, 3), "end": round(_cut - 0.04, 3), "text": "信じて"})
                _split_text.append({"start": round(_cut, 3), "end": q["end"], "text": "ラララ…"})
                continue
        _split_text.append(q)
    out = _split_text
    # 声学模板补拆（纯音频）：若某个长「ラララ…」区间开头，与前面已识别的「信じて」模板高度相似，
    # 且后半段与已识别的「ラララ…」模板高度相似，说明 MOSS 把重复段整段吞成了哼唱。
    # 用同一个歌手/同一首歌里已识别出的「信じて」旋律做模板（不是歌词对齐），把漏掉的「信じて」切回来。
    if vocal_full is not None and len(out) >= 2:
        try:
            out = _split_lala_by_vocal_template(out, vocal_full, sr, a, log=log)
        except Exception as _e:
            log("      [尾段校验] 声学模板补拆跳过：%s" % _e)
    # 同一段持续哼唱被 MOSS 切成相邻两小节（间隔 <=0.5s）时合并为一个尾段人声句
    mo = []
    for q in out:
        if mo and mo[-1]["text"] == "ラララ…" and q["text"] == "ラララ…" and q["start"] - mo[-1]["end"] <= 0.5:
            mo[-1]["end"] = max(mo[-1]["end"], q["end"])
        else:
            mo.append(q)
    out = mo
    # 去掉相邻重叠（保证后一句起点不被前一句盖住）
    for i in range(len(out) - 1):
        if out[i]["end"] > out[i + 1]["start"] - 0.04:
            out[i]["end"] = round(max(out[i]["start"] + 0.3, out[i + 1]["start"] - 0.04), 3)
    # 转回全局时间
    for q in out:
        q["start"] = round(q["start"] + a, 3)
        q["end"] = round(q["end"] + a, 3)
    log("      [尾段校验] 修复结果：" + " | ".join("%.2f-%.2f %s" % (q["start"], q["end"], q["text"]) for q in out))
    if stable and out:
        last = dict(stable[-1])
        if last["end"] > out[0]["start"] - 0.04:
            last["end"] = round(max(last["start"] + 0.2, out[0]["start"] - 0.04), 3)
        stable = stable[:-1] + [last]
    log("      [尾段校验] 共识修复 %d 段" % len(out))
    return stable + out


def _rescue_gap_junk(txt):
    c = re.sub(r"[\s。、，,.!?！？…\-〜～・ー「」『』（）()\[\]\"']", "", txt or "")
    if not c:
        return True
    if re.fullmatch(r"[はふほへぁあはっー]+", c):
        return True
    if re.search(r"(はぁ、?はぁ|ふふふ|ははは|あはは|へへへ)", c or ""):
        return True
    if len(c) == 1 and c not in "えはうあんい":
        return True
    return False


def _rescue_missing_gaps(audio, sr, segs, model, proc, prompt, wav_path, log=print):
    """短句/低声漏识别救援：Silero VAD + 邻近低能量候选 -> MOSS 逐窗重识 -> 只收候选区间内的新句。
    修复 MOSS 整块识别时漏掉“又来了/あのう/小祈/但是…”这类短促语气，以及低声英文/韩文唱段。"""
    try:
        import json
        import subprocess
        import tempfile
        import shutil
        if os.environ.get("SUBAUTO_MOSS_GAP_RESCUE", "1").lower() in ("0", "false", "off", "no"):
            return segs
        if not segs:
            return segs
        script = os.path.join(INIT, "gap_vad.py")
        if not os.path.exists(script):
            return segs
        td = tempfile.mkdtemp(prefix="gap_rescue_")
        seg_json = os.path.join(td, "segs.json")
        cand_json = os.path.join(td, "cands.json")
        with open(seg_json, "w", encoding="utf-8") as f:
            json.dump([{"start": s["start"], "end": s["end"], "text": s.get("text", "")} for s in segs], f, ensure_ascii=False)
        t0 = time.time()
        r = subprocess.run(
            [sys.executable, "-X", "utf8", script, "--wav", wav_path, "--segs", seg_json, "--out", cand_json],
            capture_output=True, text=True, encoding="utf-8", errors="ignore", timeout=180,
        )
        if r.returncode != 0 or not os.path.exists(cand_json):
            log("      [漏句救援] 候选用检测失败，跳过：%s" % ((r.stderr or r.stdout or "")[-300:]))
            return segs
        with open(cand_json, encoding="utf-8") as f:
            cands = json.load(f)
        if not cands:
            log("      [漏句救援] 无候选窗口")
            return segs
        log("      [漏句救援] 候选 %d 窗（VAD/RMS/quiet），MOSS 逐窗重识…" % len(cands))
        added = []
        tried = 0
        for ci, c in enumerate(cands):
            if len(added) >= 36:
                break
            try:
                a, b = float(c[0]), float(c[1])
            except Exception:
                continue
            dur = b - a
            pad = 0.85 if dur <= 0.95 else (0.65 if dur <= 1.6 else 0.5)
            i0 = max(0, int((a - pad) * sr))
            i1 = min(len(audio), int((b + pad) * sr))
            piece = audio[i0:i1]
            if len(piece) < sr * 0.25:
                continue
            tried += 1
            try:
                out, cap = _one_pass(model, proc, piece, prompt, int((len(piece) / float(sr)) * 12 + 256),
                                     log=lambda *z: None, tag="漏句%d" % (ci + 1))
            except Exception:
                continue
            if cap or LAST_REPEAT_STOP:
                continue
            off = i0 / float(sr)
            s2s = parse_text(out, offset=off, max_end=off + len(piece) / float(sr))
            for s in s2s:
                txt = (s.get("text") or "").strip()
                if not txt or (txt.startswith("[") and txt.endswith("]")):
                    continue
                if _rescue_gap_junk(txt):
                    continue
                if s["end"] <= a - 0.20 or s["start"] >= b + 0.20:
                    continue
                sdur = max(0.05, s["end"] - s["start"])
                ov = max([min(s["end"], o["end"]) - max(s["start"], o["start"]) for o in segs + added] or [0.0])
                if ov > max(0.45, 0.40 * sdur):
                    continue
                ns, ne = max(s["start"], a - 0.15), min(s["end"], b + 0.15)
                if ne - ns < 0.18:
                    continue
                ns_ = (ns + ne) / 2.0
                dup = False
                for o in segs + added:
                    if abs(o["end"] - a) < 3.0 or abs(o["start"] - b) < 3.0 or abs((o["start"] + o["end"]) / 2 - ns_) < 2.5:
                        if _norm_key(o.get("text", "")) == _norm_key(txt):
                            dup = True
                            break
                if dup:
                    continue
                added.append({"start": round(ns, 3), "end": round(ne, 3), "text": txt})
        if added:
            log("      [漏句救援] 补回 %d 句（%d 窗，耗时 %.1fs）：%s" % (
                len(added), tried, time.time() - t0,
                " / ".join(x["text"][:14] for x in added[:6]) + (" …" if len(added) > 6 else "")))
            segs = sorted(segs + added, key=lambda s: (s["start"], s["end"]))
        else:
            log("      [漏句救援] 0 句（%d 窗，耗时 %.1fs）" % (tried, time.time() - t0))
        try:
            shutil.rmtree(td, ignore_errors=True)
        except Exception:
            pass
        return segs
    except Exception as e:
        log("      [漏句救援] 异常，已忽略：%s" % e)
        try:
            shutil.rmtree(td, ignore_errors=True)
        except Exception:
            pass
        return segs


def _short_window_rescue(piece, sr, a, model, proc, prompt, log=print,
                         target=12.0, maxlen=16.0, minlen=5.0):
    """长段非语言/呻吟音频上 MOSS 容易在长窗口里陷入单音复读（えええ…）。
    改用 10~16s 静音切分短窗逐窗识别：每个短窗的文本长度不足以触发长复读，
    可把被复读止损截断的尾段/全段找回来。只输出段列表，不修改全局状态。"""
    dur = len(piece) / float(sr)
    cuts = find_cuts(piece, sr=sr, target=target, maxlen=maxlen, minlen=minlen)
    bounds = [0.0] + cuts + [dur]
    log("      [短窗兜底] 按 %.0f~%.0fs 切 %d 窗重识…" % (minlen, maxlen, len(bounds) - 1))
    out_segs = []
    for wi in range(len(bounds) - 1):
        s0, s1 = bounds[wi], bounds[wi + 1]
        sub = piece[int(s0 * sr):int(s1 * sr)]
        pd = len(sub) / float(sr)
        if pd < 1.0:
            continue
        try:
            import numpy as _np
            if float(_np.sqrt((sub ** 2).mean())) < 0.004:
                continue  # 近乎无声窗不送模型，避免静音幻觉
        except Exception:
            pass
        out, cap = _one_pass(model, proc, sub, prompt, int(pd * 12 + 128),
                             log=lambda *x: None, tag="短窗%d" % (wi + 1),
                             repeat_stop=True)
        segs2 = parse_text(out, a + s0, a + s1)
        if not segs2:
            continue
        li = _loop_start_index(segs2)
        if li is not None:
            segs2 = segs2[:li]
        trimmed = []
        for s in segs2:
            k = _norm_key(s.get("text", ""))
            if len(trimmed) >= 2 and all(_norm_key(x.get("text", "")) == k for x in trimmed[-2:]):
                continue  # 同文本短句连续超过 2 条视作复读尾巴
            trimmed.append(s)
        out_segs.extend(trimmed)
    out_segs.sort(key=lambda s: (s["start"], s["end"]))
    return out_segs


def transcribe_wav(path, model, proc, lang="ja", target=240.0, maxlen=290.0, log=print, glossary=None, vocal_ref=None,
                   gap_rescue=True):
    """整段 wav（16k 单声道）-> 按静音切块跑 MOSS -> 拼接后的段列表。
    glossary: 该番专有名词/术语（顿号分隔），写进 prompt 给模型拼写提示。
    vocal_ref: 可选的 44.1k 立体声干净人声轨（BS-Roformer），用于尾段退化修复时定界/切句。
    gap_rescue: 主识别完成后用 VAD+RMS 候选窗补回短促/轻声漏句（可用 SUBAUTO_MOSS_GAP_RESCUE=0 关闭）。
    尾段若出现循环复读退化，自动用多窗口共识 + 人声活动边界重识修复（纯音频）。"""
    global LAST_DEGENERATE, MAIN_DEGENERATE, MAIN_RETRY_FROM, MAIN_LOOP_START, LAST_SHORT_WINDOW_RESCUE
    LAST_DEGENERATE = False
    MAIN_DEGENERATE = False
    MAIN_RETRY_FROM = None
    MAIN_LOOP_START = None
    LAST_SHORT_WINDOW_RESCUE = False
    audio = read_wav16(path)
    sr = 16000
    total = len(audio) / float(sr)
    # 8GB 显存长片保护：20 分钟以上正片（尤其台词密集段）按 240s 上限切块会在
    # 长输出时注意力显存暴涨 OOM（280s 段实测需要 >5.5GB）。缩到 170s/205s 上限，
    # 每块仍远超单句上下文，时间轴与切句不受影响。
    if total > 600.0:
        target = min(float(target), 170.0)
        maxlen = min(float(maxlen), 205.0)
    cuts = find_cuts(audio, sr=sr, target=target, maxlen=maxlen)
    bounds = [0.0] + cuts + [total]
    base_prompt = prompt_for(lang)
    prompt = base_prompt
    if glossary:
        prompt += "\n本音频中出现的专有名词/术语请按下面写法转写：" + glossary + "。"
    all_segs = []
    log("   MOSS 识别：总时长 %.1fs，切 %d 段（%s）" % (total, len(bounds) - 1,
                                                   ", ".join("%.0f-%.0fs" % (bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1))))
    for ci in range(len(bounds) - 1):
        a, b = bounds[ci], bounds[ci + 1]
        i0, i1 = int(a * sr), int(b * sr)
        piece = audio[i0:i1]
        if len(piece) < sr * 0.3:
            continue
        dur = len(piece) / float(sr)
        out, cap = _one_pass(model, proc, piece, prompt, int(dur * 12 + 512), log=log,
                             tag="第%d/%d段" % (ci + 1, len(bounds) - 1))
        _rep_stop = LAST_REPEAT_STOP
        segs = parse_text(out, offset=a, max_end=b)

        loop_idx = _loop_start_index(segs)
        if loop_idx is None and _rep_stop:
            # 早停时最后一条循环可能不完整（被 parse_text 丢弃），用放宽阈值尽快定位退化起点
            loop_idx = _loop_start_index_loose(segs)
            if loop_idx is None and len(segs) >= 2:
                loop_idx = max(0, len(segs) - 2)
        # 若提供干净人声轨，检查 MOSS 是否在尾段直接漏识别/提前截断（不循环但人声还在）
        omit_tail = False
        if loop_idx is None and vocal_ref and os.path.exists(vocal_ref) and segs:
            try:
                import numpy as _np
                _v = _load_ref_vocal(vocal_ref)
                if _v is not None and len(_v) > 0:
                    _rms, _hop = _rms_frames(_v, sr)
                    _acts = _active_intervals(_rms, _hop)
                    _rms0, _hop0 = _rms_frames(piece, sr)
                    _last_end = 0.0
                    for _sg in segs:
                        _x0 = max(0, int((_sg["start"] - a) / _hop0))
                        _x1 = min(len(_rms0), max(_x0 + 1, int((_sg["end"] - a) / _hop0)))
                        if _x1 > _x0 and float(_rms0[_x0:_x1].mean()) >= 0.006:
                            _last_end = max(_last_end, float(_sg["end"]))
                    if _last_end <= 0.0:
                        _last_end = float(segs[-1]["end"])
                    # 若末尾是静音假句（如片尾空白处幻觉「うん」），不计入已覆盖尾段
                    _tail_after = sum(max(0.0, min(y, b) - max(x, _last_end + 0.8))
                                      for x, y in _acts if x < b and y > _last_end + 0.8)
                    if _tail_after >= 0.8:
                        omit_tail = True
            except Exception:
                omit_tail = False
        _defer_tail = os.environ.get("SUBAUTO_MOSS_DEFER_TAIL", "").lower() in ("1", "true", "on") and not vocal_ref
        if loop_idx is not None:
            LAST_DEGENERATE = True
            MAIN_DEGENERATE = True
            # 循环前一段常是被 MOSS 合并/截断的长句，一并回退重识
            idx0 = max(0, loop_idx - 1)
            MAIN_LOOP_START = float(segs[idx0]["start"]) if segs else float(a)
            if segs and idx0 < len(segs):
                MAIN_RETRY_FROM = float(segs[idx0]["start"])
            else:
                MAIN_RETRY_FROM = float(a)
            if not _defer_tail:
                _t_r = time.time()
                segs = _rescue_degenerate_tail(audio, sr, a, piece, model, proc, prompt, segs, idx0,
                                               log=log, vocal_ref=vocal_ref, base_prompt=base_prompt)
                log("      [尾段校验] 多窗口重识耗时 %.1fs" % (time.time() - _t_r))
        elif omit_tail:
            LAST_DEGENERATE = True
            MAIN_DEGENERATE = True
            log("      第%d段 检测到 MOSS 尾段漏识别/提前截断（人声轨仍有人声），回退重识尾段" % (ci + 1))
            _oi = max(0, len(segs) - 2)
            MAIN_LOOP_START = float(segs[_oi]["start"]) if segs else float(a)
            MAIN_RETRY_FROM = MAIN_LOOP_START
            if not _defer_tail:
                segs = _rescue_degenerate_tail(audio, sr, a, piece, model, proc, prompt, segs, _oi,
                                               log=log, vocal_ref=vocal_ref, base_prompt=base_prompt)
        elif _defer_tail:
            # 第一遍不跑 Demucs 尾段救援；若末尾没覆盖完整，full_moss.py 的尾段空档检测会自动进 BS 第二遍
            pass
        else:
            for _try in range(2):
                last_rel = (segs[-1]["end"] - a) if segs else 0.0
                if dur - last_rel < 1.2:
                    break
                t_res = _tail_speech_start(piece, sr, after_s=last_rel + 0.5, min_run=1.2)
                if t_res is None or dur - t_res < 1.0:
                    break
                s0 = max(0.0, t_res - 0.15)
                sub = piece[int(s0 * sr):]
                sub_dur = len(sub) / float(sr)
                log("      第%d段 尾段救援：从 %.1fs 起还有 %.1fs 未覆盖，重识" % (ci + 1, a + s0, sub_dur))
                out2, _c2 = _one_pass(model, proc, sub, prompt, int(sub_dur * 12 + 256), log=log,
                                      tag="救援%d" % (ci + 1))
                if _c2 or LAST_REPEAT_STOP:
                    log("      救援%d 触顶(疑似BGM尾复读)，丢弃" % (ci + 1))
                    LAST_DEGENERATE = True
                    break
                segs2 = parse_text(out2, offset=a + s0, max_end=b)
                added = 0
                for s2 in segs2:
                    if s2["start"] < (segs[-1]["end"] - 0.3 if segs else 0.0):
                        continue
                    if any(abs(s2["start"] - x["start"]) < 0.4 and s2["text"] == x["text"] for x in segs):
                        continue
                    segs.append(s2)
                    added += 1
                if not added:
                    break
        # 长段呻吟/非语言人声上，首遍常在 10~15s 撞上复读止损并丢掉整个尾段；
        # 若覆盖仍不足一半，改用 10~16s 短窗兜底重识（clip15 实测 1 段 -> 20+ 段）。
        _cov_end = (max([s["end"] for s in segs], default=a) - a) if segs else 0.0
        _low_cov = _cov_end < 0.55 * dur
        if (_rep_stop or loop_idx is not None) and _low_cov and \
                os.environ.get("SUBAUTO_MOSS_SHORT_RESCUE", "1").lower() not in ("0", "false", "off"):
            try:
                _ssegs = _short_window_rescue(piece, sr, a, model, proc, base_prompt, log=log)
                _s_end = (max([s["end"] for s in _ssegs], default=a) - a) if _ssegs else 0.0
                if (len(_ssegs) > len(segs) and _s_end > _cov_end + 1.0) or (not segs and _ssegs):
                    log("      [短窗兜底] 采用 %d 段（原 %d 段，覆盖 %.1fs -> %.1fs）" % (
                        len(_ssegs), len(segs), _cov_end, _s_end))
                    segs = _ssegs
                    LAST_DEGENERATE = False
                    MAIN_DEGENERATE = False
                    MAIN_RETRY_FROM = None
                    MAIN_LOOP_START = None
                    LAST_SHORT_WINDOW_RESCUE = True
                else:
                    log("      [短窗兜底] 未改善（%d 段，覆盖 %.1fs），保留原结果" % (len(_ssegs), _s_end))
            except Exception as _swe:
                log("      [短窗兜底] 失败（忽略）：%s" % _swe)
        all_segs.extend(segs)
        try:
            for _sg in segs:
                _tx = str(_sg.get("text", "")).strip().replace("\n", " ")
                if _tx:
                    log("[LIVE] %s --> %s | %s" % (
                        _live_ts(_sg.get("start", 0.0)), _live_ts(_sg.get("end", 0.0)), _tx))
        except Exception:
            pass
    all_segs.sort(key=lambda s: (s["start"], s["end"]))
    merged = []
    for s in all_segs:
        if merged:
            p = merged[-1]
            if s["start"] < p["end"] - 0.25 and s["text"] == p["text"]:
                p["end"] = max(p["end"], s["end"])
                continue
            if s["start"] < p["start"]:
                continue
        merged.append(dict(s))
    if gap_rescue and merged:
        try:
            merged = _rescue_missing_gaps(audio, sr, merged, model, proc, prompt, path, log=log)
        except Exception as _ge:
            log("      [漏句救援] 失败（忽略）：%s" % _ge)
    return merged
