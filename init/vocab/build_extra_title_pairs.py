# -*- coding: utf-8 -*-
"""从用户番名总表提取 `/` 分隔的多译名参考条目（漫画/本子等，未动画化也收藏）。

例：
  邻家的牺牲品 再会的青梅竹马与家里发生的事 /
  [ジンガイマキョウ][お隣の贄 再会した幼馴染の家でおきたこと。] /
  ... Otonari no Nie - Saikai Shita Osananajimi no Ie de Okita Koto. [...]

输出：
  init/vocab/titles/extra_title_pairs.tsv    展平的别名对照表（人可读）
  init/vocab/titles/extra_title_entries.json 分组条目（供 TitleIndex 合并）
  init/vocab/titles/extra_alias_index.json   归一化别名 -> 条目 id
  init/vocab/titles/extra_parse_report.txt

规则：
  - 优先收藏不含“年/共N集”的 `/` 格式参考行；普通动漫行仍由 build_anime_titles 处理；
  - 去掉作者/社团 [..] 前缀、活动 (C96) 前缀、汉化/DL 标签后缀；
  - 同一译名若只差结尾一个标点（. ! ！ 。 ? ？）或连接符，自动一起收录。
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "init" / "vocab" / "titles"
SRC = Path(os.environ.get("KOESUB_TITLE_TXT", ROOT / "data" / "titles_master.txt"))

try:
    import opencc
    _T2S = opencc.OpenCC("t2s")
except Exception:
    _T2S = None

YEAR_RE = re.compile(r"((?:19|20)\d{2})\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日")
EP_RE = re.compile(r"共\s*\d+\s*集")
KANA_RE = re.compile(r"[ぁ-んァ-ン]")
LATIN_RE = re.compile(r"[A-Za-z]")
HAN_RE = re.compile(r"[\u3400-\u9fff]")
CIRCLE_RE = re.compile(r"^(?:[（(]\s*(?:C\d+|こみトレ\s*\d*|CT\d+|コミティア|COMIC[^）)]*)\s*[）)]\s*)+", re.I)
TAG_BRACKET_RE = re.compile(
    r"\[(?:[^\]]*(?:翻訳|翻译|漢化|汉化|Chinese|DL版|Digital|Sample|見本|無修正|无修正|個人機翻|机翻|English|英訳|中国語)[^\]]*)\]",
    re.I,
)
SPACED_SLASH_RE = re.compile(r"\s+/\s+")
PUNCT_END_RE = re.compile(r"([.!！。?？])$")


def clean_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).replace("\u3000", " ")
    s = re.sub(r"[ \t\r\n]+", " ", s).strip()
    return s.strip(" /／,，;；:：-—")


def norm_alias(s: str) -> str:
    s = clean_text(s).lower()
    s = re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)
    if _T2S:
        s = _T2S.convert(s)
    return s


def lang_of(s: str) -> str:
    if KANA_RE.search(s):
        return "ja"
    if LATIN_RE.search(s) and HAN_RE.search(s):
        return "mixed"
    if LATIN_RE.search(s):
        return "latin"
    if HAN_RE.search(s):
        return "han"
    return "other"


def _punct_variants(s: str) -> list[str]:
    out = [s]
    if PUNCT_END_RE.search(s):
        base = PUNCT_END_RE.sub("", s).rstrip()
        for p in ("", ".", "!", "！", "。", "?", "？"):
            v = base + p
            if v and v not in out:
                out.append(v)
    # 连字符/中点/间隔号只差一个符号的写法也一起收
    if " - " in s:
        out.append(s.replace(" - ", " "))
        out.append(s.replace(" - ", "－"))
    if "・" in s:
        out.append(s.replace("・", " "))
        out.append(s.replace("・", ""))
    if "～" in s or "~" in s:
        out.append(s.replace("～", "~").replace("~", "～"))
    # 去重保序
    seen, res = set(), []
    for v in out:
        c = clean_text(v)
        if c and c not in seen:
            seen.add(c)
            res.append(c)
    return res


def _strip_trailing_tags(s: str) -> str:
    # 先按 4 个以上空白截断简介/癖好标签/剧照文本（必须在折叠空白之前）
    s = re.split(r"[ \t\u3000]{4,}|\t+", str(s or ""))[0]
    s = clean_text(s)
    # 段中夹了 “(C96) [作者] 标题” 这种重复写法时，取作者括号后的标题
    m = re.search(r"[（(]\s*C\d+\s*[）)]\s*\[[^\]]*\]\s*[（(]?[^\s（(]+.+$", s)
    if m:
        tail = s[m.start():]
        tail = re.sub(r"^[（(]\s*C\d+\s*[）)]\s*\[[^\]]*\]\s*", "", tail).strip()
        if tail and len(tail) >= 2:
            s = tail
    while True:
        new = re.sub(r"\s*\[[^\]]*(?:翻訳|翻译|漢化|汉化|Chinese|DL版|Digital|Sample|見本|無修正|无修正|個人機翻|机翻|English|英訳|中国語|中国语|汉化组|漢化組|汉化組)[^\]]*\]\s*$", "", s, flags=re.I).strip()
        if new == s:
            break
        s = new
    # 末尾单独的 (COMIC ... 2024年12月号) 当刊名附件时去掉
    s = re.sub(r"\s*[（(](?:COMIC|コミック|アンスリウム|ホットミルク)[^）)]*[）)]\s*$", "", s, flags=re.I).strip()
    return clean_text(s)


def _strip_leading_author(s: str) -> str:
    s = clean_text(s)
    s = CIRCLE_RE.sub("", s).strip()
    # 反复剥离开头的作者/社团括号：只有括号后还有正文时才丢弃括号内容
    for _ in range(3):
        m = re.match(r"^\[([^\]]+)\]\s*(.+)$", s)
        if not m:
            break
        head, rest = m.group(1).strip(), m.group(2).strip()
        if not rest:
            break
        # 若开头标签是「标题式」的整个括号（例如 [お隣の贄 ...] 后无内容）已由上面排除；
        # 有后续正文时，开头括号通常是作者/社团名。
        if len(head) <= 48:
            s = rest
        else:
            break
    # 整段被 [标题] 包住 -> 去括号
    if s.startswith("[") and s.endswith("]") and s.count("[") == 1:
        s = s[1:-1].strip()
    # 多个连续方括号 [社团][标题] -> 取最后一个非标签括号里的标题
    parts = re.findall(r"\[([^\]]+)\]", s)
    if len(parts) >= 2 and re.fullmatch(r"(?:\s*\[[^\]]+\])+\s*", s):
        s = parts[-1].strip()
    s = TAG_BRACKET_RE.sub("", s)
    s = CIRCLE_RE.sub("", s).strip()
    return clean_text(s)


def clean_segment(seg: str) -> str:
    s = _strip_trailing_tags(seg)
    s = _strip_leading_author(s)
    s = _strip_trailing_tags(s)
    # 过滤明显不是标题的片段
    if len(s) < 2 or len(s) > 120:
        return ""
    if s.startswith(("「", "『", "【", "◆", "●")) and len(s) > 60:
        return ""
    if "http" in s.lower() or "www." in s.lower():
        return ""
    if s.count("==") or "码率" in s or "分辨率" in s or "文件大小" in s:
        return ""
    # 简介开头 / 第N页等
    if re.search(r"第\s*\d+\s*页", s):
        return ""
    # 大量用斜杠堆的癖好标签（无空格）直接丢弃
    if s.count("/") >= 2 and not re.search(r"[ぁ-んァ-ンA-Za-z]{3,}", s):
        return ""
    return s


def parse_line(line: str) -> list[str]:
    raw = str(line or "").strip()
    if not raw:
        return []
    # 普通动漫行（带年/集）交给主索引，仅当整行含 >=2 个有译名分隔段时也收
    parts = SPACED_SLASH_RE.split(raw)
    if len(parts) < 2:
        if "／" in raw and re.search(r"[\u3040-\u30ff]", raw):
            parts = re.split(r"\s*／\s*", raw)
        else:
            return []
    out: list[str] = []
    seen_text: set[str] = set()
    for seg in parts:
        s = clean_segment(seg)
        if not s:
            continue
        # 只要中日英参考译名，跳过纯标签/数字
        if not (HAN_RE.search(s) or KANA_RE.search(s) or LATIN_RE.search(s)):
            continue
        for v in _punct_variants(s):
            n = norm_alias(v)
            if len(n) < 2:
                continue
            # 同一归一化键下的单标点变体（Koto. / Koto!）文本也要各自收藏
            key = v.casefold()
            if key in seen_text:
                continue
            seen_text.add(key)
            out.append(v)
    return out


def _pick_canonical(aliases: list[str]) -> str:
    for a in aliases:
        if lang_of(a) == "han" and len(a) >= 2:
            return a
    return aliases[0] if aliases else ""


def build(src: Path = SRC, out_dir: Path = OUT, log=print) -> dict:
    lines = src.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    groups: list[dict] = []
    skipped = 0
    for lineno, line in enumerate(lines, 1):
        if " / " not in line and "／" not in line:
            continue
        # 跳过技术说明/样例：至少要有 2 个含中文或假名的片段
        parts = SPACED_SLASH_RE.split(line)
        if len(parts) < 2:
            parts = re.split(r"\s*／\s*", line)
        if sum(1 for p in parts if HAN_RE.search(p) or KANA_RE.search(p)) < 2:
            skipped += 1
            continue
        # 不要收录“年/集”的常规番剧行（避免和主索引重复），除非明显属于多译名参考
        if YEAR_RE.search(line) or EP_RE.search(line):
            skipped += 1
            continue
        aliases = parse_line(line)
        if len(aliases) < 2:
            skipped += 1
            continue
        canon = _pick_canonical(aliases)
        if not canon:
            skipped += 1
            continue
        groups.append({
            "id": f"x{len(groups)+1:05d}",
            "canonical": canon,
            "titles": [{"text": a, "norm": norm_alias(a), "lang": lang_of(a)} for a in aliases],
            "year": None,
            "episodes": None,
            "type": "参考",
            "line": lineno,
            "extra": True,
        })
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = ["group_id\tcanonical\talias\tlang\tsource_line"]
    idx: dict[str, list[str]] = {}
    for g in groups:
        for t in g["titles"]:
            rows.append(f"{g['id']}\t{g['canonical']}\t{t['text']}\t{t['lang']}\t{g['line']}")
            n = t["norm"]
            if len(n) < 2 or n.isdigit():
                continue
            idx.setdefault(n, [])
            if g["id"] not in idx[n]:
                idx[n].append(g["id"])
    (out_dir / "extra_title_pairs.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (out_dir / "extra_title_entries.json").write_text(
        json.dumps(groups, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "extra_alias_index.json").write_text(
        json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    report = [
        f"source={src}",
        f"slash_lines_groups={len(groups)} skipped={skipped} aliases={sum(len(g['titles']) for g in groups)} unique_norm={len(idx)}",
        "",
        "sample:",
    ]
    for g in groups[:10]:
        report.append(f"  {g['id']} line={g['line']} {g['canonical']} | {[t['text'] for t in g['titles'][:8]]}")
    (out_dir / "extra_parse_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    log("\n".join(report[:3]))
    return {"groups": groups, "index": idx, "rows": len(rows) - 1}


def main():
    build()


if __name__ == "__main__":
    main()