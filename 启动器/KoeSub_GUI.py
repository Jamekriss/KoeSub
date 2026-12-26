# -*- coding: utf-8 -*-
"""KoeSub 图形启动器（Tkinter，零外部依赖）。

所有路径都从本文件所在目录向上推导，复制整个 KoeSub 文件夹到别处也能用。
"""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

BASE = Path(__file__).resolve().parent.parent
INIT = BASE / "init"
PY = BASE / "env" / "Scripts" / "python.exe"
if not PY.exists():
    PY = Path(sys.executable)

VIDEO_EXT = {".mp4", ".mkv", ".m4v", ".avi", ".mov", ".webm", ".flv", ".wmv", ".ts", ".m2ts"}

ASR_MODES = [
    ("正片：语音识别 + 精翻（默认）", "asr"),
    ("硬字幕 / 画面 OCR：只识别不翻译", "ocr"),
    ("Galgame：OCR + ASR 融合", "galgame"),
]
ENGINES = [
    ("C2 高速：Cohere 2.0 + GalTransl", "cohere"),
    ("MOSS 精修：质量优先（含第二意见共识）", "moss"),
    ("MOSS 快速：跳过第二意见 + GalTransl 精翻", "moss_fast"),
    ("TW 旧流程：TransWithAI + 人声分离", "tw"),
]
LANGS = [
    ("简日双语", "bi"),
    ("简体中文", "s"),
    ("繁体中文", "t"),
    ("日文原文", "ja"),
    ("全部语言（分类归档）", "all"),
]
FMTS = [("SRT", "srt"), ("ASS", "ass"), ("SRT + ASS", "srt,ass")]
OCR_MODES = [("对话 / 字幕轨道（推荐）", "track"), ("整页识别（漫画 / 说明页）", "page")]
OCR_FMTS = [("ASS", "ass"), ("SRT", "srt"), ("ASS + SRT", "ass,srt")]


class KoeSubGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("KoeSub · 本地语音字幕 + 硬字幕 OCR")
        self.geometry("960x720")
        self.minsize(840, 620)
        self.configure(bg="#f5f6f8")
        self.q: queue.Queue = queue.Queue()
        self.proc: subprocess.Popen | None = None
        self._build()
        self.after(100, self._poll)

    # ---------- UI ----------
    def _build(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Title.TLabel", font=("Microsoft YaHei UI", 18, "bold"), background="#f5f6f8")
        style.configure("Sub.TLabel", font=("Microsoft YaHei UI", 10), foreground="#555555", background="#f5f6f8")
        style.configure("TFrame", background="#f5f6f8")
        style.configure("TLabelframe", background="#f5f6f8")
        style.configure("TLabelframe.Label", background="#f5f6f8", font=("Microsoft YaHei UI", 10, "bold"))

        top = ttk.Frame(self, padding=(18, 14, 18, 6))
        top.pack(fill="x")
        ttk.Label(top, text="KoeSub", style="Title.TLabel").pack(side="left")
        ttk.Label(top, text="   本地最全能的语音字幕 + 硬字幕 OCR 工作室", style="Sub.TLabel").pack(side="left", pady=(7, 0))

        target = ttk.LabelFrame(self, text=" 1. 选择视频文件或文件夹 ")
        target.pack(fill="x", padx=18, pady=6)
        self.var_target = tk.StringVar()
        row = ttk.Frame(target, padding=10)
        row.pack(fill="x")
        ttk.Entry(row, textvariable=self.var_target, font=("Microsoft YaHei UI", 10)).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="选择文件…", command=self._pick_file, width=11).pack(side="left", padx=(8, 0))
        ttk.Button(row, text="选择文件夹…", command=self._pick_dir, width=12).pack(side="left", padx=(6, 0))

        mode = ttk.LabelFrame(self, text=" 2. 处理模式 ")
        mode.pack(fill="x", padx=18, pady=6)
        mrow = ttk.Frame(mode, padding=10)
        mrow.pack(fill="x")
        self.var_mode_label = tk.StringVar(value=ASR_MODES[0][0])
        self.cb_mode = ttk.Combobox(mrow, textvariable=self.var_mode_label, values=[x[0] for x in ASR_MODES], state="readonly", font=("Microsoft YaHei UI", 10))
        self.cb_mode.pack(side="left", fill="x", expand=True)
        self.cb_mode.bind("<<ComboboxSelected>>", lambda e: self._mode_changed())

        opts = ttk.LabelFrame(self, text=" 3. 识别与输出选项 ")
        opts.pack(fill="x", padx=18, pady=6)
        g = ttk.Frame(opts, padding=10)
        g.pack(fill="x")

        ttk.Label(g, text="识别引擎").grid(row=0, column=0, sticky="w", pady=4)
        self.var_eng = tk.StringVar(value=ENGINES[1][0])
        self.cb_eng = ttk.Combobox(g, textvariable=self.var_eng, values=[x[0] for x in ENGINES], state="readonly", width=44, font=("Microsoft YaHei UI", 9))
        self.cb_eng.grid(row=0, column=1, sticky="w", padx=(8, 22), pady=4)

        ttk.Label(g, text="输出语言").grid(row=0, column=2, sticky="w", pady=4)
        self.var_lang = tk.StringVar(value=LANGS[0][0])
        self.cb_lang = ttk.Combobox(g, textvariable=self.var_lang, values=[x[0] for x in LANGS], state="readonly", width=22, font=("Microsoft YaHei UI", 9))
        self.cb_lang.grid(row=0, column=3, sticky="w", padx=(8, 0), pady=4)

        ttk.Label(g, text="输出格式").grid(row=1, column=0, sticky="w", pady=4)
        self.var_fmt = tk.StringVar(value=FMTS[2][0])
        self.cb_fmt = ttk.Combobox(g, textvariable=self.var_fmt, values=[x[0] for x in FMTS], state="readonly", width=18, font=("Microsoft YaHei UI", 9))
        self.cb_fmt.grid(row=1, column=1, sticky="w", padx=(8, 22), pady=4)

        self.var_song = tk.BooleanVar(value=False)
        self.chk_song = ttk.Checkbutton(g, text="按歌曲 / OP / ED 处理（默认否，不按文件名猜测）", variable=self.var_song)
        self.chk_song.grid(row=1, column=2, columnspan=2, sticky="w", pady=4)

        self.var_force = tk.BooleanVar(value=False)
        self.chk_force = ttk.Checkbutton(g, text="强制重跑（忽略已完成标记）", variable=self.var_force)
        self.chk_force.grid(row=2, column=1, sticky="w", padx=(8, 0), pady=4)

        self.var_ocr_mode = tk.StringVar(value=OCR_MODES[0][0])
        self.var_ocr_fmt = tk.StringVar(value=OCR_FMTS[2][0])
        self.lbl_ocr_mode = ttk.Label(g, text="字幕位置")
        self.cb_ocr_mode = ttk.Combobox(g, textvariable=self.var_ocr_mode, values=[x[0] for x in OCR_MODES], state="readonly", width=30, font=("Microsoft YaHei UI", 9))
        self.lbl_ocr_fmt = ttk.Label(g, text="OCR 格式")
        self.cb_ocr_fmt = ttk.Combobox(g, textvariable=self.var_ocr_fmt, values=[x[0] for x in OCR_FMTS], state="readonly", width=14, font=("Microsoft YaHei UI", 9))
        self.lbl_gal_backend = ttk.Label(g, text="语音引擎")
        self.var_gal_backend = tk.StringVar(value="MOSS 精修")
        self.cb_gal_backend = ttk.Combobox(g, textvariable=self.var_gal_backend, values=["MOSS 精修", "C2 高速"], state="readonly", width=14, font=("Microsoft YaHei UI", 9))

        actions = ttk.Frame(self, padding=(18, 8, 18, 4))
        actions.pack(fill="x")
        self.btn_run = ttk.Button(actions, text="开始生成字幕", command=self._run, width=18)
        self.btn_run.pack(side="left")
        self.btn_stop = ttk.Button(actions, text="停止", command=self._stop, width=8, state="disabled")
        self.btn_stop.pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="打开输出目录", command=self._open_out, width=14).pack(side="left", padx=(8, 0))
        ttk.Button(actions, text="安装资源管理器右键菜单", command=self._install_right_click, width=24).pack(side="right")
        self.var_status = tk.StringVar(value="就绪")
        ttk.Label(actions, textvariable=self.var_status).pack(side="left", padx=(12, 0))

        logf = ttk.LabelFrame(self, text=" 运行日志 ")
        logf.pack(fill="both", expand=True, padx=18, pady=(6, 14))
        self.log = scrolledtext.ScrolledText(logf, wrap="word", font=("Consolas", 9), bg="#16181d", fg="#e8e8e8", insertbackground="#ffffff")
        self.log.pack(fill="both", expand=True, padx=8, pady=8)
        self._mode_changed()

    def _mode(self) -> str:
        label = self.var_mode_label.get()
        for name, key in ASR_MODES:
            if name == label:
                return key
        return "asr"

    def _mode_changed(self):
        mode = self._mode()
        for w in (self.cb_eng, self.cb_lang, self.cb_fmt, self.chk_song):
            if mode == "asr":
                w.configure(state="readonly" if isinstance(w, ttk.Combobox) else "normal")
            elif mode == "ocr":
                if w is self.cb_fmt or w is self.cb_lang:
                    w.configure(state="disabled")
                elif w is self.cb_eng:
                    w.configure(state="disabled")
                else:
                    w.configure(state="disabled")
            else:
                if w is self.cb_eng or w is self.cb_lang or w is self.cb_fmt or w is self.chk_song:
                    w.configure(state="disabled")
                else:
                    w.configure(state="readonly")
        # 清理 OCR/Galgame 专用控件再按模式摆放
        for w in (self.lbl_ocr_mode, self.cb_ocr_mode, self.lbl_ocr_fmt, self.cb_ocr_fmt, self.lbl_gal_backend, self.cb_gal_backend):
            w.grid_remove()
        if mode == "ocr":
            self.lbl_ocr_mode.grid(row=2, column=0, sticky="w", pady=4)
            self.cb_ocr_mode.grid(row=2, column=1, sticky="w", padx=(8, 16), pady=4)
            self.lbl_ocr_fmt.grid(row=2, column=2, sticky="w", pady=4)
            self.cb_ocr_fmt.grid(row=2, column=3, sticky="w", padx=(8, 0), pady=4)
        elif mode == "galgame":
            self.lbl_gal_backend.grid(row=2, column=0, sticky="w", pady=4)
            self.cb_gal_backend.grid(row=2, column=1, sticky="w", padx=(8, 16), pady=4)

    # ---------- helpers ----------
    def _pick_file(self):
        p = filedialog.askopenfilename(title="选择视频", filetypes=[("视频文件", "*.mp4 *.mkv *.m4v *.avi *.mov *.webm *.flv *.wmv *.ts *.m2ts"), ("所有文件", "*.*")])
        if p:
            self.var_target.set(p)

    def _pick_dir(self):
        p = filedialog.askdirectory(title="选择视频所在文件夹")
        if p:
            self.var_target.set(p)

    def _append(self, text: str):
        self.log.insert("end", text)
        self.log.see("end")

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self._append(payload)
                elif kind == "done":
                    self.btn_run.configure(state="normal")
                    self.btn_stop.configure(state="disabled")
                    self.proc = None
                    self.var_status.set("完成" if payload == 0 else f"已结束（返回码 {payload}）")
                    if payload == 0:
                        self._append("\n✔ 处理完成。\n")
                    else:
                        self._append(f"\n✘ 进程结束，返回码 {payload}，请查看上方日志。\n")
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _run(self):
        target = self.var_target.get().strip().strip('"')
        if not target or not Path(target).exists():
            messagebox.showwarning("KoeSub", "请先选择存在的视频文件或文件夹。")
            return
        if self.proc is not None:
            return
        mode = self._mode()
        script = ""
        args: list[str] = []
        if mode == "asr":
            script = str(INIT / "batch_queue.py")
            eng = dict(ENGINES)[self.var_eng.get()]
            lang = dict(LANGS)[self.var_lang.get()]
            fmt = dict(FMTS)[self.var_fmt.get()]
            args = [target, "--engine", eng, "--mo", lang, "--fmt", fmt, "--same-dir", "--flat", "--par", "2", "--mt", "gal37vk", "--preset", "11", "--models", "tw"]
            args += ["--song" if self.var_song.get() else "--no-song"]
            if self.var_force.get():
                args += ["--force"]
        elif mode == "ocr":
            script = str(INIT / "flow_ocr.py")
            om = dict(OCR_MODES)[self.var_ocr_mode.get()]
            of = dict(OCR_FMTS)[self.var_ocr_fmt.get()]
            args = [target, "--no-translate", "--flat", "--fmt", of, "--mode", om]
        else:
            p = Path(target)
            if p.is_dir():
                messagebox.showwarning("KoeSub", "Galgame 融合模式一次处理一个视频文件，请选择具体视频。")
                return
            script = str(INIT / "galgame_combo.py")
            backend = "moss" if self.var_gal_backend.get().startswith("MOSS") else "cohere"
            args = [target, "--backend", backend, "--mode", "fuse", "--mt", "gal37vk", "--preset", "11"]
            if self.var_force.get():
                args += ["--fresh"]
            # 语言/格式/歌曲由 galgame_combo 默认配置决定
        if not Path(script).exists():
            messagebox.showerror("KoeSub", f"找不到脚本：{script}")
            return
        cmd = [str(PY), "-X", "utf8", script] + args
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        if "KOESUB_MODELS_DIR" not in env and (BASE / "init" / "models").exists():
            pass
        self.log.delete("1.0", "end")
        self._append("$ " + " ".join(cmd) + "\n\n")
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            self.proc = subprocess.Popen(cmd, cwd=str(BASE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, encoding="utf-8", errors="replace", bufsize=1, env=env, creationflags=flags)
        except Exception as e:
            messagebox.showerror("KoeSub", f"启动失败：{e}")
            return
        self.btn_run.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self.var_status.set("运行中…")
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()

    def _reader(self, proc):
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                self.q.put(("log", line))
            rc = proc.wait()
        except Exception as e:
            self.q.put(("log", f"[GUI] 读取日志失败：{e}\n"))
            rc = -1
        self.q.put(("done", rc))

    def _stop(self):
        if self.proc is not None:
            try:
                self.proc.terminate()
                self._append("\n[GUI] 已发送停止信号。\n")
            except Exception:
                pass

    def _open_out(self):
        target = self.var_target.get().strip().strip('"')
        if not target:
            return
        p = Path(target)
        folder = p if p.is_dir() else p.parent
        if folder.exists():
            try:
                os.startfile(str(folder))  # type: ignore[attr-defined]
            except Exception:
                pass

    def _install_right_click(self):
        ps = BASE / "scripts" / "install_right_click.ps1"
        if not ps.exists():
            messagebox.showerror("KoeSub", f"找不到安装脚本：{ps}")
            return
        cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="mbcs", errors="replace", cwd=str(BASE))
            self._append("\n[右键菜单]\n" + (r.stdout or "") + (r.stderr or "") + "\n")
        except Exception as e:
            self._append(f"\n[右键菜单] 安装失败：{e}\n")


def main():
    app = KoeSubGUI()
    app.mainloop()


if __name__ == "__main__":
    main()