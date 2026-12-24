# -*- coding: utf-8 -*-
"""MOSS 生产化「受限第二意见共识」模块（2026-12-20）。

位置：MOSS 识别/后处理/清洗完成之后、翻译之前。
输入：最终分段时间轴与 16k 单声道 wav（voc16.wav）。
默认模式 `hw`：Haas-ja-v1.0-f16 (CrispASR, Vulkan) + Whisper large-v3 (faster-whisper GPU fp16)。
可选 `hwq`：再加 Qwen3-ASR-1.7B-JA-Anime-Galgame（加载约 26s，收益有限）。
只在「>=2 个第二意见提出相同片段替换」且满足近音/长度/语料/术语保护时才改；
不改时间轴、不增删行、不做整句重写、不碰歌词。

提速关键：Whisper 只对 Haas 与 MOSS 有分歧的片段运行（与全量 H+W 共识结果一致），
Haas 本身约 0.03~0.05x 实时，整集 24 分钟也只增加约 1~2 分钟。
"""
from __future__ import annotations

import collections
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
INIT = HERE
BASE = HERE.parent
VOCAB = HERE / "vocab"
if str(INIT) not in sys.path:
    sys.path.insert(0, str(INIT))
if str(VOCAB) not in sys.path:
    sys.path.insert(0, str(VOCAB))

import dict_names as DNAME  # noqa: E402
import settings as _st

FFMPEG = _st.model_path("runtime", "ffmpeg.exe")
HAAS_EXE = _st.model_path("asr", "00_工具", "CrispASR", "crispasr.exe")
HAAS_MODEL = _st.model_path("asr", "04_Haas系", "Haas-ja-v1.0", "haas-ja-v1.0-f16.gguf")
QWEN_PY = Path(os.environ.get("SUBAUTO_QWEN_PY") or sys.executable)
TM_PATH = VOCAB / "out" / "tm.tsv"
TMP_ROOT = (BASE / "tests" / "tmp_haas").resolve()

_TM_BLOB = None
_KKS = None


def enabled_mode():
    raw = str(os.environ.get("SUBAUTO_MOSS_CONSENSUS", "") or "").strip().lower()
    if raw in ("", "0", "off", "false", "no", "none", "disabled"):
        return ""
    if raw in ("1", "on", "true", "yes", "hw", "2", "two", "haas_whisper"):
        return "hw"
    if raw in ("3", "hwq", "three", "haas_whisper_qwen"):
        return "hwq"
    return ""


def _norm(s: str) -> str:
    s = re.sub(r"\{[^}]*\}", "", str(s or ""))
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"[^\u3040-\u30ff\u3400-\u9fffA-Za-z0-9]", "", s)


def _sim(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def _kana(s: str) -> str:
    global _KKS
    try:
        if _KKS is None:
            import pykakasi
            _KKS = pykakasi.kakasi()
        return re.sub(r"[^\u3040-\u309f]", "", "".join(x.get("hira", "") for x in _KKS.convert(s)))
    except Exception:
        return ""


def _is_kana_only(s: str) -> bool:
    return bool(s) and all("\u3040" <= c <= "\u30ff" for c in s)


def _is_kanji_only(s: str) -> bool:
    return bool(s) and all("\u4e00" <= c <= "\u9fff" for c in s)


def _tm_count(w: str) -> int:
    global _TM_BLOB
    if _TM_BLOB is None:
        try:
            _TM_BLOB = "\n".join(
                ln.split("\t")[0]
                for ln in TM_PATH.read_text(encoding="utf-8", errors="ignore").splitlines()
                if "\t" in ln
            )
        except Exception:
            _TM_BLOB = ""
    return _TM_BLOB.count(w) if w else 0


def _protected_terms() -> list[str]:
    terms = set()
    for k in getattr(DNAME, "SERIES_GLOSSARY_JA", []) or []:
        terms.add(k)
    try:
        terms |= set(DNAME.SERIES_GLOSSARY_JA or [])
    except Exception:
        pass
    try:
        terms |= set(DNAME.SERIES_TERMS.keys())
    except Exception:
        pass
    try:
        for it in DNAME.SERIES_CHARS:
            if it and it[0]:
                terms.add(str(it[0]))
    except Exception:
        pass
    out = []
    for t in terms:
        tn = _norm(t)
        if len(tn) >= 2:
            out.append(tn)
    return sorted(set(out), key=len, reverse=True)


def _protected_spans(m: str, terms: list[str]):
    spans = []
    for t in terms:
        pos = 0
        while True:
            k = m.find(t, pos)
            if k < 0:
                break
            spans.append((k, k + len(t)))
            pos = k + 1
    return spans


def _ops_for(m: str, a: str):
    sm = difflib.SequenceMatcher(None, m, a, autojunk=False)
    return [
        (i1, i2, m[i1:i2], a[j1:j2], tag)
        for tag, i1, i2, j1, j2 in sm.get_opcodes()
        if tag != "equal"
    ]


def gather(m: str, alts: dict, terms: list[str]):
    per = {k: _ops_for(m, _norm(v)) for k, v in alts.items()}
    cands = {}

    def add(model, i1, i2, b):
        if not b or i2 <= i1:
            return
        cands.setdefault((i1, i2, b), set()).add(model)

    for k, ops in per.items():
        for i1, i2, a, b, tag in ops:
            add(k, i1, i2, b)
            if len(a) == len(b) and len(a) > 1:
                for x in range(len(a)):
                    if a[x] != b[x]:
                        add(k, i1 + x, i1 + x + 1, b[x])
            elif len(a) > 1 and len(b) > 1:
                if a[-1] != b[-1]:
                    add(k, i2 - 1, i2, b[-1])
                if a[0] != b[0]:
                    add(k, i1, i1 + 1, b[0])

    pspans = _protected_spans(m, terms)
    keep = []
    for (i1, i2, b), sup in cands.items():
        a = m[i1:i2]
        ka, kb = _kana(a), _kana(b)
        ks = _sim(ka, kb) if (ka or kb) else 0.0
        n = len(sup)
        if any(max(0, min(i2, x2) - max(i1, x1)) > 0 for x1, x2 in pspans):
            continue
        if ks >= 0.999 and (_is_kana_only(a) or _is_kana_only(b)):
            continue
        if ks >= 0.999 and len(a) == 1 and len(b) == 1:
            continue
        if len(a) == 1 and len(b) == 1 and _is_kana_only(a) and _is_kana_only(b) and ka != kb:
            continue
        ok = n >= 3 or (n >= 2 and abs(len(b) - len(a)) <= 1 and ks >= 0.20)
        if n == 2:
            ctx_pairs = []
            if len(a) >= 2 and len(b) >= 2:
                ctx_pairs = [(a, b)]
            elif len(a) == 1 and len(b) == 1:
                if i1 > 0:
                    ctx_pairs.append((m[i1 - 1:i1] + a, m[i1 - 1:i1] + b))
                if i2 < len(m):
                    ctx_pairs.append((a + m[i2:i2 + 1], b + m[i2:i2 + 1]))
            if any(_tm_count(ob) > 0 and _tm_count(nb) > 0 for ob, nb in ctx_pairs):
                ok = False
        if not ok and n >= 2 and len(a) == 1 and len(b) == 1 and ks < 0.20 and len(m) >= 2 \
                and _is_kanji_only(a) and _is_kanji_only(b):
            pairs = []
            if i1 > 0:
                pairs.append((m[i1 - 1:i1] + a, m[i1 - 1:i1] + b))
            if i2 < len(m):
                pairs.append((a + m[i2:i2 + 1], b + m[i2:i2 + 1]))
            ok = any(_tm_count(nb) > 0 and _tm_count(ob) == 0 for ob, nb in pairs)
        if ok:
            keep.append({"i1": i1, "i2": i2, "a": a, "b": b, "support": sup, "ksim": ks})

    keep.sort(key=lambda c: (-len(c["support"]), -(c["i2"] - c["i1"]), -c["ksim"]))
    chosen = []
    for c in keep:
        if any(max(0, min(c["i2"], x["i2"]) - max(c["i1"], x["i1"])) > 0 for x in chosen):
            continue
        chosen.append(c)
    chosen.sort(key=lambda c: c["i1"])
    return chosen


def _apply_edits(m: str, cs):
    out, pos = [], 0
    for c in cs:
        out.append(m[pos:c["i1"]])
        out.append(c["b"])
        pos = c["i2"]
    out.append(m[pos:])
    return "".join(out)


def _parse_haas_output(log_text: str):
    """按 crispasr 的 `audio:` 标记切组，返回每组文本（顺序与输入 wav 一致）。"""
    groups, cur = [], None
    for ln in (log_text or "").splitlines():
        if "crispasr: audio:" in ln:
            if cur is not None:
                groups.append("".join(cur))
            cur = []
        elif cur is not None:
            m = re.match(r"^\[[^\]]+\]\s*(.*)$", ln.strip())
            if m:
                cur.append(m.group(1).strip())
    if cur is not None:
        groups.append("".join(cur))
    return groups


def _run_haas(wavs: list[str], log=print):
    exe = str(HAAS_EXE) if HAAS_EXE.exists() else ""
    model = str(HAAS_MODEL) if HAAS_MODEL.exists() else ""
    if not exe or not model:
        log("[共识] Haas 模型或 CrispASR 不存在，跳过")
        return None
    out = []
    t0 = time.time()
    step = 60
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    for s in range(0, len(wavs), step):
        batch = wavs[s:s + step]
        cmd = [exe, "-m", model, "-l", "ja", "-sp", "-ml", "28"] + batch
        try:
            r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                               encoding="utf-8", errors="replace", timeout=600, env=env)
            text = r.stdout or ""
        except Exception as e:
            log("[共识] Haas 调用失败：%s" % e)
            return None
        groups = _parse_haas_output(text)
        if len(groups) < len(batch):
            groups += [""] * (len(batch) - len(groups))
        out.extend(groups[:len(batch)])
    log("[共识] Haas %d 段，耗时 %.1fs" % (len(wavs), time.time() - t0))
    return out


def _run_subprocess_asr(script: Path, python_exe: str, wavs: list[str], idxs: list[int],
                        tmp_dir: Path, tag: str, timeout=900, log=print):
    if not wavs:
        return {}
    man = tmp_dir / (tag + "_manifest.json")
    out = tmp_dir / (tag + "_out.json")
    items = [{"i": i, "wav": w} for i, w in zip(idxs, wavs)]
    man.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    if out.exists():
        try:
            out.unlink()
        except Exception:
            pass
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    t0 = time.time()
    try:
        r = subprocess.run([python_exe, str(script), str(man), str(out)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env)
    except Exception as e:
        log("[共识] %s 子进程失败：%s" % (tag, e))
        return {}
    if not out.exists():
        log("[共识] %s 无输出（rc=%s）：%s" % (tag, r.returncode, ((r.stderr or "") + r.stdout)[-300:]))
        return {}
    try:
        data = json.loads(out.read_text(encoding="utf-8"))
        if "error" in data:
            log("[共识] %s 报错：%s" % (tag, data["error"]))
            return {}
        res = {int(x["i"]): str(x.get("text", "")) for x in data.get("items", [])}
        log("[共识] %s %d 段，加载 %.1fs + 运行 %.1fs，总 %.1fs" % (
            tag, len(res), float(data.get("load_s", 0)), float(data.get("run_s", 0)), time.time() - t0))
        return res
    except Exception as e:
        log("[共识] %s 输出解析失败：%s" % (tag, e))
        return {}


def run_consensus(segs: list[dict], wav16_path: str, src: str, log=print,
                  skip_all: bool = False, total_dur: float | None = None) -> dict:
    """就地修正 segs 文本；返回统计信息。任何失败都只打印警告、不阻断主流程。"""
    mode = enabled_mode()
    stats = {"mode": mode, "eligible": 0, "h_diff": 0, "changes": [], "ms": 0, "error": ""}
    if not mode or skip_all or not segs:
        return stats
    t_start = time.time()
    try:
        if not wav16_path or not os.path.exists(wav16_path):
            stats["error"] = "no wav16"
            return stats
        # 跳过歌词段（整片 OP/ED/BGM）；短片/台词不标歌词
        try:
            import lyric_layout as _LL
            T = float(total_dur or 0)
            if T <= 0:
                T = max(float(s.get("end", 0)) for s in segs)
            roles = _LL.detect_roles(segs, total_dur=T, force_all=False)
        except Exception:
            roles = [""] * len(segs)
        eligible = []
        for i, s in enumerate(segs):
            if i < len(roles) and roles[i]:
                continue
            st, en = float(s.get("start", 0)), float(s.get("end", 0))
            txt = str(s.get("text", "") or "").strip()
            if en - st < 0.25 or not _norm(txt):
                continue
            eligible.append(i)
        stats["eligible"] = len(eligible)
        if len(eligible) < 2:
            return stats
        try:
            import soundfile as sf
            audio, sr = sf.read(wav16_path, dtype="float32", always_2d=True)
            audio = audio.mean(axis=1)
            if sr != 16000:
                log("[共识] wav 采样率 %s != 16000，跳过" % sr)
                return stats
        except Exception as e:
            stats["error"] = "read wav: %s" % e
            return stats
        tag = hashlib.md5((os.path.abspath(src) + "|" + str(time.time())).encode("utf-8")).hexdigest()[:10]
        tmp_dir = TMP_ROOT / ("consensus_" + tag)
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        wavs, idxs = [], []
        for i in eligible:
            s = segs[i]
            a = max(0.0, float(s["start"]) - 0.12)
            b = min(len(audio) / sr, float(s["end"]) + 0.12)
            i0, i1 = int(a * sr), int(b * sr)
            if i1 - i0 < int(0.15 * sr):
                continue
            arr = audio[i0:i1]
            p = tmp_dir / ("s%04d.wav" % i)
            sf.write(str(p), arr, sr, subtype="PCM_16")
            wavs.append(str(p))
            idxs.append(i)
        if len(wavs) < 2:
            return stats
        # 1) Haas：全部 eligible 段
        h_list = _run_haas(wavs, log=log)
        if h_list is None:
            return stats
        h_map = {i: (h_list[k] if k < len(h_list) else "") for k, i in enumerate(idxs)}
        # 2) 只对 Haas 与 MOSS 有分歧的段跑 Whisper
        cands = []
        for i in idxs:
            m = _norm(segs[i].get("text", ""))
            h = _norm(h_map.get(i, ""))
            if m and h and m != h:
                cands.append(i)
        stats["h_diff"] = len(cands)
        if not cands:
            log("[共识] Haas 与 MOSS 无分歧，跳过 Whisper（0 改动）")
            return stats
        cand_wavs = [str(tmp_dir / ("s%04d.wav" % i)) for i in cands]
        w_map = _run_subprocess_asr(HERE / "fw_consensus.py", sys.executable, cand_wavs, cands,
                                    tmp_dir, "Whisper", timeout=900, log=log)
        if not w_map:
            log("[共识] Whisper 无结果，本轮不做共识改动")
            return stats
        q_map = {}
        if mode == "hwq" and QWEN_PY.exists():
            q_map = _run_subprocess_asr(HERE / "qwen_consensus.py", str(QWEN_PY), cand_wavs, cands,
                                        tmp_dir, "Qwen", timeout=900, log=log)
        terms = _protected_terms()
        n_change = 0
        for i in cands:
            m = _norm(segs[i].get("text", ""))
            if not m:
                continue
            alts = {"H": h_map.get(i, "")}
            if w_map.get(i):
                alts["W"] = w_map[i]
            if q_map.get(i):
                alts["Q"] = q_map[i]
            if len(alts) < 2:
                continue
            cs = gather(m, alts, terms)
            if not cs:
                continue
            # 与原实验一致：只做字符级局部替换，保留原标点；应用时用 norm 位置到原文本位置映射
            raw = str(segs[i].get("text", "") or "")
            pos = [k for k, ch in enumerate(raw) if _norm(ch)]
            out, cur = [], 0
            for c in cs:
                i1, i2, b = c["i1"], c["i2"], c["b"]
                if i1 < len(pos) and i2 > i1 and i2 <= len(pos):
                    a0, b0 = pos[i1], pos[i2 - 1] + 1
                    out.append(raw[cur:a0]); out.append(b); cur = b0
                else:
                    # 映射失败时不做整句重写
                    out = []
                    break
            if out:
                out.append(raw[cur:])
                new_raw = "".join(out)
                if new_raw != raw:
                    segs[i]["text"] = new_raw
                    n_change += 1
                    for c in cs:
                        stats["changes"].append({
                            "seg": i, "start": round(float(segs[i].get("start", 0)), 2),
                            "a": c["a"], "b": c["b"], "support": "".join(sorted(c["support"])),
                            "ksim": round(c["ksim"], 2),
                        })
        log("[共识] 检查 %d 段（Haas 分歧 %d 段），实际改动 %d 段 / %d 处" % (
            len(idxs), len(cands), n_change, len(stats["changes"])))
        for c in stats["changes"]:
            log("        seg%03d %.2fs  %s → %s  [%s] k=%.2f" % (
                c["seg"], c["start"], c["a"], c["b"], c["support"], c["ksim"]))
        return stats
    except Exception as e:
        stats["error"] = str(e)
        log("[共识] 异常跳过：%s" % e)
        return stats
    finally:
        stats["ms"] = int((time.time() - t_start) * 1000)
        try:
            if "tmp_dir" in locals() and tmp_dir.exists():
                shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception:
            pass