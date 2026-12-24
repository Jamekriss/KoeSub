# -*- coding: utf-8 -*-
"""把目录里的视频逐个跑一遍「最终校对版」，并记录每段耗时到带时间戳的 txt。
用法：
    python timed_run.py                 # 目录下所有 mkv/mp4
    python timed_run.py --glob "PV*"    # 只跑匹配的
"""
import os, sys, glob, json, time, subprocess, re, fnmatch
import settings as _st

INIT = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(INIT) if os.path.basename(INIT).lower() == "init" else INIT
PY = os.path.join(ROOT, "env", "Scripts", "python.exe")
FF = str(_st.model_path("runtime", "ffmpeg.exe"))
STAMP = "[" + time.strftime("%y%m%d-%H%M%S") + "]"   # 自动时间戳，每轮独立
OUTDIR = os.path.join(ROOT, "运行记录", "耗时测试")
ARGS = ["--models", "tw", "--asr", "tw", "--mt", "gal37vk", "--preset", "11", "--sep", "--mo", "sbi", "--outdir", "auto"]


def video_dur(path):
    r = subprocess.run([FF, "-i", path], capture_output=True, text=True, errors="ignore")
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", r.stderr or "")
    if not m:
        return 0.0
    h, mi, se = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(se)


def hms(x):
    x = int(round(x))
    return "%d:%02d:%02d" % (x // 3600, x % 3600 // 60, x % 60)


def main():
    pattern = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "--glob" else "*"
    files = []
    for ext in ("*.mkv", "*.mp4", "*.ts"):
        files += glob.glob(os.path.join(ROOT, ext))
    files = sorted(f for f in files if fnmatch.fnmatch(os.path.basename(f), pattern))
    os.makedirs(OUTDIR, exist_ok=True)
    rec = os.path.join(OUTDIR, STAMP + "生成字幕时间.txt")
    t_all0 = time.time()
    rows = []
    for i, f in enumerate(files, 1):
        name = os.path.basename(f)
        vdur = video_dur(f)
        tj = os.path.join(OUTDIR, "_tmp_%d.json" % i)
        if os.path.exists(tj):
            os.remove(tj)
        env = dict(os.environ, SUB_TIME_JSON=tj)
        log = os.path.join(OUTDIR, "%s_%02d.log" % (STAMP, i))
        print("\n[%d/%d] %s  片长 %s" % (i, len(files), name, hms(vdur)), flush=True)
        t0 = time.time()
        with open(log, "w", encoding="utf-8", errors="replace") as lf:
            p = subprocess.run([PY, os.path.join(INIT, "full.py"), f] + ARGS, cwd=ROOT, env=env,
                               stdout=lf, stderr=subprocess.STDOUT)
        wall = time.time() - t0
        ph = {}
        if os.path.exists(tj):
            try:
                ph = json.load(open(tj, encoding="utf-8"))
            except Exception:
                ph = {}
            os.remove(tj)
        sep = ph.get("sep", 0.0)
        asr = max(0.0, ph.get("asr", 0.0) - sep)
        post = max(0.0, ph.get("post", 0.0) - ph.get("asr", 0.0))
        mt = max(0.0, ph.get("mt", 0.0) - ph.get("post", 0.0))
        rows.append(dict(name=name, vdur=vdur, sep=sep, asr=asr, post=post, mt=mt,
                         total=wall, ok=(p.returncode == 0)))
        print("      分离 %s / 识别 %s / 后处理 %s / 翻译 %s / 总计 %s"
              % (hms(sep), hms(asr), hms(post), hms(mt), hms(wall)), flush=True)

    lines = []
    lines.append("生成字幕时间记录  %s" % STAMP)
    lines.append("完成时间：%s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    lines.append("参数：" + " ".join(ARGS))
    lines.append("")
    lines.append("%-58s %9s %8s %8s %8s %8s %8s %6s" %
                 ("文件", "片长", "分离", "识别", "后处理", "翻译", "总计", "倍率"))
    for r in rows:
        lines.append("%-58s %9s %8s %8s %8s %8s %8s %5.2fx" % (
            r["name"][:58], hms(r["vdur"]), hms(r["sep"]), hms(r["asr"]),
            hms(r["post"]), hms(r["mt"]), hms(r["total"]),
            (r["total"] / r["vdur"]) if r["vdur"] else 0))
    tot_v = sum(r["vdur"] for r in rows)
    tot_t = time.time() - t_all0
    lines.append("")
    lines.append("合计：%d 个文件，片长 %s，总耗时 %s，平均 %.2f× 实时（单个平均 %s）" % (
        len(rows), hms(tot_v), hms(tot_t), tot_t / tot_v if tot_v else 0,
        hms(tot_t / len(rows)) if rows else "0"))
    lines.append("换算 24 分钟一集：约 %s/集" % hms(tot_t / tot_v * 1440) if tot_v else "")
    lines.append("")
    lines.append("失败：" + (", ".join(r["name"] for r in rows if not r["ok"]) or "无"))
    txt = "\n".join(lines)
    open(rec, "w", encoding="utf-8").write(txt)
    print("\n" + txt)


if __name__ == "__main__":
    main()
