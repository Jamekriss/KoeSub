# -*- coding: utf-8 -*-
"""强组合识别：C2 主识别 + Haas 全量回听 + TW/V2 分歧复核。

用法:
  python init/asr_combo.py --wav <16k mono wav> --out <combo.json> [--no-moss]
产出: {"segments":[{start,end,text,src}], "engine_raw":..., "stats":...}
"""
from __future__ import annotations
import argparse, difflib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
import settings as _st

BASE = Path(__file__).resolve().parent.parent
INIT = Path(__file__).resolve().parent
_CUR_ENV = Path(sys.executable).resolve().parent.parent
ENV = BASE / "env" / "Scripts" / "python.exe"
if not ENV.exists():
    ENV = Path(sys.executable)
ENV_COHERE = BASE / "env_cohere" / "Scripts" / "python.exe"
if not ENV_COHERE.exists() and (_CUR_ENV.parent / "env_cohere").exists():
    ENV_COHERE = _CUR_ENV.parent / "env_cohere" / "Scripts" / "python.exe"
FFMPEG = _st.model_path("runtime", "ffmpeg.exe")
HAAS_EXE = _st.model_path("asr", "00_工具", "CrispASR", "crispasr.exe")
HAAS_MODEL = _st.model_path("asr", "04_Haas系", "Haas-ja-v1.0", "haas-ja-v1.0-f16.gguf")
W_ROOT = _st.model_path("asr", "02_Whisper系")


def norm(s: str) -> str:
    return re.sub(r"[^\u3040-\u30ff\u3400-\u9fffA-Za-z0-9]", "", str(s or ""))


def sim(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def has_loop(s: str) -> bool:
    n = norm(s)
    return bool(re.search(r"(.{2,6})\1{2,}", n)) or bool(re.search(r"(.{1,2})\1{5,}", n))


def _best_text(segs: list[dict], s: float, e: float) -> tuple[str, float]:
    """只取与该时间段 IoU 最高的单个引擎段，返回 (文本, IoU)。避免边界重叠把邻句拼进来。"""
    if not segs:
        return "", 0.0
    best = (-1.0, "")
    d = max(0.01, e - s)
    for x in segs:
        xs, xe = float(x.get("start", 0)), float(x.get("end", 0))
        inter = max(0.0, min(e, xe) - max(s, xs))
        if inter <= 0:
            continue
        iou = inter / max(0.01, max(e, xe) - min(s, xs))
        cov = inter / d
        score = max(iou, cov * 0.9)
        if score > best[0]:
            best = (score, str(x.get("text", "")).strip())
    if best[0] < 0.45:
        return "", best[0]
    return best[1], best[0]


def merge_segments(primary: list[dict], engines: dict[str, list[dict]], log=print) -> tuple[list[dict], dict]:
    """按句融合：C2 骨架保留标点/时间；Haas/TW/V2/MOSS 只在分歧句或循环/怪句时投票替换。"""
    out = []
    stats = {"total": 0, "kept_c2": 0, "replaced_haas": 0, "replaced_tw": 0, "replaced_v2": 0, "replaced_moss": 0}
    for p in primary:
        s, e = float(p["start"]), float(p["end"])
        c2 = str(p.get("text", "")).strip()
        cands = {}
        c2n = norm(c2)
        for k, segs in engines.items():
            txt, cov = _best_text(segs, s, e)
            txt = norm(txt)
            if not txt:
                continue
            # 换模型后长度差太大通常是边界切分不同，不参与投票
            if len(txt) < max(2, int(len(c2n) * 0.55)) or len(txt) > int(len(c2n) * 1.65 + 4):
                continue
            cands[k] = txt
        chosen_src, chosen = "c2", c2
        # 1) 多引擎共识：至少两个独立引擎更接近彼此而非 C2
        sec = [k for k in ("haas", "tw", "v2", "moss") if k in cands]
        vote = None
        for i in range(len(sec)):
            for j in range(i + 1, len(sec)):
                a, b = sec[i], sec[j]
                sab = sim(cands[a], cands[b])
                if sab >= 0.64 and sim(c2n, cands[a]) + 0.06 < sab and sim(c2n, cands[b]) + 0.06 < sab:
                    # 避免两模型同时漏掉/变短（长度差太大不采用）
                    la, lb = len(cands[a]), len(cands[b])
                    if min(la, lb) / max(1, max(la, lb)) >= 0.60:
                        pref = "tw" if a == "tw" or b == "tw" else a
                        vote = (pref, sab)
                        break
            if vote:
                break
        if vote:
            k = vote[0]
            chosen_src, chosen = k, cands[k]
        else:
            # 2) C2 自身重复/循环，或与 Haas+TW 都差距大，且某个次引擎更像正常话
            h = cands.get("haas", "")
            tw = cands.get("tw", "")
            if has_loop(c2):
                opts = [(k, cands[k]) for k in ("haas", "tw", "v2", "moss") if k in cands and not has_loop(cands[k])]
                if opts:
                    # 优先 TW（有标点、内容完整），否则 Haas
                    opts.sort(key=lambda kv: (0 if kv[0] == "tw" else 1 if kv[0] == "haas" else 2))
                    chosen_src, chosen = opts[0]
            elif h and tw and sim(h, tw) >= 0.60 and sim(c2n, h) < 0.62 and sim(c2n, tw) < 0.62:
                chosen_src, chosen = "tw", tw
            elif h and len(norm(h)) >= len(c2n) * 0.55 and sim(c2n, h) < 0.55 and sim(h, tw) > sim(c2n, tw):
                chosen_src, chosen = "haas", h
        # 保留 C2 的标点风格：如果选的是无标点 Haas，而 TW 与其内容接近，优先 TW；否则保留 Haas 原文
        if chosen_src == "haas" and "tw" in cands and sim(chosen, cands["tw"]) >= 0.72 and len(cands["tw"]) <= len(chosen) * 1.35:
            chosen_src, chosen = "tw", cands["tw"]
        if chosen_src == "c2":
            stats["kept_c2"] += 1
        else:
            stats["replaced_" + chosen_src] = stats.get("replaced_" + chosen_src, 0) + 1
            log(f"      [融合] {s:.1f}-{e:.1f} C2:{c2[:24]} → {chosen_src.upper()}:{chosen[:24]}")
        stats["total"] += 1
        out.append({"start": round(s, 3), "end": round(e, 3), "text": chosen, "src": chosen_src})
    return out, stats


def _run_cohere(wav: Path, outdir: Path) -> list[dict]:
    out = outdir / "c2.json"
    r = subprocess.run([str(ENV_COHERE), "-X", "utf8", str(INIT / "cohere_asr.py"), "--wav", str(wav), "--out", str(out)],
                       cwd=str(BASE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       encoding="utf-8", errors="replace")
    print((r.stdout or "")[-500:], flush=True)
    if not out.exists():
        raise RuntimeError("Cohere 识别失败")
    return json.load(open(out, encoding="utf-8"))["segments"]


def _run_haas(wav: Path, outdir: Path) -> list[dict]:
    # CrispASR 不认中文路径：复制到 ASCII 临时路径
    tmp = BASE / "tests" / "tmp_haas" / "combo"
    tmp.mkdir(parents=True, exist_ok=True)
    aw = tmp / "combo_audio.wav"
    shutil.copyfile(wav, aw)
    r = subprocess.run([str(HAAS_EXE), "-m", str(HAAS_MODEL), "-l", "ja", "-sp", "-ml", "28", str(aw)],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    txt = r.stdout or ""
    (outdir / "haas.log").write_text(txt, encoding="utf-8")
    segs = []
    pat = re.compile(r"^\[(\d+):(\d+):([\d.]+)\s*-->\s*(\d+):(\d+):([\d.]+)\]\s*(.*)$")
    for ln in txt.splitlines():
        m = pat.match(ln.strip())
        if not m:
            continue
        h1, m1, s1, h2, m2, s2, te = m.groups()
        a = int(h1) * 3600 + int(m1) * 60 + float(s1)
        b = int(h2) * 3600 + int(m2) * 60 + float(s2)
        if te.strip():
            segs.append({"start": round(a, 3), "end": round(b, 3), "text": te.strip()})
    return segs


def _run_whisper(wav: Path, outdir: Path, model_key: str) -> list[dict]:
    sub = {"tw": r"tw\models", "v2": "pengzhendong-large-v2-ct2"}[model_key]
    code = r'''
import sys, os, json
from pathlib import Path
import settings as _st
BASE=Path.cwd(); INIT=BASE/"init"
for d in (str(BASE/"env"/"Lib"/"site-packages"/"torch"/"lib"), str(_st.model_path("runtime", "gpu_libs"))):
    if os.path.isdir(d):
        try: os.add_dll_directory(d)
        except Exception: pass
        os.environ["PATH"]=d+os.pathsep+os.environ.get("PATH","")
from faster_whisper import WhisperModel
wav, mdir, out = sys.argv[1], sys.argv[2], sys.argv[3]
m=WhisperModel(mdir, device="cuda", compute_type="float16", cpu_threads=4, num_workers=1)
it, info=m.transcribe(wav, language="ja", beam_size=5, vad_filter=False,
    condition_on_previous_text=False, word_timestamps=False,
    no_speech_threshold=0.6, log_prob_threshold=-1.0, compression_ratio_threshold=2.4)
segs=[{"start":round(float(s.start),3),"end":round(float(s.end),3),"text":str(s.text or "").strip()} for s in it if str(s.text or "").strip()]
json.dump({"segments":segs}, open(out,"w",encoding="utf-8"), ensure_ascii=False, indent=1)
'''
    script = outdir / f"_run_{model_key}.py"
    script.write_text(code, encoding="utf-8")
    out = outdir / f"{model_key}.json"
    r = subprocess.run([str(ENV), "-X", "utf8", str(script), str(wav), str(W_ROOT / sub), str(out)],
                       cwd=str(BASE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       encoding="utf-8", errors="replace")
    print((r.stdout or "")[-400:], flush=True)
    if not out.exists():
        raise RuntimeError(f"{model_key} 识别失败")
    return json.load(open(out, encoding="utf-8"))["segments"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="视频或音频")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--out", default="", help="合并后 JSON 路径，默认 outdir/combo_segments.json")
    ap.add_argument("--no-tw", action="store_true")
    ap.add_argument("--no-v2", action="store_true")
    a = ap.parse_args()
    inp = Path(a.input)
    outdir = Path(a.outdir); outdir.mkdir(parents=True, exist_ok=True)
    wav = outdir / "audio16.wav"
    t0 = time.time()
    subprocess.run([str(FFMPEG), "-y", "-v", "error", "-i", str(inp), "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
    print(f"[组合] 抽取音频 {time.time()-t0:.1f}s", flush=True)
    t = time.time(); c2 = _run_cohere(wav, outdir); print(f"[组合] C2 {time.time()-t:.1f}s 段={len(c2)}", flush=True)
    t = time.time(); haas = _run_haas(wav, outdir); print(f"[组合] Haas {time.time()-t:.1f}s 段={len(haas)}", flush=True)
    engines = {"haas": haas}
    if not a.no_tw:
        t = time.time(); tw = _run_whisper(wav, outdir, "tw"); engines["tw"] = tw
        print(f"[组合] TW {time.time()-t:.1f}s 段={len(tw)}", flush=True)
    if not a.no_v2:
        t = time.time(); v2 = _run_whisper(wav, outdir, "v2"); engines["v2"] = v2
        print(f"[组合] V2 {time.time()-t:.1f}s 段={len(v2)}", flush=True)
    merged, stats = merge_segments(c2, engines, log=print)
    outp = Path(a.out) if a.out else outdir / "combo_segments.json"
    json.dump({"segments": merged, "stats": stats, "raw_counts": {k: len(v) for k, v in engines.items()},
               "c2_count": len(c2), "sec": round(time.time() - t0, 1)},
              open(outp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[组合] 完成 {time.time()-t0:.1f}s 共 {len(merged)} 段 替换={stats}", flush=True)


if __name__ == "__main__":
    main()