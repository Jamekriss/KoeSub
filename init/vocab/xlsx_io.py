# -*- coding: utf-8 -*-
"""词库 XLSX 读写：自动列宽、居中、冻结表头、细边框，WPS/Excel 直接可开。"""
from __future__ import annotations

import unicodedata
from pathlib import Path

HEADER_FILL = "2F5597"
BORDER_COLOR = "B7C3D6"
FONT_NAME = "微软雅黑"


def _is_header(row) -> bool:
    if not row:
        return False
    a = str(row[0] or "").strip().lower()
    b = str(row[1] or "").strip().lower() if len(row) > 1 else ""
    if a in ("ja", "zh", "日文", "日文原文", "原文", "正确日文", "正确写法",
             "错听", "错听/错字", "错字", "wrong", "错误", "错误文", "错误写法"):
        return True
    return a == "ja" and b == "zh"


def read_table(path, sheet: str | None = None, header: bool = True) -> list[list[str]]:
    """读取第一个（或指定）工作表；返回字符串行；默认跳过表头与 # 注释。"""
    p = Path(path)
    if not p.exists():
        return []
    from openpyxl import load_workbook
    wb = load_workbook(str(p), data_only=True, read_only=True)
    try:
        ws = wb[sheet] if sheet and sheet in wb.sheetnames else wb.active
        rows: list[list[str]] = []
        for r in ws.iter_rows(values_only=True):
            vals = [("" if v is None else str(v)).replace("\r", " ").replace("\n", " ").strip() for v in r]
            while vals and not vals[-1]:
                vals.pop()
            if not vals or all(not v for v in vals):
                continue
            if vals[0].lstrip().startswith("#"):
                continue
            rows.append(vals)
    finally:
        try:
            wb.close()
        except Exception:
            pass
    if header and rows and _is_header(rows[0]):
        rows = rows[1:]
    return rows


def _visual_len(s: str) -> int:
    n = 0
    for ch in str(s):
        n += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return n


def write_table(path, headers, rows, sheet: str = "词库", widths=None) -> None:
    """写单表 xlsx：表头深蓝白粗、全部居中、自适应列宽、冻结首行、细边框。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    title = str(sheet or "词库")[:31]
    for ch in '[]:*?/\\':
        title = title.replace(ch, "_")
    ws.title = title or "词库"

    headers = [str(h or "") for h in headers]
    clean_rows = []
    for r in rows or []:
        vals = [("" if v is None else str(v)).replace("\t", " ").replace("\r", " ").replace("\n", " ").strip() for v in r]
        if not any(vals):
            continue
        clean_rows.append(vals)

    ws.append(headers)
    ncol = max(1, len(headers))
    for r in clean_rows:
        vals = list(r[:ncol]) + [""] * max(0, ncol - len(r))
        ws.append(vals)

    thin = Side(style="thin", color=BORDER_COLOR)
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_font = Font(name=FONT_NAME, size=11, bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor=HEADER_FILL)
    head_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    body_font = Font(name=FONT_NAME, size=11, color="000000")
    body_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for c in range(1, ncol + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = head_font
        cell.fill = head_fill
        cell.alignment = head_align
        cell.border = border
    ws.row_dimensions[1].height = 26

    for ri in range(2, ws.max_row + 1):
        for c in range(1, ncol + 1):
            cell = ws.cell(row=ri, column=c)
            cell.font = body_font
            cell.alignment = body_align
            cell.border = border
        ws.row_dimensions[ri].height = 22

    for c in range(1, ncol + 1):
        w = 12
        if widths and c - 1 < len(widths) and widths[c - 1]:
            w = int(widths[c - 1])
        else:
            for ri in range(1, min(ws.max_row, 300) + 1):
                v = ws.cell(row=ri, column=c).value
                if v is not None:
                    w = max(w, _visual_len(str(v)) + 6)
            w = min(w, 64)
        ws.column_dimensions[get_column_letter(c)].width = max(12, w)

    ws.freeze_panes = "A2"
    ws.sheet_view.showGridLines = True
    wb.save(str(p))
    try:
        wb.close()
    except Exception:
        pass