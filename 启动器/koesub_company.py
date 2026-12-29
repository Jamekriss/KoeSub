# -*- coding: utf-8 -*-
"""大肥鱼（原「深深」）桌宠伙伴：直接播放原程序的 11 套帧动画，会和艾莉西亚一起玩。
全部素材从项目内 docs/dfy_frames 读取，无任何绝对路径。
"""
from __future__ import annotations

import json
import math
import random
import time
import tkinter as tk
from pathlib import Path


def _dark_menu(parent):
    """统一暗黑半透明风格右键菜单（深灰底、亮字、金色高亮、无系统立体边框）。"""
    try:
        return tk.Menu(parent, tearoff=0, bg="#17191f", fg="#e9ecf2",
                       activebackground="#c9a227", activeforeground="#141414",
                       disabledforeground="#8b909c", relief="flat", bd=0,
                       font=("Microsoft YaHei UI", 9))
    except Exception:
        return tk.Menu(parent, tearoff=0)


try:
    from PIL import Image, ImageOps, ImageTk
except Exception:  # pragma: no cover
    Image = None
    ImageTk = None

WINDOW_KEY = "#010203"
CLIP_ORDER = ["idle", "float", "wave", "joy", "laugh", "shy", "tantrum", "look", "run", "crab", "drag"]
CLIP_LABELS = {
    "idle": "待机呼吸", "float": "漂浮踏步", "wave": "元气挥手", "joy": "开心跃动",
    "laugh": "挠痒咯咯笑", "shy": "害羞惊讶", "tantrum": "傲娇生气", "look": "东张西望",
    "run": "左转奔跑", "crab": "螃蟹走路", "drag": "被拎起来",
}
CLICK_CLIPS = ["wave", "joy", "laugh", "shy", "tantrum"]


class CompanionPet:
    """大肥鱼：独立透明窗口，自带 11 套原版动作帧，可拖动/点击/自动玩耍/与艾莉西亚联动。"""

    def __init__(self, master, roots, prefs, scale_px=132, on_event=None, anchor=None, save_cb=None):
        self.master = master
        self.roots = [Path(r) for r in roots]
        self.prefs = prefs
        self.on_event = on_event
        self.save_cb = save_cb
        self.win = None
        self.canvas = None
        self.item = None
        self._after_id = None
        self._frames_cache = {}
        self._photo_cache = {}
        self._clip = "idle"
        self._facing = 1
        self._alive = False
        self._n = 0
        self._t0 = time.monotonic()
        self._next_act = self._t0 + random.uniform(3.0, 6.0)
        self._state_t0 = self._t0
        self._state_dur = 6.0
        self._script = []
        self._moving = None
        self._drag = None
        self._moved = False
        self._h = int(max(110, min(260, round(scale_px * 0.90))))
        self.index = {}
        self.base = None
        for r in self.roots:
            p = r / "docs" / "dfy_frames" / "index.json"
            if p.is_file():
                self.base = p.parent
                try:
                    self.index = json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    self.index = {}
                break
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        self.x = float((anchor[0] + 170) if anchor else random.uniform(sw * 0.25, sw * 0.65))
        self.y = float(anchor[1] if anchor else (sh * 0.62))
        self._clamp_pos()
        self.w = 160

    # ------------------------------------------------------------------ window
    def available(self):
        return Image is not None and ImageTk is not None and self.base is not None and len(self.index) >= 11

    def show(self):
        if not self.available():
            return
        if self.win is not None:
            try:
                self.win.deiconify(); self.win.lift(); return
            except Exception:
                pass
        self.win = tk.Toplevel(self.master)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", WINDOW_KEY)
        except Exception:
            pass
        self.win.configure(bg=WINDOW_KEY)
        self.w = max(220, int(self._h * 1.35))
        self.canvas = tk.Canvas(self.win, width=self.w, height=self._h + 24, bg=WINDOW_KEY,
                                highlightthickness=0, bd=0)
        self.canvas.pack()
        self.item = self.canvas.create_image(self.w // 2, (self._h + 24) // 2, anchor="center")
        for w in (self.win, self.canvas):
            w.bind("<ButtonPress-1>", self._press)
            w.bind("<B1-Motion>", self._motion)
            w.bind("<ButtonRelease-1>", self._release)
            w.bind("<Button-3>", self._menu)
            w.bind("<Double-Button-1>", lambda e: self.play("joy", 3.2))
        self._alive = True
        self._set_clip("idle")
        self._place()
        self._tick()

    def hide(self):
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
        self.win = None
        self.canvas = None
        self.item = None

    def destroy(self):
        self.hide()

    def _clamp_pos(self):
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        self.x = max(4.0, min(float(sw - 180), self.x))
        self.y = max(30.0, min(float(sh - self._h - 30), self.y))

    def _place(self):
        if self.win is None:
            return
        try:
            self.win.geometry(f"{self.w}x{self._h + 24}+{int(round(self.x - (self.w - 160) / 2))}+{int(round(self.y))}")
        except Exception:
            pass

    def set_scale(self, scale_px):
        if not self.available():
            return
        new_h = int(max(110, min(260, round(scale_px * 0.90))))
        if new_h == self._h:
            return
        old_w = self.w
        self._h = new_h
        self.w = max(220, int(self._h * 1.35))
        self._frames_cache.clear(); self._photo_cache.clear()
        if self.canvas is not None:
            try:
                self.canvas.configure(width=self.w, height=self._h + 24)
                self.canvas.coords(self.item, self.w // 2, (self._h + 24) // 2)
            except Exception:
                pass
        self.x += (old_w - self.w) / 2.0
        self._load_clip(self._clip)
        self._place()

    # ------------------------------------------------------------------ frames
    def _load_clip(self, clip):
        if clip in self._frames_cache:
            return self._frames_cache[clip]
        info = self.index.get(clip)
        if not info:
            return []
        d = self.base / info.get("dir", clip)
        h0 = float(info.get("height", 230))
        h = self._h
        frames = []
        for i in range(1, int(info.get("frames", 0)) + 1):
            p = d / f"f_{i:04d}.webp"
            if not p.is_file():
                continue
            try:
                im = Image.open(p).convert("RGBA")
                if im.height != h:
                    w = max(1, int(round(im.width * h / im.height)))
                    im = im.resize((w, h), Image.LANCZOS)
                frames.append(im)
            except Exception:
                continue
        self._frames_cache[clip] = frames
        # 只保留最近 2 套，控制内存
        while len(self._frames_cache) > 2:
            k = next(iter(self._frames_cache))
            if k == clip:
                break
            self._frames_cache.pop(k, None)
        return frames

    def _photos(self, clip, facing):
        key = (clip, facing)
        ph = self._photo_cache.get(key)
        if ph is None:
            frames = self._load_clip(clip)
            ph = []
            for im in frames:
                f = im if facing >= 0 else ImageOps.mirror(im)
                try:
                    ph.append(ImageTk.PhotoImage(f))
                except Exception:
                    pass
            self._photo_cache[key] = ph
            while len(self._photo_cache) > 3:
                k = next(iter(self._photo_cache))
                if k == key:
                    break
                self._photo_cache.pop(k, None)
        return ph

    def _set_clip(self, clip, facing=None, dur=None):
        if clip not in CLIP_ORDER:
            clip = "idle"
        if facing is not None:
            self._facing = 1 if facing >= 0 else -1
        self._clip = clip
        self._state_t0 = time.monotonic()
        self._state_dur = dur if dur is not None else 4.0
        self._photos(clip, self._facing)

    # ------------------------------------------------------------------ actions
    def play(self, clip, dur=None, facing=None, say=None):
        if not self._alive or clip not in CLIP_ORDER:
            return
        self._script = []
        self._moving = None
        self._set_clip(clip, facing=facing, dur=dur or 3.2)
        if say and callable(self.on_event):
            try:
                self.on_event("say", say)
            except Exception:
                pass

    def tick_action(self):
        clip = random.choice(["wave", "joy", "laugh", "shy", "look", "float", "idle"])
        self.play(clip, random.uniform(3.0, 5.0), facing=random.choice((-1, 1)))

    def start_wander(self):
        """自己在地板上跑/走/漂一阵。"""
        clip = random.choice(["run", "run", "crab", "float"])
        sw = self.master.winfo_screenwidth()
        direction = random.choice((-1, 1))
        if self.x < 120:
            direction = 1
        if self.x > sw - 220:
            direction = -1
        # 原帧朝左：向左走 facing=+1，向右走 facing=-1
        face = 1 if direction < 0 else -1
        dist = random.uniform(130, 380)
        tx = max(20.0, min(float(sw - 170), self.x + direction * dist))
        dur = max(2.2, min(5.2, dist / random.uniform(70, 110)))
        self._set_clip(clip, facing=face, dur=dur)
        self._moving = {"x0": self.x, "x1": tx, "y0": self.y, "y1": self.y, "t0": time.monotonic(), "dur": dur}
        self._script = []
        if callable(self.on_event) and random.random() < 0.62:
            try:
                self.on_event("say", random.choice(["大肥鱼也出来溜达啦～", "嘿嘿，我来找艾莉西亚玩！", "今天也要开开心心呀～", "主人主人，看我跑到这边啦～", "咦，那边好像有有趣的东西！"]))
            except Exception:
                pass

    def walk_to_chat(self, tx, ty, say=None):
        """主动跑去找艾莉西亚/分身聊天，到了以后挥手、开心蹦跳。"""
        if not self._alive or self._script or self._moving is not None:
            return False
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        tx = max(20.0, min(float(sw - self.w - 8), float(tx)))
        ty = max(30.0, min(float(sh - self._h - 36), float(ty)))
        dist = math.hypot(tx - self.x, ty - self.y)
        if dist < 30:
            return False
        run = dist > 180
        dur = max(1.4, min(4.6, dist / (165.0 if run else 95.0) + 0.4))
        clip = "run" if run else random.choice(["crab", "float"])
        self._set_clip(clip, facing=1 if tx < self.x else -1, dur=dur)
        self._moving = {"x0": self.x, "x1": tx, "y0": self.y, "y1": ty,
                        "t0": time.monotonic(), "dur": dur}
        self._script = [("wave", 2.4, 1), ("joy", 2.2, 1), ("laugh", 2.0, 1), ("idle", 1.6, 1)]
        if callable(self.on_event) and (say or random.random() < 0.7):
            try:
                self.on_event("say", say or random.choice([
                    "大肥鱼来找你们玩啦～", "嘿嘿，我也要加入聊天！", "跟我一起玩嘛～"]))
            except Exception:
                pass
        self._next_act = time.monotonic() + dur + random.uniform(8.0, 13.0)
        return True

    def play_together(self, ax, ay):
        """和艾莉西亚贴贴：先跑到她身边，再连续做开心动作，最后挥手。"""
        if not self._alive:
            return
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        side = 1 if ax < sw * 0.55 else -1
        tx = max(16.0, min(float(sw - 180), ax + side * 155))
        ty = max(30.0, min(float(sh - self._h - 36), ay))
        dur = max(1.6, min(3.6, abs(tx - self.x) / 105.0 + 0.8))
        now = time.monotonic()
        self._set_clip("run", facing=1 if tx < self.x else -1, dur=dur)
        self._moving = {"x0": self.x, "x1": tx, "y0": self.y, "y1": ty, "t0": now, "dur": dur}
        self._script = [
            ("joy", 2.6, 1), ("laugh", 2.4, 1), ("wave", 2.4, 1),
            ("shy", 2.4, 1), ("joy", 2.4, 1), ("idle", 2.0, 1),
        ]
        if callable(self.on_event):
            try:
                self.on_event("say", random.choice(["大肥鱼来啦！一起玩吧～", "艾莉西亚，看我转圈圈！", "嘿嘿，今天也要贴贴！"]))
            except Exception:
                pass

    # ------------------------------------------------------------------ loop
    def _tick(self):
        if not self._alive:
            return
        try:
            now = time.monotonic()
            self._n += 1
            # 移动插值
            if self._moving is not None:
                m = self._moving
                p = max(0.0, min(1.0, (now - m["t0"]) / max(0.1, m["dur"])))
                self.x = m["x0"] + (m["x1"] - m["x0"]) * p
                self.y = m["y0"] + (m["y1"] - m["y0"]) * p
                if p >= 1.0:
                    self._moving = None
                    self._place()
                    if self._script:
                        clip, dur, face = self._script.pop(0)
                        self._set_clip(clip, facing=face, dur=dur)
                    else:
                        self._set_clip("idle", dur=3.0)
                else:
                    self._place()
                self._render(now)
                self._after_id = self.master.after(50, self._tick)
                return
            # 队列结束
            if now - self._state_t0 >= self._state_dur:
                if self._script:
                    clip, dur, face = self._script.pop(0)
                    self._set_clip(clip, facing=face, dur=dur)
                else:
                    self._set_clip("idle", dur=2.0)
                    # 注意：不在这里重置 _next_act，否则每 2 秒刷新一次会导致永远等不到自主行动
            # 自主行为：大肥鱼自己待不住，即使关了艾莉西亚自动散步，她也会自己溜达、找人玩
            if (now >= self._next_act and not self._script and self._moving is None
                    and self._clip in ("idle", "float", "look")):
                self._next_act = now + random.uniform(3.2, 6.8)
                if random.random() < 0.72:
                    self.start_wander()
                else:
                    self.tick_action()
            self._render(now)
            self._after_id = self.master.after(50, self._tick)
        except tk.TclError:
            self._alive = False
        except Exception:
            try:
                self._after_id = self.master.after(80, self._tick)
            except Exception:
                self._alive = False

    def _render(self, now):
        if self.canvas is None or self.item is None:
            return
        info = self.index.get(self._clip, {})
        fps = float(info.get("fps", 15))
        ph = self._photos(self._clip, self._facing)
        if not ph:
            return
        idx = int((now - self._state_t0) * fps) % len(ph)
        # 漂浮踏步/待机加一点上下律动
        dy = 0
        if self._clip in ("float", "idle"):
            dy = int(round(math.sin((now - self._state_t0) * 3.2) * 4))
        try:
            self.canvas.coords(self.item, self.w // 2, (self._h + 24) // 2 + dy)
            self.canvas.itemconfigure(self.item, image=ph[idx])
        except Exception:
            pass

    # ------------------------------------------------------------------ mouse
    def _press(self, ev):
        self._drag = (ev.x_root, ev.y_root, self.x, self.y)
        self._moved = False

    def _motion(self, ev):
        if not self._drag:
            return
        ox, oy, wx, wy = self._drag
        dx, dy = ev.x_root - ox, ev.y_root - oy
        if abs(dx) + abs(dy) > 4:
            self._moved = True
        self._script = []
        self._moving = None
        self.x, self.y = wx + dx, wy + dy
        self._clamp_pos()
        self._place()
        self._set_clip("drag", dur=1.8)

    def _release(self, ev):
        was_moved = self._moved
        self._drag = None
        if not was_moved:
            clip = random.choice(CLICK_CLIPS)
            self.play(clip, random.uniform(3.0, 4.2), facing=random.choice((-1, 1)))
            if callable(self.on_event):
                try:
                    self.on_event("click", clip)
                except Exception:
                    pass
        else:
            self.play(random.choice(["shy", "joy", "float"]), 2.4)
            if self._clip == "drag":
                self._set_clip("shy", dur=2.2)

    def _menu(self, ev):
        m = _dark_menu(self.win)
        m.add_command(label="和艾莉西亚一起玩", command=self._ask_together)
        m.add_command(label="大肥鱼自己玩", command=self.start_wander)
        m.add_separator()
        for clip in CLIP_ORDER:
            m.add_command(label=CLIP_LABELS.get(clip, clip), command=lambda c=clip: self.play(c, 4.0))
        m.add_separator()
        m.add_command(label="藏起来（可在艾莉西亚互动菜单叫她出来）", command=self._ask_hide)
        try:
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            try:
                m.grab_release()
            except Exception:
                pass

    def _ask_hide(self):
        self.hide()
        if callable(self.on_event):
            try:
                self.on_event("hidden", None)
            except Exception:
                pass

    def _ask_together(self):
        if callable(self.on_event):
            try:
                self.on_event("together", None)
            except Exception:
                pass
