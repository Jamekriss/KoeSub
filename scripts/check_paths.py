# -*- coding: utf-8 -*-
"""检查仓库 Python 源码中是否残留 Windows 绝对路径（盘符路径）。

用法：
    python scripts/check_paths.py [目录，默认仓库根目录]
退出码 0 表示通过；1 表示发现绝对路径。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAT = re.compile(r"(?<![A-Za-z0-9_])(?:[A-Za-z]:[\\/](?!/))")
SKIP_DIRS = {".git", "__pycache__", "env", "env_cohere", "flowocr_runtime", "models"}


def main() -> int:
    base = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT
    bad = []
    for p in base.rglob("*.py"):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8-sig", errors="ignore").splitlines(), 1):
            if PAT.search(line):
                bad.append((p.relative_to(base), i, line.strip()))
    if bad:
        print("发现 Windows 绝对路径：")
        for rel, i, line in bad:
            print(f"  {rel}:{i}: {line}")
        return 1
    print("OK：Python 源码未发现盘符绝对路径。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())