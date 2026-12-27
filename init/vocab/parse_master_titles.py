# -*- coding: utf-8 -*-
"""严格按个人番名总表格式解析番名/本子名（KOESUB_TITLE_TXT 指定源文件）：
- 动漫行：标题[别名][日文][英文/罗马名] YYYY年MM月DD日 共N集
- 本子行：中文名 / 中文别名 / [作者]日文名 / [作者][日文名] / (C93)[作者]日文名(原作)[中国翻訳] / [Roman Author] Roman Title (Series) [Chinese]
  末尾用多空格/Tab 跟 tag 或台词，一律截掉。
输出：
  titles_master_reference.tsv  所有条目+别名 (group_id, kind, canonical, alias, lang, year, episodes, source_line)
  anime_titles.tsv / anime_series.json / alias_index.json
  extra_title_pairs.tsv / extra_title_entries.json / extra_alias_index.json
"""
import csv, json, os, re, sys, unicodedata, collections
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(os.environ.get("KOESUB_TITLE_TXT", ROOT / "data" / "titles_master.txt"))
OUT = Path(os.environ.get("KOESUB_TITLES_OUT", ROOT / "init" / "vocab" / "titles"))

YEAR_RE = re.compile(r"((?:19|20)\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
YEAR_ALT_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
ANIME_GROUP_RE = re.compile(r"字幕组|字幕組|字幕社|汉化组|漢化組|发布组|發佈組|创立|成立|招募|翻译质量|工作室|字幕组$|同人社团|联合制作|聯合制作|動研|动研|事务所|事務所|电视台|電視台|制作公司|製作公司|有限公司|株式会社|遊戲名|游戏名|bgm:|官网|官網|mediabank|person/\d+/works")
META_SEG_RE = re.compile(r"^(?:(?:日文|中文|英文|遊戲|游戏|原名|罗马|羅馬)(?:名|名称|名稱)?|别名|別名|又译|譯名|罗马名|羅馬名|罗马音|类型|類型|作者|原作|社名|品牌|公司|名称|名稱)\s*[:：]")
GENERIC_TITLE_RE = re.compile(r"^(?:Motion Comic(?: Version)?|Comic(?: Version)?|The Animation|TV|OVA|OAD|SP|Movie|Special|Version|Episode\s*\d+|Vol\.?\s*\d+)$", re.I)
EP_RE = re.compile(r"(?:共|全)\s*(\d+)(?:\s*[\[【][^\]】]*[\]】])?\s*[集话話]")
KANA = re.compile(r"[\u3040-\u30ff]")
HAN = re.compile(r"[\u3400-\u9fff]")
LATIN = re.compile(r"[A-Za-z]")
BRACKET_RE = re.compile(r"【([^】]{1,300})】|\[([^\[\]]{1,300})\]|■([^■]{1,300})■")
TAG_WORDS = set("""无修正 無修正 汉化 漢化 中文 高清 合集 全彩 彩色 黑白 同人 成年 漫画 漫畫 動画 动画 完整版 完结 连载 修正版 有修正 中文字幕 中字 字幕 生肉 熟肉 未删减 无删减 里番 表番 全集 第一季 第二季 剧集 全集打包 高清版 修复版 蓝光 无码 有码 豆瓣 电影 电视剧 动画片 番剧 新番 老番 剧场版 特别篇 番外篇 总集篇 本篇 续作 新作 作品 内容 介绍 简介 图片 海报 萝莉 白丝 黑丝 贫乳 群交 自慰 痴女 巨乳 师生 校园 校服 野外露出 眼镜 双马尾 护士 纯爱 御姐 丝袜 啊嘿颜 乱伦 兄妹 魔法少女 扶她 百合 催眠洗脑 重口慎入 彩色本 修女 丝袜 黑丝 奶牛 奶牛 泳装 肛交 调教 凌辱 强迫 轮奸 药物 时间停止 透明 分身 变身 性转 TS 触手 兽耳 猫耳 母女 姐妹 姐弟 兄妹 家庭 家族 邻居 同学 同事 上司 下属 陌生人 亲戚 奴隶 主人 宠物 妖怪 神明 女神 圣女 巫女 祭司 国王 王女 贵族 冒险者 战士 法师 牧师 射箭 武器 魔法 技能 道具 药水 诅咒 契约 封印 仪式 献祭 召唤 转生 穿越 异世界 转生 异世界 现代 未来 科幻 奇幻 日常 恋爱 喜剧 悲剧 悬疑 恐怖 猎奇 重口 后宫 甜蜜 治愈 致郁 温馨 搞笑 战争 战斗 冒险 旅行 偶像 音乐 料理 运动 竞技 游戏 现实 虚拟 梦境 妄想 回忆 记忆 时间 空间 平行世界 轮回 重生 死亡 复活 永生 青春 成长 暗黑 血腥 暴力 惊悚 推理 犯罪 复仇 背叛 欺骗 阴谋 权力 欲望 爱 恨 情色""".split())
CREDIT = re.compile(r"中国翻訳|中国翻译|中國翻譯|汉化|漢化|翻訳|翻译|翻譯|字幕组|字幕組|汉化组|漢化組|扫图|掃圖|嵌字|修图|修圖|个人|個人|机翻|機翻|生肉|熟肉|官方|组$|組$|Chinese|Digital|DL版|Decensored|Censored|Uncensored|Incomplete|ページ欠落|Rookie|rokies|rookies|作品|自购|自購|限定|特典|無修|无修|有修|完結|连载|連載", re.I)
CREDIT_EXACT = re.compile(r"^(?:C\d{2,3}|COMIC.*|.*?(?:漢化|汉化|翻訳|翻译|Chinese|Digital|DL版|無修正|有修正|Decensored|Censored|Incomplete|ページ欠落|杂志|雜誌|Vol\.?\s*\d+.*|.*\d{4}年\d{1,2}月号.*))$", re.I)
CIRCLE = re.compile(r"^c\d{2,3}$", re.I)
JUNK_SEG = re.compile(r"^(?:https?://|www\.)|第\s*\d+\s*页|^「|^『|」$|』$")

def norm(s):
    s = unicodedata.normalize("NFKC", str(s or "")).strip()
    s = re.sub(r"\s+", " ", s)
    return s.strip(" \t\r\n/\\|,，;；:：-—–_=+~～#＃*※")

def lang_of(s):
    k = len(KANA.findall(s)); h = len(HAN.findall(s)); l = len(LATIN.findall(s))
    if k > 0 and (h > 0 or l == 0): return "ja"
    if l > 0 and h == 0 and k == 0: return "latin"
    if h > 0 and l > 0: return "mixed"
    if h > 0: return "han"
    if l > 0: return "latin"
    return "other"

def clean_segment(seg):
    seg = unicodedata.normalize("NFKC", seg or "")
    seg = seg.replace("\u3000", " ")
    # 先用原始空格/Tab 切掉尾部 >=2 空格/Tab 分隔的 tag/台词，再压缩空格
    seg = re.split(r"\t|\s{2,}", seg)[0].strip()
    seg = re.sub(r"[ \t]+", " ", seg)
    # 去掉圆括号/Circle/杂志/credit 标签
    seg = re.sub(r"\(C\d{2,3}\)", "", seg, flags=re.I)
    seg = re.sub(r"\[[^\]]*(?:" + CREDIT.pattern + r")[^\]]*\]", "", seg, flags=re.I)
    # 多级 [作者][标题] 结构：去掉首个作者括号，保留后面的标题
    m = re.match(r"^\s*\[[^\[\]]+\]\s*\[([^\[\]]+)\]", seg)
    if m:
        seg = m.group(1)
    else:
        # [作者]标题 / 【作者】标题
        m2 = re.match(r"^\s*(?:\[[^\[\]]+\]|【[^】]+】)\s*(.+)$", seg)
        if m2:
            seg = m2.group(1)
    # 去掉开头/结尾残缺的杂志/圆括号尾巴
    seg = re.sub(r"^\s*[\(（][^()（）]*(?:コミック|COMIC|Vol\.?|第?\d+号|号|年\d{1,2}月号?|アンソロジー| anthology)[^()（）]*[\)）]\s*", "", seg, flags=re.I)
    seg = re.sub(r"^[^()（）]{0,40}(?:コミック|COMIC|Vol\.?|第?\d+号|年\d{1,2}月号)[^()（）]{0,40}[)）]\s*", "", seg, flags=re.I)
    seg = re.sub(r"\s*[\(（][^()（）]*(?:コミック|COMIC|Vol\.?|#\d+|号|年\d{1,2}月|シリーズ|原作|アンソロジー)[^()（）]*$", "", seg, flags=re.I)
    # 去掉开头 【】[] ●■◆ 等
    seg = seg.strip()
    for _ in range(3):
        seg = re.sub(r"^[\[【(（●■◆★☆\s]+", "", seg)
        seg = re.sub(r"[\]】)）●■◆★☆\s]+$", "", seg)
    # 去掉末尾 (原作/杂志/系列) 括号说明
    seg = re.sub(r"\s*[\(（][^()（）]{0,60}(?:COMIC|コミック|原作|シリーズ|系列|Vol|vol|第\d+巻|号|増刊|增刊|アンソロジー| anthology)[^()（）]{0,60}[\)）]\s*$", "", seg)
    # 去掉明确 credit 括号内容（含多语言译本标记/译者/图源）
    seg = re.sub(r"[\(（][^()（）]*(?:中国翻訳|中国翻译|漢化|汉化|Chinese|English|Russian|French|Italian|Spanish|Korean|Portuguese|German|Japanese|Thai|Vietnamese|Indonesian|Polish|Dutch|Turkish|Arabic|Digital|DL版|Decensored|Censored|Incomplete|頁欠落|ページ欠落|Colorized|Translations|shaddy|Gagak)[^()（）]*[\)）]", "", seg, flags=re.I)
    # 去掉方括号/花括号里的译本标记、译者名、图源站（保留 [前篇] 这类非拉丁标题）
    seg = re.sub(r"[\[【][^\[\]【】]*(?:中国翻訳|中国翻译|漢化|汉化|Chinese|English|Russian|French|Italian|Spanish|Korean|Portuguese|German|Japanese|Thai|Vietnamese|Indonesian|Polish|Dutch|Turkish|Arabic|Digital|DL版|Decensored|Censored|Incomplete|頁欠落|ページ欠落|Colorized|Translations|shaddy|Gagak|Team|moe)[^\[\]【】]*[\]】]", " ", seg, flags=re.I)
    seg = re.sub(r"[\[【][A-Za-z0-9_\-+. ]{2,30}[\]】]", " ", seg)  # [shaddy746] [ SevenTranslations]
    seg = re.sub(r"\{[^{}]*\}", " ", seg)  # {douyin-moe.us}
    seg = re.sub(r"\s*=\s*[A-Za-z][A-Za-z0-9_. ]{1,30}$", "", seg)  # =Team Vanilla
    seg = norm(seg)
    seg = trim_unmatched_parens(seg)
    # 去掉标题末尾用单个空格粘上的 tag（如 "... 萝莉"）
    toks = seg.split(" ")
    while len(toks) > 1 and toks[-1] in TAG_WORDS:
        toks.pop()
    seg = " ".join(toks).strip()
    # 去掉残留的尾部杂志/卷号括号
    for _ in range(2):
        seg = re.sub(r"\s*[\(（][^()（）]*(?:コミック|COMIC|Vol\.?|号|月号|原作|シリーズ|アンソロジー)[^()（）]*[\)）]\s*$", "", seg, flags=re.I).strip()
    # 去掉尾部标签/作者括号（[カラー化] [中文] [もすまん] 等），保留 [前篇]/[后篇] 这类正篇标记
    KEEP_BR = {"前篇", "后篇", "後篇", "前編", "後編", "上篇", "下篇", "上巻", "下巻", "前", "后", "上", "下"}
    for _ in range(3):
        m = re.search(r"\s*[\[【]([^\[\]【】]{1,24})[\]】]\s*$", seg)
        if not m or m.group(1).strip() in KEEP_BR:
            break
        seg = seg[:m.start()].strip()
    return seg

def clean_segments(seg):
    """按 | / ｜ 拆成多个双语标题，再逐个清洗；避免把 `日文|中文` 合成一条别名。"""
    raw = unicodedata.normalize("NFKC", seg or "").replace("｜", "|")
    parts = [p for p in re.split(r"\s*\|\s*", raw) if p.strip()]
    if len(parts) <= 1:
        t = clean_segment(seg)
        return [t] if t else []
    out = []
    for p in parts:
        out.extend(clean_segments(p))
    return out

def trim_unmatched_parens(s):
    s = s.strip().replace("{", "").replace("}", "")
    # 残缺的 [作者] 右括号残片：Taniguchi-san] 标题 → 标题
    if "[" not in s and "]" in s:
        s = s[s.index("]") + 1:].strip()
    # 去掉开头孤立的右括号
    while s and s[0] in ")]）】": s = s[1:].strip()
    stack = []
    for i, ch in enumerate(s):
        if ch in "(（[【": stack.append(i)
        elif ch in ")）]】":
            if stack: stack.pop()
            else: s = s[:i].strip(); break
    if stack:
        s = s[:stack[0]].strip()
    return re.sub(r"[\(（\[【\s]+$", "", s).strip(" -~〜")

def valid_title(s):
    if not s or len(s) < 2 or len(s) > 90: return False
    if META_SEG_RE.match(s): return False
    if GENERIC_TITLE_RE.match(s): return False
    if re.match(r"^(?:中文|日文|英文|原名|别名|別名|罗马|羅馬|片名|译名|譯名|名称|名稱|类型|類型|作者|原作|社|品牌|公司)\s*[:：]", s): return False
    if s in TAG_WORDS: return False
    if re.fullmatch(r"[\d\W_]+", s): return False
    if re.fullmatch(r"(?:19|20)\d{2}", s): return False
    if re.fullmatch(r"\d{1,4}\s*[Pp]?", s): return False
    if re.fullmatch(r"(?:PC|TV|GAL|掌机|主机|安卓|手机)?(?:游戏|遊戲|动画|動畫|漫画|漫畫|里番|表番|新番|番剧|番劇|作品|系列)", s, re.I): return False
    if JUNK_SEG.search(s): return False
    if CREDIT.search(s) or "字幕" in s: return False
    # 纯格式/资源词
    if re.fullmatch(r"(?:BD|DVD|BDRip|BDRemux|HDTV|WEBRip|TV|OVA|OAD|SP|MOVIE|MUSIC|Original Sound Track|OST|BGM|OP|ED|1080p|720p|4K)", s, re.I): return False
    # 必须含汉字/假名/拉丁字母中至少之一
    if not (HAN.search(s) or KANA.search(s) or LATIN.search(s)): return False
    # 含过多 slash 的 tag 串
    if s.count("/") >= 2 and len(s) <= 30: return False
    return True

def split_slash(seg_text):
    """按括号外 / 分割；数字间的 /（如 1/2）不切。"""
    out, buf, depth = [], [], 0
    i = 0
    while i < len(seg_text):
        ch = seg_text[i]
        if ch in "[【(": depth += 1
        elif ch in "]】)": depth = max(0, depth - 1)
        if ch in "/／" and depth == 0:
            prev = seg_text[i-1] if i > 0 else ""
            nxt = seg_text[i+1] if i+1 < len(seg_text) else ""
            if prev.isdigit() and nxt.isdigit():
                buf.append(ch)
            else:
                out.append("".join(buf)); buf = []
        else:
            buf.append(ch)
        i += 1
    out.append("".join(buf))
    return out

META_PREFIX = re.compile(r"^\s*(?:(?:日文|中文|英文|遊戲|游戏|原名)(?:名|名称|名稱)?|别名|別名|罗马名|羅馬名|罗马音|单位|單位|形式|类型|類型|简称|簡稱|全称|全稱|注|备注|備註|说明|說明|码率|碼率|价格|價格|颜色|顏色|文件|总码率|总碼率|比特率|数据率|分辨率|帧率|音轨|字幕)\s*[:：]")

def parse_anime_line(raw, lineno):
    line = raw.strip()
    if ANIME_GROUP_RE.search(line):
        return None
    ym = YEAR_RE.search(line) or YEAR_ALT_RE.search(line)
    em = EP_RE.search(line)
    if not ym and not em: return None
    if not BRACKET_RE.search(line):
        return None
    if META_PREFIX.match(line):
        return None
    # 说明性长句（含句号/逗号等）不是条目
    pre = line[: (ym.start() if ym else em.start())]
    if len(pre) > 800:
        return None
    if re.search(r"[。；;]", pre) and not re.search(r"[\[\]【】]", pre):
        return None
    # 截断：日期/集数之后全忽略；标题区取前面
    cut = ym.start() if ym else em.start()
    title_area = line[:cut].strip()
    title_area = re.sub(r"\s*[（(][^）)]{0,120}[）)]\s*$", "", title_area).strip()
    title_area = title_area.strip(" ■●▲◆★☆√")
    if len(title_area) < 2: return None
    # 若标题区里还有 tag 尾巴（多空格后），截掉
    parts = re.split(r"\t|\s{2,}", title_area)
    if len(parts) > 1:
        # 保留含括号或看起来像标题的前段
        title_area = parts[0].strip()
    brackets = []
    for m in BRACKET_RE.finditer(title_area):
        for t in clean_segments(next(g for g in m.groups() if g is not None)):
            if valid_title(t): brackets.append(t)
    first = BRACKET_RE.search(title_area)
    lead_raw = title_area[:first.start()] if first else title_area
    cands = []
    for t in clean_segments(lead_raw):
        if valid_title(t): cands.append(t)
    cands.extend(brackets)
    # 去重
    seen=set(); titles=[]
    for t in cands:
        k=t.lower()
        if k in seen: continue
        seen.add(k); titles.append(t)
    if not titles: return None
    # canonical 选纯中文
    canon = next((t for t in titles if lang_of(t)=="han"), None) or \
            next((t for t in titles if not KANA.search(t)), None) or titles[0]
    return {"kind":"anime","canonical":canon,"aliases":titles,
            "year": int(ym.group(1)) if ym else None,
            "episodes": int(em.group(1)) if em else None,
            "type": "剧场版/OVA" if re.search(r"剧场版|劇場版|Movie|\bOVA\b|\bOAD\b|特别篇|特別編|总集篇|總集篇|\bSP\b|短片|番外", title_area, re.I) else "TV",
            "line": lineno, "raw": line,
            "nsfw": bool(re.search(r"里番|3D里番|本子|R18|18禁|成人动画|エロアニメ|拔作|猛片", line))}

def parse_anime_plain(raw, lineno):
    """没有年份/集数、但符合 `中文名[别名][日文名][英文名]` 的番剧行。"""
    line = raw.strip()
    if not line or len(line) > 500: return None
    if ANIME_GROUP_RE.search(line) or META_PREFIX.match(line): return None
    natural = unicodedata.normalize("NFKC", line).replace("\u3000", " ")
    head = re.split(r"\t|\s{2,}", natural)[0].strip()
    if not head: return None
    # 去掉观看进度/备注括号
    head = re.sub(r"[【\[][^】\]]{0,24}(?:看到|看完|进度|已看|待看|未看)[^】\]]*[】\]]\s*", " ", head)
    # 最后一个方括号后面都是 tag 尾巴（可能紧贴单空格、含 /），直接截掉
    last = max(head.rfind("]"), head.rfind("】"))
    if last != -1:
        head = head[:last+1].strip()
    if not head: return None
    # 括号外若出现 "/" 则是本子斜杠格式，不归这里
    outside_tmp = BRACKET_RE.sub(" ", head)
    if "/" in outside_tmp or "／" in outside_tmp: return None
    first = BRACKET_RE.search(head)
    if not first: return None
    lead_raw = head[:first.start()]
    leads = [t for t in clean_segments(lead_raw) if valid_title(t)]
    if not leads: return None
    lead = leads[0]
    # 主标题区必须有汉字、不能是长说明句
    if len(lead) > 160 or not HAN.search(lead): return None
    if re.search(r"[。；;！!？?]", lead): return None
    brackets = []
    for m in BRACKET_RE.finditer(head):
        for t in clean_segments(next(g for g in m.groups() if g is not None)):
            if valid_title(t): brackets.append(t)
    if not brackets: return None
    if not any(KANA.search(t) or lang_of(t) == "latin" for t in brackets): return None
    titles = list(leads)
    for t in brackets:
        if t.lower() not in {x.lower() for x in titles}: titles.append(t)
    if len(titles) < 2: return None
    ym = re.search(r"((?:19|20)\d{2})\s*年", head)
    return {"kind":"anime","canonical":lead,"aliases":titles,
            "year": int(ym.group(1)) if ym else None,
            "episodes": None,
            "type": "剧场版/OVA" if re.search(r"剧场版|劇場版|Movie|\bOVA\b|\bOAD\b|特别篇|特別編|总集篇|總集篇|\bSP\b|短片|番外", head, re.I) else "TV",
            "line": lineno, "raw": raw.strip(),
            "nsfw": bool(re.search(r"里番|3D里番|本子|R18|18禁|成人动画|エロアニメ|拔作|猛片", line))}

PLATFORM_RE = re.compile(r"亚马逊|亞馬遜|AMZN|dアニメ|d动画|Netflix|プライム|U-NEXT|Hulu|Abema|Disney|BANDAI|Crunchyroll|bilibili|B站|巴哈|木棉花|Aniplex|Muse|Youtube", re.I)

def parse_slash_line(raw, lineno):
    line = raw.strip()
    if len(line) < 4: return None
    if META_PREFIX.match(line):
        return None
    if PLATFORM_RE.search(line):
        return None
    if "/" not in line and "／" not in line:
        return None
    # 去掉末尾 tag/台词尾巴：从 Tab 或多空格后开始，若尾部像 tag 就不再计入
    # 统一先把 Tab 转多空格，再找第一个 >=2 空格之后的尾巴
    line = line.replace("\t", "    ")
    # 逐个 >=2 空格检查：如果 tail 是后续 '/' 标题段（含假名/括号）则继续；否则在此截断 tag/台词
    for m in re.finditer(r"\s{2,}", line):
        head = line[:m.start()].strip()
        tail = line[m.end():].strip()
        if not head or not (("/" in head) or ("[" in head) or len(head) >= 4):
            continue
        if tail.startswith(("/", "／")) and (KANA.search(tail) or "[" in tail or "【" in tail):
            continue
        line = head
        break
    # 若不是 slash 格式且没有中日英混合结构，跳过
    segs = split_slash(line)
    segs = [s.strip() for s in segs if s.strip()]
    titles=[]; seen=set()
    for seg in segs:
        if len(segs) >= 3 and re.fullmatch(r"\s*[\[【][^\[\]【】]+[\]】]\s*", seg):
            continue  # 独立的 [作者/社团] 项
        subs = re.split(r"\s*\|\s*", seg) if "|" in seg else [seg]
        for sub in subs:
            for t in clean_segments(sub):
                if not valid_title(t): continue
                k=t.lower()
                if k in seen: continue
                seen.add(k); titles.append(t)
    if not titles: return None
    # 至少要有真正的日文假名标题，过滤科普/参数说明行
    has_ja = any(KANA.search(t) for t in titles)
    if not has_ja: return None
    has_zh = any(HAN.search(t) and not KANA.search(t) for t in titles)
    has_en = any(lang_of(t)=="latin" for t in titles)
    if not (has_zh or has_en):
        return None
    canon = next((t for t in titles if HAN.search(t) and not KANA.search(t)), None) or titles[0]
    return {"kind":"doujin","canonical":canon,"aliases":titles,"year":None,"episodes":None,"type":"","line":lineno,"raw":raw.strip()}

def parse_tail_line(raw, lineno):
    """尾部 21111-21476 的无 `/` 本子行：[作者]标题(中文)[中国翻訳] 或 中文名[日文名]。"""
    line = raw.strip()
    if not line or len(line) > 500:
        return None
    if re.fullmatch(r"[=\-+~_*\s]+", line):
        return None
    if META_PREFIX.match(line) or PLATFORM_RE.search(line):
        return None
    # 截断 >=2 空格/Tab 的 tag 尾巴（保留标题内部单空格）
    natural = unicodedata.normalize("NFKC", line).replace("\u3000", " ")
    head = re.split(r"\t|\s{2,}", natural)[0].strip()
    # 去掉行首 Comiket/杂志期数：(C99) (COMIC1☆15) (SUPER25)
    head = re.sub(r"^\s*[\(（](?:C\d{2,3}|COMIC[^()（）]*|SUPER\d+|\d+)[\)）]\s*", "", head, flags=re.I).strip()
    # 修补缺右括号的作者前缀：[作者 (社团) 标题
    m_bad = re.match(r"^\s*\[[^\[\]]{1,60}?\)\s+", head)
    if m_bad and "]" not in head[:m_bad.end()]:
        head = head[m_bad.end():].strip()
    if not head:
        return None
    if not KANA.search(head):
        return None
    titles = []
    def add(t):
        for x in clean_segments(t):
            if valid_title(x) and x.lower() not in {y.lower() for y in titles}:
                titles.append(x)

    # 圆括号里的中文译名/说明（排除 credit / 杂志 / 卷号）；只在作者/方括号之外的标题文本里找
    author_end = 0
    m_author = re.match(r"^\s*(?:\[[^\[\]]+\]|【[^】]+】)", head)
    if m_author:
        author_end = m_author.end()
    paren_scope = ""
    if author_end:
        rest = head[author_end:].strip()
        rest_for_paren = re.sub(r"[\[【][^\[\]【】]*[\]】]", " ", rest)
        paren_scope = rest_for_paren
        m2 = re.match(r"^[\[【]([^\[\]【】]+)[\]】]", rest)
        if m2:
            add(m2.group(1))
            rest = rest[m2.end():]
        # 去掉 [中国翻訳] 等 credit 括号
        rest = re.sub(r"[\[【][^\[\]【】]*(?:" + CREDIT.pattern + r")[^\[\]【】]*[\]】]", "", rest, flags=re.I)
        # 剩余括号标题（如英文名）
        for bm in re.finditer(r"[\[【]([^\[\]【】]+)[\]】]", rest):
            add(bm.group(1))
        rest = re.sub(r"[\[【][^\[\]【】]*[\]】]", " ", rest)
        pieces = split_slash(rest) if re.search(r"/\s*[\u3040-\u30ff]", rest) else [rest]
        for piece in pieces:
            for chunk in re.split(r"\s{2,}|(?<=[。！？!?])\s+", piece):
                if chunk.strip(): add(chunk)
    else:
        # 纯日文多段标题（无中文/英文）：按 / 拆段
        if "/" in head or "／" in head:
            for seg in split_slash(head):
                if seg.strip(): add(seg)
            paren_scope = ""
        else:
            # 中文名[日文名] 或 纯日文名
            for bm in BRACKET_RE.finditer(head):
                add(next(g for g in bm.groups() if g is not None))
            outside = BRACKET_RE.sub(" ", head)
            outside = re.sub(r"[\(（][^()（）]*(?:中国翻訳|中国翻译|漢化|汉化|Chinese|Digital|DL版|Decensored|Censored|無修正|无修正)[^()（）]*[\)）]", " ", outside, flags=re.I)
            paren_scope = outside
            for chunk in re.split(r"\s{2,}|\s+(?=[\(（])", outside):
                if chunk.strip(): add(chunk)
    # 圆括号里的中文别名（(中文名)），排除杂志/credit/页码
    for pm in re.finditer(r"[\(（]([^()（）]{2,40})[\)）]", paren_scope):
        c = pm.group(1).strip()
        if CREDIT.search(c) or re.search(r"COMIC|コミック|Vol|号|P\)|ページ|アンソロジー|原作|シリーズ|短編|雑誌", c, re.I): continue
        if not (HAN.search(c) or KANA.search(c) or LATIN.search(c)): continue
        if re.fullmatch(r"\d+P?", c, re.I): continue
        add(c)
    titles = [t for t in titles if t]
    if not titles:
        return None
    if not any(KANA.search(t) for t in titles):
        return None
    canon = next((t for t in titles if HAN.search(t) and not KANA.search(t)), None) or \
            next((t for t in titles if not KANA.search(t)), None) or titles[0]
    return {"kind":"doujin","canonical":canon,"aliases":titles,"year":None,"episodes":None,"type":"","line":lineno,"raw":raw.strip()}

def norm_norm(s):
    s = unicodedata.normalize("NFKC", s).lower()
    s = re.sub(r"[\s\W_]+", "", s, flags=re.UNICODE)
    return s

def build_outputs(anime, doujin, out_dir: Path, log=print):
    """统一去重表：一个作品一行；同一作品的中/日/英/罗马译名分列存放，不再一行一个别名。
    跨 anime / doujin 若共享同一个长别名（如日文原名），合并成同一行，避免同一作品重复出现。
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        import opencc
        t2s = opencc.OpenCC("t2s")
    except Exception:
        t2s = None
    def norm2(s):
        n = norm(s)
        return t2s.convert(n) if t2s else n

    def norm_idx(s):
        # 与 anime_title_lookup.norm 完全一致：NFKC、转小写、去空白与符号、繁转简
        n = norm_norm(s)
        return t2s.convert(n) if t2s else n

    # ---- 1) 先做基础合并：番剧按 (canonical,year,episodes,type)，本子按 canonical ----
    base = {}
    for e in anime:
        key = ("a", norm2(e["canonical"]), e["year"], e["episodes"], e["type"])
        if key not in base:
            base[key] = {"is_anime": True, "canonical": e["canonical"], "titles": [],
                         "year": e["year"], "episodes": e["episodes"], "type": e["type"],
                         "lines": [], "nsfw": bool(e.get("nsfw"))}
        it = base[key]
        it["nsfw"] = it["nsfw"] or bool(e.get("nsfw"))
        for t in [e["canonical"]] + list(e["aliases"]):
            if t and t not in it["titles"]: it["titles"].append(t)
        if e["line"] not in it["lines"]: it["lines"].append(e["line"])
    for e in doujin:
        key = ("d", norm2(e["canonical"]))
        if key not in base:
            base[key] = {"is_anime": False, "canonical": e["canonical"], "titles": [],
                         "year": None, "episodes": None, "type": "", "lines": [], "nsfw": True}
        it = base[key]
        for t in [e["canonical"]] + list(e["aliases"]):
            if t and t not in it["titles"]: it["titles"].append(t)
        if e["line"] not in it["lines"]: it["lines"].append(e["line"])
    items = list(base.values())
    for idx, it in enumerate(items):
        it["_idx"] = idx
        it["_norm_titles"] = []
        seen_n = set()
        for t in it["titles"]:
            n = norm2(t)
            if n and n not in seen_n:
                seen_n.add(n); it["_norm_titles"].append(n)

    # ---- 2) 跨番剧/本子合并：共享同一个 >=4 字符的唯一别名（唯一性不够的泛用词不合并） ----
    parent = list(range(len(items)))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry: parent[ry] = rx
    owners = {}
    for it in items:
        for n in it["_norm_titles"]:
            if len(n) >= 4:
                owners.setdefault(n, []).append(it["_idx"])
    # 同一个 canonical 必定属于同一作品（即使年份/类型字段不一致）
    can_owner = {}
    for it in items:
        can_owner.setdefault(norm2(it["canonical"]), []).append(it["_idx"])
    for ids in can_owner.values():
        for j in ids[1:]:
            union(ids[0], j)
    for n, ids in owners.items():
        uniq = sorted(set(ids))
        if len(uniq) == 2:
            union(uniq[0], uniq[1])
        elif len(uniq) > 2:
            # 3 个以内且属于同一 canonical 时合并；泛用别名跳过
            cans = {norm2(items[i]["canonical"]) for i in uniq}
            if len(uniq) <= 3 and len(cans) == 1:
                for j in uniq[1:]: union(uniq[0], j)

    clusters = {}
    for it in items:
        clusters.setdefault(find(it["_idx"]), []).append(it)

    unified = []
    for members in clusters.values():
        # 表番优先，其次里番动画，最后本子
        members.sort(key=lambda x: (not x["is_anime"], bool(x["nsfw"]), x["year"] is None, x["year"] or 0, x["lines"][0]))
        rank = 0 if any(m["is_anime"] and not m["nsfw"] for m in members) else (1 if any(m["is_anime"] for m in members) else 2)
        canon_item = members[0]
        canonical = canon_item["canonical"]
        # 年份/集数/类型取最靠前的动画条目
        year = next((m["year"] for m in members if m["year"] is not None), None)
        episodes = next((m["episodes"] for m in members if m["episodes"] is not None), None)
        typ = next((m["type"] for m in members if m.get("type")), "")
        lines = sorted({ln for m in members for ln in m["lines"]})
        # 标题收集顺序：表番在前 -> 里番 -> 本子；按 norm 去重
        titles = []
        seen = set()
        for m in members:
            for t in [m["canonical"]] + m["titles"]:
                n = norm2(t)
                if not n or n in seen: continue
                # 长短判断：别名太短且只在 canonical 冲突时也保留（同一作品内的译名）
                seen.add(n); titles.append(t)
        # 收录 canonical 到最前
        cn = norm2(canonical)
        titles = [canonical] + [t for t in titles if norm2(t) != cn]
        zh, ja, en = [], [], []
        seen_col = set()
        for t in titles:
            n = norm2(t)
            if n in seen_col: continue
            seen_col.add(n)
            if KANA.search(t):
                ja.append(t)
            elif HAN.search(t):
                zh.append(t)
            elif lang_of(t) == "latin":
                en.append(t)
            else:
                zh.append(t)
        kind = "anime" if any(m["is_anime"] for m in members) else "doujin"
        unified.append({"canonical": canonical, "titles": titles, "zh": zh, "ja": ja, "en": en,
                        "year": year, "episodes": episodes, "type": typ, "lines": lines,
                        "kind": kind, "rank": rank, "nsfw": rank >= 1})
    unified.sort(key=lambda x: (x["rank"], x["year"] is None, x["year"] or 0, x["lines"][0]))

    normal = [x for x in unified if x["rank"] == 0]
    nsfw = [x for x in unified if x["rank"] > 0]
    header = ["group_id", "kind", "canonical", "中文名", "日文名", "英文名/罗马名", "year", "episodes", "type", "source_lines"]
    series_json = []
    alias_idx = {}
    total_alias = 0
    def esc_cell(s):
        return str(s).replace("\t", " ").replace("\n", " ").strip()
    def table_for(group, id_prefix, to_json=False):
        rows = ["\t".join(header)]
        for i, e in enumerate(group, 1):
            sid = f"{id_prefix}{i:06d}"
            titles = [{"text": t, "norm": norm2(t), "lang": lang_of(t)} for t in e["titles"]]
            row = [sid, e["kind"], esc_cell(e["canonical"]),
                   esc_cell(" ｜ ".join(e["zh"])), esc_cell(" ｜ ".join(e["ja"])), esc_cell(" ｜ ".join(e["en"])),
                   str(e["year"] or ""), str(e["episodes"] or ""), str(e["type"] or ""), ",".join(map(str, e["lines"]))]
            rows.append("\t".join(row))
            if to_json:
                series_json.append({"line": e["lines"][0], "canonical": e["canonical"], "titles": titles,
                                    "year": e["year"], "episodes": e["episodes"], "type": e["type"],
                                    "lines": e["lines"], "id": sid, "nsfw": False, "kind": e["kind"], "extra": False})
                for t in titles:
                    n = norm_idx(t["text"])
                    if len(n) < 2 or n.isdigit(): continue
                    if re.search(r"[A-Za-z]", n) and not re.search(r"[\u3400-\u9fff\u3040-\u30ff]", n) and len(n) < 4: continue
                    if re.search(r"[\u3040-\u30ff]", n) and not re.search(r"[\u3400-\u9fff]", n) and len(n) < 3: continue
                    alias_idx.setdefault(n, [])
                    if sid not in alias_idx[n]: alias_idx[n].append(sid)
        return "\n".join(rows) + "\n", len(rows) - 1
    table_text, n_rows = table_for(normal, "a", to_json=True)
    total_alias = sum(len(e["titles"]) for e in normal)
    # 主标题库只收录表番；里番/本子不再进入番剧标题库
    for fn in ("titles_master_reference.tsv", "anime_titles.tsv", "extra_title_pairs.tsv"):
        (out_dir / fn).write_text(table_text, encoding="utf-8")
    (out_dir / "anime_series.json").write_text(json.dumps(series_json, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "alias_index.json").write_text(json.dumps(alias_idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (out_dir / "extra_title_entries.json").write_text("[]\n", encoding="utf-8")
    (out_dir / "extra_alias_index.json").write_text("{}\n", encoding="utf-8")
    # 里番/本子名称单独收进 NSFW 词库，不混入主标题库
    nsfw_dir = out_dir.parent / "lexicon"
    nsfw_dir.mkdir(parents=True, exist_ok=True)
    nsfw_text, n_nsfw = table_for(nsfw, "n")
    (nsfw_dir / "nsfw_titles.tsv").write_text(nsfw_text, encoding="utf-8")
    log(f"表番 works={len(normal)} rows={n_rows} titles={total_alias} | NSFW 词库 works={len(nsfw)} rows={n_nsfw}")
    return series_json, []
def main():
    lines = SRC.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    anime=[]; doujin=[]
    for i, raw in enumerate(lines, 1):
        if i <= 170: continue  # 文件开头是术语/科普定义说明，不是作品条目
        s=raw.strip()
        if not s: continue
        if YEAR_RE.search(s) or YEAR_ALT_RE.search(s) or EP_RE.search(s):
            e=parse_anime_line(s,i)
            if e: anime.append(e)
            continue
        # 无年份/集数、但符合 中文名[日文名][英文名] 的番剧行（1300 行之前是字幕组/网站/术语说明区，不解析）
        if i >= 1300:
            e = parse_anime_plain(s, i)
            if e:
                anime.append(e)
                continue
        if "/" in s or "／" in s:
            if i >= 12340:
                e = parse_slash_line(s, i)
                if not e and 21111 <= i <= 21476:
                    e = parse_tail_line(s, i)
                if e: doujin.append(e)
        elif 21111 <= i <= 21476:
            e = parse_tail_line(s, i)
            if e: doujin.append(e)
    print("anime entries",len(anime),"doujin entries",len(doujin),"lines",len(lines))
    build_outputs(anime, doujin, OUT)

if __name__ == "__main__":
    main()