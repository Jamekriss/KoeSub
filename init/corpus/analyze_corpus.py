# -*- coding: utf-8 -*-
"""全量字幕语料量化分析 → 严格分层词典（“刀闸”上游）。

核心规则：
  * 全局整句常量：跨作品>=3、跨文件>=6、高质量来源>=50%、单一译法>=95%、非歌词、非歧义、非成人词。
  * 分域整句：normal / hentai 物理分文件；normal 绝不含成人词；域内占比>=90%。
  * 系列整句：同作品多个字幕/多文件共同共识；只作用于该系列。
  * 变量表：出现>=2种译法的短语禁止直替换，只作为提示/校验。
  * 识别纠错表：按 global / domain / series 分层，低质量来源只统计、不生成直替换。

输出：
  init/vocab/lexicon/global_line_constants.tsv
  init/vocab/lexicon/domain_terms_normal.tsv
  init/vocab/lexicon/domain_terms_hentai.tsv
  init/vocab/lexicon/series_constants.tsv
  init/vocab/lexicon/variable_phrases.tsv
  init/vocab/lexicon/asr_fixes.tsv
  init/vocab/lexicon/curated_conflicts.tsv
  init/vocab/lexicon/analysis_summary.json
"""
from __future__ import annotations

import argparse
import collections
import csv
import json
import os
import re
import sqlite3
import hashlib
import sys
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
DB_DEFAULT = BASE / "data" / "corpus" / "subtitle_corpus.sqlite"
LEX_OUT_DEFAULT = BASE / "init" / "vocab" / "lexicon"
SERIES_DIR = BASE / "init" / "vocab" / "series"

KANA = re.compile(r"[\u3040-\u30ff]")
CJK = re.compile(r"[\u4e00-\u9fff]")
ADULT_RE = re.compile(
    r"(おちんちん|ちんちん|チンポ|チンコ|ちんぽ|ちんこ|おマンコ|マンコ|まんこ|おっぱい|お乳|乳首|チクビ|"
    r"クリトリス|潮吹|お潮|中出し|射精|精液|ザーメン|イっ|イく|イク|フェラ|オナニー|エロ|エッチ|"
    r"変態|ハメ|交尾|セックス|セクロス|裸|下着|パンツ|ブラ|勃起|絶頂|アクメ|失禁|お漏らし|種付け|"
    r"妊娠|孕|調教|媚薬|バイブ|ローター|肉便器|痴漢|レイプ|輪姦|乱交|売春|風俗|熟女|ふたなり|"
    r"おちんぽ|おまんこ|おちんちん|チンチン|お股|股間|結合部|膣|子宮|亀頭|陰茎|ペニス|ヴァギナ)", re.I)
AMBIG_RE = re.compile(
    r"^(先生|先輩|大丈夫|本当|やばい|すごい|そう|どう|何|誰|どこ|ここ|そこ|あそこ|お前|俺|私|僕|"
    r"あなた|君|バカ|ばか|馬鹿|アホ|ダメ|だめ|やめて|やめろ|待って|まって|好き|嫌い|大嫌い|"
    r"愛してる|ごめん|すみません|お邪魔します|お疲れ様|お疲れさま|なるほど|たしかに|確かに|"
    r"どうも|失礼します|お願いします|おねがいします|いいよ|いいかも|またね|じゃあね)$")

_NORM_RE = re.compile(r"[\s。、，,.!?！？…・〜~「」『』\"'“”‘’（）()\[\]【】<>《》:：;；\-—–_/\\♡♥]+")


def norm_key(s: str) -> str:
    return _NORM_RE.sub("", unicodedata.normalize("NFKC", str(s or ""))).strip()


def connect_ro(db: str):
    con = sqlite3.connect(db, timeout=60)
    con.execute("PRAGMA query_only=ON")
    con.execute("PRAGMA temp_store=FILE")
    return con


def write_tsv(path: Path, header: list[str], rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\t".join(header) + "\n")
        for r in rows:
            f.write("\t".join("" if x is None else str(x).replace("\t", " ").replace("\n", " ") for x in r) + "\n")


def _read_tsv_dict(path: Path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f, delimiter="\t")
        return [dict(r) for r in rd if rd.fieldnames]


def build_file_dedup(con: sqlite3.Connection) -> dict:
    """按完整句对序列计算内容指纹：同一字幕被复制到多个目录只计一次。

    语料库里有大量“同一发布版本复制多份”的目录，如果不去重，会把单份字幕
    虚增成多文件/高票数，破坏 n_files、series 共识阈值。这里只按文本内容去重，
    不按文件名或目录猜；保留 id 最小的那份，其余整份丢弃（宁少勿错）。
    """
    cur = con.cursor()
    hashes = {}
    cur.execute("SELECT file_id, kind, ja, zh_s FROM pairs ORDER BY id")
    for fid, kind, ja, zh in cur:
        h = hashes.get(fid)
        if h is None:
            h = hashes[fid] = hashlib.blake2b(digest_size=16)
        h.update((kind or "d").encode("utf-8"))
        h.update(b"\x1f")
        h.update((ja or "").encode("utf-8"))
        h.update(b"\x1f")
        h.update((zh or "").encode("utf-8"))
        h.update(b"\x1e")
    seen = {}
    canon = {}
    for fid in sorted(hashes):
        sig = hashes[fid].digest()
        first = seen.get(sig)
        if first is None:
            seen[sig] = fid
            first = fid
        canon[fid] = first
    con.execute("PRAGMA query_only=OFF")
    con.execute("DROP TABLE IF EXISTS temp.map_file")
    con.execute("CREATE TEMP TABLE map_file(file_id INTEGER PRIMARY KEY, canon_id INTEGER)")
    con.executemany("INSERT INTO temp.map_file(file_id, canon_id) VALUES (?,?)", canon.items())
    con.commit()
    con.execute("PRAGMA query_only=ON")
    dup_files = sum(1 for fid, c in canon.items() if fid != c)
    raw_pairs = con.execute("SELECT COUNT(*) FROM pairs").fetchone()[0]
    uniq_pairs = con.execute(
        "SELECT COALESCE(SUM(f.n_pairs),0) FROM files f JOIN temp.map_file m "
        "ON m.file_id=f.id AND m.canon_id=f.id WHERE f.status='ok'").fetchone()[0]
    return {
        "paired_files": len(canon),
        "unique_paired_files": len(seen),
        "duplicate_paired_files": dup_files,
        "raw_pairs": raw_pairs,
        "unique_pairs": int(uniq_pairs or 0),
        "duplicate_pairs": int(raw_pairs - (uniq_pairs or 0)),
    }


def corpus_summary(con: sqlite3.Connection) -> dict:
    cur = con.cursor()
    out = {}
    out["files_total"] = cur.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    out["files_ok"] = cur.execute("SELECT COUNT(*) FROM files WHERE status='ok'").fetchone()[0]
    out["files_empty"] = cur.execute("SELECT COUNT(*) FROM files WHERE status='empty'").fetchone()[0]
    out["files_error"] = cur.execute("SELECT COUNT(*) FROM files WHERE status='error'").fetchone()[0]
    out["pairs_total"] = cur.execute("SELECT COUNT(*) FROM pairs").fetchone()[0]
    out["files_by_domain"] = dict(cur.execute("SELECT domain, COUNT(*) FROM files GROUP BY domain").fetchall())
    out["files_by_group"] = dict(cur.execute("SELECT group_class, COUNT(*) FROM files GROUP BY group_class").fetchall())
    out["files_by_group_domain"] = {
        f"{d}|{g}": n for d, g, n in cur.execute(
            "SELECT domain, group_class, COUNT(*) FROM files GROUP BY domain, group_class")
    }
    out["pairs_by_domain"] = dict(cur.execute("SELECT domain, COUNT(*) FROM pairs GROUP BY domain").fetchall())
    out["pairs_by_group"] = dict(cur.execute("SELECT group_class, COUNT(*) FROM pairs GROUP BY group_class").fetchall())
    out["pairs_by_group_domain"] = {
        f"{d}|{g}": n for d, g, n in cur.execute(
            "SELECT domain, group_class, COUNT(*) FROM pairs GROUP BY domain, group_class")
    }
    out["pairs_by_kind"] = dict(cur.execute("SELECT kind, COUNT(*) FROM pairs GROUP BY kind").fetchall())
    out["files_by_ext"] = dict(cur.execute("SELECT ext, COUNT(*) FROM files GROUP BY ext").fetchall())
    out["pairs_series_distinct"] = cur.execute("SELECT COUNT(DISTINCT series_key) FROM pairs").fetchone()[0]
    out["files_with_pairs"] = cur.execute("SELECT COUNT(*) FROM files WHERE n_pairs > 0").fetchone()[0]
    out["zh_script"] = dict(cur.execute("SELECT script_zh, COUNT(*) FROM pairs GROUP BY script_zh").fetchall())
    return out


def aggregate_short(con: sqlite3.Connection):
    """聚合短句（<=30 字符）的 ja -> 多 zh 分布；流式，控制内存。"""
    sql = """
    SELECT ja, zh_s, COUNT(*) n, COUNT(DISTINCT pairs.file_id) nf, COUNT(DISTINCT series_key) ns,
           SUM(CASE WHEN domain='hentai' THEN 1 ELSE 0 END) nh,
           SUM(CASE WHEN domain='normal' THEN 1 ELSE 0 END) nn,
           SUM(CASE WHEN group_class IN ('high_normal','high_hentai','personal_high') THEN 1 ELSE 0 END) ng,
           SUM(CASE WHEN kind='lyric' THEN 1 ELSE 0 END) nl
    FROM pairs
    JOIN temp.map_file m ON m.file_id = pairs.file_id AND m.canon_id = pairs.file_id
    WHERE ja_len <= 30 AND zh_len <= 40
    GROUP BY ja, zh_s
    """
    stats = {}
    cur = con.cursor()
    cur.execute(sql)
    for ja, zh, n, nf, ns, nh, nn, ng, nl in cur:
        jk = norm_key(ja)
        if len(jk) < 2 or len(jk) > 24:
            continue
        zk = norm_key(zh)
        if not zk:
            continue
        d = stats.get(jk)
        if d is None:
            d = stats[jk] = {"ja_n": collections.Counter(), "zh": collections.Counter(),
                             "zh_disp": {}, "var": {}, "total": 0,
                             "nh": 0, "nn": 0, "ng": 0, "nl": 0}
        d["ja_n"][ja] += n
        d["zh"][zk] += n
        if zk not in d["zh_disp"] or n > d["zh_disp"][zk][0]:
            d["zh_disp"][zk] = (n, zh)
        vm = d["var"].setdefault(zk, {"nf": 0, "ns": 0, "nh": 0, "nn": 0, "ng": 0, "nl": 0})
        vm["nf"] = max(vm["nf"], nf)
        vm["ns"] = max(vm["ns"], ns)
        vm["nh"] += nh; vm["nn"] += nn; vm["ng"] += ng; vm["nl"] += nl
        d["total"] += n
        d["nh"] += nh; d["nn"] += nn; d["ng"] += ng; d["nl"] += nl
    return stats


def aggregate_series(con: sqlite3.Connection, min_files: int = 2):
    """同作品内多字幕/多文件的整句共识（只保留在至少 2 个文件中重复的句对）。

    先按 (series_key, domain, ja, zh_s) 聚合，再折叠成 (series_key, domain, ja_key)。
    用 SQL HAVING nf>=2 把绝大多数一次性对话挡在 Python 之外。
    """
    sql = """
    SELECT series_key, domain, ja, zh_s, COUNT(*) n,
           COUNT(DISTINCT pairs.file_id) nf, COUNT(DISTINCT group_class) ng
    FROM pairs
    JOIN temp.map_file m ON m.file_id = pairs.file_id AND m.canon_id = pairs.file_id
    WHERE ja_len <= 20 AND zh_len <= 32 AND kind != 'lyric'
    GROUP BY series_key, domain, ja, zh_s
    HAVING nf >= ?
    """
    agg = {}
    cur = con.cursor()
    cur.execute(sql, (min_files,))
    for skey, dom, ja, zh, n, nf, ng in cur:
        jk = norm_key(ja)
        zk = norm_key(zh)
        if len(jk) < 2 or len(jk) > 20 or not zk:
            continue
        key = (skey, dom or "normal", jk)
        d = agg.get(key)
        if d is None:
            d = agg[key] = {"ja_n": collections.Counter(), "zh": collections.Counter(),
                            "zh_disp": {}, "total": 0, "nf": 0, "ng": 0}
        d["ja_n"][ja] += n
        d["zh"][zk] += n
        if zk not in d["zh_disp"] or n > d["zh_disp"][zk][0]:
            d["zh_disp"][zk] = (n, zh)
        d["total"] += n
        d["nf"] = max(d["nf"], nf)
        d["ng"] = max(d["ng"], ng)
    rows = []
    _ambig_skey = re.compile(r"(LF Final|合集|歌曲|galgame|^11111|个人高质量|大合集|动画合集)", re.I)
    for (skey, dom, jk), d in agg.items():
        # 合集/杂项目录不是单一作品，不能把跨作品重复误当“同番共识”
        if _ambig_skey.search(skey or ""):
            continue
        total = d["total"]
        if total < 5:
            continue
        top_zk, top_n = d["zh"].most_common(1)[0]
        ratio = top_n / max(1, total)
        if top_n < 4 or ratio < 0.95 or d["nf"] < 2:
            continue
        # 完全相同译文来自多个字幕组/来源时更可信；ng 是 group_class 数，不是字幕组数，
        # 这里 nf>=2 已经表示至少两个字幕文件独立给出同一翻译。
        jdisp = d["ja_n"].most_common(1)[0][0]
        zh = d["zh_disp"][top_zk][1]
        rows.append((skey, dom, jk, jdisp, zh, total, d["nf"], d["ng"],
                     f"{ratio:.4f}", len(d["zh"]), "consensus"))
    # 去重：同作品同 ja_key 若来自同域多行合并已被折叠；按 total 排序截断
    rows.sort(key=lambda r: (-int(r[5]), r[0], r[2]))
    return rows


def load_name_term_sets():
    """从既有角色/术语库加载专名集合，防止人名/术语污染全局与分域词典。"""
    p = BASE / "init" / "vocab" / "characters" / "anime_characters.sqlite"
    names_ja, names_zh, terms_ja, terms_zh = set(), set(), set(), set()
    term_map = {}
    if not p.exists():
        return names_ja, names_zh, terms_ja, terms_zh, term_map
    try:
        con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
        for name_ja, name_zh, ja_alt in con.execute(
                "SELECT name_ja, name_zh, ja_alt FROM characters"):
            variants = [str(name_ja or "").strip()] + str(ja_alt or "").split("|")
            for v in variants:
                k = norm_key(v)
                if len(k) >= 2:
                    names_ja.add(k)
            kz = norm_key(name_zh or "")
            if kz:
                names_zh.add(kz)
        for ja, zh in con.execute("SELECT ja, zh FROM terms"):
            k = norm_key(ja or "")
            if len(k) >= 2:
                terms_ja.add(k)
            kz = norm_key(zh or "")
            if kz:
                terms_zh.add(kz)
            if k and kz:
                term_map.setdefault(k, set()).add(kz)
        con.close()
    except Exception as e:
        print(f"[警告] 角色/术语集加载失败（继续）：{e}", flush=True)
    print(f"专名集合：char_ja={len(names_ja)} char_zh={len(names_zh)} "
          f"term_ja={len(terms_ja)} term_zh={len(terms_zh)}", flush=True)
    return names_ja, names_zh, terms_ja, terms_zh, term_map


_JA_HONOR = re.compile(r"(さん|さま|様|ちゃん|くん|君|氏|たち|達)$")
_ZH_HONOR = re.compile(r"(大人|小姐|先生|同学|酱|桑|君|们|妹子)$")


def _strip_honor(s: str, zh: bool = False) -> str:
    pat = _ZH_HONOR if zh else _JA_HONOR
    return pat.sub("", s or "")


def is_name_or_term(jk: str, zk: str, sets) -> bool:
    names_ja, names_zh, terms_ja, terms_zh, term_map = sets
    zc = (zk, _strip_honor(zk, True))
    for c in (jk, _strip_honor(jk)):
        if not c:
            continue
        if c in names_ja:
            return True
        # 术语是按义项对应的：日文同形但中文义项不一致（如 うん=吽 vs うん=嗯）不算专名
        if c in term_map and any(z and z in term_map[c] for z in zc):
            return True
    for c in zc:
        if c and (c in names_zh or c in terms_zh):
            return True
    return False


def _iter_series_files():
    if not SERIES_DIR.exists():
        return
    for d in sorted(SERIES_DIR.iterdir()):
        if not d.is_dir():
            continue
        for fn in ("asr_fix.tsv", "terms.tsv"):
            p = d / fn
            if p.exists():
                yield d.name, fn, p


def build_asr_fixes():
    """聚合现有手工审核过的误听规则 → 严格分层表；不用低质量字幕语料自动生成直替换。"""
    rules = {}
    def add(bad, good, stype, sval, source):
        bad, good = (bad or "").strip(), (good or "").strip()
        if not bad or not good or bad == good or len(bad) < 2:
            return
        k = (bad, good, stype, sval)
        if k in rules:
            rules[k]["hits"] += 1
            if source not in rules[k]["source"]:
                rules[k]["source"] += f";{source}"
        else:
            rules[k] = {"bad": bad, "good": good, "scope_type": stype,
                        "scope_value": sval, "source": source, "hits": 1,
                        "len": len(bad)}
    for sname, fn, p in _iter_series_files():
        try:
            txt = p.read_text(encoding="utf-8-sig", errors="ignore")
        except Exception:
            continue
        rows = [ln for ln in txt.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
        if not rows:
            continue
        if fn == "asr_fix.tsv":
            for ln in rows:
                parts = ln.split("\t")
                if len(parts) < 2:
                    continue
                a, b = parts[0].strip(), parts[1].strip()
                if a.lower() in ("bad", "错误", "wrong", "from") or b.lower() in ("good", "正确", "right", "to"):
                    continue
                add(a, b, "series", sname, f"series/{sname}/{fn}")
        else:  # terms.tsv: ja zh bad_zh bad_ja [type note]
            hdr = None
            for i, ln in enumerate(rows):
                parts = [x.strip() for x in ln.split("\t")]
                if i == 0 and parts and parts[0].lower() in ("ja", "日文", "jp"):
                    hdr = parts
                    continue
                if hdr:
                    col = {name.lower(): idx for idx, name in enumerate(hdr)}
                    ja = parts[col.get("ja", 0)] if len(parts) > col.get("ja", 0) else ""
                    bj_idx = col.get("bad_ja", 3)
                    bad_ja = parts[bj_idx] if len(parts) > bj_idx else ""
                else:
                    ja = parts[0] if parts else ""
                    bad_ja = parts[3] if len(parts) > 3 else ""
                if not ja or not bad_ja:
                    continue
                for b in re.split(r"[;,；，]", bad_ja):
                    add(b, ja, "series", sname, f"series/{sname}/{fn}")
    rows = sorted(rules.values(), key=lambda r: (-len(r["bad"]), r["scope_type"], r["scope_value"], r["bad"]))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB_DEFAULT))
    ap.add_argument("--out", default=str(LEX_OUT_DEFAULT))
    ap.add_argument("--min-total", type=int, default=8)
    ap.add_argument("--no-series", action="store_true")
    a = ap.parse_args(argv)
    t0 = time.time()
    con = connect_ro(a.db)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    t_dedup = time.time()
    dedup = build_file_dedup(con)
    print(f"内容去重：{json.dumps(dedup, ensure_ascii=False)} 耗时 {time.time()-t_dedup:.1f}s", flush=True)
    summary = corpus_summary(con)
    summary["dedup"] = dedup
    print("语料总览：", json.dumps(summary, ensure_ascii=False), flush=True)
    stats = aggregate_short(con)
    print(f"聚合短句键 {len(stats)} 个，耗时 {time.time()-t0:.1f}s", flush=True)
    proper_sets = load_name_term_sets()

    # 人工 curated 整句常量（保留原文件，不覆盖）
    curated = {}
    for r in _read_tsv_dict(out / "curated_line_constants.tsv"):
        ja, zh = (r.get("ja") or "").strip(), (r.get("zh") or "").strip()
        if ja and zh:
            curated[norm_key(ja)] = (ja, zh)

    constants, domain_normal, domain_hentai, variables = [], [], [], []
    conflicts = []
    for jk, d in stats.items():
        total = d["total"]
        if total < a.min_total:
            continue
        zitems = d["zh"].most_common()
        top_zk, top_n = zitems[0]
        top_disp = d["zh_disp"][top_zk][1]
        ratio = top_n / max(1, total)
        nvars = len(zitems)
        tm = d["var"][top_zk]
        top_nf, top_ns = tm["nf"], tm["ns"]
        top_high = tm["ng"] / max(1, top_n)
        top_normal = tm["nn"] / max(1, top_n)
        top_hentai = tm["nh"] / max(1, top_n)
        top_lyric = tm["nl"] / max(1, top_n)
        hentai_share = d["nh"] / max(1, total)
        normal_share = d["nn"] / max(1, total)
        high_share = d["ng"] / max(1, total)
        lyric_share = d["nl"] / max(1, total)
        if lyric_share > 0.5 or top_lyric > 0.15:
            continue  # 歌词/OP/ED 不进任何直替换或域短语
        adult = bool(ADULT_RE.search(jk))
        ambig = bool(AMBIG_RE.match(jk))
        jdisp = d["ja_n"].most_common(1)[0][0]
        proper = is_name_or_term(jk, top_zk, proper_sets)
        variants_s = ";".join(f"{d['zh_disp'][z][1]}:{n}" for z, n in zitems[:6])

        # 与人工 curated 冲突检查：人工优先；自动表里不输出冲突的直替换
        cur = curated.get(jk)
        if cur and cur[1] != top_disp:
            conflicts.append((jk, jdisp, cur[1], top_disp, total, f"{ratio:.3f}", variants_s))
            cur_conflict = True
        else:
            cur_conflict = False

        # ---- 全局整句常量：极其保守；只整句精确命中 ----
        if (not cur_conflict and cur is None
                and not adult and not ambig and not proper
                and 4 <= len(jk) <= 14
                and "…" not in jdisp and "…" not in top_disp
                and top_n >= 8 and ratio >= 0.98
                and top_nf >= 8 and top_ns >= 3
                and top_high >= 0.55
                and top_hentai <= 0.85 and top_normal >= 0.05
                and top_lyric <= 0.02):
            constants.append((jdisp, top_disp, top_n, top_nf, top_ns,
                              f"{ratio:.4f}", f"{top_high:.3f}",
                              f"{top_normal:.3f}", f"{top_hentai:.3f}",
                              variants_s, "direct_line"))
            continue

        # ---- 分域整句：物理隔离，normal 绝不收成人词 ----
        if ((not cur_conflict) and (not proper) and len(jk) <= 12 and top_lyric <= 0.05
                and top_nf >= 4 and top_ns >= 5):
            dom = None
            if top_hentai >= 0.90 and tm["nh"] >= 8 and top_n >= 6:
                dom = "hentai"
            elif (not adult) and top_normal >= 0.90 and tm["nn"] >= 10 and top_hentai <= 0.10 and top_n >= 6:
                dom = "normal"
            if dom:
                direct = (ratio >= 0.97 and top_n >= 15 and top_nf >= 6
                          and top_high >= 0.50 and top_lyric <= 0.02)
                prefer = (ratio >= 0.92 and top_n >= 8 and top_nf >= 4 and top_lyric <= 0.05)
                if direct or prefer:
                    row = (jdisp, top_disp, f"{ratio:.4f}", top_n, top_nf, top_ns,
                           f"{top_high:.3f}", f"{top_normal:.3f}", f"{top_hentai:.3f}",
                           variants_s, "direct_line" if direct else "prefer")
                    (domain_hentai if dom == "hentai" else domain_normal).append(row)

        # ---- 变量/多译法：>=2 种译法且非压倒性一致 → 禁止直替换 ----
        if nvars >= 2 and total >= 10 and (ratio < 0.95 or (normal_share >= 0.1 and hentai_share >= 0.1)):
            if d["nh"] >= 3 and d["nn"] >= 3 and ratio < 0.90:
                reason = "domain_split"
            elif adult:
                reason = "domain_sensitive_multi"
            else:
                reason = "multi_translation"
            variables.append((jdisp, variants_s, total, max(v["nf"] for v in d["var"].values()),
                              max(v["ns"] for v in d["var"].values()),
                              f"{normal_share:.2f}", f"{hentai_share:.2f}",
                              f"{ratio:.3f}", nvars, reason))

    # 人工 curated 的变量短语并入变量表
    for r in _read_tsv_dict(out / "curated_token_prefs.tsv"):
        ja, note = (r.get("ja") or "").strip(), (r.get("note") or "").strip()
        if ja and "变量" in note:
            variables.append((ja, "", 0, 0, 0, "", "", "0.000", 2, "curated_variable"))

    # ---- 同作品多字幕句对共识 ----
    series_rows = []
    if not a.no_series:
        try:
            ts = time.time()
            series_rows = aggregate_series(con, min_files=2)
            print(f"系列共识 {len(series_rows)} 条，耗时 {time.time()-ts:.1f}s", flush=True)
        except Exception as e:
            print(f"[警告] 系列聚合失败：{e}", flush=True)
    # 只保留能对应到角色名/术语库的短专名共识，防止整句歌词/口头禅混入系列词库
    series_rows = [r for r in series_rows
                   if len(r[2]) <= 14 and is_name_or_term(r[2], norm_key(r[4]), proper_sets)]
    series_rows.sort(key=lambda r: -int(r[5]))
    series_rows = series_rows[:8000]

    constants.sort(key=lambda r: -int(r[2]))
    domain_hentai.sort(key=lambda r: -int(r[3]))
    domain_normal.sort(key=lambda r: -int(r[3]))
    variables.sort(key=lambda r: -int(r[2]))
    constants = constants[:1200]
    domain_hentai = domain_hentai[:2000]
    domain_normal = domain_normal[:2000]
    variables = variables[:6000]

    write_tsv(out / "global_line_constants.tsv",
              ["ja", "zh", "n_occ", "n_files", "n_series", "ratio", "high_share",
               "normal_share", "hentai_share", "variants", "mode"], constants)
    write_tsv(out / "domain_terms_hentai.tsv",
              ["ja", "zh", "ratio", "n_occ", "n_files", "n_series", "high_share",
               "normal_share", "hentai_share", "variants", "mode"], domain_hentai)
    write_tsv(out / "domain_terms_normal.tsv",
              ["ja", "zh", "ratio", "n_occ", "n_files", "n_series", "high_share",
               "normal_share", "hentai_share", "variants", "mode"], domain_normal)
    write_tsv(out / "series_constants.tsv",
              ["series_key", "domain", "ja_key", "ja", "zh", "total", "n_files",
               "n_groups", "ratio", "n_variants", "mode"], series_rows)
    write_tsv(out / "variable_phrases.tsv",
              ["ja", "variants", "n_occ", "n_files", "n_series", "normal_share",
               "hentai_share", "top_ratio", "n_variants", "reason"], variables)
    asr_rows = build_asr_fixes()
    write_tsv(out / "asr_fixes.tsv",
              ["bad", "good", "scope_type", "scope_value", "source", "hits"],
              [(r["bad"], r["good"], r["scope_type"], r["scope_value"], r["source"], r["hits"])
               for r in asr_rows])
    write_tsv(out / "curated_conflicts.tsv",
              ["ja_key", "ja", "curated_zh", "corpus_top_zh", "n_occ", "ratio", "variants"],
              conflicts)

    summary_out = dict(summary)
    summary_out.update({
        "short_keys": len(stats),
        "curated_line_constants": len(curated),
        "curated_conflicts": len(conflicts),
        "global_direct_line": len(constants),
        "domain_terms_hentai": len(domain_hentai),
        "domain_terms_normal": len(domain_normal),
        "series_constants": len(series_rows),
        "variable_phrases": len(variables),
        "asr_fixes": len(asr_rows),
        "thresholds": {
            "min_total": a.min_total,
            "global": {"ratio": 0.98, "ns": 3, "nf": 8, "top_n": 8, "high_share": 0.55,
                       "hentai_share_max": 0.85, "normal_share_min": 0.05, "lyric_share_max": 0.05},
            "domain": {"share": 0.90, "direct_ratio": 0.97, "direct_nf": 6, "direct_high": 0.50, "prefer_ratio": 0.92},
            "series": {"min_files": 2, "ratio": 0.95, "min_total": 5, "top_n": 4},
        },
        "sec": round(time.time() - t0, 1),
    })
    (out / "analysis_summary.json").write_text(json.dumps(summary_out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary_out, ensure_ascii=False, indent=2)[:2600], flush=True)
    print("输出目录：", out, flush=True)


def lyric_ok(lyric_share: float) -> bool:
    return lyric_share <= 0.05


if __name__ == "__main__":
    main()