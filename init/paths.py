# -*- coding: utf-8 -*-
"""KoeSub 统一路径与运行记录规范。

整个项目只有这一套约定，所有脚本都从这里取路径，禁止再往 %TEMP% 或根目录乱丢：

  运行记录\YYYYMMDD-HHMMSS_任务类型_目标名\
      run.txt   本次运行的摘要（时间、命令、参数、结果、耗时）
      run.log   本次运行的完整日志（含子进程）
      _work\    本次运行的临时文件：分离人声、wav 切片、截断片段、抽帧……
                成功结束后自动删除；失败时保留现场，方便查错。
                设环境变量 SUBAUTO_KEEP_WORK=1 可强制保留。

其余固定目录：
  字幕输出\   01~16 号正片 BAT、右键批量（非 --same-dir 时）的正式输出
  测试素材\   按“一部片子一个文件夹”归档：视频 + 所有候选字幕并排
  对比表\     字幕识别与翻译对比表.xlsm + 历史备份\
  工具\       独立小工具与右键注册表文件
  docs\       说明与报告
  init\ env\  代码 / Python 运行时

子进程通过环境变量 SUBAUTO_RUN_DIR 共用同一个运行目录（不再另开新目录）。
"""
from __future__ import annotations

import configparser
import os
import re
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent if HERE.name.lower() == "init" else HERE
RUNS_DIR = ROOT / "运行记录"
OUTPUT_DIR = ROOT / "字幕输出"
TEST_DIR = ROOT / "测试素材"
FALLBACK_WORK = RUNS_DIR / "_临时"

ENV_RUN = "SUBAUTO_RUN_DIR"
PROFILE_FILE = HERE / "profiles.ini"


def load_profile() -> str:
    """读取 init/profiles.ini 的当前档位，把资源旋钮写进环境变量默认值。

    优先级：外部环境变量 > profiles.ini > 代码内默认值。
    档位只影响资源占用（速度/显存），不影响任何输出内容。
    """
    name = os.environ.get("SUBAUTO_PROFILE", "").strip()
    if not PROFILE_FILE.exists():
        return name or "default"
    try:
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str          # 保留环境变量大写键名
        cp.read(PROFILE_FILE, encoding="utf-8-sig")
        if not name:
            name = cp.get("general", "profile", fallback="mid_12g").strip()
        sec = "profile." + name
        if cp.has_section(sec):
            for k, v in cp.items(sec):
                k, v = k.strip(), v.strip()
                if k and not k.startswith("#"):
                    os.environ.setdefault(k, v)
    except Exception:
        pass
    return name or "default"


PROFILE = load_profile()


def _safe(name, limit: int = 40) -> str:
    s = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "")).strip("._")
    return (s[:limit] or "未命名")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Run:
    """一次运行对应的目录：<运行记录>/<时间>_<类型>_<目标>/"""

    def __init__(self, path: Path):
        self.dir = Path(path)
        self.work = self.dir / "_work"
        self.txt = self.dir / "run.txt"
        self.log_path = self.dir / "run.log"
        self._t0 = time.time()

    # ---- 写入 ----
    def note(self, text: str = ""):
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.txt, "a", encoding="utf-8") as f:
            f.write(text.rstrip() + "\n")

    def log(self, msg: str = ""):
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8", errors="replace") as f:
            for line in str(msg).splitlines() or [""]:
                f.write(line + "\n")

    def finish(self, rc: int = 0, summary: str = ""):
        cost = time.time() - self._t0
        self.note("")
        self.note(f"结束时间：{_now()}")
        self.note(f"耗时：{cost:.1f} 秒（{cost / 60:.1f} 分）")
        self.note(f"退出码：{rc}" + (f"    结果：{summary}" if summary else ""))
        keep = os.environ.get("SUBAUTO_KEEP_WORK", "").strip().lower() in ("1", "true", "on")
        if self.work.exists():
            if rc == 0 and not keep:
                shutil.rmtree(self.work, ignore_errors=True)
            else:
                self.note(f"临时文件保留在：{self.work}" + ("（SUBAUTO_KEEP_WORK=1）" if rc == 0 else "（失败现场）"))


def current_run() -> Run | None:
    """当前进程（或父进程）绑定的运行目录；没有则 None。"""
    d = os.environ.get(ENV_RUN, "").strip()
    if not d:
        return None
    return Run(Path(d))


def start_run(kind: str, target: str = "", argv=None, extra: str = "") -> Run:
    """为一次运行建立 运行记录 目录并写入摘要；子进程直接复用已有的。"""
    cur = current_run()
    if cur is not None and cur.dir.exists():
        return cur
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    d = RUNS_DIR / f"{stamp}_{_safe(kind, 20)}_{_safe(target)}"
    n = 2
    while d.exists():
        d = RUNS_DIR / f"{stamp}_{_safe(kind, 20)}_{_safe(target)}_{n}"
        n += 1
    (d / "_work").mkdir(parents=True, exist_ok=True)
    os.environ[ENV_RUN] = str(d)
    run = Run(d)
    run._t0 = time.time()
    run.note("KoeSub 运行记录")
    run.note("=" * 50)
    run.note(f"任务类型：{kind}")
    run.note(f"目标：{target}")
    run.note(f"开始时间：{_now()}")
    if argv:
        run.note("命令：" + " ".join(str(a) for a in argv))
    if extra:
        run.note(extra)
    run.note("-" * 50)
    return run


def work_dir(sub: str = "") -> str:
    """本次运行的临时工作目录（分离音频、wav 切片、截断片段等放这里）。

    有运行目录 → 运行记录\\...\\_work\\<sub>；独立调用（无运行目录）→ 运行记录\\_临时\\<sub>。
    返回 str，兼容旧的 os.path.join 用法。
    """
    cur = current_run()
    base = (cur.work if cur is not None else FALLBACK_WORK) / (sub or "")
    base.mkdir(parents=True, exist_ok=True)
    return str(base)


def log_line(msg: str = ""):
    """把一行日志同时追加到当前 run.log（若有）。"""
    cur = current_run()
    if cur is not None:
        cur.log(msg)


def archive_path(kind: str, target: str = "", argv=None, extra: str = "") -> Run:
    """静默建立运行目录（不写摘要），给只想要目录的脚本用。"""
    return start_run(kind, target, argv=argv, extra=extra)


class _Tee:
    def __init__(self, *streams):
        self._streams = streams

    def write(self, data):
        for st in self._streams:
            try:
                st.write(data)
            except Exception:
                pass
        return len(data) if data is not None else 0

    def flush(self):
        for st in self._streams:
            try:
                st.flush()
            except Exception:
                pass

    def isatty(self):
        try:
            return self._streams[0].isatty()
        except Exception:
            return False

    def __getattr__(self, name):
        return getattr(self._streams[0], name)


class capture_run:
    """把本次运行的 stdout/stderr 同时写进 run.log（父进程已捕获时子进程不重复写）。"""

    def __init__(self, run: Run):
        self.run = run
        self.active = False

    def __enter__(self):
        if os.environ.get("SUBAUTO_RUN_CAPTURED") == "1":
            return self.run
        self.run.dir.mkdir(parents=True, exist_ok=True)
        self.f = open(self.run.log_path, "a", encoding="utf-8", errors="replace")
        self.o_out, self.o_err = sys.stdout, sys.stderr
        sys.stdout = _Tee(self.o_out, self.f)
        sys.stderr = _Tee(self.o_err, self.f)
        os.environ["SUBAUTO_RUN_CAPTURED"] = "1"
        self.active = True
        return self.run

    def __exit__(self, exc_type, exc, tb):
        if self.active:
            try:
                sys.stdout.flush()
                sys.stderr.flush()
            except Exception:
                pass
            sys.stdout, sys.stderr = self.o_out, self.o_err
            try:
                self.f.close()
            except Exception:
                pass
        return False


def run_cli(kind: str, argv, fn, extra: str = "") -> int:
    """命令行入口统一包装：建运行记录 → 捕获 stdout/stderr 到 run.log → 结束写结论。"""
    argv = list(argv or [])
    target = os.path.basename(argv[1]) if len(argv) > 1 else "无输入"
    run = start_run(kind, target, argv=argv, extra=extra)
    rc = 0
    try:
        with capture_run(run):
            res = fn()
            rc = 0 if res is None else int(res)
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        raise
    except BaseException:
        rc = 1
        raise
    finally:
        run.finish(rc, "完成" if rc == 0 else "失败，见 run.log")
    return rc


def cn_now() -> str:
    """统一时间戳格式：2026年12月19日 09:53:20 周六。"""
    now = datetime.now()
    week = "一二三四五六日"[now.weekday()]
    return f"{now.year}年{now.month:02d}月{now.day:02d}日 {now.strftime('%H:%M:%S')} 周{week}"


def log_run_to_changes(video, duration_s, segments, total_s, engine="MOSS", extra=""):
    """每次正式生成完成后，把运行摘要写进 Changes.txt 顶部（最新在前）。

    字段固定：视频名 + 时长 + 条数 + 总耗时 + 每分素材耗时（秒/分）。
    环境变量 SUBAUTO_CHANGES_LOG=0 可关闭（仅供单元自检）。
    """
    if os.environ.get("SUBAUTO_CHANGES_LOG", "1").strip().lower() in ("0", "false", "off"):
        return
    try:
        total_s = float(total_s or 0)
        duration_s = float(duration_s or 0)
        mins = duration_s / 60.0
        spm = total_s / mins if mins > 0 else 0.0
        stem = os.path.basename(str(video or "未知"))
        entry = (
            f"{cn_now()}\n"
            f"  [运行] 视频：{stem} | 时长：{mins:.1f} 分（{duration_s:.0f}s） | "
            f"识别：{int(segments)} 条 | 总耗时：{total_s:.1f}s（{total_s / 60.0:.1f} 分） | "
            f"每分素材耗时：{spm:.1f}s（{engine}）"
            + (f" | {extra}" if extra else "")
            + "\n"
        )
        p = ROOT / "Changes.txt"
        old = p.read_text(encoding="utf-8-sig") if p.exists() else "ChangeLog (UTF-8)\n"
        # 插到第一个时间戳条目前（文件头之后，最新在前）
        m = re.search(r"^\d{4}年\d{1,2}月\d{1,2}日 .*?周[一二三四五六日]", old, re.M)
        new = (old[:m.start()] + entry + "\n" + old[m.start():]) if m else (old.rstrip() + "\n\n" + entry)
        p.write_text(new, encoding="utf-8", newline="\n")
    except Exception as e:
        print("  [warn] 写 Changes.txt 运行记录失败：%s" % e)


if __name__ == "__main__":
    r = start_run("测试", "paths")
    print("ROOT =", ROOT)
    print("RUN  =", r.dir)
    print("WORK =", work_dir("demo"))
    print("LOG  =", r.log_path)
    r.log("hello run.log")
    r.finish(0, "自检")
    print("OK")