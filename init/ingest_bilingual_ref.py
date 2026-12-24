# -*- coding: utf-8 -*-
"""个人高质量里番双语字幕批量入库工具。

只读取双语 ASS 里的对白句对（JP/CN、逐角色 JP - */CN - *、ED-JP/ED-CN），
过滤 屏字/Screen/Title/Staff/Subhead 等非对白样式，避免屏字污染物语。
产物：
  1. init/vocab/series/<系列>/reference_pairs.tsv  —— 全量、按归一化日文去重（供同系列续作检索）
  2. init/vocab/style/reference_pairs.tsv          —— 全局精选（每系列 60 条，控制检索耗时）
  3. 学习报告 docs/个人高质量里番翻译学习报告.md
"""
from __future__ import annotations

import argparse
import collections
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(HERE))
from style_learn import parse_ass_dialogues, norm_ja, norm_zh, check_reference_source  # noqa: E402

DEFAULT_ROOT = BASE / "参考字幕" / "个人高质量_种族骑士团"
SKIP_PREFIX = ("screen", "屏字", "屏幕", "title", "staff", "subhead", "sub", "op", "ed")
JA_STYLE = re.compile(r"^(?:JA|JP|JAPANESE)(?:\s*[-_ ].*)?$", re.I)
ZH_STYLE = re.compile(r"^(?:CN|CH|ZH|CHS|SC|CHINESE)(?:\s*[-_ ].*)?$", re.I)
KANA = re.compile(r"[\u3040-\u30ff]")
CJK = re.compile(r"[\u4e00-\u9fff]")


def _safe(name: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "_", str(name or "")).strip()
    return s[:80]


def _is_skip(style: str) -> bool:
    s = (style or "").strip().lower()
    if not s:
        return True
    if s.startswith(SKIP_PREFIX) and not s.startswith(("ed-jp", "ed-cn", "op-jp", "op-cn")):
        return True
    if any(k in s for k in ("screen", "屏", "title", "staff")):
        return True
    return False


def _lang(style: str, text: str) -> str | None:
    st = (style or "").strip()
    low = st.lower()
    # 先处理歌词/双语的 ED-JP / ED-CN
    if low.endswith("-jp") or low.endswith("-ja") or low.endswith("_jp"):
        return "ja"
    if low.endswith("-cn") or low.endswith("-zh") or low.endswith("_cn"):
        return "zh"
    if JA_STYLE.match(st):
        return "ja"
    if ZH_STYLE.match(st):
        return "zh"
    # 兜底：假名判日，汉字判中
    if KANA.search(text or ""):
        return "ja"
    if CJK.search(text or ""):
        return "zh"
    return None


def _clean_text(s: str) -> str:
    s = (s or "").replace("\u3000", " ").strip()
    s = re.sub(r"\s+", " ", s)
    return s


def _valid_pair(ja: str, zh: str) -> bool:
    if not ja or not zh:
        return False
    if len(ja) < 2 or len(zh) < 2 or len(ja) > 90 or len(zh) > 90:
        return False
    if not KANA.search(ja):
        return False
    if not CJK.search(zh):
        return False
    if KANA.search(zh):
        return False
    if norm_ja(ja) == norm_ja(zh):
        return False
    # 过滤纯字幕注释/符号/拉丁歌词
    if len(CJK.findall(zh)) < 2:
        return False
    return True


def extract_pairs_from_file(path: Path) -> list[tuple[str, str]]:
    events = []
    for d in parse_ass_dialogues(path):
        if _is_skip(d["style"]):
            continue
        txt = _clean_text(d["text"])
        if not txt:
            continue
        lang = _lang(d["style"], txt)
        if not lang:
            continue
        events.append({**d, "lang": lang, "text": txt})
    groups = collections.defaultdict(lambda: {"ja": [], "zh": []})
    for e in events:
        key = (round(e["start"], 2), round(e["end"], 2))
        groups[key][e["lang"]].append(e["text"])
    pairs = []
    for _key, g in sorted(groups.items()):
        if not g["ja"] or not g["zh"]:
            continue
        ja = " ".join(g["ja"]).strip()
        zh = " ".join(g["zh"]).strip()
        if _valid_pair(ja, zh):
            pairs.append((ja, zh))
    # 同时间戳没配上的（逐角色样式时间略有出入）：按重叠度兜底配对
    if not pairs:
        ja_ev = [e for e in events if e["lang"] == "ja"]
        zh_ev = [e for e in events if e["lang"] == "zh"]
        for j in ja_ev:
            best = None
            for z in zh_ev:
                ov = min(j["end"], z["end"]) - max(j["start"], z["start"])
                if ov > 0.08 and (best is None or ov > best[0]):
                    best = (ov, z)
            if best and _valid_pair(j["text"], best[1]["text"]):
                pairs.append((j["text"], best[1]["text"]))
    return pairs


def _load_existing_pairs(path: Path) -> tuple[list[str], set[str]]:
    lines, seen = [], set()
    if path.is_file():
        for ln in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            if not ln.strip() or ln.lstrip().startswith("#"):
                continue
            parts = ln.split("\t")
            if len(parts) >= 2 and parts[0].strip() and parts[1].strip():
                k = norm_ja(parts[0])
                if k in seen:
                    continue
                seen.add(k)
                lines.append(ln)
    return lines, seen


def main(argv=None):
    ap = argparse.ArgumentParser(description="个人高质量里番双语字幕 → 句库入库")
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--global-per-series", type=int, default=60)
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root)
    if not root.is_dir():
        print("✗ 参考目录不存在：", root)
        return 2
    ok, src = check_reference_source(root)
    if not ok:
        print("✗ 来源未通过白名单校验：", src)
        return 2
    print(f"来源校验通过：{src}（{root}）")

    files = sorted(root.rglob("*.ass"))
    stats = []
    series_uniq = collections.defaultdict(list)
    series_seen = collections.defaultdict(set)
    series_files = collections.Counter()
    for p in files:
        rel = p.relative_to(root)
        series = _safe(rel.parts[0] if len(rel.parts) > 1 else p.stem)
        try:
            pairs = extract_pairs_from_file(p)
        except Exception as e:
            print(f"  ! 解析失败 {p.name}: {e}")
            continue
        if not pairs:
            continue
        uniq, seen = [], set()
        for ja, zh in pairs:
            k = norm_ja(ja)
            if k and k not in seen:
                seen.add(k)
                uniq.append((ja, zh))
        stats.append((series, p.name, len(pairs), len(uniq), rel.name))
        series_files[series] += 1
        for ja, zh in uniq:
            k = norm_ja(ja)
            if k not in series_seen[series]:
                series_seen[series].add(k)
                series_uniq[series].append((ja, zh))

    # 全局精选库：每系列跨文件合并后均匀取 global-per-series 条（约 50×25=1250，保证检索速度）
    global_pool = []
    for series, uniq in series_uniq.items():
        pick_pool = [x for x in uniq if 3 <= len(norm_ja(x[0])) <= 30 and 2 <= len(norm_zh(x[1])) <= 30]
        if len(pick_pool) > args.global_per_series:
            step = len(pick_pool) / args.global_per_series
            pick_pool = [pick_pool[int(i * step)] for i in range(args.global_per_series)]
        for ja, zh in pick_pool:
            global_pool.append((series, ja, zh))

    # 写入系列句库
    if not args.no_write:
        for series, uniq in series_uniq.items():
            sp = HERE / "vocab" / "series" / series / "reference_pairs.tsv"
            sp.parent.mkdir(parents=True, exist_ok=True)
            old_lines, seen_all = _load_existing_pairs(sp)
            for ja, zh in uniq:
                k = norm_ja(ja)
                if k in seen_all:
                    continue
                seen_all.add(k)
                old_lines.append(f"{ja}\t{zh}\t个人高质量_种族骑士团")
            header = "# 字幕组参考句对（style_memory 检索使用）  ja\\tzh\\t来源\n"
            sp.write_text(header + "\n".join(old_lines) + "\n", encoding="utf-8")

    # 全局精选库按每轮样本整体重写（避免旧样本积累导致检索变慢）
    gp = HERE / "vocab" / "style" / "reference_pairs.tsv"
    old_lines, seen = _load_existing_pairs(gp)
    g_add = 0
    global_unique = []
    seen_g = set()
    for series, ja, zh in global_pool:
        k = norm_ja(ja)
        if k in seen_g:
            continue
        seen_g.add(k)
        global_unique.append((series, ja, zh))
    if not args.no_write:
        gp.parent.mkdir(parents=True, exist_ok=True)
        header = "# 全局精选字幕组参考句对（style_memory 检索使用）  ja\\tzh\\t来源\n"
        out_lines = [f"{ja}\t{zh}\t个人高质量_种族骑士团:{series}" for series, ja, zh in global_unique]
        gp.write_text(header + "\n".join(out_lines) + "\n", encoding="utf-8")
        g_add = len(global_unique)

    per_series = {s: [series_files[s], sum(x[2] for x in stats if x[0] == s), len(v)]
                  for s, v in series_uniq.items()}
    print(f"解析文件 {len(files)} 个，有效句对文件 {len(stats)} 个；系列 {len(per_series)} 个")
    print(f"系列句库去重合计：{sum(v[2] for v in per_series.values())} 条")
    print(f"全局精选写入：{g_add} 条 → {gp}")
    for s, v in sorted(per_series.items(), key=lambda kv: -kv[1][2]):
        print(f"  {v[1]:5d} → 去重 {v[2]:4d} 条 / {v[0]} 文件  {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())