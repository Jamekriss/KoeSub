"""整文件夹批量：先并行做人声分离（吃满 CPU），再串行识别+翻译（吃 GPU）。
拖一个文件夹进来，选好字幕形态，剩下的它自己跑；已完成的自动跳过，可断点续跑。

用法：
  python queue.py "<文件夹>" --mo sbi --par 2 [--rec] [--force]
      --mo    字幕形态（1/13/123 数字多选，或 bi/bit/s/t/ja/all）
      --same-dir  字幕写到视频所在目录
      --flat  字幕与视频同名（多选时仅简体无后缀）
      --par   并行分离进程数（默认 2；内存 16G 建议 2，32G 可 3）
      --rec   递归子文件夹
      --force 已完成也重跑
      --no-sep 不做人声分离（纯净音源才用）
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE) if os.path.basename(HERE).lower() == "init" else HERE
if HERE not in sys.path:
    sys.path.insert(0, HERE)
from paths import start_run, work_dir, log_line   # 统一运行记录 / 临时文件规范
PY = sys.executable  # 使用启动本脚本的同一解释器，兼容项目 env、外部 env 与打包运行
VIDEO_EXT = {".mkv", ".mp4", ".avi", ".mov", ".webm", ".flv", ".wmv", ".ts", ".m2ts", ".m4v",
             ".m4a", ".wav", ".mp3", ".flac", ".aac", ".ogg"}


def log(msg):
    print(msg, flush=True)
    log_line(msg)


def collect(folder, rec):
    out = []
    if rec:
        for root, _dirs, files in os.walk(folder):
            for f in files:
                if os.path.splitext(f)[1].lower() in VIDEO_EXT:
                    out.append(os.path.join(root, f))
    else:
        for f in os.listdir(folder):
            p = os.path.join(folder, f)
            if os.path.isfile(p) and os.path.splitext(f)[1].lower() in VIDEO_EXT:
                out.append(p)
    return sorted(out)


try:
    import out_ts as _TS
except Exception:
    class _TS:
        @staticmethod
        def enabled(): return False
        @staticmethod
        def stamp(): return ""
        @staticmethod
        def reset_stamp(): pass


def _out_dir(video, same_dir=False, outdir=None):
    if same_dir:
        return os.path.dirname(video)
    if outdir and str(outdir).strip().lower() not in ("", "auto"):
        return str(outdir)
    return os.path.join(BASE, "字幕输出")


def done_marker(video, same_dir=False, outdir=None):
    import glob
    stem = os.path.splitext(os.path.basename(video))[0]
    d = _out_dir(video, same_dir, outdir)
    if _TS.enabled():
        cands = sorted(glob.glob(os.path.join(d, stem + "-*.report.txt")), key=os.path.getmtime)
        if cands:
            return cands[-1]
        return os.path.join(d, stem + "-" + _TS.stamp() + ".report.txt")
    return os.path.join(d, stem + ".report.txt")


def _catalog_all_enabled(mo):
    """语言选“全部”（右键 5 会转成 --mo 6，也兼容字面 all）时走分类目录。"""
    return str(mo or "").strip().lower() in ("6", "all")


def is_done(video, force, same_dir=False, outdir=None):
    m = done_marker(video, same_dir, outdir)
    if force or not os.path.exists(m):
        return False
    return os.path.getmtime(m) >= os.path.getmtime(video)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    try:
        import settings as _CFG
        _def_mo, _def_mt, _def_preset = _CFG.default("batch_output_languages", "sbi"), _CFG.default("translate_model", "gal37vk"), str(_CFG.default("translate_preset", "11"))
        _def_engine = _CFG.default("asr_engine", "cohere")
        if _def_engine not in ("cohere", "moss", "moss_fast", "tw"):
            _def_engine = "cohere"
        _def_batch, _def_outdir, _def_fmt = str(_CFG.default("batch", "")), _CFG.default("output_dir", "字幕输出"), str(_CFG.default("formats", "srt")).split(",")[0].strip() or "srt"
    except Exception:
        _def_mo, _def_mt, _def_preset, _def_engine, _def_batch, _def_outdir, _def_fmt = "sbi", "gal37vk", "11", "cohere", "", "auto", "srt"
    ap.add_argument("--mo", default=_def_mo)
    ap.add_argument("--par", type=int, default=2)
    ap.add_argument("--rec", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-sep", action="store_true")
    ap.add_argument("--mt", default=_def_mt)
    ap.add_argument("--preset", default=_def_preset)
    ap.add_argument("--models", default="v3")
    ap.add_argument("--engine", default=_def_engine, choices=["cohere", "moss", "moss_fast", "tw"],
                    help="识别引擎：cohere=Cohere 2.0高速；moss=新 MOSS 流程；moss_fast=MOSS快速（跳过第二意见共识，保留精翻）；tw=旧流程(full.py)（默认取 config.json）")
    _sg = ap.add_mutually_exclusive_group()
    _sg.add_argument("--song", action="store_true", help="按歌曲（OP/ED）流程处理")
    _sg.add_argument("--no-song", action="store_true", help="不按歌曲处理（默认；不按文件名猜）")
    ap.add_argument("--batch", default=_def_batch)
    ap.add_argument("--outdir", default=_def_outdir)
    ap.add_argument("--same-dir", action="store_true", help="字幕写到视频所在目录")
    ap.add_argument("--flat", action="store_true", help="字幕文件名与视频同名，无语言后缀")
    ap.add_argument("--fmt", default=_def_fmt)
    ap.add_argument("--ass", action="store_true")
    ap.add_argument("--compare-video", action="store_true",
                    help="每个视频完成后额外生成对比预览视频（参考字幕组 vs 本流水线）")
    ap.add_argument("--compare-ref", default="", help="对比用参考 ASS；默认自动找视频同目录 参考*.ass；none=只做单画面")
    ap.add_argument("--compare-mask", choices=["none", "light", "blur", "heavy"], default="none",
                    help="对比视频打码：none 不打码 / light 薄码 / heavy 厚码（blur 兼容旧参数=薄码）")
    ap.add_argument("--compare-start", type=float, default=0.0, help="对比预览起始秒（默认 0）")
    ap.add_argument("--compare-duration", type=float, default=90.0, help="对比预览时长秒（默认 90）")
    a = ap.parse_args()
    if _TS.enabled():
        _TS.reset_stamp()      # 本次批处理共用同一个时间戳
        a.force = True         # 带时间戳=每次另存新文件，不复用旧报告跳过

    target = os.path.abspath(a.folder)
    run = start_run("批量字幕", os.path.basename(target.rstrip("\\/")) or target, argv=sys.argv,
                    extra=(f"参数：目标={target} 引擎={a.engine} 形态={a.mo} 格式={a.fmt} "
                           f"翻译={a.mt} 并行={a.par} 强制={a.force}"))
    log(f"[运行记录] {run.dir}")
    if os.path.isfile(target):
        vids = [target]
        folder = os.path.dirname(target)
        log("单文件模式：%s" % os.path.basename(target))
    elif os.path.isdir(target):
        folder = target
        vids = collect(folder, a.rec)
    else:
        log("✗ 不是文件或文件夹：%s" % target)
        run.finish(2, "目标不存在")
        return 2
    same_dir = bool(a.same_dir or a.flat)
    flat = bool(a.flat or a.same_dir)

    if not vids:
        log("✗ 文件夹里没找到视频：%s" % folder)
        run.finish(2, "没有视频")
        return 2

    work = work_dir("batch")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)

    todo = [v for v in vids if not is_done(v, a.force, same_dir, a.outdir)]
    log("=" * 52)
    log("文件夹：%s" % folder)
    log("共 %d 个视频，待处理 %d 个（已完成 %d 个自动跳过）" % (len(vids), len(todo), len(vids) - len(todo)))
    log("字幕形态：%s   并行分离：%d 进程   翻译：%s   引擎：%s   强制重跑：%s" % (
        a.mo, a.par, a.mt, {"cohere": "Cohere 2.0", "moss": "MOSS", "moss_fast": "MOSS快速", "tw": "TW"}.get(a.engine, a.engine),
        "是" if a.force else "否"))
    if a.compare_video:
        log("对比预览视频：开（打码=%s，%s秒起 %.0f秒，参考=%s）" % (
            {"none": "不打码", "light": "薄码", "blur": "薄码", "heavy": "厚码"}.get(a.compare_mask, a.compare_mask),
            a.compare_start, a.compare_duration, a.compare_ref or "自动找 参考*.ass"))
    else:
        log("对比预览视频：关（加 --compare-video 可开启）")
    if same_dir:
        if _catalog_all_enabled(a.mo):
            log("输出：视频所在目录 KoeSub AI翻译[识别模型+翻译模型][SRT/ASS] 分类目录；视频旁额外复制简体 <视频名>.ass")
        else:
            log("输出：视频所在目录，文件名与视频同名")
    else:
        log("输出：%s" % a.outdir)
    log("=" * 52)
    if not todo:
        log("没有要处理的，收工。")
        run.finish(0, "无待处理")
        return 0

    voc_files = {}
    sep_todo = []
    for v in todo:
        stem = os.path.splitext(os.path.basename(v))[0]
        wd = os.path.join(work, stem)
        os.makedirs(wd, exist_ok=True)
        voc = os.path.join(wd, "voc16.wav")
        voc_files[v] = voc
        if a.no_sep or a.engine in ("moss", "moss_fast", "cohere"):
            continue
        if os.path.exists(voc) and os.path.getmtime(voc) >= os.path.getmtime(v):
            log("  · 已有人声，跳过分离：%s" % stem)
            continue
        sep_todo.append(v)

    t0 = time.time()
    if sep_todo:
        log("\n[阶段 1/2] 人声分离：%d 个文件，%d 进程并行" % (len(sep_todo), a.par))
        env = dict(os.environ)
        env.setdefault("OMP_NUM_THREADS", str(max(2, 16 // max(1, a.par))))
        env.setdefault("MKL_NUM_THREADS", env["OMP_NUM_THREADS"])

        def run_sep(v):
            ts = time.time()
            r = subprocess.run([PY, os.path.join(HERE, "sep_one.py"), v, voc_files[v]],
                               capture_output=True, text=True, encoding="utf-8", errors="ignore", env=env)
            ok = os.path.exists(voc_files[v]) and os.path.getsize(voc_files[v]) > 1024
            return v, ok, time.time() - ts, (r.stdout or "")[-300:] + (r.stderr or "")[-300:]

        okn = 0
        with ThreadPoolExecutor(max_workers=max(1, a.par)) as ex:
            futs = {ex.submit(run_sep, v): v for v in sep_todo}
            for fu in as_completed(futs):
                v, ok, cost, tail = fu.result()
                stem = os.path.splitext(os.path.basename(v))[0]
                if ok:
                    okn += 1
                    log("  ✓ %s  分离完成 %.0fs" % (stem, cost))
                else:
                    log("  ✗ %s  分离失败，改用原音轨\n%s" % (stem, tail))
        log("  分离结束：成功 %d / %d，耗时 %.1f 分" % (okn, len(sep_todo), (time.time() - t0) / 60))

    log("\n[阶段 2/2] 识别 + 翻译（GPU 串行）")
    fails = []
    for idx, v in enumerate(todo, 1):
        stem = os.path.splitext(os.path.basename(v))[0]
        if is_done(v, False, same_dir, a.outdir) and not a.force:
            continue
        if a.engine == "cohere":
            cmd = [PY, os.path.join(HERE, "full_cohere.py"), v,
                   "--mt", a.mt, "--preset", str(a.preset), "--mo", a.mo]
        elif a.engine in ("moss", "moss_fast"):
            cmd = [PY, os.path.join(HERE, "full_moss_series.py"), v,
                   "--mt", a.mt, "--preset", str(a.preset), "--mo", a.mo]
            if a.engine == "moss_fast":
                cmd += ["--fast"]
        else:
            cmd = [PY, os.path.join(HERE, "full.py"), v,
                   "--models", a.models, "--mt", a.mt, "--preset", str(a.preset), "--mo", a.mo]
        cmd += ["--song"] if a.song else ["--no-song"]
        if same_dir:
            cmd += ["--flat"]
        else:
            cmd += ["--outdir", a.outdir]
        if a.engine in ("moss", "moss_fast", "cohere"):
            # MOSS/Cohere 直接吃原混音，不做人声分离（省一遍 CPU 耗时，且抗 BGM）
            pass
        else:
            voc = voc_files.get(v)
            if voc and os.path.exists(voc):
                cmd += ["--vocals", voc]
            elif not a.no_sep:
                cmd += ["--sep"]
        if a.batch:
            cmd += ["--batch", str(a.batch)]
        if a.fmt:
            cmd += ["--fmt", a.fmt]
        if a.ass:
            cmd += ["--ass"]

        ts = time.time()
        log("\n(%d/%d) %s" % (idx, len(todo), stem))
        # 实时把子进程日志流到 BAT 窗口，同时落盘；不再等结束才显示，避免看起来卡死。
        child_env = dict(os.environ)
        child_env["PYTHONIOENCODING"] = "utf-8"
        child_env["PYTHONUNBUFFERED"] = "1"
        child_env["SUBAUTO_RUN_CAPTURED"] = "1"   # 父进程已把子进程输出写进 run.log，子进程不重复写
        child_env.pop("PYTHONUTF8", None)
        lg_dir = os.path.join(run.dir, "logs")
        os.makedirs(lg_dir, exist_ok=True)
        lg = os.path.join(lg_dir, stem + ".log")
        with open(lg, "w", encoding="utf-8") as lf:
            proc = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace", bufsize=1, env=child_env)
            for line in proc.stdout:
                lf.write(line); lf.flush()
                log(line.rstrip("\r\n"))
            rc = proc.wait()
        cost = time.time() - ts
        marker = done_marker(v, same_dir, a.outdir)
        fresh = os.path.exists(marker) and os.path.getmtime(marker) >= ts - 0.5
        ok = (rc == 0) and fresh
        if ok and same_dir and _catalog_all_enabled(a.mo):
            try:
                import subtitle_export as _SE
                asr_lbl = _SE.ASR_MODEL_LABELS.get("moss" if a.engine == "moss_fast" else a.engine, a.engine)
                tag = _SE.make_model_tag(asr=asr_lbl, mt=_SE.mt_label(a.mt))
                fmts = [x.strip().lower() for x in str(a.fmt or "srt").split(",") if x.strip()]
                log("  [分类输出] 全部语言 → 归类到 KoeSub AI翻译[%s][SRT/ASS]" % tag)
                _SE.publish_asr_catalog(v, model_tag=tag, formats=fmts, log_fn=log)
            except Exception as ce:
                log("  ✗ 全语言分类输出失败：%s" % ce)
                ok = False
        if ok:
            log("  ✓ 完成 %.0fs  %s" % (cost, os.path.basename(marker)))
            if a.compare_video:
                try:
                    ccmd = [PY, os.path.join(HERE, "compare_video.py"), v,
                            "--mask", a.compare_mask, "--start", str(a.compare_start),
                            "--duration", str(a.compare_duration)]
                    if a.compare_ref:
                        ccmd += ["--ref", a.compare_ref]
                    log("  [对比预览] 生成中…")
                    cp = subprocess.run(ccmd, cwd=HERE, capture_output=True, text=True,
                                        encoding="utf-8", errors="ignore", env=child_env)
                    tail = (cp.stdout or "").strip().splitlines()
                    for ln in tail[-3:]:
                        log("  " + ln)
                    if cp.returncode != 0:
                        log("  ✗ 对比预览失败（字幕已生成）：%s" % ((cp.stderr or "")[-400:]))
                except Exception as ce:
                    log("  ✗ 对比预览异常（字幕已生成）：%s" % ce)
        else:
            fails.append(stem)
            log("  ✗ 失败（退出码 %s，日志 %s）" % (rc, lg))

    total = (time.time() - t0) / 60
    log("\n" + "=" * 52)
    log("全部结束：成功 %d，失败 %d，总耗时 %.1f 分钟" % (len(todo) - len(fails), len(fails), total))
    if fails:
        log("失败清单：")
        for f in fails:
            log("  - " + f)
    log("=" * 52)
    rc = 0 if not fails else 1
    run.finish(rc, f"成功 {len(todo) - len(fails)}，失败 {len(fails)}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
