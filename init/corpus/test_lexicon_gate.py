# -*- coding: utf-8 -*-
"""严格刀闸回归测试：跨域零污染、整句直替换、变量禁直替换、作用域 ASR。

运行：python init/corpus/test_lexicon_gate.py
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / "init"))
sys.path.insert(0, str(BASE / "init" / "vocab"))

import lexicon_gate as LG  # noqa: E402
import style_memory as SM  # noqa: E402
import dict_names as DN  # noqa: E402

ADULT_RE = re.compile(
    r"(おちんちん|ちんちん|チンポ|チンコ|ちんぽ|ちんこ|おマンコ|マンコ|まんこ|おっぱい|お乳|乳首|チクビ|"
    r"クリトリス|潮吹|お潮|中出し|射精|精液|ザーメン|イっ|イく|イク|フェラ|オナニー|エロ|エッチ|"
    r"変態|ハメ|交尾|セックス|セクロス|裸|下着|パンツ|ブラ|勃起|絶頂|アクメ|失禁|お漏らし|種付け|"
    r"妊娠|調教|媚薬|バイブ|ローター|肉便器|痴漢|レイプ|輪姦|乱交|売春|風俗|熟女|ふたなり|"
    r"おちんぽ|おまんこ|おちんちん|チンチン|お股|股間|結合部|膣|子宮|亀頭|陰茎|ペニス|ヴァギナ)", re.I)


def read_rows(name):
    p = LG.LEX_DIR / name
    if not p.exists():
        return []
    with open(p, encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f, delimiter="\t")]


def main():
    errors = []
    LG.configure(domain="normal", series_names=["莉可丽丝"])
    normal_direct = [r for r in read_rows("domain_terms_normal.tsv") if (r.get("mode") or "") == "direct_line"]
    hentai_direct = [r for r in read_rows("domain_terms_hentai.tsv") if (r.get("mode") or "") == "direct_line"]
    global_direct = [r for r in read_rows("global_line_constants.tsv") if (r.get("mode") or "") == "direct_line"]
    curated = read_rows("curated_line_constants.tsv")
    variables = read_rows("variable_phrases.tsv")
    print(f"files: global={len(global_direct)} normal={len(normal_direct)} hentai={len(hentai_direct)} "
          f"curated={len(curated)} variables={len(variables)}")

    if len(curated) < 30:
        errors.append(f"curated_line_constants 少于 30: {len(curated)}")
    # 1) 表番域和全局直替换绝不能含成人词
    for r in global_direct + normal_direct:
        ja = r.get("ja") or ""
        if ADULT_RE.search(ja):
            errors.append(f"normal/global 直替换含成人词: {ja}")
    # 2) 表番域 direct 行必须满足域占比与比率门槛（防御手改/坏数据）
    for r in normal_direct:
        try:
            ratio = float(r.get("ratio") or 0)
            nh = float(r.get("hentai_share") or 0)
            nn = float(r.get("normal_share") or 0)
        except Exception:
            errors.append(f"normal 数值字段损坏: {r.get('ja')}")
            continue
        if ratio < 0.97 or nn < 0.90 or nh > 0.10:
            errors.append(f"normal direct 不达标: {r.get('ja')} ratio={ratio} n={nn} h={nh}")
    for r in hentai_direct:
        try:
            ratio = float(r.get("ratio") or 0)
            nh = float(r.get("hentai_share") or 0)
        except Exception:
            errors.append(f"hentai 数值字段损坏: {r.get('ja')}")
            continue
        if ratio < 0.97 or nh < 0.90:
            errors.append(f"hentai direct 不达标: {r.get('ja')} ratio={ratio} h={nh}")

    # 3) 分域隔离：normal 词库绝不通过 hentai 作用域命中；反之亦然
    LG.configure(domain="normal", series_names=["莉可丽丝"])
    normal_keys = {LG.norm_key(r["ja"]): r["zh"] for r in normal_direct
                   if not LG.lookup_line(r["ja"])[1] in ("curated", "global")}
    LG.configure(domain="hentai", series_names=["示例作品"])
    for key, zh in normal_keys.items():
        got, scope = LG.lookup_line(key)
        if scope == "domain:normal":
            errors.append(f"hentai 作用域读到了 normal 词库: {key}→{got}")
    hentai_keys = {LG.norm_key(r["ja"]): r["zh"] for r in hentai_direct}
    LG.configure(domain="normal", series_names=["莉可丽丝"])
    for key in hentai_keys:
        got, scope = LG.lookup_line(key)
        if scope == "domain:hentai":
            errors.append(f"normal 作用域读到了 hentai 词库: {key}→{got}")

    # 4) 变量短语绝不作为归一直替换命中（除非同样在 curated 里）
    LG.configure(domain="normal", series_names=[])
    curated_keys = {LG.norm_key(r["ja"]) for r in curated}
    bad_vars = [r.get("ja") for r in variables
                if (r.get("reason") or "") != "curated_variable"
                and LG.norm_key(r.get("ja") or "") not in curated_keys
                and LG.lookup_line(r.get("ja") or "")[0] is not None]
    if bad_vars:
        errors.append(f"变量短语被直替换: {bad_vars[:5]}")

    # 5) 整句常量只做整句匹配，不做子串替换
    LG.configure(domain="normal", series_names=[])
    got, scope = LG.lookup_line("ありがとう")
    if got != "谢谢" or scope != "curated":
        errors.append(f"curated 整句命中失败: {got} / {scope}")
    out = DN.post_fix("模型自由输出", "ありがとう！")
    if out != "谢谢":
        errors.append(f"post_fix 整句覆盖失败: {out}")
    out2 = DN.post_fix("模型自由输出", "ありがとうございますね")
    if out2 != "模型自由输出":
        errors.append(f"非整句被误覆盖: {out2}")

    # 6) 作用域 ASR：series 规则只在匹配番名时生效
    asr = read_rows("asr_fixes.tsv")
    series_rows = [r for r in asr if r.get("scope_type") == "series"]
    if series_rows:
        r = series_rows[0]
        LG.configure(domain="normal", series_names=[r["scope_value"]])
        a = LG.asr_fix(r["bad"])
        if r["good"] not in a:
            errors.append(f"series ASR 未生效: {r}")
        LG.configure(domain="normal", series_names=["完全不相关的另一部番"])
        b = LG.asr_fix(r["bad"])
        if b == r["good"]:
            errors.append(f"series ASR 跨番泄漏: {r}")

    # 7) 风格提示隔离：normal 不得出现 hentai 专用块
    LG.configure(domain="normal", series_names=[])
    pn = SM.prompt_suffix("")
    if "里番域固定译法" in pn or "hentai_style" in pn:
        errors.append("normal prompt 泄漏了 hentai 风格块")
    LG.configure(domain="hentai", series_names=[])
    ph = SM.prompt_suffix("")
    if not any(p.name == "hentai_style.md" for p in SM.style_files()) or "里番域固定译法" not in ph:
        errors.append("hentai prompt 未加载专用风格块")

    if errors:
        print("FAILED:")
        for e in errors[:30]:
            print(" -", e)
        return 1
    print("OK: 刀闸回归测试全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())