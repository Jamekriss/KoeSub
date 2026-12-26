# -*- coding: utf-8 -*-
"""KoeSub 桌面萌宠：透明置顶窗口 + 帧动画状态机 + 互动（摸头 / 拎起来 / 自动散步 / 音效）。

设计要点
- 贴图来自 docs/images/petf_*.png（512 透明底全身 Q 版立绘），运行时按当前 DPI 缩放、做
  呼吸 / 眨眼 / 跑步 / 弹跳 / 摆动 / 钟摆等帧变换，再用 Windows 透明色键窗口显示。
- 全部动作在 Tk 主线程用 after() 驱动（50ms 一跳），不新开线程，退出时可靠回收。
- 状态：idle 待机 / walk 散步 / run 小跑 / work 工作 / happy 成功 / sad 失败 /
  pat 被摸头 / drag 被拎起 / fall 下落 / dizzy 头晕 / sleep 打盹。
- 对外接口：show() / hide() / destroy() / set_state() / notify(event) / set_scale() /
  set_walk_enabled() / set_sound_enabled()。
"""
from __future__ import annotations

import math
import random
import sys
import time
import tkinter as tk
from pathlib import Path

try:
    from PIL import Image, ImageTk
except Exception:  # pragma: no cover - 没有 Pillow 时禁用桌宠
    Image = None
    ImageTk = None

IS_WIN = sys.platform.startswith("win")
try:
    if IS_WIN:
        import winsound  # type: ignore
    else:
        winsound = None
except Exception:  # pragma: no cover
    winsound = None

WINDOW_KEY = "#010203"        # 透明色键（不与贴图配色冲突）
SPRITES = ("idle", "blink", "walk_a", "walk_b", "run", "happy", "sad", "work", "pat", "drag", "sleep")
SCALE_PRESETS = {"s": 132, "m": 172, "l": 224}   # 96 DPI 逻辑高度
SCALE_LABELS = {"s": "小", "m": "中", "l": "大"}
TICK_MS = 50
SLEEP_AFTER = 150.0           # 无互动多久后开始打盹（秒）

TALK = {
    "open": ["主人，我来啦～", "KoeSub 已就绪～"],
    "pat": ["嘿嘿…好舒服～", "再摸一下嘛～", "唔…好痒呀～", "最喜欢被摸头了～"],
    "pick": ["哇！放我下来～", "诶诶诶？！", "要掉下去啦！"],
    "drop": ["稳稳落地！", "站好啦～"],
    "dizzy": ["呜…头好晕…", "下次轻一点嘛…"],
    "happy": ["搞定啦！太棒了！", "成功啦～", "耶！完成！"],
    "sad": ["呜…失败了呢…", "别灰心，看看日志吧"],
    "work": ["开始认真工作啦～", "交给我吧！"],
    "dl_start": ["下载模型中，稍等哦～"],
    "dl_done": ["模型下载好啦！"],
    "dl_fail": ["下载没成功…看看日志吧"],
    "export_done": ["字幕导出完成～"],
    "preview": ["字幕出来啦，一起校对～"],
    "file": ["选好啦！可以开始了～"],
    "wake": ["唔…我醒啦！", "诶，叫我吗？"],
    "sleep": ["Zzz…"],
    "poke": ["嗯？怎么啦～", "戳我干嘛呀～"],
    "saved": ["这一句保存好啦～"],
    "walk": ["出去溜达一圈～", "走走走～"],
    "climb": ["爬上去看看～", "嘿咻、嘿咻…"],
    "jump": ["跳下去咯！", "嘿——跳！"],
}

PARTICLE_GLYPHS = {
    "heart": ["♥", "♡"],
    "sparkle": ["✦", "✧", "♪"],
    "rain": ["☁", "•", "…"],
    "note": ["♪", "♫"],
    "zzz": ["z", "Z", "Zz"],
}


class PetController:
    def __init__(self, master, roots, prefs, save_cb=None, scale_fn=None, font_fn=None,
                 theme=None, open_main=None, hide=None, quit_app=None):
        self.master = master
        self.roots = [Path(r) for r in roots]
        self.prefs = prefs
        self.save_cb = save_cb
        self.scale_fn = scale_fn or (lambda v: int(round(v)))
        self.font_fn = font_fn or (lambda size=10, bold=False: ("Microsoft YaHei UI", size, "bold") if bold else ("Microsoft YaHei UI", size))
        self.theme = theme or {}
        self.open_main = open_main
        self.hide_cb = hide
        self.quit_app = quit_app
        self.translate = None

        self.win = None
        self.canvas = None
        self._sprite_item = None
        self._alive = False
        self._after_id = None
        self._img_cache: dict = {}
        self._frame_cache: dict = {}
        self._last_frame_key = None

        self.state = "idle"
        self.busy = False
        self._state_end = None
        self._n = 0
        self._now = time.monotonic()
        self._last_interact = self._now
        self._next_walk_at = self._now + random.uniform(4, 9)
        self._blink_at = self._now + random.uniform(2.0, 4.5)
        self._blink_until = 0.0
        self._z_at = self._now
        self._ambient_at = self._now + 1.0
        self._particles: list[dict] = []
        self._bubble: tuple[str, float] | None = None
        self._dl_bubble: tuple[str, float] | None = None
        # 气泡：独立的小窗口（整窗 -alpha 实现黑色半透明，点击穿透）
        self._bubble_win = None
        self._bubble_cv = None
        self._bubble_w = 0
        self._bubble_h = 0
        self._bubble_shown = None
        self._bubble_pos = None
        # 朝向约定：贴图（walk/run）原生朝左；_facing=+1 原样朝左，-1 水平翻转朝右
        self._facing = 1
        self._walk_target = 0.0
        self._walk_target_y = 0.0
        self._walk_dir = 1
        self._walk_speed = 60.0
        self._run_mode = False
        self._jump_t = 0.0
        self._jump_dur = 0.9
        self._jump_arc = 0.0
        self._jx0 = 0.0
        self._jy0 = 0.0
        self._jy_target = 0.0
        self._press: dict | None = None
        self._drag_vx = 0.0
        self._last_drag_t = 0.0
        self._drag_origin_y = 0.0
        self._fall_vy = 0.0
        self._fall_ground = 0.0
        self._fall_dist = 0.0
        self._pat_count = 0

        self._size = self.scale_fn(SCALE_PRESETS.get(str(prefs.get("pet_scale", "m")), SCALE_PRESETS["m"]))
        self._pad_top = self.scale_fn(44)
        self._win_w = max(self.scale_fn(96), self._size)
        self._win_h = self._size + self._pad_top
        self.win_x = 0.0
        self.win_y = 0.0
        self._floor_y = 0.0

    # ------------------------------------------------------------------ assets
    def _find(self, rel: str):
        for root in self.roots:
            p = root / rel
            try:
                if p.exists():
                    return p
            except Exception:
                continue
        return None

    def _img(self, name: str):
        im = self._img_cache.get(name)
        if im is None:
            p = self._find(f"docs/images/petf_{name}.png")
            if p is None:
                return None
            try:
                im = Image.open(p).convert("RGBA")
            except Exception:
                return None
            self._img_cache[name] = im
        return im

    def _play(self, name: str):
        if not bool(self.prefs.get("pet_sound", True)):
            return
        if winsound is None:
            return
        p = self._find(f"docs/audio/pet_{name}.wav")
        if p is None:
            return
        try:
            winsound.PlaySound(str(p), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:
            pass

    # ------------------------------------------------------------------ frames
    def _specs(self, key: str):
        """返回 (贴图名, kx, ky, dx, dy, 角度, 翻转) 列表。"""
        facing = self._facing
        if key == "idle":
            return [("idle", 1.0, 1.0, 0, 0, 0.0),
                    ("idle", 1.0, 0.996, 0, 1, 0.0),
                    ("idle", 1.0, 0.992, 0, 2, 0.0),
                    ("idle", 1.0, 0.996, 0, 1, 0.0)]
        if key == "idle_blink":
            return [("blink", 1.0, 1.0, 0, 0, 0.0)]
        if key == "walk":
            return [("walk_a", 1.0, 1.0, 0, 0, 0.0),
                    ("walk_a", 1.0, 1.0, 0, -2, -1.5),
                    ("walk_b", 1.0, 1.0, 0, 0, 0.0),
                    ("walk_b", 1.0, 1.0, 0, -2, 1.5)]
        if key == "run":
            return [("run", 1.0, 1.0, 0, 0, 0.0),
                    ("run", 1.0, 1.0, 0, -3, 1.5),
                    ("run", 1.0, 1.0, 0, 0, 0.0),
                    ("run", 1.0, 1.0, 0, -3, -1.5)]
        if key == "climb":
            # 往上爬：交替抬手抬脚 + 轻微摆动
            return [("walk_a", 1.0, 1.0, 0, 0, -4.0),
                    ("walk_b", 1.0, 1.0, 0, -3, 0.0),
                    ("walk_a", 1.0, 1.0, 0, -1, 4.0),
                    ("walk_b", 1.0, 1.0, 0, -3, 0.0)]
        if key == "jump":
            # 往下跳：腾空姿态（举手）+ 轻微摇摆
            return [("happy", 1.0, 1.0, 0, 0, -3.0),
                    ("happy", 1.0, 1.0, 0, -2, 0.0),
                    ("happy", 1.0, 1.0, 0, -1, 3.0),
                    ("happy", 1.0, 1.0, 0, -2, 0.0)]
        if key == "work":
            return [("work", 1.0, 1.0, 0, 0, 0.0),
                    ("work", 1.0, 0.995, 0, 1, 0.0),
                    ("work", 1.0, 0.990, 0, 2, 0.0),
                    ("work", 1.0, 0.995, 0, 1, 0.0)]
        if key == "happy":
            out = []
            for k in range(6):
                ph = k / 6.0
                s = math.sin(math.pi * ph)
                out.append(("happy", 1.0 + 0.03 * s, 1.0 + 0.03 * s, 0, -int(round(11 * s)), 0.0))
            return out
        if key == "sad":
            return [("sad", 1.0, 0.99, 0, 2, -1.5),
                    ("sad", 1.0, 0.985, -1, 3, 0.0),
                    ("sad", 1.0, 0.99, 0, 2, 1.5),
                    ("sad", 1.0, 0.985, 1, 3, 0.0)]
        if key == "pat":
            out = []
            for k in range(6):
                a = 2 * math.pi * k / 6.0
                out.append(("pat", 1.0, 0.988, int(round(2 * math.sin(a))), 2, 3.0 * math.sin(a)))
            return out
        if key == "drag":
            return [("drag", 1.0, 1.0, 0, 0, -6.0),
                    ("drag", 1.0, 1.0, 0, 0, -3.0),
                    ("drag", 1.0, 1.0, 0, 0, 0.0),
                    ("drag", 1.0, 1.0, 0, 0, 3.0),
                    ("drag", 1.0, 1.0, 0, 0, 6.0)]
        if key == "dizzy":
            return [("drag", 1.0, 0.98, -3, 2, -8.0),
                    ("drag", 1.0, 0.98, 3, 2, 8.0),
                    ("drag", 1.0, 0.98, -2, 1, -5.0),
                    ("drag", 1.0, 0.98, 2, 1, 5.0)]
        if key == "fall":
            return [("drag", 1.0, 1.0, 0, 0, -4.0),
                    ("drag", 1.0, 1.0, 0, 0, 4.0)]
        if key == "sleep":
            return [("sleep", 1.0, 1.0, 0, 0, 0.0),
                    ("sleep", 1.0, 0.993, 0, 1, 0.0),
                    ("sleep", 1.0, 0.986, 0, 2, 0.0),
                    ("sleep", 1.0, 0.993, 0, 1, 0.0)]
        return [("idle", 1.0, 1.0, 0, 0, 0.0)]

    def _render(self, sprite: str, kx: float, ky: float, dx: int, dy: int, ang: float, flip: int = 1):
        base = self._img(sprite)
        if base is None or Image is None:
            return None
        size = self._size
        w0 = max(1, int(round(size * base.width / max(1, base.height))))
        im = base.resize((w0, size), Image.LANCZOS)
        if flip < 0:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        nw, nh = max(1, int(round(im.width * kx))), max(1, int(round(im.height * ky)))
        if (nw, nh) != im.size:
            im = im.resize((nw, nh), Image.LANCZOS)
        if abs(ang) > 0.01:
            im = im.rotate(ang, resample=Image.BICUBIC, expand=False)
        canvas = Image.new("RGBA", (self._win_w, self._win_h), (0, 0, 0, 0))
        px = (self._win_w - im.width) // 2 + dx
        py = self._win_h - max(2, self.scale_fn(4)) - im.height + dy
        canvas.paste(im, (px, py), im)
        # 透明色键窗口需要二值 alpha，避免半透明边缘在 Tk 里和色键混色发脏
        r, g, b, a = canvas.split()
        a = a.point(lambda v: 255 if v >= 112 else 0)
        canvas = Image.merge("RGBA", (r, g, b, a))
        try:
            return ImageTk.PhotoImage(canvas, master=self.win)
        except Exception:
            return ImageTk.PhotoImage(canvas)

    def _get_frames(self, key: str):
        facing = self._facing if key in ("walk", "run", "climb") else 1
        ck = (key, facing, self._size)
        frames = self._frame_cache.get(ck)
        if frames is not None:
            return frames
        frames = []
        for sprite, kx, ky, dx, dy, ang in self._specs(key):
            ph = self._render(sprite, kx, ky, dx, dy, ang, facing)
            if ph is not None:
                frames.append(ph)
        if len(self._frame_cache) > 60:
            self._frame_cache.clear()
        self._frame_cache[ck] = frames
        return frames

    # ------------------------------------------------------------------ window
    def _clamp_to_screen(self, x: float, y: float):
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        x = max(0.0, min(float(max(0, sw - self._win_w)), x))
        y = max(0.0, min(float(max(0, sh - self._win_h)), y))
        return x, y

    def _make_window(self):
        self.win = tk.Toplevel(self.master)
        self.win.withdraw()
        self.win.overrideredirect(True)
        try:
            self.win.attributes("-topmost", True)
        except Exception:
            pass
        try:
            self.win.wm_attributes("-transparentcolor", WINDOW_KEY)
        except Exception:
            pass
        self.win.configure(bg=WINDOW_KEY)
        cv = tk.Canvas(self.win, width=self._win_w, height=self._win_h, bg=WINDOW_KEY,
                       highlightthickness=0, bd=0, cursor="hand2")
        cv.pack()
        self.canvas = cv
        self._sprite_item = cv.create_image(0, 0, anchor="nw")
        cv.bind("<ButtonPress-1>", self._on_press)
        cv.bind("<B1-Motion>", self._on_motion)
        cv.bind("<ButtonRelease-1>", self._on_release)
        cv.bind("<Double-Button-1>", lambda e: self._open_main())
        cv.bind("<Button-3>", self._on_menu)
        cv.bind("<Enter>", lambda e: self._touch())
        try:
            cv.bind("<MouseWheel>", lambda e: self._on_wheel(e))
        except Exception:
            pass

        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        px, py = self.prefs.get("pet_x"), self.prefs.get("pet_y")
        if px is None or py is None:
            x = sw - self._win_w - self.scale_fn(26)
            y = sh - self._win_h - self.scale_fn(76)
        else:
            try:
                x, y = float(px), float(py)
            except Exception:
                x = sw - self._win_w - self.scale_fn(26)
                y = sh - self._win_h - self.scale_fn(76)
        x, y = self._clamp_to_screen(x, y)
        self.win_x, self.win_y = x, y
        self._floor_y = y
        self.win.geometry(f"{self._win_w}x{self._win_h}+{int(x)}+{int(y)}")
        self._last_frame_key = None
        self._apply_frame(force=True)
        self.win.deiconify()
        self.win.lift()

    def _apply_geometry(self):
        if self.win is None:
            return
        try:
            self.win.geometry(f"+{int(round(self.win_x))}+{int(round(self.win_y))}")
        except Exception:
            pass
        self._place_bubble()

    # ---------------------------------------------------------------- bubble
    def _make_bubble_window(self):
        try:
            b = tk.Toplevel(self.master)
            b.withdraw()
            b.overrideredirect(True)
            try:
                b.attributes("-topmost", True)
            except Exception:
                pass
            try:
                b.attributes("-alpha", 0.86)
            except Exception:
                pass
            try:
                b.wm_attributes("-transparentcolor", WINDOW_KEY)
            except Exception:
                pass
            b.configure(bg=WINDOW_KEY)
            cv = tk.Canvas(b, width=10, height=10, bg=WINDOW_KEY, highlightthickness=0, bd=0)
            cv.pack()
            self._bubble_win = b
            self._bubble_cv = cv
            self._bubble_shown = None
            self._bubble_pos = None
            self._make_click_through(b)
        except Exception:
            self._bubble_win = None
            self._bubble_cv = None

    def _make_click_through(self, win):
        """让气泡窗口不接收鼠标（点击穿透到桌宠/桌面）。

        注意：只能加 WS_EX_TRANSPARENT / NOACTIVATE / TOOLWINDOW，**不能**加 WS_EX_LAYERED ——
        给子窗口叠加 LAYERED 却不设分层属性会让窗口直接不可见（Tk 已在外层 wrapper 上设好分层）。
        """
        if not IS_WIN:
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            GWL_EXSTYLE = -20
            add = 0x00000020 | 0x08000000 | 0x00000080   # WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            hwnd = win.winfo_id()
            targets = [hwnd]
            par = u.GetParent(hwnd)
            if par:
                targets.append(par)
            for h in targets:
                style = u.GetWindowLongW(h, GWL_EXSTYLE)
                u.SetWindowLongW(h, GWL_EXSTYLE, style | add)
        except Exception:
            pass

    def _render_bubble(self, text: str):
        cv = self._bubble_cv
        if cv is None:
            return
        S = self.scale_fn
        try:
            cv.delete("all")
            font = self.font_fn(12, True)
            tid = cv.create_text(0, 0, text=text, fill="#ffffff", font=font, anchor="nw", justify="center")
            bx1, by1, bx2, by2 = cv.bbox(tid)
            tw, th = max(1, bx2 - bx1), max(1, by2 - by1)
            pad_x, pad_y = S(14), S(8)
            tail = S(7)
            bw, bh = int(tw + pad_x * 2), int(th + pad_y * 2)
            m = 2
            ww, wh = bw + m * 2, bh + tail + m * 2
            cv.configure(width=ww, height=wh)
            cv.coords(tid, m + pad_x - bx1, m + pad_y - by1)
            r = min(bh / 2.0, float(S(12)))
            x0, y0, x1, y1 = m, m, m + bw, m + bh
            pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
                   x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
            cv.create_polygon(pts, smooth=True, splinesteps=12, fill="#12151b", outline="#39414f",
                              width=max(1, S(1)), tags="bg")
            cx = x0 + bw / 2.0
            cv.create_polygon(cx - S(6), y1 - 1, cx + S(6), y1 - 1, cx, y1 + tail + 1, fill="#12151b",
                              outline="#12151b", tags="bg")
            cv.tag_raise(tid)
            self._bubble_w, self._bubble_h = ww, wh
            self._bubble_pos = None
        except Exception:
            pass

    def _place_bubble(self):
        b = self._bubble_win
        if b is None or self.win is None or self._bubble_w <= 0:
            return
        try:
            sw = self.master.winfo_screenwidth()
            sh = self.master.winfo_screenheight()
            x = self.win_x + (self._win_w - self._bubble_w) / 2.0
            x = max(2.0, min(float(sw - self._bubble_w - 2), x))
            y = self.win_y - self._bubble_h - self.scale_fn(2)
            if y < 2:
                y = min(float(sh - self._bubble_h - 2), self.win_y + self._win_h + self.scale_fn(2))
            pos = (int(round(x)), int(round(y)))
            if pos != self._bubble_pos:
                self._bubble_pos = pos
                b.geometry(f"+{pos[0]}+{pos[1]}")
                if not b.winfo_viewable():
                    b.deiconify()
                try:
                    b.tkraise()
                except Exception:
                    pass
        except Exception:
            pass

    def _update_bubble(self, now: float):
        if self._dl_bubble is not None and now >= self._dl_bubble[1]:
            self._dl_bubble = None
        if self._bubble is not None:
            text, until = self._bubble
            if now >= until:
                self._bubble = None
        cur = self._dl_bubble or self._bubble  # 下载进度气泡优先，且不会被走路/普通气泡顶掉
        if cur is None:
            self._bubble_shown = None
            if self._bubble_win is not None:
                try:
                    self._bubble_win.withdraw()
                except Exception:
                    pass
                self._bubble_pos = None
            return
        text = cur[0]
        if self._bubble_win is None or not self._bubble_win.winfo_exists():
            self._make_bubble_window()
        if self._bubble_cv is None:
            return
        if self._bubble_shown != text:
            self._bubble_shown = text
            self._render_bubble(text)
        self._place_bubble()

    def set_download_status(self, text: str | None, seconds: float = 14.0):
        """下载进度气泡（多行）：由主界面不定时刷新为最新进度；text 为空则清除。
        独立于普通气泡存放，桌宠走动/做表情时不会被清掉，到期自动消失。"""
        if not text:
            self._dl_bubble = None
            return
        self._dl_bubble = (self._tr(str(text)), time.monotonic() + max(1.0, seconds))
        self._bubble_shown = None  # 强制重绘（下一帧 _update_bubble 会渲染）

    def show(self):
        if Image is None or ImageTk is None:
            return
        if self.win is not None:
            try:
                if self.win.winfo_exists():
                    self.win.deiconify()
                    self.win.lift()
                    if not self._alive:
                        self._alive = True
                        self._after_id = self.master.after(TICK_MS, self._tick)
                    return
            except Exception:
                pass
        try:
            self._make_window()
        except Exception:
            self.win = None
            return
        self._alive = True
        self._last_interact = time.monotonic()
        self._next_walk_at = time.monotonic() + random.uniform(5, 10)
        if self._after_id is None:
            self._after_id = self.master.after(TICK_MS, self._tick)
        self._say(random.choice(TALK["open"]), 2.0)

    def hide(self):
        self.destroy()

    def destroy(self):
        self._alive = False
        if self._after_id is not None:
            try:
                self.master.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:
                pass
        if self._bubble_win is not None:
            try:
                self._bubble_win.destroy()
            except Exception:
                pass
        self.win = None
        self._bubble_win = None
        self._bubble_cv = None
        self._bubble_shown = None
        self._bubble_pos = None
        self.canvas = None
        self._sprite_item = None
        self._frame_cache.clear()
        self._particles.clear()
        self._bubble = None
        self._dl_bubble = None

    # ------------------------------------------------------------------ state machine
    def _enter(self, state: str):
        self.state = state
        self._state_end = None

    def _touch(self, silent: bool = False):
        self._last_interact = time.monotonic()
        if self.state == "sleep":
            self._enter("idle")
            if not silent:
                self._play("wake")
                self._say(random.choice(TALK["wake"]), 1.4)
                self._spawn("sparkle", 3)

    def _tr(self, text: str) -> str:
        if callable(self.translate):
            try:
                return self.translate(text)
            except Exception:
                pass
        return text

    def set_translate(self, fn):
        """主界面语言切换时注入翻译函数（例如 koesub_i18n.tr）。"""
        self.translate = fn
        self._bubble_shown = None  # 强制下条气泡按新语言重绘

    def _say(self, text: str, seconds: float = 1.8):
        self._bubble = (self._tr(str(text)), time.monotonic() + max(0.4, seconds))

    def _spawn(self, kind: str, count: int = 4):
        glyphs = PARTICLE_GLYPHS.get(kind, ["✦"])
        colors = {
            "heart": ["#ff6b8a", "#ff8fab", "#ff4d79"],
            "sparkle": ["#ffd166", "#ffe08a", "#ffb703", "#8ecae6"],
            "rain": ["#8fa3b8", "#7f93a8", "#9fb2c6"],
            "note": ["#ffd166", "#9ad7ff"],
            "zzz": ["#a9c1dc", "#8fb3d9"],
        }.get(kind, ["#ffd166"])
        cx = self._win_w / 2 + random.uniform(-0.22, 0.22) * self._size
        base_y = self._pad_top + self.scale_fn(8)
        for _ in range(count):
            self._particles.append({
                "glyph": random.choice(glyphs),
                "x": cx + random.uniform(-0.10, 0.10) * self._size,
                "y": base_y + random.uniform(-2, 10),
                "vx": random.uniform(-0.5, 0.5) * self.scale_fn(1),
                "vy": random.uniform(1.1, 2.1) * self.scale_fn(1),
                "life": random.randint(14, 22),
                "max": 22,
                "color": random.choice(colors),
                "size": random.choice((9, 10, 11, 12)),
            })
        if len(self._particles) > 28:
            self._particles = self._particles[-28:]

    def _spawn_one(self, kind: str, **kw):
        self._spawn(kind, 1)
        if kw:
            self._particles[-1].update(kw)

    def _update_particles(self):
        out = []
        for p in self._particles:
            p["x"] += p["vx"]
            p["y"] -= p["vy"]
            p["life"] -= 1
            if p["life"] > 0 and p["y"] > -8:
                out.append(p)
        self._particles = out

    def set_state(self, state: str, reset_after: float = 0, force: bool = False, say: str | None = None):
        """供主界面调用：work / happy / sad / idle / sleep / pat。"""
        now = time.monotonic()
        self._touch(silent=True)
        if state not in ("idle", "happy", "sad", "work", "sleep", "pat"):
            state = "idle"
        if state == "work":
            if self.busy and self.state == "work" and not force:
                return
            self.busy = True
            self._enter("work")
            self._play("work")
            self._say(say or random.choice(TALK["work"]), 1.8)
            self._spawn("note", 2)
            return
        if state in ("happy", "sad"):
            self.busy = False
            self._enter(state)
            self._state_end = now + (reset_after if reset_after > 0 else (9.0 if state == "happy" else 11.0))
            self._play(state)
            self._say(say or random.choice(TALK[state]), 2.2)
            if state == "happy":
                self._spawn("sparkle", 7)
            else:
                self._spawn("rain", 5)
            return
        if state == "pat":
            self._do_pat()
            return
        if state == "sleep":
            self._enter("sleep")
            self._say(random.choice(TALK["sleep"]), 1.6)
            return
        # idle
        self.busy = False
        if self.state != "idle":
            self._enter("idle")
        self._next_walk_at = now + random.uniform(4, 9)

    def notify(self, event: str):
        """操作事件 → 表情 / 音效 / 气泡。"""
        if event == "run_start":
            self.set_state("work")
        elif event == "run_done":
            self.set_state("happy", reset_after=9)
        elif event == "run_fail":
            self.set_state("sad", reset_after=11)
        elif event == "dl_start":
            self.set_state("work", say=random.choice(TALK["dl_start"]))
        elif event == "dl_done":
            self.set_state("happy", say=random.choice(TALK["dl_done"]))
        elif event == "dl_fail":
            self.set_state("sad", say=random.choice(TALK["dl_fail"]))
        elif event == "export_done":
            self.set_state("happy", say=random.choice(TALK["export_done"]))
        elif event == "preview":
            self._touch()
            self._play("notice")
            self._say(random.choice(TALK["preview"]), 2.0)
            self._spawn("sparkle", 3)
        elif event == "file_ready":
            self._touch()
            self._play("notice")
            self._say(random.choice(TALK["file"]), 1.6)
        elif event == "saved":
            self._touch()
            self._play("notice")
            self._say(random.choice(TALK["saved"]), 1.3)
        elif event == "idle":
            self.set_state("idle")

    # ------------------------------------------------------------------ interactions
    def _do_pat(self):
        now = time.monotonic()
        self._touch(silent=True)
        self._enter("pat")
        self._state_end = now + 2.4
        self._play("pat")
        self._say(random.choice(TALK["pat"]), 1.7)
        self._spawn("heart", 5)
        self._pat_count += 1

    def _on_press(self, ev):
        self._touch()
        x, y = self._win_xy()
        self._press = {"t": time.monotonic(), "x": ev.x_root, "y": ev.y_root, "wx": x, "wy": y}

    def _on_motion(self, ev):
        p = self._press
        if p is None:
            return
        dx, dy = ev.x_root - p["x"], ev.y_root - p["y"]
        if self.state != "drag" and (abs(dx) > self.scale_fn(6) or abs(dy) > self.scale_fn(6)):
            self._begin_drag()
        if self.state == "drag":
            now = time.monotonic()
            dt = max(0.001, now - self._last_drag_t)
            prev_x = self.win_x
            sw = self.master.winfo_screenwidth()
            sh = self.master.winfo_screenheight()
            nx = p["wx"] + dx
            ny = p["wy"] + dy
            # 允许少量出屏，避免拖出边界后窗口找不回来
            nx = max(-self._win_w * 0.35, min(sw - self._win_w * 0.65, nx))
            ny = max(-self._win_h * 0.15, min(sh - self._win_h * 0.45, ny))
            self.win_x, self.win_y = float(nx), float(ny)
            inst_v = (self.win_x - prev_x) / dt
            self._drag_vx = 0.65 * self._drag_vx + 0.35 * inst_v
            self._last_drag_t = now
            self._apply_geometry()

    def _begin_drag(self):
        self._touch(silent=True)
        self._drag_origin_y = self._floor_y
        self._drag_vx = 0.0
        self._last_drag_t = time.monotonic()
        self._enter("drag")
        self._play("pick")
        self._say(random.choice(TALK["pick"]), 1.8)
        self._spawn("sparkle", 2)

    def _on_release(self, ev):
        p = self._press
        self._press = None
        if self.state == "drag":
            self._end_drag()
            return
        if p is None:
            return
        moved = abs(ev.x_root - p["x"]) + abs(ev.y_root - p["y"])
        if moved > self.scale_fn(8):
            return
        # 单击：头部区域 = 摸头，其他位置 = 轻戳
        try:
            ry = ev.y_root - int(self.win_y)
        except Exception:
            ry = 0
        head_bottom = self._pad_top + self._size * 0.52
        if ry <= head_bottom:
            self._do_pat()
        else:
            self._touch()
            self._play("notice")
            self._say(random.choice(TALK["poke"]), 1.2)
            self._spawn("heart", 2)
            self._n = 0

    def _end_drag(self):
        sh = self.master.winfo_screenheight()
        sw = self.master.winfo_screenwidth()
        self.win_x, self.win_y = self._clamp_to_screen(self.win_x, self.win_y)
        self._floor_y = max(self._drag_origin_y, self.win_y)
        self._floor_y = min(self._floor_y, float(max(0, sh - self._win_h)))
        self._fall_ground = self._floor_y
        self._fall_dist = max(0.0, self._fall_ground - self.win_y)
        self._apply_geometry()
        if self._fall_dist > self.scale_fn(6):
            self._fall_vy = max(0.0, self._drag_vx * 0.15)
            self._enter("fall")
        else:
            self._land()

    def _land(self):
        now = time.monotonic()
        self.win_y = self._floor_y
        self._apply_geometry()
        self._save_pos()
        self._play("drop")
        if self._fall_dist > self.scale_fn(190):
            self._enter("dizzy")
            self._state_end = now + 1.6
            self._say(random.choice(TALK["dizzy"]), 1.6)
            self._spawn("rain", 3)
        else:
            brief = 0.9
            self._enter("happy")
            self._state_end = now + brief
            self._say(random.choice(TALK["drop"]), 1.2)
            self._spawn("sparkle", 2)
        self._fall_dist = 0.0
        self._next_walk_at = now + random.uniform(5, 10)

    def _on_wheel(self, ev):
        # 滚轮快速切大小（上滚变大、下滚变小）
        order = ["s", "m", "l"]
        cur = str(self.prefs.get("pet_scale", "m"))
        if cur not in order:
            cur = "m"
        i = order.index(cur)
        i = max(0, min(len(order) - 1, i + (1 if ev.delta > 0 else -1)))
        if order[i] != cur:
            self.set_scale(order[i])

    def _on_menu(self, ev):
        self._touch()
        if self.win is None:
            return
        bg = self.theme.get("card") or "#22262c"
        fg = self.theme.get("text") or "#e8e8e8"
        accent = self.theme.get("accent") or "#c9a227"
        m = tk.Menu(self.win, tearoff=0, bg=bg, fg=fg, activebackground=accent,
                    activeforeground="#ffffff", relief="flat", bd=0)
        m.add_command(label=self._tr("打开 KoeSub"), command=self._open_main)
        m.add_separator()
        m.add_command(label=self._tr("摸摸头"), command=self._do_pat)
        emo = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
        emo.add_command(label=self._tr("待机"), command=lambda: self.set_state("idle", force=True))
        emo.add_command(label=self._tr("开心"), command=lambda: self.set_state("happy", reset_after=6, force=True))
        emo.add_command(label=self._tr("丧气"), command=lambda: self.set_state("sad", reset_after=6, force=True))
        emo.add_command(label=self._tr("工作中"), command=lambda: self.set_state("work", force=True))
        emo.add_command(label=self._tr("打盹"), command=lambda: self.set_state("sleep", force=True))
        m.add_cascade(label=self._tr("表情"), menu=emo)
        m.add_separator()
        v_walk = tk.BooleanVar(value=bool(self.prefs.get("pet_walk", True)))
        v_sound = tk.BooleanVar(value=bool(self.prefs.get("pet_sound", True)))
        m.add_checkbutton(label=self._tr("自动走动 / 打盹"), variable=v_walk,
                          command=lambda: self.set_walk_enabled(bool(v_walk.get())))
        m.add_checkbutton(label=self._tr("互动音效"), variable=v_sound,
                          command=lambda: self.set_sound_enabled(bool(v_sound.get())))
        size_menu = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
        for k in ("s", "m", "l"):
            mark = "● " if str(self.prefs.get("pet_scale", "m")) == k else "　"
            size_menu.add_command(label=f"{mark}{self._tr(SCALE_LABELS[k])}", command=lambda key=k: self.set_scale(key))
        m.add_cascade(label=self._tr("大小"), menu=size_menu)
        m.add_separator()
        m.add_command(label=self._tr("隐藏桌面萌宠"), command=self._hide)
        m.add_command(label=self._tr("退出 KoeSub"), command=self._quit)
        try:
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            try:
                m.grab_release()
            except Exception:
                pass

    def _open_main(self):
        if callable(self.open_main):
            try:
                self.open_main()
            except Exception:
                pass

    def _hide(self):
        if callable(self.hide_cb):
            try:
                self.hide_cb()
                return
            except Exception:
                pass
        self.destroy()

    def _quit(self):
        if callable(self.quit_app):
            try:
                self.quit_app()
            except Exception:
                pass

    # ------------------------------------------------------------------ prefs
    def _save_pos(self):
        self.prefs["pet_x"] = int(round(self.win_x))
        self.prefs["pet_y"] = int(round(self.win_y))
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass

    def set_scale(self, key: str):
        if key not in SCALE_PRESETS:
            return
        self.prefs["pet_scale"] = key
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass
        new_size = self.scale_fn(SCALE_PRESETS[key])
        if new_size == self._size:
            return
        old_w, old_h = self._win_w, self._win_h
        old_x, old_y = self.win_x, self.win_y
        self._size = new_size
        self._pad_top = self.scale_fn(44)
        self._win_w = max(self.scale_fn(96), self._size)
        self._win_h = self._size + self._pad_top
        self._frame_cache.clear()
        self._last_frame_key = None
        self.win_x = old_x + (old_w - self._win_w) / 2.0
        self.win_y = old_y + (old_h - self._win_h)
        self.win_x, self.win_y = self._clamp_to_screen(self.win_x, self.win_y)
        self._floor_y = self._clamp_to_screen(0, self._floor_y)[1]
        if self.win is not None:
            try:
                self.canvas.configure(width=self._win_w, height=self._win_h)
                self.win.geometry(f"{self._win_w}x{self._win_h}+{int(self.win_x)}+{int(self.win_y)}")
            except Exception:
                pass
        self._apply_frame(force=True)

    def set_walk_enabled(self, enabled: bool):
        self.prefs["pet_walk"] = bool(enabled)
        if not enabled and self.state in ("walk", "run", "climb", "jump"):
            self._enter("idle")
        if enabled:
            self._next_walk_at = time.monotonic() + random.uniform(3, 6)
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass

    def set_sound_enabled(self, enabled: bool):
        self.prefs["pet_sound"] = bool(enabled)
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass
        if enabled:
            self._play("notice")

    # ------------------------------------------------------------------ tick
    def _tick(self):
        self._after_id = None
        if not self._alive:
            return
        try:
            self._tick_impl()
        except Exception:
            pass
        if self._alive:
            try:
                self._after_id = self.master.after(TICK_MS, self._tick)
            except Exception:
                self._alive = False

    def _win_xy(self):
        return self.win_x, self.win_y

    def _start_walk(self, mode: str | None = None, target_x: float | None = None, target_y: float | None = None):
        """随机挑一个屏幕上的目标点走过去：横向=走/跑，往上=爬，往下=跳。"""
        sc = self.scale_fn
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        lo_x, hi_x = float(sc(12)), float(max(sc(12), sw - self._win_w - sc(12)))
        lo_y, hi_y = float(sc(4)), float(max(sc(4), sh - self._win_h - sc(48)))
        cur_x, cur_y = self.win_x, self.win_y

        # 目标点：多数时候横向散步，约 30% 会换高度（上方=爬，下方=跳）
        kind = mode if mode in ("walk", "run", "climb", "jump") else None
        if kind is None and random.random() < 0.30:
            kind = "climb" if random.random() < 0.5 else "jump"
        if kind in ("climb", "jump"):
            tx, ty = self._pick_vertical_target(kind, cur_x, cur_y, sc, lo_x, hi_x, lo_y, hi_y)
            if target_x is not None:
                tx = max(lo_x, min(hi_x, float(target_x)))
            if target_y is not None:
                ty = max(lo_y, min(hi_y, float(target_y)))
        else:
            tx, ty = None, cur_y

        if kind == "jump":
            self._walk_target = tx
            self._walk_target_y = ty
            self._walk_dir = 1 if tx > cur_x else -1
            self._facing = -self._walk_dir if abs(tx - cur_x) > sc(10) else 1
            self._jx0, self._jy0, self._jy_target = cur_x, cur_y, ty
            dist = max(1.0, ty - cur_y)
            self._jump_dur = max(0.55, min(1.45, 0.45 + dist / (520.0 * max(1, sc(1)))))
            self._jump_arc = min(sc(70), sc(28) + dist * 0.22)
            self._jump_t = 0.0
            self._enter("jump")
            self._bubble = None
            if random.random() < 0.35 or mode:
                self._say(random.choice(TALK["jump"]), 1.4)
            return
        if kind == "climb":
            self._walk_target = tx
            self._walk_target_y = ty
            self._walk_dir = 1 if tx > cur_x else -1
            self._facing = -self._walk_dir if abs(tx - cur_x) > sc(16) else 1
            self._run_mode = False
            self._walk_speed = random.uniform(46, 72) * sc(1)
            self._enter("climb")
            self._bubble = None
            if random.random() < 0.4 or mode:
                self._say(random.choice(TALK["climb"]), 1.4)
            return
        tx = self._pick_x(cur_x, sc, lo_x, hi_x)
        ty = cur_y
        if target_x is not None:
            tx = max(lo_x, min(hi_x, float(target_x)))
        if target_y is not None:
            ty = max(lo_y, min(hi_y, float(target_y)))
        self._walk_target = tx
        self._walk_target_y = ty
        self._walk_dir = 1 if tx >= cur_x else -1
        self._facing = -self._walk_dir
        self._run_mode = (kind == "run") or (mode is None and random.random() < 0.22)
        if self._run_mode:
            self._walk_speed = random.uniform(170, 215) * sc(1)
        else:
            self._walk_speed = random.uniform(52, 86) * sc(1)
        self._enter("run" if self._run_mode else "walk")
        self._bubble = None
        if random.random() < 0.35 or mode:
            self._say(random.choice(TALK["walk"]), 1.4)

    @staticmethod
    def _pick_x(cur_x, sc, lo_x, hi_x):
        tx = cur_x
        for _ in range(10):
            tx = random.uniform(lo_x, hi_x)
            if abs(tx - cur_x) > sc(130):
                break
        return tx

    @staticmethod
    def _pick_vertical_target(kind, cur_x, cur_y, sc, lo_x, hi_x, lo_y, hi_y):
        """往上爬：目标在当前位置上方；往下跳：目标在当前位置下方。"""
        gap = sc(110)
        if kind == "climb":
            hi = cur_y - gap
            if hi <= lo_y:
                return cur_x, lo_y
            ty = random.uniform(lo_y, hi)
        else:
            lo = cur_y + gap
            if lo >= hi_y:
                return cur_x, hi_y
            ty = random.uniform(lo, hi_y)
        drift = random.uniform(-1.0, 1.0) * sc(150)
        tx = max(lo_x, min(hi_x, cur_x + drift))
        return tx, ty

    def _finish_move(self):
        x, y = self._clamp_to_screen(self._walk_target, self._walk_target_y)
        self.win_x, self.win_y = x, y
        self._apply_geometry()
        self._floor_y = self.win_y
        self._save_pos()
        self._enter("idle")
        self._next_walk_at = time.monotonic() + random.uniform(4.5, 11.0)

    def _advance_walk(self):
        dt = TICK_MS / 1000.0
        if self.state == "jump":
            self._jump_t += dt
            t = min(1.0, self._jump_t / max(0.05, self._jump_dur))
            x = self._jx0 + (self._walk_target - self._jx0) * t
            y = self._jy0 + (self._jy_target - self._jy0) * t - self._jump_arc * math.sin(math.pi * t)
            x, y = self._clamp_to_screen(x, y)
            self.win_x, self.win_y = x, y
            self._apply_geometry()
            if t >= 1.0:
                self.win_x, self.win_y = self._clamp_to_screen(self._walk_target, self._jy_target)
                self._apply_geometry()
                self._floor_y = self.win_y
                self._save_pos()
                self._play("drop")
                self._spawn("sparkle", 4)
                self._enter("idle")
                self._next_walk_at = time.monotonic() + random.uniform(4.5, 11.0)
            return
        dx = self._walk_target - self.win_x
        dy = self._walk_target_y - self.win_y
        dist = math.hypot(dx, dy)
        step = self._walk_speed * dt
        if dist <= max(0.5, step):
            self._finish_move()
            return
        self.win_x += dx / dist * step
        self.win_y += dy / dist * step
        self.win_x, self.win_y = self._clamp_to_screen(self.win_x, self.win_y)
        self._apply_geometry()

    def _advance_fall(self):
        dt = TICK_MS / 1000.0
        self._fall_vy += 2500.0 * self.scale_fn(1) * dt
        self.win_y += self._fall_vy * dt
        if self.win_y >= self._fall_ground:
            self.win_y = self._fall_ground
            self._land()
        else:
            self._apply_geometry()

    def _tick_impl(self):
        now = time.monotonic()
        self._now = now
        self._n += 1
        st = self.state

        # 临时表情到点→回到工作或待机
        if self._state_end is not None and now >= self._state_end:
            self._state_end = None
            self._enter("work" if self.busy else "idle")
            st = self.state
            if st == "idle":
                self._next_walk_at = now + random.uniform(3, 8)

        # 久无互动 → 打盹
        if (st == "idle" and not self.busy and self.state not in ("drag", "fall")
                and bool(self.prefs.get("pet_walk", True)) and (now - self._last_interact) > SLEEP_AFTER):
            self._enter("sleep")
            self._say(random.choice(TALK["sleep"]), 1.6)
            st = self.state

        # 待机久了 → 自己出去溜达
        if (st == "idle" and not self.busy and bool(self.prefs.get("pet_walk", True))
                and now >= self._next_walk_at):
            self._start_walk()
            st = self.state
        elif st in ("walk", "run", "climb", "jump"):
            self._advance_walk()
            st = self.state
        elif st == "fall":
            self._advance_fall()
            st = self.state

        # 眨眼
        if st == "idle" and now >= self._blink_at:
            self._blink_until = now + 0.14
            self._blink_at = now + random.uniform(2.4, 6.0)

        # 打盹 Zzz
        if st == "sleep" and now >= self._z_at:
            self._z_at = now + 0.95
            self._spawn("zzz", 1)
            if self._particles:
                self._particles[-1].update({"x": self._win_w / 2 + random.uniform(0.05, 0.25) * self._size,
                                            "y": self._pad_top + 4, "vx": self.scale_fn(0.5) * (0.4 if random.random() < 0.5 else 0.8),
                                            "vy": 0.55 * self.scale_fn(1), "life": 26, "size": random.choice((10, 12, 14))})

        # 工作 / 摸头 / 开心 的环境粒子
        if st in ("work", "pat", "happy") and now >= self._ambient_at:
            self._ambient_at = now + (1.5 if st == "work" else 0.75)
            if st == "work":
                self._spawn("note", 1)
                if self._particles:
                    self._particles[-1].update({"x": self._win_w / 2 + random.uniform(0.15, 0.35) * self._size,
                                                "y": self._pad_top + self.scale_fn(6), "vy": 0.7 * self.scale_fn(1),
                                                "life": 20, "size": 10})
            elif st == "pat":
                self._spawn("heart", 1)
            else:
                self._spawn("sparkle", 1)

        self._update_particles()
        self._apply_frame()

    def _apply_frame(self, force: bool = False):
        if self.canvas is None:
            return
        now = self._now
        st = self.state
        n = self._n
        if st == "idle":
            key = "idle_blink" if now < self._blink_until else "idle"
            frames = self._get_frames(key)
            idx = 0 if key == "idle_blink" else (n // 5) % 4
        elif st == "walk":
            frames = self._get_frames("walk")
            idx = (n // 3) % 4
        elif st == "run":
            frames = self._get_frames("run")
            idx = (n // 2) % 4
        elif st == "climb":
            frames = self._get_frames("climb")
            idx = (n // 3) % 4
        elif st == "jump":
            frames = self._get_frames("jump")
            idx = (n // 2) % 4
        elif st == "work":
            frames = self._get_frames("work")
            idx = (n // 5) % 4
        elif st == "happy":
            frames = self._get_frames("happy")
            idx = (n // 2) % 6
        elif st == "sad":
            frames = self._get_frames("sad")
            idx = (n // 4) % 4
        elif st == "pat":
            frames = self._get_frames("pat")
            idx = (n // 3) % 6
        elif st == "drag":
            frames = self._get_frames("drag")
            idx = (n // 2) % 5
        elif st == "dizzy":
            frames = self._get_frames("dizzy")
            idx = (n // 3) % 4
        elif st == "fall":
            frames = self._get_frames("fall")
            idx = (n // 2) % 2
        elif st == "sleep":
            frames = self._get_frames("sleep")
            idx = (n // 8) % 4
        else:
            frames = self._get_frames("idle")
            idx = 0
        if not frames:
            return
        fk = (id(frames), idx)
        if force or fk != self._last_frame_key:
            self._last_frame_key = fk
            try:
                self.canvas.itemconfigure(self._sprite_item, image=frames[idx % len(frames)])
            except Exception:
                pass
        self._draw_fx(now)

    def _draw_fx(self, now: float):
        cv = self.canvas
        if cv is None:
            return
        try:
            cv.delete("fx")
        except Exception:
            return
        S = self.scale_fn
        # 气泡（独立半透明窗口）
        self._update_bubble(now)
        # 粒子
        for p in self._particles:
            try:
                cv.create_text(p["x"], p["y"], text=p["glyph"], fill=p["color"],
                               font=("Segoe UI Symbol", int(S(p.get("size", 10))), "bold")
                               if IS_WIN else self.font_fn(p.get("size", 10), True),
                               tags="fx")
            except Exception:
                pass