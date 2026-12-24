"""单文件人声分离：给 queue.py 的并行池调用。
用法：python sep_one.py <视频> <输出 voc16.wav>
只做人声分离 → 16k 单声道，中间文件全清。
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import full as F          # noqa: E402
import sub as S           # noqa: E402


def main():
    if len(sys.argv) < 3:
        print("用法: sep_one.py <video> <out_voc16.wav>")
        return 2
    video, out16 = sys.argv[1], sys.argv[2]
    work = os.path.dirname(os.path.abspath(out16))
    os.makedirs(work, exist_ok=True)
    mix = os.path.join(work, "mix441.wav")

    F.ff("-i", video, "-vn", "-ac", "2", "-ar", "44100", mix)
    vsrc = None
    try:
        if F.sep_bsroformer(mix, os.path.join(work, "sep")):
            c = os.path.join(work, "sep", "vocal", "mix441_vocals.wav")
            if os.path.exists(c):
                vsrc = c
    except Exception as e:
        print("  BSR 异常: %s" % e)
    if not vsrc:
        try:
            dv = S.separate_vocals(mix, os.path.join(work, "demucs"))
            if dv and os.path.exists(dv):
                vsrc = dv
        except Exception as e:
            print("  demucs 异常: %s" % e)
    if not vsrc:
        try:
            mid = os.path.join(work, "mid.wav")
            F.mid_vocal(mix, mid)
            vsrc = mid
        except Exception as e:
            print("  中置掩码失败: %s" % e)
            vsrc = mix

    F.ff("-i", vsrc, "-ac", "1", "-ar", "16000", out16)

    for p in (mix, os.path.join(work, "sep"), os.path.join(work, "demucs"), os.path.join(work, "mid.wav")):
        try:
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
        except OSError:
            pass
    print("SEP_OK %s" % out16)
    return 0


if __name__ == "__main__":
    sys.exit(main())
