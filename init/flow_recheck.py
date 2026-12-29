# -*- coding: utf-8 -*-
"""屏幕字回读补字：按 obs 里的每个文本框，把裁剪左右放宽后再识别一遍。

FlowOCR 的 det 框会收在有墨的地方，行首/行尾的字常被切在外面（「そうとか」读成「か」）。
这里拿同一帧、同一个框、左右各放宽两倍行高，用同一份 PP-OCR6 rec 模型重读；
只有「读出来更长、且包含原来的串」才认为补回了被切掉的字。

由 init\\flow_ocr.py 用 flowocr_runtime 的解释器拉起，本文件不直接对着项目 env 跑。

用法：
  python flow_recheck.py --video x.mp4 --obs screen.jsonl --srt screen-main.srt --out recheck.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np


def parse_srt(p: Path) -> list[dict]:
    txt = p.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    cues = []
    for blk in txt.strip().split("\n\n"):
        lines = [x for x in blk.split("\n") if x.strip()]
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        a, b = lines[1].split("-->")
        cues.append({"start": to_sec(a), "end": to_sec(b), "text": "".join(lines[2:]).strip()})
    return cues


def to_sec(s: str) -> float:
    s = s.strip().replace(",", ".")
    h, m, rest = s.split(":")
    return int(h) * 3600 + int(m) * 60 + float(rest)


def load_obs(p: Path) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    with p.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            t = o.get("t_us")
            if t is None or not o.get("text"):
                continue
            out.setdefault(int(t), []).append({"box": o.get("box"), "text": o["text"],
                                               "conf": o.get("conf", 0.0)})
    return out


def sim(a: str, b: str) -> float:
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--obs", required=True)
    ap.add_argument("--srt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-grow", type=float, default=2.0, help="左右最多放宽几倍行高")
    ap.add_argument("--min-score", type=float, default=0.75)
    args = ap.parse_args()

    models = os.environ.get("FLOWOCR_MODELS", "")
    model = os.path.join(models, "PP-OCRv6_medium_rec_onnx", "inference_argmax2.onnx")
    if not os.path.isfile(model):
        print(f"[回读] 找不到 rec 模型：{model}")
        return 2
    from flowocr.extract.recort import OrtRec
    rec = OrtRec(model=model, vertical=True)

    cues = parse_srt(Path(args.srt))
    obs = load_obs(Path(args.obs))
    times = sorted(obs)
    if not cues or not times:
        Path(args.out).write_text(json.dumps({"cues": []}, ensure_ascii=False), encoding="utf-8")
        return 0

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        print("[回读] 打不开视频")
        return 2

    def frame_at(sec: float):
        cap.set(cv2.CAP_PROP_POS_MSEC, sec * 1000.0)
        ok, img = cap.read()
        return img if ok else None

    def nearest_t(sec: float) -> int | None:
        want = int(sec * 1e6)
        lo, hi = 0, len(times) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if times[mid] < want:
                lo = mid + 1
            else:
                hi = mid
        cand = [times[max(0, lo - 1)], times[lo]]
        return min(cand, key=lambda t: abs(t - want))

    changed = 0
    out_cues = []
    cache: dict[tuple, str] = {}
    done: set[tuple[str, str]] = set()
    for ci, c in enumerate(cues):
        text = c["text"]
        # 一条 cue 里长句可能跨页，取首/中/尾三个采样点
        samples = [c["start"] + 0.6, (c["start"] + c["end"]) / 2, max(c["start"] + 0.8, c["end"] - 0.8)]
        for sec in samples:
            t = nearest_t(sec)
            boxes = obs.get(t, [])
            # 跳过被整行大框包住的「半句」小框（打字机逐字出现时的中间态事件）：
            # 放宽这个“半句”框会把后面已经出现的字一起读进来，造成「好呀好呀…」「这下子下子…」这类重复补字。
            def _partial(b):
                if not b.get("box"):
                    return True
                bt = (b.get("text") or "").strip()
                bx1, by1, bx2, by2 = [int(v) for v in b["box"]]
                for o in boxes:
                    if o is b or not o.get("box"):
                        continue
                    ot = (o.get("text") or "").strip()
                    if not ot:
                        continue
                    # 同一帧还有另一个不同的文本框，且两个框的文字都只是整句的一部分：
                    # 这是打字机逐字出现时的中间态（两个半句框），不能拿任一半句去放宽重读整行。
                    if ot != bt and ot in text and bt in text:
                        return True
                    ox1, oy1, ox2, oy2 = [int(v) for v in o["box"]]
                    if (ox1 <= bx1 + 2 and oy1 <= by1 + 2 and ox2 >= bx2 - 2 and oy2 >= by2 - 2
                            and len(ot) > len(bt) and bt in ot):
                        return True
                return False

            img = None
            for b in boxes:
                if len(b["text"]) < 4 or not b["box"]:
                    continue
                if b["text"] not in text:
                    continue
                if _partial(b):
                    continue
                x1, y1, x2, y2 = [int(v) for v in b["box"]]
                h = max(1, y2 - y1)
                if h > 2.5 * max(1, x2 - x1):        # 竖排条不扩左右，容易把邻列带进来
                    continue
                key = (round(sec, 1), tuple(b["box"]))
                if key in cache:
                    continue
                if img is None:
                    img = frame_at(sec)
                    if img is None:
                        break
                pad = int(h * args.max_grow)
                cx1, cy1 = max(0, x1 - pad), max(0, y1 - max(2, h // 8))
                cx2, cy2 = min(img.shape[1], x2 + pad), min(img.shape[0], y2 + max(2, h // 8))
                crop = img[cy1:cy2, cx1:cx2]
                if crop.size == 0:
                    continue
                try:
                    r = rec.predict([np.ascontiguousarray(crop)])[0]
                except Exception as e:
                    print(f"[回读] rec 失败：{e}")
                    break
                new = (r.get("rec_text") or "").strip()
                score = float(r.get("rec_score") or 0)
                cache[key] = new
                old = b["text"]
                if score < args.min_score or not new or new == old:
                    continue
                # 只认「原串是子串、且多出来的是实字」：修的是被 det 切掉的行首/行尾，
                # 不接受换字（そうだけど→そうだはど）、也不接受只多一个「て」这种尾巴
                grew = len(new) - len(old)
                if grew < 2 or old not in new:
                    continue
                if new.endswith(old):
                    added = new[:grew]
                elif new.startswith(old):
                    added = new[-grew:]
                else:
                    continue
                # 多出来的内容若本来就出现在原串里，是逐字残影/重复框造成的假补字
                if len(added) >= 2 and added in old:
                    continue
                solid = [ch for ch in added if ch not in "~〜ー…‥・,.、。()（）「」“”\"'『』"]
                if len(solid) < 2:
                    # 允许只补回行首/行尾引号（「」“”""『』）：det 框常把边界引号切掉
                    if not added or any(ch not in "「」“”\"'『』" for ch in added):
                        continue
                if (old, new) in done:      # 同一条 cue 的多个采样点别重复补同一处
                    continue
                done.add((old, new))
                text = text.replace(old, new, 1)
                changed += 1
                print(f"[回读] {sec:7.2f}s  {b['text']}  →  {new}")
        out_cues.append({"i": ci, "text": text})

    cap.release()
    rec.close()
    Path(args.out).write_text(json.dumps({"cues": out_cues, "changed": changed}, ensure_ascii=False),
                              encoding="utf-8")
    print(f"[回读] 补字 {changed} 处")
    return 0


if __name__ == "__main__":
    sys.exit(main())