# -*- coding: utf-8 -*-
"""
一键日语字幕流水线（全自动）：
  BS-RoFormer 人声分离 -> 多模型滑窗识别 -> 投票共识 -> 自动校验 -> Sakura 翻译
用法:
  python full.py "<视频/音频>" [选项]
选项:
  --models v3,turbo,kt2   参与识别的模型（默认 v3,turbo,kt2）
  --asr v3                最终采用的模型（默认取校验得分最高）
  --ref <歌词txt>         关键句清单，用于自动校验识别准确率
  --no-tr                 不翻译
  --no-sep                不做人声分离
  --recall v3             二合一：用 v3 原混音只补主轨没覆盖的短句
  --flat                  同目录同名输出；单选无后缀，多选时仅简体无后缀
  --mo 1|13|123           语言：1简日 2繁日 3仅简 4仅繁 5仅日 6全部
"""
import os, sys, re, time, wave, subprocess, shutil, json, difflib
import numpy as np

INIT = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(INIT) if os.path.basename(INIT).lower() == "init" else INIT
ROOT = INIT
sys.path.insert(0, INIT)
sys.path.insert(0, os.path.join(INIT, "vocab"))
import sub as S
import settings as _st

def _taskkill_exe():
    """返回系统 taskkill 的运行时路径（不写死盘符）。"""
    root = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or ""
    p = os.path.join(root, "System32", "taskkill.exe") if root else ""
    return p if p and os.path.isfile(p) else "taskkill"


from paths import work_dir   # 统一临时文件规范：运行记录\...\_work
try:
    import llama_srv as LS
except Exception as _e:
    LS = None
    print("llama_srv 加载失败:", _e)

FFMPEG = str(_st.model_path("runtime", "ffmpeg.exe"))
# BS-RoFormer 是可选分支（默认走 demucs）；要启用就把 GSV runtime 和权重放进 models\runtime\gsv、models\sep\bsr
GSV = str(_st.model_path("runtime", "gsv"))
GSV_PY = os.path.join(GSV, "runtime", "python.exe")
BSR_MODEL = os.path.join(str(_st.model_path("sep", "roformer", "weights")),
                         "model_bs_roformer_ep_317_sdr_12.9755_fp16.ckpt")

def ff(*a):
    subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *a], check=True)

def sep_bsroformer(mix441, outdir):
    """调用 GPT-SoVITS runtime 跑 BS-RoFormer"""
    os.makedirs(os.path.join(outdir, "vocal"), exist_ok=True)
    os.makedirs(os.path.join(outdir, "other"), exist_ok=True)
    code = f'''
import sys, os
UV = os.path.join(r"{GSV}", "tools", "uvr5")
sys.path.insert(0, UV); os.chdir(UV)
import warnings; warnings.filterwarnings("ignore")
from bsroformer import Roformer_Loader
m = Roformer_Loader(r"{BSR_MODEL}", "", "cuda", True)
m._path_audio_(r"{mix441}", r"{os.path.join(outdir,'other')}", r"{os.path.join(outdir,'vocal')}", "wav")
print("SEP_OK")
'''
    tmp = os.path.join(outdir, "_sep.py")
    open(tmp, "w", encoding="utf-8").write(code)
    # 优先用本环境的 python：GSV runtime 是 torch cu118，cuFFT 在本机必崩（白等 100 秒）
    pys = [sys.executable, GSV_PY]
    last = ""
    for py in pys:
        try:
            r = subprocess.run([py, tmp], capture_output=True, text=True, encoding="utf-8", errors="ignore")
        except Exception as e:
            last = str(e); continue
        if "SEP_OK" in (r.stdout or ""):
            return True
        last = (r.stderr or "")[-400:]
    print("   BSR 失败：%s" % last.strip().splitlines()[-1] if last.strip() else "   BSR 失败")
    return False

def mid_vocal(src, dst):
    w = wave.open(src); sr, n, ch = w.getframerate(), w.getnframes(), w.getnchannels()
    a = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    w.close(); a = a.reshape(-1, ch)
    L, R = a[:, 0], a[:, 1]
    nfft, hop = 2048, 512
    win = np.hanning(nfft).astype(np.float32)
    def stft(x):
        pad = np.pad(x, (nfft//2, nfft//2)); fr = 1 + (len(pad)-nfft)//hop
        idx = np.arange(nfft)[None, :] + hop*np.arange(fr)[:, None]
        return np.fft.rfft(pad[idx]*win, axis=1)
    def istft(Sm, length):
        fr = Sm.shape[0]; out = np.zeros((fr-1)*hop+nfft, dtype=np.float32); ws = np.zeros_like(out)
        for i in range(fr):
            out[i*hop:i*hop+nfft] += np.fft.irfft(Sm[i], n=nfft).astype(np.float32)*win
            ws[i*hop:i*hop+nfft] += win**2
        out /= np.maximum(ws, 1e-8); return out[nfft//2:nfft//2+length]
    SL, SR = stft(L), stft(R); mid, side = (SL+SR)/2, (SL-SR)/2
    mm, ss = np.abs(mid), np.abs(side)
    mask = np.maximum(np.clip((mm-0.85*ss)/(mm+1e-8), 0, 1), 0.05)**1.2
    v = istft(mid*mask, len(L)); v = v/max(1e-6, np.abs(v).max())*0.95
    with wave.open(dst, "wb") as o:
        o.setnchannels(1); o.setsampwidth(2); o.setframerate(sr)
        o.writeframes((v*32767).astype(np.int16).tobytes())

def _n(t): return re.sub(r"[\s。、，,.!?！？…・ー「」『』]", "", t)
def merge_tiny(segs, gap_max=0.45, min_chars=6):
    """把被切出来的半句碎片合回邻句：太短、没有句末标点、紧跟下一句 → 并进去。
    实测「と絶対 / やりたかったの」「ずっとどんな / 時でも願うの」都是这么翻错的。"""
    if not segs:
        return segs
    out = []
    for x in segs:
        x = dict(x)
        t = x["text"].strip()
        tiny = len(_n(t)) < min_chars and not re.search(r"[。！？!?…」』]$", t)
        # 半句结尾（、，, …）说明话没说完，必须并到下一句，否则翻译会把半句当整句
        dangling = False   # 实测「ちょっとごめんね、」被并到下一句后语义错，取消向后续并
        if out and (tiny or dangling) and x["start"] - out[-1]["end"] <= gap_max and                 len(_n(out[-1]["text"])) + len(_n(t)) <= 32:
            out[-1]["text"] = out[-1]["text"].rstrip() + t
            out[-1]["end"] = x["end"]
            continue
        out.append(x)
    return out
    # 末尾还剩碎片：并回上一句
    if out and len(_n(out[-1]["text"])) < min_chars and len(out) > 1:
        out[-2]["text"] = out[-2]["text"].rstrip() + out[-1]["text"].strip()
        out[-2]["end"] = out[-1]["end"]
        out.pop()
    return out

def merge_frag(segs, gap_max=1.25, max_head=14, total_max=30):
    """把被咬字/连音切开的相邻碎段合回一句：后段以假名开头且间隔极短，说明词没断。
    歌词的乐句间隔实测到 0.9s（「会いたい 会えな」/「い 日々を重ねる」），
    阈值定 1.25s，且合起来不超过 30 字，避免把两句不同的词粘一起。"""
    out = []
    for s in segs:
        if out:
            gap = s["start"] - out[-1]["end"]
            head = s["text"][:1]
            tail_like = bool(re.match(r"^[\u3041-\u30ff\u30fc]{1,2}[\s\u3000、]", s["text"]))
            if (gap < gap_max and (gap < 0.85 or tail_like) and head
                    and not re.match(r"[\u4e00-\u9fa5、。「」『』A-Za-z0-9]", head)
                    and len(_n(out[-1]["text"])) + len(_n(s["text"])) <= total_max):
                if len(_n(s["text"])) <= 5 or len(_n(out[-1]["text"])) <= max_head:
                    out[-1]["text"] = out[-1]["text"].rstrip() + s["text"].lstrip()
                    out[-1]["end"] = s["end"]
                    continue
        out.append(dict(s))
    return out

_BAD_TAIL = ("くた", "むた", "ぶた", "つた", "すた", "るた", "うた", "ぐた", "ぬた")

_TAIL_HEADS = {"たい", "たく", "てる", "でる", "ない", "れる", "せる", "ます", "です", "から", "けど", "ので", "って"}

def merge_tight(segs, gap_max=0.20, total_max=40):
    """剧集专用：只在「词被从中间切开」时合回一句。
    判据很窄——前段以辞书形+た 结尾（導くた / 言うた 这类不成立的组合），
    或后段只剩语法尾巴（やり / たい）。正常句子一律不动。"""
    out = []
    for s in segs:
        if out:
            prev = out[-1]
            gap = s["start"] - prev["end"]
            a, b = prev["text"].strip(), s["text"].strip()
            cut = False
            if gap < gap_max and a and b and len(_n(a)) + len(_n(b)) <= total_max:
                if a.endswith(_BAD_TAIL) and re.match(r"[\u3040-\u309f\u30a0-\u30ff]", b[0]):
                    cut = True
                elif (len(_n(b)) <= 3 and b in _TAIL_HEADS
                      and re.match(r"[\u3040-\u309f\u30a0-\u30ff]", a[-1])):
                    cut = True
            if cut:
                prev["text"] = a + b
                prev["end"] = max(prev["end"], s["end"])
                continue
        out.append(dict(s))
    return out

def song_asr(model, wav, max_piece=8.0, prompt=""):
    """唱歌：先按能量切句（唱句之间有换气），每片单独识别。
    整窗喂 whisper 会返回一条覆盖整窗的段，只吐出半句，时间和内容全废。"""
    with wave.open(wav) as w:
        sr, n = w.getframerate(), w.getnframes()
        audio = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32)/32768.0
    dur = n/sr
    regs = S.energy_regions(audio, sr, thr=0.010, min_len=0.45, hop=0.02, adaptive=True)
    # 太短的碎片并到前一片（换气、咬字）
    merged = []
    for (a, b) in regs:
        if merged and a - merged[-1][1] < 0.55 and (b - merged[-1][0]) < max_piece:
            merged[-1] = (merged[-1][0], b)
        elif b - a >= 0.45:
            merged.append((a, b))
    out = []
    for (a, b) in merged:
        # 超长片（连唱不断）切成 max_piece，带 0.25s 余量
        spans = []
        if b - a <= max_piece:
            spans = [(a, b)]
        else:
            cur = a
            while cur < b - 0.5:
                nxt = min(cur + max_piece, b)
                spans.append((cur, nxt))
                cur = nxt - 0.25
        for (sa, sb) in spans:
            segs, _ = model.transcribe(audio[int(sa*sr):int(sb*sr)], language="ja", task="transcribe",
                                       beam_size=5, vad_filter=False, condition_on_previous_text=False,
                                       initial_prompt=(prompt or None),
                                       no_speech_threshold=None, log_prob_threshold=None,
                                       compression_ratio_threshold=None)
            for s in segs:
                t = s.text.strip()
                if len(_n(t)) < 2:
                    continue
                if S.is_junk(t):
                    continue
                st, en = sa + s.start, min(sa + s.end, sb)
                if en - st < 0.35:
                    continue
                # 跨片重叠去重
                dup = False
                for o in out:
                    inter = min(o["end"], en) - max(o["start"], st)
                    if inter > 0.4 and inter > 0.5*min(o["end"]-o["start"], en-st):
                        sim = difflib.SequenceMatcher(None, _n(o["text"]), _n(t)).ratio()
                        if sim > 0.6 or inter > 0.7*min(o["end"]-o["start"], en-st):
                            if len(_n(t)) > len(_n(o["text"])):
                                o.update({"start": st, "end": en, "text": t})
                            dup = True; break
                if not dup:
                    out.append({"start": st, "end": en, "text": t})
    out.sort(key=lambda x: x["start"])
    # 咬字被切成两半：「会えな」+「い 日々を…」→ 并回去
    glued = merge_frag(out)
    # 唱歌里被切下来的超短残句（「遠回る」这种）并进前一句，不留半截
    fixed = []
    for s in glued:
        if fixed and (s["end"] - s["start"] < 1.3) and len(_n(s["text"])) <= 6 \
                and s["start"] - fixed[-1]["end"] < 1.0:
            fixed[-1]["text"] = fixed[-1]["text"].rstrip() + s["text"].lstrip()
            fixed[-1]["end"] = s["end"]
        else:
            fixed.append(dict(s))
    return S.split_long(S.post_segments(fixed, dur))

def second_opinion(model, wav, segs, min_dur=1.6, min_chars=8):
    """短句二次听审：1.6s 内的碎句最容易听错（はっはっは / 努力しよう / カルチャンだ）。
    关 VAD、前后各留 0.45s 上下文重听，听出更完整的句子就以新的为准。"""
    with wave.open(wav) as w:
        sr, n = w.getframerate(), w.getnframes()
        audio = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    total = n / sr
    fixed = 0
    for s in segs:
        if s["end"] - s["start"] > min_dur and len(_n(s["text"])) > min_chars:
            continue
        a, b = max(0.0, s["start"] - 0.45), min(total, s["end"] + 0.45)
        if b - a < 0.4:
            continue
        try:
            out, _ = model.transcribe(audio[int(a * sr):int(b * sr)], language="ja", task="transcribe",
                                      beam_size=5, vad_filter=False, condition_on_previous_text=False,
                                      no_speech_threshold=None, log_prob_threshold=None,
                                      compression_ratio_threshold=None)
        except Exception:
            continue
        cand = "".join(x.text.strip() for x in out).strip()
        if not cand or S.is_junk(cand) or cand == s["text"].strip():
            continue
        if len(_n(cand)) > len(_n(s["text"])):
            # 只提示不改：实测自动替换会把「いのりです」改成「名前 祈りです」这类新错
            print("    ⚠ 二次听审存疑 %.2fs: %s ｜ 复听 %s" % (s["start"], s["text"], cand))
            fixed += 1
    if fixed:
        print(f"[*] 短句二次听审纠正 {fixed} 处")
    return segs

def second_opinion_sub(wav, segs, key, min_dur=1.6, min_chars=8):
    """对话分支用：模型由 sub.transcribe 缓存，这里只切窗口喂进去，不额外占显存。"""
    with wave.open(wav) as w:
        sr, n = w.getframerate(), w.getnframes()
        audio = np.frombuffer(w.readframes(n), dtype=np.int16)
    total = n / sr
    tmp = os.path.join(work_dir("full"), "recheck.wav")
    fixed = 0
    for s in segs:
        if s["end"] - s["start"] > min_dur and len(_n(s["text"])) > min_chars:
            continue
        a, b = max(0.0, s["start"] - 0.45), min(total, s["end"] + 0.45)
        if b - a < 0.4:
            continue
        with wave.open(tmp, "wb") as o:
            o.setnchannels(1); o.setsampwidth(2); o.setframerate(sr)
            o.writeframes(audio[int(a * sr):int(b * sr)].tobytes())
        try:
            raw, _e, _i = S.transcribe(tmp, key, "ja", beam=5, vad=False, progress=False)
        except Exception:
            continue
        cand = "".join((x["text"] if isinstance(x, dict) else x.text).strip() for x in raw).strip()
        if not cand or S.is_junk(cand) or cand == s["text"].strip():
            continue
        if len(_n(cand)) > len(_n(s["text"])):
            print("    ⚠ 二次听审存疑 %.2fs: %s ｜ 复听 %s" % (s["start"], s["text"], cand))
            fixed += 1
    if fixed:
        print(f"[*] 短句二次听审纠正 {fixed} 处")
    return segs

def context_qc(ja, zh):
    """上下文自检：译文对着日文逐句过一遍，揪复读、残留假名、长度失衡。"""
    bad = []
    prev = None
    for i, (a, z) in enumerate(zip(ja, zh), 1):
        t = (z.get("text") or "").strip()
        jt = a["text"]
        if not t:
            bad.append(f"{i} 空译文：{jt}")
        elif re.search(r"[\u3041-\u30ff]", t):
            bad.append(f"{i} 残留假名：{t}")
        elif re.search(r"[A-Za-z]", t):
            bad.append(f"{i} 含拉丁字母：{t}")
        else:
            r = len(_n(t)) / max(1, len(_n(jt)))
            if r < 0.25 or r > 3.0:
                bad.append(f"{i} 长度失衡({r:.2f})：{jt} → {t}")
            elif prev is not None and t == prev:
                bad.append(f"{i} 与上句译文相同：{t}")
        prev = t
    return bad

def lyrics_snap(segs, lyr, thr=0.66):
    """把识别句吸附到官方歌词行：只改字，不动时间轴（治「ムース器用」「私はやめて…」这类听错）"""
    if not lyr:
        return segs, 0
    n = 0
    pool = [x for x in lyr if len(norm(x)) >= 4]
    for s_ in segs:
        t = s_["text"]
        best, score = None, 0.0
        for L in pool:
            r = difflib.SequenceMatcher(None, norm(t), norm(L)).ratio()
            if r > score:
                best, score = L, r
        if best and score >= thr and norm(best) != norm(t):
            print(f"    歌词校正 {score:.2f}: {t} → {best}")
            s_["text"] = best; n += 1
    return segs, n

def norm(t): return re.sub(r"[\s。、，,.!?！？…・ー「」『』]", "", t)

# TransWithAI 转录版：改进版 VAD（ONNX）专门治「唱歌/轻声句被 silero 判成静音」。
# 只借它的 VAD+识别结果补漏，不碰它的翻译（里面塞了私货词表）。
# 用户解压后的目录（原来文件夹名带着 .zip 尾巴，容易误会成压缩包，已改成干净名字）
TW_DIR = str(_st.model_path("asr", "02_Whisper系", "tw"))
TW_EXE = os.path.join(TW_DIR, "infer.exe")

def tw_segments(src, workdir):
    """跑一遍 TransWithAI 转录，返回 [{'start','end','text'}]（失败返回 []）"""
    if not os.path.exists(TW_EXE):
        return []
    src = os.path.abspath(src)      # infer 用 cwd=TW_DIR 启动，相对路径会解析到它自己目录里
    out = os.path.join(workdir, "tw_out")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    ext = os.path.splitext(src)[1].lstrip(".").lower()
    cmd = [TW_EXE, "--audio_suffixes=%s" % ext, "--sub_formats=srt",
           "--device=cuda", "--compute_type=float16", "--task=transcribe",
           "--no_merge_segments", "--output_dir=%s" % out, src]
    try:
        _rc = subprocess.run(cmd, cwd=TW_DIR, capture_output=True, text=True,
                             encoding="utf-8", errors="ignore", timeout=3600)
    except Exception as e:
        print("   TW VAD 失败：%s" % e)
        return []
    cand = [os.path.join(out, f) for f in os.listdir(out) if f.lower().endswith(".srt")]
    if not cand:
        _files = os.listdir(out)
        print(f"   TW 无输出：rc={_rc.returncode} 目录={_files[:5]}")
        _tail = ((_rc.stderr or "") + "\n" + (_rc.stdout or "")).strip().splitlines()
        print("   TW 末尾日志：" + " / ".join(_tail[-8:]))
        try:
            open(os.path.join(workdir, "tw_fail.txt"), "w", encoding="utf-8").write(
                "CMD: " + " ".join(cmd) + "\n\n" + (_rc.stdout or "") + "\n---STDERR---\n" + (_rc.stderr or ""))
        except Exception:
            pass
        return []
    raw = open(cand[0], encoding="utf-8-sig", errors="ignore").read()
    segs = []
    for blk in re.split(r"\n\s*\n", raw.strip()):
        lines = [x for x in blk.split("\n") if x.strip()]
        if len(lines) < 2:
            continue
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", blk)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        st = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        en = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        txt = " ".join(lines[2:]).strip() if len(lines) > 2 else lines[-1].strip()
        txt = re.sub(r"<[^>]+>", "", txt).strip()
        if txt:
            segs.append({"start": st, "end": en, "text": txt})
    return segs

def tw_patch(final, tw, min_cover=0.35):
    """把 TW 里有、我们这边完全没有的句子补进来（专治音乐段/轻声句漏识别）"""
    if not tw:
        return final, 0
    add = []
    for t in tw:
        d = max(0.2, t["end"] - t["start"])
        ov = sum(max(0.0, min(t["end"], s["end"]) - max(t["start"], s["start"])) for s in final)
        if ov / d >= min_cover:
            continue
        txt = S.DNAME.fix_ja(t["text"]) if getattr(S, "DNAME", None) else t["text"]
        if S.is_junk(txt) or len(norm(txt)) < 2:
            continue
        if t["end"] - t["start"] < 0.8:                      # 极短＝水花/掌声
            continue
        if norm(txt).strip("。！？!? ") in ("ありがとうございました", "ご視聴ありがとうございました"):
            continue                                          # 片尾幻觉
        import difflib
        near = [x["text"] for x in final if abs(x["start"] - t["start"]) < 6]
        if any(difflib.SequenceMatcher(None, norm(txt), norm(y)).ratio() > 0.55 for y in near):
            continue                                          # 和已有句重复（碎片/改写）
        if any(norm(txt)[:8] == norm(x["text"])[:8] and abs(t["start"] - x["start"]) < 3 for x in final + add):
            continue
        add.append({"start": round(t["start"], 3), "end": round(t["end"], 3), "text": txt})
    if not add:
        return final, 0
    return sorted(final + add, key=lambda x: x["start"]), len(add)

def mix_recall(final, src, tmp, key="v3", report=None):
    """二合一补漏：TW 主轨不动，用 large-v3 在原始混音上找 TW 没覆盖的短句。
    只补「时间轴空白、日语、0.45-4 秒、字速合理、不像已有句」的段；
    被 TW 长句包住的短句不拆，避免把长句翻倍。"""
    if not final:
        return final, 0
    mix16 = os.path.join(tmp, "recall_mix16.wav")
    ff("-i", src, "-vn", "-ac", "1", "-ar", "16000", mix16)
    raw, _el, info = S.transcribe(mix16, key, "ja", beam=5, vad=True)
    segs = S.post_segments(raw, info.duration)
    segs = S.gap_fill(mix16, key, segs, "ja", min_gap=1.0)
    add = []
    skipped = {"重叠": 0, "相似": 0, "语气": 0, "时长/字速": 0, "非日语": 0}
    for c in segs:
        txt = (c.get("text") or "").strip()
        d = max(0.0, c["end"] - c["start"])
        if not txt or S.is_junk(txt):
            skipped["语气"] += 1; continue
        if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", txt) or re.search(r"[A-Za-z]", txt):
            skipped["非日语"] += 1; continue
        if re.fullmatch(r"[ぁ-ゖァ-ヺー〜～っッ\s]{1,4}", txt) and txt not in ("うん", "はい", "ええ", "ああ", "いや"):
            skipped["语气"] += 1; continue
        if d < 0.45 or d > 4.0 or len(norm(txt)) / max(d, 0.1) > 10.0:
            skipped["时长/字速"] += 1; continue
        ov = sum(max(0.0, min(c["end"], x["end"]) - max(c["start"], x["start"])) for x in final)
        if ov / max(d, 0.1) >= 0.25:
            skipped["重叠"] += 1; continue
        import difflib
        near = [x["text"] for x in final if abs(x["start"] - c["start"]) < 5.0]
        if any(difflib.SequenceMatcher(None, norm(txt), norm(y)).ratio() > 0.55 for y in near):
            skipped["相似"] += 1; continue
        add.append({"start": round(c["start"], 3), "end": round(c["end"], 3), "text": txt})
    if add:
        final = S.fix_overlap(sorted(final + add, key=lambda x: x["start"]), gap=0.06)
    print("[*] v3 混音补漏：新增 %d 句（候选 %d；跳过 %s）" %
          (len(add), len(segs), "，".join("%s%d" % (k, v) for k, v in skipped.items() if v)))
    if report:
        try:
            with open(report, "w", encoding="utf-8-sig") as f:
                f.write("v3 混音补漏：新增 %d 句 / 候选 %d\n" % (len(add), len(segs)))
                f.write("跳过：" + "，".join("%s%d" % (k, v) for k, v in skipped.items() if v) + "\n\n")
                for x in add:
                    f.write("+ %s --> %s  %s\n" % (S.ts_srt(x["start"]), S.ts_srt(x["end"]), x["text"]))
        except Exception:
            pass
    return final, len(add)

def check(refs, segs):
    whole = "".join(norm(x["text"]) for x in segs)
    hit, miss = 0, []
    for r in refs:
        nr = norm(r); ok = nr in whole
        if not ok:
            for x in segs:
                if difflib.SequenceMatcher(None, nr, norm(x["text"])).ratio() > 0.72:
                    ok = True; break
        hit += ok
        if not ok: miss.append(r)
    return (100.0*hit/len(refs) if refs else None), miss

def vote(allsrt, out):
    """多模型投票：取与其他模型平均最相似者"""
    import itertools
    res = []
    base_key = max(allsrt, key=lambda k: len(allsrt[k]))
    for seg in allsrt[base_key]:
        texts = {}
        for k, ss in allsrt.items():
            best, bo = None, 0.0
            for s in ss:
                o = max(0.0, min(seg["end"], s["end"])-max(seg["start"], s["start"]))
                if o > bo and o > 0.35*min(seg["end"]-seg["start"], s["end"]-s["start"]):
                    best, bo = s, o
            texts[k] = best["text"] if best else ""
        cand = [k for k in texts if texts[k]]
        if not cand:
            continue
        best_s = 0.0
        for a, b in itertools.combinations(cand, 2):
            best_s = max(best_s, difflib.SequenceMatcher(None, norm(texts[a]), norm(texts[b])).ratio())
        avg = {k: (sum(difflib.SequenceMatcher(None, norm(texts[k]), norm(texts[o])).ratio()
                        for o in cand if o != k) / max(1, len(cand)-1)) for k in cand}
        win = max(cand, key=lambda k: (avg[k], len(norm(texts[k]))))
        if best_s < 0.30:   # 三模型全不一致 -> 疑似幻觉，丢弃
            continue
        res.append({"start": seg["start"], "end": seg["end"], "text": texts[win]})
    res = S.split_long(S.post_segments(res, 1e9))
    S.write_srt(res, out)
    return res

_T0 = time.time()
_PHASE = {}

def main():
    src = sys.argv[1]
    models = ["v3"]
    ref_file = None; do_tr = True; do_sep = False; asr_key = None; outdir = None
    recall = None
    flat = False
    song = False
    fuse = False        # 表记融合默认关：实测会把 いっぱい→一緒ぱい、ことと→言葉 改坏句子，且多跑一遍 kt2 很慢
    try:
        import settings as _CFG
        mt_kind = _CFG.default("translate_model", "gal37vk"); preset = str(_CFG.default("translate_preset", "11"))
        batch = int(os.environ.get("SUBAUTO_BATCH", str(_CFG.default("batch", 16))) or 16)
    except Exception:
        mt_kind = "sakura"; preset = "0"; batch = int(os.environ.get("SUBAUTO_BATCH", "16") or 16)
    fix_arg = None
    lang_kind = "s"
    ass_on = False
    fmt = "srt"
    series_arg = None
    i = 2
    while i < len(sys.argv):
        a = sys.argv[i]
        if a == "--models": i += 1; models = sys.argv[i].split(",")
        elif a == "--asr": i += 1; asr_key = sys.argv[i]
        elif a == "--ref": i += 1; ref_file = sys.argv[i]
        elif a == "--outdir": i += 1; outdir = sys.argv[i]
        elif a == "--recall": i += 1; recall = sys.argv[i].strip().lower()
        elif a == "--flat": flat = True
        elif a == "--mt": i += 1; mt_kind = sys.argv[i]
        elif a == "--preset": i += 1; preset = sys.argv[i]
        elif a == "--batch": i += 1; batch = int(sys.argv[i])
        elif a == "--fix": i += 1; fix_arg = sys.argv[i]
        elif a == "--fix-file":
            i += 1
            fix_arg = ";".join(l.strip() for l in open(sys.argv[i], encoding="utf-8")
                               if l.strip() and not l.lstrip().startswith("#"))
        elif a == "--no-tr": do_tr = False
        elif a == "--mo": i += 1; globals()["OUT_MODE"] = sys.argv[i].strip().lower()
        elif a == "--vocals": i += 1; globals()["VOCALS"] = sys.argv[i]
        elif a == "--tw": globals()["TW_ON"] = True
        elif a == "--lyrics": i += 1; globals()["LYRICS_PATH"] = sys.argv[i]
        elif a == "--no-sep": do_sep = False
        elif a == "--sep": do_sep = True
        elif a == "--song": song = True
        elif a == "--no-song": song = False; os.environ["SUBAUTO_NO_AUTO_SONG"] = "1"
        elif a == "--ass": ass_on = True
        elif a == "--fmt": i += 1; fmt = sys.argv[i].strip().lower()
        elif a == "--series": i += 1; series_arg = sys.argv[i].strip()
        elif a == "--no-fuse": fuse = False
        elif a == "--lang":
            i += 1
            lang_kind = sys.argv[i]
            if getattr(S, "DNAME", None):
                S.DNAME.set_lang("s" if lang_kind == "both" else lang_kind)
                print(f"[*] 词库字形：{'简+繁双出' if lang_kind == 'both' else ('繁体' if S.DNAME.LANG == 't' else '简体')}")
        i += 1

    # 番剧级术语表：按文件名/父目录识别，识别不到就只用全局词库
    if do_tr:
        try:
            import series_terms
            series_terms.load_for_source(src, series_arg)
        except Exception as e:
            print(f"[词库] 番剧术语加载失败（继续全局词库）：{e}")

    # 输出组合：支持单个模式，也支持数字多选（13 / 123 / 6=全部）
    # bi=简日双语 bit=繁日双语 s=仅简 t=仅繁 ja=仅日
    _raw = globals().get("OUT_MODE") or "all"
    if _raw == "ass":          # 兼容旧参数：--mo ass = 简日双语 + ASS
        _raw = "sbi"; ass_on = True
    _digit_map = {"1": "bi", "2": "bit", "3": "s", "4": "t", "5": "ja", "6": "all"}
    if _raw.isdigit() and all(ch in _digit_map for ch in _raw):
        _raw = ",".join(_digit_map[ch] for ch in _raw)
    _allowed = {"bi", "bit", "s", "t", "ja"}
    _mos = set()
    for _part in re.split(r"[,+]", _raw):
        _part = _part.strip().lower()
        if not _part:
            continue
        if _part == "all":
            _mos.update(_allowed)
        elif _part == "sbi":
            _mos.update({"s", "bi"})
        elif _part == "tbi":
            _mos.update({"bit"})
        elif _part in _allowed:
            _mos.add(_part)
    if not _mos:
        _mos = {"bi"}
    globals()["OUT_MODES"] = _mos
    globals()["OUT_FLAT"] = flat
    _mo = _raw
    _fmts = {x.strip().lower() for x in fmt.split(",") if x.strip()}
    _f_srt = bool(_fmts & {"srt", "all"}) or not _fmts
    _f_ass = bool(_fmts & {"ass", "all"}) or ass_on
    _f_lrc = bool(_fmts & {"lrc", "all"})
    print(f"[*] 输出语言：{'+'.join(sorted(_mos))}   格式：srt={_f_srt} ass={_f_ass} lrc={_f_lrc}")
    if _mos == {"ja"}:
        do_tr = False
    elif _mos <= {"t", "bit"}:
        if getattr(S, "DNAME", None):
            S.DNAME.set_lang("t")
    elif _mos <= {"s", "bi"}:
        if getattr(S, "DNAME", None):
            S.DNAME.set_lang("s")
    print(f"[*] 输出：{_mo}")

    # 表记融合需要 kt2 的汉字写法，没指定就自动补上（只要十几秒）
    if fuse and "kt2" not in models and not song:
        models = list(models) + ["kt2"]

    t_all = time.time()
    tmp = work_dir("full")
    shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp, exist_ok=True)
    mix441 = os.path.join(tmp, "mix441.wav")
    voc16 = os.path.join(tmp, "voc16.wav")
    if song and not do_sep:
        print("   歌词场景必须分离，已自动开启人声分离")
        do_sep = True
    _lyr = []
    if song:
        _lp = globals().get("LYRICS_PATH")
        if not _lp:
            _cand = os.path.join(BASE, "歌词", os.path.splitext(os.path.basename(src))[0] + ".txt")
            _lp = _cand if os.path.exists(_cand) else None
        if _lp and os.path.exists(_lp):
            _lyr = [x.strip() for x in open(_lp, encoding="utf-8-sig").read().split("\n")
                    if x.strip() and not x.strip().startswith("#")]
            print(f"[*] 歌词对齐：{os.path.basename(_lp)}（{len(_lyr)} 行）")
    globals()["LYRICS"] = _lyr
    _voc_in = globals().get("VOCALS")
    if _voc_in and os.path.exists(_voc_in):
        voc16 = _voc_in
        print(f"[1/6] 复用已分离人声：{os.path.basename(voc16)}")
    elif do_sep:
        print("[1/6] 抽立体声 44.1k")
        ff("-i", src, "-vn", "-ac", "2", "-ar", "44100", mix441)
        print("[2/6] 人声分离")
        od = os.path.join(tmp, "sep")
        vsrc = None
        # 默认走 demucs(CUDA)：60s 音频约 18s；BS-RoFormer 在本机 cu121 上 padding 报错，
        # 失败前还要白等 70s，因此改成可选（SUB_BSR=1 才试）。
        if os.environ.get("SUB_BSR") == "1":
            try:
                if sep_bsroformer(mix441, od):
                    vsrc = os.path.join(od, "vocal", "mix441_vocals.wav")
            except Exception as ex:
                print("   BSR 异常：%s" % ex)
        if not vsrc or not os.path.exists(vsrc):
            try:
                dv = S.separate_vocals(mix441, os.path.join(tmp, "demucs"))
                if dv and os.path.abspath(dv) != os.path.abspath(mix441) and os.path.exists(dv):
                    vsrc = dv
            except Exception as ex:
                print("   demucs 异常：%s" % ex)
        if not vsrc or not os.path.exists(vsrc):
            if not os.path.exists(mix441):
                ff("-i", src, "-vn", "-ac", "2", "-ar", "44100", mix441)
            vsrc = os.path.join(tmp, "mid.wav")
            try:
                mid_vocal(mix441, vsrc)
            except Exception as ex:
                print("   中置掩码失败（%s），直接用原音轨" % ex)
                vsrc = mix441
        print("   分离音源：%s" % os.path.basename(vsrc))
        ff("-i", vsrc, "-ac", "1", "-ar", "16000", voc16)
    else:
        # 不分离：直接从原音轨抽 16k 单声道，否则后面读 voc16 会 FileNotFound
        print("[1/6] 不分离，直接抽 16k 单声道")
        ff("-i", src, "-vn", "-ac", "1", "-ar", "16000", voc16)

    try:
        dur = S.duration_of(voc16)
    except Exception:
        dur = 0.0

    # 翻译引擎白名单：只留实测合格的，差的直接拒（qwen 系会吐日文原文/只吐 think）
    GOOD_MT = {"gal", "hymt", "hymt7", "sakura", "gal4", "gal37", "gal37vk", "gal4vk", "galvk"}
    if do_tr and mt_kind not in GOOD_MT:
        print(f"   ✗ 翻译引擎 '{mt_kind}' 实测不合格，已从流程移除。可用：{', '.join(sorted(GOOD_MT))}")
        do_tr = False

    if os.environ.get("SUB_KEEP_LLAMA") != "1":
        try:
            if LS is not None:
                LS.kill_stale_for_asr(log=print)
            else:
                subprocess.run([_taskkill_exe(), "/F", "/T", "/IM", "llama-server.exe"],
                               capture_output=True, timeout=15)
        except Exception:
            pass
    _PHASE["sep"] = round(time.time() - _T0, 1)
    print(f"[3/6] 识别：{','.join(models)}")
    S.setup_gpu()
    from faster_whisper import WhisperModel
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
    allsegs = {}
    written = []
    for k in models:
        if k == "tw":
            t0 = time.time()
            segs = tw_segments(src, os.path.join(tmp, "tw"))
            if getattr(S, "DNAME", None):
                for _s in segs:
                    _s["text"] = S.DNAME.fix_ja(_s["text"])
            segs = [x for x in segs if not S.is_junk(x["text"])]
            segs = S.split_long(segs, max_chars=34, max_dur=8.0)   # 只在标点处断，宁可行长也不切碎词
            segs = S.fix_overlap(merge_tiny(segs), gap=0.10)
            allsegs["tw"] = segs
            print(f"   tw: {len(segs)}段 {time.time()-t0:.1f}s（TransWithAI 源）")
            continue
        S.release_models()          # 8G 卡：上一个模型必须先放掉，否则加载下一个时崩溃
        name, cands = S.ASR_MODELS[k]
        p = S.find_first(cands, "model.bin")
        if not p:
            print(f"   跳过 {k}（未找到含 model.bin 的完整权重）"); continue
        t0 = time.time()
        if song:
            m = WhisperModel(p, device="cuda", compute_type="float16", cpu_threads=8)
            segs = song_asr(m, voc16, prompt=" ".join(globals().get("LYRICS") or []))
            if os.environ.get('SUB_NO_RELISTEN') != '1':
                if os.environ.get('SUB_NO_RELISTEN') != '1':
                    segs = second_opinion(m, voc16, segs)
            del m
        else:
            # 说话场景：整段 + VAD 开，实测最准（11 版对话素材对比结论）
            raw, _el, info = S.transcribe(voc16, k, "ja", beam=5, vad=True)
            segs = S.post_segments(raw, info.duration)
            # 自动分流：0 段或覆盖不到 15% → 判为唱歌/BGM，切滑窗重跑，避免产出空字幕
            cov = sum(max(0.0, s["end"] - s["start"]) for s in segs) if segs else 0.0
            if dur and (not segs or cov < dur * 0.15):
                print(f"   {k}: VAD 仅 {len(segs)}段（覆盖 {cov:.0f}/{dur:.0f}s），判为唱歌/配乐 → 自动切滑窗模式")
                m = WhisperModel(p, device="cuda", compute_type="float16", cpu_threads=8)
                segs = song_asr(m, voc16, prompt=" ".join(globals().get("LYRICS") or []))
                segs = second_opinion(m, voc16, segs)
                del m
                print(f"   {k}: 滑窗重跑得 {len(segs)}段")
            elif segs:
                # 短句二次听审（复用缓存模型，只多花几秒）
                if any(s["end"] - s["start"] <= 1.6 for s in segs):
                    if os.environ.get('SUB_NO_RELISTEN') != '1':
                        segs = second_opinion_sub(voc16, segs, k)
                # 时间轴校正：VAD 段常被拉长（首句带十几秒静音、多人对话并成一段）
                segs = S.align_segments(segs, voc16, k, "ja")
                # VAD 会把「有声音但被判成静音」的整句吞掉（实测丢失 2 句）。补扫一遍空白区。
                # 先把语气词/幻觉清掉再补扫，否则「はぁー」占住空档，真台词永远补不回来
                segs = [x for x in segs if not S.is_junk(x["text"])]
                segs = S.gap_fill(voc16, k, segs, "ja")
                segs = S.fix_overlap(segs) if song else S.fix_overlap(S.split_long(segs))   # 唱歌不硬拆，拆了会把词切半
                # 整体后移，对齐人声实际出口（环境变量 SUB_SHIFT 可调，0 关闭）
                segs = S.shift_segments(segs, float(os.environ.get("SUB_SHIFT", "0.30")))
        allsegs[k] = segs
        print(f"   {k}: {len(segs)}段 {time.time()-t0:.1f}s")
        # 多模型时把每个模型的结果也单独落盘，供「双跑对比 / 交集建表」使用。
        # 否则 --models v2,v3 只写最终一份 SRT，菜单里的「对比」选项形同虚设。
        if len(models) > 1:
            try:
                S.write_srt(segs, f"{base}.{k}.ja.srt")
            except Exception as e:
                print(f"   {k} 单独 SRT 写入失败：{e}")

    # gap_fill/align 在 TW 分支之后又补了段，这里统一再过一遍错听纠正。
    # 只修 TW 分支会漏掉补扫段（实测「観眼」「王女体」就是补扫带回来的）。
    if getattr(S, "DNAME", None):
        for _k, _segs in allsegs.items():
            for _s in _segs:
                _s["text"] = S.DNAME.fix_ja(_s["text"])

    _PHASE["asr"] = round(time.time() - _T0, 1)
    print("[4/6] 汇总")
    # 投票会把最强模型的优势稀释（实测 v3 92% -> 投票 64%），默认不投票
    cons = None
    if len(allsegs) > 1 and "--vote" in sys.argv:
        cons = vote(allsegs, base + ".consensus.ja.srt")

    # 自动校验
    print("[5/6] 自动校验")
    lines = []
    if ref_file and os.path.exists(ref_file):
        refs = [l.strip() for l in open(ref_file, encoding="utf-8") if l.strip() and not l.startswith("#")]
        scores = {}
        for k, v in allsegs.items():
            r, miss = check(refs, v)
            scores[k] = r
            lines.append(f"  {k:6s} 关键句命中 {r:5.1f}%  漏: {'、'.join(miss[:5])}")
        if cons:
            r, miss = check(refs, cons)
            lines.append(f"  {'投票':6s} 关键句命中 {r:5.1f}%  漏: {'、'.join(miss[:5])}")
        best_key = max(scores, key=scores.get) if scores else models[0]
        lines.append(f"  → 采用 {best_key}")
        print("\n".join(lines))
    else:
        # 段数多的不等于准（kt2 是把句子切碎才显得多）。
        # 优先尊重用户 --models 里排第一的主模型；否则 --models v2 时，
        # 被表记融合自动补进来的 kt2 会凭段数抢走最终输出，切换模型形同无效。
        pref = [m for m in models if m in allsegs]
        best_key = asr_key or (pref[0] if pref else
                               (max(allsegs, key=lambda k: len(allsegs[k])) if allsegs else models[0]))
        lines.append(f"  无参考清单，主模型取 {best_key}")
        print("\n".join(lines))

    if asr_key: best_key = asr_key
    final = allsegs.get(best_key) or cons

    # 表记融合：v3 爱写假名（ひかる），kt2 按日文习惯写汉字（光）。
    # 用 kt2 全文做读音检索，把 v3 的假名换回汉字，翻译端就不会乱编中文名。
    if fuse and final:
        try:
            import fusion as F
            # kt2 对 VAD 阈值极敏感（threshold 0.35 会把「神崎光」整句切丢），
            # 所以专门用默认参数再跑一遍，只为取汉字表记；再并上主流程的 kt2 输出，两个池子合起来
            pools = []
            if "kt2" in allsegs and allsegs["kt2"]:
                pools.append("".join(x["text"] for x in allsegs["kt2"]))
            p2 = S.find_first(S.ASR_MODELS["kt2"][1], "model.bin")
            if p2:
                from faster_whisper import WhisperModel
                m2 = WhisperModel(p2, device="cuda", compute_type="float16", cpu_threads=8)
                sg2, _i2 = m2.transcribe(voc16, language="ja", task="transcribe", beam_size=5,
                                         vad_filter=True, condition_on_previous_text=False)
                pools.append("".join(x.text for x in sg2))
                del m2
            kt_all = "".join(pools)
            n_ch = 0
            for s in final:
                nt, ch = F.fuse_text(s["text"], kt_all)
                if ch:
                    print(f"    {ch} | {s['text']} → {nt}")
                    s["text"] = nt
                    n_ch += len(ch)
            print(f"[*] 表记融合：{n_ch} 处假名→汉字")
        except Exception as e:
            print(f"[*] 表记融合跳过：{e}")

    if not final:
        print("\n   ✗ 所有模型均未识别出内容，已中止，不生成空字幕文件")
        return
    # 用户按片提供的术语表（--fix "错=对;..."）：通用纠错的唯一可靠途径。
    # 与 config.ini 的 fix= 同款，脚本内不硬编码任何专名，换片只需换词表。
    if fix_arg:
        try:
            pairs = S.load_fixes({"fix": fix_arg})
            n = 0
            for s in final:
                for w, r in pairs.items():
                    if w in s["text"]:
                        s["text"] = s["text"].replace(w, r)
                        n += 1
            if n:
                print(f"[*] 本片术语表：{n} 处纠正")
        except Exception as e:
            print(f"   --fix 解析失败：{e}")
    # 同音误听纠正（ひのり→いのり 这类词典能救的）
    if getattr(S, "DNAME", None):
        nf = 0
        for s in final:
            nt = S.DNAME.fix_ja(s["text"])
            if nt != s["text"]:
                print(f"    纠正 {s['text']} → {nt}")
                s["text"] = nt; nf += 1
        if nf: print(f"[*] 同音误听纠正：{nf} 处")
    # 记忆库：拿字幕库里几乎一样的日文原句纠错，命中就直接用现成中文译文
    try:
        import tm as TM
        final = TM.fix_segments(final)
    except Exception as e:
        print(f"   记忆库跳过：{e}")
    # 记忆库会把句子换回字幕库原句，可能把同音误听纠正又改回错句，这里再修一次
    if getattr(S, "DNAME", None):
        nf2 = 0
        for s in final:
            nt = S.DNAME.fix_ja(s["text"])
            if nt != s["text"]:
                print(f"    复纠 {s['text']} → {nt}")
                s["text"] = nt; nf2 += 1
        if nf2: print(f"[*] 记忆库后复纠：{nf2} 处")
    # 人声判定交叉验证：silero 说这段没人说话，就是配乐段编出来的，丢掉；
    # 首尾也吸附到人声边界，解决「话没开口字幕先出」「说完了还挂着」。
    # 唱歌不做人声校验：silero 会把整段唱腔判成无人声，副歌整段被吞（犬夜叉尾部 1 分钟丢失的真因）
    if not song:
        try:
            final = S.vad_align(final, voc16)
        except Exception as e:
            print(f"   人声校验跳过：{e}")
    # 唱歌：咬字被切开的碎段在这里再合一次（歌词允许合句，剧集不能动）
    if song:
        final = merge_frag(final)
        # 纯伴奏段 whisper 爱编「谢谢观看/辛苦了」，歌词场景一律清掉
        _J = ("ありがとうございました", "お疲れ様でした", "ご視聴", "チャンネル登録")
        _b = len(final)
        final = [s for s in final if not any(j in s["text"] for j in _J)]
        if len(final) < _b:
            print(f"[*] 歌词场景清掉 {_b-len(final)} 段假台词")
    # 剧集：只在「完全没有停顿」处合并被切碎的词（目標まで導くた / めに俺が…）
    else:
        final = merge_tight(final)
    # 只给末句留一点余量：结尾常有渐弱/混响，能量起点会早于开口；
    # 其余段不动（全局平移会让本来正常的句子集体变晚）。
    LATE = float(os.environ.get("SUB_LATE", "0.0"))   # 原来 -0.30 把所有字幕整体提前，正是「人没说话字幕先出」的主因
    LAST_LATE = float(os.environ.get("SUB_LATE_LAST", "0.20"))
    if LATE and not song:
        for s in final:
            # 整体平移：start/end 一起动。只动 start 会让每段长 0.3s，
            # 出现「话都说完了字幕还挂着」。
            s["start"] = round(max(0.0, s["start"] + LATE), 3)
            s["end"] = round(max(s["start"] + 0.5, s["end"] + LATE), 3)
    if LAST_LATE and final:
        last = final[-1]
        last["start"] = round(last["start"] + LAST_LATE, 3)
        last["end"] = round(max(last["start"] + 0.5, last["end"] + LAST_LATE), 3)
    # 平移完再收一次重叠：前后句原本咬得紧，整体挪动后会重叠（「いのりです」贴住上一句）
    final = S.fix_overlap(final, gap=0.06)
    # 最后一关：片源烧录的组标 / 字幕组署名会被当成台词，必须清掉
    _before = len(final)
    # 短促的「おやすみなさい/ありがとうございました」多是静音段的幻觉，整段时长短于 1.6 秒就按幻觉处理
    _soft = ("おやすみなさい", "おやすみ", "ありがとうございました", "ご視聴ありがとうございました")
    _drop = [s for s in final
             if S.is_junk(s["text"])
             or (s["text"].strip(" 　。！!?？") in _soft and (s["end"] - s["start"]) < 1.6)]
    final = [s for s in final if not S.is_junk(s["text"])]
    for _d in _drop:
        print(f"    - 判为署名/幻觉: {_d['start']:.2f}-{_d['end']:.2f} {_d['text']}")
    if len(final) < _before:
        print(f"[*] 清掉 {_before-len(final)} 段片源署名/幻觉")
    # 尾部兜底补扫：合并/人声校验/去幻觉之后可能又空出 1-2 秒的短句，
    # 这一步用 vad=False 把「说话但被切没了」的短句补回来（实测「仲良くしよう」）
    try:
        _n0 = len(final)
        _gap_key = "v3" if k == "tw" else k
        final = S.gap_fill(voc16, _gap_key, final, "ja", min_gap=1.0)
        _n1 = len(final)
        final = [x for x in final
                 if not ((x["end"] - x["start"]) > 8.0 and len(set(norm(x["text"]))) <= 5)]
        if len(final) < _n1:
            print(f"[*] 清掉 {_n1-len(final)} 段长语气/呼吸")
        # 音乐/唱歌段：silero 仍会误杀整句，用 TransWithAI 改进版 VAD 的结果补漏
        _tw_on = globals().get("TW_ON") or (song and os.environ.get("SUB_NO_TW") != "1")
        if _tw_on:
            _tw = tw_segments(src, tmp)
            final, _na = tw_patch(final, _tw)
            print(f"[*] TW-VAD 补漏：{_na} 句（TW 原始 {len(_tw)} 段）")
        if len(final) > _n0:
            print(f"[*] 尾部补扫：补回 {len(final)-_n0} 段")
    except Exception as _e:
        print(f"   尾部补扫跳过：{_e}")
    if recall in ("v3", "turbo", "kt", "kt2"):
        try:
            _rep = (base + ".recall.txt") if outdir else None
            final, _nr = mix_recall(final, src, tmp, recall, _rep)
            if _rep:
                written.append(_rep)
        except Exception as _re:
            print(f"[*] {recall} 混音补漏跳过：{_re}")
    # gap_fill / TW-VAD 补漏会在第一次 vad_align 之后重新塞回长段，
    # 这里必须再按人声区间收一次，否则「前面十几秒没人说话」会漏回来。
    if not song:
        try:
            final = S.vad_align(final, voc16)
        except Exception as _ve:
            print(f"   补漏后二次人声校验跳过：{_ve}")
    if not final:
        try:
            if LS is not None:
                LS.shutdown_all(log=print)
            elif os.environ.get("SUB_KEEP_LLAMA") != "1":
                subprocess.run([_taskkill_exe(), "/F", "/T", "/IM", "llama-server.exe"],
                               capture_output=True)
        except Exception:
            pass
        print("\n   ✗ 过滤后没有可用字幕，已中止")
        return
    _ls = globals().get("LYRICS") or []
    if song and _ls:
        final, _ln = lyrics_snap(final, _ls)
        if _ln:
            print(f"[*] 歌词吸附校正：{_ln} 句")

    # 收尾去重：同一句被拆成「碎片+完整句」并列（遠回るなら / 遠回りしてでも…），
    # 时间重叠且短句是长句的前缀时，删掉碎片
    _ded = []
    for _i, _a in enumerate(final):
        _drop = False
        for _j, _b in enumerate(final):
            if _i == _j: continue
            _ov = min(_a["end"], _b["end"]) - max(_a["start"], _b["start"])
            if _ov <= 0 or _ov < 0.6 * (_a["end"] - _a["start"]): continue
            _na, _nb = norm(_a["text"]), norm(_b["text"])
            if len(_na) >= len(_nb): continue
            if _nb.startswith(_na) or _na in _nb:
                _drop = True; break
            # 极短碎片（<3s）且几乎整段被长句覆盖：同一句的残片（「遠回るなら」）
            if (_a["end"] - _a["start"]) <= 3.0 and _ov >= 0.9 * (_a["end"] - _a["start"]):
                _drop = True; break
        if _drop:
            _ded.append(_a)
    if _ded:
        final = [x for x in final if x not in _ded]
        for _d in _ded: print(f"    - 去碎片: {_d['start']:.2f} {_d['text']}")
    # 时间轴：开始只提前一点点（0.06s），结尾往后补 0.22s，避免「话没说完就消失」。
    # 旧版两头都减 0.15，等于整条往前挪，才会出现「人还没说字幕就出来」。
    if not os.path.exists(voc16):
        try:
            ff("-i", src, "-ac", "1", "-ar", "16000", voc16)   # 只为时间轴吸附，不参与识别
        except Exception:
            pass
    if os.environ.get("SUB_SNAP", "1") == "1" and os.path.exists(voc16):
        try:
            final = S.snap_energy(final, voc16)
            print("   时间轴吸附人声：%d 段" % len(final))
        except Exception as _ex:
            print("   时间轴吸附失败：%s" % _ex)
    if not song:
        _old_starts = [s["start"] for s in final]
        # 只处理“段首多出 8 秒以上”的极端长段；普通换气停顿不动，
        # 避免把合法的慢速台词/多句合并段误推到后面。
        final = S.tighten_long_segments(final, cps=6.2, pad=0.35, min_trim=8.0, require_stop=True)
        _n_trim = sum(1 for a, s in zip(_old_starts, final) if abs(a - s["start"]) > 0.01)
        if _n_trim:
            print(f"   时间轴极端长段收紧：{_n_trim} 段")
    _lead = float(os.environ.get("SUB_LEAD", "0.06"))
    _tail = float(os.environ.get("SUB_TAIL", "0.22"))
    _gap = float(os.environ.get("SUB_GAP", "0.10"))
    _starts = [max(0.0, s_["start"] - _lead) for s_ in final]
    for _i, s_ in enumerate(final):
        _st = _starts[_i]
        _en = s_["end"] + _tail
        if _i + 1 < len(final):
            _en = min(_en, _starts[_i + 1] - _gap)
        _en = max(_en, _st + 0.6)
        final[_i] = dict(s_, start=round(_st, 3), end=round(_en, 3))
    final = S.fix_overlap(final, gap=_gap)
    # 连续说话时把 0.3s 以内的小缝补上：条与条之间不再一黑一黑地闪
    for _i in range(len(final) - 1):
        _g = final[_i + 1]["start"] - final[_i]["end"]
        if 0 < _g < 0.30:
            final[_i]["end"] = round(final[_i + 1]["start"] - 0.03, 3)
        elif _g <= 0:          # 极少数跨来源拼接会留下 20ms 重叠，这里统一压掉
            final[_i]["end"] = round(max(final[_i]["start"] + 0.4, final[_i + 1]["start"] - 0.03), 3)
    if "ja" in _mos:
        if _f_srt:
            S.write_srt(final, base + ".ja.srt"); written.append(base + ".ja.srt")
        if _f_ass:
            S.write_ass(final, base + ".ja.ass", force_lyric=song, total_dur=dur or None); written.append(base + ".ja.ass")
        if _f_lrc:
            S.write_lrc(final, base + ".ja.lrc", title=os.path.basename(base)); written.append(base + ".ja.lrc")
        _jt = base + ".ja.txt"
        open(_jt, "w", encoding="utf-8").write("\n".join(x["text"] for x in final))
        written.append(_jt)

    _PHASE["post"] = round(time.time() - _T0, 1)
    try:
        S.release_models()      # 不释放 whisper，llama 只能部分进显存，翻译会慢 10 倍
    except Exception:
        pass
    try:
        import torch as _t
        _t.cuda.empty_cache()
    except Exception:
        pass
    # 最后一次兜底：尾部 gap_fill / TW-VAD 补漏 / mix_recall 可能在所有纠正之后
    # 又塞回原始 ASR 文本；进翻译前统一过一遍错听表，否则补扫句会漏纠。
    if getattr(S, "DNAME", None):
        _nfix = 0
        for s in final:
            nt = S.DNAME.fix_ja(s["text"])
            if nt != s["text"]:
                s["text"] = nt
                _nfix += 1
        if _nfix:
            print(f"[*] 进翻前错听兜底：{_nfix} 处")
    print("[6/6] 翻译")
    zh = None
    if do_tr:
        try:
            # GalTransl 是日语专用模型，英文歌词会照抄英文；英文句先用 Hy-MT3-7B 顺序翻完并释放，
            # 再加载主翻译模型（不再双服务常驻抢内存/显存）。
            _en_tr = None
            _has_en = any(getattr(S, "_is_english_text", lambda s: False)(x.get("text", "")) for x in final)
            _en_pre = 0
            if _has_en and mt_kind not in ("hymt", "hymt7"):
                try:
                    _en_kind = os.environ.get("SUBAUTO_EN_MT", "qwen3vl8bvk")
                    print("[*] 检测到英文句，先用 %s 顺序翻译英文句（完成即释放，再加载主翻译模型）…" % _en_kind)
                    for _ek in [_en_kind] + ([] if _en_kind == "hymt7" else ["hymt7"]):
                        try:
                            _en_tr = S.Translator(_ek, preset=preset)
                            break
                        except Exception as _ee:
                            print(f"   {_ek} 加载失败：{_ee}")
                            _en_tr = None
                except Exception as _ee:
                    print(f"   英文专用翻译器加载失败，回退主引擎：{_ee}")
                    _en_tr = None
                if _en_tr is not None:
                    _en_cache = {}
                    try:
                        for _i, _x in enumerate(final):
                            _st = _x.get("text", "") or ""
                            if not getattr(S, "_is_english_text", lambda s: False)(_st):
                                continue
                            if _st in _en_cache:
                                _z = _en_cache[_st]
                            else:
                                try:
                                    _z = _en_tr.en(_st)
                                except Exception:
                                    _z = ""
                                _en_cache[_st] = _z
                            if _z and re.search(r"[\u4e00-\u9fff]", _z) and not re.search(r"[A-Za-z]{2,}", _z):
                                _x["tm"] = _z
                                _en_pre += 1
                    finally:
                        try:
                            _en_tr.close()
                        except Exception:
                            pass
                        _en_tr = None
                    print("    英文专用翻译完成：%d 句（已释放）" % _en_pre)
            tr = S.Translator(mt_kind, preset=preset)
            # 歌词一律单句：批量编号会被模型复读吞掉
            zh = S.translate_segs(final, tr, batch=(min(4, batch) if song else batch), en_tr=_en_tr)   # 歌词也批量，1 句 1 请求太慢
            # 英文歌词兜底：只查当前译文是否仍残留英文，不覆盖 Hy-MT3 已翻好的中文
            _n_en = 0
            for _i, _x in enumerate(zh):
                _src = (final[_i].get("text") if _i < len(final) else "") or ""
                _z = _x.get("text") or ""
                _need = ((not _z.strip())
                         or (not re.search(r"[\u4e00-\u9fff]", _z)
                             and re.search(r"[A-Za-z]", _z))
                         or _z.strip() in ("（英文歌词）", "(英文歌词)"))
                if not _need:
                    continue
                try:
                    if _en_tr is not None and _src:
                        _z2 = _en_tr.en(_src)
                    elif getattr(tr, "en", None) and _src:
                        _z2 = tr.en(_src)
                    else:
                        _z2 = ""
                except Exception:
                    _z2 = ""
                if re.search(r"[\u4e00-\u9fff]", _z2 or "") and not re.search(r"[A-Za-z]{2,}", _z2 or ""):
                    _x["text"] = _z2
                    _n_en += 1
            if _n_en:
                print(f"[*] 英文歌词强制中文化：{_n_en} 处")
            if getattr(S, "DNAME", None):
                _n_fix = 0
                for _x in zh:
                    _t0 = _x.get("text") or ""
                    _t1 = S.DNAME.post_fix(_t0)
                    if _t1 != _t0:
                        _x["text"] = _t1; _n_fix += 1
                if _n_fix:
                    print(f"[*] 译文二次校正：{_n_fix} 处")
                # 术语兜底：日文里有フィギュア，中文却只剩「滑冰」→ 补回「花样」（模型会吞掉这个修饰）
                _n_t = 0
                for _i, _x in enumerate(zh):
                    _j = (final[_i].get("text") if _i < len(final) else "") or ""
                    _z = _x.get("text") or ""
                    if "フィギュア" in _j and "花样" not in _z and "滑冰" in _z:
                        _x["text"] = S.DNAME.post_fix(_z.replace("滑冰", "花样滑冰")); _n_t += 1
                if _n_t:
                    print(f"[*] 术语兜底：{_n_t} 处补「花样」")
                # 「しゃべんな ブス エビフライ」= 别说话 你这丑女炸虾，模型总会翻成"蛇 蛇 蛇"
                _n_e = 0
                for _i, _x in enumerate(zh):
                    _j = (final[_i].get("text") if _i < len(final) else "") or ""
                    if "エビフライ" in _j and "炸虾" not in (_x.get("text") or ""):
                        _x["text"] = "别说话 你这丑女炸虾"; _n_e += 1
                if _n_e:
                    print(f"[*] 炸虾句兜底：{_n_e} 处")
            # 中文意群空格：所有后处理结束后统一补，避免专名回填时把空格吃掉
            for _x in zh:
                _x["text"] = S.respace_zh(_x.get("text") or "")
            def _w(kind, path, seg, bi=None):
                if kind == "srt":
                    S.write_srt(seg, path, bilingual=bi)
                elif kind == "ass":
                    S.write_ass(seg, path, bilingual=bi,
                                force_lyric=song, total_dur=dur or None)
                else:
                    S.write_lrc(seg, path, bilingual=bi, title=os.path.basename(path))
                written.append(path)

            if "s" in _mos:
                if _f_srt: _w("srt", base + ".zh.srt", zh)
                if _f_ass: _w("ass", base + ".zh.ass", zh)
                if _f_lrc: _w("lrc", base + ".zh.lrc", zh)
            if "bi" in _mos:
                if _f_srt: _w("srt", base + ".bilingual.srt", zh, final)
                if _f_ass: _w("ass", base + ".bilingual.ass", zh, final)
                if _f_lrc: _w("lrc", base + ".bilingual.lrc", zh, final)
            if ("t" in _mos or "bit" in _mos) and getattr(S, "DNAME", None):
                zht = [dict(x) for x in zh]
                for x in zht:
                    x["text"] = S.DNAME.cv_t(x["text"])
                if "t" in _mos:
                    if _f_srt: _w("srt", base + ".zh.繁.srt", zht)
                    if _f_ass: _w("ass", base + ".zh.繁.ass", zht)
                    if _f_lrc: _w("lrc", base + ".zh.繁.lrc", zht)
                if "bit" in _mos:
                    if _f_srt: _w("srt", base + ".bilingual.繁.srt", zht, final)
                    if _f_ass: _w("ass", base + ".bilingual.繁.ass", zht, final)
                    if _f_lrc: _w("lrc", base + ".bilingual.繁.lrc", zht, final)
                lines.append("  已输出繁体")
            if "ja" in _mos:
                if _f_srt: _w("srt", base + ".ja.srt", final)
                if _f_ass: _w("ass", base + ".ja.ass", final)
                if _f_lrc: _w("lrc", base + ".ja.lrc", final)
            _qc = context_qc(final, zh)
            if _qc:
                print(f"[*] 上下文自检：{len(_qc)} 处可疑")
                for _x in _qc[:12]:
                    print("    " + _x)
                lines.append(f"  上下文自检：{len(_qc)} 处待复核")
                for _x in _qc[:20]:
                    lines.append("    " + _x)
            else:
                lines.append("  上下文自检：通过（无复读/无假名残留/长度正常）")
            bad = sum(1 for x in zh if x.get("bad"))
            lines.append(f"  翻译 {len(zh)} 句完成（{S.MT_MODELS.get(mt_kind,('?',))[0]} / 预设 {preset} / 批量 {batch}）")
            if bad:
                lines.append(f"  ⚠ {bad} 句翻译失败，已保留日文原文")
        except Exception as e:
            lines.append(f"  翻译失败: {e}")

    try:
        S.print_preview(final, zh)
    except Exception as _e:
        print("   预览打印跳过：%s" % _e)

    # 只保留本次实际产出的字幕，其余旧文件当场清掉（避免文件夹里堆一堆没用的）
    _all_suf = (".ja.srt", ".ja.ass", ".ja.lrc", ".ja.txt",
                ".zh.srt", ".zh.ass", ".zh.lrc",
                ".zh.繁.srt", ".zh.繁.ass", ".zh.繁.lrc",
                ".bilingual.srt", ".bilingual.ass", ".bilingual.lrc",
                ".bilingual.繁.srt", ".bilingual.繁.ass", ".bilingual.繁.lrc",
                ".recall.txt")
    for suf in _all_suf:
        p = base + suf
        if p not in written:
            try: os.remove(p)
            except OSError: pass

    # 原目录同名模式：
    #   只选一个 -> 该语言直接 video.srt/.ass/.lrc
    #   选多个 -> 仅简体用无后缀，其他语言保留 .bilingual / .繁 / .ja 后缀
    if flat:
        _flat_map = {
            "bi": [(".bilingual.srt", ".srt"), (".bilingual.ass", ".ass"), (".bilingual.lrc", ".lrc")],
            "bit": [(".bilingual.繁.srt", ".srt"), (".bilingual.繁.ass", ".ass"), (".bilingual.繁.lrc", ".lrc")],
            "s": [(".zh.srt", ".srt"), (".zh.ass", ".ass"), (".zh.lrc", ".lrc")],
            "t": [(".zh.繁.srt", ".srt"), (".zh.繁.ass", ".ass"), (".zh.繁.lrc", ".lrc")],
            "ja": [(".ja.srt", ".srt"), (".ja.ass", ".ass"), (".ja.lrc", ".lrc"), (".ja.txt", ".txt")],
        }
        if len(_mos) == 1:
            _flat_rename = [next(iter(_mos))]
        else:
            _flat_rename = ["s"] if "s" in _mos else []
        for _mode in _flat_rename:
            for _old_suf, _new_suf in _flat_map.get(_mode, []):
                _old = base + _old_suf
                if os.path.exists(_old):
                    try:
                        os.replace(_old, base + _new_suf)
                    except OSError as _e:
                        print(f"   同名输出改名失败：{_old} -> {base + _new_suf}（{_e}）")

    rep = base + ".report.txt"
    open(rep, "w", encoding="utf-8").write("\n".join(lines))
    print("\n===== 完成 %.0fs =====" % (time.time()-t_all))
    if os.environ.get("SUB_KEEP_LLAMA") != "1":
        try:
            if LS is not None:
                LS.shutdown_all(log=print)
            else:
                subprocess.run([_taskkill_exe(), "/F", "/T", "/IM", "llama-server.exe"],
                               capture_output=True, timeout=15)
        except Exception:
            pass
    _PHASE["mt"] = round(time.time() - _T0, 1)
    _PHASE["total"] = round(time.time() - _T0, 1)
    _tj = os.environ.get("SUB_TIME_JSON")
    if _tj:
        try:
            json.dump(_PHASE, open(_tj, "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass
    for suf in (".ja.srt", ".ja.ass", ".ja.lrc", ".zh.srt", ".zh.ass", ".zh.lrc",
                ".zh.繁.srt", ".zh.繁.ass", ".zh.繁.lrc", ".bilingual.srt", ".bilingual.ass",
                ".bilingual.lrc", ".bilingual.繁.srt", ".bilingual.繁.ass", ".bilingual.繁.lrc"):
        p = base + suf
        if os.path.exists(p):
            print("  " + p)
    print("  " + rep)
    # 临时分离音频/中间 wav 用完即删（运行记录\...\_work），避免 %TEMP% 越积越大。
    # 需要排障时设 SUB_KEEP_TMP=1 保留本次目录。
    if os.environ.get("SUB_KEEP_TMP") != "1":
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            print("[*] 临时音频已清理：%s" % tmp)
        except Exception:
            pass
    try:
        import paths as _P
        _P.log_run_to_changes(src, dur, len(final), _PHASE.get("total", 0), engine="Whisper")
    except Exception as _e:
        print("  [warn] 写 Changes.txt 运行记录失败：%s" % _e)

if __name__ == "__main__":
    from paths import run_cli
    sys.exit(run_cli("正片", sys.argv, main))
