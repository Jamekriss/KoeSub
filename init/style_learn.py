# -*- coding: utf-8 -*-
"""字幕组参考字幕 vs 本流水线输出：对齐、对比、语料入库。

用法：
  python style_learn.py --series 示例作品 --tag S01E01 \
      --ref "参考_喵萌奶茶屋_←推荐.ass" \
      --ours "示例 S01E01...ass" \
      [--out-md docs/翻译对比_示例作品_S01E01.md] \
      [--out-tsv 测试素材/.../对比_S01E01.tsv] [--no-ingest]

做三件事：
  1. 解析 ASS：自动按时间把「含假名的一行」当原文、「无假名中文行」当译文配对
     （兼容推荐字幕组 JP/CH 双样式，也兼容本流水线的 JA/Default 双样式）；
  2. 用日文相似度 + 时间邻近代配对，统计识别漏句、译文一致率/近似率、长度比；
  3. 把推荐字幕的日↔中句对入库到：
       init/vocab/series/<番名>/reference_pairs.tsv
     供 style_memory 在下次翻译时检索作语气/用词参考（越积累越多）。
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(HERE / "vocab") not in sys.path:
    sys.path.insert(0, str(HERE / "vocab"))

KANA_RE = re.compile(r"[\u3040-\u30ff]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
TAG_RE = re.compile(r"\{[^}]*\}")
POLICY_FILE = HERE / "vocab" / "style" / "reference_policy.txt"


def load_reference_policy(path: Path | None = None) -> dict:
    """加载全局字幕组参考白名单/黑名单；格式见 reference_policy.txt。"""
    p = path or POLICY_FILE
    pol = {"allow_normal": [], "allow_hentai": [], "deny": []}
    section = None
    if not p.is_file():
        return pol
    for raw in p.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#"):
            continue
        if ln.startswith("[") and ln.endswith("]"):
            section = ln[1:-1].strip().lower()
            if section not in pol:
                pol[section] = []
            continue
        if section in pol:
            pol[section].append(ln)
    return pol


def check_reference_source(path: str | os.PathLike, policy: dict | None = None) -> tuple[bool, str]:
    """校验参考字幕是否来自白名单字幕组；命中禁用词或不在白名单 → 拒绝。
    返回 (allowed, 说明/命中的字幕组)。"""
    pol = policy or load_reference_policy()
    # 参考来源名单已取消（不再按字幕组区分）：无名单时不做来源过滤
    if not (pol.get("deny") or pol.get("allow_normal") or pol.get("allow_hentai")):
        return True, "未设置参考来源名单（不限字幕组）"
    hay = str(path).lower()
    for bad in pol.get("deny", []):
        if bad.lower() in hay:
            return False, f"命中禁用来源：{bad}"
    for grp in pol.get("allow_hentai", []):
        if grp.lower() in hay:
            return True, grp
    for grp in pol.get("allow_normal", []):
        if grp.lower() in hay:
            return True, grp
    return False, "未命中高质量字幕组白名单（未知来源）"


def _safe(name: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "_", str(name or "")).strip()
    return s[:80]


def _tsec(x: str) -> float:
    h, m, s = x.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def _clean_ass_text(t: str) -> str:
    t = TAG_RE.sub("", t or "")
    t = t.replace("\\N", "\n").replace("\\n", "\n")
    t = re.sub(r"\\h", " ", t)
    return t.strip()


def parse_ass_dialogues(path: str | os.PathLike) -> list[dict]:
    p = Path(path)
    raw = p.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp932"):
        try:
            txt = raw.decode(enc)
            break
        except Exception:
            continue
    else:
        txt = raw.decode("utf-8", "ignore")
    out = []
    for ln in txt.splitlines():
        if not ln.startswith("Dialogue:"):
            continue
        parts = ln[len("Dialogue:"):].split(",", 9)
        if len(parts) < 10:
            continue
        try:
            st, en = _tsec(parts[1]), _tsec(parts[2])
        except Exception:
            continue
        out.append({"start": st, "end": en, "style": parts[3].strip(),
                    "text": _clean_ass_text(parts[9])})
    return out


def _style_lang(style: str, text: str) -> str | None:
    """先按样式名判断日/中（解决「無理」「俺？」这类全汉字日文无假名的问题），再按文字兜底。"""
    st = (style or "").upper()
    if st == "JA" or "_JP" in st or st.startswith("JP") or st.endswith("JP"):
        return "ja"
    if "_CH" in st or st.startswith("CH") or st == "ZH" or st == "DEFAULT" or st in ("DEFAULT1", "DEFAULT2"):
        return "zh"
    if KANA_RE.search(text or ""):
        return "ja"
    if CJK_RE.search(text or ""):
        return "zh"
    return None


def _pairs_from_events(dialogues: list[dict], skip_styles=("Title", "Screen")) -> list[dict]:
    groups = {}
    for d in dialogues:
        if d["style"] in skip_styles:
            continue
        key = (round(d["start"], 2), round(d["end"], 2))
        groups.setdefault(key, []).append(d)
    pairs = []
    for (st, en), ds in sorted(groups.items()):
        ja_lines, zh_lines = [], []
        for d in ds:
            chunks = [x.strip() for x in (d["text"] or "").split("\n") if x.strip()]
            for c in chunks:
                lang = _style_lang(d["style"], c)
                if lang == "ja":
                    ja_lines.append(c)
                elif lang == "zh":
                    zh_lines.append(c)
        if ja_lines and zh_lines:
            pairs.append({"start": st, "end": en, "ja": ja_lines[0], "zh": zh_lines[0]})
    return pairs


def extract_pairs(path: str | os.PathLike, skip_styles=("Title", "Screen")) -> list[dict]:
    """按时间分组，抽 JP/ZH 句对（样式名优先，文字特征兜底）。"""
    return _pairs_from_events(parse_ass_dialogues(path), skip_styles)


def norm_ja(t: str) -> str:
    t = unicodedata.normalize("NFKC", str(t or ""))
    t = re.sub(r"[\s。、，,.!?！？…・ー〜~「」『』（）()\"'：:;；\-—]", "", t)
    return t


def norm_zh(t: str) -> str:
    t = unicodedata.normalize("NFKC", str(t or ""))
    return re.sub(r"[\s。、，,.!?！？…・ー〜~「」『』（）()\"'：:;；\-—]", "", t)


def sim(a: str, b: str) -> float:
    a, b = norm_ja(a), norm_ja(b)
    if not a or not b:
        return 0.0
    try:
        from rapidfuzz import fuzz
        return float(fuzz.ratio(a, b))
    except Exception:
        return SequenceMatcher(None, a, b).ratio() * 100.0


def align(ours: list[dict], ref: list[dict], max_time_gap: float = 8.0) -> tuple[list[dict], list[dict], list[dict]]:
    """贪心对齐：日文相似度为主 + 时间邻近；返回 (matched, missed_ref, extra_ours)。"""
    free = set(range(len(ref)))
    matched, extra = [], []
    # 先长句后短句，避免短句抢走同时间窗里更匹配的长句
    order = sorted(range(len(ours)), key=lambda i: len(norm_ja(ours[i]["ja"])), reverse=True)
    used_ours = set()
    for i in order:
        o = ours[i]
        best_j, best_score = None, -1.0
        for j in list(free):
            r = ref[j]
            dt = abs(o["start"] - r["start"])
            ov = min(o["end"], r["end"]) - max(o["start"], r["start"])
            if dt > max_time_gap and ov <= 0:
                continue
            js = sim(o["ja"], r["ja"])
            if dt <= 1.2:
                score = js + 6.0
            elif dt <= 3.0:
                score = js + 2.0
            else:
                score = js - min(20.0, dt * 0.6)
            if score > best_score:
                best_score, best_j = score, j
        if best_j is None:
            extra.append(o)
            continue
        r = ref[best_j]
        js = sim(o["ja"], r["ja"])
        dt = abs(o["start"] - r["start"])
        if js >= 55.0 or (js >= 35.0 and dt <= 2.5):
            free.remove(best_j)
            matched.append({"ours": o, "ref": r, "ja_sim": round(js, 1),
                            "zh_sim": round(sim(o["zh"], r["zh"]), 1),
                            "dt": round(o["start"] - r["start"], 2)})
            used_ours.add(i)
        else:
            extra.append(o)
    missed = [ref[j] for j in sorted(free)]
    # 其余未匹配的 ours 保持顺序
    extra_sorted = [o for i, o in enumerate(ours) if o in extra]
    matched.sort(key=lambda x: x["ours"]["start"])
    return matched, missed, extra_sorted


def ingest_reference(ref_pairs: list[dict], series: str, tag: str = "", source: str = "") -> tuple[int, int, Path]:
    """把推荐字幕句对追加到番剧本地语料（按归一化日文去重）。"""
    d = HERE / "vocab" / "series" / _safe(series)
    d.mkdir(parents=True, exist_ok=True)
    path = d / "reference_pairs.tsv"
    old_lines, seen = [], set()
    if path.is_file():
        for ln in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            if not ln.strip() or ln.lstrip().startswith("#"):
                continue
            parts = ln.split("\t")
            if len(parts) >= 2 and parts[0].strip() and parts[1].strip():
                seen.add(norm_ja(parts[0]))
                old_lines.append(ln)
    add = 0
    for p in ref_pairs:
        k = norm_ja(p["ja"])
        if not k or k in seen:
            continue
        seen.add(k)
        note = " ".join(x for x in (tag, source) if x).strip()
        old_lines.append(f"{p['ja'].strip()}\t{p['zh'].strip()}\t{note}")
        add += 1
    header = "# 字幕组参考句对（style_memory 检索使用）  ja\\tzh\\t来源\n"
    path.write_text(header + "\n".join(old_lines) + "\n", encoding="utf-8")
    return add, len(old_lines), path


def _fmt_tc(s: float) -> str:
    m, sec = divmod(int(round(s)), 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{sec:02d}"


def main(argv=None):
    ap = argparse.ArgumentParser(description="字幕组参考字幕 vs 本流水线输出 对比 + 语料入库")
    ap.add_argument("--series", required=True, help="番名（与 init/vocab/series/<番名> 对应）")
    ap.add_argument("--tag", default="", help="集数标签，如 S01E01")
    ap.add_argument("--ref", required=True, help="推荐字幕组 ASS")
    ap.add_argument("--ours", required=True, help="本流水线输出的双语 ASS")
    ap.add_argument("--out-md", default="", help="对比报告 Markdown 输出路径")
    ap.add_argument("--out-tsv", default="", help="逐句对照 TSV 输出路径")
    ap.add_argument("--no-ingest", action="store_true", help="不把参考句对写入本地语料")
    ap.add_argument("--ref-align", choices=["auto", "off"], default="auto",
                    help="参考字幕时间轴自动对齐（默认 auto；不再假设字幕时间轴天然匹配视频）")
    ap.add_argument("--ref-offset", type=float, default=None, help="手动指定参考时间偏移秒（参考时间+偏移=本流水线时间）")
    a = ap.parse_args(argv)

    _ok, _src = check_reference_source(a.ref)
    if not _ok:
        print(f"✗ 参考字幕来源未通过校验：{_src}")
        print("  规则：默认不限制参考字幕来源（字幕组名单已移除）")
        return 2
    print(f"参考来源校验通过：{_src}（{Path(a.ref).name}）")

    raw_ref_events = parse_ass_dialogues(a.ref)
    raw_our_events = parse_ass_dialogues(a.ours)
    _ref_off, _ref_score = 0.0, 1.0
    if a.ref_offset is not None:
        _ref_off, _ref_score = float(a.ref_offset), 1.0
        print(f"参考时间轴手动偏移：{_ref_off:+.2f}s")
    elif a.ref_align == "auto":
        try:
            import ref_align as _RA
            _ref_off, _ref_score, _rd = _RA.estimate_offset(raw_ref_events, raw_our_events, max_offset=3600.0)
            print(f"参考时间轴自动对齐：偏移 {_ref_off:+.2f}s，重合度 {_ref_score:.3f}（参考时间+偏移=本流水线时间）")
            if _ref_score < 0.35:
                print("⚠ 参考字幕与本流水线时间轴重合度低，疑似片源/剪辑不一致；禁止直接用于学习入库！")
                if not a.no_ingest:
                    return 3
        except Exception as _ae:
            print(f"参考时间轴自动对齐失败（按 0 偏移继续）：{_ae}")
            _ref_off, _ref_score = 0.0, 0.0
    if abs(_ref_off) > 0.001:
        raw_ref_events = [dict(d, start=d["start"] + _ref_off, end=d["end"] + _ref_off) for d in raw_ref_events]

    ref_pairs = _pairs_from_events(raw_ref_events)
    our_pairs = _pairs_from_events(raw_our_events)
    if not ref_pairs:
        print("✗ 参考字幕未解析出 JP/ZH 句对：", a.ref)
        return 2
    if not our_pairs:
        print("✗ 本流水线字幕未解析出 JP/ZH 句对：", a.ours)
        return 2

    matched, missed, extra = align(our_pairs, ref_pairs)
    n_match = len(matched)
    exact_zh = sum(1 for m in matched if norm_zh(m["ours"]["zh"]) == norm_zh(m["ref"]["zh"]))
    near_zh = sum(1 for m in matched if m["zh_sim"] >= 80.0)
    ja_ok = sum(1 for m in matched if m["ja_sim"] >= 90.0)
    ratios = []
    for m in matched:
        a_len, b_len = len(norm_zh(m["ours"]["zh"])), len(norm_zh(m["ref"]["zh"]))
        if b_len:
            ratios.append(a_len / b_len)
    avg_ratio = sum(ratios) / len(ratios) if ratios else 0.0
    avg_ja = sum(m["ja_sim"] for m in matched) / max(1, n_match)
    avg_zh = sum(m["zh_sim"] for m in matched) / max(1, n_match)

    print("=" * 60)
    print(f"参考句对：{len(ref_pairs)}   本流水线句对：{len(our_pairs)}   成功对齐：{n_match}")
    print(f"识别：日文相似度≥90 占对齐 {ja_ok}/{n_match}（{ja_ok / max(1, n_match) * 100:.1f}%），平均 {avg_ja:.1f}")
    print(f"  参考有而本流水线未对齐（疑似漏句/切句差异）：{len(missed)} 条")
    print(f"  本流水线多出：{len(extra)} 条")
    print(f"翻译：与字幕组完全相同 {exact_zh}/{n_match}（{exact_zh / max(1, n_match) * 100:.1f}%），"
          f"近似≥80 {near_zh}/{n_match}（{near_zh / max(1, n_match) * 100:.1f}%），平均字符相似 {avg_zh:.1f}")
    print(f"  译文长度比（本流水线/字幕组）：平均 {avg_ratio:.2f}")
    print("=" * 60)

    if a.out_md:
        p = Path(a.out_md)
        if not p.is_absolute():
            p = BASE / p
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            f"# 字幕组参考字幕 vs 本流水线对比：{a.series} {a.tag}".rstrip(),
            "",
            f"- 参考字幕：`{a.ref}`",
            f"- 参考时间轴：偏移 {_ref_off:+.2f}s，重合度 {_ref_score:.3f}（自动对齐，不假设天然匹配）",
            f"- 本流水线：`{a.ours}`",
            f"- 参考句对：{len(ref_pairs)}；本流水线句对：{len(our_pairs)}；对齐：{n_match}",
            f"- 识别：匹配句平均日文相似度 {avg_ja:.1f}；≥90 占 {ja_ok}/{n_match}；未对齐参考句 {len(missed)}；多出 {len(extra)}",
            f"- 翻译：完全相同 {exact_zh}/{n_match}（{exact_zh / max(1, n_match) * 100:.1f}%），"
            f"近似≥80 {near_zh}/{n_match}（{near_zh / max(1, n_match) * 100:.1f}%），平均字符相似 {avg_zh:.1f}",
            f"- 译文长度比（本流水线/字幕组）平均：{avg_ratio:.2f}",
            "",
            "## 未对齐的参考台词（疑似识别漏句/切句差异）",
            "",
        ]
        for r in missed[:60]:
            lines.append(f"- [{_fmt_tc(r['start'])}] {r['ja']} → {r['zh']}")
        if len(missed) > 60:
            lines.append(f"- …其余 {len(missed) - 60} 条见 TSV")
        lines += ["", "## 逐句对照（仅列译文不同或识别相似度<90 的行）", "",
                  "| 时间 | 字幕组日文 | 本流水线日文 | 字幕组译文 | 本流水线译文 | 日文相似 | 译文相似 |",
                  "|---|---|---|---|---|---:|---:|"]
        for m in matched:
            o, r = m["ours"], m["ref"]
            if norm_zh(o["zh"]) == norm_zh(r["zh"]) and m["ja_sim"] >= 90:
                continue
            lines.append("| %s | %s | %s | %s | %s | %.0f | %.0f |" % (
                _fmt_tc(o["start"]), r["ja"].replace("|", "／"), o["ja"].replace("|", "／"),
                r["zh"].replace("|", "／"), o["zh"].replace("|", "／"), m["ja_sim"], m["zh_sim"]))
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("对比报告：", p)

    if a.out_tsv:
        p = Path(a.out_tsv)
        if not p.is_absolute():
            p = BASE / p
        p.parent.mkdir(parents=True, exist_ok=True)
        rows = ["start\tend\tref_ja\tour_ja\tref_zh\tour_zh\tja_sim\tzh_sim\tstatus"]
        for m in matched:
            o, r = m["ours"], m["ref"]
            rows.append("\t".join([
                f"{o['start']:.2f}", f"{o['end']:.2f}", r["ja"], o["ja"], r["zh"], o["zh"],
                f"{m['ja_sim']:.0f}", f"{m['zh_sim']:.0f}", "matched"]))
        for r in missed:
            rows.append("\t".join([f"{r['start']:.2f}", f"{r['end']:.2f}", r["ja"], "", r["zh"], "", "", "", "missed_ref"]))
        for o in extra:
            rows.append("\t".join([f"{o['start']:.2f}", f"{o['end']:.2f}", "", o["ja"], "", o["zh"], "", "", "extra_ours"]))
        p.write_text("\n".join(rows) + "\n", encoding="utf-8-sig")
        print("逐句 TSV：", p)

    if not a.no_ingest:
        add, total, path = ingest_reference(ref_pairs, a.series, tag=a.tag, source=_src)
        print(f"语料入库：新增 {add} 条，累计 {total} 条 → {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())