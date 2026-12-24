# -*- coding: utf-8 -*-
"""歌词分层：把 OP / ED / BGM 歌词与普通对白分开，并给出对应的全局 ASS 样式名。

设计约束（宁可漏判，绝不把普通对白误判成歌词）：
  1. 单句：短（<=44 字）、无引号、假名比例高（>=0.24）、不是长句带句末标点；
  2. 成组：至少连续 3 句满足单句条件，整组批特征再按旧规则复核（平均 <=28 字、句末标点 <=34%）；
  3. 位置：组结束 <= 7 分钟 → OP（片头）；组位于片尾最后 7 分钟且收在最后 3 分钟内 → ED；
     其余 → BGM（插曲，中段）。
  4. 独立歌曲文件（--song / 文件名含 OP/ED/PV/OST）：强制整首按 OP/ED 歌词样式。

布局（全部在 init/ass_global_styles.txt 里配置，改样式只改那一个文件）：
  OP/ED：中文底部 LyricCN，日文顶部 LyricJP
  BGM  ：日文顶部 BgmLyricJP，中文顶部紧邻其下 BgmLyricCN（不占底部对白区）
"""
from __future__ import annotations

import collections
import re

# 全局样式名（与 init/ass_global_styles.txt 保持一致）
STYLE_LYRIC_CN = "LyricCN"
STYLE_LYRIC_JP = "LyricJP"
STYLE_BGM_CN = "BgmLyricCN"
STYLE_BGM_JP = "BgmLyricJP"

ROLE_OP = "op"
ROLE_ED = "ed"
ROLE_BGM = "bgm"

_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_HAN_KANA_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
_QUOTE_RE = re.compile(r"[「」『』]")
_END_PUNCT_RE = re.compile(r"[。！？!?]$")
_ANY_END_PUNCT_RE = re.compile(r"[。！？!?]")

# 时间阈值（秒）
OP_MAX_START = 360.0       # OP 必须在片头 6 分钟内开始
OP_MAX_END = 420.0         # 且在 7 分钟内结束
ED_TAIL_WINDOW = 420.0     # ED 必须在结束前 7 分钟以内开始
ED_NEAR_END = 180.0        # 且必须收在结束前 3 分钟以内
RUN_MAX_GAP = 16.0         # 歌词句间最大间隔（中间可能夹一句对白；ED 前奏常见 ~15s 空档）
RUN_MAX_SPAN = 420.0       # 单段歌词最长 7 分钟


def is_lyric_line(text, allow_punct=False):
    """保守判断单句是否像歌词（只作为候选，最终还要过成组校验）。

    allow_punct=False：严格档，带。！？!? 的短句一律视为对白（用于 BGM/strict 判定）。
    allow_punct=True ：宽松档，仅供 OP/ED（片头/片尾固定区域）兜底，允许单句带一个句末标点。
    """
    r = str(text or "").strip()
    if not r:
        return False
    if len(r) > 44:
        return False
    if _QUOTE_RE.search(r):
        return False
    if not allow_punct:
        if _ANY_END_PUNCT_RE.search(r):
            # 歌词句子通常不带句末标点；带「。！？!?」的短句多为对白，一律保守判为对白
            return False
    else:
        if len(_ANY_END_PUNCT_RE.findall(r)) >= 2:
            return False
        if _END_PUNCT_RE.search(r) and len(r) > 28:
            return False
    kana = len(_KANA_RE.findall(r))
    total = len(_HAN_KANA_RE.findall(r))
    if kana < 2 or not total:
        return False
    if kana / total < 0.24:
        return False
    return True


def looks_like_lyric_batch(texts, allow_punct=False):
    """整批文本是否像歌词：与 Translator 旧规则保持一致（短句/无引号/少句末标点/高假名）。"""
    if not texts or len(texts) < 3:
        return False
    rows = [str(t or "").strip() for t in texts if str(t or "").strip()]
    if len(rows) < 3:
        return False
    if any(len(r) > 44 for r in rows):
        return False
    avg = sum(len(r) for r in rows) / len(rows)
    if avg > 28:
        return False
    # 极短片段（如 10 秒 5 句短对白，总字数 < 24）不按 OP/ED 歌词处理，避免对白被歌词化翻译
    if sum(len(r) for r in rows) < 24:
        return False
    if any(_QUOTE_RE.search(r) for r in rows):
        return False
    punct = sum(1 for r in rows if _END_PUNCT_RE.search(r))
    if punct / len(rows) > (1.0 if allow_punct else 0.34):
        return False
    kana = sum(len(_KANA_RE.findall(r)) for r in rows)
    total = sum(len(_HAN_KANA_RE.findall(r)) for r in rows)
    if not total or kana / total < 0.24:
        return False
    return True


def _t(seg, key, default=0.0):
    try:
        v = seg.get(key, default)
        return float(v) if v is not None else default
    except (TypeError, ValueError):
        return default


def _run_has_dialogue_fingerprint(idx, refs):
    """整组否决：称呼/寒暄/礼貌体达到一定比例时，整组按对白处理，防止把开场演讲误判成 OP。
    真实 OP/ED 歌词里这些口语标记通常很少；宁可漏判歌词，也不把大段对白送进歌词样式。"""
    n = len(idx)
    if n <= 0:
        return False
    texts = [str(refs[i] or "") for i in idx]
    dm = sum(1 for t in texts if _DIALOGUE_MARK_RE.search(t))
    if dm >= max(2, int(n * 0.2)):
        return True
    pol = sum(1 for t in texts if _POLITE_END_RE.search(t.strip()))
    if pol >= max(2, int(n * 0.2)):
        return True
    return False


def _find_runs(segs, refs, allow_punct=False):
    """把候选歌词句按时间间隔聚成组，并按成组规则过滤。返回 [(indices, start, end), ...]。"""
    runs = []
    cur = []
    last_end = None
    cur_start = None
    for i, s in enumerate(segs):
        # 参考字幕已确认是主对白的段（ref_zh 且非 _ref_lyric），绝不参与 OP/ED/BGM 歌词成组，
        # 防止动作/战斗场景连续短句被误判成 BGM 歌词顶到画面上方。
        if s.get("ref_zh") and not s.get("_ref_lyric"):
            continue
        if not is_lyric_line(refs[i], allow_punct=allow_punct):
            continue
        st, en = _t(s, "start"), _t(s, "end")
        if en < st:
            en = st
        if cur and st - last_end <= RUN_MAX_GAP and st - cur_start <= RUN_MAX_SPAN:
            cur.append(i)
            last_end = max(last_end, en)
        else:
            if cur:
                runs.append((cur, cur_start, last_end))
            cur = [i]
            cur_start = st
            last_end = en
    if cur:
        runs.append((cur, cur_start, last_end))

    out = []
    need_n = 6 if allow_punct else 3
    min_density = 0.55 if allow_punct else 0.5
    for idx, rs, re_ in runs:
        if len(idx) < need_n:
            continue
        span = re_ - rs
        # 严格档：3 句必须横跨至少 24 秒（排除几秒钟内三句短对白的误判）；4 句以上才可直接成组
        if not allow_punct and len(idx) < 4 and span < 24.0:
            continue
        if allow_punct and span < 24.0:
            continue
        texts = [refs[i] for i in idx]
        if not looks_like_lyric_batch(texts, allow_punct=allow_punct):
            continue
        # 组内候选句密度：如果同一时间窗里大多是对白，说明是零散对白不是歌
        idx_set = set(idx)
        in_win = [i for i, s in enumerate(segs)
                  if rs - 0.2 <= _t(s, "start") <= re_ + 0.2 and str(refs[i]).strip()]
        if in_win and sum(1 for i in in_win if i in idx_set) / len(in_win) < min_density:
            continue
        if _run_has_dialogue_fingerprint(idx, refs):
            continue
        out.append((idx, rs, re_))
    return out


def _role_by_pos(rs, re_, T):
    if rs <= OP_MAX_START and re_ <= OP_MAX_END:
        return ROLE_OP
    if T > 0 and rs >= (T - ED_TAIL_WINDOW) and re_ >= (T - ED_NEAR_END):
        return ROLE_ED
    return ROLE_BGM


_POLITE_END_RE = re.compile(r"(?:です|ます|でした|ました|ください|ません|でしょう)[。！？!?]?$")
_CLAUSE_SPLIT_RE = re.compile(r"[。！？!?、，,]+")
# 宽松档的“对白指纹”：称呼、寒暄、应答、口语收尾；整组里频繁出现就说明是普通对话而不是歌。
# 注意只做“整组否决”而不是单句否决——歌词里偶尔也会出现「ありがとう」之类。
_DIALOGUE_MARK_RE = re.compile(
    r"(?:先生|先輩|くん|ちゃん|さん|さま|様|ご苦労|お疲れ|ありがとう|ごめん|すみません|失礼|"
    r"いただきます|ごちそうさま|はい[、。\s]|いいえ|いえ[、。\s]|あの[、。\s]|まあ[、。\s]|"
    r"ねえ[、。\s]|お願い|なんて言う|てあげた|と思うけど|だよね|なんだ[、。\s]|いいよ|"
    r"バイト|風邪|熱|検査|診察|薬)")


# 宽松档入口排除明显对白开头（避免长片里把「じゃあ〜」等对白黏进片尾歌词段）
_LOOSE_DIALOGUE_START_RE = re.compile(
    r"^(?:はい|いいえ|じゃあ|じゃ|そう|だめ|ダメ|やだ|いや|うん|ええ|ああ|おい|ねえ|なあ|ほら|まあ|"
    r"どう|なに|何|誰|どこ|いつ|なぜ|なんで|先生|先輩)"
)


def _is_loose_lyric_line(text):
    """宽松档（只在整片严格档一句都没找到时兜底，仅用于 OP/ED，不用于 BGM）：
    MOSS 有时会给歌词加句读/把几行歌词并成一段，此时按“短分句+高假名+非礼貌对白”识别。"""
    r = str(text or "").strip()
    if not r or len(r) > 60:
        return False
    if _LOOSE_DIALOGUE_START_RE.match(r):
        return False
    if _QUOTE_RE.search(r):
        return False
    if _POLITE_END_RE.search(r):
        return False
    if len(_ANY_END_PUNCT_RE.findall(r)) > 3:
        return False
    kana = len(_KANA_RE.findall(r))
    total = len(_HAN_KANA_RE.findall(r))
    if kana < 1 or not total or kana / total < 0.12:
        return False
    clauses = [c for c in _CLAUSE_SPLIT_RE.split(r) if c.strip()]
    if not clauses:
        return False
    plain = sum(len(c) for c in clauses)
    if plain < 4:
        return False
    if plain / len(clauses) > 34.0:  # 片尾歌常把两行合并成 25~34 字的长句
        return False
    return True


def _find_loose_runs(segs, refs, T=0.0):
    if not T or T <= 0:
        T = max((_t(s, "end") for s in segs), default=0.0)
    runs = []
    cur, cur_start, last_end = [], None, None
    for i, s in enumerate(segs):
        if not _is_loose_lyric_line(refs[i]):
            continue
        st, en = _t(s, "start"), _t(s, "end")
        if en < st:
            en = st
        # 只扫描片头 OP 区 / 片尾 ED 区：中段普通对白也常能过单行宽松判定，
        # 不限制区域会让宽松候选一路串联成 7 分钟长段，反而把真正的 ED 吞掉。
        in_region = (st <= OP_MAX_START and en <= OP_MAX_END) or (T > 0 and st >= (T - ED_TAIL_WINDOW))
        if not in_region:
            continue
        if cur and st - last_end <= RUN_MAX_GAP and st - cur_start <= RUN_MAX_SPAN:
            cur.append(i)
            last_end = max(last_end, en)
        else:
            if cur:
                runs.append((cur, cur_start, last_end))
            cur, cur_start, last_end = [i], st, en
    if cur:
        runs.append((cur, cur_start, last_end))
    out = []
    for idx, rs, re_ in runs:
        if len(idx) < 5 or (re_ - rs) < 30.0:
            continue
        idx_set = set(idx)
        in_win = [i for i, s in enumerate(segs)
                  if rs - 0.2 <= _t(s, "start") <= re_ + 0.2 and str(refs[i]).strip()]
        if in_win and sum(1 for i in in_win if i in idx_set) / len(in_win) < 0.6:
            continue
        # 对白指纹整组否决：称呼/寒暄/医疗等日常词密集出现时，不是歌词
        _dm = sum(1 for i in idx if _DIALOGUE_MARK_RE.search(str(refs[i] or "")))
        if _dm >= max(2, int(len(idx) * 0.2)):
            continue
        _pol = sum(1 for i in idx if _POLITE_END_RE.search(str(refs[i] or "").strip()))
        if _pol >= max(2, int(len(idx) * 0.2)):
            continue
        # 句末标点密度：歌词几乎不带「。！？」收尾；短句对话/动作戏连喊会大量带标点
        _endp = sum(1 for i in idx if _END_PUNCT_RE.search(str(refs[i] or "").strip()))
        if _endp > len(idx) * 0.34:
            # 例外：片尾歌词被 MOSS 加了句读，但整组有明显歌词特征——片假名外来语密集或出现整句重复（副歌）
            ts = [str(refs[i] or "").strip() for i in idx]
            chars = "".join(ts)
            _kata = len(re.findall(r"[\u30a0-\u30ff]", chars))
            _jp = len(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]", chars))
            _kata_ratio = _kata / max(1, _jp)
            _norm_lines = [re.sub(r"[\s。、，,.!?！？…・ー「」『』（）()~〜]", "", t) for t in ts]
            _has_dup = any(v > 1 for v in collections.Counter(_norm_lines).values())
            if not (_kata_ratio >= 0.22 and len(idx) >= 6 and (re_ - rs) >= 45.0 and _has_dup):
                continue
        out.append((idx, rs, re_))
    return out


def _bridge_ed_fragments(roles, segs, refs, rs, re_, role):
    """ED 段内被 MOSS 切成极短感叹/残留词（如单独一句「憧れ」）也一并归歌词样式。"""
    for j, ss in enumerate(segs):
        if roles[j]:
            continue
        if rs - 0.2 <= _t(ss, "start") <= re_ + 0.2:
            rj = str(refs[j] or "").strip()
            if rj and len(rj) <= 4 and _KANA_RE.search(rj):
                roles[j] = role


def detect_roles(segs, ref_texts=None, total_dur=None, force_all=False):
    """返回与 segs 等长的角色列表：''=对白，'op'/'ed'/'bgm'=歌词类型。

    segs      : 字幕段列表（每段含 start/end，中文或日文均可）
    ref_texts : 用于判断的原文（通常是日文源）；缺省用 segs[i]['src'] 或 segs[i]['text']
    total_dur : 全片时长（秒）；缺省用最后一段的 end
    force_all : 独立歌曲/PV/--song：整首强制按 OP/ED 歌词样式
    """
    n = len(segs or [])
    roles = [""] * n
    if not n:
        return roles

    if ref_texts is None:
        refs = []
        for s in segs:
            refs.append(str(s.get("src") or s.get("text") or ""))
    else:
        refs = [str((ref_texts[i] if i < len(ref_texts) and ref_texts[i] is not None else
                     segs[i].get("src") or segs[i].get("text") or "")) for i in range(n)]

    if force_all:
        for i in range(n):
            if refs[i].strip():
                roles[i] = ROLE_OP
        return roles

    T = 0.0
    try:
        if total_dur:
            T = float(total_dur)
    except (TypeError, ValueError):
        T = 0.0
    if T <= 0:
        for s in segs:
            T = max(T, _t(s, "end"))

    # 参考字幕明确给出的 OP/ED 歌词（_ref_lyric）：无论是否带句末标点/英文行，都按参考分层，
    # 否则「ボナペティート！」「Full-course session」这类会掉回普通对白样式。
    for i, s in enumerate(segs):
        if s.get("_ref_lyric"):
            tag = str(s.get("_ref_src") or "").strip().lower()
            if tag in (ROLE_OP, ROLE_ED):
                roles[i] = tag
            else:
                roles[i] = _role_by_pos(_t(s, "start"), _t(s, "end"), 1440.0 if not total_dur else float(total_dur))
    if T < 600.0:
        # 短片/片段（<10 分钟）没有完整 OP/ED 结构；非 --song/文件名歌曲时全部按对白处理，
        # 防止 MOSS 无标点短句在严格档成组误标歌词（特定分区 92s 片段实测 6/11 句误标）。
        return roles

    # 盲测无参考时的通用防误判（2026-12-21 表番《圣者无双》实测：开场/中段普通无标点对白 28 句
    # 被成组判成 BGM、7 句开场对白被判成 OP）。真正的 OP/ED 是连续演唱、句间几乎无空档：
    # 候选句覆盖窗口时长比例 >=0.72 且整段 >=45s、>=6 句；中段 ASR 猜测一律不再标 BGM，
    # 只保留参考字幕明确标注的 _ref_lyric / 独立歌曲 force_all。
    def _solid_song_block(idx, rs, re_):
        if len(idx) < 6 or (re_ - rs) < 45.0:
            return False
        _dur = sum(max(0.0, _t(segs[i], "end") - _t(segs[i], "start")) for i in idx)
        return (_dur / max(1e-6, re_ - rs)) >= 0.72

    strict_runs = _find_runs(segs, refs, allow_punct=False)
    for idx, rs, re_ in strict_runs:
        role = _role_by_pos(rs, re_, T)
        if role == ROLE_BGM:
            continue  # 盲测中段无参考，不猜 BGM；宁可当对白也不把正常对话顶到画面顶部
        if not _solid_song_block(idx, rs, re_):
            continue
        for i in idx:
            roles[i] = role
    if not any(roles) and T >= 600.0:
        # 整片严格档一句歌词都没抓到（常见于 MOSS 给歌词加了句号/把多行并成一句）：
        # 退到宽松档，但只认片头 OP / 片尾 ED 区域，中段绝不猜 BGM。
        # 短片/剪辑片段（<10 分钟，且非 --song/文件名歌曲）没有完整 OP/ED 结构，禁止宽松兜底，
        # 否则日常对话会被整片误判成歌词（跨番验证 B 片段暴露：3 分钟对话 16/24 句被误标 Lyric）。
        for idx, rs, re_ in _find_loose_runs(segs, refs, T):
            role = _role_by_pos(rs, re_, T)
            if role == ROLE_BGM:
                continue
            if not _solid_song_block(idx, rs, re_):
                continue
            for i in idx:
                roles[i] = role
            if role == ROLE_ED:
                _bridge_ed_fragments(roles, segs, refs, rs, re_, role)
    else:
        # 严格档已标出 OP 后，仍允许宽松档补片尾 ED（MOSS 常给 ED 加标点；_find_loose_runs 有歌词特征门限）
        if T >= 600.0:
            for idx, rs, re_ in _find_loose_runs(segs, refs, T):
                role = _role_by_pos(rs, re_, T)
                if role != ROLE_ED:
                    continue
                if not _solid_song_block(idx, rs, re_):
                    continue
                if all(not roles[i] for i in idx):
                    for i in idx:
                        roles[i] = role
                    _bridge_ed_fragments(roles, segs, refs, rs, re_, role)
    return roles


def has_kana(text):
    return bool(_KANA_RE.search(str(text or "")))


def style_for(role, lang, bilingual=False):
    """按角色 + 输出语言返回样式名。

    lang: 'zh' 或 'ja'；bilingual=True 时对白中文 Default、日文 JA。
    """
    if not role:
        if bilingual:
            return "Default" if lang == "zh" else "JA"
        return "Default"
    if role == ROLE_BGM:
        return STYLE_BGM_CN if lang == "zh" else STYLE_BGM_JP
    return STYLE_LYRIC_CN if lang == "zh" else STYLE_LYRIC_JP