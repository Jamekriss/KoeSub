# -*- coding: utf-8 -*-
"""按目录优先探测双语字幕（用户提出的效率 SOP）：

  每个有字幕的目录，先挑 1 个代表字幕（优先 .ass，其次体积最大）解析：
    * 不是双语（0 个句对） → 整个目录跳过，不再解析其余字幕；
    * 是双语 → 再解析该目录下其余尚未处理的字幕，并写入语料库。
  已处理过的文件直接复用 SQLite 结果，支持断点续跑。
  最后生成目录汇总 TSV + XLSX（总览 / 目录汇总 / 分组统计 / 作品Top / 字幕组Top）。

用法：
  python init/corpus/probe_folders.py \
      --db data/corpus/subtitle_corpus.sqlite \
      --out-tsv data/corpus/folder_probe_summary.tsv \
      --out-xlsx docs/语料文件夹双语探测汇总.xlsx
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
sys.path.insert(0, str(HERE))
import build_corpus as BC  # noqa: E402


def load_rows(list_path: str, min_size: int, max_size: int):
    rows = []
    for ln in open(list_path, encoding="utf-8", errors="ignore"):
        parts = ln.rstrip("\n").split("\t")
        if len(parts) < 4:
            continue
        p, size, mtime, ext = parts[0], int(parts[1]), int(parts[2]), parts[3]
        if size < min_size or size > max_size:
            continue
        if not os.path.exists(p):
            continue
        rows.append((p, size, mtime, ext))
    return rows


def insert_file(conn, root, path, size, mtime, ext, res, status, err=""):
    rel = os.path.relpath(path, root)
    domain = BC.classify_domain(rel)
    gclass, graw = BC.classify_group(path)
    series_key = BC.series_key_of(path, str(root))
    pairs = res.get("pairs") or []
    cur = conn.cursor()
    cur.execute(
        "INSERT OR REPLACE INTO files(path,size,mtime,ext,domain,group_class,group_raw,series_key,status,"
        "n_raw,n_ja,n_zh,n_pairs,error,scanned_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (path, size, mtime, ext, domain, gclass, graw, series_key, status,
         res.get("n_raw", 0), res.get("n_ja", 0), res.get("n_zh", 0), len(pairs), err, int(time.time())))
    fid = cur.lastrowid
    if pairs:
        vals = []
        for seq, p in enumerate(pairs, 1):
            zh = p["zh"].strip()
            zh_s = BC._t2s(zh)
            script_zh = "t" if zh_s != zh else "s"
            vals.append((fid, series_key, domain, gclass, p.get("kind", "dialogue"),
                         p.get("match", "exact"), seq, p["start"], p["end"],
                         p["ja"].strip(), zh, zh_s, script_zh, len(p["ja"]), len(zh)))
        cur.executemany(
            "INSERT INTO pairs(file_id,series_key,domain,group_class,kind,match_type,seq,t_start,t_end,"
            "ja,zh,zh_s,script_zh,ja_len,zh_len) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vals)
    return domain, gclass, graw, series_key, len(pairs)


def run_probe(a):
    root = Path(a.root)
    rows = load_rows(a.list, a.min_size, a.max_size)
    Path(a.db).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(a.db)
    BC.init_db(conn)
    existing = {}
    for p, status, npairs, err, dom, gc, gr, sk in conn.execute(
            "SELECT path,status,n_pairs,error,domain,group_class,group_raw,series_key FROM files"):
        existing[p] = {"status": status, "n_pairs": npairs or 0, "error": err or "",
                       "domain": dom, "group_class": gc, "group_raw": gr, "series_key": sk}
    # 复用上次探测结论：非双语目录已整目录跳过，再次运行时不重复解析被跳过的字幕
    prev_summary = {}
    if (not a.force) and Path(a.out_tsv).exists():
        try:
            with open(a.out_tsv, encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f, delimiter="\t"):
                    prev_summary[r.get("folder", "")] = r
        except Exception:
            prev_summary = {}
    # 已有 ok 文件数（用于判断目录已经双语）
    folders = collections.OrderedDict()
    for r in rows:
        folder = os.path.dirname(r[0])
        folders.setdefault(folder, []).append(r)

    print(f"字幕 {len(rows)} 个 / 目录 {len(folders)} 个；已处理 {len(existing)} 个 → {a.db}", flush=True)
    t0 = time.time()
    summaries = []
    stat = collections.Counter()
    batch_files = 0
    for fi, (folder, files) in enumerate(folders.items(), 1):
        files_sorted = sorted(files, key=lambda x: (x[3].lower() == ".ass", x[1]), reverse=True)
        done_ok = []
        done_empty = []
        unprocessed = []
        for r in files_sorted:
            e = existing.get(r[0])
            if e and e["status"] == "ok" and e["n_pairs"] > 0:
                done_ok.append((r, e))
            elif e and e["status"] == "empty":
                done_empty.append((r, e))
            elif e and e["status"] == "error" and not a.retry_errors:
                done_empty.append((r, e))
            else:
                unprocessed.append(r)
        # 选择一个代表字幕做探测：优先 .ass，其次体积最大
        probe_r, probe_size, probe_mtime, probe_ext = files_sorted[0]
        probe_status = "existing"
        probe_pairs = 0
        skipped = 0
        new_ok = []
        new_empty = []
        errors = 0
        domain = gc = gr = sk = ""
        for _, e in (done_ok[:1] + done_empty[:1]):
            domain = e["domain"] or domain
            gc = e["group_class"] or gc
            gr = e["group_raw"] or gr
            sk = e["series_key"] or sk

        # 上次已经判过“非双语/探测失败”的目录：直接复用跳过结论，绝不重复解析被跳过的字幕
        _prev = prev_summary.get(folder)
        if (unprocessed and _prev
                and (_prev.get("probe_status") or "") in ("not_bilingual", "probe_error")
                and int(_prev.get("n_skipped_files") or 0) > 0):
            probe_r = _prev.get("probe_file") or files_sorted[0][0]
            probe_status = _prev.get("probe_status") or "not_bilingual"
            probe_pairs = 0
            skipped = int(_prev.get("n_skipped_files") or 0)
            stat["skipped_files"] += skipped
            unprocessed = []

        if unprocessed:
            if done_ok:
                # 目录已经有双语铁证：不用再探测，直接解析其余未处理文件
                probe_r, probe_size, probe_mtime, probe_ext = unprocessed[0]
                probe_status = "already_bilingual"
            else:
                probe_r, probe_size, probe_mtime, probe_ext = unprocessed[0]
                try:
                    res = BC.parse_file(probe_r)
                    pp = len(res.get("pairs") or [])
                    if pp > 0:
                        dom, gclass, graw, series_key, np = insert_file(
                            conn, root, probe_r, probe_size, probe_mtime, probe_ext, res, "ok", "")
                        domain = dom; gc = gclass; gr = graw; sk = series_key
                        new_ok.append((probe_r, np))
                        probe_status = "bilingual"
                        probe_pairs = pp
                        unprocessed = unprocessed[1:]
                        batch_files += 1
                        stat["probed_bilingual"] += 1
                    else:
                        probe_status = "not_bilingual"
                        probe_pairs = 0
                        skipped = max(0, len(unprocessed) - 1)  # 代表字幕已解析，只跳过其余
                        stat["probed_not_bilingual"] += 1
                        stat["skipped_files"] += skipped
                        try:
                            dom, gclass, graw, series_key, np = insert_file(
                                conn, root, probe_r, probe_size, probe_mtime, probe_ext, res, "empty", "")
                            domain = dom; gc = gclass; gr = graw; sk = series_key
                            new_empty.append((probe_r, 0))
                        except Exception:
                            pass
                        unprocessed = []
                except Exception as e:
                    probe_status = "probe_error"
                    skipped = max(0, len(unprocessed) - 1)
                    errors += 1
                    stat["probed_error"] += 1
                    stat["skipped_files"] += skipped
                    unprocessed = []
                    try:
                        insert_file(conn, root, probe_r, probe_size, probe_mtime, probe_ext,
                                    {"pairs": []}, "error", str(e)[:300])
                    except Exception:
                        pass

        # 目录已判定为双语（或已存在双语）→ 解析剩余全部文件
        if unprocessed:
            for (p, size, mtime, ext) in unprocessed:
                try:
                    res = BC.parse_file(p)
                    pp = len(res.get("pairs") or [])
                    status = "ok" if pp else "empty"
                    d, c, raw, s, np = insert_file(conn, root, p, size, mtime, ext, res, status, "")
                    domain = domain or d; gc = gc or c; gr = gr or raw; sk = sk or s
                    batch_files += 1
                    if pp:
                        new_ok.append((p, np))
                    else:
                        new_empty.append((p, 0))
                except Exception as e:
                    errors += 1
                    try:
                        insert_file(conn, root, p, size, mtime, ext, {"pairs": []}, "error", str(e)[:300])
                    except Exception:
                        pass
        elif unprocessed is not None and not unprocessed:
            pass

        # 汇总本目录
        n_bilingual = len(done_ok) + len(new_ok)
        n_pairs = sum(e["n_pairs"] for _, e in done_ok) + sum(n for _, n in new_ok)
        n_empty = len(done_empty) + len(new_empty)
        n_files_processed = n_bilingual + n_empty
        if done_ok or new_ok:
            status = "bilingual"
        elif errors and not (done_ok or new_ok):
            status = "error"
        else:
            status = "not_bilingual"
        if not domain or not gc or not sk:
            rel = os.path.relpath(files_sorted[0][0], root)
            domain = domain or BC.classify_domain(rel)
            gc, gr = (gc, gr) if gc else BC.classify_group(files_sorted[0][0])
            sk = sk or BC.series_key_of(files_sorted[0][0], str(root))
        summaries.append({
            "folder": folder, "n_subtitles": len(files), "probe_file": probe_r,
            "probe_status": probe_status, "probe_pairs": probe_pairs,
            "already_processed": len(done_ok) + len(done_empty),
            "n_processed_files": n_files_processed, "n_bilingual_files": n_bilingual,
            "n_empty_files": n_empty, "n_skipped_files": skipped, "n_errors": errors,
            "n_pairs": n_pairs, "domain": domain, "group_class": gc,
            "series_key": sk,
        })
        stat["folders"] += 1
        if status == "bilingual":
            stat["bilingual_folders"] += 1
        else:
            stat["other_folders"] += 1
        stat["processed_files"] += n_files_processed
        stat["bilingual_files"] += n_bilingual
        stat["empty_files"] += n_empty
        stat["pairs"] += n_pairs
        stat["probe_files"] += 1 if probe_status in ("bilingual", "not_bilingual", "probe_error") else 0

        if batch_files >= 100:
            conn.commit(); batch_files = 0
        if fi % 100 == 0 or fi == len(folders):
            el = time.time() - t0
            print(f"[{el:.0f}s] 目录 {fi}/{len(folders)} 双语目录={stat['bilingual_folders']} "
                  f"处理字幕={stat['processed_files']} 跳过={stat['skipped_files']} 句对={stat['pairs']} "
                  f"速度={fi/max(1,el):.1f} 目录/s", flush=True)
    conn.commit()
    cols = ["folder", "n_subtitles", "probe_file", "probe_status", "probe_pairs",
            "already_processed", "n_processed_files", "n_bilingual_files", "n_empty_files",
            "n_skipped_files", "n_errors", "n_pairs", "domain", "group_class", "series_key"]
    Path(a.out_tsv).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out_tsv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t")
        w.writeheader()
        for r in summaries:
            w.writerow({k: r.get(k, "") for k in cols})
    print(f"目录汇总 TSV → {a.out_tsv}（{len(summaries)} 行）", flush=True)
    write_xlsx(Path(a.out_xlsx), summaries, stat, conn, len(rows), len(folders))
    print(f"汇总 XLSX → {a.out_xlsx}", flush=True)
    conn.close()
    return stat


def _display_width(value):
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1 for ch in str(value or ""))


def _fit_cols(ws, widths):
    from openpyxl.utils import get_column_letter
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _style_header(ws, row, min_col, max_col):
    from openpyxl.styles import Alignment, Font, PatternFill, Side
    from copy import copy
    line = Side(style="thin", color="B8C7D9")
    for c in range(min_col, max_col + 1):
        cell = ws.cell(row, c)
        cell.fill = PatternFill("solid", fgColor="3370FF")
        cell.font = Font(name="微软雅黑", bold=True, color="FFFFFF", size=11)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        br = copy(cell.border); br.bottom = line; cell.border = br


def _style_body(ws, min_row, max_row, min_col, max_col, text_cols=()):
    from openpyxl.styles import Alignment, Font
    for r in range(min_row, max_row + 1):
        for c in range(min_col, max_col + 1):
            cell = ws.cell(r, c)
            cell.font = Font(name="微软雅黑", size=10)
            cell.alignment = Alignment(
                horizontal="left" if c in text_cols else "center",
                vertical="center", wrap_text=(c in text_cols))


def write_xlsx(path: Path, summaries, stat, conn, n_subtitles, n_folders):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.formatting.rule import CellIsRule

    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "总览"
    ws.merge_cells("A1:D1")
    ws["A1"] = "语料文件夹双语探测汇总（目录优先抽样）"
    ws["A1"].font = Font(name="微软雅黑", bold=True, size=15, color="FFFFFF")
    ws["A1"].fill = PatternFill("solid", fgColor="3370FF")
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    total_pairs = conn.execute("SELECT COUNT(*) FROM pairs").fetchone()[0]
    db_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    db_ok = conn.execute("SELECT COUNT(*) FROM files WHERE status='ok'").fetchone()[0]
    total_skipped = sum(x.get("n_skipped_files", 0) for x in summaries)
    total_sub_processed = db_files
    rows_over = [
        ("指标", "数值", "说明"),
        ("扫描字幕总数", n_subtitles, "library_subtitles.tsv 清单"),
        ("目录总数", n_folders, "含直接字幕的目录"),
        ("双语目录数", stat.get("bilingual_folders", 0), "探测到至少 1 个双语句对"),
        ("非双语/跳过目录", stat.get("other_folders", 0), "代表字幕不是双语，整目录跳过"),
        ("实际解析字幕数", total_sub_processed, "已写入 SQLite 的字幕文件"),
        ("其中有双语文件", db_ok, "n_pairs > 0"),
        ("因目录跳过省掉字幕", total_skipped, "按目录抽样规则未解析"),
        ("语料库句对总数", total_pairs, "pairs 表"),
        ("探测节省率", (total_skipped / n_subtitles if n_subtitles else 0), "跳过字幕 / 扫描字幕总数"),
    ]
    for i, r in enumerate(rows_over, 3):
        for j, v in enumerate(r, 1):
            ws.cell(i, j, v)
    _style_header(ws, 3, 1, 3)
    _style_body(ws, 4, 3 + len(rows_over) - 1, 1, 3, text_cols=(1, 3))
    ws["B12"].number_format = "0.0%"
    ws["B12"].value = (total_skipped / n_subtitles if n_subtitles else 0)
    ws["B12"].number_format = "0.0%"
    _fit_cols(ws, [22, 16, 46])
    ws.freeze_panes = "A4"
    note_row = 3 + len(rows_over) + 2
    ws.cell(note_row, 1, "方法：每个目录先取 1 个代表字幕（优先 .ass、其次体积最大）解析；0 句对 → 判定非双语，跳过其余字幕；有句对 → 再解析该目录其余字幕。已入库文件直接复用，支持断点续跑。")
    ws.merge_cells(start_row=note_row, start_column=1, end_row=note_row, end_column=3)
    ws.cell(note_row, 1).alignment = Alignment(wrap_text=True, vertical="center")
    ws.cell(note_row, 1).font = Font(name="微软雅黑", size=10, color="555555")
    ws.row_dimensions[note_row].height = 42

    # 目录汇总
    ws2 = wb.create_sheet("目录汇总")
    headers = ["目录", "字幕数", "探测字幕", "探测结果", "探测句对", "已入库文件", "已处理文件",
               "双语文件", "空/单语文件", "跳过文件", "错误数", "句对总数", "域", "来源分层", "作品键"]
    ws2.append(headers)
    _style_header(ws2, 1, 1, len(headers))
    for r in summaries:
        ws2.append([r["folder"], r["n_subtitles"], r["probe_file"], r["probe_status"],
                    r["probe_pairs"], r["already_processed"], r["n_processed_files"],
                    r["n_bilingual_files"], r["n_empty_files"], r["n_skipped_files"],
                    r["n_errors"], r["n_pairs"], r["domain"], r["group_class"], r["series_key"]])
    if summaries:
        _style_body(ws2, 2, len(summaries) + 1, 1, len(headers), text_cols=(1, 3, 15))
        ws2.auto_filter.ref = f"A1:O{len(summaries) + 1}"
        ws2.freeze_panes = "A2"
        for col in (5, 6, 7, 8, 9, 10, 11, 12):
            for r in range(2, len(summaries) + 2):
                ws2.cell(r, col).number_format = "0"
    _fit_cols(ws2, [52, 9, 52, 15, 9, 10, 10, 9, 11, 9, 8, 10, 9, 15, 42])

    # 分组统计（domain × group_class）
    ws3 = wb.create_sheet("分组统计")
    h3 = ["域", "来源分层", "目录数", "双语目录数", "字幕总数", "已处理文件", "双语文件", "跳过文件", "句对总数"]
    ws3.append(h3)
    _style_header(ws3, 1, 1, len(h3))
    grp = collections.defaultdict(lambda: collections.Counter())
    for r in summaries:
        g = grp[(r["domain"], r["group_class"])]
        g["folders"] += 1
        if r["n_bilingual_files"] > 0:
            g["bi_folders"] += 1
        g["subs"] += r["n_subtitles"]
        g["processed"] += r["n_processed_files"]
        g["bi_files"] += r["n_bilingual_files"]
        g["skipped"] += r["n_skipped_files"]
        g["pairs"] += r["n_pairs"]
    for (d, gc), g in sorted(grp.items(), key=lambda x: (-x[1]["pairs"], -x[1]["folders"])):
        ws3.append([d, gc, g["folders"], g["bi_folders"], g["subs"], g["processed"],
                    g["bi_files"], g["skipped"], g["pairs"]])
    if len(grp):
        _style_body(ws3, 2, len(grp) + 1, 1, len(h3))
        ws3.freeze_panes = "A2"
    _fit_cols(ws3, [10, 18, 9, 12, 10, 11, 10, 10, 12])

    # 作品 Top 100（按句对）
    ws4 = wb.create_sheet("作品Top")
    h4 = ["作品键", "域", "来源分层", "目录数", "双语文件", "句对总数", "跳过文件"]
    ws4.append(h4)
    _style_header(ws4, 1, 1, len(h4))
    by_series = collections.defaultdict(lambda: collections.Counter())
    for r in summaries:
        k = (r["series_key"], r["domain"], r["group_class"])
        s = by_series[k]
        s["folders"] += 1; s["bi"] += r["n_bilingual_files"]
        s["pairs"] += r["n_pairs"]; s["skipped"] += r["n_skipped_files"]
    top = sorted(by_series.items(), key=lambda kv: -kv[1]["pairs"])[:100]
    for (skey, dom, gc), s in top:
        ws4.append([skey, dom, gc, s["folders"], s["bi"], s["pairs"], s["skipped"]])
    if top:
        _style_body(ws4, 2, len(top) + 1, 1, len(h4), text_cols=(1,))
        ws4.freeze_panes = "A2"
    _fit_cols(ws4, [52, 9, 15, 8, 10, 11, 10])

    # 字幕组/来源 Top（来自已入库 files 的 group_raw / group_class）
    ws5 = wb.create_sheet("字幕组Top")
    h5 = ["来源/字幕组标记", "域", "来源分层", "文件数", "有双语文件数", "句对总数"]
    ws5.append(h5)
    _style_header(ws5, 1, 1, len(h5))
    for row in conn.execute(
            "SELECT COALESCE(NULLIF(group_raw,''),'unknown'), domain, group_class, COUNT(*), "
            "SUM(CASE WHEN n_pairs>0 THEN 1 ELSE 0 END), SUM(n_pairs) FROM files "
            "GROUP BY group_raw, domain, group_class ORDER BY SUM(n_pairs) DESC LIMIT 100"):
        ws5.append([row[0], row[1], row[2], row[3], row[4] or 0, row[5] or 0])
    if ws5.max_row > 1:
        _style_body(ws5, 2, ws5.max_row, 1, len(h5), text_cols=(1,))
        ws5.freeze_panes = "A2"
    _fit_cols(ws5, [28, 9, 15, 9, 13, 12])

    wb.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=BC.ROOT_DEFAULT)
    ap.add_argument("--list", default=str(BASE / "data" / "corpus" / "library_subtitles.tsv"))
    ap.add_argument("--db", default=str(BASE / "data" / "corpus" / "subtitle_corpus.sqlite"))
    ap.add_argument("--out-tsv", default=str(BASE / "data" / "corpus" / "folder_probe_summary.tsv"))
    ap.add_argument("--out-xlsx", default=str(BASE / "docs" / "语料文件夹双语探测汇总.xlsx"))
    ap.add_argument("--min-size", type=int, default=16)
    ap.add_argument("--max-size", type=int, default=20_000_000)
    ap.add_argument("--retry-errors", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    run_probe(a)


if __name__ == "__main__":
    main()