# -*- coding: utf-8 -*-
"""把 14 年番剧总表解析成可检索的译名索引。

输入是一份个人 TXT 总表，格式并不严格统一：
  【中文】[别名][日文][英文/罗马字] 2023年10月21日 共24集
  ■中文■[日文][英文] 2013年04月06日
  中文[别名][日文][英文] 2002年04月06日 共52集

输出：
  init/vocab/titles/anime_titles.tsv        一条别名一行，便于 grep/人工看
  init/vocab/titles/anime_series.json       按作品聚合，含所有别名
  init/vocab/titles/alias_index.json        归一化别名 -> 作品 id，供运行时匹配
  init/vocab/titles/parse_report.txt        解析统计和抽样
"""
import json
import os
import re
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "titles"
SRC = Path(os.environ.get("KOESUB_TITLE_TXT", ROOT / "data" / "titles_master.txt"))

try:
    import opencc
    _T2S = opencc.OpenCC("t2s")
except Exception:
    _T2S = None

YEAR_RE = re.compile(r"((?:19|20)\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
EP_RE = re.compile(r"共\s*(\d+)\s*集")
BRACKET_RE = re.compile(r"【([^】]{1,300})】|\[([^\[\]]{1,300})\]|■([^■]{1,300})■")
KANA_RE = re.compile(r"[ぁ-んァ-ン]")
LATIN_RE = re.compile(r"[A-Za-z]")
HAN_RE = re.compile(r"[\u3400-\u9fff]")
TYPE_RE = re.compile(r"剧场版|劇場版|Movie|\bOVA\b|\bOAD\b|特别篇|特別編|总集篇|總集篇|\bSP\b|短片|番外", re.I)
BAD_ALIAS_RE = re.compile(
    r"^(?:1080|720|2160|480|HEVC|AVC|X264|X265|BDRip|WebRip|BluRay|FLAC|AAC|CHS|CHT|JPN|"
    r"GB|BIG5|MKV|MP4|RAW|Raws?|Fin|END|SP|OVA|OAD)$", re.I
)
BAD_TAG_RE = re.compile(
    r"^(?:chinese|english|japanese|translated|translation|digital|decensored|censored|raw|"
    r"中国語|中国语|中国翻訳|中国翻译|中文|汉化|漢化|无修正|無修正|有修正|"
    r"dl版|同人|成年|漫画|動画|动画|動畫|完整版|合集|全彩|黑白|彩色)$", re.I
)
GROUP_RE = re.compile(r"字幕组|字幕組|字幕社|汉化组|漢化組|翻译组|翻譯組|Raws?|压制|壓制|发布|發佈|招募|成立|解散|官网|官網")
URL_RE = re.compile(r"https?://|www\.|\.com|\.net|\.org", re.I)


def clean(s):
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("\u3000", " ").strip()
    s = s.strip(" \t\r\n■●▲◆★☆【】[]")
    s = re.sub(r"\s+", " ", s)
    return s.strip(" /,，;；:：-—_")


def norm_alias(s):
    s = clean(s).lower()
    s = re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)
    if _T2S:
        s = _T2S.convert(s)
    return s


def lang_of(s):
    if KANA_RE.search(s):
        return "ja"
    if LATIN_RE.search(s) and HAN_RE.search(s):
        return "mixed"
    if LATIN_RE.search(s):
        return "latin"
    if HAN_RE.search(s):
        return "han"
    return "other"


def parse_line(line, lineno):
    raw = line.strip()
    if len(raw) < 6 or len(raw) > 3000:
        return None
    if not BRACKET_RE.search(raw):
        return None
    ym = YEAR_RE.search(raw)
    em = EP_RE.search(raw)
    if not ym and not em:
        return None

    # 字幕组/发布组/资源说明行：没有集数时直接跳过；有集数则可能是真番
    if not em and (GROUP_RE.search(raw) or URL_RE.search(raw)):
        return None

    title_area = raw[:ym.start()].strip() if ym else raw[:em.start()].strip()
    title_area = re.sub(r"\s*共\s*\d+\s*集.*$", "", title_area).strip()
    title_area = re.sub(r"\s*[（(][^）)]{0,120}[）)]\s*$", "", title_area).strip()
    if len(title_area) < 2:
        return None

    brackets = []
    for m in BRACKET_RE.finditer(title_area):
        t = clean(next(g for g in m.groups() if g is not None))
        if not t or len(t) < 2:
            continue
        if BAD_ALIAS_RE.fullmatch(t):
            continue
        if GROUP_RE.search(t) and not (KANA_RE.search(t) or LATIN_RE.search(t)):
            continue
        brackets.append(t)

    first = BRACKET_RE.search(title_area)
    lead = title_area[:first.start()].strip(" ■●▲◆★☆【】[]") if first else title_area
    lead = clean(lead)
    candidates = []
    if lead and len(lead) >= 2:
        candidates.append(lead)
    candidates.extend(brackets)

    seen = set()
    titles = []
    for t in candidates:
        t = clean(t)
        if BAD_TAG_RE.fullmatch(t) or GROUP_RE.search(t):
            continue
        n = norm_alias(t)
        if len(n) < 2 or n in seen:
            continue
        seen.add(n)
        titles.append({"text": t, "norm": n, "lang": lang_of(t)})
    if not titles:
        return None

    # 规范名优先取“纯汉字”的中文名；没有再退第一个
    canonical = None
    for t in titles:
        if t["lang"] == "han":
            canonical = t["text"]
            break
    if not canonical:
        for t in titles:
            if t["lang"] == "mixed" and not KANA_RE.search(t["text"]):
                canonical = t["text"]
                break
    if not canonical:
        canonical = titles[0]["text"]

    return {
        "line": lineno,
        "canonical": clean(canonical),
        "titles": titles,
        "year": int(ym.group(1)) if ym else None,
        "month": int(ym.group(2)) if ym else None,
        "day": int(ym.group(3)) if ym else None,
        "episodes": int(em.group(1)) if em else None,
        "type": "剧场版/OVA" if TYPE_RE.search(title_area) else "TV",
        "raw": raw,
    }


def main():
    if not SRC.is_file():
        raise SystemExit(f"找不到番名总表：{SRC}\n请把个人番名总表放到 data/titles_master.txt，或用环境变量 KOESUB_TITLE_TXT 指定路径。")
    lines = SRC.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    entries = []
    for i, line in enumerate(lines, 1):
        e = parse_line(line, i)
        if e:
            entries.append(e)

    # 合并重复行：同一规范名 + 年份 + 集数 + 类型，保留全部别名
    merged = {}
    for e in entries:
        key = (norm_alias(e["canonical"]), e["year"], e["episodes"], e["type"])
        if key not in merged:
            merged[key] = e
            merged[key]["lines"] = [e["line"]]
            merged[key]["raws"] = [e["raw"]]
        else:
            m = merged[key]
            have = {t["norm"] for t in m["titles"]}
            for t in e["titles"]:
                if t["norm"] not in have:
                    m["titles"].append(t)
                    have.add(t["norm"])
            m["lines"].append(e["line"])
            m["raws"].append(e["raw"])

    entries = list(merged.values())
    entries.sort(key=lambda x: (x["year"] or 0, x["line"]))
    for i, e in enumerate(entries, 1):
        e["id"] = f"a{i:06d}"
        e.pop("raw", None)
        e.pop("raws", None)

    OUT.mkdir(parents=True, exist_ok=True)

    # 扁平别名表
    rows = ["series_id\tcanonical\talias\tlang\tyear\tepisodes\ttype\tsource_lines"]
    for e in entries:
        src = ",".join(str(x) for x in e["lines"])
        for t in e["titles"]:
            rows.append(
                f"{e['id']}\t{e['canonical']}\t{t['text']}\t{t['lang']}\t"
                f"{e['year'] or ''}\t{e['episodes'] or ''}\t{e['type']}\t{src}"
            )
    (OUT / "anime_titles.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    # 聚合 JSON
    (OUT / "anime_series.json").write_text(
        json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    # 别名索引：norm -> [id...]
    idx = {}
    for e in entries:
        for t in e["titles"]:
            n = t["norm"]
            if len(n) < 2 or n.isdigit():
                continue
            # 纯拉丁短别名（CB/SP/OVA 之类）最容易误伤文件名
            if LATIN_RE.search(n) and not HAN_RE.search(n) and not KANA_RE.search(n):
                if len(n) < 4:
                    continue
            elif KANA_RE.search(n) and not HAN_RE.search(n):
                if len(n) < 3:
                    continue
            idx.setdefault(n, [])
            if e["id"] not in idx[n]:
                idx[n].append(e["id"])
    (OUT / "alias_index.json").write_text(
        json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )

    # 统计
    duplicate = {k: v for k, v in idx.items() if len(v) > 1}
    report = [
        f"source={SRC}",
        f"lines={len(lines)} entries={len(entries)} aliases={sum(len(e['titles']) for e in entries)}",
        f"with_year={sum(1 for e in entries if e['year'])} with_episodes={sum(1 for e in entries if e['episodes'])}",
        f"unique_norm_aliases={len(idx)} ambiguous_aliases={len(duplicate)}",
        "",
        "duplicate_examples:",
    ]
    for k, v in sorted(duplicate.items(), key=lambda kv: -len(kv[1]))[:15]:
        report.append(f"  {k!r} -> {v}")
    report += ["", "sample_entries:"]
    for e in entries[:15]:
        report.append(f"  {e['id']} {e['canonical']} | {[t['text'] for t in e['titles'][:4]]} | {e['year']} {e['episodes']}")
    (OUT / "parse_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")

    print("\n".join(report))

    # 同步重建 `/` 格式多译名参考（漫画/本子等，未动画化也保留；不污染正式番剧 id）
    try:
        import build_extra_title_pairs as _extra
        _extra.build(SRC, OUT, log=lambda *a, **k: None)
        _rep = (OUT / "extra_parse_report.txt").read_text(encoding="utf-8").splitlines()
        print("extra_title_pairs: " + (_rep[1] if len(_rep) > 1 else "ok"))
    except Exception as ex:
        print(f"extra_title_pairs skipped: {ex}")


if __name__ == "__main__":
    main()
