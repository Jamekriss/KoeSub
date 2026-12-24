# -*- coding: utf-8 -*-
"""查一部番在本地全量人名索引里的角色/术语。

用法：
  python init/vocab/character_lookup.py "药屋少女的呢喃"
  python init/vocab/character_lookup.py "path/to/example01.mkv"
  python init/vocab/character_lookup.py "药屋少女的呢喃" --terms
  python init/vocab/character_lookup.py "药屋少女的呢喃" --json
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE / "characters" / "anime_characters.sqlite"

try:
    from anime_title_lookup import TitleIndex
except Exception:
    TitleIndex = None


def find_series(text: str):
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    row = con.execute(
        "SELECT * FROM series WHERE canonical = ? ORDER BY COALESCE(year, 9999), series_id LIMIT 1",
        (text,),
    ).fetchone()
    if row is None and TitleIndex is not None:
        try:
            entry, cands, _how = TitleIndex().lookup(text)
            if entry:
                row = con.execute("SELECT * FROM series WHERE series_id=?", (entry["id"],)).fetchone()
            if row is None and cands:
                row = con.execute("SELECT * FROM series WHERE series_id=?", (cands[0]["id"],)).fetchone()
        except Exception:
            pass
    if row is None:
        row = con.execute(
            "SELECT * FROM series WHERE canonical LIKE ? ORDER BY char_count DESC LIMIT 1",
            (f"%{text}%",),
        ).fetchone()
    if row is None:
        con.close()
        return None, None, None
    chars = con.execute(
        "SELECT * FROM characters WHERE series_id=? ORDER BY rel_type, sort_order, bangumi_character_id",
        (row["series_id"],),
    ).fetchall()
    terms = con.execute(
        "SELECT * FROM terms WHERE series_id=? ORDER BY priority, ja",
        (row["series_id"],),
    ).fetchall()
    con.close()
    return dict(row), [dict(x) for x in chars], [dict(x) for x in terms]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--terms", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    if not DB.exists():
        print(f"缺少索引：{DB}\n先运行 init\\vocab\\build_character_index.py")
        return 1
    s, chars, terms = find_series(args.query)
    if not s:
        print(f"未找到：{args.query}")
        return 1
    if args.json:
        print(json.dumps({"series": s, "characters": chars, "terms": terms},
                         ensure_ascii=False, indent=2))
        return 0

    print(f"{s['canonical']}  ({s['series_id']} / Bangumi {s['bangumi_subject_id'] or '-'})")
    print(f"年份 {s['year'] or '?'}  集数 {s['episodes'] or '?'}  角色 {s['char_count']}  术语 {s['term_count']}")
    print("")
    label = {1: "主角", 2: "配角", 3: "客串", 4: "其他"}
    rows = chars[:args.limit] if args.limit else chars
    for c in rows:
        name = c["name_zh"] or c["name_ja"]
        extra = []
        if c["name_ja"] and c["name_ja"] != name:
            extra.append(c["name_ja"])
        if c["reading_ja"]:
            extra.append(c["reading_ja"].replace("|", " / "))
        print(f"[{label.get(c['rel_type'], c['rel_type'])}] {name}" + (f"  |  {'  |  '.join(extra)}" if extra else ""))
    if args.terms:
        print("\n术语：")
        for t in terms:
            print(f"  {t['ja']} -> {t['zh']}  ({t['kind']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
