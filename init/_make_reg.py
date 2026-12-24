# -*- coding: utf-8 -*-
"""生成根目录右键菜单：文件夹空白处右键 -> 语言 -> 格式 -> 同名输出。"""
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BAT = "15.文件夹-右键批量【原目录+同名】.bat"
REG = os.path.join(BASE, "右键调用.reg")
ROOT = r"HKEY_CURRENT_USER\Software\Classes\Directory\Background\shell\SubAutoFlat"

LANGS = [
    ("01", "1", "简日双语"),
    ("02", "2", "繁日双语"),
    ("03", "3", "仅简体"),
    ("04", "4", "仅繁体"),
    ("05", "5", "仅日语"),
    ("06", "6", "全部语言"),
    ("07", "ASK", "多选（输入 13/123）"),
]
FORMATS = [
    ("01", "ass", "ASS（默认）"),
    ("02", "srt", "SRT"),
    ("03", "lrc", "LRC 歌词"),
    ("04", "srt,ass", "SRT + ASS"),
    ("05", "all", "全部格式"),
]

bat_win = os.path.join(BASE, BAT).replace("\\", "\\\\")
lines = [
    "Windows Registry Editor Version 5.00",
    "",
    "; 双击导入后，在文件夹空白处右键 -> ✨SubAuto 生成字幕（同名输出）",
    "; 如果项目移动了位置，请重新运行本脚本生成 右键调用.reg 后再导入",
    "",
    "[%s]" % ROOT,
    '@="✨SubAuto 生成字幕（同名输出）✨"',
    '"Icon"="shell32.dll,-16753"',
    '"MUIVerb"="✨SubAuto 生成字幕（同名输出）✨"',
    "",
]
for lk, mo, lname in LANGS:
    lpath = r"%s\shell\%s_%s" % (ROOT, lk, mo)
    lines += [
        "[%s]" % lpath,
        '"MUIVerb"="%s"' % lname,
        "",
    ]
    for fk, fmt, fname in FORMATS:
        fpath = r"%s\shell\%s_%s" % (lpath, fk, fmt.replace(",", "_"))
        cmd = '"%s" --mo %s --fmt "%s" "%%V"' % (bat_win, mo, fmt)
        cmd = cmd.replace('"', '\\"')
        lines += [
            "[%s]" % fpath,
            '@="%s"' % fname,
            "",
            "[%s\\command]" % fpath,
            '@="%s"' % cmd,
            "",
        ]

with open(REG, "w", encoding="utf-16", newline="\r\n") as f:
    f.write("\n".join(lines))
print("OK", REG)

UNREG = os.path.join(BASE, "卸载右键菜单.reg")
with open(UNREG, "w", encoding="utf-16", newline="\r\n") as f:
    f.write("Windows Registry Editor Version 5.00\n\n[-%s]\n" % ROOT)
print("OK", UNREG)
