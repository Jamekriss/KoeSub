# -*- coding: utf-8 -*-
"""
日语字幕流水线 - 交互式向导
由 字幕流水线.bat 调用；也可以直接 python wizard.py "视频.mp4"
"""
import os, sys, subprocess, glob

ROOT = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(ROOT) if os.path.basename(ROOT).lower() == "init" else ROOT
OUT = os.path.join(BASE, "字幕输出")
PY = sys.executable
FULL = os.path.join(ROOT, "full.py")
LYRI = os.path.join(ROOT, "lyrics_align.py")

sys.path.insert(0, ROOT)
try:
    import sub as S
    MT = S.MT_MODELS
    PS = S.PRESETS
    GP = S.GROUP_PRESETS
    PO = S.PRESET_ORDER
    ASR_LIST = list(S.ASR_MODELS.keys())
    ASR_NAME = {k: v[0] for k, v in S.ASR_MODELS.items()}
except Exception as e:
    MT, PS, GP, PO, ASR_LIST, ASR_NAME = {}, {}, {}, [], [], {}
    print("读取模型清单失败:", e)

def hr():
    print("-" * 52)

def ask(prompt, valid, default=None):
    while True:
        s = input(prompt).strip()
        if not s and default is not None:
            return default
        if s in valid:
            return s
        print("  输入无效，请重试")

def main():
    media = sys.argv[1] if len(sys.argv) > 1 else ""
    if not media or not os.path.exists(media):
        print("把视频/音频文件拖到 字幕流水线.bat 上运行")
        return

    base = os.path.splitext(os.path.basename(media))[0]
    print()
    hr()
    print(f"  文件：{base}")
    hr()

    # ---- 1 路线
    print("\n【1/5】选择路线")
    print("  1) 我有歌词/台本（txt，一行一句）→ 文本 100% 准确，时间对齐")
    print("  2) 没有文本 → 全自动识别（精度 90-95%）")
    route = ask("  选择 [1/2] (默认 2)：", {"1", "2"}, "2")

    lyr = None
    if route == "1":
        p = input("  把歌词 txt 拖进来（或输入路径）：").strip().strip('"')
        if not os.path.exists(p):
            print("  文件不存在，改走自动识别")
            route = "2"
        else:
            lyr = p

    # ---- 2 识别模型
    asr = "v3"
    if route == "2":
        print("\n【2/5】识别模型")
        print("  1) large-v3        最准（推荐）")
        print("  2) large-v3-turbo  快 3 倍，精度略降")
        print("  3) kotoba-v2.0     日语专用")
        print("  4) 三个全跑+自动校验（最慢，但能挑出最准的那份）")
        c = ask("  选择 (默认 1)：", {"1", "2", "3", "4"}, "1")
        asr = {"1": "v3", "2": "turbo", "3": "kt2", "4": "all"}[c]
    else:
        print("\n【2/5】识别：跳过（走歌词对齐）")

    # ---- 3 翻译模型
    print("\n【3/5】翻译模型")
    order = [k for k in ("gal37vk", "gal4", "gal37", "sakura") if k in MT]
    for i, k in enumerate(order, 1):
        note = {"gal37vk": "VK 加速、稳定快速（推荐）",
                "gal4": "v4 小模型，快但一般",
                "gal37": "v3.7 7B，质量稳",
                "sakura": "守规矩、生硬"}.get(k, "")
        print(f"  {i}) {MT[k][0]:<14} {note}")
    if not order:
        print("  没有可用翻译模型")
        return
    c = ask("  选择 (默认 1)：", {str(i) for i in range(1, len(order) + 1)}, "1")
    mt_kind = order[int(c) - 1]

    # ---- 4 人设预设
    print("\n【4/5】翻译人设预设")
    print("  -- 通用 --")
    for k in ["0", "1", "2", "3", "4", "5"]:
        name, _ = PS[k]
        note = {"1": "严格照原文 禁止脑补",
                "2": "直译→校正→润色 最慢最好",
                "3": "短句 适合字幕",
                "4": "歌词语感 保留意象",
                "5": "先修同音错字和碎句再翻",
                "0": "最简 最快"}.get(k, "")
        print(f"  {k}) {name:<10} {note}")
    print("  -- 字幕组组长（标点已锁死：无逗号/句号/空格，引号用「」）--")
    for k in ["6", "7", "8", "9", "10", "11"]:
        name, _ = GP[k]
        note = {"6": "轻快萌系 歌词译得活",
                "7": "极简短句 敢用网络语",
                "8": "考据派 专名注释详实",
                "9": "直白不回避 该露骨就露骨",
                "10": "清爽利落 oped 讲究韵律",
                "11": "正片澄空+歌词千夏+注释华盟"}.get(k, "")
        print(f"  {k}) {name:<10} {note}")
    preset = ask("  选择 (默认 11 总审片人)：", set(PO), "11")

    # ---- 5 批量
    print("\n【5/5】批量大小（实测 batch=1 最快；批量会变慢且易串行）")
    batch = ask("  1/4/6/8 (默认 6)：", {"1", "4", "6", "8"}, "6")

    hr()
    print(f"  路线 {'歌词对齐' if route == '1' else '自动识别'}")
    if route == "2":
        print(f"  识别 {asr}")
    _pname = (PS.get(preset) or GP.get(preset) or ("未知预设",))[0]
    print(f"  翻译 {MT[mt_kind][0]} / 预设 {preset} {_pname} / 批量 {batch}")
    hr()
    if input("  回车开始，输入 n 取消：").strip().lower() == "n":
        return

    print()
    env = dict(os.environ, NO_PAUSE="1", PYTHONIOENCODING="utf-8")
    if route == "1":
        cmd = [PY, LYRI, media, lyr, "--sep", "--outdir", OUT]
    else:
        cmd = [PY, FULL, media, "--mt", mt_kind, "--preset", preset, "--batch", batch, "--outdir", OUT]
        if asr == "all":
            cmd += ["--models", "v3,turbo,kt2"]
        else:
            cmd += ["--asr", asr, "--models", asr]

    r = subprocess.run(cmd, env=env)
    print()
    hr()
    if r.returncode == 0:
        print("  完成。字幕已生成在视频同目录：")
        for f in sorted(glob.glob(os.path.splitext(media)[0] + "*")):
            if f.lower().endswith((".srt", ".ass", ".txt")):
                print("   ", f)
    else:
        print(f"  出错，ExitCode={r.returncode}")
    hr()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    input("\n回车关闭")
