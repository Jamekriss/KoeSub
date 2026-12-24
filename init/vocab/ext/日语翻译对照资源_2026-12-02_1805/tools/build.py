#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日语翻译对照资源工具箱 —— 把开源词典/平行语料接进 GalTransl / SubAuto / LoRA 微调

用法（在本目录的上级执行，或用绝对路径）：
  python tools/build.py pairs                      # 拼装 Tatoeba 日中对照句库
  python tools/build.py finetune [--limit 20000]  # 句库 -> LoRA 微调 JSONL
  python tools/build.py thesaurus                 # 开源日中词库 -> 通用GPT字典候选
  python tools/build.py dicts --project Medalist  # 词表 -> GalTransl 三字典 + SubAuto terms
  python tools/build.py fewshot "逃げるな" [-k 5] # 检索相似句对，生成 few-shot 片段
  python tools/build.py html                      # 生成离线查询台 HTML

所有输入输出默认 UTF-8，无第三方依赖（标准库即可）。
"""
import argparse
import bz2
import csv
import json
import os
import re
import sys
from difflib import SequenceMatcher

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
DICTS = os.path.join(ROOT, "dicts")
TOOLS = os.path.join(ROOT, "tools")


def log(*a):
    print("[build]", *a, flush=True)


def open_text(path):
    """兼容 .bz2 / 普通文本，UTF-8。"""
    if path.endswith(".bz2"):
        return bz2.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, "r", encoding="utf-8", errors="replace")


def load_sentences(path):
    """Tatoeba per_language 句子文件：ID<TAB>lang<TAB>text 或 ID<TAB>text。"""
    out = {}
    with open_text(path) as f:
        for line in f:
            line = line.rstrip("\n").rstrip("\r")
            if not line or line.startswith("#"):
                continue
            cols = line.split("\t")
            if len(cols) >= 3:
                sid, text = cols[0], "\t".join(cols[2:])
            elif len(cols) == 2:
                sid, text = cols[0], cols[1]
            else:
                continue
            out[sid] = text.strip()
    return out


# ---------------------------------------------------------------- pairs
def cmd_pairs(_args):
    links = os.path.join(DATA, "jpn-cmn_links.tsv.bz2")
    ja_p = os.path.join(DATA, "jpn_sentences.tsv.bz2")
    zh_p = os.path.join(DATA, "cmn_sentences.tsv.bz2")
    for p in (links, ja_p, zh_p):
        if not os.path.exists(p):
            log("缺少文件：", p)
            log("请先下载：https://downloads.tatoeba.org/exports/per_language/jpn/ 与 .../cmn/")
            sys.exit(2)

    log("载入日语句子…")
    ja = load_sentences(ja_p)
    log("日语句子", len(ja))
    log("载入中文句子…")
    zh = load_sentences(zh_p)
    log("中文句子", len(zh))

    out_path = os.path.join(DATA, "日中对照句库_Tatoeba.tsv")
    seen = set()
    n = 0
    with open_text(links) as f, open(out_path, "w", encoding="utf-8", newline="") as w:
        for line in f:
            cols = line.rstrip("\r\n").split("\t")
            if len(cols) < 2:
                continue
            a, b = ja.get(cols[0]), zh.get(cols[1])
            if not a or not b:
                continue
            # 过滤：过长、过短、纯符号、同文、重复
            if len(a) > 120 or len(b) > 120 or len(a) < 2 or len(b) < 2:
                continue
            if a == b or (a, b) in seen:
                continue
            if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", a):
                continue
            if not re.search(r"[\u4e00-\u9fff]", b):
                continue
            seen.add((a, b))
            w.write(a.replace("\t", " ").replace("\n", " ") + "\t" +
                    b.replace("\t", " ").replace("\n", " ") + "\n")
            n += 1
    log("输出", out_path, "共", n, "句对")
    log("许可：Tatoeba CC BY 2.0 —— 用于训练/发布请保留署名")


def load_pairs(path=None):
    path = path or os.path.join(DATA, "日中对照句库_Tatoeba.tsv")
    pairs = []
    if not os.path.exists(path):
        return pairs
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            cols = line.rstrip("\r\n").split("\t")
            if len(cols) >= 2:
                pairs.append((cols[0], cols[1]))
    return pairs


# ------------------------------------------------------------- finetune
def cmd_finetune(args):
    pairs = load_pairs()
    if not pairs:
        log("句库为空，先跑 pairs")
        sys.exit(2)
    if args.limit:
        pairs = pairs[:args.limit]
    out_path = os.path.join(DATA, "日中对照句库_微调样本.jsonl")
    with open(out_path, "w", encoding="utf-8") as w:
        for ja, zh in pairs:
            if args.format == "chat":
                row = {"messages": [
                    {"role": "system", "content": "你是日译中翻译器。只输出简体中文译文，保持人名、专名与术语一致，不解释、不加注。"},
                    {"role": "user", "content": ja},
                    {"role": "assistant", "content": zh},
                ]}
            else:
                row = {
                    "instruction": "将以下日语翻译成简体中文，保持人名与术语准确，只输出译文。",
                    "input": ja,
                    "output": zh,
                }
            w.write(json.dumps(row, ensure_ascii=False) + "\n")
    log("输出", out_path, len(pairs), "条，格式", args.format)
    log("LLaMA-Factory: dataset_info.json 里把该文件登记为 alpaca/sharegpt 格式即可")


# ------------------------------------------------------------ thesaurus
BAD_KEY = re.compile(r"[()（）～~／/\[\]【】＋+＋ 　:：;；,、。…]")
BAD_GLOSS = re.compile(r"(表示|构成|前接|接续|语法|句型|例句|［|\(接|用法说明)")


def cmd_thesaurus(_args):
    src = os.path.join(DATA, "日中词库_final.json")
    if not os.path.exists(src):
        log("缺少", src)
        sys.exit(2)
    d = json.load(open(src, encoding="utf-8"))
    rows = []
    for k, v in d.items():
        if not isinstance(v, str):
            continue
        k, v = k.strip(), v.strip()
        if not (1 <= len(k) <= 10) or BAD_KEY.search(k):
            continue
        if not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", k):
            continue
        if not (2 <= len(v) <= 28) or "\n" in v or BAD_GLOSS.search(v):
            continue
        # 释义里含大量标点的语法条目剔除
        if v.count("，") + v.count("；") + v.count("：") > 2:
            continue
        rows.append((k, v))
    rows.sort(key=lambda x: len(x[0]))
    out = os.path.join(DICTS, "通用GPT字典_候选.tsv")
    with open(out, "w", encoding="utf-8", newline="") as w:
        w.write("# 从 Japanese-Chinese-thesaurus (Unlicense) 自动筛出的「单词型」词条\n")
        w.write("# 用法：人工挑出「总是翻错的词」再粘进 项目GPT字典.txt，不要整表塞进去\n")
        w.write("# 日文\t中文\t解释(可留空)\n")
        for k, v in rows:
            w.write(k + "\t" + v + "\t\n")
    log("输出", out, len(rows), "条候选（原库", len(d), "条）")
    log("警告：GalTransl 官方明确说别什么词都加，只加角色设定和总翻错的词")


# ---------------------------------------------------------------- dicts
def cmd_dicts(args):
    src = os.path.join(DICTS, "词表_模板.tsv")
    if not os.path.exists(src):
        log("缺少", src)
        sys.exit(2)
    proj = args.project
    gpt, pre, post, terms = [], [], [], []
    with open(src, "r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if not line or line.startswith("#"):
                continue
            cols = line.split("\t")
            if len(cols) < 4:
                continue
            jp, cn, note, kind = (c.strip() for c in cols[:4])
            if not jp:
                continue
            if kind in ("name", "term"):
                gpt.append("\t".join([jp, cn, note]).rstrip("\t"))
            elif kind == "fix":
                pre.append(jp + "\t" + cn)
                terms.append(jp + "=" + cn)
            elif kind == "post":
                post.append(jp + "\t" + cn)
            elif kind == "cond":
                # jp 字段写 判断位置|判断词，cn 字段写 查找词|替换词
                pos, cond = (jp.split("|", 1) + [""])[:2]
                find, repl = (cn.split("|", 1) + [""])[:2]
                post.append("\t".join([pos, cond, find, repl]))
    files = {
        proj + "_项目GPT字典.txt": gpt,
        proj + "_项目字典_译前.txt": pre,
        proj + "_项目字典_译后.txt": post,
        proj + "_terms.txt": terms,
    }
    for name, rows in files.items():
        p = os.path.join(DICTS, name)
        with open(p, "w", encoding="utf-8") as w:
            w.write("\n".join(rows) + ("\n" if rows else ""))
        log("写出", name, len(rows), "行")
    log("GalTransl：把 项目GPT字典.txt / 项目字典_译前.txt / 项目字典_译后.txt 放进项目目录")
    log("SubAuto：--fix-file " + os.path.join(DICTS, proj + "_terms.txt"))


# --------------------------------------------------------------- fewshot
def bigrams(s):
    s = re.sub(r"\s+", "", s)
    return set(s[i:i + 2] for i in range(len(s) - 1)) or {s}


def cmd_fewshot(args):
    pairs = load_pairs()
    if not pairs:
        log("句库为空，先跑 pairs")
        sys.exit(2)
    q = args.text
    qb = bigrams(q)
    scored = []
    for ja, zh in pairs:
        b = bigrams(ja)
        inter = len(qb & b)
        if inter == 0:
            continue
        cover = inter / max(1, min(len(qb), len(b)))
        ratio = SequenceMatcher(None, q, ja).ratio()
        scored.append((cover * 0.7 + ratio * 0.3, ja, zh))
    scored.sort(reverse=True)
    top = scored[:args.k]
    print("# few-shot 参考句对（来自 Tatoeba 日中句库，CC BY 2.0）")
    print("# 可粘进 GalTransl 的 GPT 字典解释里，或作为 prompt 示例")
    for _, ja, zh in top:
        print("日文: " + ja)
        print("中文: " + zh)
        print("---")
    if not top:
        log("没有相似句对，句库可能太小；换一句口语短句试试")


# --------------------------------------------------------------- simplify
def cmd_simplify(_args):
    """Tatoeba 的 cmn 句子混有繁体，转成简体再用于简体中文字幕训练。"""
    try:
        from opencc import OpenCC
        cc = OpenCC("t2s")
    except Exception:
        log("需要安装：pip install opencc-python-reimplemented")
        log("装好后重跑：python tools/build.py simplify")
        sys.exit(3)
    src = os.path.join(DATA, "日中对照句库_Tatoeba.tsv")
    out = os.path.join(DATA, "日中对照句库_Tatoeba_简体.tsv")
    pairs = []
    with open(src, "r", encoding="utf-8") as f, open(out, "w", encoding="utf-8") as w:
        for line in f:
            cols = line.rstrip("\r\n").split("\t")
            if len(cols) < 2:
                continue
            ja, zh = cols[0], cc.convert(cols[1])
            w.write(ja + "\t" + zh + "\n")
            pairs.append((ja, zh))
    jl = os.path.join(DATA, "日中对照句库_微调样本_简体.jsonl")
    with open(jl, "w", encoding="utf-8") as w:
        for ja, zh in pairs:
            w.write(json.dumps({"instruction": "将以下日语翻译成简体中文，保持人名与术语准确，只输出译文。",
                                "input": ja, "output": zh}, ensure_ascii=False) + "\n")
    log("输出", out, "与", jl, "共", len(pairs), "条（已转简体）")


# ------------------------------------------------------------------ html
HTML_TMPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>日中对照查询台 · 本地离线</title>
<style>
:root{--bg:#111318;--panel:#1a1e26;--panel2:#222733;--line:#2e3542;--txt:#e6e9ef;--dim:#99a2b3;--ja:#7cc4ff;--zh:#ff9d7a;--acc:#8bd5a0}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);font:14px/1.6 "Microsoft YaHei","Segoe UI",sans-serif}
header{padding:18px 24px;border-bottom:1px solid var(--line);background:var(--panel)}
h1{margin:0;font-size:19px;font-weight:600}header p{margin:6px 0 0;color:var(--dim);font-size:12px}
.wrap{max-width:1100px;margin:0 auto;padding:20px 24px 60px}
.bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:14px}
input[type=text]{flex:1;min-width:260px;padding:10px 14px;background:var(--panel2);border:1px solid var(--line);border-radius:8px;color:var(--txt);font-size:14px;outline:none}
input[type=text]:focus{border-color:var(--acc)}
button{padding:9px 14px;background:var(--panel2);border:1px solid var(--line);border-radius:8px;color:var(--txt);cursor:pointer}
button:hover{border-color:var(--acc)}button.on{border-color:var(--acc);color:var(--acc)}
.stat{color:var(--dim);font-size:12px;margin:0 0 14px}
.row{display:grid;grid-template-columns:1fr 1fr;gap:12px;padding:10px 14px;background:var(--panel);border:1px solid var(--line);border-radius:8px;margin-bottom:8px}
.row:hover{border-color:#3d4757}.ja{color:var(--ja)}.zh{color:var(--zh)}.tag{font-size:11px;color:var(--dim);display:block;margin-bottom:2px}
.empty{text-align:center;color:var(--dim);padding:50px}
mark{background:#5a4a1e;color:#ffe9a8;border-radius:2px}
@media(max-width:700px){.row{grid-template-columns:1fr}}
</style>
</head>
<body>
<header><h1>日中对照查询台</h1>
<p>离线单文件 · 词典 __NW__ 条（Japanese-Chinese-thesaurus / Unlicense）+ 句对 __NP__ 条（Tatoeba / CC BY 2.0）· 数据内嵌，无需联网</p></header>
<div class="wrap">
<div class="bar">
  <input type="text" id="q" placeholder="输入日文或中文，例：神崎 / 滑冰 / 逃げるな / 谢谢" autofocus>
  <button id="bAll" class="on" data-t="all">全部</button>
  <button id="bWord" data-t="word">词典</button>
  <button id="bPair" data-t="pair">句库</button>
  <button id="bCopy">复制结果</button>
  <button id="bExport">导出 TSV</button>
</div>
<p class="stat" id="stat"></p>
<div id="list"></div>
</div>
<script>
const WORDS=__WORDS__, PAIRS=__PAIRS__;
let type="all", hits=[];
const $=id=>document.getElementById(id);
function esc(s){return String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function hl(s,q){if(!q)return esc(s);const i=s.toLowerCase().indexOf(q.toLowerCase());if(i<0)return esc(s);return esc(s.slice(0,i))+'<mark>'+esc(s.slice(i,i+q.length))+'</mark>'+esc(s.slice(i+q.length))}
function render(){
  const q=$("q").value.trim(), lim=200;
  hits=[];
  const pool=[];
  if(type!=="pair")WORDS.forEach(w=>pool.push(["word",w[0],w[1]]));
  if(type!=="word")PAIRS.forEach(p=>pool.push(["pair",p[0],p[1]]));
  for(const [t,a,b] of pool){
    if(q && a.toLowerCase().indexOf(q.toLowerCase())<0 && b.toLowerCase().indexOf(q.toLowerCase())<0)continue;
    hits.push([t,a,b]);if(hits.length>=lim)break;
  }
  $("stat").textContent="命中 "+hits.length+" 条"+(q?("（关键词："+q+"）"):"")+(hits.length>=lim?" · 仅显示前 "+lim+" 条，缩小关键词看更多":"")+" · 词典可直接粘进 GalTransl GPT 字典";
  $("list").innerHTML=hits.length?hits.map(([t,a,b])=>
    '<div class="row"><div><span class="tag">日文 · '+(t==="word"?"词条":"句对")+'</span><span class="ja">'+hl(a,q)+'</span></div>'+
    '<div><span class="tag">中文</span><span class="zh">'+hl(b,q)+'</span></div></div>').join("")
    :'<div class="empty">没有匹配结果。换个词，或点「全部」。</div>';
}
$("q").addEventListener("input",render);
document.querySelectorAll("[data-t]").forEach(b=>b.addEventListener("click",()=>{
  type=b.dataset.t;document.querySelectorAll("[data-t]").forEach(x=>x.classList.remove("on"));b.classList.add("on");render();}));
$("bCopy").addEventListener("click",()=>{navigator.clipboard.writeText(hits.map(h=>h[1]+"\t"+h[2]).join("\n")).then(()=>$("stat").textContent="已复制 "+hits.length+" 行到剪贴板")});
$("bExport").addEventListener("click",()=>{
  const blob=new Blob(["\ufeff"+hits.map(h=>h[1]+"\t"+h[2]).join("\n")],{type:"text/tab-separated-values"});
  const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="日中对照_筛选结果.tsv";a.click();});
render();
</script>
</body></html>
"""


def cmd_html(_args):
    words = []
    src = os.path.join(DATA, "日中词库_final.json")
    if os.path.exists(src):
        for k, v in json.load(open(src, encoding="utf-8")).items():
            if isinstance(v, str) and v.strip():
                words.append([k, v.strip().replace("\n", " ")])
    pairs = [list(p) for p in load_pairs()]
    html = (HTML_TMPL
            .replace("__WORDS__", json.dumps(words, ensure_ascii=False).replace("</", "<\\/"))
            .replace("__PAIRS__", json.dumps(pairs, ensure_ascii=False).replace("</", "<\\/"))
            .replace("__NW__", str(len(words)))
            .replace("__NP__", str(len(pairs))))
    out = os.path.join(ROOT, "日中对照查询台.html")
    with open(out, "w", encoding="utf-8") as w:
        w.write(html)
    log("输出", out, "词典", len(words), "条 / 句对", len(pairs), "条")
    log("双击即可离线打开，无外部依赖")


def main():
    ap = argparse.ArgumentParser(description="日语翻译对照资源工具箱")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("pairs", help="拼装 Tatoeba 日中对照句库")
    p = sub.add_parser("finetune", help="句库 -> 微调 JSONL")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--format", choices=["alpaca", "chat"], default="alpaca")
    sub.add_parser("thesaurus", help="词库 -> 通用GPT字典候选")
    p = sub.add_parser("dicts", help="词表 -> GalTransl 字典 + terms.txt")
    p.add_argument("--project", default="Medalist")
    p = sub.add_parser("fewshot", help="检索相似句对")
    p.add_argument("text")
    p.add_argument("-k", type=int, default=5)
    sub.add_parser("simplify", help="Tatoeba 中文繁体转简体（需 opencc）")
    sub.add_parser("html", help="生成离线查询台 HTML")
    args = ap.parse_args()
    if not args.cmd:
        ap.print_help()
        return
    {"pairs": cmd_pairs, "finetune": cmd_finetune, "thesaurus": cmd_thesaurus,
     "dicts": cmd_dicts, "fewshot": cmd_fewshot, "simplify": cmd_simplify,
     "html": cmd_html}[args.cmd](args)


if __name__ == "__main__":
    main()
