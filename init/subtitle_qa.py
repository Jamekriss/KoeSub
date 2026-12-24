# -*- coding: utf-8 -*-
"""成片字幕自动 QA（数据证据，不靠感觉）。

用法：
  python init/subtitle_qa.py <outdir> [--domain normal|hentai] [--json]
输出每项指标与代表样例，并在 outdir 写 qa_report.txt。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections import Counter

ADULT_ZH = [
    "肉棒", "小穴", "射精", "精液", "淫纹", "贞操带", "雌性", "子宫", "乳头",
    "阴茎", "鸡巴", "肉穴", "中出", "潮吹", "发情", "绝顶", "小逼", "骚穴",
    "多汁",  # 直译 juicy；表番出现几乎必是误听/误译
]
KANA_RE = re.compile(r"[\u3040-\u30ff]{2,}")


def load_segments(outdir: str) -> tuple[list[dict], str | None]:
    files = glob.glob(os.path.join(outdir, "*.trace.json"))
    if not files:
        return [], None
    p = files[0]
    d = json.load(open(p, encoding="utf-8"))
    return list(d.get("segments") or []), p


def parse_ass_styles(outdir: str) -> dict:
    res = {"dialogues": 0, "styles": {}, "top_margin": 0, "has_bgm_style": False}
    files = glob.glob(os.path.join(outdir, "*.bilingual.ass"))
    if not files:
        return res
    c = Counter()
    for line in open(files[0], encoding="utf-8-sig", errors="replace"):
        if not line.startswith("Dialogue:"):
            continue
        res["dialogues"] += 1
        a = line.split(",", 9)
        if len(a) < 10:
            continue
        c[a[3]] += 1
        try:
            if int(a[7] or 0) > 0:
                res["top_margin"] += 1
        except Exception:
            pass
    res["styles"] = dict(c)
    res["has_bgm_style"] = any(k.startswith("BgmLyric") for k in c)
    return res


def evaluate(outdir: str, domain: str = "normal") -> dict:
    segs, trace = load_segments(outdir)
    empty, kana, same, long_seg, merged, overlap, bad_time, adult = [], [], [], [], [], [], [], []
    prev_end = None
    for i, s in enumerate(segs, 1):
        ja = str(s.get("ja") or "").strip()
        zh = str(s.get("zh") or "").strip()
        st, en = float(s.get("start_s") or 0), float(s.get("end_s") or 0)
        dur = en - st
        if not zh:
            empty.append((i, round(st, 2), ja))
        else:
            if re.fullmatch(r"[\u3040-\u30ffー、。！？…\s]+", zh):
                kana.append((i, round(st, 2), ja, zh))
            if KANA_RE.search(zh):
                kana.append((i, round(st, 2), ja, zh))
            if zh == ja:
                same.append((i, round(st, 2), ja, zh))
        if len(ja) >= 36 or len(zh) >= 36 or dur >= 8.0:
            long_seg.append((i, round(st, 2), round(dur, 2), len(ja), len(zh), ja, zh))
        def _n_turns(t: str) -> int:
            t = re.sub(r"[!?！？]+", "！", t)
            return len(re.findall(r"[。！]", t))
        n_turn = _n_turns(ja) + _n_turns(zh)
        if n_turn >= 3 or (_n_turns(ja) >= 2 and dur >= 3.0):
            merged.append((i, round(st, 2), round(dur, 2), ja, zh))
        if prev_end is not None and st < prev_end - 0.05:
            overlap.append((i, round(st, 2), round(prev_end, 2)))
        if en <= st or st < 0:
            bad_time.append((i, st, en))
        prev_end = en
        if domain == "normal":
            for w in ADULT_ZH:
                if w in zh or w in ja:
                    adult.append((i, round(st, 2), w, ja, zh))
                    break
    ass = parse_ass_styles(outdir)
    report = {
        "outdir": outdir,
        "domain": domain,
        "segments": len(segs),
        "trace": trace,
        "empty_zh": len(empty),
        "kana_in_zh": len(kana),
        "untranslated_same": len(same),
        "long_or_slow": len(long_seg),
        "multi_turn_suspect": len(merged),
        "overlap": len(overlap),
        "bad_time": len(bad_time),
        "normal_domain_adult_or_juicy_leak": len(adult),
        "ass": ass,
        "samples": {
            "empty": empty[:5],
            "kana": kana[:5],
            "same": same[:5],
            "long": long_seg[:10],
            "multi": merged[:10],
            "adult": adult[:10],
        },
    }
    report["pass"] = (
        report["segments"] > 0
        and report["empty_zh"] == 0
        and report["kana_in_zh"] == 0
        and report["untranslated_same"] == 0
        and report["overlap"] == 0
        and report["bad_time"] == 0
        and report["normal_domain_adult_or_juicy_leak"] == 0
        and (domain != "normal" or not ass.get("has_bgm_style"))
    )
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("outdir")
    ap.add_argument("--domain", default="normal", choices=["normal", "hentai"])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    rep = evaluate(a.outdir, a.domain)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(json.dumps({k: v for k, v in rep.items() if k not in ("samples", "ass")}, ensure_ascii=False, indent=2))
        print("ASS:", rep["ass"])
        for k, v in rep["samples"].items():
            if v:
                print(f"--- {k} ---")
                for x in v:
                    print(" ", x)
    txt = json.dumps(rep, ensure_ascii=False, indent=2)
    open(os.path.join(a.outdir, "qa_report.txt"), "w", encoding="utf-8").write(txt + "\n")


if __name__ == "__main__":
    main()