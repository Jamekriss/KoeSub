# -*- coding: utf-8 -*-
"""从 Bangumi + Wikipedia + 萌娘百科生成一部番的术语表。

用法：
  python init/vocab/build_series_terms.py --title "药屋少女的呢喃" --year 2023 --episodes 24
  python init/vocab/build_series_terms.py --file "path/to/video01.mkv"
  python init/vocab/build_series_terms.py --title "..." --no-moegirl --dry-run

输出（不覆盖手工 terms.tsv）：
  init/vocab/series/<规范名>/terms_auto.tsv
  init/vocab/series/<规范名>/meta.json

terms_auto.tsv 与 terms.tsv 同格式：
  ja <tab> zh <tab> bad_zh <tab> type <tab> note
手工 terms.tsv 优先级更高：series_terms 会先加载 auto，再加载 manual。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
INIT = HERE.parent
sys.path.insert(0, str(INIT))
sys.path.insert(0, str(HERE))

try:
    from sources.bangumi import build_bangumi  # noqa: E402
except Exception:
    build_bangumi = None
from sources.wikipedia import build_wikipedia  # noqa: E402
from sources.moegirl import build_moegirl  # noqa: E402

SERIES_DIR = HERE / "series"

def _hide_txt_json_enabled() -> bool:
    try:
        cfg = json.loads((INIT.parent / "config.json").read_text(encoding="utf-8"))
        g = cfg.get("gui") if isinstance(cfg, dict) else {}
        return bool((g or {}).get("hide_txt_json", False))
    except Exception:
        return False



GENERIC = re.compile(r"(の侍女|の下女|の使用人|の正妻|の妾|の父|の母|の兄|の弟|の姉|の妹|"
                     r"長男|次男|末っ子|三男|四男|長女|次女|三女|四女|"
                     r"母親|父親|旁白|ナレーション|"
                     r"侍女[ABC]?$|下女[ABC]?$|群衆|兵士|男[ABC]?$|女[ABC]?$)")
JP_ONLY = set("桜黒沢広辺藤竜冨浜鶏鶴歳児仏徳恵")
JP2ZH = str.maketrans({"桜": "樱", "黒": "黑", "沢": "泽", "広": "广", "辺": "边",
                       "竜": "龙", "冨": "富", "浜": "滨", "鶏": "鸡", "鶴": "鹤",
                       "歳": "岁", "児": "儿", "仏": "佛", "徳": "德", "恵": "惠"})


def _safe(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "_", str(s)).strip()
    return s[:80] or "unknown"


def _norm(s: str) -> str:
    s = str(s or "").lower()
    return re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)


def _t2s(s: str) -> str:
    try:
        import opencc
        return opencc.OpenCC("t2s").convert(str(s or ""))
    except Exception:
        return str(s or "")


def _split_variants(s: str) -> list[str]:
    s = re.sub(r"\{\{[^{}]*\}\}", "", str(s or ""))
    s = re.sub(r"[（(][^）)]*[）)]", "", s)
    out = []
    for x in re.split(r"[/／、,，・|｜]", s):
        x = x.strip(" 　:：;；*#-")
        if x and len(x) <= 30:
            out.append(x)
    return out


def _merge_wikipedia(wdata: dict) -> list[dict]:
    groups: list[dict] = []

    def find_group(names: list[str]) -> dict | None:
        keys = {_norm(x) for x in names if len(_norm(x)) >= 2}
        for g in groups:
            if keys & g["keys"]:
                return g
        return None

    for e in wdata.get("characters") or []:
        raw = e.get("name") or ""
        lang = e.get("lang") or "zh"
        names = _split_variants(raw) + [x for a in (e.get("aliases") or []) for x in _split_variants(a)]
        names = [x for x in names if x]
        if not names:
            continue
        g = find_group(names)
        if not g:
            g = {"names": [], "keys": set(), "ja": "", "zh": "", "aliases": [], "sources": []}
            groups.append(g)
        for n in names:
            if n not in g["names"]:
                g["names"].append(n)
            k = _norm(n)
            if len(k) >= 2:
                g["keys"].add(k)
        if lang == "ja" and not g["ja"]:
            g["ja"] = _split_variants(raw)[0] if _split_variants(raw) else raw
        if lang == "zh" and not g["zh"]:
            g["zh"] = _t2s(_split_variants(raw)[0] if _split_variants(raw) else raw)
        for a in e.get("aliases") or []:
            a = a.strip()
            if a and a not in g["aliases"]:
                g["aliases"].append(a)
        if e.get("page") and e["page"] not in g["sources"]:
            g["sources"].append(e["page"])

    # 日文名是假名、中文名是汉字的同一角色，用括号里的假名别名对齐。
    # 仅当一方“名字本身”是纯假名时才允许，避免把猫猫/毛毛这种同名假名合并。
    def _kana(s):
        return bool(re.fullmatch(r"[\u3040-\u30ffー・]+", str(s or "").strip()))

    def _han(s):
        return bool(re.search(r"[\u3400-\u9fff]", str(s or "")))

    def _akeys(g):
        return {_norm(x) for x in (g.get("names") or []) + (g.get("aliases") or []) if len(_norm(x)) >= 2}

    changed = True
    while changed:
        changed = False
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                a, b = groups[i], groups[j]
                if not ((_kana(a.get("ja")) and _han(b.get("zh"))) or
                        (_kana(b.get("ja")) and _han(a.get("zh")))):
                    continue
                if not (_akeys(a) & _akeys(b)):
                    continue
                # 把有中文译名的一方作为主组
                if not a.get("zh") and b.get("zh"):
                    a, b = b, a
                for n in b.get("names") or []:
                    if n not in a["names"]:
                        a["names"].append(n)
                a["keys"] |= b.get("keys") or set()
                if not a.get("ja") and b.get("ja"):
                    a["ja"] = b["ja"]
                for x in b.get("aliases") or []:
                    if x not in a["aliases"]:
                        a["aliases"].append(x)
                for x in b.get("sources") or []:
                    if x not in a["sources"]:
                        a["sources"].append(x)
                groups.pop(j)
                changed = True
                break
            if changed:
                break
    return groups


def _find_bangumi(bchar: dict, groups: list[dict]) -> dict | None:
    keys = {_norm(bchar.get("name")), _norm(bchar.get("name_zh"))}
    keys = {k for k in keys if k}
    best = None
    for g in groups:
        if keys & g["keys"]:
            best = g
            break
    return best


def _clean_char_name(s: str) -> bool:
    s = str(s or "").strip()
    if not s or len(s) < 2 or len(s) > 30:
        return False
    if re.search(r"[（）()\[\]{}<>|\s]", s):
        return False
    if GENERIC.search(s):
        return False
    if not re.search(r"[\u3040-\u30ff\u3400-\u9fff]", s):
        return False
    return True


def _canon_zh(name_zh: str, group: dict | None) -> str:
    """Bangumi 的 name_zh 可能残留日文汉字（桜/黒），优先用维基中文名。"""
    zh = str(name_zh or "").strip()
    if group and group.get("zh"):
        gz = str(group["zh"]).strip()
        if any(ch in JP_ONLY for ch in zh) or re.search(r"[\u3040-\u30ff]", zh):
            zh = gz
    zh = _t2s(zh.translate(JP2ZH))
    return zh


def _is_ja_variant(v: str, primary: str, allow_prefix: bool = False) -> bool:
    """只收能出现在日语台词里的写法，防止把中文译名硬塞进保护表。"""
    v = str(v or "").strip()
    if not v or len(v) < 2 or len(v) > 30:
        return False
    if re.search(r"[（）()\[\]{}<>|\s]", v):
        return False
    if v == primary:
        return True
    if allow_prefix and len(v) >= 2 and primary.startswith(v):
        return True
    if re.search(r"[\u3040-\u30ff]", v):
        return True
    if any(ch in JP_ONLY for ch in v):
        return True
    # 与 Bangumi 主名共享汉字，且不是纯中文译名（如 玉葉后/老鴇）
    return False


def _add_variant(rows: list[dict], seen: dict, ja: str, zh: str, typ: str, note: str):
    ja = str(ja or "").strip()
    zh = str(zh or "").strip()
    if not ja or not zh or len(ja) < 1:
        return
    if ja in seen:
        # 同一写法冲突：保留主角/先出现的，记一条备注
        if seen[ja] != zh:
            rows.append({"ja": "", "zh": "", "bad_zh": "", "type": "conflict",
                         "note": f"{ja}: {seen[ja]} / {zh}"})
        return
    seen[ja] = zh
    rows.append({"ja": ja, "zh": zh, "bad_zh": "", "type": typ, "note": note})


def build(title: str, *, title_ja: str | None = None, year: int | None = None,
          episodes: int | None = None, use_moegirl: bool = True,
          include_wiki_only: bool = False, write: bool = True, log=print) -> dict:
    t0 = time.time()
    bangumi = wiki = moegirl = None
    errors = []

    try:
        if build_bangumi is None:
            raise RuntimeError("Bangumi 数据源已移除")
        bangumi = build_bangumi(title, year, episodes, title_ja)
        log(f"[源] Bangumi：{bangumi['subject'].get('name_cn') or bangumi['subject'].get('name')} "
            f"({bangumi['subject'].get('id')})，{len(bangumi['characters'])} 个角色")
    except Exception as e:
        errors.append(f"bangumi: {e}")
        log(f"[源] Bangumi 失败：{e}")

    ja_title = title_ja or ((bangumi or {}).get("subject") or {}).get("name")
    try:
        wiki = build_wikipedia(title, ja_title)
        log(f"[源] Wikipedia：{len(wiki.get('characters') or [])} 条，页面 "
            + " / ".join(f"{p.get('lang')}:{p.get('title')}" for p in wiki.get("pages") or []))
    except Exception as e:
        errors.append(f"wikipedia: {e}")
        log(f"[源] Wikipedia 失败：{e}")

    if use_moegirl:
        try:
            moegirl = build_moegirl(title)
            log(f"[源] 萌娘百科：{len(moegirl.get('characters') or [])} 个角色")
        except Exception as e:
            errors.append(f"moegirl: {e}")
            log(f"[源] 萌娘百科失败：{e}")

    groups = _merge_wikipedia(wiki or {})
    rows: list[dict] = []
    seen: dict[str, str] = {}
    used_groups = set()

    # 1) Bangumi 为主：角色日文写法 + 中文名
    for c in (bangumi or {}).get("characters") or []:
        name = (c.get("name") or "").strip()
        if not _clean_char_name(name):
            continue
        g = _find_bangumi(c, groups)
        zh = _canon_zh(c.get("name_zh") or "", g)
        if not zh:
            continue
        if g:
            used_groups.add(id(g))
            variants = _split_variants(name) + [x for x in g.get("names") or []]
            if g.get("ja"):
                variants.append(g["ja"])
            variants += g.get("aliases") or []
        else:
            variants = _split_variants(name)
        # 「玉葉妃」在台词里常只说「玉葉」，补一个去后缀写法
        if name.endswith("妃") and len(name) >= 3:
            variants.append(name[:-1])
        variants = [x for x in variants if _is_ja_variant(x, name, allow_prefix=True)]
        note = f"bangumi+wiki; relation={c.get('relation') or '?'}"
        if not g:
            note = f"bangumi; relation={c.get('relation') or '?'}"
        for v in variants:
            if len(v) < 2:
                continue
            if GENERIC.search(v):
                continue
            _add_variant(rows, seen, v, zh, "character", note)

    # 2) 可选：Wiki 中有、Bangumi 没有的角色。默认关闭，避免把维基的
    #    路人/描述性条目当成专名，污染翻译。
    if include_wiki_only:
        for g in groups:
            if id(g) in used_groups:
                continue
            zh = (g.get("zh") or "").strip() or _t2s(g.get("ja") or "")
            ja = (g.get("ja") or "").strip()
            if not zh or not _clean_char_name(zh):
                continue
            variants = []
            if ja:
                variants += _split_variants(ja)
            variants += g.get("aliases") or []
            variants += [x for x in g.get("names") or [] if re.search(r"[\u3040-\u30ff]", x)]
            for v in variants:
                if len(v) >= 2 and not GENERIC.search(v) and _is_ja_variant(v, ja):
                    _add_variant(rows, seen, v, _t2s(zh), "character",
                                 "wikipedia; confidence=medium")

    # 3) 萌娘百科只补中文别名，不单独造没有日文写法的条目
    if moegirl:
        by_norm = {}
        for r in rows:
            if r.get("type") == "character" and r.get("ja"):
                by_norm.setdefault(_norm(r["ja"]), r)
                by_norm.setdefault(_norm(r["zh"]), r)
        for c in moegirl.get("characters") or []:
            n = c.get("name") or ""
            hit = by_norm.get(_norm(n))
            if hit and hit.get("zh") and hit["zh"] != n:
                # 不覆盖固定译名，只在 note 里记来源
                hit["note"] = (hit.get("note") or "") + ";moegirl"
            elif not hit:
                # 没有日文写法的新名字先不加入，避免“中文名硬替换”
                continue

    # 去掉冲突占位行，按类型/日文排序
    real = [r for r in rows if r.get("ja")]
    conflicts = [r for r in rows if r.get("type") == "conflict"]
    real.sort(key=lambda x: (x.get("type") != "character", x["ja"]))
    result = {
        "title": title,
        "title_ja": ja_title,
        "year": year,
        "episodes": episodes,
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed": round(time.time() - t0, 1),
        "counts": {
            "terms": len(real),
            "characters": sum(1 for r in real if r.get("type") == "character"),
            "bangumi": len((bangumi or {}).get("characters") or []),
            "wikipedia": len((wiki or {}).get("characters") or []),
            "moegirl": len((moegirl or {}).get("characters") or []),
        },
        "sources": {
            "bangumi": (bangumi or {}).get("subject"),
            "wikipedia": (wiki or {}).get("pages"),
            "moegirl": (moegirl or {}).get("url"),
        },
        "errors": errors,
        "rows": real,
        "conflicts": conflicts,
    }

    if write:
        outdir = SERIES_DIR / _safe(title)
        outdir.mkdir(parents=True, exist_ok=True)
        tsv = outdir / "terms_auto.tsv"
        with tsv.open("w", encoding="utf-8", newline="") as f:
            f.write("ja\tzh\tbad_zh\ttype\tnote\n")
            for r in real:
                f.write(f"{r['ja']}\t{r['zh']}\t\t{r['type']}\t{r['note']}\n")
        result["terms_path"] = str(tsv)
        if not _hide_txt_json_enabled():
            meta = {k: v for k, v in result.items() if k not in ("rows", "conflicts")}
            (outdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                              encoding="utf-8")
            result["meta_path"] = str(outdir / "meta.json")
        log(f"[写入] {tsv}（{len(real)} 条）")

    return result


def build_for_entry(entry: dict, *, write: bool = True, use_moegirl: bool = True,
                    include_wiki_only: bool = False, log=print) -> dict:
    title = entry.get("canonical") or entry.get("title") or ""
    title_ja = ""
    for t in entry.get("titles") or []:
        if t.get("lang") == "ja":
            title_ja = t.get("text") or ""
            break
    return build(title, title_ja=title_ja or None, year=entry.get("year"),
                 episodes=entry.get("episodes"), use_moegirl=use_moegirl,
                 include_wiki_only=include_wiki_only, write=write, log=log)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", default=None)
    ap.add_argument("--file", default=None, help="视频文件，用本地番名索引识别")
    ap.add_argument("--series", default=None, help="番剧 id 或规范名")
    ap.add_argument("--year", type=int, default=None)
    ap.add_argument("--episodes", type=int, default=None)
    ap.add_argument("--no-moegirl", action="store_true")
    ap.add_argument("--include-wiki-only", action="store_true",
                    help="把维基有、Bangumi 没有的角色也写入（默认关闭，防误替换）")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    if a.title:
        title = a.title
        title_ja = None
        year, eps = a.year, a.episodes
    else:
        from anime_title_lookup import TitleIndex
        idx = TitleIndex()
        if a.series:
            cands = [e for e in idx.series if e.get("id") == a.series or e.get("canonical") == a.series]
            if not cands:
                raise SystemExit(f"未找到番剧：{a.series}")
            entry = cands[0]
        elif a.file:
            entry = idx.best(a.file)
            if not entry:
                raise SystemExit(f"未识别到番剧：{a.file}")
        else:
            raise SystemExit("需要 --title 或 --file")
        title = entry["canonical"]
        title_ja = next((t["text"] for t in entry.get("titles") or [] if t.get("lang") == "ja"), None)
        year, eps = entry.get("year"), entry.get("episodes")

    r = build(title, title_ja=title_ja, year=year, episodes=eps,
              use_moegirl=not a.no_moegirl,
              include_wiki_only=a.include_wiki_only,
              write=not a.dry_run)
    print(json.dumps({k: r.get(k) for k in ("title", "title_ja", "counts", "errors",
                                            "terms_path", "elapsed")},
                     ensure_ascii=False, indent=1))
    if a.dry_run:
        for x in r["rows"][:40]:
            print(f"{x['ja']}\t{x['zh']}\t{x['note']}")


if __name__ == "__main__":
    main()
