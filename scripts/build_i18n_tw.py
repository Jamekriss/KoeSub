# -*- coding: utf-8 -*-
"""生成 启动器/koesub_i18n_zh_tw.py：简体→繁體（台湾用语）整句对照 + 单字回退表。

依赖：pip install opencc-python-reimplemented
用法：python scripts/build_i18n_tw.py
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

from opencc import OpenCC

ROOT = Path(__file__).resolve().parent.parent
GUI = ROOT / "启动器" / "KoeSub_GUI.py"
PET = ROOT / "启动器" / "koesub_pet.py"
I18N = ROOT / "启动器" / "koesub_i18n.py"
OUT = ROOT / "启动器" / "koesub_i18n_zh_tw.py"
CJK = re.compile(r"[\u4e00-\u9fff]")


def collect_strings() -> set[str]:
    out: set[str] = set()
    for f in (GUI, PET, I18N):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and CJK.search(node.value):
                v = node.value
                if len(v) <= 260 and "\n" not in v:
                    out.add(v)
    return out


def main() -> int:
    cc = OpenCC("s2twp")
    cc_char = OpenCC("s2t")
    pairs: dict[str, str] = {}
    for s in sorted(collect_strings()):
        t = cc.convert(s)
        if t != s:
            pairs[s] = t

    chars: list[str] = []
    for cp in range(0x4E00, 0xA000):
        ch = chr(cp)
        t = cc_char.convert(ch)
        if len(t) == 1 and t != ch:
            chars.append(ch)
            chars.append(t)
    s2t_pairs = "".join(chars)

    lines = [
        "# -*- coding: utf-8 -*-",
        '"""由 scripts/build_i18n_tw.py 自动生成：简体 → 繁體（OpenCC s2twp）对照表，请勿手改。"""',
        "",
        "ZH_TW = {",
    ]
    for k, v in pairs.items():
        lines.append("    %r: %r," % (k, v))
    lines.append("}")
    lines.append("")
    lines.append("S2T_PAIRS = %r" % s2t_pairs)
    lines.append("")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT.name}: {len(pairs)} phrases, {len(chars) // 2} chars, {OUT.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())