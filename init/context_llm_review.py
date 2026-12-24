# -*- coding: utf-8 -*-
"""全片 LLM 通读回炉（不靠人工截图）：用本地通用模型 Qwen3-VL-8B 读字幕序列，
结合前后文纠正 ASR 同音/漏听/断句错误，并复核译文是否牛头不对马嘴。

用法（独立测试）：
  python init/context_llm_review.py "<trace.json>" --asr
  python init/context_llm_review.py "<trace.json>" --zh
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import time

ASR_SYS = (
    "你是日本动画字幕组的总校对（日语母语级）。下面给出一集动画按顺序编号的语音识别结果。"
    "请从头通读，结合前后剧情与常见口语，找出：同音误听、漏听导致的不成句、片假名/汉字误写、"
    "近音地名/职业/机构名、把两个人对话粘成一句。只输出一个 JSON 对象："
    "{\"行号\": \"修正后的完整日文\"}；没有问题的行不要输出，不要解释。"
    "不要改写正确句子，不要漏掉原句信息；多人对话用 \\n 分隔。"
)
ZH_SYS = (
    "你是日本动画字幕组的中文总审校。下面按顺序给出一集动画的日文识别与中文译文。"
    "请像读剧本一样从头读到尾：找出中文与日文意思对不上、读不通、直译怪词、翻译错人/错事、"
    "两个人对话挤在同一行的问题。只输出 JSON：{\"行号\": \"修正后的完整中文\"}；"
    "只列有问题的行，不要解释；多人对话用 \\n 分隔；不要改动没有问题或只是风格差异的句子。"
)


def _parse_json_map(txt: str) -> dict[int, str]:
    if not txt:
        return {}
    m = re.search(r"\{[\s\S]*\}", txt)
    if not m:
        return {}
    raw = m.group(0)
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    try:
        d = json.loads(raw)
    except Exception:
        # 容错：逐行 "n": "..." 解析
        out = {}
        for k, v in re.findall(r'"(\d+)"\s*:\s*"((?:[^"\\]|\\.)*)"', raw):
            try:
                out[int(k)] = json.loads('"' + v + '"')
            except Exception:
                out[int(k)] = v
        return out
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            try:
                out[int(k)] = str(v).strip()
            except Exception:
                pass
    return out


def llm_review(segs: list[dict], mode: str = "asr", batch: int = 18, overlap: int = 4,
               model: str = "qwen3vl8bvk", log=print) -> tuple[list[dict], dict]:
    """滑动窗口通读整集；对模型指出的行应用修正。返回 (新segments, 报告)。"""
    import sub as S
    tr = None
    t0 = time.time()
    fixes = {}
    windows = 0
    try:
        tr = S.Translator(model, preset="0")
        # 覆盖 system prompt，避免套用翻译提示词
        if mode == "asr":
            tr.sys = ASR_SYS
        else:
            tr.sys = ZH_SYS
        n = len(segs)
        step = max(4, batch - overlap)
        starts = list(range(0, n, step))
        for wi, st in enumerate(starts):
            a = max(0, st - overlap)
            b = min(n, st + batch)
            if wi > 0 and a < st and b >= n:
                pass
            rows = []
            for i in range(a, b):
                s = segs[i]
                ja = str(s.get("ja") or s.get("text") or "").replace("\n", " ")
                if mode == "asr":
                    rows.append(f"{i+1}|{ja}")
                else:
                    zh = str(s.get("zh") or "").replace("\n", " ")
                    rows.append(f"{i+1}|{ja}|{zh}")
            if not rows:
                continue
            body = ("请通读以下片段并只输出有问题的行号及修正：\n" + "\n".join(rows) +
                    "\n\n只输出 JSON，例如 {\"12\":\"修正后的文本\"}；没有问题时输出 {}。")
            try:
                out = tr._chat(body, max_tokens=1400, timeout=300)
            except Exception as e:
                log(f"      [通读窗口 {wi+1}] 失败：{e}")
                continue
            mp = _parse_json_map(out)
            windows += 1
            for k, v in mp.items():
                if a < k <= b and v and k not in fixes:
                    # 防止模型把没问题句子改坏：只接受长度/内容合理的修正
                    src = str(segs[k-1].get("ja") or segs[k-1].get("text") or "")
                    if mode == "asr" and (len(v) < max(1, int(len(src) * 0.45)) or len(v) > len(src) * 2.2 + 12):
                        continue
                    fixes[k] = v
                    log(f"      [通读] #{k} {src[:26]} → {v[:26]}")
        out_segs = [dict(s) for s in segs]
        for k, v in fixes.items():
            if mode == "asr":
                key = "ja" if "ja" in out_segs[k-1] else "text"
                out_segs[k-1][key] = v
            else:
                out_segs[k-1]["zh"] = v.replace("\\n", "\n")
        rep = {"mode": mode, "segments": n, "windows": windows, "fixes": fixes,
               "sec": round(time.time() - t0, 1), "pass": True}
        return out_segs, rep
    finally:
        try:
            if tr is not None:
                tr.close()
        except Exception:
            pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("trace")
    ap.add_argument("--zh", action="store_true")
    ap.add_argument("--a", type=int, default=0, help="只测指定行范围（1-based, 含）")
    ap.add_argument("--b", type=int, default=0)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    d = json.load(open(a.trace, encoding="utf-8"))
    segs = d["segments"]
    mode = "zh" if a.zh else "asr"
    sub = segs[a.a-1:a.b] if a.a and a.b else segs
    off = (a.a - 1) if a.a and a.b else 0
    out, rep = llm_review(sub, mode=mode)
    # 打印变化
    for i, (x, y) in enumerate(zip(sub, out), 1):
        k = str(x.get("ja") or x.get("text"))
        v = str(y.get("ja") or y.get("zh") or y.get("text"))
        if k != v:
            print(f"FIX #{i+off}: {k} -> {v}")
    print("REPORT", {k: rec for k, rec in rep.items() if k != "fixes"}, "fixes", len(rep["fixes"]))
    if a.write:
        segs[off:off+len(out)] = out
        json.dump(d, open(a.trace, "w", encoding="utf-8"), ensure_ascii=False, indent=2)