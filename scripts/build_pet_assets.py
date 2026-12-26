# -*- coding: utf-8 -*-
"""把桌宠原图（品红底）处理成透明底、统一尺寸的 docs/images/petf_*.png。

用法：python scripts/build_pet_assets.py <原始图目录>
原始图：idle / walk_a / walk_b / happy / sad / work / pat / drag / sleep 的 .png（1536 方图，品红纯色背景）。
"""
from __future__ import annotations

import os
import sys
from collections import deque
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images"
NAMES = ["idle", "blink", "walk_a", "walk_b", "run", "happy", "sad", "work", "pat", "drag", "sleep"]
# 每个姿态相对待机的缩放系数（让各表情的人物身高观感一致）
SCALE = {
    "idle": 1.0,
    "blink": 1.0,
    "walk_a": 1.0,
    "walk_b": 1.0,
    "run": 0.94,
    "happy": 0.92,
    "sad": 1.0,
    "work": 1.0,
    "pat": 1.0,
    "drag": 1.02,
    "sleep": 1.0,
}
CANVAS = 512          # 输出方图画布
BODY_H = 452          # 待机姿态人物高度占画布(留出头顶气泡/粒子空间)
BASE = "idle"


def _bg_like(r: int, g: int, b: int) -> bool:
    return r > 170 and g < 135 and b > 85 and (r - g) > 85 and (b - g) > 25


def cutout(src: Path) -> Image.Image:
    im = Image.open(src).convert("RGBA")
    w, h = im.size
    px = im.load()
    mask = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()

    def push(x: int, y: int):
        if 0 <= x < w and 0 <= y < h and not mask[y][x]:
            r, g, b, _ = px[x, y]
            if _bg_like(r, g, b):
                mask[y][x] = True
                q.append((x, y))

    for x in range(w):
        push(x, 0)
        push(x, h - 1)
    for y in range(h):
        push(0, y)
        push(w - 1, y)
    while q:
        x, y = q.popleft()
        push(x + 1, y)
        push(x - 1, y)
        push(x, y + 1)
        push(x, y - 1)

    # 背景置透明
    for y in range(h):
        row = mask[y]
        for x in range(w):
            if row[x]:
                px[x, y] = (0, 0, 0, 0)

    # 去品红溢色：紧邻透明区的半透明像素如果偏品红，按溢色强度降低透明度
    alpha = im.getchannel("A")
    a_px = alpha.load()
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            near_bg = any(mask[yy][xx] for xx, yy in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))
            if not near_bg:
                continue
            spill = min(r - g, b - g)
            if spill > 30 and g < 150:
                a_px[x, y] = max(0, int(255 * (1 - spill / 150.0)))

    # 轻微收缩 alpha 边缘一拍，去掉白边/粉边
    alpha = alpha.filter(ImageFilter.MinFilter(3))
    im.putalpha(alpha)
    return im


def load_trimmed(src: Path) -> Image.Image:
    im = cutout(src)
    bbox = im.getchannel("A").point(lambda v: 255 if v > 24 else 0).getbbox()
    if bbox:
        im = im.crop(bbox)
    return im


def main() -> int:
    src_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(os.environ.get("TEMP", ".")) / "koesub_petf_raw"
    raw = {n: load_trimmed(src_dir / f"{n}.png") for n in NAMES}
    base_h = raw[BASE].height
    for n in NAMES:
        im = raw[n]
        k = (BODY_H * SCALE[n]) / base_h if n != BASE else BODY_H / base_h
        # 不能超出画布
        k = min(k, (CANVAS - 8) / max(im.width, im.height) * (im.height / im.height))
        w = max(1, int(round(im.width * k)))
        h = max(1, int(round(im.height * k)))
        if w > CANVAS - 8:
            w = CANVAS - 8
            h = max(1, int(round(im.height * (w / im.width))))
        if h > CANVAS - 8:
            h = CANVAS - 8
            w = max(1, int(round(im.width * (h / im.height))))
        im2 = im.resize((w, h), Image.LANCZOS)
        canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
        canvas.alpha_composite(im2, ((CANVAS - w) // 2, CANVAS - 4 - h))
        out = OUT / f"petf_{n}.png"
        canvas.save(out, optimize=True)
        print(f"{out.name}: {w}x{h} -> {CANVAS} ({out.stat().st_size // 1024} KB)")

    # 表情预览条（四连图：待机 / 开心 / 摸头 / 丧气 / 拎起 / 打盹）
    strip_names = ["idle", "happy", "pat", "sad", "drag", "sleep"]
    cell = 256
    strip = Image.new("RGBA", (cell * len(strip_names), cell), (16, 18, 22, 255))
    for i, n in enumerate(strip_names):
        im = Image.open(OUT / f"petf_{n}.png").resize((cell, cell), Image.LANCZOS)
        strip.alpha_composite(im, (i * cell, 0))
    strip.convert("RGB").save(OUT / "pet_preview.png", optimize=True)
    print("pet_preview.png saved")
    build_anim_preview()
    return 0


def build_anim_preview():
    """透明底动图预览（GIF）：待机呼吸+眨眼 → 摸头 → 开心 → 行走 → 工作 → 丧气 → 拎起 → 打盹。"""
    import math

    cell = 176
    frames = []

    def base(name):
        im = Image.open(OUT / f"petf_{name}.png").convert("RGBA").resize((cell, cell), Image.LANCZOS)
        return im

    def squash(im, kx, ky, dx=0, dy=0, ang=0.0):
        w, h = im.size
        nw, nh = max(1, int(w * kx)), max(1, int(h * ky))
        out = im.resize((nw, nh), Image.LANCZOS)
        if ang:
            out = out.rotate(ang, resample=Image.BICUBIC, expand=False)
        canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        canvas.alpha_composite(out, ((w - nw) // 2 + dx, h - nh + dy))
        return canvas

    idle, blink = base("idle"), base("blink")
    pat, happy, sad = base("pat"), base("happy"), base("sad")
    work, drag, sleep = base("work"), base("drag"), base("sleep")
    wa, wb, run = base("walk_a"), base("walk_b"), base("run")

    # 待机：呼吸 + 偶尔眨眼
    for i in range(8):
        f = squash(idle if i != 6 else blink, 1.0, 1.0 - 0.012 * (i % 4) / 3.0)
        frames.append(f)
    # 摸头：左右轻晃
    for i in range(8):
        frames.append(squash(pat, 1.0, 0.985, dx=int(3 * math.sin(i / 8 * 2 * math.pi)), ang=2.5 * math.sin(i / 8 * 2 * math.pi)))
    # 开心：弹跳
    for i in range(8):
        t = abs(math.sin(i / 8 * math.pi))
        frames.append(squash(happy, 1.0 + 0.02 * t, 1.0 + 0.03 * t, dy=int(-14 * t)))
    # 行走：两帧交替 + 上下起伏（朝左，随后镜像朝右）
    for direction in (1, -1):
        for i in range(12):
            src = wa if i % 2 == 0 else wb
            fr = squash(src, 1.0, 1.0, dy=-3 if i % 2 else 0, ang=3 if i % 2 else -2)
            if direction < 0:
                fr = fr.transpose(Image.FLIP_LEFT_RIGHT)
            frames.append(fr)
    # 奔跑（侧面）
    for i in range(6):
        frames.append(squash(run, 1.0, 1.0, dy=-4 if i % 2 else 0, ang=2 if i % 2 else -1))
    # 工作：小幅点头
    for i in range(8):
        frames.append(squash(work, 1.0, 1.0 - 0.01 * (i % 4) / 3.0))
    # 丧气：垂头轻颤
    for i in range(8):
        frames.append(squash(sad, 1.0, 0.98 - 0.008 * (i % 2), ang=1.5 * math.sin(i / 8 * 2 * math.pi)))
    # 拎起：钟摆晃动
    for i in range(8):
        ang = 7 * math.sin(i / 8 * 2 * math.pi)
        frames.append(squash(drag, 1.0, 1.0, ang=ang, dy=int(-6 - 4 * abs(math.sin(i / 8 * 2 * math.pi)))))
    # 打盹：呼吸 + 点头
    for i in range(8):
        frames.append(squash(sleep, 1.0, 1.0 - 0.015 * (i % 4) / 3.0, ang=1.5 * (i % 4) / 3.0))

    # 透明底 GIF：为兼容性把透明区统一为接近透明的一种索引色
    gif_frames = []
    for fr in frames:
        bg = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        bg.alpha_composite(fr)
        # 预乘到深色底太丑，直接转 P 模式（保留 alpha 透明度）
        p = bg.convert("RGBA")
        alpha = p.getchannel("A").point(lambda v: 0 if v < 90 else 255)
        p.putalpha(alpha)
        gif_frames.append(p)
    first, *rest = gif_frames
    first.save(OUT / "pet_anim_preview.gif", save_all=True, append_images=rest, duration=110, loop=0, disposal=2,
               transparency=0, optimize=False)
    print("pet_anim_preview.gif saved")


if __name__ == "__main__":
    raise SystemExit(main())