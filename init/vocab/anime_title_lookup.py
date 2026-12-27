# -*- coding: utf-8 -*-
"""片名/文件名 -> 番剧条目的反查。

用法：
  python init/vocab/anime_title_lookup.py "视频文件名.mkv"
  python init/vocab/anime_title_lookup.py --json "视频文件名.mkv"

匹配原则：
  - 别名做 NFKC、去符号、简繁统一后，按“最长命中”优先；
  - 同长度再用年份/集数做弱排序；
  - 不保证绝对唯一：季、剧场版、OVA 可能共享别名，返回候选供上层用目录/年份消歧。
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TITLES = ROOT / "vocab" / "titles"
SERIES_PATH = TITLES / "anime_series.json"
INDEX_PATH = TITLES / "alias_index.json"
EXTRA_ENTRIES_PATH = TITLES / "extra_title_entries.json"
EXTRA_INDEX_PATH = TITLES / "extra_alias_index.json"

try:
    import opencc
    _T2S = opencc.OpenCC("t2s")
except Exception:
    _T2S = None


# 通用词别名（尤其英文 MOVIE/OVA/PV 等）容易在文件名里误命中：
# 例如「... PLAY MOVIE - [720P].mp4」会被别名 movie 误配成另一部 2019 年的剧场版。
_GENERIC_ALIASES = {
    "movie", "movies", "ova", "oad", "tv", "the", "part", "final", "special",
    "special", "pv", "cm", "op", "ed", "season", "vol", "anime", "play",
    "video", "bd", "dvd", "rip", "webrip", "bdrip", "1080p", "720p", "4k",
    "full", "episode", "ep", "trailer", "teaser", "music", "live",
}


def norm(s):
    s = unicodedata.normalize("NFKC", str(s)).lower()
    s = re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)
    if _T2S:
        s = _T2S.convert(s)
    return s


class TitleIndex:
    def __init__(self):
        self.series = json.loads(SERIES_PATH.read_text(encoding="utf-8"))
        self.by_id = {e["id"]: e for e in self.series}
        # 正式条目的 1~2 字 canonical 允许在长文件名里命中（如「某作品 上巻」）；
        # 任意短别名仍只允许整名相等，避免「背德」误配。
        self._short_canonical = {norm(e.get("canonical", "")) for e in self.series}
        self._short_canonical = {x for x in self._short_canonical if 1 <= len(x) <= 2}
        self.index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        # 合并 TXT 里 `/` 格式的中日英多译名参考（x开头 id），单独存放，不污染正式番剧表
        self.extra_count = 0
        if EXTRA_ENTRIES_PATH.exists() and EXTRA_INDEX_PATH.exists():
            try:
                extra_series = json.loads(EXTRA_ENTRIES_PATH.read_text(encoding="utf-8"))
                extra_index = json.loads(EXTRA_INDEX_PATH.read_text(encoding="utf-8"))
                for e in extra_series:
                    if e.get("id") and e["id"] not in self.by_id:
                        self.by_id[e["id"]] = e
                        self.extra_count += 1
                for a, ids in extra_index.items():
                    if not isinstance(ids, list):
                        continue
                    cur = self.index.setdefault(a, [])
                    for sid in ids:
                        if sid not in cur:
                            cur.append(sid)
            except Exception as ex:
                print(f"[TitleIndex] extra title index load failed: {ex}", file=sys.stderr)
        # 最长别名先查；短的只作为兜底
        self.aliases = sorted(self.index, key=len, reverse=True)

    @staticmethod
    def _sort_key(x):
        def _int(v):
            try:
                if v is None or v == "":
                    return 0
                return int(float(str(v).strip()))
            except Exception:
                return 0
        y = _int(x.get("year"))
        return (bool(x.get("extra")), bool(x.get("nsfw")), y <= 0, -_int(x.get("episodes")), y)

    def lookup(self, filename, limit=5):
        n = norm(Path(filename).stem if re.search(r"\.[A-Za-z0-9]{2,5}$", str(filename)) else filename)
        if not n or n in _GENERIC_ALIASES:
            return []
        best_len = 0
        ids = []
        matched = []
        for a in self.aliases:
            if a in _GENERIC_ALIASES:
                continue
            if a not in n:
                continue
            # 1~2 字的短别名只允许与文件名/目录名整体相等，避免「背德」命中
            # 长标题「背德的隐秘母爱…」这类误配。
            if len(a) < 3 and n != a:
                # 正式条目的 1~2 字 canonical（如 2 字短标题）允许出现在文件名中
                if a not in self._short_canonical:
                    continue
                if len(a) < 2:
                    continue
            if len(a) < best_len:
                # 别名按长度降序，后面更短的不可能超过当前最佳
                break
            if len(a) > best_len:
                best_len = len(a)
                ids = []
                matched = []
            ids.extend(self.index[a])
            matched.append(a)
        # 去重
        seen = set()
        cands = []
        for sid in ids:
            if sid in seen:
                continue
            seen.add(sid)
            e = self.by_id.get(sid)
            if not e:
                continue
            # 年份/集数只做弱排序；不要让没有年份的条目压过有年份的
            e = dict(e)
            e["_match_len"] = best_len
            e["_matched_alias"] = matched[0] if matched else ""
            cands.append(e)
        cands.sort(key=self._sort_key)
        if cands or len(n) < 4:
            return cands[:limit]
        # 用户只输入了长别名/长标题的前半段（如 Nidome no Yuusha）：
        # 允许「查询串是某个长别名/标题的前缀」，按别名由短到长排序减少误配。
        pref = []
        pbest = 0
        for a in self.index:
            if a in _GENERIC_ALIASES or len(a) <= len(n) or not a.startswith(n):
                continue
            if len(a) > len(n) * 3 + 12:
                continue
            if pbest and len(a) > pbest:
                continue
            pbest = len(a)
            for sid in self.index[a]:
                e = self.by_id.get(sid)
                if not e:
                    continue
                e = dict(e)
                e["_match_len"] = len(n)
                e["_matched_alias"] = a
                pref.append(e)
        seen = set()
        out = []
        for e in pref:
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            out.append(e)
        out.sort(key=self._sort_key)
        return out[:limit]

    def best(self, filename):
        c = self.lookup(filename, 1)
        return c[0] if c else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("filename", nargs="+")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    idx = TitleIndex()
    out = []
    for fn in args.filename:
        c = idx.lookup(fn)
        if args.json:
            out.append({"file": fn, "candidates": c})
        else:
            print(fn)
            if not c:
                print("  -> 未命中")
            for e in c:
                print(f"  -> {e['id']} {e['canonical']} | {e.get('year') or '?'} | {e.get('episodes') or '?'}集 | {e.get('_matched_alias')}")
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
