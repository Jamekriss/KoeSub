# -*- coding: utf-8 -*-
"""合成桌宠互动音效（纯标准库，16bit 单声道 WAV），输出到 docs/audio/pet_*.wav。

用法：python scripts/build_pet_audio.py
"""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "audio"
SR = 22050


def _env(t: float, dur: float, attack: float, decay: float) -> float:
    a = min(1.0, t / max(attack, 1e-4))
    e = math.exp(-decay * t)
    tail = 1.0
    rel = dur * 0.82
    if t > rel:
        tail = max(0.0, 1.0 - (t - rel) / (dur - rel))
    return a * e * tail


def tone(freq: float, dur: float, amp: float = 0.3, attack: float = 0.006, decay: float = 9.0,
         glide: float = 0.0, vib: float = 0.0, bright: float = 1.0) -> list[float]:
    n = int(SR * dur)
    out = []
    for i in range(n):
        t = i / SR
        f = freq * (1.0 + glide * (t / dur)) * (1.0 + vib * math.sin(2 * math.pi * 5.5 * t))
        ph = 2 * math.pi * f * t
        v = (math.sin(ph) + 0.28 * bright * math.sin(2 * ph) + 0.12 * bright * math.sin(3 * ph))
        out.append(amp * _env(t, dur, attack, decay) * v)
    return out


def silence(dur: float) -> list[float]:
    return [0.0] * int(SR * dur)


def mix(base: list[float], add: list[float], at: float = 0.0) -> list[float]:
    off = int(SR * at)
    need = off + len(add)
    if len(base) < need:
        base = base + [0.0] * (need - len(base))
    for i, v in enumerate(add):
        base[off + i] += v
    return base


def write(name: str, samples: list[float], amp_scale: float = 1.0) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    peak = max(1e-6, max(abs(s) for s in samples))
    norm = min(1.0, 0.72 * amp_scale / peak)
    frames = bytearray()
    for s in samples:
        v = max(-1.0, min(1.0, s * norm))
        frames += struct.pack("<h", int(v * 32767))
    path = OUT / f"pet_{name}.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(bytes(frames))
    print(f"{path.name}: {len(samples) / SR:.2f}s  {path.stat().st_size // 1024} KB")


def build() -> None:
    # 摸头：软萌两连音
    pat = tone(880, 0.10, 0.30, decay=16, bright=0.6)
    pat = mix(pat, tone(1175, 0.14, 0.26, decay=13, bright=0.5), 0.09)
    write("pat", pat)

    # 拎起：上扬惊呼
    pick = tone(520, 0.16, 0.28, decay=6, glide=0.85, vib=0.01)
    pick = mix(pick, tone(1040, 0.10, 0.16, decay=12, bright=0.4), 0.11)
    write("pick", pick)

    # 放下：落地轻响
    drop = tone(700, 0.12, 0.26, decay=10, glide=-0.45)
    drop = mix(drop, tone(150, 0.12, 0.30, decay=22, bright=0.2), 0.09)
    write("drop", drop)

    # 成功：明亮上行琶音
    happy = []
    for i, f in enumerate((1046.5, 1318.5, 1568.0, 2093.0)):
        happy = mix(happy, tone(f, 0.16, 0.24, decay=9, bright=0.8), i * 0.075)
    happy = mix(happy, tone(2093.0, 0.30, 0.14, decay=7, bright=0.5), 0.30)
    write("happy", happy)

    # 失败：下行丧气
    sad = tone(440.0, 0.20, 0.26, decay=5, glide=-0.06, bright=0.4)
    sad = mix(sad, tone(329.6, 0.34, 0.24, decay=4, glide=-0.08, vib=0.006, bright=0.3), 0.18)
    write("sad", sad)

    # 开始工作：轻快提示音
    work = tone(1318.5, 0.09, 0.22, decay=14, bright=0.5)
    work = mix(work, tone(1760.0, 0.14, 0.20, decay=12, bright=0.5), 0.08)
    write("work", work)

    # 被注意到 / 选文件：短促应答
    notice = tone(988.0, 0.07, 0.22, decay=16, bright=0.6)
    notice = mix(notice, tone(1318.5, 0.09, 0.18, decay=14, bright=0.6), 0.06)
    write("notice", notice)

    # 醒来：小呵欠
    wake = tone(360.0, 0.22, 0.20, decay=4, glide=0.55, vib=0.012, bright=0.3)
    write("wake", wake)


if __name__ == "__main__":
    build()