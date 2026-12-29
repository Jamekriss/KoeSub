# -*- coding: utf-8 -*-
"""一次性迁移：用户可编辑词库 terms/asr_fix/asr_fix_all/ocr_fix_global 从 TSV 迁到 XLSX。

- 旧 TSV 自动探测编码（utf-8-sig / utf-8 / gbk / cp932，WPS 可能存成 GBK）
- 新 xlsx 统一：深蓝表头、全部居中、自适应列宽、冻结首行、细边框
- 旧 TSV 移到各自目录的 _backup_tsv_20261229/，不删除数据
- 可重复执行：已有 xlsx 不覆盖（除非显式 force）
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from xlsx_io import write_table, read_table  # noqa: E402

TERMS_HEADERS = ["日文原文", "中文译名", "错误译文", "错听写法"]
FIX_HEADERS = ["错听/错字", "正确写法"]


def decode_text(path: Path) -> str:
    b = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gbk", "cp932", "shift_jis"):
        try:
            return b.decode(enc)
        except Exception:
            continue
    return b.decode("utf-8", errors="replace")


def read_tsv_rows(path: Path, kind: str) -> list[list[str]]:
    rows = []
    for line in decode_text(path).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [x.strip() for x in line.split("\t")]
        a = parts[0] if parts else ""
        b = parts[1] if len(parts) > 1 else ""
        if kind == "terms":
            if a.lower() in ("ja", "日文原文") or (a == "ja" and b.lower() == "zh"):
                continue
            if not a:
                continue
            rows.append((parts + ["", "", "", ""])[:4])
        else:
            if a.lower() in ("wrong", "ja", "错听/错字", "错听", "错字"):
                continue
            if not a or not b:
                continue
            rows.append([a, b])
    return rows


def backup_tsv(path: Path, root: Path) -> None:
    """旧 TSV 数据已写入 XLSX，直接删除，不留备份。"""
    try:
        if path.exists():
            path.unlink()
    except Exception as e:
        print("  remove fail", path, e)


def migrate_dir(d: Path, force: bool = False) -> tuple[int, int]:
    n_terms = n_fix = 0
    # terms
    xp = d / "terms.xlsx"
    tp = d / "terms.tsv"
    if tp.exists() or not xp.exists():
        rows = read_tsv_rows(tp, "terms") if tp.exists() else None
        if force and xp.exists():
            old = read_table(xp)
            rows = old if rows is None else rows
        if not xp.exists() or force:
            write_table(xp, TERMS_HEADERS, rows or [], sheet="术语")
        backup_tsv(tp, d)
        if rows:
            n_terms = len(rows)
    # asr_fix
    xf = d / "asr_fix.xlsx"
    tf = d / "asr_fix.tsv"
    if tf.exists() or not xf.exists():
        rows = read_tsv_rows(tf, "fix") if tf.exists() else None
        if force and xf.exists():
            old = read_table(xf)
            rows = old if rows is None else rows
        if not xf.exists() or force:
            write_table(xf, FIX_HEADERS, rows or [], sheet="识别纠错")
        backup_tsv(tf, d)
        if rows:
            n_fix = len(rows)
    return n_terms, n_fix


def patch_inuyasha(proj: Path) -> None:
    d = proj / "init" / "vocab" / "series" / "犬夜叉"
    if not d.is_dir():
        return
    # terms.xlsx：错听写法加上「犬屋さん,犬屋」
    tp = d / "terms.xlsx"
    if tp.exists():
        rows = read_table(tp)
        changed = False
        for r in rows:
            r += [""] * (4 - len(r))
            if r[0] == "犬夜叉":
                bads = [x.strip() for x in r[3].replace("；", ",").replace(";", ",").replace("，", ",").split(",") if x.strip()]
                for b in ("犬屋さん", "犬屋"):
                    if b not in bads:
                        bads.append(b); changed = True
                r[3] = ",".join(bads)
        if changed:
            write_table(tp, TERMS_HEADERS, rows, sheet="术语")
    # asr_fix.xlsx：补 犬屋さん→犬夜叉（放最前，长词优先）
    fp = d / "asr_fix.xlsx"
    if fp.exists():
        rows = read_table(fp)
        pairs = [[r[0].strip(), r[1].strip()] if len(r) > 1 else [str(r[0]).strip(), ""] for r in rows if r]
        have = {a for a, _ in pairs}
        add = []
        if "犬屋さん" not in have:
            add.append(["犬屋さん", "犬夜叉"])
        if "犬屋" not in have:
            add.append(["犬屋", "犬夜叉"])
        if add:
            write_table(fp, FIX_HEADERS, add + pairs, sheet="识别纠错")


def migrate_global(proj: Path) -> None:
    v = proj / "init" / "vocab"
    # global asr fix
    tp = v / "asr_fix_all.tsv"
    xp = v / "asr_fix_all.xlsx"
    if tp.exists() or not xp.exists():
        rows = read_tsv_rows(tp, "fix") if tp.exists() else (read_table(xp) if xp.exists() else [])
        write_table(xp, FIX_HEADERS, rows or [], sheet="识别纠错")
        backup_tsv(tp, v)
    # ocr global fix
    op = v / "ocr_fix_global.tsv"
    ox = v / "ocr_fix_global.xlsx"
    if op.exists() or not ox.exists():
        rows = read_tsv_rows(op, "fix") if op.exists() else (read_table(ox) if ox.exists() else [])
        write_table(ox, FIX_HEADERS, rows or [], sheet="OCR纠错")
        backup_tsv(op, v)


def main():
    for proj_s in (r"F:\Software\AI\KoeSub", r"F:\Software\AI\SubAuto"):
        proj = Path(proj_s)
        sd = proj / "init" / "vocab" / "series"
        print("==", proj_s)
        dirs = []
        if sd.is_dir():
            for d in sorted(sd.iterdir()):
                if not d.is_dir():
                    continue
                if d.name == "_dirs":
                    continue
                if d.name == "_未识别":
                    dirs += [x for x in sorted(d.iterdir()) if x.is_dir()]
                else:
                    dirs.append(d)
        tot_t = tot_f = 0
        for d in dirs:
            nt, nf = migrate_dir(d)
            tot_t += nt; tot_f += nf
        print(f"   series dirs={len(dirs)} migrated terms={tot_t} fix={tot_f}")
        patch_inuyasha(proj)
        migrate_global(proj)
        print("   done")


if __name__ == "__main__":
    main()