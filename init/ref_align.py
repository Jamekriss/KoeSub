# -*- coding: utf-8 -*-
"""ref_align.py — 参考字幕时间轴自动对齐/校验（不假设字幕时间轴一定匹配视频）。

背景：参考字幕可能来自不同剪辑/片源/帧率，或测试片段是从关键帧前开始剪的，
直接把参考 ASS 按“原时间 - 片段起点”烧进对比视频会出现参考字幕整体早/晚几秒。
本模块只利用双方对白时间段（不依赖语言文字是否相同）自动估计全局偏移：
    参考时间 + offset ≈ 本流水线时间
做法：粗搜（±max_offset，步长 0.5s）+ 精修（±0.6s，步长 0.05s），
最大化平移后参考对白区间与本流水线对白区间的重叠时长 / 本流水线总对白时长。
若最佳重合度低于阈值，说明不是简单整体偏移（参考来源/剪辑严重不一致），
调用方应警告并禁止将该参考用于学习入库。

命令行：
  python ref_align.py --ref "参考.ass" --our "本流水线.ass" [--max-offset 3600] [--json]
  python ref_align.py --ref "参考.ass" --out-shift "参考_对齐.ass" [--offset -193.87]
"""
import argparse
import json
import re
import sys

TAG_RE = re.compile(r"\{[^}]*\}")


def _tsec(x):
    h, m, s = x.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _clean(t):
    return TAG_RE.sub("", t or "").replace("\\N", " ").replace("\\n", " ").replace("\\h", " ").strip()


def parse_events(path):
    raw = open(path, "rb").read()
    txt = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp932"):
        try:
            txt = raw.decode(enc)
            break
        except Exception:
            continue
    if txt is None:
        txt = raw.decode("utf-8", "ignore")
    out = []
    for ln in txt.splitlines():
        if not ln.startswith("Dialogue:"):
            continue
        p = ln[len("Dialogue:"):].split(",", 9)
        if len(p) < 10:
            continue
        try:
            st, en = _tsec(p[1]), _tsec(p[2])
        except Exception:
            continue
        style = p[3].strip()
        text = _clean(p[9])
        if not text or en <= st:
            continue
        if style.lower() in ("title", "screen", "sign", "signs", "op", "ed"):
            continue
        out.append({"start": st, "end": en, "style": style, "text": text})
    return out


def _merge(ivs):
    if not ivs:
        return []
    ivs = sorted(ivs)
    out = [list(ivs[0])]
    for a, b in ivs[1:]:
        if a <= out[-1][1] + 0.03:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _overlap(xs, ys):
    """两个已排序不重叠区间的重叠总时长。"""
    i = j = 0
    total = 0.0
    while i < len(xs) and j < len(ys):
        a = max(xs[i][0], ys[j][0])
        b = min(xs[i][1], ys[j][1])
        if b > a:
            total += b - a
        if xs[i][1] < ys[j][1]:
            i += 1
        else:
            j += 1
    return total


def estimate_offset(ref_events, our_events, max_offset=3600.0, min_dur=0.05):
    """返回 (offset, score, detail)。offset = 本流水线时间 - 参考时间（加到参考时间上）。"""
    ref = [(e["start"], e["end"]) for e in ref_events if e["end"] - e["start"] >= min_dur and e["end"] - e["start"] <= 20.0]
    our = _merge([(e["start"], e["end"]) for e in our_events if e["end"] - e["start"] >= min_dur])
    if not ref or not our:
        return 0.0, 0.0, {"ref": len(ref), "our": len(our), "reason": "empty"}
    our_total = sum(b - a for a, b in our)
    if our_total <= 0:
        return 0.0, 0.0, {"ref": len(ref), "our": len(our), "reason": "empty"}

    def score_at(off):
        shifted = _merge([(a + off, b + off) for a, b in ref])
        return _overlap(shifted, our) / our_total

    # 粗搜：0.5s 步长
    step = 0.5
    n = int(round(max_offset / step))
    best_off, best_sc = 0.0, -1.0
    for k in range(-n, n + 1):
        off = k * step
        sc = score_at(off)
        if sc > best_sc + 1e-9 or (abs(sc - best_sc) <= 1e-9 and abs(off) < abs(best_off)):
            best_sc, best_off = sc, off
    # 精修：±0.6s，0.05s 步长
    c0 = best_off
    for k in range(-12, 13):
        off = c0 + k * 0.05
        sc = score_at(off)
        if sc > best_sc + 1e-9 or (abs(sc - best_sc) <= 1e-9 and abs(off) < abs(best_off)):
            best_sc, best_off = sc, off
    return round(best_off, 2), round(best_sc, 4), {"ref": len(ref), "our": len(our), "our_dur": round(our_total, 2)}


def shift_ass(src, dst, offset):
    """把整个 ASS 的所有 Dialogue 事件平移 offset 秒（参考字幕叠加到本流水线时间轴）。"""
    raw = open(src, "rb").read()
    txt = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp932"):
        try:
            txt = raw.decode(enc)
            break
        except Exception:
            continue
    if txt is None:
        txt = raw.decode("utf-8", "ignore")

    def _fmt(t):
        t = max(0.0, t)
        cs = int(round(t * 100))
        h, cs = divmod(cs, 360000)
        m, cs = divmod(cs, 6000)
        s, cs = divmod(cs, 100)
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    out = []
    for ln in txt.splitlines():
        if not ln.startswith("Dialogue:"):
            out.append(ln)
            continue
        p = ln[len("Dialogue:"):].split(",", 9)
        if len(p) < 10:
            continue
        try:
            st, en = _tsec(p[1]) + offset, _tsec(p[2]) + offset
        except Exception:
            continue
        if en <= 0.02:
            continue
        p[1], p[2] = _fmt(st), _fmt(en)
        out.append("Dialogue:" + ",".join(p))
    open(dst, "w", encoding="utf-8-sig").write("\n".join(out) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="参考字幕时间轴自动对齐（不假设时间轴天然匹配）")
    ap.add_argument("--ref", required=True)
    ap.add_argument("--our", default="", help="本流水线 ASS；不给则只做 --out-shift 平移")
    ap.add_argument("--max-offset", type=float, default=3600.0, help="最大搜索偏移秒数（默认 ±3600）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out-shift", default="", help="把平移后的参考 ASS 写到该路径")
    ap.add_argument("--offset", type=float, default=None, help="手动指定偏移（配合 --out-shift）")
    a = ap.parse_args(argv)
    if a.offset is not None and a.out_shift:
        shift_ass(a.ref, a.out_shift, a.offset)
        print("已平移参考字幕 %.2fs -> %s" % (a.offset, a.out_shift))
        return 0
    if not a.our:
        ap.error("需要 --our，或同时给 --offset 与 --out-shift")
    ref = parse_events(a.ref)
    our = parse_events(a.our)
    off, sc, detail = estimate_offset(ref, our, a.max_offset)
    ok = sc >= 0.35
    if a.out_shift:
        shift_ass(a.ref, a.out_shift, off)
    if a.json:
        print(json.dumps({"offset": off, "score": sc, "ok": ok, **detail}, ensure_ascii=False))
    else:
        print("参考↔本流水线 时间轴偏移：%+.2fs（参考时间 + 偏移 = 本流水线时间）  重合度 %.3f  %s" % (
            off, sc, "OK" if ok else "低（参考与视频时间轴严重不一致，禁止用于学习入库）"))
    return 0 if ok else 3


if __name__ == "__main__":
    sys.exit(main())