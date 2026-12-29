# -*- coding: utf-8 -*-
"""按番剧加载术语表，接入现有翻译链路。

目录：
  init/vocab/series/<规范名>/terms.tsv
  init/vocab/series/<series_id>/terms.tsv   # 可选，兼容 id

terms.tsv 列：
  ja        日文/ASR 里出现的写法（支持多个变体，一行一个）
  zh        固定中文
  bad_zh    模型容易产出的错译（可选，分号分隔）
  type      name/term/...
  note      备注

运行时：
  1. 用 anime_title_lookup 从文件名/父目录识别番剧；
  2. 把 ja->zh 注入 dict_names.TERMS，翻译前 protect；
  3. 把 bad_zh->zh 注入 dict_names.POST_FIX，翻译后纠正。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
INIT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(INIT / "vocab"))

import dict_names as DNAME  # noqa: E402
from anime_title_lookup import TitleIndex  # noqa: E402

SERIES_DIR = HERE / "series"
CHAR_DB = HERE / "characters" / "anime_characters.sqlite"
ARCHIVE_DIR = HERE / "cache" / "bangumi_archive" / "extract"
ARCHIVE_CACHE = HERE / "cache" / "bangumi_archive" / "subject_cache"
ANINAMES_DB = HERE / "cache" / "aninames" / "unlicensed.sqlite"
_INDEX = None
_CHAR_CON = None
_READ_MAPS = None


def _norm_flat(s: str) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    out = []
    for ch in s:
        c = ord(ch)
        if 0x30A1 <= c <= 0x30F6:
            ch = chr(c - 0x60)
        if ch.isalnum():
            out.append(ch)
    return "".join(out)


def _subject_id_for_entry(entry: dict) -> int | None:
    """本地 Bangumi Archive 回退：先用全量索引里的 subject_id，再用 aninames 跨语言番名桥。"""
    sid = str(entry.get("id") or "")
    con = _get_char_db()
    if con is not None and sid:
        try:
            row = con.execute("SELECT bangumi_subject_id FROM series WHERE series_id=?", (sid,)).fetchone()
            if row and row[0]:
                return int(row[0])
        except Exception:
            pass
    if not ANINAMES_DB.exists():
        return None
    titles = [str(entry.get("canonical") or "")]
    for t in entry.get("titles") or []:
        if isinstance(t, dict):
            titles.append(str(t.get("text") or t.get("title") or ""))
        elif t:
            titles.append(str(t))
    titles += [str(x) for x in (entry.get("aliases") or []) if x]
    keys: set[str] = set()
    try:
        import build_character_index as _BCI
        for t in titles:
            if t:
                keys |= _BCI.flat_variants(t)
    except Exception:
        keys = {_norm_flat(t) for t in titles if t}
    keys = {k for k in keys if len(k) >= 2}
    if not keys:
        return None
    try:
        acon = sqlite3.connect(f"file:{ANINAMES_DB}?mode=ro", uri=True)
        for k in list(keys)[:12]:
            for entity, _text in acon.execute(
                    "SELECT entity, text FROM names WHERE flat=? LIMIT 12", (k,)):
                if str(entity).startswith("w/bangumi:"):
                    try:
                        return int(str(entity).split(":", 1)[1])
                    except Exception:
                        continue
    except Exception:
        return None
    finally:
        try:
            acon.close()
        except Exception:
            pass
    return None


def _load_archive_characters(subject_id: int) -> list[dict]:
    """按 subject_id 从本地 Bangumi Archive JSONL 取角色（带磁盘缓存），只在 sqlite 索引缺该番时用。"""
    ARCHIVE_CACHE.mkdir(parents=True, exist_ok=True)
    cf = ARCHIVE_CACHE / f"{int(subject_id)}.json"
    if cf.exists():
        try:
            return json.loads(cf.read_text(encoding="utf-8"))
        except Exception:
            pass
    sc_path = ARCHIVE_DIR / "subject-characters.jsonlines"
    ch_path = ARCHIVE_DIR / "character.jsonlines"
    if not sc_path.exists() or not ch_path.exists():
        return []
    rels: dict[int, dict] = {}
    try:
        needle = f'"subject_id":{int(subject_id)},'
        with sc_path.open(encoding="utf-8") as f:
            for line in f:
                if needle not in line:
                    continue
                o = json.loads(line)
                if int(o.get("subject_id") or 0) != int(subject_id):
                    continue
                typ = int(o.get("type") or 0)
                cid = int(o.get("character_id") or 0)
                if cid and typ in (1, 2, 3, 4):
                    rels[cid] = {"type": typ, "order": int(o.get("order") or 0)}
    except Exception:
        rels = {}
    if not rels:
        cf.write_text("[]", encoding="utf-8")
        return []
    try:
        import build_character_index as _BCI
        parse_infobox = _BCI.parse_infobox
        clean = _BCI.clean
        t2s = _BCI._t2s
        has_han = _BCI.has_han
    except Exception:
        parse_infobox = lambda raw: ({}, {})  # noqa: E731
        clean = lambda s: str(s or "").strip()  # noqa: E731
        t2s = lambda s: str(s or "")  # noqa: E731
        has_han = lambda s: bool(re.search(r"[\u3400-\u9fff]", str(s or "")))  # noqa: E731
    out: list[dict] = []
    seen: set[int] = set()
    try:
        with ch_path.open(encoding="utf-8") as f:
            for line in f:
                if '"id":' not in line:
                    continue
                hit = None
                for cid in rels:
                    if cid in seen:
                        continue
                    if f'"id":{cid},' in line or f'"id": {cid},' in line:
                        hit = cid
                        break
                if hit is None:
                    continue
                seen.add(hit)
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                if int(o.get("id") or 0) != hit or int(o.get("role") or 0) != 1:
                    continue
                fields, aliases = parse_infobox(o.get("infobox") or "")
                name = clean(o.get("name"))
                if not name:
                    continue
                zh = (clean(fields.get("简体中文名"))
                      or clean(aliases.get("第二中文名"))
                      or clean(aliases.get("中文名"))
                      or clean(aliases.get("简体中文名")))
                if not zh and has_han(name):
                    zh = clean(t2s(name))
                reading = (clean(fields.get("纯假名"))
                           or clean(aliases.get("纯假名"))
                           or clean(fields.get("假名"))
                           or clean(aliases.get("假名")))
                ja_alt = clean(fields.get("日文名")) or clean(aliases.get("日文名"))
                info = rels[hit]
                out.append({
                    "name_ja": name,
                    "name_zh": zh,
                    "reading": reading,
                    "ja_alt": ja_alt,
                    "type": info["type"],
                    "order": info["order"],
                    "summary": str(o.get("summary") or "")[:300],
                })
                if len(seen) == len(rels):
                    break
    except Exception:
        pass
    out.sort(key=lambda x: (x.get("type") or 9, x.get("order") or 0))
    try:
        cf.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return out


def _get_char_db():
    global _CHAR_CON
    if _CHAR_CON is None:
        if not CHAR_DB.exists():
            return None
        _CHAR_CON = sqlite3.connect(f"file:{CHAR_DB}?mode=ro", uri=True)
    return _CHAR_CON


def _get_reading_maps():
    """全局人名读音词典：从全量角色库里已有 reading_ja 的条目学习。
    返回 (full_map, part_map)：
      full_map: 「蒼葉結月」-> 读音
      part_map: 「蒼葉」-> あおば / 「結月」-> ゆづき（按空格对齐姓/名分段）
    """
    global _READ_MAPS
    if _READ_MAPS is not None:
        return _READ_MAPS
    full_map, part_map = {}, {}
    con = _get_char_db()
    if con is None:
        _READ_MAPS = (full_map, part_map)
        return _READ_MAPS
    try:
        rows = con.execute(
            "SELECT name_ja, reading_ja, ja_alt FROM characters "
            "WHERE reading_ja IS NOT NULL AND reading_ja <> ''"
        ).fetchall()
    except Exception:
        rows = []
    for name, reading, alt in rows:
        reading = str(reading or "").strip()
        if not reading:
            continue
        variants = []
        for v in [str(name or "").strip()] + str(alt or "").split("|"):
            v = v.strip()
            if v and v not in variants:
                variants.append(v)
        rparts = [x for x in re.split(r"[\s　]+", reading) if x]
        for v in variants:
            vclean = v.replace(" ", "").replace("　", "")
            if vclean:
                full_map.setdefault(vclean, reading)
            vparts = [x for x in re.split(r"[\s　]+", v) if x]
            if len(vparts) >= 2 and len(vparts) == len(rparts):
                for vp, rp in zip(vparts, rparts):
                    if not re.search(r"[\u3040-\u30ff]", vp):
                        part_map.setdefault(vp, rp)
    _READ_MAPS = (full_map, part_map)
    return _READ_MAPS


def _infer_character_reading(name: str, ja_alt: str) -> str:
    """角色库没填 reading_ja 时，用全局读音词典按姓名分段推导。"""
    full_map, part_map = _get_reading_maps()
    variants = []
    for v in [str(name or "").strip()] + str(ja_alt or "").split("|"):
        v = v.strip()
        if v and v not in variants:
            variants.append(v)
    # 1) 同名角色在别处有读音
    for v in variants:
        clean = v.replace(" ", "").replace("　", "")
        if clean in full_map:
            return full_map[clean]
    # 2) 拆姓/名，逐段查读音（如 蒼葉 結月 => あおば + ゆづき）
    for v in variants:
        vparts = [x for x in re.split(r"[\s　]+", v) if x]
        if len(vparts) >= 2:
            # 部分缺失时，对缺失段用“该段作为完整名字”再查或用假名转换兜底
            out, ok = [], True
            for vp in vparts:
                rp = part_map.get(vp)
                if not rp:
                    try:
                        import pykakasi
                        rp = "".join((x.get("hira") or "") for x in pykakasi.kakasi().convert(vp))
                    except Exception:
                        rp = ""
                if not rp:
                    ok = False
                    break
                out.append(rp)
            if ok and out:
                return "".join(out)
    return ""


def _load_character_terms(entry: dict) -> int:
    """从全量人名索引加载该番的角色术语；不依赖外部网络。"""
    con = _get_char_db()
    if con is None:
        DNAME.SERIES_CHARS.clear()
        return 0
    sid = str(entry.get("id") or "")
    DNAME.SERIES_CHARS.clear()
    # 角色档案：用于通用同音异字人名纠正（读音相同但汉字写错时改回官方写法）
    try:
        for name_ja, reading_ja, name_zh, ja_alt in con.execute(
            "SELECT name_ja, reading_ja, name_zh, ja_alt FROM characters WHERE series_id = ?",
            (sid,),
        ):
            name_ja = str(name_ja or "").strip()
            if not name_ja:
                continue
            reading_ja = str(reading_ja or "").strip()
            ja_alt = str(ja_alt or "").strip()
            if not reading_ja:
                reading_ja = _infer_character_reading(name_ja, ja_alt)
            DNAME.SERIES_CHARS.append(
                (name_ja, reading_ja, str(name_zh or "").strip(), ja_alt)
            )
    except Exception as e:
        print(f"[词库] 角色读音档案读取失败（继续）：{e}")
    n = 0
    DNAME.SERIES_CHAR_DESCS.clear()
    _arch: list[dict] = []
    if not DNAME.SERIES_CHARS:
        # sqlite 全量索引没匹配到该番 → 直接查以前下载的 Bangumi Archive JSONL（本地离线）
        try:
            _sid = _subject_id_for_entry(entry)
            if _sid:
                _arch = _load_archive_characters(_sid)
                if _arch:
                    print(f"[词库] Bangumi 本地归档补充 {len(_arch)} 个角色（subject={_sid}）")
                for c in _arch:
                    name_ja = str(c.get("name_ja") or "").strip()
                    if not name_ja:
                        continue
                    name_zh = str(c.get("name_zh") or "").strip()
                    reading_ja = str(c.get("reading") or "").strip()
                    ja_alt = str(c.get("ja_alt") or "").strip()
                    if not reading_ja:
                        reading_ja = _infer_character_reading(name_ja, ja_alt)
                    DNAME.SERIES_CHARS.append((name_ja, reading_ja, name_zh, ja_alt))
                    if name_zh and name_ja not in DNAME.SERIES_TERMS:
                        DNAME.SERIES_TERMS[name_ja] = name_zh
                        n += 1
        except Exception as e:
            print(f"[词库] Bangumi 本地归档回退失败（继续）：{e}")
    else:
        # sqlite 已有角色名：补查本地归档的 summary，供人名定名时判断人物性格/身份
        try:
            _sid = _subject_id_for_entry(entry)
            if _sid:
                _arch = _load_archive_characters(_sid)
        except Exception:
            _arch = []
    for c in _arch:
        _nj = str(c.get("name_ja") or "").strip()
        _sm = str(c.get("summary") or "").replace("\r", " ").replace("\n", " ").strip()
        if _nj and _sm:
            DNAME.SERIES_CHAR_DESCS[_nj] = _sm[:260]
    try:
        rows = con.execute(
            "SELECT ja, zh FROM terms WHERE series_id = ?",
            (sid,),
        )
        for ja, zh in rows:
            ja, zh = str(ja or "").strip(), str(zh or "").strip()
            if ja and zh:
                DNAME.SERIES_TERMS[ja] = zh
                n += 1
    except Exception as e:
        print(f"[词库] 全量人名索引读取失败（继续）：{e}")
        return 0
    return n


_ONLINE_TRIED: set[str] = set()


def enrich_online_characters(entry: dict, log=print) -> int:
    """已停用：不再联网查询 Bangumi / 萌娘百科。人名只从本地番剧索引、角色库与本地词表加载。"""
    return 0


def _get_index():
    global _INDEX
    if _INDEX is None:
        _INDEX = TitleIndex()
    return _INDEX


def _safe(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "_", s).strip()
    s = re.sub(r'[.…]+$', "", s).strip()
    return s[:80] or "unknown"


def _title_probe_variants(q: str) -> list[str]:
    """把发布文件夹/文件名清洗成标题索引能命中的写法。

    例：「[ばにぃうぉ～か～]OVA屈辱 [4K]」→「OVA 屈辱」→ 命中「屈辱」。
    索引对连续拉丁+汉字（OVA屈辱）不友好，需要在中间补空格。
    """
    raw = str(q or "").strip()
    if not raw:
        return []
    out: list[str] = []

    def add(s: str) -> None:
        s = re.sub(r"\s+", " ", str(s or "")).strip(" ._-")
        if s and s not in out:
            out.append(s)

    add(raw)
    s = raw
    # 去掉字幕组/画质/年份等方括号、圆括号标签；保留括号外正文
    s = re.sub(r"\[[^\]]*\]|【[^】]*】|\([^)]*\)|（[^）]*）", " ", s)
    s = re.sub(r"[._]+", " ", s)
    # 去掉常见资源后缀与集数尾标
    s = re.sub(r"(?i)\b(1080p|720p|2160p|4k|8k|webrip|web-dl|webdl|bluray|bdrip|hevc|10bit|x265|x264|aac|flac)\b", " ", s)
    s = re.sub(r"[＃#]\s*\d+\s*$", " ", s)
    s = re.sub(r"\s+(?:第?\s*\d+\s*[集话話]?)\s*$", " ", s)
    add(s)
    # 拉丁/数字与 CJK 之间补空格（OVA屈辱 → OVA 屈辱；不改变纯中文标题）
    s2 = re.sub(r"(?<=[A-Za-z0-9])(?=[\u3040-\u30ff\u3400-\u9fff])", " ", s)
    s2 = re.sub(r"(?<=[\u3040-\u30ff\u3400-\u9fff])(?=[A-Za-z0-9])", " ", s2)
    add(s2)
    return out


def _probe_has_title(q: str) -> bool:
    """判断路径片段是否带有“可作为番名”的文字，避免把带明确标题但索引未收录的作品
    拿去用字幕内容反推而误配到别的番。"""
    s = re.sub(r"\[[^\]]*\]|【[^】]*】|\([^)]*\)|（[^）]*）", "", str(q or ""))
    if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", s):
        return True
    # 纯英文标题至少 3 个连续字母，且不是画质/格式词
    words = [w for w in re.findall(r"[A-Za-z]{3,}", s)
             if w.lower() not in ("video", "videos", "movie", "anime", "download", "output",
                                  "webrip", "bluray", "bdrip", "hevc", "1080p", "720p", "2160p")]
    return bool(words)


def _find_entry(src: str, explicit: str | None = None, content_text: str | None = None):
    if not explicit:
        # 显式番名覆盖：<视频路径>.series.txt 第一行（例如“示例作品”）。
        # 即使该番不在全量索引里，也允许加载 init/vocab/series/<名字>/terms.tsv 与 zh_line.tsv。
        hint_file = Path(str(src) + ".series.txt")
        if hint_file.is_file():
            try:
                hint = next((x.strip() for x in hint_file.read_text(encoding="utf-8-sig").splitlines() if x.strip()), "")
            except Exception:
                hint = ""
            if hint:
                explicit = hint
    idx = _get_index()
    if explicit:
        s = str(explicit).strip()
        for e in idx.series:
            if e["id"] == s or e["canonical"] == s:
                return e, [e], "explicit"
        # 本地显式系列目录优先于模糊别名：例如 示例作品 在索引里可能被错配到别的番，
        # 只要 init/vocab/series/<名字>/ 下已有本地词表，就按这个本地系列加载。
        nm = _safe(s)
        local_dir = SERIES_DIR / nm
        if local_dir.exists() and any((local_dir / fn).exists() for fn in
                                      ("terms.xlsx", "terms.tsv", "zh_line.tsv")):
            synthetic = {"id": nm, "canonical": nm, "year": "", "aliases": []}
            return synthetic, [synthetic], "series-hint"
        # 也允许用别名指定
        c = idx.lookup(s)
        if c:
            return c[0], c, "explicit-alias"
        # 索引里没有：作为独立显式系列名，后续按 series/<名字>/ 目录加载本地词表
        synthetic = {"id": nm, "canonical": nm, "year": "", "aliases": []}
        return synthetic, [synthetic], "series-hint"

    p = Path(str(src))
    # 目录名优先于文件名：番名通常在文件夹上（如 犬夜叉\第001话 超越时代的少女...），
    # 文件名里常带集数/副标题，直接用文件名容易误命中短别名。
    probes = []
    try:
        is_file = bool(p.suffix) and (not p.exists() or p.is_file())
    except Exception:
        is_file = bool(p.suffix)
    file_probe = p.name if is_file else ""
    for par in p.parents:
        nm = getattr(par, "name", "")
        if nm and nm not in probes and nm.strip().lower() not in (
                "downloads", "download", "video", "videos", "anime", "动漫", "未看动漫",
                "已看动漫", "新番", "动画", "电影", "电视剧", "下载", "普通下载", "新建文件夹",
                "test", "测试", "temp", "tmp", "output", "字幕输出", "f:", "d:", "e:", "c:"):
            probes.append(nm)
    if file_probe:
        probes.append(file_probe)
    for q in probes:
        for vq in _title_probe_variants(q):
            try:
                cands = idx.lookup_title(vq)
            except AttributeError:
                cands = idx.lookup(vq)
            if cands:
                return cands[0], cands, f"auto:{vq}"
    # 内容反推：仅在路径里确实没有可用番名（如 1\1.mp4、01.mp4）时才启用。
    # 像「[组]OVA屈辱 [4K]」这种路径已有明确标题、只是索引没收录的作品，不能拿字幕里的
    # 普通词去反推，否则会被误配到《海贼王》等完全无关的番（还会污染词库目录）。
    try:
        if not any(_probe_has_title(q) for q in probes):
            import global_unique as _GU
            _txt = content_text
            if not _txt:
                p0 = Path(str(src))
                for ext in (".srt", ".ass", ".vtt", ".lrc"):
                    for cand in (p0.with_suffix(ext), p0.with_suffix(".zh" + ext), p0.with_suffix(".ja" + ext)):
                        if cand.is_file():
                            try:
                                _txt = cand.read_text(encoding="utf-8-sig", errors="ignore")[:300000]
                            except Exception:
                                _txt = ""
                            if _txt:
                                break
                    if _txt:
                        break
            if _txt:
                _ce = _GU.infer_series_from_text(_txt)
                if _ce:
                    return _ce, [_ce], "content:" + ",".join(_ce.get("_content_names") or [])[:60]
    except Exception:
        pass
    # 本地词库目录名直接出现在父文件夹名里（没有联网索引的新番/里番，只要之前建过词表就能沿用）
    try:
        pname = p.parent.name or ""
        if pname:
            low = pname.lower()
            for d in sorted(SERIES_DIR.iterdir(), key=lambda x: -len(x.name)):
                if not d.is_dir() or not d.name or d.name in ("_dirs", "_未识别"):
                    continue
                if d.name.lower() not in low:
                    continue
                if not any((d / fn).exists() for fn in (
                        "terms.xlsx", "terms.tsv", "terms_folder.tsv", "terms_auto.tsv",
                        "zh_line.tsv", "reference_line.tsv", "sentences.xlsx")):
                    continue
                synthetic = {"id": d.name, "canonical": d.name, "year": "", "aliases": []}
                return synthetic, [synthetic], "local-dir"
    except Exception:
        pass
    # 兜底：搜不到番名时，直接用视频所在文件夹名作为词库目录名（例如 E:\1\1.MP4 -> series\1）。
    # 同一文件夹视为同一部作品（多集共享一份术语表），文件夹名 1 个字也照样建库。
    try:
        pname = p.parent.name or ""
        nm = _safe(pname)
        if nm and nm not in ("_dirs", "_未识别"):
            synthetic = {"id": nm, "canonical": nm, "year": "", "aliases": [], "_folder_fallback": True}
            return synthetic, [synthetic], "folder-fallback"
    except Exception:
        pass
    return None, [], "auto-miss"


def _candidate_paths(entry: dict) -> list[Path]:
    names = []
    if entry.get("id"):
        names.append(str(entry["id"]))
    if entry.get("canonical"):
        names.append(_safe(entry["canonical"]))
    out = []
    for fn in ("terms.xlsx", "terms.tsv"):
        for n in names:
            p = SERIES_DIR / n / fn
            if p not in out:
                out.append(p)
    return out


def _auto_path(entry: dict) -> Path:
    name = _safe(entry.get("canonical") or entry.get("id") or "unknown")
    return SERIES_DIR / name / "terms_auto.tsv"


def _folder_terms_path(entry: dict) -> Path:
    """同番/同文件夹统一自动术语表（可人工编辑 zh，下一次加载立即生效）。"""
    names = []
    for k in ("canonical", "id"):
        v = entry.get(k)
        if v:
            n = _safe(str(v))
            if n and n not in names:
                names.append(n)
    return SERIES_DIR / (names[0] if names else "unknown") / "terms_folder.tsv"


def dir_terms_path(src: str) -> Path:
    """目录级统一术语表：同一文件夹的所有视频永远共享同一份人名/术语表，
    不依赖标题索引是否把两集识别成同一个番剧。"""
    import hashlib
    parent = Path(str(src)).resolve().parent
    key = os.path.normcase(str(parent))
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
    nm = _safe(parent.name or "root")[:40]
    return SERIES_DIR / "_dirs" / f"{nm}__{h}" / "terms_folder.tsv"


def _iter_table_rows(path: Path):
    """逐行返回表格字符串列表；支持 .xlsx（新标准）与 .tsv（旧兼容）。"""
    p = Path(path)
    if p.suffix.lower() == ".xlsx":
        try:
            from xlsx_io import read_table as _rt
        except Exception:
            try:
                from .xlsx_io import read_table as _rt
            except Exception:
                _rt = None
        if _rt is not None:
            for row in _rt(p):
                yield [str(x) for x in row]
            return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        yield line.split("\t")


def _load_tsv(path: Path, readings: bool = False) -> int:
    """加载 terms.xlsx / terms.tsv；同 key 后加载的覆盖先加载的。

    列：ja / zh / bad_zh / bad_ja / type / note
      bad_zh：模型容易产出的错译，翻译后纠正为 zh
      bad_ja：ASR 同音误听，识别后先纠正为 ja（不是 zh）
      readings=True：把手工术语也登记进角色读音索引，让「いぬやしゃ→犬夜叉」这类纯读音自动归一。
    """
    n = 0
    if not Path(path).exists():
        return 0
    for parts in _iter_table_rows(Path(path)):
        if len(parts) < 2:
            continue
        ja, zh = str(parts[0]).strip(), str(parts[1]).strip()
        if not ja or not zh:
            continue
        if ja.lower() == "ja" and zh.lower() == "zh":
            continue
        if ja == "日文原文" and zh in ("中文译名", "中文", "译文"):
            continue
        DNAME.SERIES_TERMS[ja] = zh
        if readings:
            _add_glossary_ja(ja, zh)
        n += 1
        bad_zh = str(parts[2]).strip() if len(parts) > 2 else ""
        if bad_zh:
            for b in re.split(r"[;,；，]", bad_zh):
                b = b.strip()
                if b:
                    DNAME.SERIES_POST_FIX[b] = zh
        bad_ja = str(parts[3]).strip() if len(parts) > 3 else ""
        if bad_ja:
            # terms.xlsx 的「错听写法」只做翻译直替换（错听日文 -> 固定中文），
            # 不再进入 ASR 纠错；ASR 日文只由 asr_fix.xlsx 修改。
            for b in re.split(r"[;,；，]", bad_ja):
                b = b.strip()
                if b and b != ja:
                    DNAME.SERIES_TERMS[b] = zh
    return n


def _register_reading_aliases() -> int:
    """把角色库里的唯一读音登记为翻译直替换别名（如 いぬやしゃ -> 犬夜叉）。
    只用于翻译层 protect_plain，不改 ASR 日文；手工 terms 已有的 key 不覆盖。
    同一读音对应多个不同中文名时放弃，避免译错。"""
    n = 0
    by = {}
    for it in DNAME.SERIES_CHARS:
        try:
            name, reading, zh, alt = (list(it) + ["", "", "", ""])[:4]
        except Exception:
            continue
        name = str(name or "").strip()
        zh = str(zh or "").strip()
        if not name or not zh:
            continue
        r = DNAME._norm_kana(str(reading or ""))
        if len(r) < 2 or not re.search(r"[\u3040-\u30ff]", r):
            continue
        by.setdefault(r, set()).add(zh)
    for r, zhs in by.items():
        if len(zhs) != 1 or r in DNAME.SERIES_TERMS:
            continue
        DNAME.SERIES_TERMS[r] = next(iter(zhs))
        n += 1
    return n


def _add_glossary_ja(ja: str, zh: str = "") -> None:
    """登记当前番/目录统一术语的日文写法；并加入角色读音档案用于同音异字规范化。"""
    ja = str(ja or "").strip()
    if not ja:
        return
    if ja not in DNAME.SERIES_GLOSSARY_JA:
        DNAME.SERIES_GLOSSARY_JA.append(ja)
    if len(ja) < 2:
        return
    for it in DNAME.SERIES_CHARS:
        try:
            if it[0] == ja:
                return
        except Exception:
            continue
    reading = ""
    try:
        import pykakasi
        reading = "".join((x.get("hira") or "") for x in pykakasi.kakasi().convert(ja))
    except Exception:
        reading = ""
    DNAME.SERIES_CHARS.append((ja, reading, str(zh or "").strip(), ""))


def _load_folder_tsv(path: Path) -> tuple[int, int]:
    """加载统一自动术语表 terms_folder.tsv。

    列：ja / zh（可为空）/ bad_zh / bad_ja / type / note
    - zh 非空：注入 SERIES_TERMS，翻译前保护、翻译后纠正；
    - zh 为空：仍登记为识别规范词（后续集数遇到同音误听自动改回本写法），
      等人工在文件里补上 zh 后下一集即按固定译名保护。
    """
    n = nz = 0
    if not path.exists():
        return 0, 0
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 1:
            continue
        ja = parts[0].strip()
        zh = parts[1].strip() if len(parts) > 1 else ""
        if not ja or ja.lower() == "ja":
            continue
        _add_glossary_ja(ja, zh)
        n += 1
        if zh:
            DNAME.SERIES_TERMS[ja] = zh
            nz += 1
        bad_zh = parts[2].strip() if len(parts) > 2 else ""
        if bad_zh and zh:
            for b in re.split(r"[;,；，]", bad_zh):
                b = b.strip()
                if b:
                    DNAME.SERIES_POST_FIX[b] = zh
        bad_ja = parts[3].strip() if len(parts) > 3 else ""
        if bad_ja:
            for b in re.split(r"[;,；，]", bad_ja):
                b = b.strip()
                if b:
                    DNAME.SERIES_MISHEAR[b] = ja
    return n, nz


def _load_line_fix(path: Path) -> int:
    """加载 <番剧>/zh_line.tsv：两列（日文整句 / 已核对中文），整句命中时直接采用。"""
    n = 0
    if not path.exists():
        return 0
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        ja, zh = parts[0].strip(), parts[1].strip()
        if ja.lower() == "ja" and zh.lower() == "zh":
            continue
        if ja and zh:
            DNAME.LINE_FIX[DNAME.norm_line_key(ja)] = zh
            n += 1
    return n


def _load_sentence_xlsx(path: Path) -> int:
    """加载 <番剧>/sentences.xlsx：两列（日文 / 中文），人工指定句子或短语的翻译。
    - 整句命中：LINE_FIX 直接采用，跳过模型；
    - 短语命中：同时写入 SERIES_TERMS，翻译前直替换，优先级高于普通术语/人名；
    - 不参与 ASR 日文纠错。"""
    n = 0
    path = Path(path)
    if not path.exists():
        return 0
    try:
        from xlsx_io import read_table
        rows = read_table(path)
    except Exception:
        return 0
    for parts in rows:
        if len(parts) < 2:
            continue
        ja, zh = str(parts[0]).strip(), str(parts[1]).strip()
        if not ja or not zh:
            continue
        if ja.lower() in ("ja", "日文", "日文原文", "原文") and zh.lower() in ("zh", "中文", "中文译文", "译文"):
            continue
        DNAME.LINE_FIX[DNAME.norm_line_key(ja)] = zh
        DNAME.SERIES_TERMS[ja] = zh
        n += 1
    return n


def _infer_domain(src: str) -> str:
    # 统一走 style_memory.detect_domain（支持路径关键词 + hentai_titles.txt + 显式域），
    # 避免旧版只认“里番”字样而把独立里番文件夹误判为表番、覆盖已设置的 SUBAUTO_DOMAIN。
    try:
        import style_memory as _SM
        d = _SM.detect_domain(src)
        if d in ("normal", "hentai"):
            return d
    except Exception:
        pass
    low = str(src or "").replace("/", "\\").lower()
    for k in ("里番", "里番动漫", "成人动漫", "工口", "18禁", "h动漫",
              "魔穗", "宵夜字幕", "夜樱字幕", "脸肿字幕", "ピスはめ", "乱交学园", "乱交学園"):
        if k in low:
            return "hentai"
    return "normal"


def _merge_gate_constants() -> int:
    """把当前作用域（global/domain/series）的整句常量并入 LINE_FIX；不做任何子串替换。"""
    try:
        import lexicon_gate as _LG
        scoped = _LG.line_constants_for_scope()
        n = 0
        for k, zh in scoped.items():
            if k and zh and k not in DNAME.LINE_FIX:
                DNAME.LINE_FIX[k] = zh
                n += 1
        return n
    except Exception as e:
        print(f"[词库] 刀闸常量加载失败（继续）：{e}")
        return 0


def unknown_series_dir(src: str) -> Path:
    """未识别到番名时的兜底词库目录：series/_未识别/<文件夹名>__<hash>/。"""
    import hashlib
    parent = Path(str(src)).resolve().parent
    key = os.path.normcase(str(parent))
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
    nm = _safe(parent.name or "root")[:40]
    return SERIES_DIR / "_未识别" / f"{nm}__{h}"


def _hide_txt_json_enabled() -> bool:
    """全局选项：隐藏 TXT / JSON 时，不再为词库目录生成说明 TXT。"""
    try:
        cfg = json.loads((INIT.parent / "config.json").read_text(encoding="utf-8"))
        g = cfg.get("gui") if isinstance(cfg, dict) else {}
        return bool((g or {}).get("hide_txt_json", False))
    except Exception:
        return False


GUIDE_FILENAME = "先看我_词库修改.txt"


def _guide_text(name: str, fallback: bool = False) -> str:
    """每个词库目录一份精简说明：只讲改哪里、怎么写（XLSX 版）。"""
    if fallback:
        return (
            "未匹配到番名：按视频所在文件夹名建库（如 E:\\1\\1.MP4 → series\\1），已建空词库。\n"
            "直接改本目录 3 个 xlsx；也可在 KoeSub「术语库管理 → 番剧词库」里改。\n\n"
            "① asr_fix.xlsx —— 只改 ASR 日文：错听 → 正确日文\n"
            "   错听/错字    正确写法\n\n"
            "② terms.xlsx —— 只用于翻译：日文 → 固定中文\n"
            "   日文原文    中文译名    错误译文    错听写法\n"
            "   中文译名不能空；错听写法多个用英文逗号。\n\n"
            "③ sentences.xlsx —— 人工指定句子/短语翻译：日文原文 → 中文译文\n"
            "   日文原文    中文译文\n"
            "   整句命中直接输出；短语命中翻译前直替换；优先级最高，不改日文。\n\n"
            "同名日文名/术语：本番优先，本番没写才用全局。\n"
            "优先级：本番 sentences/整句词典 > 本番 terms/人名直替换 > 全局兜底 > 翻译模型。\n"
            "asr_fix 没写、terms/sentences 也没有 → 交给模型翻译。\n"
            "别改：terms_folder.tsv、terms_bangumi.tsv（自动生成）。\n"
        )
    if name == "犬夜叉":
        return (
            "改词库：本目录 3 个 xlsx；也可在软件「术语库管理 → 番剧词库」直接改。\n"
            "改完勾「强制重跑」。\n\n"
            "① asr_fix.xlsx —— 只改 ASR 日文：错听 → 正确日文\n"
            "   错听/错字    正确写法\n"
            "   犬屋さん     いぬやしゃ\n"
            "   犬屋         いぬやしゃ\n"
            "   き桔梗。     桔梗\n"
            "   这里写什么，日文原文就输出什么；其他表都不再改日文。\n\n"
            "② terms.xlsx —— 只用于翻译：日文 → 固定中文\n"
            "   日文原文    中文译名    错误译文    错听写法\n"
            "   犬夜叉      犬夜叉                  犬屋さん,犬屋\n"
            "   かごめ      戈薇\n"
            "   桔梗        桔梗                    き桔梗。,き桔梗\n"
            "   翻译前直替换，模型不得改写；错听写法只用于翻译，不改日文。\n"
            "   人名库已有读音：识别出「いぬやしゃ」自动翻成「犬夜叉」。\n\n"
            "③ sentences.xlsx —— 人工指定句子/短语翻译\n"
            "   日文原文    中文译文\n"
            "   だって。    可是\n"
            "   整句命中直接输出；短语命中翻译前直替换；优先级最高，不改日文。\n\n"
            "同名日文名/术语：本番优先，本番没写才用全局。\n"
            "优先级：本番 sentences/整句词典 > 本番 terms/人名直替换 > 全局兜底 > 翻译模型。\n"
            "asr_fix 没写、terms/sentences 也没有 → 交给模型翻译。\n"
            "全局：init\\vocab\\asr_fix_all.xlsx\n"
            "别改：terms_folder.tsv、terms_bangumi.tsv（自动生成）。\n"
        )
    return (
        "改词库：本目录 3 个 xlsx；也可在软件「术语库管理 → 番剧词库」直接改。\n"
        "改完勾「强制重跑」。\n\n"
        "① asr_fix.xlsx —— 只改 ASR 日文：错听 → 正确日文\n"
        "   错听/错字    正确写法\n"
        "   错听词        正确词\n"
        "   这里写什么，日文原文就输出什么。\n\n"
        "② terms.xlsx —— 只用于翻译：日文 → 固定中文\n"
        "   日文原文    中文译名    错误译文    错听写法\n"
        "   正确日文    固定中文                错听写法1,错听写法2\n"
        "   中文译名不能空；错听写法多个用英文逗号，只做翻译直替换，不改日文。\n\n"
        "③ sentences.xlsx —— 人工指定句子/短语翻译：日文原文 → 中文译文\n"
        "   日文原文    中文译文\n"
        "   整句命中直接输出；短语命中翻译前直替换；优先级最高，不改日文。\n\n"
        "同名日文名/术语：本番优先，本番没写才用全局。\n"
        "优先级：本番 sentences/整句词典 > 本番 terms/人名直替换 > 全局兜底 > 翻译模型。\n"
        "asr_fix 没写、terms/sentences 也没有 → 交给模型翻译。\n"
        "全局：init\\vocab\\asr_fix_all.xlsx\n"
        "别改：terms_folder.tsv、terms_bangumi.tsv（自动生成）。\n"
    )


def _backup_legacy_tsv(folder: Path, stem: str) -> None:
    """迁移到 xlsx 后直接删除旧 tsv，不保留无用备份。"""
    try:
        src = folder / f"{stem}.tsv"
        if src.exists():
            src.unlink()
    except Exception:
        pass


def _ensure_xlsx(folder: Path, stem: str) -> Path:
    """确保 terms.xlsx / asr_fix.xlsx 存在；旧 tsv 迁入后直接删除。"""
    xp = folder / f"{stem}.xlsx"
    tp = folder / f"{stem}.tsv"
    if xp.exists():
        return xp
    try:
        from xlsx_io import write_table
    except Exception:
        write_table = None
    if write_table is None:
        return xp
    if stem == "terms":
        headers = ["日文原文", "中文译名", "错误译文", "错听写法"]
        sheet = "术语"
    elif stem == "sentences":
        headers = ["日文原文", "中文译文"]
        sheet = "指定句子翻译"
    else:
        headers = ["错听/错字", "正确写法"]
        sheet = "识别纠错"
    rows = []
    if tp.exists():
        try:
            for parts in _iter_table_rows(tp):
                p = [str(x).strip() for x in parts]
                if not p or not any(p):
                    continue
                a = p[0].strip()
                b = p[1].strip() if len(p) > 1 else ""
                if a.lower() in ("ja", "wrong", "# ja") or a in ("日文原文", "错听/错字"):
                    continue
                rows.append(p[:len(headers)])
        except Exception:
            rows = []
    try:
        write_table(xp, headers, rows, sheet=sheet)
        if tp.exists():
            _backup_legacy_tsv(folder, stem)
    except Exception:
        pass
    return xp


def ensure_vocab_files(folder: Path, name: str = "", fallback: bool = False) -> None:
    """确保词库目录存在：精简 TXT 说明 + 空 terms.xlsx / asr_fix.xlsx / sentences.xlsx（不覆盖已有文件）。"""
    try:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        if not _hide_txt_json_enabled():
            guide = folder / GUIDE_FILENAME
            need_guide = not guide.exists()
            if not need_guide:
                try:
                    old = guide.read_text(encoding="utf-8", errors="ignore")
                    if "terms.tsv" in old or "asr_fix.tsv" in old or ".xlsx" not in old or "sentences.xlsx" not in old:
                        need_guide = True
                except Exception:
                    need_guide = True
            if need_guide:
                guide.write_text(_guide_text(name, fallback), encoding="utf-8")
        _ensure_xlsx(folder, "terms")
        _ensure_xlsx(folder, "asr_fix")
        _ensure_xlsx(folder, "sentences")
    except Exception as e:
        try:
            print(f"[词库] 创建词库说明/空模板失败（继续）：{e}")
        except Exception:
            pass


def _export_bangumi_xlsx(series_dir: Path, cache_path: Path, series_name: str = ""):
    """把 terms_bangumi.tsv 同步导出一份美观的 terms_bangumi.xlsx（运行时仍读 tsv，快且稳）。"""
    try:
        if not cache_path.exists():
            return
        xlsx_path = cache_path.with_suffix(".xlsx")
        if xlsx_path.exists() and xlsx_path.stat().st_mtime >= cache_path.stat().st_mtime:
            return
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        rows = []
        for ln in cache_path.read_text(encoding="utf-8").splitlines():
            if not ln.strip() or ln.lstrip().startswith("#"):
                continue
            parts = ln.split("\t")
            while len(parts) < 6:
                parts.append("")
            rows.append(parts[:6])
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "独立官方人名库"
        ws.append([f"独立番人名库 · {series_name or series_dir.name}"])
        ws.merge_cells("A1:F1")
        ws["A1"].font = Font(name="Microsoft YaHei", size=14, bold=True, color="FFFFFF")
        ws["A1"].fill = PatternFill("solid", fgColor="1F2630")
        ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 28
        headers = ["日文原文", "中文标准名", "错误中文写法", "错误日文写法", "类型", "备注"]
        ws.append(headers)
        thin = Side(style="thin", color="D9DEE7")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        for c in range(1, 7):
            cell = ws.cell(row=2, column=c)
            cell.font = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="3B4757")
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = border
        ws.row_dimensions[2].height = 22
        for i, r in enumerate(rows, start=3):
            ws.append(r)
            fill = PatternFill("solid", fgColor="F4F6F9" if i % 2 == 0 else "FFFFFF")
            for c in range(1, 7):
                cell = ws.cell(row=i, column=c)
                cell.font = Font(name="Microsoft YaHei", size=10, color="1E2430")
                cell.fill = fill
                cell.border = border
                cell.alignment = Alignment(vertical="center", wrap_text=(c == 6))
            ws.row_dimensions[i].height = 20
        for col, width in (("A", 24), ("B", 20), ("C", 26), ("D", 24), ("E", 12), ("F", 28)):
            ws.column_dimensions[col].width = width
        ws.freeze_panes = "A3"
        ws.auto_filter.ref = f"A2:F{max(2, len(rows) + 2)}"
        wb.save(xlsx_path)
    except Exception as _e:
        print(f"[词库] 人名库 xlsx 导出跳过：{_e}")


def load_for_source(src: str, explicit: str | None = None, content_text: str | None = None):
    """识别番剧并加载术语；返回 entry 或 None。错误不阻断主流程。"""
    _dom = _infer_domain(src)
    try:
        import style_memory as _SM
        _SM.set_active_domain(_dom)
    except Exception:
        pass
    try:
        import lexicon_gate as _LG
        _LG.configure(domain=_dom, source=src)
    except Exception:
        _LG = None
    try:
        entry, cands, how = _find_entry(src, explicit, content_text=content_text)
    except Exception as e:
        print(f"[词库] 番剧识别失败：{e}")
        return None
    if not entry:
        print("[词库] 未识别到番剧，使用全局/分域词库")
        DNAME.SERIES_TERMS.clear()
        DNAME.SERIES_CHARS.clear()
        DNAME.SERIES_CHAR_DESCS.clear()
        DNAME.SERIES_GLOSSARY_JA.clear()
        DNAME.SERIES_POST_FIX.clear()
        DNAME.SERIES_MISHEAR.clear()
        DNAME.LINE_FIX.clear()
        try:
            _ud = unknown_series_dir(src)
            _fn = _safe(Path(str(src)).resolve().parent.name or "unknown")
            ensure_vocab_files(_ud, _fn, fallback=True)
            _manual_u = _ud / "terms.xlsx"
            if not _manual_u.exists():
                _manual_u = _ud / "terms.tsv"
            _nu = _load_tsv(_manual_u, readings=True)
            _nsu = _load_sentence_xlsx(_ud / "sentences.xlsx")
            if _nu:
                print(f"[词库] 未识别番名，已加载手动词库 {_nu} 条：{_manual_u}")
            if _nsu:
                print(f"[词库] 未识别番名，已加载指定句子 {_nsu} 条：{_ud / 'sentences.xlsx'}")
            if not _nu and not _nsu:
                print(f"[词库] 未识别番名，已建空词库（手动填写）：{_ud}")
        except Exception as _e:
            print(f"[词库] 未识别番名兜底词库准备失败（继续）：{_e}")
        _merge_gate_constants()
        try:
            os.environ.pop("SUBAUTO_SERIES_ACTIVE", None)
        except Exception:
            pass
        return None

    if how == "series-hint":
        print(f"[词库] 番剧：{entry['canonical']}（来自 .series.txt 显式指定）")
    elif how == "folder-fallback":
        print(f"[词库] 番剧：未命中索引，按文件夹统一词库：{entry['canonical']}")
    elif how == "local-dir":
        print(f"[词库] 番剧：{entry['canonical']}（本地词库目录命中）")
    else:
        print(f"[番名] 已找到番名ID：{entry['id']}，番名：{entry['canonical']} [{how}]")
    if len(cands) > 1:
        print("       候选：" + " | ".join(f"{x['canonical']}({x.get('year') or '?'})" for x in cands[:3]))
    # 记录当前番名，供翻译风格记忆 style_memory 读取对应的本地字幕组资料
    try:
        os.environ["SUBAUTO_SERIES_ACTIVE"] = str(entry.get("canonical") or "")
    except Exception:
        pass
    # 每个源文件重新加载自己的番剧词表，先清掉上一部留下的词，避免跨番污染
    DNAME.SERIES_TERMS.clear()
    DNAME.SERIES_CHARS.clear()
    DNAME.SERIES_CHAR_DESCS.clear()
    DNAME.SERIES_GLOSSARY_JA.clear()
    DNAME.SERIES_POST_FIX.clear()
    DNAME.SERIES_MISHEAR.clear()
    DNAME.LINE_FIX.clear()
    # 配置刀闸作用域：domain + 当前番规范名/ID；只允许命中本番/本域/全局整句常量
    if _LG is not None:
        try:
            _names = [str(entry.get("canonical") or ""), str(entry.get("id") or "")]
            try:
                _names.append(Path(src).parent.name)
                _names.append(Path(src).parent.parent.name)
            except Exception:
                pass
            _LG.configure(domain=_dom, series_names=[x for x in _names if x], source=src)
        except Exception:
            pass

    manual = next((p for p in _candidate_paths(entry) if p.exists()), None)
    series_dir = (manual.parent if manual is not None else
                  SERIES_DIR / _safe(entry.get("canonical") or entry.get("id") or "unknown"))
    ensure_vocab_files(series_dir, str(entry.get("canonical") or entry.get("id") or ""),
                       fallback=bool(entry.get("_folder_fallback")))
    if manual is None:
        manual = next((p for p in _candidate_paths(entry) if p.exists()), None)
    line_fix = series_dir / "zh_line.tsv"
    ref_line_fix = series_dir / "reference_line.tsv"
    folder_terms = _folder_terms_path(entry)
    auto = _auto_path(entry)
    bangumi_cache = series_dir / "terms_bangumi.tsv"
    if bangumi_cache.exists():
        central = _load_tsv(bangumi_cache)
        print(f"[词库] 独立番术语库复用 {central} 条（本地缓存）：{bangumi_cache}")
        _load_character_terms(entry)  # 即使复用缓存也必须填充角色读音/别名档案
    else:
        central = _load_character_terms(entry)
        if central:
            print(f"[词库] 全量人名索引 {central} 条")
            try:
                rows = ["# 独立番术语库（自动生成，手工 terms.tsv / zh_fix.tsv 优先覆盖）",
                        "# ja\tzh\tbad_zh\tbad_ja\ttype\tnote"]
                for _ja, _zh in sorted(DNAME.SERIES_TERMS.items()):
                    if _ja and _zh:
                        rows.append(f"{_ja}\t{_zh}\t\t\tname\tlocal_cache")
                bangumi_cache.write_text("\n".join(rows) + "\n", encoding="utf-8")
                print(f"[词库] 已生成独立番术语库 {len(rows)-2} 条：{bangumi_cache}")
            except Exception as _e:
                print(f"[词库] 独立番术语库写入失败（继续）：{_e}")
    _export_bangumi_xlsx(series_dir, bangumi_cache, str(entry.get("canonical") or entry.get("id") or ""))
    if how.startswith("auto:") and entry.get("id"):
        print(f"[人名] 已找到番名ID {entry.get('id')}，查找到对应番人名 {len(DNAME.SERIES_CHARS)} 个角色"
              f"（术语 {len(DNAME.SERIES_TERMS)} 条，全量索引 {central} 条）")

    total = central
    try:
        if auto.exists():
            n = _load_tsv(auto)
            total += n
            print(f"[词库] 自动术语 {n} 条：{auto}")
        if folder_terms.exists():
            n, nz = _load_folder_tsv(folder_terms)
            total += nz
            print(f"[词库] 统一术语表 {n} 条（固定译名 {nz} / 仅识别规范 {n - nz}）：{folder_terms}")
        # 同一目录下所有视频共享的目录级人名/术语表（跨集硬约束；与番剧表并存）
        try:
            _dir_terms = dir_terms_path(src)
            if _dir_terms.exists() and _dir_terms.resolve() != folder_terms.resolve():
                nd, nzd = _load_folder_tsv(_dir_terms)
                total += nzd
                print(f"[词库] 目录统一术语表 {nd} 条（固定译名 {nzd}）：{_dir_terms}")
        except Exception as _e:
            print(f"[词库] 目录统一术语表加载失败（继续）：{_e}")
        if manual:
            n = _load_tsv(manual, readings=True)
            total += n
            print(f"[词库] 手工术语 {n} 条（覆盖自动）：{manual}")
        if ref_line_fix.exists():
            nfix = _load_line_fix(ref_line_fix)
            if nfix:
                print(f"[词库] 双语参考整句记忆 {nfix} 条（手工 zh_line 优先）：{ref_line_fix}")
        if line_fix is not None:
            nfix = _load_line_fix(line_fix)
            if nfix:
                print(f"[词库] 整句翻译记忆 {nfix} 条：{line_fix}")
        # 人工指定句子/短语翻译（sentences.xlsx）：最高优先级，整句直用，短语直替换
        sentence_xlsx = series_dir / "sentences.xlsx"
        nsent = _load_sentence_xlsx(sentence_xlsx)
        if nsent:
            print(f"[词库] 指定句子/短语翻译 {nsent} 条：{sentence_xlsx}")
        if not auto.exists() and not folder_terms.exists() and not manual and not central:
            print("[词库] 该剧暂无术语表，使用全局词库")
        ngate = _merge_gate_constants()
        if ngate:
            print(f"[词库] 刀闸整句常量并入 {ngate} 条（domain={_dom}）")
        # 所有已固定译名/识别规范词都进入统一保护列表（共识、同音纠正共用）
        for _k in list(DNAME.SERIES_TERMS):
            if _k not in DNAME.SERIES_GLOSSARY_JA:
                DNAME.SERIES_GLOSSARY_JA.append(_k)
    except Exception as e:
        print(f"[词库] 读取术语失败：{e}")
    try:
        _register_reading_aliases()
    except Exception:
        pass
    return entry


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--series", default=None)
    a = ap.parse_args()
    print(load_for_source(a.file, a.series))
    print("TERMS", len(DNAME.TERMS), "POST_FIX", len(DNAME.POST_FIX))
