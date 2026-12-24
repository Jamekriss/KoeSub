# -*- coding: utf-8 -*-
"""全局 ASS 样式模板加载器。

所有会生成 ASS 的脚本（sub.py / full.py / full_moss.py / flow_ocr.py …）在拼 [V4+ Styles] 段时
都调用 merge_ass_styles()：脚本自带样式 + 全局样式（init/ass_global_styles.txt）。
以后想给全部 ASS 加/改样式，只改 ass_global_styles.txt 这一个文件即可。

规则：
  - 文件里以 `Style:` 开头的行，原样写进每个 ASS 的 [V4+ Styles] 段末尾；
  - 全局样式与脚本自带样式同名时（如 Default），以全局样式为准（替换自带那条，避免 ASS 里出现重复样式名）；
  - `#` 开头的行是注释，空行忽略。
"""
from pathlib import Path

GLOBAL_STYLES_FILE = Path(__file__).resolve().parent / "ass_global_styles.txt"


def load_global_styles(path=None):
    """读取全局样式文件，返回 Style: 行列表（保持文件中的先后顺序）。"""
    p = Path(path) if path is not None else GLOBAL_STYLES_FILE
    out = []
    try:
        with p.open(encoding="utf-8-sig") as f:
            for raw in f:
                line = raw.strip()
                if line.lower().startswith("style:"):
                    out.append(line)
    except OSError:
        pass
    return out


def style_name(line):
    """取 'Style: 名字,字体,...' 里的样式名（小写，用于判重）。"""
    s = (line or "").strip()
    if not s.lower().startswith("style:"):
        return ""
    return s.split(":", 1)[1].split(",", 1)[0].strip().lower()


def merge_ass_styles(base_styles, global_styles=None):
    """合并脚本自带样式与全局模板样式：同名以全局为准，全局样式排在后面。"""
    g = load_global_styles() if global_styles is None else list(global_styles)
    gnames = {style_name(x) for x in g}
    out = [x for x in base_styles if style_name(x) not in gnames]
    out.extend(g)
    return out