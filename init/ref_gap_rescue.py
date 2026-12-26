# -*- coding: utf-8 -*-
"""参考字幕定位 + 双模型短窗重识（MOSS + Whisper large-v3）。

用途：高质量字幕组主对白时间轴 100% 精准，但多数只有中文译文、没有日文。
当 MOSS 首遍漏掉某条短句时，用参考字幕的时间窗作为“定位器”，只在这些时间窗
附近做上下文重识，日文文本仍来自真实音频 ASR，绝不拿参考中文假冒日文识别。
"""
from __future__ import annotations

import difflib
import settings as _st
import os
import re
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
INIT = BASE / "init"
WHISPER_DIR = _st.model_path("asr", "02_Whisper系", "whisper", "large-v3")

_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_JP_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_JUNK_PAT = re.compile(r"^(?:[。、，,\.!?！？…\s]|noise|bgm|音楽|拍手|笑い|無音)$", re.I)
_CN_ONLY = set("这那们吗呢吧啊嘿奴狗爷您咋啥咋")


def _norm(t: str) -> str:
    return re.sub(r"[\s。、，,\.!?！？…「」『』（）()・\-—~〜]", "", str(t or "")).strip().lower()


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def missing_windows(segs: list[dict], ref_windows: list[tuple[float, float]], min_frac: float = 0.15) -> list[tuple[float, float]]:
    """返回参考主对白中未被现有 ASR 段覆盖的时间窗。"""
    out = []
    for w in ref_windows or []:
        try:
            a, b = float(w[0]), float(w[1])
        except Exception:
            continue
        dur = max(0.05, b - a)
        if dur < 0.20:
            continue
        cov = sum(_overlap(a, b, float(s.get("start", 0.0)), float(s.get("end", 0.0))) for s in segs)
        # 已有 ASR 段只要覆盖了窗口或中心落在窗口附近（含 0.2s 时间偏移）就算已覆盖，
        # 不再重复补一句，避免出现同一条短应答被补两遍。
        near_center = any(a - 0.20 <= (float(s.get("start", 0.0)) + float(s.get("end", 0.0))) / 2.0 <= b + 0.20
                          for s in segs)
        if cov < 0.08 and not near_center:
            out.append((a, b))
    return out


def _has_kana(t: str) -> bool:
    return bool(_KANA_RE.search(t or ""))


def _valid_text(txt: str, ref_dur: float) -> bool:
    t = str(txt or "").strip()
    if not t or len(t) > 42:
        return False
    if _JUNK_PAT.match(t):
        return False
    if not _JP_RE.search(t):
        return False
    if t.endswith(("、", ",", "，")):
        return False
    # 防止 MOSS 把中文提示/译文吐出来：短句必须有假名；纯汉字仅允许 ≤3 字且不含中文专有字
    if not _has_kana(t):
        return False
    if t.count("、") >= 4 and len(t) > 16:
        return False
    if len(t) >= 8 and len(set(_norm(t))) <= 2:
        return False
    if len(_norm(t)) <= 1 and ref_dur > 0.45:
        return False
    return True


def _is_neighbor_dup(txt: str, a: float, b: float, existing: list[dict]) -> bool:
    """候选文本若与窗口外的已有 ASR 邻句重复，说明模型把邻句的时间戳吸进来了。"""
    n = _norm(txt)
    if len(n) < 3:  # 「うん？」这类短应答在全片会反复出现，不能当邻句重复滤掉
        return False
    for x in existing:
        st, en = float(x.get("start", 0.0)), float(x.get("end", 0.0))
        if en < a - 6.0 or st > b + 6.0:
            continue
        if _overlap(st, en, a, b) > 0.35:
            continue
        nx = _norm(x.get("text", ""))
        if not nx:
            continue
        if nx == n or (min(len(nx), len(n)) >= 4 and (nx in n or n in nx)):
            return True
        if min(len(nx), len(n)) >= 3 and difflib.SequenceMatcher(None, nx, n).ratio() >= 0.62:
            return True
    return False


def _pick_segments(segs2: list[dict], a: float, b: float, existing: list[dict], ref_dur: float) -> str:
    """从模型输出里挑出落在参考窗附近、且不与已有 ASR 段冲突的短句。"""
    win_mid = (a + b) / 2.0
    cands = []
    for s in segs2:
        st, en = float(s.get("start", 0.0)), float(s.get("end", 0.0))
        txt = str(s.get("text", "") or "").strip()
        if not txt or en <= st:
            continue
        tdur = en - st
        mid = (st + en) / 2.0
        if mid < a - 0.70 or mid > b + 0.70:
            continue
        if tdur > ref_dur + 1.0:
            continue
        if not _valid_text(txt, ref_dur):
            continue
        if _is_neighbor_dup(txt, a, b, existing):
            continue
        ov_ref = _overlap(st, en, a, b)
        if ov_ref <= 0.02 and abs(mid - win_mid) > 0.70:
            continue
        # 评分：覆盖参考窗的时长 - 中心偏差 - 超出参考窗长度的惩罚
        fit = ov_ref - 0.35 * abs(mid - win_mid) - 0.25 * max(0.0, tdur - ref_dur)
        cands.append((fit, st, en, txt))
    if not cands:
        return ""
    cands.sort(key=lambda z: (-z[0], z[1]))
    best = cands[0]
    picked = [best]
    # 只把明显同属参考窗内的相邻句拼起来（如 1148「ライオス」「来いよ」）
    for c in cands[1:]:
        if len(picked) >= 2:
            break
        if _norm(c[3]) == _norm(best[3]):
            continue
        if abs((c[1] + c[2]) / 2.0 - win_mid) <= ref_dur / 2.0 + 0.25 and \
                abs(c[1] - best[1]) <= 2.5:
            picked.append(c)
    picked.sort(key=lambda z: z[1])
    return "".join(x[3] for x in picked).strip()


def _moss_candidate(audio, sr, M, model, proc, prompt, a, b, existing) -> str:
    ref_dur = max(0.2, b - a)
    for pad in (1.5, 0.7, 0.35):
        i0 = max(0, int((a - pad) * sr))
        i1 = min(len(audio), int((b + pad) * sr))
        piece = audio[i0:i1]
        if len(piece) < sr * 0.3:
            continue
        try:
            out, cap = M._one_pass(model, proc, piece, prompt, int(len(piece) / float(sr) * 12 + 256),
                                   log=lambda *x: None, tag="参考漏句")
        except Exception:
            continue
        if cap:
            continue
        s2 = M.parse_text(out, offset=i0 / float(sr), max_end=i1 / float(sr))
        txt = _pick_segments(s2, a, b, existing, ref_dur)
        if txt:
            return txt
    return ""


def _whisper_candidate(model, audio, sr, a, b, existing) -> str:
    ref_dur = max(0.2, b - a)
    for pad in (2.5, 1.3):
        i0 = max(0, int((a - pad) * sr))
        i1 = min(len(audio), int((b + pad) * sr))
        piece = audio[i0:i1]
        if len(piece) < sr * 0.3:
            continue
        try:
            it, _info = model.transcribe(piece, language="ja", beam_size=5, vad_filter=False,
                                         condition_on_previous_text=False, word_timestamps=False)
            s2 = []
            for s in it:
                s2.append({"start": i0 / float(sr) + float(s.start),
                           "end": i0 / float(sr) + float(s.end),
                           "text": str(s.text or "").strip()})
        except Exception:
            continue
        txt = _pick_segments(s2, a, b, existing, ref_dur)
        if txt:
            return txt
    return ""


def _similar(a: str, b: str) -> float:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return 0.0
    if na in nb or nb in na:
        return 1.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def _load_whisper(log=print):
    for d in (os.path.join(str(BASE), "env", "Lib", "site-packages", "torch", "lib"),
              os.path.join(os.path.dirname(os.path.dirname(sys.executable)), "Lib", "site-packages", "torch", "lib"),
              str(_st.model_path("runtime", "gpu_libs"))):
        if os.path.isdir(d):
            try:
                os.add_dll_directory(d)
            except Exception:
                pass
            os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    from faster_whisper import WhisperModel
    return WhisperModel(str(WHISPER_DIR), device="cuda", compute_type="float16",
                        cpu_threads=4, num_workers=1)


def rescue_reference_gaps(wav_path: str, segs: list[dict], ref_windows: list[tuple[float, float]],
                          glossary: str | None = None, lang: str = "ja", log=print) -> tuple[list[dict], dict]:
    """对参考字幕中未被 ASR 覆盖的主对白窗口做定向重识；返回 (新 segs, 统计)。"""
    stats = {"missing_before": 0, "rescued": 0, "consensus": 0, "whisper_only": 0,
             "moss_only": 0, "still_missing": 0, "ms": 0.0, "details": []}
    missing = missing_windows(segs, ref_windows)
    stats["missing_before"] = len(missing)
    if not missing:
        return segs, stats
    if os.environ.get("SUBAUTO_REF_GAP_RESCUE", "1").strip().lower() in ("0", "false", "off", "no"):
        stats["still_missing"] = len(missing)
        return segs, stats
    t0 = time.time()
    log("[参考漏句] 字幕组主对白中有 %d 句未被首遍 MOSS 覆盖，开始定向重识（MOSS + Whisper large-v3）…" % len(missing))
    try:
        import moss_asr as M
        audio = M.read_wav16(wav_path)
        sr = 16000
    except Exception as e:
        stats["still_missing"] = len(missing)
        stats["ms"] = round(time.time() - t0, 1)
        log("[参考漏句] 读取音频失败，跳过：%s" % e)
        return segs, stats

    # 1) MOSS 上下文窗（重新加载一次；只跑缺失窗口）
    moss_map: dict[int, str] = {}
    try:
        model, proc = M.load(log=lambda *a, **k: None)
        try:
            prompt = M.prompt_for(lang)  # 短窗救援不注入术语串，避免提示词干扰 1 秒级短句
            for i, (a, b) in enumerate(missing):
                txt = _moss_candidate(audio, sr, M, model, proc, prompt, a, b, segs)
                if txt:
                    moss_map[i] = txt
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
        log("[参考漏句] MOSS 回收 %d/%d 句" % (len(moss_map), len(missing)))
    except Exception as e:
        log("[参考漏句] MOSS 定向重识失败，继续 Whisper：%s" % e)

    # 2) Whisper large-v3 上下文窗
    # 提速：MOSS 已高覆盖大量缺失窗时，不为少数残余再加载/跑 1.5GB Whisper（实测 05 剩 6 句
    # 让整片从约 7 分钟拖到 14 分钟）；仅当缺失少或 MOSS 覆盖不足时才加载 Whisper 做第二意见。
    wh_map: dict[int, str] = {}
    _n_miss = len(missing)
    _rem_after_moss = _n_miss - len(moss_map)
    _skip_wh = (os.environ.get("SUBAUTO_RGR_SKIP_WHISPER", "1").strip().lower() not in ("0", "false", "off", "no")
                and os.environ.get("SUBAUTO_COHERE_REF_MERGE", "1").strip().lower() not in ("0", "false", "off", "no")
                and (_n_miss >= 20 or _rem_after_moss == 0) and len(moss_map) >= 0.90 * _n_miss and _rem_after_moss <= 8)
    if _skip_wh:
        log("[参考漏句] MOSS 已回收 %d/%d 句（%.0f%%），仅余 %d 句；跳过 Whisper 加载/推理以省时" % (
            len(moss_map), _n_miss, 100.0 * len(moss_map) / max(1, _n_miss), _rem_after_moss))
    else:
        try:
            wm = _load_whisper(log=log)
            try:
                for i, (a, b) in enumerate(missing):
                    txt = _whisper_candidate(wm, audio, sr, a, b, segs)
                    if txt:
                        wh_map[i] = txt
            finally:
                try:
                    del wm
                except Exception:
                    pass
            log("[参考漏句] Whisper 回收 %d/%d 句" % (len(wh_map), len(missing)))
        except Exception as e:
            log("[参考漏句] Whisper 定向重识失败：%s" % e)

    # 3) 融合：一致用更完整文本；分歧优先 Whisper（短句更稳）；单边采用单边
    added = []
    for i, (a, b) in enumerate(missing):
        mt, wt = moss_map.get(i, ""), wh_map.get(i, "")
        if mt and wt:
            sim = _similar(mt, wt)
            if sim >= 0.5:
                txt = wt if len(_norm(wt)) > len(_norm(mt)) else mt
                src, conf = "consensus", "consensus"
                stats["consensus"] += 1
            else:
                txt, src, conf = wt, "whisper", "disagree_whisper"
                stats["whisper_only"] += 1
            alt = mt if src != "moss" else wt
        elif wt:
            txt, src, conf, alt = wt, "whisper", "single", ""
            stats["whisper_only"] += 1
        elif mt:
            txt, src, conf, alt = mt, "moss", "single", ""
            stats["moss_only"] += 1
        else:
            stats["still_missing"] += 1
            stats["details"].append({"start": a, "end": b, "text": "", "src": "missing", "conf": "none"})
            continue
        # 防重叠：若窗口内已有段，则不插入
        if any(_overlap(a, b, float(x.get("start", 0.0)), float(x.get("end", 0.0))) > 0.2 for x in segs):
            stats["still_missing"] += 1
            stats["details"].append({"start": a, "end": b, "text": "", "src": "overlap", "conf": "none"})
            continue
        new = {"start": round(a, 3), "end": round(b, 3), "text": txt,
               "ref_gap": True, "rescue_src": src, "rescue_conf": conf}
        added.append(new)
        stats["rescued"] += 1
        stats["details"].append({"start": a, "end": b, "text": txt, "src": src, "conf": conf, "alt": alt})
        log("[参考漏句] %.2f-%.2f | %s | 日文:%s | %s%s" % (
            a, b, src, txt, ("备选:" + alt) if alt else "", (" [一致]" if conf == "consensus" else "")))

    if added:
        segs = sorted(list(segs) + added, key=lambda s: (float(s.get("start", 0.0)), float(s.get("end", 0.0))))
    stats["ms"] = round(time.time() - t0, 1)
    log("[参考漏句] 完成：补回 %d / %d 句（一致 %d / Whisper %d / MOSS %d / 仍未补回 %d），耗时 %.1fs" % (
        stats["rescued"], len(missing), stats["consensus"], stats["whisper_only"], stats["moss_only"],
        stats["still_missing"], stats["ms"]))
    return segs, stats
