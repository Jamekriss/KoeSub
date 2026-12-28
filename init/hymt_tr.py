# 日语 SRT → 中文 SRT，用 Hy-MT3（独立 llama-server）
# 用法: python hymt_tr.py 输入.srt [预设号] [zhtw]
import sys, os, re, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sub


def t2s(x):
    x = x.strip().replace('.', ',')
    h, m, rest = x.split(':')
    s, ms = rest.split(',')
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def read_srt(p):
    raw = open(p, encoding='utf-8-sig', errors='ignore').read().replace('\r\n', '\n')
    segs = []
    for blk in re.split(r'\n\s*\n', raw.strip()):
        ls = [l for l in blk.split('\n') if l.strip()]
        if len(ls) < 2:
            continue
        i = 1 if ls[0].strip().isdigit() else 0
        if i >= len(ls) or '-->' not in ls[i]:
            continue
        a, b = ls[i].split('-->')
        txt = ' '.join(x.strip() for x in ls[i + 1:])
        segs.append({'start': t2s(a), 'end': t2s(b), 'text': txt})
    return segs


def main():
    if len(sys.argv) < 2:
        print("用法: python hymt_tr.py 输入.srt [预设号] [zhtw]")
        return 1
    src = sys.argv[1]
    preset = sys.argv[2] if len(sys.argv) > 2 else '1'
    tw = 'zhtw' in sys.argv
    outdir = None
    if '--outdir' in sys.argv:
        i = sys.argv.index('--outdir')
        if i + 1 < len(sys.argv):
            outdir = sys.argv[i + 1]
    if not os.path.isfile(src):
        print(f"找不到文件 {src}")
        return 1

    segs = read_srt(src)
    if not segs:
        print("没读到字幕段")
        return 1
    print(f"读入 {len(segs)} 段  {os.path.basename(src)}")

    t0 = time.time()
    if os.environ.get('HYMT_NGL'):
        sub.HYMT['ngl'] = os.environ['HYMT_NGL']
    if os.environ.get('HYMT_NCPUMOE'):
        sub.HYMT['ncpumoe'] = os.environ['HYMT_NCPUMOE']
    tr = sub.Translator(kind='hymt', jav=tw, preset=preset)
    print(f"引擎就绪 {time.time()-t0:.1f}s  预设={sub.preset_name(preset)}")
    try:
        out = sub.translate_segs(segs, tr, batch=1)
        try:
            from out_ts import file_suffix as _ts_suffix
        except Exception:
            def _ts_suffix(): return ""
        base = os.path.splitext(src)[0] + _ts_suffix()
        if outdir:
            os.makedirs(outdir, exist_ok=True)
            base = os.path.join(outdir, os.path.basename(os.path.splitext(src)[0]) + _ts_suffix())
        zh = base + '.zh.srt'
        sub.write_srt(out, zh)
        bi = base + '.zh-ja.srt'
        sub.write_srt(out, bi, bilingual=segs)
        sub.print_preview(segs, out, title="Hy-MT3 翻译逐句预览")
        print(f"\n完成 {time.time()-t0:.0f}s")
        print(f"中文      {zh}")
        print(f"中日双语  {bi}")
    finally:
        tr.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
