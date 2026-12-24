# -*- coding: utf-8 -*-
"""跨集统一术语表 + 同目录双语字幕强制术语对齐。

目标：
  1. 同一文件夹/同一番剧的所有集数共享 `init/vocab/series/<系列>/terms_folder.tsv`：
     - 有固定中文译名时：翻译前保护、翻译后纠正；
     - 暂未定中文时：只登记日文写法（识别规范 + 共识保护），等人工补 zh 后下一集生效。
  2. 同目录存在外部双语字幕（参考*.ass / 其他字幕组 .ass/.srt，排除本流水线生成的文件）时：
     - 解析日→中句对，抽取人名/地名/国名术语；
     - 把同一时间轴上的参考日文专名对齐回 MOSS 段落（只改专名/术语，不改整句）。
  3. 没有双语字幕时：从当前番剧角色库 + 全局角色/术语库 + 常见国家/地名表 +
     本集出现的高置信专名，自动沉淀统一词库，供后续集数沿用；可人工编辑。

不改变翻译模型/预设，不做整句参考字幕覆盖（整句参考复用由可选 reference_line.tsv 控制）。
"""
from __future__ import annotations

import collections
import os
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VOCAB = HERE / "vocab"
if HERE not in sys.path:
    sys.path.insert(0, str(HERE))
if str(VOCAB) not in sys.path:
    sys.path.insert(0, str(VOCAB))

import dict_names as DNAME  # noqa: E402
import series_terms  # noqa: E402

CHAR_DB = VOCAB / "characters" / "anime_characters.sqlite"
TM_PATH = VOCAB / "out" / "tm.tsv"
SUB_EXTS = {".ass", ".ssa", ".srt"}
CONSENSUS_LAB = None
_CON = None


def _log_default(*a, **k):
    print(*a, **k)


# 常见国家/地名兜底（只在台词/参考字幕里实际出现时才会写入术语表）
PLACE_COUNTRY_FALLBACK = {
    "日本": "日本", "東京": "东京", "京都": "京都", "大阪": "大阪", "北海道": "北海道",
    "沖縄": "冲绳", "横浜": "横滨", "名古屋": "名古屋", "神戸": "神户", "福岡": "福冈",
    "東大": "东大", "京大": "京大", "早稲田": "早稻田", "慶應": "庆应",
    "中国": "中国", "アメリカ": "美国", "アメリカ合衆国": "美国", "イギリス": "英国",
    "フランス": "法国", "ドイツ": "德国", "イタリア": "意大利", "スペイン": "西班牙",
    "ロシア": "俄罗斯", "韓国": "韩国", "北朝鮮": "朝鲜", "インド": "印度",
    "カナダ": "加拿大", "オーストラリア": "澳大利亚", "ブラジル": "巴西",
    "メキシコ": "墨西哥", "エジプト": "埃及", "トルコ": "土耳其", "ギリシャ": "希腊",
    "ローマ": "罗马", "パリ": "巴黎", "ロンドン": "伦敦", "ニューヨーク": "纽约",
    "ワシントン": "华盛顿", "モスクワ": "莫斯科", "北京": "北京", "上海": "上海",
    "香港": "香港", "台湾": "台湾",
}

NAME_SUFFIX_RE = re.compile(
    r"([一-龥]{1,4}|[ァ-ヴー・]{2,14})(さん|くん|ちゃん|様|殿下|王子|王女|陛下|卿|先生|先輩|部長|社長|店長|氏|君)"
)
KATA_RE = re.compile(r"[ァ-ヴー・]{2,18}")
PLACE_SUFFIX_RE = re.compile(
    r"([一-龥ァ-ヴー・]{2,14}?(?:学園|学院|学校|大学|大学院|王国|帝国|共和国|騎士団|教会|会社|駅|城|島|寺|神社))"
)
KANA_RE = re.compile(r"[\u3040-\u30ff]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

# 常见普通名词/称呼，不应当作专名
STOP_TERMS = {
    "お姉さん", "お兄さん", "お母さん", "お父さん", "おばさん", "おじさん", "おばあさん",
    "おじいさん", "奥さん", "旦那さん", "皆さん", "みなさん", "あなた", "あんた", "彼女",
    "彼氏", "先生", "先輩", "後輩", "友達", "家族", "子供", "大人", "男", "女", "人", "方",
    "奴", "やつ", "こいつ", "あいつ", "そいつ", "誰", "何", "私", "僕", "俺", "君", "ちゃん",
    "くん", "さん", "様", "殿", "殿下", "王子", "王女", "陛下", "姫", "お姫様", "お客さん",
    "店員", "店長", "部長", "社長", "課長", "隊長", "所長", "院長", "校長", "理事長", "会長",
    "医者", "看護師", "警官", "お巡りさん", "神様", "仏様", "世間様", "国王", "女王", "王様",
    "第一", "第二", "第三", "第四", "第五", "主人", "自分", "みんな", "全員", "相手", "本人",
    "アニメ", "テレビ", "ラジオ", "ニュース", "スポーツ", "ゲーム", "パソコン", "スマホ",
    "アルバイト", "バイト", "コンビニ", "レストラン", "カフェ", "コーヒー", "パン", "ケーキ",
    "ビール", "ワイン", "ジュース", "アイス", "カメラ", "ドラマ", "映画", "コンサート",
    "ライブ", "チケット", "ホテル", "トイレ", "バス", "タクシー", "エネルギー", "チーム",
    "メンバー", "プログラム", "プロジェクト", "パーティー", "プレゼント", "クリスマス",
    "バレンタイン", "ハロウィン", "モデル", "アイドル", "ファン", "スター", "ヒーロー",
    "ヒロイン", "プリンセス", "ロボット", "モンスター", "ゾンビ", "エイリアン", "ミステリー",
    "ホラー", "コメディ", "イベント", "スタッフ", "キャスト", "シーン", "ストーリー",
    "タイトル", "ルール", "レベル", "ランク", "クラス", "グループ", "サークル", "ビジネス",
    "オフィス", "メール", "サイト", "ネット", "データ", "ファイル", "アプリ", "システム",
    "サービス", "イメージ", "ファッション", "スタイル", "デザイン", "カラー", "ホワイト",
    "ブラック", "レッド", "ブルー", "グリーン", "イエロー", "ピンク", "オレンジ", "ゴールド",
    "シルバー", "ドレス", "シャツ", "スカート", "コート", "スーツ", "バッグ", "テーブル",
    "ベッド", "ソファ", "カーテン", "ランプ", "ドア", "キッチン", "バスルーム", "スマートフォン",
    "スリーサイズ", "セックス", "セクス", "エッチ", "エロ", "オナニー", "オナホ", "チンポ", "チンコ",
    "ギャル", "ギャルサー", "ギャルサ", "メンバー",
    "マンコ", "おマンコ", "おちんちん", "おっぱい", "クリトリス", "フェラ", "パイズリ", "手コキ",
    "中出し", "生ハメ", "ハメ撮り", "乱交", "痴漢", "レイプ", "ローション", "バイブ", "ローター",
    "コンドーム", "ペニス", "ヴァギナ", "アナル", "プレイ", "絶頂", "アクメ", "チンポピクピク",
    # 常见外来语/语气词/拟声词（整集测试发现会被误当专名，甚至误配全局译名）
    "ビッチ", "ダメ", "ダメェ", "ダッメェ", "ダメダメ", "ダメダメダメ", "ダメダメダメダメダメ",
    "イク", "イクイク", "イクイクイ", "イクイクイクイクッ", "イック", "アソコ", "キモイ",
    "オープン", "コンセプト", "リゾート", "リゾートホテル", "スピード", "クラブ", "グッジョブ",
    "レギンス", "インサイド", "アウトサイド", "ブレード", "コンペティション", "モチベーション",
    "センセーション", "ターゲット", "ダーリン", "ソワレ", "インパルス", "チャチャチャ", "ドキメク",
    "ウォーア", "バッチテスト", "フォーコロス", "シュラパ", "オース", "ワインダルデ", "ジップ",
    "ヨウネ", "アパキョン", "レッチ", "アイドルマンコ", "マンコイク", "アイドルマンコイ",
    "チンポダメッ", "ジップダメ", "シットスピン", "ワルツジャンプ",
}

PLACE_SUFFIX_ZH = collections.OrderedDict([
    ("学園", ["学园", "学院"]),
    ("学院", ["学院"]),
    ("学校", ["学校"]),
    ("大学院", ["研究生院"]),
    ("大学", ["大学"]),
    ("王国", ["王国"]),
    ("帝国", ["帝国"]),
    ("共和国", ["共和国"]),
    ("騎士団", ["骑士团"]),
    ("教会", ["教会"]),
    ("会社", ["公司"]),
    ("駅", ["站", "车站"]),
    ("城", ["城"]),
    ("島", ["岛"]),
    ("寺", ["寺"]),
    ("神社", ["神社"]),
])


def _safe(s: str) -> str:
    s = re.sub(r'[\\/:*?"<>|]+', "_", str(s or "")).strip()
    return s[:80] or "unknown"


def _con():
    global _CON
    if _CON is None:
        if not CHAR_DB.exists():
            return None
        _CON = sqlite3.connect(f"file:{CHAR_DB}?mode=ro", uri=True)
    return _CON


_TM_BLOB = None


def _tm_blob() -> str:
    global _TM_BLOB
    if _TM_BLOB is None:
        try:
            _TM_BLOB = "\n".join(
                ln.split("\t")[0]
                for ln in TM_PATH.read_text(encoding="utf-8", errors="ignore").splitlines()
                if "\t" in ln
            )
        except Exception:
            _TM_BLOB = ""
    return _TM_BLOB


def _tm_count(w: str) -> int:
    w = str(w or "").strip()
    if len(w) < 2:
        return 0
    try:
        return _tm_blob().count(w)
    except Exception:
        return 0


def _opencc_s2t_round(s: str) -> str:
    """日文汉字转简体中文（不做词汇替换），用于判断参考中文字幕里是否出现同形术语。"""
    try:
        import opencc
        return opencc.OpenCC("t2s").convert(str(s or ""))
    except Exception:
        return str(s or "")


def lookup_global_zh(ja: str):
    """在全局角色/术语库中查专名的中文写法；保守：歧义/通用词不返回。"""
    ja = str(ja or "").strip()
    if not ja or len(ja) < 2:
        return None
    con = _con()
    if con is None:
        return None
    try:
        rows = con.execute("SELECT zh FROM terms WHERE ja = ?", (ja,)).fetchall()
    except Exception:
        rows = []
    c = collections.Counter(str(r[0]).strip() for r in rows if r and str(r[0]).strip())
    if c:
        top = c.most_common(2)
        zh, n = top[0]
        if len(top) == 1 or (n >= 2 and n >= 2 * top[1][1]):
            # 过滤明显带括号注释的条目（如「国王（吉尔伽美什）」）
            if "（" not in zh and "(" not in zh:
                if len(ja) >= 3 or n >= 2:
                    return zh
    try:
        rows = con.execute(
            "SELECT name_zh FROM characters WHERE name_ja = ?", (ja,)
        ).fetchall()
    except Exception:
        rows = []
    c = collections.Counter(str(r[0]).strip() for r in rows if r and str(r[0]).strip())
    if c:
        top = c.most_common(2)
        zh, n = top[0]
        if (len(top) == 1 or (n >= 2 and n >= 2 * top[1][1])) and len(ja) >= 3:
            return zh
    return None


def _srt_time(t: str) -> float:
    t = t.strip().replace(",", ".")
    m = re.match(r"(\d+):(\d+):(\d+)(?:\.(\d+))?", t)
    if not m:
        return 0.0
    h, mi, se, ms = m.groups()
    frac = float("0." + ms) if ms else 0.0
    return int(h) * 3600 + int(mi) * 60 + int(se) + frac


def parse_srt_events(path: Path) -> list[dict]:
    raw = path.read_text(encoding="utf-8-sig", errors="ignore").replace("\r\n", "\n").replace("\r", "\n")
    out = []
    for block in re.split(r"\n\s*\n", raw):
        lines = [x.strip() for x in block.splitlines() if x.strip()]
        if not lines:
            continue
        ti = next((i for i, x in enumerate(lines) if "-->" in x), None)
        if ti is None:
            continue
        m = re.match(r"([\d:.,]+)\s*-->\s*([\d:.,]+)", lines[ti])
        if not m:
            continue
        text = " ".join(lines[ti + 1:]).strip()
        if not text:
            continue
        out.append({"start": _srt_time(m.group(1)), "end": _srt_time(m.group(2)),
                    "style": "", "text": text})
    return out


def _valid_pair(ja: str, zh: str) -> bool:
    ja = (ja or "").strip()
    zh = (zh or "").strip()
    if not ja or not zh or len(ja) < 2 or len(zh) < 2 or len(ja) > 120 or len(zh) > 120:
        return False
    if not KANA_RE.search(ja):
        return False
    if not CJK_RE.search(zh):
        return False
    if KANA_RE.search(zh):
        return False
    return True


def parse_subtitle_events(path: Path) -> list[dict]:
    if path.suffix.lower() == ".srt":
        return parse_srt_events(path)
    try:
        from style_learn import parse_ass_dialogues
        return parse_ass_dialogues(path)
    except Exception:
        return []


def parse_pairs(path: Path) -> list[tuple[str, str]]:
    """解析 ASS/SRT 的日→中句对。"""
    if path.suffix.lower() in (".ass", ".ssa"):
        try:
            import ingest_bilingual_ref as IBR
            pairs = IBR.extract_pairs_from_file(path)
            if pairs:
                return pairs
        except Exception:
            pass
    evs = parse_subtitle_events(path)
    if not evs:
        return []
    try:
        import ingest_bilingual_ref as IBR
        is_skip = IBR._is_skip
        lang_of = IBR._lang
    except Exception:
        is_skip = lambda s: (str(s or "").lower().startswith(("screen", "op", "ed", "title", "staff")))
        lang_of = lambda st, tx: "ja" if KANA_RE.search(tx) else ("zh" if CJK_RE.search(tx) else None)
    groups = collections.defaultdict(lambda: {"ja": [], "zh": []})
    for e in evs:
        try:
            if is_skip(e.get("style", "")):
                continue
        except Exception:
            pass
        txt = re.sub(r"\s+", " ", str(e.get("text", "") or "").replace("\\N", " ").replace("\u3000", " ")).strip()
        if not txt:
            continue
        lang = lang_of(e.get("style", ""), txt)
        if lang not in ("ja", "zh"):
            continue
        key = (round(float(e.get("start", 0)), 1), round(float(e.get("end", 0)), 1))
        groups[key][lang].append(txt)
    pairs = []
    for _k, g in sorted(groups.items()):
        if g["ja"] and g["zh"]:
            ja = " ".join(g["ja"]).strip()
            zh = " ".join(g["zh"]).strip()
            if _valid_pair(ja, zh):
                pairs.append((ja, zh))
    if pairs:
        return pairs
    # 时间略有出入：按重叠配对
    ja_ev = []
    zh_ev = []
    for e in evs:
        txt = str(e.get("text", "") or "").strip()
        if not txt:
            continue
        l = lang_of(e.get("style", ""), txt)
        if l == "ja":
            ja_ev.append({**e, "text": txt})
        elif l == "zh":
            zh_ev.append({**e, "text": txt})
    for j in ja_ev:
        best = None
        for z in zh_ev:
            ov = min(j["end"], z["end"]) - max(j["start"], z["start"])
            if ov > 0.08 and (best is None or ov > best[0]):
                best = (ov, z)
        if best and _valid_pair(j["text"], best[1]["text"]):
            pairs.append((j["text"], best[1]["text"]))
    return pairs


def parse_jp_timed(path: Path) -> list[dict]:
    """仅解析日文台词（带时间），用于同时间轴专名对齐。"""
    evs = parse_subtitle_events(path)
    if not evs:
        return []
    try:
        import ingest_bilingual_ref as IBR
        is_skip = IBR._is_skip
        lang_of = IBR._lang
    except Exception:
        is_skip = lambda s: False
        lang_of = lambda st, tx: "ja" if KANA_RE.search(tx) else ("zh" if CJK_RE.search(tx) else None)
    out = []
    for e in evs:
        try:
            if is_skip(e.get("style", "")):
                continue
        except Exception:
            pass
        if "ed-jp" in str(e.get("style", "")).lower() or "op-jp" in str(e.get("style", "")).lower():
            pass
        txt = re.sub(r"\s+", " ", str(e.get("text", "") or "").replace("\\N", " ")).strip()
        if not txt:
            continue
        lang = lang_of(e.get("style", ""), txt)
        if lang == "ja":
            out.append({"start": float(e.get("start", 0)), "end": float(e.get("end", 0)),
                        "style": e.get("style", ""), "text": txt})
    return out


def _is_effect_text(t: str) -> bool:
    """是否是 ASS 矢量绘图指令/分隔线/纯符号（不是可翻译歌词或台词）。"""
    s = str(t or "").strip()
    if not s:
        return True
    if re.match(r"^[mnlbspc]\s+-?\d", s) and sum(ch.isdigit() for ch in s) >= 3:
        return True
    if len(s) > 28 and sum(ch.isdigit() for ch in s) >= 4:
        return True
    if re.fullmatch(r"[—–\-_=~＝\s]+.*[—–\-_=~＝\s]+", s) and not re.search(r"[ぁ-んァ-ヶ\u4e00-\u9fff]", s):
        return True
    if not re.search(r"[ぁ-んァ-ヶ\u4e00-\u9fffA-Za-z]{2,}", s):
        return True
    return False


def _ref_event_lang(style: str, text: str) -> str | None:
    """参考字幕事件语种：先看样式名，再按假名/汉字兜底；Sub-CN 主对白也算中文。"""
    s = str(style or "").strip().lower()
    tx = str(text or "")
    sn = re.sub(r"[\s_\-]+", "", s)
    if ("jp" in sn or "ja" in sn or "japanese" in sn) and not any(k in sn for k in ("cn", "zh", "chs", "cht", "chinese")):
        return "ja"
    if ("cn" in sn or "zh" in sn or "chs" in sn or "cht" in sn or "chinese" in sn
            or sn.endswith("ch")):
        return "zh"
    if re.search(r"[\u3040-\u30ff]", tx):
        return "ja"
    if re.search(r"[\u4e00-\u9fff]", tx):
        return "zh"
    return None


def _parse_reference_song_lyrics(path: Path, block: str = "op") -> list[dict]:
    """解析高质量参考里的 OP/ED 日/中歌词，按 起止时间+左右列后缀 一一配对。
    支持 ED-JP-R / ED-CN-R 这种多列同时间歌词，保证每条歌词都能拿到自己的中文。"""
    evs = parse_subtitle_events(path)
    jp, cn = {}, {}
    for e in evs:
        st = str(e.get("style", "") or "")
        low = st.lower()
        if any(k in low for k in ("shadow", "glow", "outline")):
            continue
        if block == "op":
            if not (low.startswith("op") or "op-jp" in low or "op-cn" in low or "-op" in low):
                continue
        else:
            if not (low.startswith("ed") or "ed-jp" in low or "ed-cn" in low or "-ed" in low):
                continue
        tx = re.sub(r"\s+", " ", str(e.get("text", "") or "").replace("\\N", " ").replace("\u3000", " ")).strip()
        if not tx or _is_effect_text(tx):
            continue
        lang = _ref_event_lang(st, tx)
        # 去掉语言标记后保留列后缀：op 无后缀；ed 可能是 -r/-l/-c/-c-up 或空
        m = re.search(r"(?:jp|ja|cn|zh)(.*)$", low)
        suffix = (m.group(1) if m else "").strip("-_ ")
        key = (round(float(e.get("start", 0)), 2), round(float(e.get("end", 0)), 2), suffix)
        row = {"start": float(e.get("start", 0)), "end": float(e.get("end", 0)), "text": tx}
        if lang == "ja":
            jp.setdefault(key, []).append(row)
        elif lang == "zh":
            cn.setdefault(key, []).append(row)
    out = []
    used_cn = set()
    for key in sorted(jp, key=lambda k: (k[0], k[1])):
        js = sorted(jp[key], key=lambda x: x["start"])
        zs = sorted(cn.get(key, []), key=lambda x: x["start"])
        for i, j in enumerate(js):
            z = zs[i] if i < len(zs) else None
            if z is not None:
                used_cn.add(key)
            if z is None:
                # 后缀不完全一致时退回按精确时间找一条未用中文
                for k2, zlist in cn.items():
                    if abs(k2[0] - key[0]) <= 0.05 and abs(k2[1] - key[1]) <= 0.05 and zlist:
                        z = zlist[0]
                        used_cn.add(k2)
                        break
            if z is None or not str(z.get("text", "") or "").strip():
                # 参考里没有中文翻译的纯语气/间奏行不输出，避免为它单独加载翻译模型
                continue
            out.append({"start": j["start"], "end": j["end"], "ja": j["text"],
                        "zh": z["text"], "block": block})
    # 纯中文歌词参考（只有 OPCN/EDCN、没有 OPJP/EDJP）：保留中文歌词行，
    # 挂接时 ja 为空只写中文，避免 OP/ED 整段空白。
    for key in sorted(cn, key=lambda k: (k[0], k[1])):
        if key in used_cn:
            continue
        for z in sorted(cn[key], key=lambda x: x["start"]):
            tx = str(z.get("text", "") or "").strip()
            if not tx:
                continue
            out.append({"start": z["start"], "end": z["end"], "ja": "",
                        "zh": tx, "block": block})
    # 同时间同歌词只留一条（去掉特效层/重复样式）
    ded, seen_ly = [], set()
    for x in sorted(out, key=lambda z: (float(z["start"]), float(z["end"]))):
        k = (round(float(x["start"]), 2), round(float(x["end"]), 2), x["ja"], x["zh"])
        if k in seen_ly:
            continue
        seen_ly.add(k); ded.append(x)
    return ded


def parse_reference_op_lyrics(path: Path) -> list[dict]:
    """解析高质量参考里的 OP 日/中歌词（单列 OP-JP / OP-CN）。"""
    return _parse_reference_song_lyrics(path, "op")


def parse_reference_ed_lyrics(path: Path) -> list[dict]:
    """解析高质量参考里的 ED 日/中歌词（支持 R/L/C 多列同时间歌词）。"""
    return _parse_reference_song_lyrics(path, "ed")


def parse_zh_timed(path: Path, main_only: bool = True) -> list[dict]:
    """解析参考字幕里的中文时间轴（主对白/歌词都可，默认只取主对白）。
    解决很多字幕组只提供中文主对白、日文只有 OP/ED 的情况：中文主对白仍可按时间与 ASR 日文对齐，
    作为翻译参考/公共句库来源。"""
    evs = parse_subtitle_events(path)
    out = []
    for e in evs:
        style = str(e.get("style", "") or "")
        low = style.lower()
        if any(k in low for k in ("screen", "屏", "title", "staff", "subhead", "comment", "sign", "note", "cmt", "ruby", "shadow", "glow", "outline")) or low in ("ps", "op", "ed"):
            continue
        if main_only and (low.startswith(("op", "ed")) or "-op" in low or "-ed" in low or "_op" in low or "_ed" in low):
            continue
        txt = re.sub(r"\s+", " ", str(e.get("text", "") or "").replace("\\N", " ").replace("\u3000", " ")).strip()
        if not txt:
            continue
        if _ref_event_lang(style, txt) != "zh":
            continue
        out.append({"start": float(e.get("start", 0)), "end": float(e.get("end", 0)),
                    "style": style, "text": txt})
    # 稀有装饰样式（如小字旁白/动物叫声「鹿儿」）若与主对白时间重叠则丢弃，保证主对白 0 重叠；
    # 不在主对白时段单独出现的装饰行保留。
    if main_only and len(out) > 50:
        sc = collections.Counter(x["style"] for x in out)
        main_styles = {s for s, n in sc.items() if n >= max(10, int(0.10 * len(out)))}
        if main_styles:
            kept = []
            for x in out:
                if x["style"] in main_styles:
                    kept.append(x); continue
                ov = sum(max(0.0, min(x["end"], y["end"]) - max(x["start"], y["start"]))
                         for y in out if y["style"] in main_styles)
                if ov < 0.30 * max(0.05, x["end"] - x["start"]):
                    kept.append(x)
            out = kept
    return out


def _is_generated_for(src: Path, sub: Path) -> bool:
    vstem = src.stem
    stem = sub.stem
    low = stem.lower()
    if stem == vstem or stem.startswith(vstem + ".") or stem.startswith(vstem + "_"):
        # 同目录同名的外部字幕（如 SweetSub/Moozzi2 的 `[组] 番 - 03.ass`）很常见，
        # 不能一律当成本流水线产物；只有带本流水线痕迹或同目录 report/trace 时才排除。
        if sub.suffix.lower() in (".ass", ".ssa", ".srt"):
            try:
                txt = sub.read_text(encoding="utf-8-sig", errors="ignore")[:3000]
            except Exception:
                txt = ""
            if "KoeSub" in txt or (re.search(r"(?m)^Title:\s*.*\.(?:bilingual|zh|ja|繁)\b", txt) and "Style: JA," in txt):
                return True
            has_marker = False
            for ext in (".report.txt", ".trace.json", ".trace.tsv"):
                if (sub.parent / (vstem + ext)).exists():
                    has_marker = True
                    break
            if sub.parent == src.parent and has_marker and re.search(r"(?m)^Style:\s*JA,", txt):
                return True
            return False
        return True
    for suf in (".bilingual", ".zh", ".zh.繁", ".ja", ".bilingual.繁", ".chs", ".cht", ".sc", ".tc"):
        if low.endswith(suf):
            return True
    return False


def _cn_num(s: str) -> int | None:
    """中文数字 1~99 转整数（第一話/第十二集/上巻/下巻）。"""
    s = str(s or "").strip()
    if not s:
        return None
    if s in ("上", "前", "前編", "前篇", "上巻", "上卷"):
        return -1
    if s in ("下", "後", "后", "後編", "后篇", "下巻", "下卷", "完"):
        return -2
    digits = {"零": 0, "〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    if s.isdigit():
        return int(s)
    if "十" in s:
        a, _, b = s.partition("十")
        tens = digits.get(a, 1) if a else 1
        ones = digits.get(b, 0) if b else 0
        if a and a not in digits:
            return None
        if b and b not in digits:
            return None
        return tens * 10 + ones
    if all(ch in digits for ch in s):
        v = 0
        for ch in s:
            v = v * 10 + digits[ch]
        return v
    return None


def _stem_episodes(stem: str) -> set:
    """从文件名提取集数/上下卷标记（只认 1~3 位，避免把年份/分辨率当集数）。"""
    s = str(stem or "")
    out = set()
    for pat in (r"(?i)S\d+E(\d{1,3})", r" - (\d{1,3})(?:v\d+)?(?= |\[|\(|_|$)",
                r"\[(\d{1,3})(?:v\d+)?(?:\([^\]]*\))?\]",
                r"(?i)(?<![A-Za-z])EP?[.\s_-]*0*(\d{1,3})(?!\d)",
                r"(?i)episode[.\s_-]*0*(\d{1,3})(?!\d)",
                r"(?i)lesson[.\s_-]*0*(\d{1,3})(?!\d)",
                r"[#＃]\s*0*(\d{1,3})(?!\d)",
                r"(?i)(?<![A-Za-z])E(\d{1,3})(?!\d)"):
        for m in re.finditer(pat, s):
            try:
                n = int(m.group(1))
                if 0 <= n <= 999:
                    out.add(n)
            except Exception:
                pass
    for m in re.finditer(r"第\s*([0-9零〇一二三四五六七八九十百]+)\s*[话話集巻卷]", s):
        n = _cn_num(m.group(1))
        if n is not None:
            out.add(n)
    for m in re.finditer(r"(上巻|下巻|上卷|下卷|前編|後編|后篇|前篇)", s):
        n = _cn_num(m.group(1))
        if n is not None:
            out.add(n)
    # OVA/OAD/SP 是独立特别篇，不能和正片第 N 集互相顶替
    if re.search(r"(?i)(?<![A-Za-z])(?:OVA|OAD|SP|Special)(?![A-Za-z])", s):
        out.add(-3)
    # OP/ED/NCED/NCOP/PV/CM 等特典/片头片尾视频，不能当正片参考
    if re.search(r"(?i)(?<![A-Za-z])(?:NCED|NCOP|OP|ED|CM|PV|MENU|PREVIEW|TEASER)\d*(?![A-Za-z])", s):
        out.add(-4)
    return out


def _ref_priority(rel: str) -> int:
    low = str(rel or "").replace("\\", "/").lower()
    score = 0
    # 字幕组优先级：用户点名的桜都最高，其次常见高质量组
    for keys, pts in ((("桜都", "sakurato"), 100), (("sweetsub",), 80), (("喵萌", "nekomoe"), 60),
                      (("澄空", "sumisora"), 55), (("华盟", "caso"), 50),
                      (("千夏", "airota"), 45), (("悠哈", "uha"), 40),
                      (("极影", "ktxp"), 35), (("动漫国", "dmg"), 35)):
        if any(k in low for k in keys):
            score += pts
            break
    if "推荐" in low:
        score += 12
    if "简体" in low or "简中" in low or "chs" in low:
        score += 15
    if "繁体" in low or "繁中" in low or "cht" in low:
        score -= 10
    if "调轴" in low:
        score += 8
    if "统一" in low and "简体" in low:
        score += 2
    return score


def detect_bilingual_refs(src: str) -> list[dict]:
    """同目录/子目录外部字幕（递归、按集数过滤、桜都优先）。"""
    return detect_reference_candidates(src, include_adjacent=False)


def detect_reference_candidates(src: str, include_adjacent: bool = False,
                                max_n: int = 12) -> list[dict]:
    """返回同目录/子目录候选外部字幕（按优先度排序）。
    include_adjacent=True 时也收集集数 ±1 的候选（部分片源/字幕命名整体错一位，
    需在 ASR 后按时轴/文本对齐分数校验，不能迷信同集文件名）。"""
    p = Path(src)
    folder = p.parent
    out = []
    if not folder.is_dir():
        return out
    src_eps = _stem_episodes(p.stem)
    cands = []
    try:
        for root, dirs, files in os.walk(folder):
            rel_dir = Path(root).relative_to(folder)
            if len(rel_dir.parts) > 3:
                dirs[:] = []
                continue
            for fn in files:
                sub = Path(root) / fn
                if sub.suffix.lower() not in SUB_EXTS:
                    continue
                if "对比预览" in str(sub) or "预览" in sub.name:
                    continue
                try:
                    if sub.stat().st_size < 80 or _is_generated_for(p, sub):
                        continue
                except Exception:
                    continue
                ref_eps = _stem_episodes(sub.stem)
                sp = {e for e in src_eps if e > 0}
                rp = {e for e in ref_eps if e > 0}
                # 原片/字幕都有正片集数时：同集，或（校验模式）相邻 ±1 集
                if sp and rp:
                    if include_adjacent:
                        if min(abs(a - b) for a in sp for b in rp) > 1:
                            continue
                    elif not (sp & rp):
                        continue
                elif src_eps and ref_eps:
                    if (-4 in ref_eps) != (-4 in src_eps):
                        continue  # OP/ED/NCED/PV 特典不能冒充正片
                    elif include_adjacent:
                        # 无正片集数（剧场版/OVA 等）只收集数标记一致的；-3/-4 明确不混用
                        if not (src_eps & ref_eps):
                            continue
                    elif not (src_eps & ref_eps):
                        continue
                elif src_eps and ((-4 in ref_eps) or (ref_eps and not (src_eps & ref_eps))):
                    continue
                rel = str(sub.relative_to(folder))
                same_stem = (sub.stem == p.stem)
                ep_dist = 0
                if sp and rp:
                    ep_dist = min(abs(a - b) for a in sp for b in rp)
                # 同 stem 优先，其次同/邻近集数，再按字幕组优先级
                cands.append((0 if same_stem else 1, ep_dist, _ref_priority(rel),
                              len(rel), rel, sub))
    except Exception:
        return out
    cands.sort(key=lambda x: (x[0], x[1], -x[2], x[3], x[4]))
    for _same, _dist, score, _lr, rel, sub in cands[:max(0, int(max_n) * 3)]:
        if len(out) >= max_n:
            break
        try:
            pairs = parse_pairs(sub)
            timed = parse_jp_timed(sub)
            cn_timed = parse_zh_timed(sub, main_only=True)
            if len(pairs) < 3 and len(cn_timed) < 3:
                continue
            rec = {"path": sub, "name": sub.name, "rel": rel, "priority": score,
                   "pairs": pairs, "timed": timed, "cn_timed": cn_timed,
                   "op_lyrics": parse_reference_op_lyrics(sub),
                   "ed_lyrics": parse_reference_ed_lyrics(sub)}
            _attach_ref_ja(sub, cn_timed)
            out.append(rec)
            # include_adjacent 只多收相邻集作校验兜底；已解析同集首选后不必解析过远的重复字幕组
            if not include_adjacent:
                break
        except Exception:
            continue
    return out


def _attach_ref_ja(sub: Path, cn_timed: list[dict]) -> None:
    """给每条参考中文主对白窗挂上同一句的参考日文（双语字幕才是金标；中文单语留空）。
    用 quality_report.parse_reference 的 main_ja 与中文窗按时间重叠配对，避免 parse_pairs
    把片头 credits/特效用语错配到正文；仅作参考辅助输出与 ASR CER 对照，不伪造盲测。"""
    try:
        import quality_report as _QR
        q = _QR.parse_reference(sub)
        ja_events = list(q.get("main_ja") or [])
        if not ja_events:
            return
        def _clean(t):
            s = re.sub(r"\{[^}]*\}", "", str(t or "")).replace("\\N", " ").strip()
            if not s:
                return ""
            # 剔除 ASS 矢量绘图/卡拉OK特效指令行（m 0 0 l 0 50 ...），它们不是台词
            if len(s) > 32 and sum(ch.isdigit() for ch in s) >= 4:
                return ""
            if not re.search(r"[ぁ-んァ-ヶ\u4e00-\u9fffA-Za-z]{2,}", s):
                return ""
            return s
        for c in cn_timed or []:
            a, b = float(c.get("start", 0.0)), float(c.get("end", 0.0))
            best, best_key = "", (-1.0, -1)
            for j in ja_events:
                ja = _clean(j.get("text"))
                if not ja:
                    continue
                ja_ov = max(0.0, min(b, float(j.get("end", 0.0))) - max(a, float(j.get("start", 0.0))))
                # 同窗多条 JP（如分字特效 `鹿の`/`子！`/`鹿の子！`）优先重叠秒数，再取最长完整句
                k = (ja_ov, len(ja))
                if k > best_key:
                    best_key, best = k, ja
            dur = max(0.05, min(b - a, 15.0))
            if best and best_key[0] >= 0.35 * dur:
                c["ref_ja"] = best
    except Exception:
        pass


def _ref_text_for(term: str, pairs: list[tuple[str, str]]) -> list[str]:
    out = []
    for ja, zh in pairs:
        if term in ja:
            out.append(zh)
    return out


def _extract_zh_from_place_ref(term: str, pairs: list[tuple[str, str]]) -> str | None:
    """对「片假名/汉字 + 学園/王国/...」类地名：用参考中文同一句的同类后缀定位中文名。"""
    suffix = ""
    for s in sorted(PLACE_SUFFIX_ZH, key=len, reverse=True):
        if term.endswith(s):
            suffix = s
            break
    if not suffix:
        return None
    bad_chars = set("的了在是于和与就都也还很这那有把被给对从到去来说做为地得着过吗呢吧啊们个种")
    cands = collections.Counter()
    for ja, zh in pairs:
        if term not in ja:
            continue
        for zs in PLACE_SUFFIX_ZH[suffix]:
            pos = zh.rfind(zs)
            if pos < 1:
                continue
            # 后缀前的 2~6 个汉字作为地名主体候选；排除含虚词/代词的滑动窗口，取最长合法候选
            for n in range(2, 7):
                if pos - n < 0:
                    break
                pre = zh[pos - n:pos]
                if re.fullmatch(r"[\u4e00-\u9fff]+", pre) and not any(ch in bad_chars for ch in pre):
                    cands[pre + zs] += 1
    if not cands:
        return None
    # 同一句会滑出多个前缀长度：优先最长（前缀最长 6 字），并列取出现次数多者
    ranked = sorted(cands.items(), key=lambda kv: (-kv[1], -len(kv[0])))
    return ranked[0][0]


def _resolve_candidate(term: str, pairs: list[tuple[str, str]]) -> dict | None:
    """给候选术语定中文；返回 None 表示不收录，zh 为空表示只收日文识别规范。"""
    term = str(term or "").strip(" 　・")
    if not term or len(term) < 2 or len(term) > 20:
        return None
    if term in STOP_TERMS or term.lower() in STOP_TERMS:
        return None
    # 1) 当前番剧/全局已知术语
    for d in (DNAME.SERIES_TERMS, DNAME.TERMS, DNAME.FULL, DNAME.KANA_NAMES):
        try:
            if term in d and d[term]:
                return {"ja": term, "zh": str(d[term]), "type": "name", "note": "dict"}
        except Exception:
            pass
    # 2) 常见国家/地名
    if term in PLACE_COUNTRY_FALLBACK:
        return {"ja": term, "zh": PLACE_COUNTRY_FALLBACK[term], "type": "place", "note": "common_place"}
    # 3) 参考字幕里的同形汉字术语（opencc 简繁转换后在中文句中出现）
    if re.fullmatch(r"[\u4e00-\u9fff]{2,10}", term):
        simp = _opencc_s2t_round(term)
        refs = _ref_text_for(term, pairs)
        if refs and any(simp and simp in z for z in refs):
            return {"ja": term, "zh": simp, "type": "name", "note": "ref_same_kanji"}
    # 4) 地名后缀 + 参考中文定位
    if any(term.endswith(s) for s in PLACE_SUFFIX_ZH):
        zh = _extract_zh_from_place_ref(term, pairs)
        if zh:
            return {"ja": term, "zh": zh, "type": "place", "note": "ref_place_suffix"}
    # 5) 纯假名/片假名专名：查全局角色库（只在够长/足够确定时）
    if re.fullmatch(r"[ァ-ヴー・]{3,16}", term):
        # 全片语料高频的外来语/普通名词不当作专名，也避免被全局库里的误配污染
        if _tm_count(term) > 20:
            return None
        zh = lookup_global_zh(term)
        if zh:
            return {"ja": term, "zh": zh, "type": "name", "note": "global_db"}
        # 拟声词叠词（イライラ/ドキドキ）不是专名
        if re.fullmatch(r"(.{1,2})\1", term):
            return None
        # 未收录进全局角色库的纯片假名词一律不收：无参考整集实测把
        # シンプル/ペット/ベスト/ウサギ/カラオケ/クリップ/クソガキヤ 等普通词和拟声词
        # 写进 terms_folder.tsv 造成污染；名字只在全局角色库命中并拿到中文时才落盘。
        return None
    # 6) 地名/机构串：无中文映射时，有限度收为仅识别规范
    if any(term.endswith(s) for s in ("学園", "学院", "王国", "帝国", "共和国", "騎士団", "教会", "大学")):
        if _tm_count(term) <= 20 and len(term) >= 3:
            return {"ja": term, "zh": "", "type": "place", "note": "pending_place"}
    return None


def extract_candidates(texts: list[str]) -> list[str]:
    cands = []
    seen = set()

    def add(x):
        x = str(x or "").strip(" 　・ー")
        if len(x) >= 2 and x not in seen and x not in STOP_TERMS:
            seen.add(x)
            cands.append(x)

    joined = "\n".join(texts or [])
    for m in KATA_RE.finditer(joined):
        add(m.group(0))
    for m in NAME_SUFFIX_RE.finditer(joined):
        base = m.group(1)
        if base and base not in STOP_TERMS and not re.fullmatch(r"[第]?[一二三四五六七八九十]+", base):
            add(base)
    for m in PLACE_SUFFIX_RE.finditer(joined):
        add(m.group(0))
    # 常见国家/地名 + 当前番已加载术语，只要正文出现就收集
    for k in PLACE_COUNTRY_FALLBACK:
        if k in joined:
            add(k)
    for k in list(DNAME.SERIES_TERMS.keys()):
        if k and k in joined:
            add(k)
    return cands


REF_NAME_RE = re.compile(r"([一-龥々ァ-ヴー・\u3041-\u309f]{2,10})(さん|くん|ちゃん|様|さま|殿|先生|先輩)")
REF_SUFFIX_ZH = {
    "様": ("大人", "殿下", "老爷", "相公", "先生"),
    "さま": ("大人", "殿下", "老爷", "相公", "先生"),
    "殿": ("大人", "殿下", "老爷", "相公", "先生"),
    "くん": ("君", "同学"),
    "君": ("君", "同学"),
    "ちゃん": ("酱", "醬", "儿", "娘"),
    "さん": ("桑", "先生", "小姐", "同学"),
    "先生": ("老师", "先生"),
    "先輩": ("前辈", "学长", "学姐"),
}
REF_NAME_STOP = set(STOP_TERMS) | {
    "旦那", "旦那様", "あなた", "あんた", "わらわ", "お前", "おまえ", "てめえ", "貴様", "きさま",
    "ママ", "パパ", "兄", "姉", "弟", "妹", "爺", "婆", "おじ", "おば", "おじい", "おばあ",
    "店員", "みんな", "こん", "こんばんは", "こんにちは", "ありがとう", "ごめん", "大丈夫",
    "これ", "それ", "あれ", "ここ", "そこ", "あそこ", "どこ", "だれ", "誰", "なに", "何",
    "わたし", "私", "ぼく", "僕", "おれ", "俺", "きみ", "君", "お客", "客", "主人", "奥",
}
# 中文参考句中出现在名字后/前的虚词与常用动词，避免把整句动词串当人名
_ZH_NAME_BREAK = set("的了在是于和与就都也还很这那有把被给对从到去来说做为地得着过吗呢吧啊们个种"
                     "要跟让向及或而但所以并请叫能会想愛爱看听问找等带陪最更再又只才不没别")
_ZH_SLICE_STOP = {
    "喜欢", "拜托", "决定", "结婚", "告诉", "今天", "现在", "真的", "非常", "已经", "怎么",
    "什么", "为什么", "那个", "这个", "我们", "你们", "他们", "她们", "大家", "自己", "这里", "那里",
    "大人", "殿下", "老爷", "相公", "先生", "小姐", "同学", "老师", "前辈", "学长", "学姐", "君", "酱",
}


def _strip_ref_ja_base(span: str) -> str:
    """去掉「今日は」「前に」「子供から」这类前置成分，保留「太一」「結束いのり」「野々倉益広」「マソ」等名字本体。"""
    span = str(span or "").strip(" 　・ー")
    # 取最靠右、后面还剩 >=2 字的助词切分：「それも憧れの宮村」→「宮村」；「結束いのり」里的「の」后只剩「り」不切
    for mm in reversed(list(re.finditer(r"(?:って|から|まで|は|が|を|に|で|と|も|へ|や|の|ね|よ|な)", span))):
        tail = span[mm.end():]
        if len(tail) >= 2 and re.match(r"[\u3040-\u30ff\u4e00-\u9fff々]", tail):
            span = tail
            break
    return span


def _zh_name_before(zh: str, marker: str, max_len: int = 4) -> list[str]:
    """在中文参考句中找「XX + marker（君/大人/...）」里的 XX。"""
    out = []
    for m in re.finditer(marker, zh):
        i = m.start() - 1
        while i >= 0 and zh[i] in " 　":
            i -= 1
        end = i + 1
        n = 0
        while i >= 0 and n < max_len:
            ch = zh[i]
            if not re.match(r"[\u4e00-\u9fff]", ch) or ch in _ZH_NAME_BREAK:
                break
            i -= 1
            n += 1
        cand = zh[i + 1:end].strip()
        if 2 <= len(cand) <= max_len and cand not in _ZH_SLICE_STOP:
            out.append(cand)
    return out


def extract_reference_name_terms(refs: list[dict]) -> list[dict]:
    """从人工双语字幕直接抽人名/称呼译名，写进统一术语表（高置信）。
    只看「名字+さん/くん/ちゃん/様/殿/先生/先輩」且在中文同句对应到
    「XX君/XX大人/XX酱/...」的条目；同一日文名取多数中文写法，汉字名优先简体同形，
    其余写法收进 bad_zh 供 post_fix 统一。"""
    votes: dict[str, collections.Counter] = {}
    for r in refs or []:
        for ja, zh in r.get("pairs") or []:
            if not ja or not zh:
                continue
            for m in REF_NAME_RE.finditer(ja):
                base = _strip_ref_ja_base(m.group(1))
                suf = m.group(2)
                base = str(base or "").strip(" 　・")
                if (len(base) < 2 or len(base) > 8 or base in REF_NAME_STOP
                        or base.lower() in REF_NAME_STOP or re.fullmatch(r"[一-龥]", base)):
                    continue
                markers = REF_SUFFIX_ZH.get(suf, ())
                # 中文名长度按日文名长度取（太一=2、マサ=2、野々倉益広=5），
                # 避免把前面的动词/客套词（「介绍金成」「建筑家野野仓益广」）一起吃进来
                max_len = min(6, max(2, len(base)))
                cands = []
                for mk in markers:
                    cands.extend(_zh_name_before(zh, mk, max_len=max_len))
                for z in cands:
                    votes.setdefault(base, collections.Counter())[z] += 1
    out = []
    for ja, c in votes.items():
        # 同句切出的「介绍金成」这类更长的动词串：若尾部是已出现的较短名字（金成），丢弃长串
        for z in list(c):
            if any(w != z and len(w) >= 2 and z.endswith(w) and len(w) < len(z) for w in c):
                del c[z]
        if not c:
            continue
        items = c.most_common()
        # Bangumi/本地角色库是标准：若能对上本番官方角色名（含前缀简称），
        # 直接用官方中文名，绝不让错位参考把「アスモデウス」学成「入间」。
        local_zh = ""
        try:
            if ja in DNAME.SERIES_TERMS and DNAME.SERIES_TERMS.get(ja):
                local_zh = str(DNAME.SERIES_TERMS.get(ja) or "").strip()
            if not local_zh:
                for _nj, _rd, _nz, _alt in (DNAME.SERIES_CHARS or []):
                    _nz = str(_nz or "").strip()
                    if not _nz:
                        continue
                    _vars = [str(_nj or "").strip()] + [x.strip() for x in str(_alt or "").split("|") if x.strip()]
                    if any((v == ja or (len(ja) >= 4 and (v.startswith(ja) or ja.startswith(v)) and min(len(v), len(ja)) >= 4))
                           for v in _vars if v):
                        local_zh = _nz
                        break
            if not local_zh:
                _rows = _db_name_rows(ja)
                if _rows and _rows[0]:
                    local_zh = _rows[0]
            # 本番有 Bangumi 官方角色表时，参考里学到的译名必须能归到官方中文名：
            # 精确相同，或是官方全名里的姓/名片段（如 ナツコ→夏子 ⊂ 广濑夏子）。
            _official_zhs = set()
            for _v in (DNAME.SERIES_TERMS or {}).values():
                _v = str(_v or "").strip()
                if _v:
                    _official_zhs.add(_v)
            for _nj, _rd, _nz, _alt in (DNAME.SERIES_CHARS or []):
                _nz = str(_nz or "").strip()
                if _nz:
                    _official_zhs.add(_nz)
            if _official_zhs:
                if not local_zh:
                    _gz = _series_given_name_zh(ja, _kana_reading(ja))
                    if _gz:
                        local_zh = _gz
                if not local_zh or not any(local_zh == z or (len(local_zh) >= 2 and local_zh in z)
                                            for z in _official_zhs):
                    continue
        except Exception:
            local_zh = ""
        if not local_zh and not _has_local_name_evidence(ja):
            # 没有本地官方字典/跨集证据的“新名字”不从对齐参考里猜（错位 ASR 会把普通词/别人名学进来）
            continue
        canon = local_zh
        # 日文汉字名：若参考里出现「日文汉字转简体」的同形写法，优先它（如 太一 而非 太壹）
        if not canon and re.fullmatch(r"[\u4e00-\u9fff]+", ja):
            simp = _opencc_s2t_round(ja)
            if simp in c:
                canon = simp
        if not canon:
            top = items[0][1]
            tied = [z for z, n in items if n == top]
            canon = sorted(tied, key=lambda x: (len(x), x))[0]
        bad = []
        for z, n in items:
            if z == canon:
                continue
            if len(z) == len(canon) and _char_sim(z, canon) >= 0.45:
                bad.append(z)
        out.append({"ja": ja, "zh": canon, "bad_zh": ",".join(dict.fromkeys(bad)),
                    "bad_ja": "", "type": "name", "note": "ref_name", "force": True,
                    "votes": dict(c)})
    return out


AMBIG_NAME_SURFACES = {
    "この", "その", "あの", "どの", "これ", "それ", "あれ", "ここ", "そこ", "あそこ", "どこ",
    "こと", "もの", "ため", "よう", "ところ",
}
_DB_NAME_CACHE: dict[str, list[str]] = {}
_KKS_NAME = None


def _db_name_rows(token: str) -> list[str]:
    """查全量人名库是否有这个精确写法；返回 name_zh 列表（可能为空串）。"""
    token = str(token or "").strip()
    if not token:
        return []
    if token in _DB_NAME_CACHE:
        return _DB_NAME_CACHE[token]
    rows: list[str] = []
    try:
        con = _con()
        if con is not None:
            rs = con.execute("SELECT name_zh FROM characters WHERE name_ja = ? LIMIT 40", (token,)).fetchall()
            rows = [str(r[0] or "").strip() for r in rs if r and str(r[0] or "").strip()]
            if not rows and rs:
                rows = [""]
    except Exception:
        rows = []
    _DB_NAME_CACHE[token] = rows
    return rows


def _kana_reading(s: str) -> str:
    global _KKS_NAME
    s = str(s or "").strip()
    if not s:
        return ""
    try:
        if _KKS_NAME is None:
            import pykakasi
            _KKS_NAME = pykakasi.kakasi()
        rd = "".join((x.get("hira") or x.get("kana") or "") for x in _KKS_NAME.convert(s))
        return DNAME._norm_kana(rd)
    except Exception:
        return ""


def _series_given_name_zh(surface: str, reading: str) -> str:
    """从当前番官方角色库（标题索引命中后加载的 SERIES_CHARS）按读音取自然中文本名。
    例：16bit 的「この葉(このは)」→「木叶」；「メイコ(めいこ)」→「芽衣子」；
    「このちゃん(この+ちゃん)」无字幕时回退「小木叶」，有字幕组译名时由词库优先。"""
    try:
        if not DNAME.SERIES_CHARS:
            return ""
        surf = str(surface or "").strip()
        r = _kana_reading(reading or surf)
        if not r:
            return ""
        nickname = surf.endswith("ちゃん") and len(surf) > 3
        target = _kana_reading(surf[:-3]) if nickname else r
        if not target:
            return ""
        vals: list[str] = []
        for name_ja, reading_ja, name_zh, ja_alt in DNAME.SERIES_CHARS:
            zh = str(name_zh or "").strip()
            if not zh:
                continue
            variants = [str(name_ja or "").strip()] + [
                x.strip() for x in str(ja_alt or "").split("|") if x.strip()
            ]
            for v in variants:
                parts = [p for p in re.split(r"[\s　]+", v) if p]
                if len(parts) < 2:
                    continue
                given_ja = parts[-1]
                surname_ja = "".join(parts[:-1])
                gr = _kana_reading(given_ja)
                rparts = [p for p in re.split(r"[\s　]+", str(reading_ja or "")) if p]
                if len(rparts) >= 2 and _kana_reading(rparts[-1]) == target:
                    # 单字汉字名（六田守→守）pykakasi 可能读不准，官方 reading_ja 末段更可靠
                    gr = _kana_reading(rparts[-1])
                if not gr:
                    continue
                ok = gr.startswith(target) if nickname else (gr == target)
                if not ok:
                    continue
                sur_zh = _opencc_s2t_round(surname_ja)
                if sur_zh and zh.startswith(sur_zh) and len(zh) > len(sur_zh):
                    given_zh = zh[len(sur_zh):]
                else:
                    continue
                vals.append(("小" + given_zh) if nickname else given_zh)
                break
        if not vals:
            return ""
        cnt = collections.Counter(vals)
        top = cnt.most_common(2)
        if len(top) == 1 or top[0][1] > top[1][1]:
            return top[0][0]
    except Exception:
        pass
    return ""


def _lev1(a: str, b: str) -> bool:
    """编辑距离是否 <=1。"""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(1 for x, y in zip(a, b) if x != y) <= 1
    if la > lb:
        a, b = b, a
        la, lb = lb, la
    i = j = 0
    diff = 0
    while i < la and j < lb:
        if a[i] == b[j]:
            i += 1; j += 1
        else:
            diff += 1
            if diff > 1:
                return False
            j += 1
    return True


_AMBIG_FULL_TAIL_STOP = {
    "会社", "学校", "世界", "物語", "場所", "町", "国", "人", "事", "ため", "まま", "前", "中",
    "他", "方", "よう", "ゲーム", "仕事", "時間", "言葉", "気持ち", "辺", "頃", "間", "後", "先",
    "内", "外", "上", "下", "側", "的", "感じ", "時代", "生活", "人生", "恋", "愛", "夢", "声",
    "顔", "手", "目", "耳", "口", "足", "頭", "体", "心", "機械", "画面", "中身", "名前", "話",
}


def _has_local_name_evidence(surface: str) -> bool:
    """候选是否得到本地标准库支持：番剧官方角色库精确名/别名、全局人名库精确行、或已有术语。
    没有本地证据的碎片（の子/弟子/コスタン）不得当人名自动入库，交给参考字幕逐行学习。"""
    x = str(surface or "").strip(" 　・ー")
    if not x:
        return False
    if x in DNAME.SERIES_TERMS and DNAME.SERIES_TERMS.get(x):
        return True
    try:
        if DNAME.SERIES_CHARS:
            for name_ja, reading_ja, name_zh, ja_alt in DNAME.SERIES_CHARS:
                if not str(name_zh or "").strip():
                    continue
                n = str(name_ja or "").strip()
                alts = [n] + [a.strip() for a in str(ja_alt or "").split("|") if a.strip()]
                for v in alts:
                    if v == x or v.replace("　", "").replace(" ", "") == x:
                        return True
        if _db_name_rows(x):
            return True
        if len(x) >= 3 and _series_given_name_zh(x, _kana_reading(x)):
            return True
    except Exception:
        pass
    return False


def _has_series_official_name(x: str) -> bool:
    """只认本番 Bangumi 官方角色/术语（精确写名或别名），不跨番查全局库。"""
    x = str(x or "").strip(" 　・ー")
    if not x:
        return False
    try:
        if DNAME.SERIES_TERMS:
            if x in DNAME.SERIES_TERMS and DNAME.SERIES_TERMS.get(x):
                return True
            for k, v in DNAME.SERIES_TERMS.items():
                if str(v or "").strip() and str(k).strip() == x:
                    return True
        for name_ja, reading_ja, name_zh, ja_alt in (DNAME.SERIES_CHARS or []):
            if not str(name_zh or "").strip():
                continue
            n = str(name_ja or "").strip()
            alts = [n] + [a.strip() for a in str(ja_alt or "").split("|") if a.strip()]
            for v in alts:
                if v == x or v.replace("　", "").replace(" ", "") == x:
                    return True
    except Exception:
        return False
    return False


def extract_episode_name_candidates(texts: list[str]) -> list[str]:
    """从本集 ASR 文本发现可能的人名：称呼后缀名、重复片假名、人名库精确命中、
    以及「このちゃん/この葉」这类指示词开头但实际是人名的写法。只保留本地标准库有证据的候选。"""
    joined = "\n".join(str(t or "") for t in texts)
    if not joined.strip():
        return []
    out, seen = [], set()
    _off_ready = bool(DNAME.SERIES_TERMS or DNAME.SERIES_CHARS)

    def add(x: str, trusted: bool = False):
        x = str(x or "").strip(" 　・ー")
        if len(x) < 2 or len(x) > 8 or x in seen:
            return
        if x in REF_NAME_STOP or x in STOP_TERMS or x in AMBIG_NAME_SURFACES:
            return
        if re.fullmatch(r"[0-9０-９一二三四五六七八九十]+", x):
            return
        if _off_ready and not trusted and not _has_series_official_name(x):
            return
        if not trusted and not _has_local_name_evidence(x):
            return
        seen.add(x)
        out.append(x)

    # 1) 称呼后缀：名字+さん/くん/ちゃん/様/殿/先生/先輩
    for m in REF_NAME_RE.finditer(joined):
        base = _strip_ref_ja_base(m.group(1))
        suf = m.group(2)
        if not base:
            continue
        if base in AMBIG_NAME_SURFACES:
            # 「このちゃん」安全地整词保护；同时找反复出现的「この葉」这类全名，避免拆成「この」
            add(base + suf)
            for mm in re.finditer(re.escape(base) + r"[一-龥々]{1,2}", joined):
                full = mm.group(0)
                if full[len(base):] in _AMBIG_FULL_TAIL_STOP:
                    continue
                if joined.count(full) >= 2:
                    add(full)
        elif len(base) >= 2 and base not in REF_NAME_STOP:
            add(base)

    # 2) 片假名专名：出现>=2次、不是高频普通外来语，且人名库有记录（ウィンテン/Windows 这类作品梗不收）
    for tok, n in collections.Counter(m.group(0) for m in KATA_RE.finditer(joined)).items():
        tok = tok.strip("・ー")
        if 2 <= len(tok) <= 8 and n >= 2 and tok not in REF_NAME_STOP and tok not in STOP_TERMS:
            if _tm_count(tok) <= 25 and _db_name_rows(tok):
                add(tok)

    # 3) 人名库精确命中（2~6字；只在分句/助词边界或重复出现时采纳）
    toks = collections.Counter()
    for line in texts:
        s = str(line or "")
        for chunk in re.split(r"[、。！？!?…‥「」『』（）()\s]+", s):
            for part in re.split(r"(?:の|は|が|を|に|で|と|も|へ|や|って)", chunk):
                part = part.strip(" 　・ー")
                if 2 <= len(part) <= 6 and re.fullmatch(r"[一-龥々ァ-ヴー・ぁ-んー]+", part):
                    toks[part] += 1
        for mm in re.finditer(r"(?:^|[、。！？\s])([ぁ-ん]{1,2}[一-龥々]{1,2})(?=[、。！？\s])", s):
            toks[mm.group(1)] += 1
    for tok, n in toks.items():
        if n < 2 or tok in REF_NAME_STOP or tok in STOP_TERMS or tok in AMBIG_NAME_SURFACES:
            continue
        if _db_name_rows(tok):
            add(tok)

    # 4) 当前已加载的人名/术语表（下一集沿用，不再重翻）
    for k in list(DNAME.SERIES_TERMS.keys()):
        if k and k in joined:
            add(k, trusted=True)
    return out


def _parse_name_prompt_out(ja: str, out: str) -> str:
    s = str(out or "").strip()
    if not s:
        return ""
    for sep in ("」", "（", "("):
        if sep in s:
            s = s.split(sep, 1)[0]
            break
    s = s.strip(" 「」『』\"'“”‘’：:，,。.！!？?")
    s = re.sub(r"^(?:人名|名字|姓名)[：:]\s*", "", s)
    if re.fullmatch(r"[\u4e00-\u9fff]{1,4}", s) and s != ja:
        return s
    return ""


_NON_NAME_FRAGMENTS = (
    "此", "这", "那", "哪", "这个", "那个", "这里", "那里", "这片", "那片",
    "东西", "家伙", "事情", "时候", "地方", "公司", "学校", "世界", "叶子",
    "什么", "怎么", "为什么", "一下", "一个", "自己", "大家",
)
_NON_NAME_WORDS = {
    "这个", "那个", "这里", "那里", "这样", "那样", "什么", "怎么", "东西", "家伙",
    "事情", "时候", "地方", "公司", "学校", "世界", "叶子", "树叶", "此叶", "小此",
    "小这", "那片", "这片", "这里的人", "那个人",
}


def _looks_like_human_name(zh: str, surface: str = "") -> bool:
    """“读一遍，像不像人名”：拦截把指示词/普通名词直译出来的假人名（此叶、小此、这片叶子…）。
    官方角色库/字幕组参考来的名字不经此门；此门只用于模型临时定名。"""
    s = str(zh or "").strip()
    if not re.fullmatch(r"[\u4e00-\u9fff]{1,4}", s):
        return False
    if s in _NON_NAME_WORDS or s in _ZH_SLICE_STOP or s in REF_NAME_STOP or s in STOP_TERMS:
        return False
    if any(frag in s for frag in _NON_NAME_FRAGMENTS):
        return False
    if len(s) == 1 and s in "的了着吗呢吧啊嗯哦一是不在有和人大小我你他她它们":
        return False
    return True


_HUMAN_NAME_EXAMPLES: list[tuple[str, str]] | None = None


def _human_name_examples() -> list[tuple[str, str]]:
    """人工/字幕组已确认的人名译法，给临时定名做风格参考（读着像自然人名的中文名）。"""
    global _HUMAN_NAME_EXAMPLES
    if _HUMAN_NAME_EXAMPLES is not None:
        return _HUMAN_NAME_EXAMPLES
    out: list[tuple[str, str]] = []
    try:
        import series_terms as _ST
        path = _ST.HERE / "style" / "human_name_examples.tsv"
    except Exception:
        path = None
    if path is not None and path.exists():
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                p = line.split("\t")
                if len(p) >= 2 and p[0].strip() and p[1].strip():
                    out.append((p[0].strip(), p[1].strip()))
        except Exception:
            pass
    _HUMAN_NAME_EXAMPLES = out
    return out


def _name_prompt(canon: str) -> str:
    examples = [f"{ja}→{zh}" for ja, zh in _human_name_examples()[:8]]
    desc = ""
    try:
        import dict_names as _D
        for k, v in (_D.SERIES_CHAR_DESCS or {}).items():
            if k == canon or canon in k or k in canon:
                desc = str(v or "").replace("\r", " ").replace("\n", " ").strip()[:110]
                break
    except Exception:
        desc = ""
    p = (
        "次の日本語の固有名詞を、中国語のアニメ字幕で自然な人名・地名として通用する表記にしてください。"
        "意味をそのまま直訳せず、実際に人名・地名として通じる漢字1〜4字だけを1つ、引用符なしで出力してください。"
        "指示語や普通名詞の直訳（この葉→此叶、このちゃん→小此 など）は禁止です。"
    )
    if examples:
        p += "字幕組の自然な訳例（この感覚で）：" + "；".join(examples) + "。"
    if desc:
        p += "人物設定参考：" + desc + "。"
    return p + "\n「%s」" % canon


def _find_asr_variants(joined: str, canonical: str, handled: set[str]) -> list[str]:
    """找与标准人名读音只差 1 个假名的 ASR 异体（た也/江藤 之类）。"""
    rc = _kana_reading(canonical)
    if len(rc) < 2:
        return []
    tokens = set()
    for m in re.finditer(r"[一-龥々ァ-ヴー・]{2,5}", joined):
        tokens.add(m.group(0))
    for m in re.finditer(r"(?:^|[、。！？\s])([ぁ-ん]{1,2}[一-龥々]{1,2})(?=[、。！？\s])", joined):
        tokens.add(m.group(1))
    out = []
    for v in tokens:
        v = v.strip(" 　・ー")
        if (not v or v == canonical or v in handled or v in DNAME.SERIES_TERMS
                or len(v) < 2 or len(v) > 4 or v in STOP_TERMS or v in REF_NAME_STOP):
            continue
        if not re.search(r"[一-龥々ァ-ヴー・]", v):
            continue
        rv = _kana_reading(v)
        if not rv or rv[0] != rc[0] or not _lev1(rc, rv):
            continue
        if _tm_count(v) > 25:
            continue
        if joined.count(v) > joined.count(canonical) * 2 + 2:
            continue
        out.append(v)
    return out


def resolve_names_before_translation(src: str, entry: dict | None, segs: list[dict], tr, log=_log_default) -> dict:
    """翻译前：从同一目录共享的人名词库/本集候选，确定本集每个人名的唯一中文写法。
    - 已有目录词库/人工参考词条直接沿用（跨集一致）；
    - 新名字用翻译模型做一次「『X』は人名です」定名，并写入番剧表 + 目录级术语表；
    - 同步发现 ASR 近音异体（た也→拓也、江藤→エト）写入 bad_ja，立刻回改本集 JA 文本。"""
    stats = {"candidates": 0, "new": 0, "updated": 0, "aliases": 0}
    try:
        if entry is None:
            entry = {"canonical": series_terms.dir_terms_path(src).parent.name, "id": series_terms.dir_terms_path(src).parent.name}
        texts = [str(s.get("text", "") or "") for s in segs]
        joined = "\n".join(texts)
        cands = extract_episode_name_candidates(texts)
        stats["candidates"] = len(cands)
        if not cands:
            return stats
        # 按读音分组：まもる/守る 是同一个名字的两种写法
        groups: dict[str, list[str]] = {}
        for c in cands:
            r = _kana_reading(c) or c
            groups.setdefault(r, []).append(c)
        # 词库/官方角色库都查不到的新名字：先尝试联网匹配 Bangumi + 萌娘百科
        try:
            def _known_name(m: str) -> bool:
                if m in DNAME.SERIES_TERMS and DNAME.SERIES_TERMS[m]:
                    return True
                rr = _kana_reading(m) or m
                for k, v in DNAME.SERIES_TERMS.items():
                    if v and (_kana_reading(k) or k) == rr:
                        return True
                return bool(_series_given_name_zh(m, rr))
            if any(not _known_name(m) for mem in groups.values() for m in mem):
                import series_terms as _ST
                if entry and entry.get("id") and not entry.get("_folder_fallback"):
                    _ST.enrich_online_characters(entry, log=log)
        except Exception as _oe:
            log("[人名] 在线补充跳过：%s" % _oe)
        new_terms = []
        handled_variants: set[str] = set()
        for r, members in groups.items():
            # 已有术语优先（人工/前几集确定的名字绝不改）；先按原字，再按同读音
            # 「めいこ」已存在而本集 ASR 写成片假名「メイコ」时也必须沿用「芽衣子」
            existing_key = next((m for m in members if m in DNAME.SERIES_TERMS and DNAME.SERIES_TERMS[m]), None)
            if not existing_key:
                for _k, _v in DNAME.SERIES_TERMS.items():
                    if _v and (_kana_reading(_k) or _k) == r:
                        existing_key = _k
                        break
            if existing_key:
                canon, zh = existing_key, DNAME.SERIES_TERMS[existing_key]
            else:
                # 取本集出现次数最多的写法作为标准日文写法
                canon = sorted(members, key=lambda x: (-joined.count(x), -len(x), x))[0]
                # 先查当前番官方角色库（按读音取自然中文本名，如 このは→木叶、めいこ→芽衣子）
                zh = _series_given_name_zh(canon, r)
                out = ""
                if zh:
                    log("[人名] 官方角色库定名：%s → %s" % (canon, zh))
                else:
                    # 官方角色库没有时再问模型一次性定名（前提提示词：要像自然人名的译法）
                    try:
                        outs = tr.batch([_name_prompt(canon)])
                        out = outs[0] if outs else ""
                    except Exception as e:
                        log("[人名] 模型定名失败 %s：%s" % (canon, e))
                    zh = _parse_name_prompt_out(canon, out)
                    if zh and not _looks_like_human_name(zh, canon):
                        log("[人名] 模型定名不像人名，丢弃：%s → %s" % (canon, zh))
                        zh = ""
                # 「この葉」之类被模型按字面译成「这个叶/那片叶子」时不能拿来做标准名
                if zh and canon.startswith(("この", "その", "あの", "どの")) and re.search(r"[这那哪]", zh):
                    tail = canon[2:]
                    simp_tail = _opencc_s2t_round(tail) if re.fullmatch(r"[一-龥々]+", tail) else ""
                    if simp_tail:
                        zh = {"この": "此", "その": "其", "あの": "彼", "どの": "哪"}.get(canon[:2], "此") + simp_tail
                        log("[人名] 指示词开头名字不走字面译法：%s → %s" % (canon, zh))
                    else:
                        zh = ""
                if not zh:
                    # 再退回全局人物库（仅当唯一一致）
                    rows = [x for x in _db_name_rows(canon) if x]
                    if rows and len(set(rows)) == 1:
                        zh = rows[0]
                if not zh:
                    log("[人名] 无法确定中文译名，跳过：%s" % canon)
                    continue
                log("[人名] 新定名：%s → %s" % (canon, zh))
                new_terms.append({"ja": canon, "zh": zh, "bad_zh": "", "bad_ja": "",
                                  "type": "name", "note": "auto_name", "force": True})
                stats["new"] += 1
            # 同读音异体：全部带称呼时就做别名行；否则不加全局 bad_ja（避免误伤普通动词）
            for m in members:
                if m == canon:
                    continue
                handled_variants.add(m)
                occ = len(re.findall(re.escape(m), joined))
                with_suf = len(re.findall(re.escape(m) + r"(?:さん|くん|ちゃん|様|さま|殿|先生|先輩)", joined))
                # 已有术语是纯假名本名（このは→木叶）时，同读音汉字写法（この葉）直接做别名，防止被直译成“这片叶子”
                pure_kana_existing = bool(re.fullmatch(r"[\u3040-\u30ffー]+", str(existing_key or "")))
                if occ and (with_suf >= occ or pure_kana_existing) and m not in DNAME.SERIES_TERMS:
                    new_terms.append({"ja": m, "zh": zh, "bad_zh": "", "bad_ja": "",
                                      "type": "name", "note": "alias_of_" + canon, "force": True})
                    stats["aliases"] += 1
            # 找跨假名/听错的异体（如 た也→拓也、江藤→エト），写入 bad_ja
            variants = _find_asr_variants(joined, canon, handled_variants)
            if variants:
                for nt in reversed(new_terms):
                    if nt["ja"] == canon and nt["note"] == "auto_name":
                        bj = [x for x in nt.get("bad_ja", "").split(",") if x]
                        for v in variants:
                            if v not in bj:
                                bj.append(v)
                        nt["bad_ja"] = ",".join(bj)
                        break
                else:
                    # canon 已存在于旧词库：追加 bad_ja 到现有行
                    new_terms.append({"ja": canon, "zh": zh, "bad_zh": "", "bad_ja": ",".join(variants),
                                      "type": "name", "note": "auto_variant", "force": True})
                log("[人名] ASR 异体并入 %s：%s" % (canon, "、".join(variants)))
        if new_terms:
            a, u, path, _rows = merge_terms_folder(
                entry, new_terms, source_note="auto_name", log=log, src=src)
            stats["updated"] += u
        # 把新学到的 bad_ja / 同音规范立刻应用到本集 JA 文本（翻译前）
        changed = 0
        for s in segs:
            t0 = str(s.get("text", "") or "")
            if not t0:
                continue
            try:
                t1 = DNAME.fix_ja(t0)
            except Exception:
                t1 = t0
            if t1 != t0:
                s["text"] = t1
                changed += 1
        stats["asr_fixed"] = changed
        if changed:
            log("[人名] 本集 ASR 异体归一 %d 句" % changed)
    except Exception as e:
        log("[人名] 翻译前人名统一跳过：%s" % e)
    return stats


def _is_ref_locked(x: dict) -> bool:
    """字幕组参考直用/歌曲参考句：原样保留，不做术语 post_fix 或人名改写。"""
    return bool(x.get("ref_zh") or x.get("ref_ja_direct") or x.get("_ref_lyric") or x.get("ref_line"))


def enforce_names_in_translation(segs_ja: list[dict], zh: list[dict], entry: dict | None,
                                 src: str | None, log=_log_default) -> dict:
    """翻译后：用当前目录/番剧人名表把本集译文里的人名统一回标准中文写法，
    并把参考/模型产出的异体写法记入 bad_zh，供同目录后续集数继续沿用。"""
    stats = {"replaced": 0, "added_bad": 0, "new_terms": 0}
    try:
        if not segs_ja or not zh:
            return stats
        # 1) 先按已有术语表做一次 post_fix（bad_zh → zh）；字幕组参考直用句原样保留，避免把昵称硬改硬译
        for z in zh:
            if _is_ref_locked(z):
                continue
            t0 = str(z.get("text", "") or "")
            if not t0:
                continue
            t1 = DNAME.post_fix(t0)
            if t1 != t0:
                z["text"] = t1
                stats["replaced"] += 1
        if not DNAME.SERIES_TERMS:
            return stats
        # 2) 同一句里「JA 名字+称呼」对应中文「XX+称呼」：按日文出现顺序对应中文称呼位置，
        #    若 XX 不是标准译名，强制改回并记 bad_zh
        new_bad: dict[str, set[str]] = collections.defaultdict(set)
        for sj, sz in zip(segs_ja, zh):
            if _is_ref_locked(sj) or _is_ref_locked(sz):
                continue
            jt = str(sj.get("text", "") or "")
            zt = str(sz.get("text", "") or "")
            if not jt or not zt:
                continue
            name_occs = []
            for m in REF_NAME_RE.finditer(jt):
                base = _strip_ref_ja_base(m.group(1))
                if base and base in DNAME.SERIES_TERMS and DNAME.SERIES_TERMS[base]:
                    name_occs.append((base, m.group(2), DNAME.SERIES_TERMS[base]))
            pos = 0
            other_zhs = set(DNAME.SERIES_TERMS.values())
            for base, suf, canon in name_occs:
                makers = REF_SUFFIX_ZH.get(suf, ())
                if not makers:
                    continue
                best = None
                for mk in sorted(makers, key=len, reverse=True):
                    mm = re.search(re.escape(mk), zt[pos:])
                    if mm:
                        ms = pos + mm.start()
                        if best is None or ms < best[1]:
                            best = (mk, ms)
                if best is None:
                    continue
                mk, ms = best
                i = ms - 1
                while i >= 0 and zt[i] in " 　":
                    i -= 1
                end = i + 1
                max_len = min(6, max(2, len(base)))
                n = 0
                while i >= 0 and n < max_len:
                    ch = zt[i]
                    if not re.match(r"[\u4e00-\u9fff]", ch) or ch in _ZH_NAME_BREAK:
                        break
                    i -= 1; n += 1
                cand = zt[i + 1:end].strip()
                new_pos = ms + len(mk)
                if (2 <= len(cand) <= max_len and cand != canon
                        and cand not in _ZH_SLICE_STOP and cand not in REF_NAME_STOP
                        and cand not in (other_zhs - {canon})):
                    zt = zt[:i + 1] + canon + zt[end:]
                    new_bad[base].add(cand)
                    stats["replaced"] += 1
                    new_pos = (i + 1) + len(canon) + len(mk)
                pos = new_pos
            # 2b) 中文里「小+标准名」的昵称写法统一回标准名（小守→守）
            for base, canon in list(DNAME.SERIES_TERMS.items()):
                if not canon or canon.startswith("小"):
                    continue
                nick = "小" + canon
                if nick in zt:
                    zt = zt.replace(nick, canon)
                    new_bad[base].add(nick)
                    stats["replaced"] += 1
            sz["text"] = zt
        # 3) 本集翻译结果里新出现的人名（称呼对）：缺则补、异则记 bad_zh，写回目录词库
        votes: dict[str, collections.Counter] = {}
        for sj, sz in zip(segs_ja, zh):
            if _is_ref_locked(sj) or _is_ref_locked(sz):
                continue
            jt = str(sj.get("text", "") or "")
            zt = str(sz.get("text", "") or "")
            if not jt or not zt:
                continue
            for m in REF_NAME_RE.finditer(jt):
                base = _strip_ref_ja_base(m.group(1))
                suf = m.group(2)
                if not base or base in REF_NAME_STOP or len(base) < 2:
                    continue
                if not _has_local_name_evidence(base):
                    continue
                if base in DNAME.SERIES_TERMS:
                    continue
                if base in AMBIG_NAME_SURFACES:
                    continue
                max_len = min(6, max(2, len(base)))
                for mk in REF_SUFFIX_ZH.get(suf, ()):
                    for cand in _zh_name_before(zt, mk, max_len=max_len):
                        votes.setdefault(base, collections.Counter())[cand] += 1
        terms = []
        for base, c in votes.items():
            if not c:
                continue
            items = c.most_common()
            canon = ""
            if re.fullmatch(r"[\u4e00-\u9fff]+", base):
                simp = _opencc_s2t_round(base)
                if simp in c:
                    canon = simp
            if not canon:
                top = items[0][1]
                tied = [z for z, n in items if n == top]
                canon = sorted(tied, key=lambda x: (len(x), x))[0]
            bad = [z for z, _n in items if z != canon and len(z) == len(canon) and _char_sim(z, canon) >= 0.45]
            terms.append({"ja": base, "zh": canon, "bad_zh": ",".join(dict.fromkeys(bad)),
                          "bad_ja": "", "type": "name", "note": "auto_mined", "force": True})
            stats["new_terms"] += 1
        # 已存在术语的 bad_zh 补写
        for base, bads in new_bad.items():
            if base in DNAME.SERIES_TERMS:
                terms.append({"ja": base, "zh": DNAME.SERIES_TERMS[base], "bad_zh": ",".join(sorted(bads)),
                              "bad_ja": "", "type": "name", "note": "auto_fix", "force": True})
                stats["added_bad"] += len(bads)
        if terms and entry is not None:
            merge_terms_folder(entry, terms, source_note="auto_post", log=log, src=src)
            # 合并后立即再 post_fix 一遍，确保本集最终统一
            for z in zh:
                t0 = str(z.get("text", "") or "")
                t1 = DNAME.post_fix(t0)
                if t1 != t0:
                    z["text"] = t1
                    stats["replaced"] += 1
        if stats["replaced"] or stats["new_terms"] or stats["added_bad"]:
            log("[人名] 译后统一：改写 %d 处 / 补异体写法 %d 个 / 新人名 %d 个" % (
                stats["replaced"], stats["added_bad"], stats["new_terms"]))
    except Exception as e:
        log("[人名] 译后人名统一跳过：%s" % e)
    return stats


def premise_prompt_text() -> str:
    """翻译前提提示词（精简版，避免拖慢每批 prefill）：专名优先官方/字幕组译名；
    无词库先按 Bangumi/萌娘百科常识匹配；仍没有就用自然人名言并全片统一；反直译假名。"""
    active = str(os.environ.get("SUBAUTO_SERIES_ACTIVE", "") or "").strip()
    items: list[str] = []
    seen_zh: set[str] = set()
    for ja, zh in reversed(list(DNAME.SERIES_TERMS.items())):
        ja, zh = str(ja or "").strip(), str(zh or "").strip()
        if (not ja or not zh or len(ja) > 10 or len(zh) > 6
                or re.search(r"\d", ja) or not re.search(r"[\u4e00-\u9fff]", zh)):
            continue
        if zh in seen_zh:
            continue
        pair = f"{ja}→{zh}"
        items.append(pair)
        seen_zh.add(zh)
        if len(items) >= 10:
            break
    items.reverse()
    lines = ["### 本片前提"]
    if active:
        lines.append(f"本片：{active}。")
    if items:
        lines.append("专名必须沿用：" + "；".join(items) + "。")
    lines.append(
        "规则：无词库的人名/地名/人物设定先按官方设定与常见中文译名（Bangumi、萌娘百科）判断；"
        "仍不确定就用自然中文姓名并全片统一；严禁直译假名（如“此叶”“小此”），读着不像人名的直接弃用。")
    return "\n".join(lines)


def apply_translation_premise(tr, log=_log_default) -> None:
    """把本片前提提示词注入翻译器 system prompt；可重复调用不重复叠加。"""
    try:
        if tr is None or getattr(tr, "lyric_mode", False):
            return
        block = premise_prompt_text()
        sys_prompt = str(getattr(tr, "sys", "") or "")
        old = str(getattr(tr, "_premise_block", "") or "")
        if old and old in sys_prompt:
            sys_prompt = sys_prompt.replace(old, block)
        else:
            sys_prompt = sys_prompt.rstrip() + "\n\n" + block
        tr.sys = sys_prompt
        tr._premise_block = block
        log("[人名] 已注入前提提示词（官方译名优先 / 反直译人名 / 全片统一）")
    except Exception as e:
        log("[人名] 前提提示词注入跳过：%s" % e)


def extract_terms(texts: list[str], pairs: list[tuple[str, str]]) -> list[dict]:
    # 已加载的更长专名（如「玉緒柄武」「希崎カルディナ」）的子串不再重复拆出来
    known_long = sorted(set(DNAME.SERIES_TERMS.keys()) | set(DNAME.SERIES_GLOSSARY_JA or []), key=len, reverse=True)
    known_long = [k for k in known_long if len(k) >= 2]
    out = []
    for c in extract_candidates(texts):
        if any(k != c and c in k for k in known_long):
            continue
        got = _resolve_candidate(c, pairs)
        if got:
            out.append(got)
    return out


def _read_folder_rows(path: Path) -> tuple[list[str], list[dict], dict[str, int]]:
    header, rows, idx = [], [], {}
    if not path.is_file():
        return header, rows, idx
    for line in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
        if not line.strip():
            continue
        if line.lstrip().startswith("#") or line.startswith("ja\t"):
            header.append(line)
            continue
        p = line.split("\t")
        while len(p) < 6:
            p.append("")
        row = {"ja": p[0].strip(), "zh": p[1].strip(), "bad_zh": p[2].strip(),
               "bad_ja": p[3].strip(), "type": p[4].strip(), "note": p[5].strip()}
        if not row["ja"]:
            continue
        idx[row["ja"]] = len(rows)
        rows.append(row)
    return header, rows, idx


def _merge_terms_to_path(path, terms: list[dict], source_note: str = "", log=_log_default,
                         ignore_loaded: bool = False):
    """把术语合并到指定 terms_folder.tsv；返回 (added, updated, path, rows)。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    old_header, rows, idx = _read_folder_rows(path)
    added = updated = 0
    # 已经在当前番剧/目录手工或全量角色库里的术语不重复写进 terms_folder.tsv；
    # 只有真正新增、或原来 zh 为空的才写入/补译。
    already_loaded = set() if ignore_loaded else (set(DNAME.SERIES_TERMS.keys()) | set(DNAME.SERIES_GLOSSARY_JA or []))
    for t in terms:
        ja = str(t.get("ja") or "").strip()
        zh = str(t.get("zh") or "").strip()
        typ = str(t.get("type") or "name").strip()
        note = str(t.get("note") or "").strip()
        bad_zh_in = str(t.get("bad_zh") or "").strip()
        bad_ja_in = str(t.get("bad_ja") or "").strip()
        if source_note and source_note not in note:
            note = (note + "|" + source_note).strip("|")
        if not ja:
            continue

        def _merge_csv(old: str, new: str) -> str:
            vals = [x.strip() for x in re.split(r"[;,；，]", old or "") if x.strip()]
            for x in re.split(r"[;,；，]", new or ""):
                x = x.strip()
                if x and x not in vals:
                    vals.append(x)
            return ",".join(vals)

        if ja in idx:
            r = rows[idx[ja]]
            changed = False
            # 人工已有译名绝不覆盖；只有原来为空、现在拿到译名时补全
            if not r["zh"] and zh:
                r["zh"] = zh
                r["type"] = typ or r["type"]
                r["note"] = note or r["note"]
                changed = True
            # 参考字幕里的异体写法并入 bad_zh/bad_ja，供 post_fix 强制统一
            bzh = _merge_csv(r.get("bad_zh", ""), bad_zh_in)
            if bzh != r.get("bad_zh", ""):
                r["bad_zh"] = bzh
                changed = True
            bja = _merge_csv(r.get("bad_ja", ""), bad_ja_in)
            if bja != r.get("bad_ja", ""):
                r["bad_ja"] = bja
                changed = True
            if changed:
                if note and note not in (r.get("note") or ""):
                    r["note"] = (r.get("note", "") + "|" + note).strip("|")
                updated += 1
            continue
        if ja in already_loaded and not t.get("force") and not bad_zh_in and not bad_ja_in:
            continue
        rows.append({"ja": ja, "zh": zh, "bad_zh": bad_zh_in, "bad_ja": bad_ja_in,
                     "type": typ, "note": note})
        idx[ja] = len(rows) - 1
        added += 1
    if added or updated or not path.exists():
        lines = ["# 统一术语表（同番/同文件夹跨集共享；可手工修改 zh，改完下一集生效）",
                 "# ja\tzh（可留空：仅统一识别写法）\tbad_zh\tbad_ja\ttype\tnote"]
        for r in rows:
            lines.append("\t".join([r["ja"], r["zh"], r["bad_zh"], r["bad_ja"], r["type"], r["note"]]))
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        if added or updated:
            log("[术语] 统一术语表 +%d 新增 / %d 补译 → %s（共 %d 条）" % (added, updated, path, len(rows)))
    # 同步到当前进程运行时（本集翻译立即生效）
    for r in rows:
        ja, zh = r["ja"], r["zh"]
        if zh:
            DNAME.SERIES_TERMS[ja] = zh
            for b in re.split(r"[;,；，]", r["bad_zh"]):
                if b.strip():
                    DNAME.SERIES_POST_FIX[b.strip()] = zh
        if ja not in DNAME.SERIES_GLOSSARY_JA:
            DNAME.SERIES_GLOSSARY_JA.append(ja)
        for b in re.split(r"[;,；，]", r["bad_ja"]):
            if b.strip():
                DNAME.SERIES_MISHEAR[b.strip()] = ja
        if ja not in [x[0] for x in DNAME.SERIES_CHARS]:
            try:
                import pykakasi
                rd = "".join((x.get("hira") or "") for x in pykakasi.kakasi().convert(ja))
            except Exception:
                rd = ""
            DNAME.SERIES_CHARS.append((ja, rd, zh, ""))
    return added, updated, path, rows


def merge_terms_folder(entry: dict, terms: list[dict], source_note: str = "", log=_log_default,
                       src: str | None = None):
    """把新术语合并进番剧术语表；若给了 src，同时写入「同一目录」目录级术语表，
    保证同一文件夹下所有视频/集数共享同一套人名。返回主表 (added, updated, path, rows)。"""
    path = series_terms._folder_terms_path(entry) if entry else series_terms.dir_terms_path(src)
    added, updated, path, rows = _merge_terms_to_path(path, terms, source_note, log=log)
    if src and terms:
        try:
            dp = series_terms.dir_terms_path(src)
            if dp.resolve() != path.resolve():
                da, du, _dp, _drows = _merge_terms_to_path(
                    dp, terms, source_note, log=log, ignore_loaded=True)
                if da or du:
                    log("[术语] 目录统一术语表 +%d 新增 / %d 补译 → %s" % (da, du, dp))
        except Exception as _e:
            log("[术语] 目录统一术语表写入失败（继续）：%s" % _e)
    return added, updated, path, rows


def _write_reference_pairs(entry: dict, refs: list[dict], log=_log_default):
    """把外部双语字幕句对并入系列 reference_pairs.tsv（供 style_memory 检索）。"""
    if not refs:
        return 0
    path = series_terms._folder_terms_path(entry).parent / "reference_pairs.tsv"
    path.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    lines = []
    if path.is_file():
        for ln in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            if ln.strip() and not ln.lstrip().startswith("#") and "\t" in ln:
                k = DNAME.norm_line_key(ln.split("\t")[0])
                if k and k not in seen:
                    seen.add(k)
                    lines.append(ln)
    added = 0
    for r in refs:
        for ja, zh in r["pairs"]:
            k = DNAME.norm_line_key(ja)
            if not k or k in seen:
                continue
            seen.add(k)
            lines.append(f"{ja}\t{zh}\t{r['name']}")
            added += 1
    if added or not path.exists():
        header = "# 同目录双语参考句对（style_memory 检索用）\tja\\tzh\\t来源\n"
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        if added:
            log("[术语] 双语参考句对 +%d → %s" % (added, path))
    return added


STYLE_REF_PAIRS = VOCAB / "style" / "reference_pairs.tsv"


def align_reference_cn_pairs(segs: list[dict], refs: list[dict]) -> list[tuple[str, str]]:
    """把参考字幕的『中文主对白』按时间轴对齐到 ASR 日文，生成 (ja, zh) 学习句对。
    不要求参考有日文主对白：桜都等字幕组常是主对白中文、日文只有 OP/ED。"""
    out = []
    seen = set()
    for r in refs or []:
        cn = r.get("cn_timed") or []
        if not cn:
            continue
        for s in segs or []:
            try:
                st, en = float(s.get("start", 0)), float(s.get("end", 0))
                ja = str(s.get("text", "") or "").strip()
            except Exception:
                continue
            if not ja or en <= st:
                continue
            dur = en - st
            hits = []
            for x in cn:
                try:
                    xst, xen = float(x.get("start", 0)), float(x.get("end", 0))
                except Exception:
                    continue
                ov = min(en, xen) - max(st, xst)
                if ov > max(0.12, 0.22 * min(dur, max(0.01, xen - xst))):
                    hits.append((xst, xen, str(x.get("text", "") or "").strip(), ov))
            if not hits:
                # 时间略有偏移：取中心最近且距离 <= 0.65s 的一句
                mid = (st + en) / 2.0
                near = []
                for x in cn:
                    xmid = (float(x.get("start", 0)) + float(x.get("end", 0))) / 2.0
                    if abs(xmid - mid) <= 0.65:
                        near.append((abs(xmid - mid), x))
                if near:
                    near.sort(key=lambda t: t[0])
                    hits = [(float(near[0][1]["start"]), float(near[0][1]["end"]),
                             str(near[0][1].get("text", "")).strip(), 0.1)]
            if not hits:
                continue
            hits.sort(key=lambda t: t[0])
            zh = " ".join(t[2] for t in hits if t[2]).strip()
            if len(ja) < 2 or len(zh) < 2:
                continue
            # 防 ASR 循环/错位污染句库：单字符异常长串、超长句、非日文碎片不沉淀
            if len(ja) > 80 or re.search(r"(.)\1{8,}", ja):
                continue
            if len(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]", ja)) < 2:
                continue
            if not re.search(r"[\u4e00-\u9fff]", zh) or re.search(r"[\u3040-\u30ff]", zh):
                continue
            ratio = len(zh) / max(1.0, float(len(ja)))
            if ratio < 0.25 or ratio > 3.0:
                continue
            k = DNAME.norm_line_key(ja)
            if not k or k in seen:
                continue
            seen.add(k)
            out.append((ja, zh))
    return out


def _append_pairs_to_tsv(path: Path, pairs: list[tuple[str, str]], note: str, log, what: str) -> int:
    if not pairs:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    seen, lines = set(), []
    if path.is_file():
        for ln in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            if ln.strip() and not ln.lstrip().startswith("#") and "\t" in ln:
                k = DNAME.norm_line_key(ln.split("\t")[0])
                if k and k not in seen:
                    seen.add(k)
                    lines.append(ln)
    added = 0
    for ja, zh in pairs:
        k = DNAME.norm_line_key(ja)
        if not k or k in seen:
            continue
        seen.add(k)
        lines.append(f"{ja}\t{zh}\t{note}")
        added += 1
    if added or not path.exists():
        header = "# 参考字幕学习句对（style_memory 检索/公共句库）\tja\\tzh\\t来源\n"
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    if added:
        log("[句库] %s +%d → %s" % (what, added, path))
    return added


def _pair_has_series_name(ja: str, zh: str) -> bool:
    """公共库只收通用句子：含本番角色名/专名的句子只进本番库，避免跨番污染。"""
    try:
        for name_ja, _rd, name_zh, _alt in DNAME.SERIES_CHARS:
            if name_ja and (name_ja in ja or (name_zh and name_zh in zh)):
                return True
        for j, z in DNAME.SERIES_TERMS.items():
            if j and len(j) >= 2 and (j in ja or (z and len(z) >= 2 and z in zh)):
                return True
    except Exception:
        pass
    return False


def _collect_from_refs_and_segs(refs: list[dict], segs: list[dict] | None) -> tuple[list[dict], list[tuple[str, str]]]:
    pairs = []
    seen = set()
    for r in refs:
        for ja, zh in r["pairs"]:
            k = DNAME.norm_line_key(ja)
            if k and k not in seen:
                seen.add(k)
                pairs.append((ja, zh))
    texts = [ja for ja, _ in pairs]
    if segs:
        texts += [str(s.get("text", "")) for s in segs if s.get("text")]
    terms = extract_terms(texts, pairs)
    return terms, pairs


def _char_sim(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    import difflib
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


_NORM_CH_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fffA-Za-z0-9\uff10-\uff19\uff21-\uff3a\uff41-\uff5a]")


def _norm_ja(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKC", str(s or ""))
    return "".join(ch for ch in s if _NORM_CH_RE.match(ch))


def _apply_norm_edits(raw: str, old_norm: str, new_norm: str) -> str:
    """只把归一化文本的差异落回 raw，保留 raw 原有标点/空格（避免整句换成无标点参考行）。"""
    import difflib
    pos = [i for i, ch in enumerate(raw) if _NORM_CH_RE.match(ch)]
    sm = difflib.SequenceMatcher(None, old_norm, new_norm, autojunk=False)
    out, cur = [], 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if i1 >= len(pos):
            out.append(raw[cur:])
            cur = len(raw)
            out.append(new_norm[j1:j2])
        elif i2 == i1:
            at = pos[i1] if i1 < len(pos) else len(raw)
            out.append(raw[cur:at])
            out.append(new_norm[j1:j2])
            cur = at
        else:
            a0, b0 = pos[i1], pos[i2 - 1] + 1
            out.append(raw[cur:a0])
            out.append(new_norm[j1:j2])
            cur = b0
    out.append(raw[cur:])
    return "".join(out)


def align_terms_to_reference(segs: list[dict], refs: list[dict], entry: dict, log=_log_default) -> int:
    """同一时间轴参考日文台词里的专名/术语 → MOSS 同段文本的专名对齐。
    只改专名，且仅在参考字幕与当前视频时间高度重叠（同一集）时启用。"""
    timed = []
    for r in refs:
        for x in (r.get("timed") or []):
            timed.append({**x, "src": r["name"]})
    if not timed or not segs:
        return 0
    # 是否同一视频：参考时间轴与 MOSS 段有足够多重叠（>60% 段被覆盖）
    covered = 0
    for s in segs:
        st, en = float(s.get("start", 0)), float(s.get("end", 0))
        dur = max(0.01, en - st)
        for x in timed:
            ov = min(en, x["end"]) - max(st, x["start"])
            if ov > 0.35 * min(dur, max(0.01, x["end"] - x["start"])) and ov > 0.15:
                covered += 1
                break
    if covered < max(3, int(len(segs) * 0.55)):
        log("[术语] 参考《%s》的日文时间轴仅覆盖 %d/%d 句（多数只有中文主对白、日文仅 OP/ED），不做日文专名替换；中文参考句对按时间对齐学习" % (
            (refs[0].get("name", "?") if refs else "?"), covered, len(segs)))
        return 0
    # 构建参考侧专名集合：已加载术语 + 从参考文本/本段抽取的有中文/待定候选
    known = set(DNAME.SERIES_GLOSSARY_JA) | set(DNAME.SERIES_TERMS)
    terms, _pairs = _collect_from_refs_and_segs(refs, segs)
    for t in terms:
        if t.get("ja"):
            known.add(t["ja"])
    known = sorted([x for x in known if len(x) >= 2 and x not in STOP_TERMS], key=len, reverse=True)
    # 单字名（如「隼」）：只允许来自当前番角色全名（粕壁隼）且参考字幕里带称呼出现时对齐
    char_full = []
    try:
        char_full = [str(x[0]) for x in DNAME.SERIES_CHARS if x and x[0] and len(str(x[0])) >= 2]
    except Exception:
        pass
    ref_single = set()
    if char_full:
        for x in timed:
            for m in NAME_SUFFIX_RE.finditer(x["text"]):
                b = m.group(1)
                if len(b) == 1 and any(b in fn for fn in char_full):
                    ref_single.add(b)
    suffix_groups = [("ちゃん",), ("くん", "君"), ("さん", "様", "さま"), ("殿下",), ("先生",), ("先輩",)]

    def _cand_conflicts(cand: str, term: str) -> bool:
        # 同一中文译名的日文异体（如 マサ/マソ 都译「魔素」）不算冲突，应允许对齐
        tz = DNAME.SERIES_TERMS.get(term)
        cz = DNAME.SERIES_TERMS.get(cand)
        if tz and cz and tz == cz:
            return False
        return any(cand in k or k in cand for k in known if k != term)

    changed = 0
    for s in segs:
        txt = str(s.get("text", "") or "")
        if not txt:
            continue
        st, en = float(s.get("start", 0)), float(s.get("end", 0))
        dur = max(0.01, en - st)
        ref_lines = []
        for x in timed:
            ov = min(en, x["end"]) - max(st, x["start"])
            if ov > 0.35 * min(dur, max(0.01, x["end"] - x["start"])) and ov > 0.15:
                ref_lines.append(x["text"])
        if not ref_lines:
            continue
        ref = " ".join(ref_lines)
        for term in list(known) + sorted(ref_single):
            if term not in ref:
                continue
            if term in txt and len(term) >= 2:
                continue
            if len(term) == 1 and any(term + rs in txt for grp in suffix_groups for rs in grp):
                continue
            # 参考里术语带称呼后缀，而 MOSS 同位置是短的错听（如 秋水ちゃん vs 海ちゃん；
            # 隼君 vs 隼人くん）；君/くん 视为同组称呼。
            placed = False
            for grp in suffix_groups:
                rs = next((x for x in grp if (term + x) in ref), None)
                if not rs:
                    continue
                for ms in grp:
                    m = re.search(r"([一-龥ァ-ヴー・]{1,5})" + re.escape(ms), txt)
                    if not m or m.group(1) == term:
                        continue
                    cand = m.group(1)
                    if abs(len(cand) - len(term)) > 2:
                        continue
                    # 保护已有术语不被误改（同一中文译名的异体允许互相归一）
                    if not _cand_conflicts(cand, term):
                        txt = txt[:m.start()] + term + rs + txt[m.end():]
                        changed += 1
                        placed = True
                        break
                if placed:
                    break
            if placed:
                continue
            # 其余情况：在该段找与术语读音/字形最接近的短片段替换（高阈值）
            try:
                import pykakasi
                _kks = pykakasi.kakasi()
                tk = "".join((x.get("hira") or "") for x in _kks.convert(term))
            except Exception:
                tk = term
            best = None
            L = len(term)
            for n in range(max(1, L - 1), L + 2):
                for i in range(0, max(0, len(txt) - n + 1)):
                    span = txt[i:i + n]
                    if any(ch in span for ch in "、。，,.!?！？「」『』（）() 　"):
                        continue
                    try:
                        sk = "".join((x.get("hira") or "") for x in _kks.convert(span))
                    except Exception:
                        sk = span
                    ksim = _char_sim(tk, sk)
                    csim = _char_sim(term, span)
                    sc = max(ksim, csim)
                    # 上下文相似度（前后 1 字）
                    ctx = 0.0
                    if i > 0:
                        ctx += 0.5 if term in ref and ref.find(term) > 0 and ref[ref.find(term) - 1] == txt[i - 1] else 0.0
                    if sc >= 0.72 and sc > 0.0:
                        if best is None or sc > best[0]:
                            best = (sc, i, i + n)
            if best and best[0] >= 0.72:
                sc, i, j = best
                span = txt[i:j]
                if not _cand_conflicts(span, term):
                    txt = txt[:i] + term + txt[j:]
                    changed += 1
        # 同时间轴参考日文整句近邻对齐：只对高相似、非包含关系的行做局部校正
        if len(ref_lines) == 1 or (len(ref_lines) > 1 and len("".join(ref_lines)) <= 80):
            ref_txt = "".join(re.sub(r"\s+", "", x) for x in ref_lines)
            mn = _norm_ja(txt)
            rn = _norm_ja(ref_txt)
            if len(rn) >= 4 and mn and rn not in mn and mn not in rn:
                sim = _char_sim(mn, rn)
                dist = round((1.0 - sim) * max(len(mn), len(rn)))
                if sim >= 0.78 and dist <= max(2, int(0.22 * len(rn))):
                    new_txt = _apply_norm_edits(txt, mn, rn)
                    if new_txt and new_txt != txt:
                        txt = new_txt
                        changed += 1
        s["text"] = txt
    if changed:
        log("[术语] 参考字幕专名/近邻整句对齐 %d 处" % changed)
    return changed


def apply_reference_lyrics(segs: list[dict], song_lines: list[dict], label: str = "OP",
                           tag: str = "op", log=_log_default) -> tuple[int, int]:
    """参考字幕含 OP/ED 日/中歌词时，直接用参考歌词替换 ASR 的歌曲段（字幕组质量优先）。
    返回 (替换掉的 ASR 段数, 写入的参考歌词行数)。"""
    if not segs or not song_lines:
        return 0, 0
    starts = [float(x["start"]) for x in song_lines if str(x.get("ja", "")).strip() or str(x.get("zh", "")).strip()]
    ends = [float(x["end"]) for x in song_lines if str(x.get("ja", "")).strip() or str(x.get("zh", "")).strip()]
    if not starts or not ends:
        return 0, 0
    a, b = min(starts) - 0.6, max(ends) + 0.6
    kept, removed = [], 0
    for s in segs:
        st, en = float(s.get("start", 0)), float(s.get("end", 0))
        dur = max(0.01, en - st)
        ov = max(0.0, min(en, b) - max(st, a))
        center = (st + en) / 2.0
        if (ov >= 0.5 * dur) or (a <= center <= b):
            removed += 1
        else:
            kept.append(s)
    inserted = []
    cn_only = 0
    for x in sorted(song_lines, key=lambda z: float(z["start"])):
        ja = str(x.get("ja", "") or "").strip()
        zh = str(x.get("zh", "") or "").strip()
        if not ja and not zh:
            continue
        if not ja:
            cn_only += 1
        inserted.append({
            "start": float(x["start"]), "end": float(x["end"]), "text": ja,
            "ref_zh": zh,
            "_ref_lyric": True, "_ref_src": tag,
        })
    if not inserted:
        return removed, 0
    kept.extend(inserted)
    kept.sort(key=lambda z: (float(z.get("start", 0)), float(z.get("end", 0))))
    segs[:] = kept
    log("[参考] %s 歌词采用字幕组参考：替换 ASR 段 %d 段 → 写入参考歌词 %d 句%s" % (
        label, removed, len(inserted), ("（其中纯中文 %d 句）" % cn_only) if cn_only else ""))
    return removed, len(inserted)


def apply_reference_op_lyrics(segs: list[dict], op_lines: list[dict], log=_log_default) -> tuple[int, int]:
    """兼容旧调用：参考 OP 日/中歌词替换 ASR OP 段。"""
    return apply_reference_lyrics(segs, op_lines, label="OP", tag="op", log=log)


def attach_reference_zh(segs: list[dict], refs: list[dict], log=_log_default) -> int:
    """把参考中文主对白按时间贴到 ASR 段上（seg['ref_zh']）；只贴能对应上的段，
    由翻译阶段决定“整句记忆/译后对比”，不直接改 ASR 文本。"""
    if not segs or not refs:
        return 0
    cn = [x for r in refs for x in (r.get("cn_timed") or [])]
    if not cn:
        return 0
    n = 0
    for s in segs:
        if s.get("_ref_lyric") or str(s.get("ref_zh", "") or "").strip():
            continue
        st, en = float(s.get("start", 0)), float(s.get("end", 0))
        dur = max(0.01, en - st)
        hits = []
        seen = set()
        for r in cn:
            rd = max(0.01, float(r["end"]) - float(r["start"]))
            ov = max(0.0, min(en, float(r["end"])) - max(st, float(r["start"])))
            rc = (float(r["start"]) + float(r["end"])) / 2.0
            sc = (st + en) / 2.0
            if ov >= 0.25 * min(dur, rd, 1.5) or abs(rc - sc) <= 0.75:
                tx = str(r.get("text", "") or "").strip()
                if tx and tx not in seen:
                    seen.add(tx)
                    hits.append((float(r["start"]), tx))
        if hits:
            hits.sort()
            s["ref_zh"] = " ".join(x[1] for x in hits)
            n += 1
    if n:
        log("[参考] 参考中文主对白按时间贴到 ASR 段：%d 段（供整句参考/译后对比）" % n)
    return n


_SPLIT_PUNCT = "。！？!?、，,;；"


def _split_ja_like_refs(text: str, ref_rows: list[dict]) -> list[str]:
    """把一条合并 ASR 日文按参考中文行的节奏切成 k 份：优先句读标点，其次按长度比例。"""
    text = str(text or "").strip()
    k = len(ref_rows)
    if k <= 1:
        return [text]
    if not text:
        return [""] * k
    weights = [max(1, len(str(r.get("text", "") or ""))) for r in ref_rows]
    total_w = float(sum(weights))
    # 计算归一化目标位置（不含末尾）
    targets = []
    acc = 0.0
    for w in weights[:-1]:
        acc += w
        targets.append(int(round(len(text) * acc / total_w)))
    cuts = []
    last = 0
    for ti, t in enumerate(targets):
        lo = last + 1
        hi = len(text) - (k - ti - 1)
        if lo >= hi:
            cuts.append(max(lo, min(hi, t)))
            last = cuts[-1]
            continue
        # 句末标点优先于逗号：宁可按句号切，不要切成「ああ、 / しんどい。」这种半句
        cand_end = [p + 1 for p, ch in enumerate(text) if ch in "。！？!?" and lo <= p + 1 <= hi]
        cand_any = [p + 1 for p, ch in enumerate(text) if ch in _SPLIT_PUNCT and lo <= p + 1 <= hi]
        cand = cand_end or cand_any
        if cand:
            best = min(cand, key=lambda x: abs(x - t))
            # 句末标点本身是可靠句界；逗号只允许靠近目标位置时才用
            if cand_end or abs(best - t) <= max(3, len(text) // (k * 2)):
                cuts.append(best)
                last = best
                continue
        best = max(lo, min(hi, t))
        cuts.append(best)
        last = best
    pieces = []
    prev = 0
    for c in cuts + [len(text)]:
        pieces.append(text[prev:c].strip())
        prev = c
    if len(pieces) != k or any(not p for p in pieces):
        # 兜底：无法按标点/比例切干净时，按长度均分
        pieces = []
        prev = 0
        for i in range(1, k):
            c = int(round(len(text) * i / float(k)))
            pieces.append(text[prev:c].strip()); prev = c
        pieces.append(text[prev:].strip())
    return pieces


def reseg_with_reference(segs: list[dict], refs: list[dict], log=_log_default) -> dict:
    """用高质量参考字幕的主对白时间轴校准时轴并切开合并段。
    - 一段 ASR 对应多条参考中文：按参考时间切开文本，行时间直接采用参考时间；
    - 一段对一行：时间采用参考时间（参考时轴视为标准），不丢文本；
    - 挂上每段的 ref_zh，翻译阶段可整句采用参考译文。
    返回 {"segments", "retimed", "split"}。"""
    stat = {"segments": 0, "retimed": 0, "split": 0}
    cn = sorted([x for r in refs for x in (r.get("cn_timed") or [])],
                key=lambda x: (float(x["start"]), float(x["end"])))
    if not segs or not cn:
        return stat
    # 每条参考中文行只分配给重叠最好的一个 ASR 段，避免相邻 ASR 段重叠时把同一句复制两遍。
    ordered = sorted([s for s in segs if not s.get("_ref_lyric")],
                     key=lambda x: (float(x.get("start", 0)), float(x.get("end", 0))))
    lyric = [s for s in segs if s.get("_ref_lyric")]
    by_idx = {i: [] for i in range(len(ordered))}
    for r in cn:
        rs, re_ = float(r["start"]), float(r["end"])
        rd = max(0.01, re_ - rs)
        rc = (rs + re_) / 2.0
        best_i, best_key = None, None
        for i, s in enumerate(ordered):
            st, en = float(s.get("start", 0)), float(s.get("end", 0))
            dur = max(0.01, en - st)
            ov = max(0.0, min(en, re_) - max(st, rs))
            sc = (st + en) / 2.0
            center_gap = abs(rc - sc)
            if not (ov >= 0.25 * min(dur, rd, 1.5) or center_gap <= 0.75):
                continue
            key = (ov, -center_gap)
            if best_key is None or key > best_key:
                best_key, best_i = key, i
        if best_i is not None:
            by_idx[best_i].append(r)

    out = list(lyric)
    for i, s in enumerate(ordered):
        hits = sorted(by_idx.get(i) or [], key=lambda x: (float(x["start"]), float(x["end"])))
        if not hits:
            # 没有参考对应：保留原段，不强行改时轴
            out.append(s)
            continue
        key_set = set()
        uniq = []
        for r in hits:
            key = (round(float(r["start"]), 2), round(float(r["end"]), 2), str(r.get("text", "")))
            if key not in key_set:
                key_set.add(key)
                uniq.append(r)
        hits = uniq
        pieces_text = _split_ja_like_refs(str(s.get("text", "") or ""), hits)
        if len(hits) == 1:
            ns = dict(s)
            ns["start"] = round(float(hits[0]["start"]), 3)
            ns["end"] = round(float(hits[0]["end"]), 3)
            ns["ref_zh"] = str(hits[0].get("text", "") or "").strip()
            out.append(ns)
            stat["retimed"] += 1
            continue
        # 多对一：切开，每段采用参考行起止；保留原段附带的字段
        for r, pt in zip(hits, pieces_text):
            if not pt:
                continue
            ns = dict(s)
            ns.pop("ref_zh", None)
            ns["start"] = round(float(r["start"]), 3)
            ns["end"] = round(float(r["end"]), 3)
            ns["text"] = pt
            ns["ref_zh"] = str(r.get("text", "") or "").strip()
            ns["_ref_split"] = True
            out.append(ns)
        stat["split"] += len(hits) - 1
        stat["retimed"] += len(hits)
    out.sort(key=lambda x: (float(x.get("start", 0)), float(x.get("end", 0))))
    segs[:] = out
    stat["segments"] = len(out)
    if stat["retimed"]:
        log("[参考] 时轴/分句采用字幕组参考：校准 %d 段，切开合并段 %d 刀" % (
            stat["retimed"], stat["split"]))
    return stat


def learn_bad_zh_variants(cn_pairs: list[tuple[str, str]], log=_log_default) -> list[dict]:
    """从参考句对里发现 Bangumi 标准名的异体译法（如 チルチャック：奇尔查克 vs Bangumi 齐尔查克），
    写入内存 post_fix 并返回可落盘术语行，保证参考译文也不能把 Bangumi 标准名带歪。"""
    out = []
    if not cn_pairs:
        return out
    terms = [(j, z) for j, z in (getattr(DNAME, "SERIES_TERMS", {}) or {}).items()
             if len(str(j or "")) >= 2 and len(str(z or "")) >= 3 and str(j) != str(z)]
    if not terms:
        return out
    seen = set()
    for ja, zh in cn_pairs:
        if not ja or not zh:
            continue
        for jt, canon in terms:
            if jt not in ja or canon in zh:
                continue
            L = len(canon)
            best, best_hit = "", 0
            for i in range(0, max(0, len(zh) - L + 1)):
                w = zh[i:i + L]
                if not re.fullmatch(r"[\u4e00-\u9fff]+", w):
                    continue
                hit = sum(min(w.count(ch), canon.count(ch)) for ch in set(w))
                if hit > best_hit:
                    best, best_hit = w, hit
            if best and min(len(canon) - 1, 3) <= best_hit < L and (jt, best) not in seen:
                seen.add((jt, best))
                pf = getattr(DNAME, "SERIES_POST_FIX", None)
                if isinstance(pf, dict) and best not in pf:
                    pf[best] = canon
                    log("[人名] 参考异体译名按 Bangumi 标准归一：%s → %s（%s）" % (best, canon, jt))
                out.append({"ja": jt, "zh": canon, "bad_zh": best, "type": "name",
                            "note": "参考异体名按 Bangumi 标准归一"})
    return out


def _ref_time_coverage(segs: list[dict], refs: list[dict]) -> float:
    # 中文主对白时间轴同样代表参考覆盖（很多字幕组只给中文主对白+OP/ED日文）
    timed = [x for r in refs for x in ((r.get("timed") or []) + (r.get("cn_timed") or []))]
    if not segs or not timed:
        return 0.0
    cov = 0
    for s in segs:
        st, en = float(s.get("start", 0)), float(s.get("end", 0))
        dur = max(0.01, en - st)
        for x in timed:
            ov = min(en, float(x.get("end", 0))) - max(st, float(x.get("start", 0)))
            if ov > 0.35 * min(dur, max(0.01, float(x.get("end", 0)) - float(x.get("start", 0)))) and ov > 0.15:
                cov += 1
                break
    return cov / float(len(segs))


def apply(src: str, entry: dict | None, segs: list[dict], log=_log_default, update_only: bool = False,
          song_like: bool = False, refs: list[dict] | None = None) -> dict:
    """在 ASR 后、翻译前调用：发现/合并术语、同时间轴参考专名对齐。
    song_like=True（OP/ED/PV 等歌曲）时不做术语抽取，避免把歌词里的拟声/外来语当人名沉淀。
    refs 可由上游传入（ASR 后经时轴校验的最终参考，防止重新探测又选回错集字幕）。"""
    stats = {"refs": 0, "added": 0, "updated": 0, "aligned": 0, "path": "", "ref_cover": 0.0,
             "op_lyrics": 0, "ed_lyrics": 0, "ref_zh_segs": 0, "ref_path": "",
             "retimed": 0, "ref_split": 0}
    if entry is None or not segs or song_like:
        return stats
    try:
        refs = refs if refs is not None else detect_bilingual_refs(src)
        stats["refs"] = len(refs)
        stats["ref_cover"] = round(_ref_time_coverage(segs, refs), 2) if refs else 0.0
        cn_pairs = []
        refs_for_terms = refs
        if refs:
            r0 = refs[0]
            log("[参考] 选中《%s》（优先级 %s；日文时间轴 %d 句，中文主对白 %d 句，OP 歌词 %d 句，ED 歌词 %d 句）" % (
                r0.get("rel") or r0.get("name"), r0.get("priority"), len(r0.get("timed") or []),
                len(r0.get("cn_timed") or []), len(r0.get("op_lyrics") or []), len(r0.get("ed_lyrics") or [])))
            stats["ref_path"] = str(r0.get("path") or "")
            if not update_only and r0.get("op_lyrics"):
                _rm, _ins = apply_reference_lyrics(segs, r0.get("op_lyrics") or [], label="OP", tag="op", log=log)
                stats["op_lyrics"] = _ins
            if not update_only and r0.get("ed_lyrics"):
                _rm, _ins = apply_reference_lyrics(segs, r0.get("ed_lyrics") or [], label="ED", tag="ed", log=log)
                stats["ed_lyrics"] = _ins
            if not update_only and (r0.get("cn_timed") or []):
                _rstat = reseg_with_reference(segs, [r0], log=log)
                stats["retimed"] = _rstat.get("retimed", 0)
                stats["ref_split"] = _rstat.get("split", 0)
            refs_for_terms = [dict(r, pairs=list(r.get("pairs") or [])) for r in refs]
            _ref_has_ja = any((r.get("timed") or []) or (r.get("pairs") or []) for r in refs)
            if _ref_has_ja:
                attach_reference_zh(segs, refs, log=log)
                stats["ref_zh_segs"] = sum(1 for s in segs if str(s.get("ref_zh", "") or "").strip())
                _write_reference_pairs(entry, refs, log=log)
                cn_pairs = align_reference_cn_pairs(segs, refs)
            else:
                # 中文单语参考：没有可信日文金标，ASR 对齐出的日文常带同音错字（如 飼われてる→われてる），
                # 只用于本集输出对齐，禁止写入公共/单番句库和异体名学习，避免长期污染。
                attach_reference_zh(segs, refs, log=log)
                stats["ref_zh_segs"] = sum(1 for s in segs if str(s.get("ref_zh", "") or "").strip())
                log("[参考学习] 中文单语参考无日文金标，跳过句对入库（只保留本集输出对齐）")
            if cn_pairs:
                _append_pairs_to_tsv(
                    series_terms._folder_terms_path(entry).parent / "reference_pairs.tsv",
                    cn_pairs, "ref-cn:" + r0.get("name", ""), log,
                    "本番参考句对（中文主对白按时间对齐 ASR）")
                pub_pairs = [(j, z) for j, z in cn_pairs
                             if 3 <= len(j) <= 60 and not _pair_has_series_name(j, z)]
                _append_pairs_to_tsv(STYLE_REF_PAIRS, pub_pairs, "public:" + r0.get("name", ""),
                                     log, "公共句库（无本番专名的通用句）")
            if cn_pairs and not update_only:
                try:
                    bad_terms = learn_bad_zh_variants(cn_pairs, log=log)
                    if bad_terms:
                        merge_terms_folder(entry, bad_terms, source_note="ref_variant", log=log, src=src)
                except Exception as _lv_e:
                    log("[人名] 参考异体名学习跳过：%s" % _lv_e)
            elif cn_pairs:
                try:
                    learn_bad_zh_variants(cn_pairs, log=log)
                except Exception as _lv_e:
                    log("[人名] 参考异体名学习跳过：%s" % _lv_e)
            # 人名/术语只从字幕自带的高质量双语对（pairs）学习；ASR 对齐得到的 cn_pairs
            # 只用于句对记忆，禁止回灌人名提取（错位/近音会把「アスモデウス」学成「入间」）。
            refs_for_terms = [dict(r, pairs=list(r.get("pairs") or [])) for r in refs]
        if not update_only:
            # 有人工参考字幕：抽「人名+称呼」译名；Bangumi 已有的人名是标准，绝不让参考覆盖
            ref_name_terms = extract_reference_name_terms(refs_for_terms) if refs_for_terms else []
            if ref_name_terms:
                ref_name_terms = [
                    t for t in ref_name_terms
                    if not (t.get("ja") in DNAME.SERIES_TERMS and DNAME.SERIES_TERMS.get(t.get("ja")))
                ]
            if ref_name_terms:
                an, un, pathn, _rowsn = merge_terms_folder(
                    entry, ref_name_terms,
                    source_note=("ref:" + ",".join(r["name"] for r in refs[:2]) if refs else "ref_name"),
                    log=log, src=src)
                stats["added"] += an
                stats["updated"] += un
                stats["path"] = str(pathn)
            terms, _pairs = _collect_from_refs_and_segs(refs_for_terms, segs)
            if terms:
                a, u, path, _rows = merge_terms_folder(
                    entry, terms, source_note=("ref:" + ",".join(r["name"] for r in refs[:2]) if refs else "asr"),
                    log=log, src=src)
                stats["added"] += a
                stats["updated"] += u
                stats["path"] = str(path)
            if refs:
                stats["aligned"] = align_terms_to_reference(segs, refs, entry, log=log)
        # 对齐/共识后可能有新专名出现：再扫一遍本集文本（只增不覆盖）
        terms2 = extract_terms([str(s.get("text", "")) for s in segs if s.get("text")],
                               [p for r in refs for p in r["pairs"]])
        if terms2:
            a2, u2, path2, _rows2 = merge_terms_folder(
                entry, terms2, source_note=("ref" if refs else "asr"), log=log, src=src)
            stats["added"] += a2
            stats["updated"] += u2
            stats["path"] = str(path2)
        return stats
    except Exception as e:
        log("[术语] 统一术语处理跳过：%s" % e)
        return stats