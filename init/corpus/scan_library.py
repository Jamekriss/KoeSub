# -*- coding: utf-8 -*-
"""扫描指定目录下全部字幕文件（ASS/SRT），生成可恢复清单。

输出：data/corpus/library_subtitles.tsv
列：path<TAB>size<TAB>mtime<TAB>ext
"""
from __future__ import annotations
import os, sys, time
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
BASE = Path(__file__).resolve().parents[2]
OUT = BASE / "data" / "corpus" / "library_subtitles.tsv"
OUT.parent.mkdir(parents=True, exist_ok=True)

def main():
    seen = set()
    if OUT.is_file():
        for ln in OUT.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.strip():
                seen.add(ln.split("\t", 1)[0])
    mode = "a" if seen else "w"
    t0 = time.time(); ndirs = 0; nfiles = 0; nhits = 0
    with open(OUT, mode, encoding="utf-8", newline="") as f:
        for dirpath, dirnames, filenames in os.walk(ROOT, topdown=True, followlinks=False):
            ndirs += 1
            # 跳过明显的缓存/回收站/模型目录，避免无意义遍历
            dirnames[:] = [d for d in dirnames if not d.lower() in ("$recycle.bin", "system volume information")]
            for fn in filenames:
                nfiles += 1
                ext = os.path.splitext(fn)[1].lower()
                if ext not in (".ass", ".srt"):
                    continue
                p = os.path.join(dirpath, fn)
                if p in seen:
                    continue
                try:
                    st = os.stat(p)
                    f.write(f"{p}\t{st.st_size}\t{int(st.st_mtime)}\t{ext[1:]}\n")
                    nhits += 1
                except Exception:
                    pass
            if ndirs % 1000 == 0:
                f.flush()
                print(f"[{time.time()-t0:.0f}s] dirs={ndirs} files={nfiles} subs={nhits}", flush=True)
    print(f"完成：dirs={ndirs} files={nfiles} 新增字幕={nhits} 总字幕={len(seen)+nhits} → {OUT}", flush=True)

if __name__ == "__main__":
    main()