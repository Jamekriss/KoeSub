# -*- coding: utf-8 -*-
"""通读式回炉审核（识别后 + 翻译后）。

规则（可复现、只看数据）：
A. 识别后从头读到尾：断句续接（上一句没说完、下一句助词/片假名残片开头）→ 合并；
   同集罕见片假名「ギルド」与反复出现的汉字「ギルド」不对齐 → 判为近音误听并回改。
B. 翻译后像读剧本逐句读：空译 / 假名残留 / 中文与日文逐字相同且含假名 /
   表番译文出现成人或「多汁」类直译污染 / 多句挤一行 → 判为不合格，标记回炉。
   中文结果写入 review 报告；可由上下文/词库修复的当场修复，其余列出证据交下一轮重识别。
"""
from __future__ import annotations

import json
import os
import re

import asr_postfix as AP

_ADULT = re.compile(r"肉棒|小穴|射精|淫纹|贞操带|多汁|雌性|潮吹|中出")


def review_asr(segs: list[dict], domain: str = "normal", outdir: str | None = None) -> tuple[list[dict], dict]:
    segs = [dict(s) for s in (segs or [])]
    n0 = len(segs)
    segs, n_merge = AP.merge_broken_continuations(segs)
    ep_rules = AP.derive_episode_rules([str(s.get("text") or s.get("ja") or "") for s in segs])
    n_aligned = 0
    if ep_rules:
        for s in segs:
            k = "text" if "text" in s else "ja"
            t, n = AP.fix_text(str(s.get(k) or ""), ep_rules)
            s[k] = t
            n_aligned += n
    # 残片检测：单假名/片假名开头且不是语气词、极短且无实义
    frag = []
    for i, s in enumerate(segs, 1):
        t = str(s.get("text") or s.get("ja") or "").strip()
        if t and len(t) <= 2 and re.fullmatch(r"[ぁ-んァ-ヶー?？!！]+", t) and t not in ("えっ", "あっ", "うん", "はい", "ええ", "おお", "ああ"):
            frag.append((i, t))
    rep = {
        "before": n0, "after": len(segs), "merged_continuations": n_merge,
        "episode_align_rules": ep_rules, "aligned_hits": n_aligned,
        "fragment_suspects": frag, "pass": (not frag),
    }
    if outdir:
        try:
            open(os.path.join(outdir, "review_asr.json"), "w", encoding="utf-8").write(
                json.dumps(rep, ensure_ascii=False, indent=2) + "\n")
        except Exception:
            pass
    return segs, rep


def review_translation(segs_ja: list[dict], segs_zh: list[dict], domain: str = "normal",
                       outdir: str | None = None) -> dict:
    issues = []
    n = min(len(segs_ja or []), len(segs_zh or []))
    for i in range(n):
        ja = str((segs_ja[i] or {}).get("text") or "").strip()
        zh = str((segs_zh[i] or {}).get("text") or "").strip()
        row = None
        if not zh:
            row = ("空译", ja, zh)
        elif re.fullmatch(r"[\u3040-\u30ffー、。！？…\s]+", zh) or re.search(r"[\u3040-\u30ff]{2,}", zh):
            row = ("假名残留", ja, zh)
        elif zh == ja and re.search(r"[\u3040-\u30ff]", ja):
            row = ("未翻译同文", ja, zh)
        elif domain == "normal" and _ADULT.search(zh):
            row = ("表番污染/直译怪词", ja, zh)
        elif len(re.findall(r"[。！？!?]", ja)) >= 3:
            row = ("多句挤一行", ja, zh)
        if row:
            issues.append({"i": i + 1, "kind": row[0], "ja": row[1], "zh": row[2]})
    rep = {"checked": n, "issues": len(issues), "samples": issues[:30], "pass": (len(issues) == 0)}
    if outdir:
        try:
            open(os.path.join(outdir, "review_translation.json"), "w", encoding="utf-8").write(
                json.dumps(rep, ensure_ascii=False, indent=2) + "\n")
        except Exception:
            pass
    return rep