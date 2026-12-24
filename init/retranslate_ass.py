# -*- coding: utf-8 -*-
"""只重跑翻译：读取现有双语 ASS（JA + Default 双事件），保留时间轴/样式/日文，
用当前翻译模型 + 本地风格记忆重新翻译中文行，输出新 ASS，用于 A/B 对比。

用法：
  python retranslate_ass.py "<旧双语.ass>" --out "<新.ass>" [--series 示例作品]
                            [--mt gal37vk] [--preset 11] [--batch 8] [--no-style]
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(HERE / "vocab") not in sys.path:
    sys.path.insert(0, str(HERE / "vocab"))

TAG_RE = re.compile(r"\{[^}]*\}")


def _tsec(x: str) -> float:
    h, m, s = x.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _plain_ass_text(t: str) -> str:
    return TAG_RE.sub("", t or "").replace("\\N", "\n").replace("\\n", "\n").strip()


def _esc_ass_text(t: str) -> str:
    t = str(t or "").strip().replace("\r", "")
    return t.replace("\n", "\\N")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("ass")
    ap.add_argument("--out", required=True)
    ap.add_argument("--series", default="")
    try:
        import settings as _CFG
        _def_mt, _def_preset, _def_batch = _CFG.default("translate_model", "gal37vk"), str(_CFG.default("translate_preset", "11")), int(_CFG.default("batch", 8))
    except Exception:
        _def_mt, _def_preset, _def_batch = "gal37vk", "11", 8
    ap.add_argument("--mt", default=_def_mt)
    ap.add_argument("--preset", default=_def_preset)
    ap.add_argument("--batch", type=int, default=_def_batch)
    ap.add_argument("--no-style", action="store_true")
    a = ap.parse_args(argv)

    if a.no_style:
        os.environ["SUBAUTO_STYLE_MEMORY"] = "0"
    asr_rules = []
    if a.series:
        try:
            import style_memory as SM
            SM.set_active_series(a.series)
        except Exception:
            pass
        try:
            import series_terms as ST
            ST.load_for_source(a.ass, a.series)
        except Exception as _e:
            print("[词库] 加载跳过：", _e)
        try:
            import asr_postfix as AP
            asr_rules = AP.load_rules(a.ass, a.series)
        except Exception as _e:
            print("[ASR纠正] 加载跳过：", _e)

    import sub as S
    src = Path(a.ass)
    lines = src.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    events = []  # (line_index, parts, style)
    ja_items, zh_items = [], []
    for i, ln in enumerate(lines):
        if not ln.startswith("Dialogue:"):
            continue
        parts = ln[len("Dialogue:"):].split(",", 9)
        if len(parts) < 10:
            continue
        style = parts[3].strip()
        text = _plain_ass_text(parts[9])
        if style == "JA":
            ja_items.append((i, parts, text))
        elif style in ("Default", "Default1", "Default2"):
            zh_items.append((i, parts, text))
    if not ja_items:
        print("✗ 找不到 JA 样式的日文事件")
        return 2
    if len(ja_items) != len(zh_items):
        print("⚠ 日文事件 %d 与中文事件 %d 数量不同，按时间就近配对" % (len(ja_items), len(zh_items)))

    # 按时间配对：默认 JA 与 Default 成对同时间同顺序
    zh_by_key = {}
    for idx, parts, text in zh_items:
        key = (round(_tsec(parts[1]), 2), round(_tsec(parts[2]), 2))
        zh_by_key.setdefault(key, []).append((idx, parts, text))
    pairs = []  # (ja_idx, zh_line_idx, zh_parts, ja_text)
    used_zh = set()
    for ji, jparts, jtext in ja_items:
        key = (round(_tsec(jparts[1]), 2), round(_tsec(jparts[2]), 2))
        cand = [x for x in zh_by_key.get(key, []) if x[0] not in used_zh]
        if not cand:
            # 时间略有偏差时找最近的一条
            jt = _tsec(jparts[1])
            rem = [x for lst in zh_by_key.values() for x in lst if x[0] not in used_zh]
            if rem:
                cand = [min(rem, key=lambda x: abs(_tsec(x[1][1]) - jt))]
        if cand:
            zi, zparts, _ = cand[0]
            used_zh.add(zi)
            pairs.append((ji, zi, zparts, jtext))
    print("待重译 %d 句（批量 %d，模型 %s，预设 %s，风格记忆=%s）" %
          (len(pairs), a.batch, a.mt, a.preset, "关" if a.no_style else "开"))
    # 与正式流水线一致：翻译前先用番剧 asr_fix.tsv/terms.tsv 修正日文错听
    n_asr_fix = 0
    if asr_rules:
        fixed_pairs = []
        for ji, zi, zparts, jtext in pairs:
            ftext, nfix = AP.fix_text(jtext, asr_rules)
            if nfix and ftext != jtext:
                n_asr_fix += 1
            fixed_pairs.append((ji, zi, zparts, ftext))
        pairs = fixed_pairs
        print("  ASR 规则 %d 条，修正日文 %d 句" % (len(asr_rules), n_asr_fix))
    segs = [{"start": 0.0, "end": 1.0, "text": jtext} for _, _, _, jtext in pairs]
    t0 = time.time()
    tr = S.Translator(a.mt, preset=a.preset)
    try:
        zh = S.translate_segs(segs, tr, batch=a.batch)
    finally:
        try:
            tr.close()
        except Exception:
            pass
        try:
            import llama_srv as LS
            LS.shutdown_all(log=print)
        except Exception:
            pass
    new_lines = list(lines)
    n_rep = 0
    for (ji, zi, zparts, _jtext), z in zip(pairs, zh):
        txt = _esc_ass_text(z.get("text") or "")
        prefix = "Dialogue:" + ",".join(zparts[:9]) + ","
        new_lines[zi] = prefix + txt
        # 日文行也被 asr 规则修正过时，同步写回（保持时间轴/样式不变）
        old_ja = _plain_ass_text(lines[ji][len("Dialogue:"):].split(",", 9)[9])
        if _jtext != old_ja:
            jparts = lines[ji][len("Dialogue:"):].split(",", 9)
            new_lines[ji] = "Dialogue:" + ",".join(jparts[:9]) + "," + _esc_ass_text(_jtext)
        n_rep += 1
    # 清理旧文件里本脚本不认识的 dialogue 中文样式? 保持原样
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    print("完成：重译 %d 句，耗时 %.1fs → %s" % (n_rep, time.time() - t0, out))
    return 0


if __name__ == "__main__":
    sys.exit(main())