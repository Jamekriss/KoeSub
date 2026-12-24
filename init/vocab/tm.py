# -*- coding: utf-8 -*-
"""翻译记忆 + 识别纠错：用动漫字幕库里的日文原句/中文译文做参考。

两件事：
  1) 纠错 —— whisper 听错的句子（「抱えていた飲です」→「抱えていたんです」），
     在库里能找到几乎一样的日文原句，就用原句替换；
  2) 直译 —— 命中后直接用动画字幕组写好的中文，专名、口吻一次到位。
"""
import os, re

_TM_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "tm.tsv")
_TM_EXT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "tm_ext.tsv")
_JA, _ZH = [], []
_JA2, _ZH2 = [], []
_LOADED = False
_INDEX = {}
_INDEX2 = {}

def _norm(t):
    return re.sub(r"[\s。、，,.!?！？…・ー「」『』（）()~〜]", "", t)

def load(path=None):
    global _LOADED, _JA, _ZH, _INDEX, _JA2, _ZH2, _INDEX2
    if _LOADED:
        return len(_JA)
    p = path or _TM_PATH
    if not os.path.exists(p):
        _LOADED = True
        return 0
    ja, zh = [], []
    with open(p, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 2:
                continue
            a, b = parts[0].strip(), parts[1].strip()
            if not a or not b:
                continue
            ja.append(a)
            zh.append(b)
    _JA, _ZH = ja, zh
    # 按归一化后的长度分桶，模糊匹配只在相邻长度里找，快很多
    for i, a in enumerate(_JA):
        _INDEX.setdefault(len(_norm(a)), []).append(i)

    # 第二级：Tatoeba 通用句对，动画库没命中时才查（文体偏书面，阈值更高）
    if os.path.exists(_TM_EXT):
        ja2, zh2 = [], []
        with open(_TM_EXT, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) != 2:
                    continue
                a, b = parts[0].strip(), parts[1].strip()
                if a and b:
                    ja2.append(a); zh2.append(b)
        _JA2, _ZH2 = ja2, zh2
        for i, a in enumerate(_JA2):
            _INDEX2.setdefault(len(_norm(a)), []).append(i)
    _LOADED = True
    return len(_JA)

def _search(text, cutoff, max_len_gap, ja, zh, index):
    if not ja:
        return None
    from rapidfuzz import process, fuzz
    n = len(_norm(text))
    cand = []
    for L in range(max(1, n - max_len_gap), n + max_len_gap + 1):
        cand.extend(index.get(L, ()))
    if not cand:
        return None
    pool = [ja[i] for i in cand]
    res = process.extractOne(text, pool, scorer=fuzz.ratio, score_cutoff=cutoff)
    if not res:
        return None
    hit, score, pos = res
    i = cand[pos]
    return (ja[i], zh[i], score)

def lookup(text, cutoff=90, max_len_gap=6):
    """返回 (库中日文, 库中译文, 相似度) 或 None。动画字幕库优先，Tatoeba 兜底。"""
    load()
    r = _search(text, cutoff, max_len_gap, _JA, _ZH, _INDEX)
    if r:
        return r
    return _search(text, max(cutoff + 3, 93), 3, _JA2, _ZH2, _INDEX2)



# 字幕库里混着古装/武侠片的译法（「待っているぞ」→「吾将等待汝归来」），
# 直接套到现代校园片上会非常出戏，所以要么用，要么整句交给模型重译。
_ARCHAIC = re.compile(r"[吾汝尔卿妾朕]|微臣|在下|阁下|贫僧|老朽|尔等|诸位大人|汝等")
_NO_TM_ZH = os.environ.get("SUB_NO_TM_ZH") == "1"


def _zh_usable(ja, zh, score):
    """库里这条中文能不能直接用：古风味、长度离谱、纯符号的一律退回模型自译"""
    if _NO_TM_ZH:
        return False
    if not zh or not zh.strip():
        return False
    if _ARCHAIC.search(zh):
        return False
    lj, lz = len(_norm(ja)), len(zh.strip())
    if lj and (lz < lj * 0.45 or lz > lj * 2.6):
        return False
    if score is not None and score < 95:
        return False
    return True


def fix_segments(segs, cutoff=90, verbose=True):
    """识别纠错：与库中句子高度相似时，用库里的日文写法（修同音错字、补漏字）"""
    load()
    if not _JA:
        return segs
    fixed = 0
    for s in segs:
        t = s.get("text", "").strip()
        if len(t) < 4 or re.search(r"[A-Za-z]{4,}", t):
            continue
        r = lookup(t, cutoff=cutoff)
        if not r:
            continue
        ja, zh, score = r
        ok_zh = _zh_usable(ja, zh, score)
        if _norm(ja) == _norm(t):
            if ok_zh:
                s["tm"] = zh       # 日文本来就对，直接用现成译文
        elif abs(len(_norm(ja)) - len(_norm(t))) <= 4:
            s["text"] = ja
            if ok_zh:
                s["tm"] = zh
            fixed += 1
    if verbose and fixed:
        print(f"[*] 记忆库纠错：{fixed} 处改用字幕库原句")
    return segs
