# -*- coding: utf-8 -*-
"""KoeSub 桌面萌宠「艾莉西亚」：透明置顶窗口 + 帧动画状态机 + 互动（摸头 / 拎起来 / 自动散步 / 语音 / 喝茶 / 换装 / 贴边偷看）。

设计要点
- 贴图来自 docs/images/petf_*.png（512 透明底全身 Q 版立绘），运行时按当前 DPI 缩放、做
  呼吸 / 眨眼 / 跑步 / 弹跳 / 摆动 / 钟摆等帧变换，再用 Windows 透明色键窗口显示。
- 语音来自 docs/audio/pet_*.wav（由艾莉西亚 15 秒日语短片逐句切分），互动时用 winsound 播放。
- 全部动作在 Tk 主线程用 after() 驱动（50ms 一跳），不新开线程，退出时可靠回收。
- 状态：idle 待机 / walk 散步 / run 小跑 / work 工作 / happy 成功 / sad 失败 /
  pat 被摸头 / drag 被拎起 / fall 下落 / dizzy 头晕 / sleep 打盹 /
  tea 喝茶 / swim 海边泳装 / naughty 捣蛋 / peek 贴边偷看。
- 对外接口：show() / hide() / destroy() / set_state() / notify(event) / set_scale() /
  set_walk_enabled() / set_sound_enabled()。
"""
from __future__ import annotations

import math
import os
import random
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

try:
    from PIL import Image, ImageTk
except Exception:  # pragma: no cover - 没有 Pillow 时禁用桌宠
    Image = None
    ImageTk = None

IS_WIN = sys.platform.startswith("win")
try:
    if IS_WIN:
        import winsound  # type: ignore
    else:
        winsound = None
except Exception:  # pragma: no cover
    winsound = None

try:
    from koesub_company import CompanionPet
except Exception:  # pragma: no cover
    CompanionPet = None
try:
    from koesub_clones import (ClonePet, PERSONAS as CLONE_PERSONAS, PERSONA_ORDER as CLONE_ORDER,
                               CORE_PERSONA_ORDER as CLONE_CORE_ORDER, MAX_ACGN_PERSONAS,
                               MAX_ACTIVE_CLONES, prune_acgn_personas,
                               make_acgn_persona, CLONE_LEGWEAR as PET_LEGWEAR,
                               apply_legwear_to_image)
except Exception:  # pragma: no cover
    ClonePet = None
    CLONE_PERSONAS = {}
    CLONE_ORDER = []
    CLONE_CORE_ORDER = []
    MAX_ACGN_PERSONAS = 8
    MAX_ACTIVE_CLONES = 14
    prune_acgn_personas = None
    make_acgn_persona = None
    PET_LEGWEAR = {"none": "原样"}
    apply_legwear_to_image = None

WINDOW_KEY = "#010203"        # 透明色键（不与贴图配色冲突）
SCENE_DEFS = {
    "cat_hug": ("抱橘猫", "heart", "happy"),
    "cat_pat": ("摸奶牛猫和布偶猫", "heart", "pat"),
    "cat_raise": ("高举布偶猫和橘猫", "sparkle", "happy"),
    "cat_head": ("头顶橘猫", "heart", "notice"),
    "cat_around": ("被三只猫环绕", "paw", "happy"),
    "cat_bird": ("森林小鸟与布偶猫", "bird", "notice"),
    "cat_beach": ("海边沙滩与猫咪", "wave", "happy"),
    "castle": ("城堡花园", "sparkle", "notice"),
    "library": ("图书馆与橘猫", "heart", "pat"),
    "ocean": ("海洋浅滩", "bubble", "happy"),
    "dungeon": ("地下城探险", "sparkle", "notice"),
    "school": ("学校教室", "note", "happy"),
    "forest": ("森林树桩", "leaf", "notice"),
    "beach_sunset": ("黄昏海滩", "heart", "happy"),
}
SCENE_NAMES = tuple(SCENE_DEFS)
SPECIAL_SPRITES = ("tea", "coffee", "eat") + SCENE_NAMES
SPRITES = ("idle", "blink", "walk_1", "walk_2", "walk_3", "walk_4", "run_1", "run_2", "run_3", "run_4",
           "happy", "sad", "work", "pat", "drag", "sleep", "tea", "swim", "coffee", "eat", "pajama",
           "outfit_maid", "outfit_magic", "outfit_kimono", "outfit_school", "outfit_teacher",
           "outfit_ol", "outfit_battle", "outfit_miko", "outfit_ninja", "outfit_gothic") + SCENE_NAMES
# 服装注册表：选好一套后会保持 20 分钟（可再次更换），每套都有专属动作演出
OUTFITS = {
    "classic": {"name": "蓝白洋装", "sprite": "idle", "anim": "curtsy", "particle": "sparkle",
                "line": "蓝白洋装，艾莉西亚最喜欢啦～"},
    "swim": {"name": "海边泳装", "sprite": "swim", "anim": "beach", "particle": "wave",
             "line": "换上泳装，去海边玩水啦～🌊"},
    "pajama": {"name": "软绵绵睡衣", "sprite": "pajama", "anim": "sleepy", "particle": "zzz2",
               "line": "换上睡衣啦，主人也早点休息吧～"},
    "maid": {"name": "蓝白女仆装", "sprite": "outfit_maid", "anim": "serve", "particle": "tea",
             "line": "女仆艾莉西亚上线～主人要喝红茶吗？"},
    "magic": {"name": "魔法少女", "sprite": "outfit_magic", "anim": "magic", "particle": "sparkle",
              "line": "魔法少女变身！今天也元气满满～"},
    "kimono": {"name": "樱花和服", "sprite": "outfit_kimono", "anim": "fan", "particle": "heart",
               "line": "樱花和服，扇子舞给主人看～"},
    "school": {"name": "学院制服", "sprite": "outfit_school", "anim": "cheer", "particle": "note",
               "line": "学院制服，今天也要好好学习！"},
    "teacher": {"name": "老师装", "sprite": "outfit_teacher", "anim": "serve", "particle": "note",
                "line": "今天由艾莉西亚老师来上课哦～"},
    "ol": {"name": "OL职业装", "sprite": "outfit_ol", "anim": "serve", "particle": "sparkle",
           "line": "换上OL装，今天也要认真工作～"},
    "battle": {"name": "战斗服", "sprite": "outfit_battle", "anim": "magic", "particle": "sparkle",
               "line": "战斗装备完成，随时可以出发！"},
    "miko": {"name": "巫女装", "sprite": "outfit_miko", "anim": "fan", "particle": "sparkle",
             "line": "换上巫女装，为客人祈福～"},
    "ninja": {"name": "忍者装", "sprite": "outfit_ninja", "anim": "cheer", "particle": "sparkle",
              "line": "忍者艾莉西亚，参上！"},
    "gothic": {"name": "哥特萝莉", "sprite": "outfit_gothic", "anim": "curtsy", "particle": "heart",
               "line": "哥特萝莉洋装，优雅又神秘～"},
}
OUTFIT_ORDER = ["classic", "swim", "pajama", "maid", "magic", "kimono", "school",
                "teacher", "ol", "battle", "miko", "ninja", "gothic"]
OUTFIT_HOLD_MIN = 20          # 选中的服装至少保持 20 分钟
SCALE_PRESETS = {"s": 132, "m": 172, "l": 224}   # 96 DPI 逻辑高度
SCALE_LABELS = {"s": "小", "m": "中", "l": "大"}
TICK_MS = 50
SLEEP_AFTER = 150.0           # 无互动多久后开始打盹（秒）

TALK = {
    "open": ["主人，我来啦～", "KoeSub 已就绪～ 今天也一起加油吧！", "艾莉西亚来报到！想我了吗？"],
    "pat": ["嘿嘿…好舒服～", "再摸一下嘛～", "唔…好痒呀～", "最喜欢被摸头了～", "呜…皇冠要歪啦～", "诶嘿嘿，再多摸一会儿嘛～"],
    "pick": ["哇！放我下来～", "诶诶诶？！", "要掉下去啦！", "主人抱稳一点嘛～"],
    "drop": ["稳稳落地！", "站好啦～", "呼…安全着陆～"],
    "dizzy": ["呜…头好晕…", "下次轻一点嘛…", "眼冒星星了…"],
    "happy": ["搞定啦！太棒了！", "成功啦～", "耶！完成！", "主人快夸夸我～"],
    "sad": ["呜…失败了呢…", "别灰心，看看日志吧", "呜…下次一定会成功的…"],
    "work": ["开始认真工作啦～", "交给我吧！", "艾莉西亚会乖乖帮主人盯着的～"],
    "dl_start": ["下载模型中，稍等哦～", "模型正在下载，主人先喝口水吧～"],
    "dl_done": ["模型下载好啦！", "下载完成～ 可以开工啦！"],
    "dl_fail": ["下载没成功…看看日志吧", "呜…下载失败了，主人检查一下网络嘛～"],
    "export_done": ["字幕导出完成～", "导出好啦，主人快看看！"],
    "preview": ["字幕出来啦，一起校对～", "主人，这里好像需要改一下～"],
    "file": ["选好啦！可以开始了～", "这个视频交给我吧！"],
    "wake": ["唔…我醒啦！", "诶，叫我吗？", "主人～ 我没睡着，只是闭目养神！"],
    "sleep": ["Zzz…", "呼…呼…", "Zzz… 茶…蛋糕…"],
    "poke": ["嗯？怎么啦～", "戳我干嘛呀～", "主人，是想我了吗？", "嘿嘿，好痒～"],
    "saved": ["这一句保存好啦～", "改好啦，主人真认真～"],
    "walk": ["出去溜达一圈～", "走走走～", "巡逻巡逻～"],
    "climb": ["爬上去看看～", "嘿咻、嘿咻…", "上面有什么好东西呢～"],
    "jump": ["跳下去咯！", "嘿——跳！", "看我的轻功！"],
    "tea": ["主人，要不要一起喝杯红茶？🍵", "呼～歇一会儿，茶最棒了！", "给主人也倒一杯～ 小心烫哦～", "嘿嘿，偷偷吃一块小饼干…"],
    "swim": ["换上泳装，去海边玩水啦～🌊", "夏天就要去海边！主人也来嘛～", "浪花～沙滩～还有我的小水桶！", "海风好舒服呀～"],
    "play": ["我自己去玩一会儿～", "嘿咻嘿咻，去散步探险！", "主人先忙，我去巡逻啦～", "出发！去发现好玩的东西！"],
    "naughty": ["嘿嘿，捣蛋时间到！", "趁主人不注意，偷偷整活～", "略略略～ 抓不到我！", "主人主人，看我的恶作剧！"],
    "peek": ["偷偷看一眼主人在干嘛～", "从屏幕边边探个头…没被发现吧？", "主人～ 有想我吗？", "嘿嘿，躲在边上偷看主人认真工作的样子～"],
    "tired": ["主人，是不是累了？休息一会儿吧～", "别太拼啦，眼睛也要休息哦～", "主人辛苦啦，艾莉西亚给你加油！", "主人，伸个懒腰，喝口水好不好？"],
    "miss": ["主人，你是不是讨厌艾莉西亚了…半天都不理人家…", "呜…主人是不是把我忘了…", "主人…看看我嘛，我一直在等你。", "哼…再不理我，我就要闹别扭啦…"],
    "love": ["艾莉西亚最喜欢主人了！", "主人是家人，也是我最重要的人～", "不管什么时候，我都会陪着主人。", "主人～ 有你在，哪里都很温暖。"],
    "chatter": ["今天也要开开心心的哦～", "主人，坐久了要起来活动一下～", "嘿嘿，刚才偷偷整理了裙摆～", "窗外阳光真好呀…", "主人，喝水了吗？", "我一直都在这里陪着主人哦～", "主人认真工作的样子，真好看～"],
    "morning": ["主人早安～ 今天也要元气满满！", "早上好呀主人，喝杯温水再开始吧～"],
    "noon": ["主人，中午啦，记得好好吃饭哦～", "午饭时间到！主人想吃什么呀？"],
    "evening": ["主人傍晚好～ 今天辛苦啦！", "夕阳真好看，主人也休息一下吧～"],
    "night": ["夜深了，主人早点休息哦～", "主人晚安～ 艾莉西亚会守着你的。"],
    "greet_morning": ["早上好呀主人～ 昨晚睡得好吗？早饭吃了吗？", "早安主人！新的一天开始啦，忙什么呢？", "早上好！主人今天也要元气满满，有什么事就叫我～"],
    "greet_afternoon": ["下午好呀主人～ 在忙什么呢？记得起来活动一下哦。", "下午好！主人现在干什么呢？要不要喝口水歇一会儿？", "主人下午好～ 忙了一上午，累不累呀？"],
    "greet_evening": ["晚上好呀主人～ 今天辛苦啦，晚饭吃了吗？", "晚上好！忙什么呢？忙完就好好休息一下～", "主人晚上好～ 今天过得怎么样？艾莉西亚陪着你呢。"],
    "greet_night": ["夜深啦主人～ 还在忙什么呢？注意身体，早点休息哦。", "主人，已经很晚了，别太拼啦，艾莉西亚陪着你。", "这么晚还没睡呀主人…忙完就快去休息好不好？"],
    "breakfast": ["主人早上好～ 早饭吃了吗？别空着肚子忙一上午呀。", "早上好呀！该吃早饭啦，喝点热乎的再开始忙吧～", "主人，早饭时间到！再忙也要记得吃点东西哦。"],
    "lunch": ["主人，中午啦～ 午饭吃了吗？别光顾着忙哦。", "午饭时间到！主人想吃什么呀？吃完歇一会儿～", "中午好主人～ 先放下手头的事，好好吃顿午饭吧。"],
    "dinner": ["主人，晚饭时间到啦～ 今天想吃什么呀？", "傍晚啦主人，忙完了记得吃晚饭，别饿着肚子哦。", "主人，该吃晚饭啦～ 吃完再忙，我陪你一起。"],
    "late_night": ["主人，已经这么晚啦…注意身体，早点休息好不好？", "夜深了，主人还在忙吗？别熬太晚，身体最重要哦。", "主人，眼睛累了吧？忙完这一点就快去休息，我会守着你的。", "已经过 23 点啦，主人要注意身体呀～ 艾莉西亚都开始担心你了。"],
    "outfit_back": ["玩够啦，换回蓝白洋装～", "嘿嘿，还是这条蓝白裙子最舒服～"],
    "outfit_timeout": ["这套穿够时间啦，换回最喜欢的蓝白洋装～", "时间到啦，先换回蓝白洋装咯～"],
    "coffee": ["主人，咖啡泡好啦～ 要不要来一杯？", "稍微有点困…来杯咖啡提提神吧！", "闻起来好香呀，主人也别工作太晚哦～"],
    "eat": ["啊呜～草莓蛋糕最好吃啦！", "主人，吃饭时间到！别饿着肚子哦～", "嘿嘿，偷偷吃一块小蛋糕…", "主人也来一口嘛，啊～"],
    "pajama": ["换上睡衣啦，主人也早点休息吧～", "困困的…主人也要早点休息哦～", "晚安模式准备完毕，艾莉西亚要打小呼噜咯～"],
    "look": ["左看看…右看看…主人在哪里呢？", "东张西望一下，看看有没有什么好玩的～"],
    "chat_hi": ["主人来啦！今天想和艾莉西亚聊什么呀？", "嘿嘿，我在听呢～"],
    "chat_work": ["主人工作辛苦啦，我陪你一起！", "主人已经认真很久了，记得起来走走哦～"],
    "chat_tired": ["累了就靠一会儿嘛，艾莉西亚给主人充充电～", "不要硬撑哦，休息好才有力气继续！"],
    "chat_eat": ["吃饭要细嚼慢咽呀主人～", "主人想吃什么？艾莉西亚给主人做！"],
    "chat_love": ["艾莉西亚会一直陪着主人的，不管过多久～", "主人是家人，是重要的人，是艾莉西亚最喜欢的人！"],
    "together": ["大肥鱼！过来一起玩呀～", "嘿嘿，今天和大肥鱼一起贴贴！", "大肥鱼你看，主人也在看我们呢～", "两个人一起玩才最开心！"],
    "company_hi": ["大肥鱼也来陪主人啦～", "嘿嘿，我把大肥鱼也叫出来玩咯！", "主人，大肥鱼是不是也很可爱？"],
    "cat_hug": ["嘿嘿，橘猫软乎乎的最好抱啦～", "主人你看，它乖乖窝在我怀里呢！", "抱猫猫的时候，心情都会变好～"],
    "cat_pat": ["奶牛猫和布偶猫都来给我摸啦～", "呼噜呼噜…它们好黏人呀。", "主人也来摸摸它们嘛～"],
    "cat_raise": ["举高高！布偶猫和橘猫都稳稳的～", "嘿咻…它们比看起来轻一点呢。", "看我的双手举猫猫绝技！"],
    "cat_head": ["头顶一只橘猫，稳稳当当～", "嘿嘿，猫饼牌小帽子，很暖和哦。", "主人别笑啦，它自己跳上来的！"],
    "cat_around": ["被三只猫咪包围啦～好幸福！", "橘猫、奶牛猫、布偶猫都围着我转～", "现在是艾莉西亚的猫猫王国时间！"],
    "cat_bird": ["森林里的小鸟落到我手指上啦～", "嘘…小声点，别惊到小鸟和布偶猫。", "树叶沙沙响，小鸟在唱歌呢。"],
    "cat_beach": ["海边沙滩上，猫咪们也来玩啦～", "浪花、贝壳，还有三只小可爱～", "主人，要不要一起堆沙堡？"],
    "castle": ["城堡花园里，玫瑰都开得好好～", "在城堡前抱着布偶猫，像小公主一样呢。", "说不定会有骑士猫咪来巡逻哦～"],
    "library": ["图书馆里安安静静的，橘猫都睡着了。", "书页沙沙响，猫咪在膝头打呼噜～", "主人，这段故事好适合配下午茶。"],
    "ocean": ["浅海的水凉凉的，小海豚也来打招呼啦！", "抱着橘猫踩浪花，布偶猫在看海呢～", "贝壳和海星，都是大海送来的礼物。"],
    "dungeon": ["地下城探险！有提灯和猫猫就不可怕～", "嘘…宝箱旁边好像有亮晶晶的水晶。", "奶牛猫负责放哨，橘猫负责卖萌！"],
    "school": ["学校教室的一角，课桌和猫猫都就位啦～", "抱着课本，奶牛猫在桌上陪读呢。", "主人，今天也要好好学习哦！"],
    "forest": ["森林里的树桩和小鸟，空气好清新～", "蘑菇、蕨叶，还有两只黏人的猫猫。", "阳光从树叶缝隙里落下来啦。"],
    "beach_sunset": ["黄昏的海滩好温柔，沙滩都变成金色啦～", "抱着布偶猫看夕阳，主人也一起来嘛。", "海鸥飞过，橘猫和奶牛猫在捡贝壳～"],
}

PARTICLE_GLYPHS = {
    "heart": ["♥", "♡"],
    "sparkle": ["✦", "✧", "♪"],
    "rain": ["☁", "•", "…"],
    "note": ["♪", "♫"],
    "zzz": ["z", "Z", "Zz"],
    "tea": ["♨", "☕", "·"],
    "wave": ["🌊", "💧", "✦", "☀"],
    "eat": ["🍓", "🍰", "♥", "✦"],
    "coffee": ["♨", "☕", "✦"],
    "zzz2": ["💤", "Z", "z"],
    "paw": ["🐾", "♥", "✦"],
    "bird": ["♪", "♫", "✦"],
    "leaf": ["🍃", "🌿", "✦"],
    "bubble": ["🫧", "✦", "♥"],
}


def _build_action_catalog():
    """101 个动作/表情条目（10 大类 × 10 个 + 1 个联动彩蛋），由贴图 + 位移/旋转/粒子/染色组合演出。"""
    cats = {}
    cats["问候"] = ("happy", "wave", "sparkle", None, [
        "早安呀主人～今天也要元气满满！", "午安主人，记得好好吃饭哦～", "晚安主人，艾莉西亚守着你。",
        "主人回来啦！想我了吗？", "挥挥小手～主人看这里！", "比心！最喜欢主人了～",
        "艾莉西亚给你行个礼～", "啾～给主人的飞吻！", "抱抱～主人今天辛苦啦。",
        "转个圈圈问候主人～",
    ])
    cats["表情"] = ("happy", "hop", "heart", None, [
        "嘿嘿，今天超开心！", "唔…主人别一直看着我啦，会害羞的…", "诶诶？！吓我一跳！",
        "哼，我可是高傲的小淑女哦～", "哼！主人又欺负我！", "呜…有点小难过…",
        "主人是不是不喜欢我了…", "快夸我快夸我！", "困困…眼皮在打架…",
        "主人好厉害，星星眼！",
    ])
    cats["运动"] = ("happy", "hop", "sparkle", None, [
        "一、二、三，跳！", "连续跳跳，元气满满！", "冲刺——抓不到我！",
        "左跑跑，右跑跑～", "转圈圈，晕乎乎～", "摇摆摇摆，放松一下～",
        "打个滚～嘿咻！", "伸个懒腰，好舒服～", "第八套广播体操，开始！",
        "蹦迪时间到！",
    ])
    cats["才艺"] = ("happy", "spin", "note", None, [
        "♪ 啦啦啦～主人听我唱歌！", "看我的旋转舞蹈～", "魔法少女变身！",
        "给主人画一幅画～", "弹一首小曲给主人听～", "月落乌啼霜满天～背得好不好？",
        "从前有一位小精灵和她的主人…", "对着流星许个愿～", "艾莉西亚小占卜：今天大吉！",
        "认真写作业中…",
    ])
    cats["吃喝"] = ("tea", "drink", "tea", None, [
        "热乎乎的红茶～主人来一杯？", "红茶加一块方糖，刚刚好～", "清香的绿茶，提提神～",
        "咖啡泡好啦，主人闻闻香不香？", "拿铁拉花，爱心形状哦～", "草莓蛋糕，啊呜一口～",
        "奶油草莓，甜甜的～", "焦糖布丁，Q弹弹～", "偷偷吃一块小饼干…", "咕嘟咕嘟，记得多喝水哦～",
    ])
    cats["换装"] = ("idle", "outfit", "sparkle", None, [
        "蓝白洋装，艾莉西亚最喜欢啦～", "泳装海边，出发去玩水！", "换上睡衣，准备休息咯～",
        "女仆装，主人要喝点什么吗？", "魔法少女装，变身～", "樱花和服，好看吗？",
        "学院风校服，今天也要好好学习～", "酒红小旗袍，很有气质吧？", "花嫁礼服…主人会喜欢吗？",
        "冬日毛绒外套，暖和～",
    ])
    cats["场景"] = ("happy", "sway", "wave", None, [
        "海边的风好舒服呀～", "沙滩上捡贝壳去！", "浪花拍到脚脚啦～",
        "一起看星星吧，主人～", "今晚的月亮真圆呀～", "樱花落下来了，好美～",
        "下雪啦！接一片雪花～", "森林里空气好清新～", "图书馆里安安静静看书～",
        "咖啡店里坐着发会儿呆～",
    ])
    cats["互动"] = ("pat", "shy", "heart", None, [
        "嘿嘿，摸头最舒服了～", "唔…捏脸要变扁啦～", "戳戳？主人想我了吗？",
        "主人，牵牵手～", "蹭蹭主人，充充电～", "击掌！今天也要加油！",
        "主人～人家在撒娇啦～", "张开手要抱抱～", "快夸夸艾莉西亚嘛～",
        "大肥鱼！一起来玩呀～",
    ])
    cats["整活"] = ("happy", "dash", "note", None, [
        "嘿嘿，恶作剧时间！", "呜呜…（偷看主人有没有上当）", "哎呀——假摔成功！",
        "从屏幕边边探头偷看～", "躲猫猫，主人找我呀～", "哇！吓到主人了吗？",
        "略略略，做鬼脸～", "假装睡觉…Zzz…", "偷懒一下下，不要告诉别人哦～",
        "被发现了！快跑～",
    ])
    cats["人格"] = ("idle", "sway", "heart", None, [
        "女儿模式：主人，我今天乖不乖？", "恋人模式：主人的心，我要定啦～", "家人模式：有主人在，就是家。",
        "姐姐模式：主人，让我来照顾你吧。", "妹妹模式：主人哥哥～陪我玩嘛！", "傲娇模式：才、才不是特意等主人呢！",
        "温柔模式：累了就来我身边坐坐吧。", "元气模式：今天也要冲呀！", "文静模式：主人，我能坐在旁边看书吗？",
        "冷艳模式：哼，让我看看你今天的表现。",
    ])
    tints = [(255, 210, 235), (235, 128, 170), (255, 225, 190), (180, 220, 255), (255, 220, 120),
             (255, 160, 160), (200, 255, 210), (255, 240, 130), (190, 205, 255), (200, 200, 245)]
    out = []
    for cat, (sprite, anim, particle, _t, lines) in cats.items():
        for i, line in enumerate(lines):
            name = line.split("：")[0] if cat == "人格" else line[:6]
            sprite_i, anim_i = sprite, anim
            tint = None
            if cat == "表情":
                sprite_i = ["happy", "pat", "idle", "happy", "sad", "sad", "sad", "happy", "sleep", "happy"][i]
                anim_i = ["hop", "sway", "hop", "sway", "angry", "sad", "shy", "hop", "sleep", "spin"][i]
            elif cat == "运动":
                anim_i = ["hop", "hop", "dash", "dash", "spin", "sway", "spin", "sway", "hop", "wave"][i]
                if i in (2, 3):
                    sprite_i = ["run_a", "run_b", "run_a", "run_b"][i % 4]
            elif cat == "才艺":
                anim_i = ["sway", "spin", "spin", "wave", "sway", "sway", "wave", "hop", "spin", "sway"][i]
            elif cat == "吃喝":
                sprite_i = ["tea", "tea", "tea", "coffee", "coffee", "eat", "eat", "eat", "eat", "idle"][i]
            elif cat == "换装":
                # 换装改为“选中后保持 20 分钟 + 每套专属演出”，不再原地转圈圈
                anim_i = "outfit"
                outfit_i = OUTFIT_ORDER[i % len(OUTFIT_ORDER)]
                sprite_i = OUTFITS[outfit_i]["sprite"]
                tint = None
            elif cat == "场景":
                particle = ["wave", "wave", "wave", "sparkle", "sparkle", "sparkle", "rain", "sparkle", "note", "coffee"][i]
                anim_i = ["sway", "hop", "hop", "look", "look", "spin", "hop", "sway", "sway", "drink"][i]
            elif cat == "互动":
                if i == 9:
                    anim_i = "together"
                elif i in (1, 2):
                    sprite_i, anim_i = "pat", "shy"
                elif i in (3, 4):
                    sprite_i, anim_i = "happy", "sway"
                elif i in (5, 6, 7, 8):
                    sprite_i, anim_i = "pat", "hop"
            elif cat == "整活":
                sprite_i, anim_i = [("happy", "dash"), ("sad", "shy"), ("drag", "spin"), ("idle", "peek"),
                                    ("happy", "dash"), ("happy", "hop"), ("happy", "wave"), ("sleep", "sleep"),
                                    ("sleep", "shy"), ("run_a", "dash")][i]
            elif cat == "人格":
                tint = tints[i]
                sprite_i = ["happy", "pat", "idle", "happy", "happy", "pat", "idle", "happy", "idle", "pat"][i]
                anim_i = ["sway", "sway", "sway", "sway", "hop", "shy", "sway", "hop", "sway", "sway"][i]
            entry = {"id": len(out), "cat": cat, "name": name, "sprite": sprite_i, "anim": anim_i,
                     "particle": particle, "line": line, "tint": tint,
                     "dur": 4.6 if anim_i not in ("spin", "dash") else 5.2}
            if cat == "换装":
                entry["outfit"] = outfit_i
                entry["anim"] = OUTFITS[outfit_i]["anim"]
                entry["particle"] = OUTFITS[outfit_i]["particle"]
            out.append(entry)
    out.append({"id": len(out), "cat": "彩蛋", "name": "大肥鱼联动", "sprite": "happy", "anim": "together",
                "particle": "heart", "line": "大肥鱼，我们一起去玩吧！", "tint": None, "dur": 4.0})
    return out


ACTION_CATALOG = _build_action_catalog()
ACTION_CATS = ["问候", "表情", "运动", "才艺", "吃喝", "换装", "场景", "互动", "整活", "人格", "彩蛋"]


class PetController:
    def __init__(self, master, roots, prefs, save_cb=None, scale_fn=None, font_fn=None,
                 theme=None, open_main=None, hide=None, quit_app=None):
        self.master = master
        self.roots = [Path(r) for r in roots]
        self.prefs = prefs
        self.save_cb = save_cb
        self.scale_fn = scale_fn or (lambda v: int(round(v)))
        self.font_fn = font_fn or (lambda size=10, bold=False: ("Microsoft YaHei UI", size, "bold") if bold else ("Microsoft YaHei UI", size))
        self.theme = theme or {}
        self.open_main = open_main
        self.hide_cb = hide
        self.quit_app = quit_app
        self.translate = None

        self.win = None
        self.canvas = None
        self._sprite_item = None
        self._alive = False
        self._after_id = None
        self._img_cache: dict = {}
        self._frame_cache: dict = {}
        self._last_frame_key = None

        self.state = "idle"
        self.busy = False
        self._state_end = None
        self._n = 0
        self._now = time.monotonic()
        self._last_interact = self._now
        self._next_walk_at = self._now + random.uniform(4, 9)
        self._blink_at = self._now + random.uniform(2.0, 4.5)
        self._blink_until = 0.0
        self._z_at = self._now
        self._ambient_at = self._now + 1.0
        self._particles: list[dict] = []
        self._bubble: tuple[str, float] | None = None
        self._dl_bubble: tuple[str, float] | None = None
        # 气泡：独立的小窗口（整窗 -alpha 实现黑色半透明，点击穿透）
        self._bubble_win = None
        self._bubble_cv = None
        self._bubble_w = 0
        self._bubble_h = 0
        self._bubble_shown = None
        self._bubble_pos = None
        # 朝向约定：贴图（walk/run）原生朝左；_facing=+1 原样朝左，-1 水平翻转朝右
        self._facing = 1
        self._walk_target = 0.0
        self._walk_target_y = 0.0
        self._walk_dir = 1
        self._walk_speed = 60.0
        self._run_mode = False
        self._jump_t = 0.0
        self._jump_dur = 0.9
        self._jump_arc = 0.0
        self._jx0 = 0.0
        self._jy0 = 0.0
        self._jy_target = 0.0
        self._press: dict | None = None
        self._drag_vx = 0.0
        self._last_drag_t = 0.0
        self._drag_origin_y = 0.0
        self._fall_vy = 0.0
        self._fall_ground = 0.0
        self._fall_dist = 0.0
        self._pat_count = 0

        # —— 艾莉西亚增强版：服装 / 小游戏 / 自主互动 / 语音 ——
        _now0 = time.monotonic()
        self._outfit = "classic"
        self._outfit_prev = "classic"
        self._outfit_until = 0.0
        self._legwear = "none"
        try:
            _saved_leg = str(prefs.get("pet_legwear", "none"))
            if _saved_leg in PET_LEGWEAR:
                self._legwear = _saved_leg
        except Exception:
            pass
        # 恢复上次选中的服装（未到期的继续穿着；过期自动回到蓝白洋装）
        try:
            _saved = str(prefs.get("pet_outfit", "classic"))
            _until_wall = float(prefs.get("pet_outfit_until", 0) or 0)
            _left = _until_wall - time.time()
            if _saved in OUTFITS and _saved != "classic" and _left > 0:
                self._outfit = _saved
                self._outfit_until = _now0 + _left
        except Exception:
            pass
        self._special = None          # tea / swim / naughty / peek / play
        self._special_until = 0.0
        self._peek_t0 = 0.0
        self._peek_home = (0.0, 0.0)
        self._peek_target = (0.0, 0.0)
        self._peek_side = "left"
        self._next_chatter_at = _now0 + random.uniform(45, 90)
        self._next_tea_at = _now0 + random.uniform(180, 300)
        self._next_outfit_at = _now0 + random.uniform(360, 600)
        self._next_play_at = _now0 + random.uniform(60, 120)
        self._next_peek_at = _now0 + random.uniform(90, 180)
        self._next_greeting_at = _now0 + random.uniform(60, 120)
        self._next_social_at = _now0 + random.uniform(5, 10)
        self._next_coffee_at = _now0 + random.uniform(120, 240)
        self._next_eat_at = _now0 + random.uniform(150, 300)
        self._next_scene_at = _now0 + random.uniform(360, 660)
        self._next_look_at = _now0 + random.uniform(70, 160)
        self._next_pajama_at = _now0 + random.uniform(480, 900)
        self._next_skit_at = _now0 + random.uniform(70, 150)
        self._tired_said = False
        self._miss_said = False
        self._bubble_move_at = 0.0
        self._look_dir_t = 0.0
        self._chat_win = None
        self._chat_hist = []
        self._company = None
        self._clones: dict = {}
        self._company_visible = bool(prefs.get("pet_company", True))
        self._skit = None
        self._skit_photo = None
        self._skit_cache = {}
        self._together_home = (0.0, 0.0)
        self._peek_visible = False
        self._peek_phase_prev = ""
        self._peek_win = None
        self._peek_canvas = None
        self._peek_item = None
        self._peek_photo = None
        self._peek_pw = 0
        self._peek_ph = 0
        self._mem_path = self.roots[-1] / "pet_memory.json"
        self._memory = self._load_memory()
        self._write_memory("boot")

        self._size = self.scale_fn(SCALE_PRESETS.get(str(prefs.get("pet_scale", "m")), SCALE_PRESETS["m"]))
        self._pad_top = self.scale_fn(44)
        self._win_w = max(self.scale_fn(96), self._size)
        self._win_h = self._size + self._pad_top
        self.win_x = 0.0
        self.win_y = 0.0
        self._floor_y = 0.0

    # ------------------------------------------------------------------ memory
    def _load_memory(self) -> dict:
        import json
        default = {"first_seen": time.time(), "last_seen": time.time(), "counts": {},
                   "days": [], "chat": [], "affinity": 0}
        try:
            if self._mem_path.is_file():
                data = json.loads(self._mem_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    default.update(data)
                    if not isinstance(default.get("counts"), dict):
                        default["counts"] = {}
                    if not isinstance(default.get("chat"), list):
                        default["chat"] = []
                    if not isinstance(default.get("days"), list):
                        default["days"] = []
        except Exception:
            pass
        self._prev_seen = default.get("last_seen")
        return default

    def _write_memory(self, event: str | None = None):
        import json
        try:
            mem = self._memory
            now = time.time()
            if event:
                counts = mem.setdefault("counts", {})
                counts[event] = int(counts.get(event, 0)) + 1
                if event in ("pat", "chat", "love", "tea", "coffee", "eat", "swim") or event in SCENE_DEFS:
                    mem["affinity"] = min(999, int(mem.get("affinity", 0)) + 1)
            mem["last_seen"] = now
            day = time.strftime("%Y-%m-%d", time.localtime(now))
            days = mem.setdefault("days", [])
            if day not in days:
                days.append(day)
                del days[:-60]
            self._mem_path.write_text(json.dumps(mem, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _mem_count(self, key: str) -> int:
        try:
            return int(self._memory.get("counts", {}).get(key, 0))
        except Exception:
            return 0

    def _mem_note(self, key: str, text: str | None = None):
        self._chat_hist.append((key, text or str(time.time())))
        self._chat_hist = self._chat_hist[-24:]
        mem = self._memory
        chat = mem.setdefault("chat", [])
        chat.append({"t": time.strftime("%Y-%m-%d %H:%M"), "who": key, "text": text or ""})
        del chat[:-40]

    # ------------------------------------------------------------------ assets
    def _find(self, rel: str):
        for root in self.roots:
            p = root / rel
            try:
                if p.exists():
                    return p
            except Exception:
                continue
        return None

    def _outfit_sprite(self) -> str:
        conf = OUTFITS.get(self._outfit) or OUTFITS["classic"]
        return conf["sprite"]

    def _img(self, name: str):
        # 喝茶/咖啡/吃东西/场景立绘用专用图；其余动作统一按当前服装，保证服装在保持时间内不变。
        special = name in SPECIAL_SPRITES
        if special:
            fname = name
        elif name.startswith("outfit_"):
            fname = name
        elif self._outfit != "classic" and name not in ("peek", "peek_hi"):
            fname = self._outfit_sprite()
        else:
            fname = name
        use_leg = self._legwear if (self._legwear and not special) else "none"
        cache_key = (fname, self._outfit, use_leg)
        im = self._img_cache.get(cache_key)
        if im is None:
            p = self._find(f"docs/images/petf_{fname}.png")
            if p is None and fname != name:
                p = self._find(f"docs/images/petf_{name}.png")
            if p is None:
                return None
            try:
                im = Image.open(p).convert("RGBA")
                if use_leg != "none" and apply_legwear_to_image is not None:
                    try:
                        im = apply_legwear_to_image(im, use_leg)
                    except Exception:
                        pass
            except Exception:
                return None
            self._img_cache[cache_key] = im
        return im

    def _invalidate_sprite_cache(self):
        self._img_cache.clear()
        self._frame_cache.clear()
        self._last_frame_key = None

    def _play(self, name: str):
        if not bool(self.prefs.get("pet_sound", True)):
            return
        if winsound is None:
            return
        p = self._find(f"docs/audio/pet_{name}.wav")
        if p is None:
            return
        try:
            winsound.PlaySound(str(p), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:
            pass

    # ------------------------------------------------------------------ frames
    def _specs(self, key: str):
        """返回 (贴图名, kx, ky, dx, dy, 角度, 翻转) 列表。"""
        facing = self._facing
        if key == "idle":
            return [("idle", 1.0, 1.0, 0, 0, 0.0),
                    ("idle", 1.0, 0.996, 0, 1, 0.0),
                    ("idle", 1.0, 0.992, 0, 2, 0.0),
                    ("idle", 1.0, 0.996, 0, 1, 0.0)]
        if key == "peek":
            return self._specs("idle")
        if key == "peek_hi":
            return self._specs("happy")
        if key == "idle_blink":
            return [("blink", 1.0, 1.0, 0, 0, 0.0)]
        if key in ("tea", "coffee", "eat") or key in SCENE_DEFS:
            return [(key, 1.0, 1.0, 0, 0, 0.0),
                    (key, 1.0, 0.994, 0, 1, 0.0),
                    (key, 1.0, 0.988, 0, 2, 0.0),
                    (key, 1.0, 0.994, 0, 1, 0.0)]
        if key == "walk":
            # 不镜像、不左右摇晃：同一朝向的 4 个步态 + 平滑上下起伏
            if self._outfit == "classic":
                return [("walk_1", 1.0, 1.0, 0, 0, 0.0),
                        ("walk_2", 1.0, 0.994, 0, -2, 0.0),
                        ("walk_3", 1.0, 0.988, 0, -4, 0.0),
                        ("walk_4", 1.0, 0.994, 0, -2, 0.0)]
            return [("idle", 1.0, 1.0, 0, 0, 0.0),
                    ("idle", 1.0, 0.994, 0, -2, 0.0),
                    ("idle", 1.0, 0.988, 0, -4, 0.0),
                    ("idle", 1.0, 0.994, 0, -2, 0.0)]
        if key == "run":
            # 奔跑：同一朝向 4 帧 + 上下腾空起伏，不做左右翻转
            if self._outfit == "classic":
                return [("run_1", 1.0, 1.0, 0, 0, 0.0),
                        ("run_2", 1.0, 0.992, 0, -4, 0.0),
                        ("run_3", 1.0, 0.986, 0, -8, 0.0),
                        ("run_4", 1.0, 0.992, 0, -4, 0.0)]
            return [("idle", 1.0, 1.0, 0, -1, 0.0),
                    ("idle", 1.0, 0.992, 0, -5, 0.0),
                    ("idle", 1.0, 0.984, 0, -9, 0.0),
                    ("idle", 1.0, 0.992, 0, -5, 0.0)]
        if key == "look":
            return [("idle", 1.0, 1.0, 0, 0, 0.0),
                    ("idle", 1.0, 0.995, 0, 1, 0.0)]
        if key == "climb":
            # 往上爬：交替抬手抬脚 + 轻微摆动
            return [("walk_a", 1.0, 1.0, 0, 0, -4.0),
                    ("walk_b", 1.0, 1.0, 0, -3, 0.0),
                    ("walk_a", 1.0, 1.0, 0, -1, 4.0),
                    ("walk_b", 1.0, 1.0, 0, -3, 0.0)]
        if key == "jump":
            # 往下跳：腾空姿态（举手）+ 轻微摇摆
            return [("happy", 1.0, 1.0, 0, 0, -3.0),
                    ("happy", 1.0, 1.0, 0, -2, 0.0),
                    ("happy", 1.0, 1.0, 0, -1, 3.0),
                    ("happy", 1.0, 1.0, 0, -2, 0.0)]
        if key == "work":
            return [("work", 1.0, 1.0, 0, 0, 0.0),
                    ("work", 1.0, 0.995, 0, 1, 0.0),
                    ("work", 1.0, 0.990, 0, 2, 0.0),
                    ("work", 1.0, 0.995, 0, 1, 0.0)]
        if key == "happy":
            out = []
            for k in range(6):
                ph = k / 6.0
                s = math.sin(math.pi * ph)
                out.append(("happy", 1.0 + 0.03 * s, 1.0 + 0.03 * s, 0, -int(round(11 * s)), 0.0))
            return out
        if key == "sad":
            return [("sad", 1.0, 0.99, 0, 2, -1.5),
                    ("sad", 1.0, 0.985, -1, 3, 0.0),
                    ("sad", 1.0, 0.99, 0, 2, 1.5),
                    ("sad", 1.0, 0.985, 1, 3, 0.0)]
        if key == "pat":
            out = []
            for k in range(6):
                a = 2 * math.pi * k / 6.0
                out.append(("pat", 1.0, 0.988, int(round(2 * math.sin(a))), 2, 3.0 * math.sin(a)))
            return out
        if key == "drag":
            return [("drag", 1.0, 1.0, 0, 0, -6.0),
                    ("drag", 1.0, 1.0, 0, 0, -3.0),
                    ("drag", 1.0, 1.0, 0, 0, 0.0),
                    ("drag", 1.0, 1.0, 0, 0, 3.0),
                    ("drag", 1.0, 1.0, 0, 0, 6.0)]
        if key == "dizzy":
            return [("drag", 1.0, 0.98, -3, 2, -8.0),
                    ("drag", 1.0, 0.98, 3, 2, 8.0),
                    ("drag", 1.0, 0.98, -2, 1, -5.0),
                    ("drag", 1.0, 0.98, 2, 1, 5.0)]
        if key == "fall":
            return [("drag", 1.0, 1.0, 0, 0, -4.0),
                    ("drag", 1.0, 1.0, 0, 0, 4.0)]
        if key == "sleep":
            return [("sleep", 1.0, 1.0, 0, 0, 0.0),
                    ("sleep", 1.0, 0.993, 0, 1, 0.0),
                    ("sleep", 1.0, 0.986, 0, 2, 0.0),
                    ("sleep", 1.0, 0.993, 0, 1, 0.0)]
        return [("idle", 1.0, 1.0, 0, 0, 0.0)]

    def _render(self, sprite: str, kx: float, ky: float, dx: int, dy: int, ang: float, flip: int = 1):
        base = self._img(sprite)
        if base is None or Image is None:
            return None
        size = self._size
        w0 = max(1, int(round(size * base.width / max(1, base.height))))
        im = base.resize((w0, size), Image.LANCZOS)
        if flip < 0:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        nw, nh = max(1, int(round(im.width * kx))), max(1, int(round(im.height * ky)))
        if (nw, nh) != im.size:
            im = im.resize((nw, nh), Image.LANCZOS)
        if abs(ang) > 0.01:
            im = im.rotate(ang, resample=Image.BICUBIC, expand=False)
        canvas = Image.new("RGBA", (self._win_w, self._win_h), (0, 0, 0, 0))
        px = (self._win_w - im.width) // 2 + dx
        py = self._win_h - max(2, self.scale_fn(4)) - im.height + dy
        canvas.paste(im, (px, py), im)
        # 透明色键窗口需要二值 alpha，避免半透明边缘在 Tk 里和色键混色发脏
        r, g, b, a = canvas.split()
        a = a.point(lambda v: 255 if v >= 112 else 0)
        canvas = Image.merge("RGBA", (r, g, b, a))
        try:
            return ImageTk.PhotoImage(canvas, master=self.win)
        except Exception:
            return ImageTk.PhotoImage(canvas)

    def _get_frames(self, key: str):
        facing = self._facing if key in ("walk", "run", "climb", "look", "peek", "peek_hi") else 1
        ck = (key, facing, self._size, self._outfit)
        frames = self._frame_cache.get(ck)
        if frames is not None:
            return frames
        frames = []
        for sprite, kx, ky, dx, dy, ang in self._specs(key):
            ph = self._render(sprite, kx, ky, dx, dy, ang, facing)
            if ph is not None:
                frames.append(ph)
        if len(self._frame_cache) > 60:
            self._frame_cache.clear()
        self._frame_cache[ck] = frames
        return frames

    # ------------------------------------------------------------------ window
    def _clamp_to_screen(self, x: float, y: float):
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        x = max(0.0, min(float(max(0, sw - self._win_w)), x))
        y = max(0.0, min(float(max(0, sh - self._win_h)), y))
        return x, y

    def _make_window(self):
        self.win = tk.Toplevel(self.master)
        self.win.withdraw()
        self.win.overrideredirect(True)
        try:
            self.win.attributes("-topmost", True)
        except Exception:
            pass
        try:
            self.win.wm_attributes("-transparentcolor", WINDOW_KEY)
        except Exception:
            pass
        self.win.configure(bg=WINDOW_KEY)
        cv = tk.Canvas(self.win, width=self._win_w, height=self._win_h, bg=WINDOW_KEY,
                       highlightthickness=0, bd=0, cursor="hand2")
        cv.pack()
        self.canvas = cv
        self._sprite_item = cv.create_image(0, 0, anchor="nw")
        cv.bind("<ButtonPress-1>", self._on_press)
        cv.bind("<B1-Motion>", self._on_motion)
        cv.bind("<ButtonRelease-1>", self._on_release)
        cv.bind("<Double-Button-1>", lambda e: self._open_main())
        cv.bind("<Button-3>", self._on_menu)
        cv.bind("<Enter>", lambda e: self._touch())
        try:
            cv.bind("<MouseWheel>", lambda e: self._on_wheel(e))
        except Exception:
            pass

        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        px, py = self.prefs.get("pet_x"), self.prefs.get("pet_y")
        if px is None or py is None:
            x = sw - self._win_w - self.scale_fn(26)
            y = sh - self._win_h - self.scale_fn(76)
        else:
            try:
                x, y = float(px), float(py)
            except Exception:
                x = sw - self._win_w - self.scale_fn(26)
                y = sh - self._win_h - self.scale_fn(76)
        x, y = self._clamp_to_screen(x, y)
        self.win_x, self.win_y = x, y
        self._floor_y = y
        self.win.geometry(f"{self._win_w}x{self._win_h}+{int(x)}+{int(y)}")
        self._last_frame_key = None
        self._apply_frame(force=True)
        self.win.deiconify()
        self.win.lift()

    def _apply_geometry(self):
        if self.win is None:
            return
        try:
            self.win.geometry(f"+{int(round(self.win_x))}+{int(round(self.win_y))}")
        except Exception:
            pass
        self._place_bubble()

    # ---------------------------------------------------------------- bubble
    def _make_bubble_window(self):
        try:
            b = tk.Toplevel(self.master)
            b.withdraw()
            b.overrideredirect(True)
            try:
                b.attributes("-topmost", True)
            except Exception:
                pass
            try:
                b.attributes("-alpha", 0.86)
            except Exception:
                pass
            try:
                b.wm_attributes("-transparentcolor", WINDOW_KEY)
            except Exception:
                pass
            b.configure(bg=WINDOW_KEY)
            cv = tk.Canvas(b, width=10, height=10, bg=WINDOW_KEY, highlightthickness=0, bd=0)
            cv.pack()
            self._bubble_win = b
            self._bubble_cv = cv
            self._bubble_shown = None
            self._bubble_pos = None
            self._make_click_through(b)
        except Exception:
            self._bubble_win = None
            self._bubble_cv = None

    def _make_click_through(self, win):
        """让气泡窗口不接收鼠标（点击穿透到桌宠/桌面）。

        注意：只能加 WS_EX_TRANSPARENT / NOACTIVATE / TOOLWINDOW，**不能**加 WS_EX_LAYERED ——
        给子窗口叠加 LAYERED 却不设分层属性会让窗口直接不可见（Tk 已在外层 wrapper 上设好分层）。
        """
        if not IS_WIN:
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            GWL_EXSTYLE = -20
            add = 0x00000020 | 0x08000000 | 0x00000080   # WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            hwnd = win.winfo_id()
            targets = [hwnd]
            par = u.GetParent(hwnd)
            if par:
                targets.append(par)
            for h in targets:
                style = u.GetWindowLongW(h, GWL_EXSTYLE)
                u.SetWindowLongW(h, GWL_EXSTYLE, style | add)
        except Exception:
            pass

    def _render_bubble(self, text: str):
        cv = self._bubble_cv
        if cv is None:
            return
        S = self.scale_fn
        try:
            cv.delete("all")
            font = self.font_fn(12, True)
            tid = cv.create_text(0, 0, text=text, fill="#ffffff", font=font, anchor="nw", justify="center")
            bx1, by1, bx2, by2 = cv.bbox(tid)
            tw, th = max(1, bx2 - bx1), max(1, by2 - by1)
            pad_x, pad_y = S(14), S(8)
            tail = S(7)
            bw, bh = int(tw + pad_x * 2), int(th + pad_y * 2)
            m = 2
            ww, wh = bw + m * 2, bh + tail + m * 2
            cv.configure(width=ww, height=wh)
            cv.coords(tid, m + pad_x - bx1, m + pad_y - by1)
            r = min(bh / 2.0, float(S(12)))
            x0, y0, x1, y1 = m, m, m + bw, m + bh
            pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
                   x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
            cv.create_polygon(pts, smooth=True, splinesteps=12, fill="#12151b", outline="#39414f",
                              width=max(1, S(1)), tags="bg")
            cx = x0 + bw / 2.0
            cv.create_polygon(cx - S(6), y1 - 1, cx + S(6), y1 - 1, cx, y1 + tail + 1, fill="#12151b",
                              outline="#12151b", tags="bg")
            cv.tag_raise(tid)
            self._bubble_w, self._bubble_h = ww, wh
            self._bubble_pos = None
        except Exception:
            pass

    def _place_bubble(self):
        b = self._bubble_win
        if b is None or self.win is None or self._bubble_w <= 0:
            return
        try:
            sw = self.master.winfo_screenwidth()
            sh = self.master.winfo_screenheight()
            x = self.win_x + (self._win_w - self._bubble_w) / 2.0
            x = max(2.0, min(float(sw - self._bubble_w - 2), x))
            y = self.win_y - self._bubble_h - self.scale_fn(2)
            if y < 2:
                y = min(float(sh - self._bubble_h - 2), self.win_y + self._win_h + self.scale_fn(2))
            pos = (int(round(x)), int(round(y)))
            now = time.monotonic()
            if pos != self._bubble_pos:
                # 走路时气泡跟随窗口移动，但限频到约 5-6 次/秒，避免每帧重设几何导致闪烁
                if (self.state in ("walk", "run", "climb")
                        and now - self._bubble_move_at < 0.18 and b.winfo_viewable()):
                    return
                self._bubble_move_at = now
                self._bubble_pos = pos
                b.geometry(f"+{pos[0]}+{pos[1]}")
                if not b.winfo_viewable():
                    b.deiconify()
                try:
                    b.tkraise()
                except Exception:
                    pass
        except Exception:
            pass

    def _update_bubble(self, now: float):
        if self._dl_bubble is not None and now >= self._dl_bubble[1]:
            self._dl_bubble = None
        if self._bubble is not None:
            text, until = self._bubble
            if now >= until:
                self._bubble = None
        cur = self._dl_bubble or self._bubble  # 下载进度气泡优先，且不会被走路/普通气泡顶掉
        if cur is None:
            self._bubble_shown = None
            if self._bubble_win is not None:
                try:
                    self._bubble_win.withdraw()
                except Exception:
                    pass
                self._bubble_pos = None
            return
        text = cur[0]
        if self._bubble_win is None or not self._bubble_win.winfo_exists():
            self._make_bubble_window()
        if self._bubble_cv is None:
            return
        if self._bubble_shown != text:
            self._bubble_shown = text
            self._render_bubble(text)
        self._place_bubble()

    def set_download_status(self, text: str | None, seconds: float = 14.0):
        """下载进度气泡（多行）：由主界面不定时刷新为最新进度；text 为空则清除。
        独立于普通气泡存放，桌宠走动/做表情时不会被清掉，到期自动消失。"""
        if not text:
            self._dl_bubble = None
            return
        self._dl_bubble = (self._tr(str(text)), time.monotonic() + max(1.0, seconds))
        self._bubble_shown = None  # 强制重绘（下一帧 _update_bubble 会渲染）

    def show(self):
        if Image is None or ImageTk is None:
            return
        if self.win is not None:
            try:
                if self.win.winfo_exists():
                    self.win.deiconify()
                    self.win.lift()
                    if not self._alive:
                        self._alive = True
                        self._after_id = self.master.after(TICK_MS, self._tick)
                    return
            except Exception:
                pass
        try:
            self._make_window()
        except Exception:
            self.win = None
            return
        self._alive = True
        self._last_interact = time.monotonic()
        self._next_walk_at = time.monotonic() + random.uniform(5, 10)
        if self._after_id is None:
            self._after_id = self.master.after(TICK_MS, self._tick)
        self._ensure_company()
        self._say(random.choice(TALK[self._time_greet_key()]), 3.2)

    def hide(self):
        self.destroy()

    def destroy(self):
        self._alive = False
        if self._after_id is not None:
            try:
                self.master.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:
                pass
        if self._bubble_win is not None:
            try:
                self._bubble_win.destroy()
            except Exception:
                pass
        if self._company is not None:
            try:
                self._company.destroy()
            except Exception:
                pass
            self._company = None
        for cp in list(self._clones.values()):
            try:
                cp.destroy()
            except Exception:
                pass
        self._clones.clear()
        try:
            self._close_peek_window(restore=False)
        except Exception:
            pass
        self.win = None
        self._bubble_win = None
        self._bubble_cv = None
        self._bubble_shown = None
        self._bubble_pos = None
        self.canvas = None
        self._sprite_item = None
        self._frame_cache.clear()
        self._particles.clear()
        self._bubble = None
        self._dl_bubble = None

    # ------------------------------------------------------------------ state machine
    def _enter(self, state: str):
        self.state = state
        self._state_end = None

    def _touch(self, silent: bool = False):
        self._last_interact = time.monotonic()
        self._tired_said = False
        self._miss_said = False
        self._next_greeting_at = self._last_interact + random.uniform(90, 180)
        if self.state == "sleep":
            self._enter("idle")
            if not silent:
                self._play("wake")
                self._say(random.choice(TALK["wake"]), 1.4)
                self._spawn("sparkle", 3)

    def _tr(self, text: str) -> str:
        if callable(self.translate):
            try:
                return self.translate(text)
            except Exception:
                pass
        return text

    def set_translate(self, fn):
        """主界面语言切换时注入翻译函数（例如 koesub_i18n.tr）。"""
        self.translate = fn
        self._bubble_shown = None  # 强制下条气泡按新语言重绘

    def _say(self, text: str, seconds: float = 1.8):
        sec = max(0.4, seconds)
        self._bubble = (self._tr(str(text)), time.monotonic() + sec)
        try:
            if self.win is not None:
                self.win.after(int(sec * 1000) + 120, self._expire_bubble_safe)
        except Exception:
            pass

    def _expire_bubble_safe(self):
        """独立兜底：即使主循环渲染出错，主宠气泡也会到点消失。"""
        try:
            now = time.monotonic()
            if self._bubble is not None and now >= self._bubble[1]:
                self._bubble = None
            if self._dl_bubble is not None and now >= self._dl_bubble[1]:
                self._dl_bubble = None
            if self._bubble is None and self._dl_bubble is None:
                b = self._bubble_win
                if b is not None:
                    try:
                        if b.winfo_exists():
                            b.withdraw()
                    except Exception:
                        pass
                self._bubble_shown = None
                self._bubble_pos = None
        except Exception:
            pass

    def _spawn(self, kind: str, count: int = 4):
        glyphs = PARTICLE_GLYPHS.get(kind, ["✦"])
        colors = {
            "heart": ["#ff6b8a", "#ff8fab", "#ff4d79"],
            "sparkle": ["#ffd166", "#ffe08a", "#ffb703", "#8ecae6"],
            "rain": ["#8fa3b8", "#7f93a8", "#9fb2c6"],
            "note": ["#ffd166", "#9ad7ff"],
            "zzz": ["#a9c1dc", "#8fb3d9"],
            "tea": ["#d8b384", "#f4e2c8", "#c98f5a"],
            "wave": ["#6ec6ff", "#a8e6ff", "#ffd166", "#fff3b0"],
            "eat": ["#ff7b9c", "#ffe08a", "#fff3e0"],
            "coffee": ["#7b4b2a", "#c98f5a", "#f4e2c8"],
        }.get(kind, ["#ffd166"])
        cx = self._win_w / 2 + random.uniform(-0.22, 0.22) * self._size
        base_y = self._pad_top + self.scale_fn(8)
        for _ in range(count):
            self._particles.append({
                "glyph": random.choice(glyphs),
                "x": cx + random.uniform(-0.10, 0.10) * self._size,
                "y": base_y + random.uniform(-2, 10),
                "vx": random.uniform(-0.5, 0.5) * self.scale_fn(1),
                "vy": random.uniform(1.1, 2.1) * self.scale_fn(1),
                "life": random.randint(14, 22),
                "max": 22,
                "color": random.choice(colors),
                "size": random.choice((9, 10, 11, 12)),
            })
        if len(self._particles) > 28:
            self._particles = self._particles[-28:]

    def _spawn_one(self, kind: str, **kw):
        self._spawn(kind, 1)
        if kw:
            self._particles[-1].update(kw)

    def _update_particles(self):
        out = []
        for p in self._particles:
            p["x"] += p["vx"]
            p["y"] -= p["vy"]
            p["life"] -= 1
            if p["life"] > 0 and p["y"] > -8:
                out.append(p)
        self._particles = out

    def set_state(self, state: str, reset_after: float = 0, force: bool = False, say: str | None = None):
        """供主界面调用：work / happy / sad / idle / sleep / pat。"""
        now = time.monotonic()
        self._touch(silent=True)
        if self._special is not None:
            self._end_special(silent=True)
        if state not in ("idle", "happy", "sad", "work", "sleep", "pat"):
            state = "idle"
        if state == "work":
            if self.busy and self.state == "work" and not force:
                return
            self.busy = True
            self._enter("work")
            self._play("work")
            self._say(say or random.choice(TALK["work"]), 1.8)
            self._spawn("note", 2)
            return
        if state in ("happy", "sad"):
            self.busy = False
            self._enter(state)
            self._state_end = now + (reset_after if reset_after > 0 else (9.0 if state == "happy" else 11.0))
            self._play(state)
            self._say(say or random.choice(TALK[state]), 2.2)
            if state == "happy":
                self._spawn("sparkle", 7)
            else:
                self._spawn("rain", 5)
            return
        if state == "pat":
            self._do_pat()
            return
        if state == "sleep":
            self.busy = False
            self._state_end = None
            self._enter("sleep")
            self._say(random.choice(TALK["sleep"]), 1.6)
            return
        # idle
        self.busy = False
        if self.state != "idle":
            self._enter("idle")
        self._next_walk_at = now + random.uniform(4, 9)

    def notify(self, event: str):
        """操作事件 → 表情 / 音效 / 气泡。"""
        if event == "run_start":
            self.set_state("work")
        elif event == "run_done":
            self.set_state("happy", reset_after=9)
        elif event == "run_fail":
            self.set_state("sad", reset_after=11)
        elif event == "dl_start":
            self.set_state("work", say=random.choice(TALK["dl_start"]))
        elif event == "dl_done":
            self.set_state("happy", say=random.choice(TALK["dl_done"]))
        elif event == "dl_fail":
            self.set_state("sad", say=random.choice(TALK["dl_fail"]))
        elif event == "export_done":
            self.set_state("happy", say=random.choice(TALK["export_done"]))
        elif event == "preview":
            self._touch()
            self._play("notice")
            self._say(random.choice(TALK["preview"]), 2.0)
            self._spawn("sparkle", 3)
        elif event == "file_ready":
            self._touch()
            self._play("notice")
            self._say(random.choice(TALK["file"]), 1.6)
        elif event == "saved":
            self._touch()
            self._play("notice")
            self._say(random.choice(TALK["saved"]), 1.3)
        elif event == "idle":
            self.set_state("idle")

    # ------------------------------------------------------------ 艾莉西亚增强互动
    def _end_special(self, restore: bool = True, silent: bool = False):
        """结束喝茶 / 海边 / 捣蛋 / 偷看等特殊动作，恢复服装和位置。"""
        sp = self._special
        self._special = None
        if sp in ("tea", "coffee", "eat") or sp in SCENE_DEFS:
            # 喝完/吃完/场景结束继续穿当前服装（服装保持时间内不能自己变回洋装）
            pass
        elif sp in ("swim", "pajama"):
            # 海边/睡衣演出结束也保留当前服装，直到保持时间到期或被主人更换
            pass
        elif sp == "peek":
            self._peek_visible = False
            try:
                self._close_peek_window(restore=True)
            except Exception:
                pass
        elif sp == "skit":
            sk = self._skit or {}
            hx, hy = sk.get("home_x", self.win_x), sk.get("home_y", self.win_y)
            try:
                self.win_x, self.win_y = self._clamp_to_screen(hx, hy)
                self._apply_geometry()
            except Exception:
                pass
            self._skit = None
            self._skit_photo = None
            self._skit_cache.clear()
        elif sp == "together":
            try:
                hx, hy = getattr(self, "_together_home", (self.win_x, self.win_y))
                self.win_x, self.win_y = self._clamp_to_screen(hx, hy)
                self._apply_geometry()
            except Exception:
                pass
        self._invalidate_sprite_cache()
        if self.state in ("tea", "coffee", "eat", "swim", "pajama", "naughty", "peek", "look", "skit", "together") or self.state in SCENE_DEFS:
            self._enter("idle")
            self._state_end = None
        if not silent:
            self._next_chatter_at = time.monotonic() + random.uniform(120, 240)

    def _begin_special(self, state: str, duration: float, talk_key: str, voice: str, particle: str | None = None):
        now = time.monotonic()
        self._special = state
        self._state_end = now + max(1.0, duration)
        self._enter(state)
        self._invalidate_sprite_cache()
        self._play(voice)
        self._say(random.choice(TALK[talk_key]), max(3.5, min(8.0, duration - 0.5)))
        if particle:
            self._spawn(particle, 5)
        self._write_memory(state)

    def _can_auto_action(self) -> bool:
        return (self.state == "idle" and not self.busy and self._special is None
                and bool(self.prefs.get("pet_walk", True)))

    def _user_ready(self) -> bool:
        """主人主动点菜单时的统一入口：工作中/打盹/特殊演出都立刻让位，绝不静默吞点击。"""
        if self.state in ("drag", "fall"):
            return False
        if self._special is not None:
            self._end_special(silent=True)
        if self.busy or self.state in ("work", "sleep"):
            self.busy = False
            self._state_end = None
            self._touch(silent=True)
            self._enter("idle")
            self._next_walk_at = time.monotonic() + random.uniform(4, 9)
        return True

    def start_tea(self):
        """喝茶：切换成捧茶杯立绘，冒热气，播放「休息一下」语音。"""
        if not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        self._next_tea_at = time.monotonic() + random.uniform(420, 780)
        self._begin_special("tea", 9.0, "tea", "notice", "tea")

    def start_coffee(self):
        """喝咖啡：捧咖啡杯，冒热气，提醒主人别太困。"""
        if not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        self._next_coffee_at = time.monotonic() + random.uniform(300, 600)
        self._begin_special("coffee", 9.0, "coffee", "notice", "coffee")

    def start_eat(self):
        """吃东西：捧草莓蛋糕，开心地补充能量。"""
        if not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        self._next_eat_at = time.monotonic() + random.uniform(360, 720)
        self._begin_special("eat", 10.0, "eat", "happy", "eat")

    def start_scene(self, key: str):
        """猫咪/城堡/图书馆等意境场景：切换专用透明立绘并配一句台词。"""
        if key not in SCENE_DEFS or not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        _label, particle, voice = SCENE_DEFS[key]
        self._next_scene_at = time.monotonic() + random.uniform(600, 1200)
        self._begin_special(key, 12.0, key, voice, particle)

    def outfit_label(self, key: str | None = None) -> str:
        key = key or self._outfit
        conf = OUTFITS.get(key, OUTFITS["classic"])
        if key == "classic":
            return conf["name"]
        mins = max(0.0, (self._outfit_until - time.monotonic()) / 60.0)
        return f"{conf['name']}（还剩 {max(1, int(round(mins)))} 分）" if mins > 0.05 else conf["name"]

    def _start_outfit_show(self, key: str):
        conf = OUTFITS.get(key, OUTFITS["classic"])
        now = time.monotonic()
        dur = 5.2
        act = {"id": -1, "cat": "换装", "name": conf["name"], "sprite": conf["sprite"],
               "anim": conf["anim"], "particle": conf["particle"], "line": conf["line"],
               "tint": None, "dur": dur, "outfit": key}
        self._skit = {"act": act, "t0": now, "dur": dur,
                      "home_x": float(self.win_x), "home_y": float(self.win_y), "last_fx": 0.0}
        self._skit_photo = None
        self._skit_cache.clear()
        self._special = "skit"
        self._state_end = now + dur
        self._enter("skit")
        self._touch(silent=True)
        self._say(conf["line"], min(6.0, dur + 1.0))
        self._spawn(conf["particle"], 5)
        self._play("happy")
        self._write_memory("outfit_" + key)

    def select_outfit(self, key: str, minutes: float = OUTFIT_HOLD_MIN,
                      play_anim: bool = True, announce: bool = True) -> bool:
        """换上指定服装：保持 minutes 分钟并写入配置，跨重启也继续穿着。"""
        if key not in OUTFITS:
            return False
        if not self._user_ready():
            return False
        if self._special:
            self._end_special(silent=True)
        now = time.monotonic()
        hold = max(1.0, float(minutes))
        self._outfit = key
        self._outfit_until = now + hold * 60.0
        wall_until = time.time() + hold * 60.0
        self.prefs["pet_outfit"] = key
        self.prefs["pet_outfit_until"] = int(wall_until)
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass
        self._invalidate_sprite_cache()
        if play_anim:
            self._start_outfit_show(key)
        else:
            self._touch(silent=True)
            self._enter("idle")
            if announce:
                conf = OUTFITS[key]
                self._say(conf["line"], 3.6)
                self._spawn(conf["particle"], 3)
        return True

    def select_legwear(self, key: str, announce: bool = True) -> bool:
        """给艾莉西亚本人叠加袜类（黑丝/白丝/裤袜/过膝袜/长筒袜/短袜/渔网袜），不影响服装与手部。"""
        if key not in PET_LEGWEAR:
            return False
        self._legwear = key
        self.prefs["pet_legwear"] = key
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass
        self._invalidate_sprite_cache()
        if announce:
            label = PET_LEGWEAR.get(key, key)
            self._say("搭配「%s」完成～" % label if key != "none" else "恢复原来的袜子啦～", 2.8)
            self._touch(silent=True)
        return True

    def _check_outfit_timeout(self, now: float):
        if (self._outfit != "classic" and self._outfit_until > 0
                and now >= self._outfit_until and self._special in (None, "skit")):
            self.select_outfit("classic", play_anim=False, announce=False)
            self._play("notice")
            self._say(random.choice(TALK["outfit_timeout"]), 3.4)
            self._spawn("sparkle", 3)

    def start_pajama(self):
        """换睡衣：换上蓝白睡衣，抱枕头打哈欠（服装保持 20 分钟）。"""
        if not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        self.select_outfit("pajama", play_anim=False, announce=False)
        self._next_pajama_at = time.monotonic() + random.uniform(900, 1500)
        self._begin_special("pajama", random.uniform(24, 38), "pajama", "pat", None)

    def start_look(self):
        """东张西望：左右转头看看主人在哪。"""
        if not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        self._touch(silent=True)
        self._look_dir_t = time.monotonic()
        self._next_look_at = time.monotonic() + random.uniform(180, 360)
        self._begin_special("look", 4.6, "look", "notice", "sparkle")

    def play_action(self, idx: int):
        """播放动作/表情目录里的第 idx 个节目（共 101 个）。"""
        if not self._user_ready():
            return
        if not (0 <= int(idx) < len(ACTION_CATALOG)):
            return
        act = ACTION_CATALOG[int(idx)]
        if self._special:
            self._end_special(silent=True)
        self._touch(silent=True)
        if act["anim"] == "peek":
            self.start_peek(); return
        if act["anim"] == "together":
            self.start_together(); return
        if act.get("outfit"):
            self.select_outfit(act["outfit"], play_anim=True)
            return
        now = time.monotonic()
        dur = float(act.get("dur", 4.6))
        self._skit = {"act": act, "t0": now, "dur": dur,
                      "home_x": float(self.win_x), "home_y": float(self.win_y),
                      "last_fx": 0.0}
        self._skit_photo = None
        self._skit_cache.clear()
        self._special = "skit"
        self._state_end = now + dur
        self._enter("skit")
        self._say(act["line"], min(6.0, dur + 1.0))
        if act.get("particle"):
            self._spawn(act["particle"], 4)
        self._play("sad" if act["anim"] == "sad" else "happy")
        self._write_memory("action")

    def _skit_image(self, act, zoom, angle):
        sprite = act.get("sprite", "idle")
        tint = act.get("tint")
        zkey = round(max(0.5, min(1.4, zoom)), 2)
        akey = round(angle / 6.0) * 6.0
        key = (sprite, zkey, akey, tuple(tint) if tint else None, self._size)
        ph = self._skit_cache.get(key)
        if ph is not None:
            return ph
        if Image is None or ImageTk is None:
            return None
        im = self._img(sprite)
        if im is None:
            im = self._img("idle")
        if im is None:
            return None
        target_h = max(16, int(round(self._size * 0.92 * zkey)))
        w = max(1, int(round(im.width * target_h / im.height)))
        im = im.resize((w, target_h), Image.LANCZOS)
        if tint:
            solid = Image.new("RGBA", im.size, tuple(tint) + (255,))
            solid.putalpha(im.getchannel("A"))
            im = Image.blend(im, solid, 0.30)
        if abs(akey) > 0.1:
            im = im.rotate(-akey, resample=Image.BICUBIC, expand=True)
        try:
            ph = ImageTk.PhotoImage(im)
        except Exception:
            return None
        if len(self._skit_cache) > 120:
            self._skit_cache.clear()
        self._skit_cache[key] = ph
        return ph

    def _advance_skit(self, now: float):
        sk = self._skit
        if not sk:
            self._end_special(silent=True); return
        act = sk["act"]
        local = now - sk["t0"]
        dur = sk["dur"]
        hx, hy = sk["home_x"], sk["home_y"]
        if local >= dur:
            self.win_x, self.win_y = self._clamp_to_screen(hx, hy)
            self._apply_geometry()
            self._end_special(silent=True)
            self._enter("idle")
            return
        size = float(self._size)
        anim = act["anim"]
        dx = dy = 0.0
        angle = 0.0
        zoom = 1.0
        if anim == "hop":
            ph = (local * 2.4) % 1.0
            dy = -abs(math.sin(ph * math.pi)) * size * 0.18
            zoom = 1.0 + 0.03 * math.sin(ph * math.pi)
        elif anim == "wave":
            dx = math.sin(local * 4.2) * size * 0.05
            angle = math.sin(local * 4.2) * 5.0
        elif anim == "spin":
            angle = (local * 300.0) % 360.0
            zoom = 0.88
        elif anim == "sway":
            dx = math.sin(local * 2.8) * size * 0.10
            angle = math.sin(local * 2.8) * 6.0
            dy = -abs(math.sin(local * 1.4)) * size * 0.03
        elif anim == "dash":
            sw = self.master.winfo_screenwidth()
            amp = max(20.0, min(size * 0.8, hx - 16.0, sw - self._win_w - hx - 16.0))
            dx = math.sin(local * 4.4) * amp
            angle = math.sin(local * 4.4) * 7.0
        elif anim == "shy":
            dx = math.sin(local * 9.0) * 3.0
            dy = math.sin(local * 3.0) * 2.0
            zoom = 0.98
        elif anim == "angry":
            dx = math.sin(local * 16.0) * 4.0
            angle = math.sin(local * 16.0) * 3.0
        elif anim == "sad":
            dy = abs(math.sin(local * 1.8)) * 3.0
            zoom = 0.97
        elif anim == "sleep":
            zoom = 1.0 + 0.012 * math.sin(local * 1.5)
            dy = 2.0 + math.sin(local * 1.5) * 1.5
        elif anim == "drink":
            zoom = 1.0 + 0.014 * math.sin(local * 2.4)
            dy = math.sin(local * 2.4) * 2.0
        elif anim == "look":
            dx = math.sin(local * 2.2) * size * 0.08
        elif anim == "curtsy":
            # 洋装提裙礼：小跳 + 轻摆
            dx = math.sin(local * 2.2) * size * 0.03
            dy = -abs(math.sin(local * 3.0)) * size * 0.06
            angle = math.sin(local * 3.0) * 4.0
            zoom = 1.0 + 0.02 * math.sin(local * 3.0)
        elif anim == "serve":
            # 女仆端茶：左右小碎步滑行 + 托盘轻晃
            amp = max(16.0, min(size * 0.45, hx - 16.0, self.master.winfo_screenwidth() - self._win_w - hx - 16.0))
            dx = math.sin(local * 2.1) * amp
            dy = -abs(math.sin(local * 4.2)) * 3.0
            angle = math.sin(local * 4.2) * 3.0
        elif anim == "magic":
            # 魔法少女：星星包围的弹跳变身（不做原地转圈）
            dy = -abs(math.sin(local * 2.4)) * size * 0.10
            angle = math.sin(local * 2.4) * 7.0
            zoom = 1.0 + 0.055 * (0.5 + 0.5 * math.sin(local * 3.4))
        elif anim == "fan":
            # 和服扇子舞：左右轻摆 + 花瓣
            dx = math.sin(local * 2.6) * size * 0.09
            angle = math.sin(local * 2.6) * 7.0
            dy = -abs(math.sin(local * 1.3)) * size * 0.035
            zoom = 1.0 + 0.018 * math.sin(local * 2.6)
        elif anim == "cheer":
            # 学院应援：举手欢呼式弹跳
            ph = (local * 2.8) % 1.0
            dy = -abs(math.sin(ph * math.pi)) * size * 0.14
            dx = math.sin(local * 5.6) * size * 0.03
            angle = math.sin(local * 5.6) * 4.0
        elif anim == "beach":
            # 海边踩浪：左右踏浪 + 水花
            dx = math.sin(local * 2.8) * size * 0.08
            dy = -abs(math.sin(local * 5.6)) * size * 0.055
            angle = math.sin(local * 2.8) * 6.0
        elif anim == "sleepy":
            zoom = 1.0 + 0.016 * math.sin(local * 1.5)
            dy = 2.0 + math.sin(local * 1.5) * 2.0
            angle = math.sin(local * 0.75) * 2.0
        # 环境粒子
        if act.get("particle") and local - sk.get("last_fx", 0.0) > 0.65:
            sk["last_fx"] = local
            self._spawn(act["particle"], 1)
        self.win_x, self.win_y = self._clamp_to_screen(hx + dx, hy + dy)
        self._apply_geometry()
        self._skit_photo = self._skit_image(act, zoom, angle)

    def start_swim(self, manual: bool = False):
        """换装：蓝白泳装 + 海边玩水（服装保持 20 分钟，不会走两步就变回去）。"""
        if not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        self.select_outfit("swim", play_anim=False, announce=False)
        self._next_outfit_at = time.monotonic() + random.uniform(720, 1200)
        self._begin_special("swim", random.uniform(26, 40), "swim", "happy", "wave")

    def wear_classic(self):
        """换回蓝白洋装（并播放提裙小礼）。"""
        if not self._user_ready():
            return
        self.select_outfit("classic", play_anim=True)

    def start_play(self):
        """自己去玩：说一句然后小跑 / 散步到屏幕另一处。"""
        if not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        self._touch(silent=True)
        self._next_play_at = time.monotonic() + random.uniform(180, 360)
        self._start_walk(random.choice(["run", "walk", "walk", "climb"]))
        self._play("notice")
        self._say(random.choice(TALK["play"]), 2.4)
        self._spawn("sparkle", 3)

    def start_naughty(self):
        """淘气整活：原地蹦跳、冒爱心和音符。"""
        if not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        self._touch(silent=True)
        self._begin_special("naughty", 6.0, "naughty", "happy", "heart")

    def _ensure_company(self):
        """创建/显示大肥鱼伙伴（自带 11 套原版动作帧）。"""
        if CompanionPet is None or self.win is None:
            return None
        if self._company is None:
            try:
                self._company = CompanionPet(self.master, self.roots, self.prefs, self._size,
                                             on_event=self._on_company_event,
                                             anchor=(self.win_x, self.win_y))
            except Exception:
                self._company = None
        if self._company is not None and self._company_visible:
            try:
                self._company.show()
            except Exception:
                pass
        return self._company

    def _on_company_event(self, kind, payload=None):
        if kind == "say":
            self._say(str(payload), 4.6)
        elif kind == "click":
            self._touch(silent=True)
            self._say(random.choice(["大肥鱼好像很开心～", "嘿嘿，大肥鱼也喜欢主人！", "主人也来和我们一起玩嘛～"]), 3.4)
            self._spawn("heart", 2)
        elif kind == "together":
            self.start_together()
        elif kind == "hidden":
            self._company_visible = False
            self.prefs["pet_company"] = False
            if callable(self.save_cb):
                try:
                    self.save_cb()
                except Exception:
                    pass

    def toggle_company(self, show=None):
        """显示/藏起大肥鱼；并记住配置。"""
        if show is None:
            show = not self._company_visible
        self._company_visible = bool(show)
        self.prefs["pet_company"] = self._company_visible
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass
        if self._company_visible:
            c = self._ensure_company()
            if c is not None:
                c.show()
                self._touch(silent=True)
                self._say(random.choice(TALK["company_hi"]), 3.6)
                self._spawn("sparkle", 3)
        else:
            if self._company is not None:
                try:
                    self._company.hide()
                except Exception:
                    pass
            self._say("大肥鱼先去休息啦，想她的话再叫她出来～", 2.6)

    def spawn_acgn_clone(self):
        """随机抽取 ACGN 属性池（发型/发色/服装/种族/性格/COS）生成一位新分身。"""
        if make_acgn_persona is None:
            return None
        try:
            mk = make_acgn_persona
            try:
                key = mk(active_keys=tuple(self._clones.keys()))
            except TypeError:
                key = mk()
        except Exception:
            return None
        return self.spawn_clone(key)

    def _on_clone_kind_change(self, old_kind: str, new_kind: str):
        """分身右键换人格后，主控表同步改键，避免社交/收回/再次召唤对不上。"""
        cp = self._clones.pop(old_kind, None)
        if cp is None:
            return
        existing = self._clones.get(new_kind)
        if existing is not None and existing is not cp:
            try:
                existing.hide()
            except Exception:
                pass
        self._clones[new_kind] = cp

    def _drop_one_clone_for_capacity(self):
        """同屏分身达到上限时，优先收回最旧的随机 ACGN 分身，其次最久没互动的分身。"""
        if not self._clones:
            return False
        acgn = [k for k in self._clones if CLONE_PERSONAS.get(k, {}).get("is_acgn")]
        victim = acgn[0] if acgn else next(iter(self._clones))
        self.dismiss_clone(victim)
        self._say("分身有点多啦，先让一位回去休息，免得卡住～", 2.8)
        return True

    def _main_pet_rect(self):
        return (float(self.win_x), float(self.win_y),
                float(self.win_x + self._win_w), float(self.win_y + self._win_h))

    def _clone_slots(self, w, h, avoid_rects, count):
        """生成互不重叠的候选格子，按离艾莉西亚由近到远排序；排除主宠和已有分身占用的区域。"""
        sw = max(640, int(self.master.winfo_screenwidth()))
        sh = max(480, int(self.master.winfo_screenheight()))
        gap = 16
        margin_x, top_m, bottom_m = 10, 34, 40
        step_x = max(60, int(w + gap))
        step_y = max(60, int(h + gap))
        cols = max(1, int((sw - margin_x * 2 + gap) // step_x))
        rows = max(1, int((sh - top_m - bottom_m + gap) // step_y))
        # 让整体网格尽量在屏幕上水平居中
        grid_w = cols * step_x - gap
        off_x = max(margin_x, (sw - grid_w) // 2)
        off_y = top_m
        cx0 = self.win_x + self._win_w / 2.0
        cy0 = self.win_y + self._win_h * 0.60
        slots = []
        for r in range(rows):
            for c in range(cols):
                x = off_x + c * step_x
                y = off_y + r * step_y
                rect = (x, y, x + w, y + h)
                hit = False
                for ar in avoid_rects:
                    if rect[0] < ar[2] + 8 and rect[2] > ar[0] - 8 and rect[1] < ar[3] + 8 and rect[3] > ar[1] - 8:
                        hit = True
                        break
                if hit:
                    continue
                d = ((x + w / 2.0 - cx0) ** 2 + (y + h / 2.0 - cy0) ** 2) ** 0.5
                slots.append((d, y, x))
        slots.sort()
        out = [(x, y) for _d, y, x in slots[:max(1, count)]]
        # 不够格子（极小分辨率）时退化为全屏等分，确保不会叠在一起
        if len(out) < count:
            for i in range(len(out), count):
                col = i % cols
                row = (i // cols) % rows
                out.append((off_x + col * step_x, off_y + row * step_y))
        return out

    def _free_clone_anchor(self, w, h):
        avoid = [self._main_pet_rect()]
        for cp in self._clones.values():
            if cp is not None and getattr(cp, "_alive", False):
                avoid.append((float(cp.x), float(cp.y), float(cp.x + cp._win_w), float(cp.y + cp._win_h)))
        slots = self._clone_slots(w, h, avoid, 1)
        return slots[0] if slots else (float(self.win_x), float(self.win_y))

    def _layout_clones_nonoverlap(self, move=True):
        """给所有已召唤分身分配互不重叠的位置；全员集合/多分身同屏时不再叠成一团。"""
        cps = [cp for cp in self._clones.values() if cp is not None and getattr(cp, "_alive", False)]
        if not cps:
            return []
        w = max(int(getattr(cp, "_win_w", 160)) for cp in cps)
        h = max(int(getattr(cp, "_win_h", 140)) for cp in cps)
        slots = self._clone_slots(w, h, [self._main_pet_rect()], len(cps))
        # 当前越靠左的分身分配越靠左的格子，减少交叉换位
        cps_sorted = sorted(cps, key=lambda c: float(c.x))
        slots_x = sorted(slots, key=lambda p: (p[0], p[1]))
        for cp, (sx, sy) in zip(cps_sorted, slots_x):
            try:
                cp.set_home_target(sx, sy, move=move)
            except Exception:
                pass
        return slots

    def spawn_clone(self, kind: str):
        """召唤一位不同发型/体型/性格的分身。"""
        if ClonePet is None or kind not in CLONE_PERSONAS or self.win is None:
            return None
        old = self._clones.get(kind)
        if old is not None and old.win is not None:
            try:
                old.win.lift()
            except Exception:
                pass
            return old
        if len(self._clones) >= MAX_ACTIVE_CLONES:
            self._drop_one_clone_for_capacity()
            if len(self._clones) >= MAX_ACTIVE_CLONES:
                return None
        info = CLONE_PERSONAS[kind]
        # 新分身挑一个不与主宠/其他分身重叠的空位，而不是固定偏移挤在一起
        _w = max(80, int(round(self._size * 1.25)))
        _h = max(64, int(round(self._size * 0.90))) + 26
        ax, ay = self._free_clone_anchor(_w, _h)
        cp = ClonePet(self.master, self.roots, self._size, kind=kind,
                      on_say=lambda text, sec=4.0: self._say(text, sec),
                      anchor=(ax, ay), save_cb=self.save_cb,
                      on_chat_done=self._on_clone_chat_done,
                      on_persona_change=self._on_clone_kind_change)
        if not cp.show():
            return None
        self._clones[kind] = cp
        self._touch(silent=True)
        self._say(f"{info['title']}「{info['name']}」：{random.choice(info['greet'])}", 4.0)
        self._spawn("sparkle", 4)
        self._write_memory("clone_" + kind)
        return cp

    def _on_clone_chat_done(self, kind: str, peer: str):
        """分身走到对象旁边聊完天后的回应：另一个分身/大肥鱼/艾莉西亚接话。"""
        src_cp = self._clones.get(kind)
        src = (src_cp.p if src_cp is not None else CLONE_PERSONAS.get(kind, {})).get("name", "分身")
        if peer in self._clones:
            target = self._clones.get(peer)
            tname = (target.p if target is not None else CLONE_PERSONAS.get(peer, {})).get("name", "分身")
            if target is not None and getattr(target, "_alive", False):
                try:
                    resp = target.respond_to_chat(src)
                except Exception:
                    resp = ""
                if resp:
                    self._say(f"{tname}：{resp}", 4.2)
        elif peer == "大肥鱼":
            if self._company is not None:
                try:
                    self._company.play("wave", 2.8, say=None)
                except Exception:
                    pass
            self._say("大肥鱼：好呀好呀，一起去玩！", 3.8)
        elif peer == "艾莉西亚":
            self._say(random.choice(["艾莉西亚：嘿嘿，你们聊什么这么开心？我也要加入～",
                                     "艾莉西亚：好呀，艾莉西亚也想一起喝红茶呢～"]), 3.8)
            self._spawn("heart", 2)
        self._touch(silent=True)

    def _social_tick(self, now: float):
        """分身和大肥鱼的自主社交：按性格找人聊天，活泼的会组团凑到一起，喜静的少凑热闹。"""
        if now < self._next_social_at:
            return
        self._next_social_at = now + random.uniform(5.0, 9.0)
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        clones = [(k, cp) for k, cp in self._clones.items() if getattr(cp, "_alive", False)]
        c = self._company
        company_ok = (self._company_visible and c is not None and getattr(c, "_alive", False))
        peers = []
        for k, cp in clones:
            peers.append({"key": k, "name": cp.p.get("name", "分身"),
                          "x": cp.x + cp._win_w / 2.0, "y": cp.y + cp._win_h * 0.55})
        if company_ok:
            peers.append({"key": "company", "name": "大肥鱼", "x": c.x, "y": c.y})
        peers.append({"key": "alicia", "name": "艾莉西亚",
                      "x": self.win_x + self._win_w / 2.0, "y": self.win_y + self._win_h * 0.55})

        # 有分身：让一个空闲分身自己跑去和另一个角色聊天（按人格社交倾向加权）
        candidates = []
        weights = []
        for k, cp in clones:
            if cp._moving is None and cp._drag is None and cp._state in ("idle", "look"):
                try:
                    soc = float(cp._profile().get("social", 0.5))
                except Exception:
                    soc = 0.5
                candidates.append((k, cp))
                weights.append(max(0.08, soc))
        avg_social = (sum(weights) / len(weights)) if weights else 0.5
        if candidates and random.random() < min(0.9, 0.35 + 0.55 * avg_social):
            pick = random.choices(candidates, weights=weights, k=1)[0]
            k, cp = pick
            targets = [p for p in peers if p["key"] != k]
            if targets:
                # 每个人格有自己的偏好对象，优先去找喜欢的对象聊天
                fav = cp.p.get("favorite_peer")
                pref = [p for p in targets if p["name"] == fav]
                tgt = random.choice(pref) if (pref and random.random() < 0.65) else random.choice(targets)
                side = random.choice((-1, 1))
                gap = max(96.0, cp._win_w * 0.82)
                tx = max(12.0, min(sw - cp._win_w - 12.0, tgt["x"] + side * gap))
                ty = max(30.0, min(sh - cp._win_h - 24.0, tgt["y"] + random.uniform(-26, 18)))
                cp.go_chat_with(tx, ty, tgt["name"])

                # 活泼角色会顺路拉上 1~2 个同样爱热闹的空闲分身，组团围过去聊天
                group_chance = max(0.0, (avg_social - 0.45)) * 0.9
                if random.random() < group_chance:
                    mates = []
                    for kk, cc in candidates:
                        if kk == k or cc._moving is not None:
                            continue
                        try:
                            soc2 = float(cc._profile().get("social", 0.5))
                        except Exception:
                            soc2 = 0.5
                        if soc2 >= 0.55:
                            mates.append(cc)
                    random.shuffle(mates)
                    for idx, mc in enumerate(mates[:2], start=1):
                        mside = 1 if idx == 1 else -1
                        mgap = max(90.0, mc._win_w * 0.78)
                        mx = max(12.0, min(sw - mc._win_w - 12.0, tgt["x"] + mside * mgap))
                        my = max(30.0, min(sh - mc._win_h - 24.0, tgt["y"] + random.uniform(10, 42)))
                        mc.go_chat_with(mx, my, tgt["name"])
                return

        # 没分身或分身都在忙：让大肥鱼主动跑去找艾莉西亚/分身聊天
        if company_ok and random.random() < 0.7:
            targets = [p for p in peers if p["key"] != "company"]
            # 有分身时优先去找分身，没分身时找艾莉西亚
            cl_peers = [p for p in targets if p["key"] not in ("company", "alicia")]
            pool = cl_peers if (cl_peers and random.random() < 0.6) else [p for p in targets if p["key"] == "alicia"]
            if pool:
                tgt = random.choice(pool)
                side = random.choice((-1, 1))
                gap = max(120.0, c.w * 0.68)
                tx = tgt["x"] + side * gap
                if tx < 8 or tx > sw - c.w:
                    tx = tgt["x"] - side * gap
                tx = max(8.0, min(sw - c.w - 8.0, tx))
                ty = max(30.0, min(sh - c._h - 36.0, tgt["y"] - c._h * 0.25))
                c.walk_to_chat(tx, ty)

    def dismiss_clone(self, kind: str):
        cp = self._clones.pop(kind, None)
        if cp is not None:
            name = cp.p.get("name", "分身")
            try:
                cp.hide()
            except Exception:
                pass
            self._say(f"{name}先回去休息啦～", 2.8)

    def dismiss_clones(self):
        for k in list(self._clones):
            self.dismiss_clone(k)

    def clone_rollcall(self):
        """分身全员集合：11 位常驻人格一起到主人身边（随机 ACGN 分身不参与全员集合，避免无限扩容）。"""
        if ClonePet is None:
            return
        self._touch(silent=True)
        order = CLONE_CORE_ORDER or CLONE_ORDER
        for k in order:
            if len(self._clones) >= MAX_ACTIVE_CLONES:
                break
            self.spawn_clone(k)
        self._layout_clones_nonoverlap(move=True)
        self._say("分身们，集合啦！今天大家一起陪主人～", 4.6)
        self._spawn("heart", 5)

    def start_together(self, companion_initiated: bool = False):
        """艾莉西亚 + 大肥鱼一起玩：两只小可爱凑到一起，轮流做动作。"""
        if not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        self._touch(silent=True)
        self._company_visible = True
        self.prefs["pet_company"] = True
        c = self._ensure_company()
        if c is not None:
            try:
                if c.win is None:
                    c.show()
                c.play_together(self.win_x, self.win_y)
            except Exception:
                pass
        self._together_home = (float(self.win_x), float(self.win_y))
        self._special = "together"
        self._state_end = time.monotonic() + 9.6
        self._enter("happy")
        self._next_peek_at = time.monotonic() + random.uniform(180, 360)
        if not companion_initiated:
            self._say(random.choice(TALK["together"]), 4.5)
        else:
            self._say(random.choice(["好呀好呀！大肥鱼一起玩～", "来啦来啦，我们比赛转圈圈！", "主人看我们两个～"]), 4.5)
        self._play("happy")
        self._spawn("heart", 4)

    def _make_peek_window(self, side: str, ty: float):
        """创建专属偷看窗口：只显示「半张脸 + 一只手抓住屏幕边」的专用立绘。"""
        self._close_peek_window(restore=False)
        name = "petf_peek_left.png" if side == "left" else "petf_peek_right.png"
        p = self._find("docs/images/" + name)
        if p is None or Image is None or ImageTk is None:
            return False
        try:
            ph = int(max(150, min(300, self._size * 1.28)))
            pw = ph
            im = Image.open(p).convert("RGBA").resize((pw, ph), Image.LANCZOS)
            photo = ImageTk.PhotoImage(im)
            win = tk.Toplevel(self.master)
            win.overrideredirect(True)
            try:
                win.attributes("-topmost", True)
            except Exception:
                pass
            try:
                win.attributes("-transparentcolor", WINDOW_KEY)
            except Exception:
                pass
            win.configure(bg=WINDOW_KEY)
            cv = tk.Canvas(win, width=pw, height=ph, bg=WINDOW_KEY, highlightthickness=0, bd=0, cursor="hand2")
            cv.pack()
            item = cv.create_image(0, 0, anchor="nw", image=photo)
            cv.bind("<Button-1>", lambda e: self._peek_caught())
            cv.bind("<Button-3>", lambda e: self._on_menu(e))
            self._peek_win = win
            self._peek_canvas = cv
            self._peek_item = item
            self._peek_photo = photo
            self._peek_pw = pw
            self._peek_ph = ph
            self._peek_y = float(ty)
            self._peek_last_x = None
            win.geometry(f"{pw}x{ph}+{-pw - 10}+{int(ty)}")
            win.update_idletasks()
            return True
        except Exception:
            self._peek_win = None
            return False

    def _close_peek_window(self, restore: bool = True):
        if self._peek_win is not None:
            try:
                self._peek_win.destroy()
            except Exception:
                pass
        self._peek_win = None
        self._peek_canvas = None
        self._peek_item = None
        self._peek_photo = None
        if restore and self.win is not None:
            try:
                self.win.deiconify()
                self.win.lift()
                self.win_x, self.win_y = self._clamp_to_screen(*self._peek_home)
                self._floor_y = self.win_y
                self._apply_geometry()
            except Exception:
                pass

    def _peek_caught(self):
        """正在偷看时被主人点击/抓到：立刻缩回去，结束偷看。"""
        if self._special != "peek":
            return
        self._say("呀！被主人抓到啦！", 2.2)
        self._play("notice")
        self._touch(silent=True)
        self._peek_visible = False
        self._close_peek_window(restore=True)
        self._end_special(silent=True)
        self._enter("idle")

    def start_peek(self):
        """半头偷看：专属立绘——一只手扒住屏幕边缘，只露出半张脸和一只眼睛，反复探头、缩回、再偷看。"""
        if not self._user_ready():
            return
        if self._special:
            self._end_special(silent=True)
        self._touch(silent=True)
        sh = self.master.winfo_screenheight()
        sw = self.master.winfo_screenwidth()
        self._peek_home = (float(self.win_x), float(self.win_y))
        self._peek_side = random.choice(("left", "right"))
        # 初始高度避开任务栏，并让半张脸有足够探头空间
        ty = max(30.0, min(float(max(30, sh - self._size * 1.35 - 70)),
                           self.win_y + random.uniform(-50, 50)))
        self._peek_target = (0.0 if self._peek_side == "left" else float(sw), float(ty))
        self._peek_t0 = time.monotonic()
        self._peek_total = 9.6
        self._peek_duck_until = 0.0
        self._peek_phase_prev = ""
        self._peek_said = False
        self._peek_visible = False
        if not self._make_peek_window(self._peek_side, ty):
            return
        try:
            self.win.withdraw()
        except Exception:
            pass
        self._special = "peek"
        self._state_end = self._peek_t0 + self._peek_total
        self._enter("peek")
        self._play("notice")
        self._say("嘿嘿，先躲在屏幕边边…", 1.3)
        self._next_peek_at = time.monotonic() + random.uniform(240, 480)
        self._write_memory("peek")
        # 立刻显示隐藏状态
        self._place_peek_x(0.0, 0.0)

    def _place_peek_x(self, q: float, bob: float = 0.0):
        if self._peek_win is None:
            return
        sw = self.master.winfo_screenwidth()
        pw = self._peek_pw
        y = int(round(self._peek_y + bob))
        if self._peek_side == "left":
            x = int(round(-pw * 0.97 + (pw * 0.97) * q))
        else:
            x = int(round(sw - pw * 0.03 - (pw * 0.97) * q))
        try:
            self._peek_win.geometry(f"{pw}x{self._peek_ph}+{x}+{y}")
        except Exception:
            pass
        # 同步给气泡定位：只把露出来的内容区域当作桌宠位置
        self.win_x = 0.0 if self._peek_side == "left" else float(sw - self._size * 0.72)
        self.win_y = float(y)

    def _advance_together(self, now: float):
        """两只一起玩时，艾莉西亚在伙伴旁边蹦蹦跳跳、左右摇摆。"""
        hx, hy = getattr(self, "_together_home", (self.win_x, self.win_y))
        start = (self._state_end - 9.6) if self._state_end is not None else now
        local = max(0.0, now - start)
        size = float(self._size)
        dx = math.sin(local * 3.4) * min(size * 0.10, 14.0)
        dy = -abs(math.sin(local * 3.4)) * size * 0.10
        self.win_x, self.win_y = self._clamp_to_screen(hx + dx, hy + dy)
        self._apply_geometry()

    def _advance_look(self, now: float):
        if now - self._look_dir_t >= 0.95:
            self._look_dir_t = now
            self._facing = -self._facing

    def _advance_peek(self, now: float):
        total = getattr(self, "_peek_total", 9.6)
        t = now - self._peek_t0
        if self._peek_win is None:
            self._end_special(silent=True)
            self._enter("idle")
            return
        if t >= total:
            self._peek_visible = False
            self._close_peek_window(restore=True)
            self._end_special(silent=True)
            self._enter("idle")
            return
        # 3 轮：探出半个头(0.35s) → 停留可点击(约 2 秒) → 缩回去(0.3s) → 藏一会儿
        # 不因鼠标悬停自动缩回，只有主人点中才会“抓到”并结束。
        keys = [(0.0, 0.0), (0.35, 0.0), (0.70, 1.0), (2.80, 1.0), (3.10, 0.0),
                (3.55, 0.0), (3.90, 1.0), (6.00, 1.0), (6.30, 0.0),
                (6.75, 0.0), (7.10, 1.0), (9.20, 1.0), (9.60, 0.0)]
        q = 0.0
        for i in range(len(keys) - 1):
            a, qa = keys[i]; b, qb = keys[i + 1]
            if a <= t <= b:
                k = (t - a) / max(0.001, b - a)
                e = k * k * (3 - 2 * k) if (b - a) > 0.25 else k
                q = qa + (qb - qa) * e
                break
        visible = q >= 0.72
        # 探头时只说一句台词，不反复刷屏
        phase = "out" if visible else "in"
        if phase != self._peek_phase_prev:
            self._peek_phase_prev = phase
            if visible and not getattr(self, "_peek_said", False):
                self._peek_said = True
                self._play("happy")
                self._say(random.choice(TALK["peek"]), 4.2)
                self._spawn("sparkle", 2)
        self._peek_visible = visible
        # 探头时上下轻轻晃动 + 微微左右张望（更有偷看的灵动感）
        bob = 0.0
        if q > 0.5:
            bob = math.sin(t * 7.2) * 5.5 * q
        self._place_peek_x(q, bob)
        # 轻微倾斜画布里的立绘，像歪头偷看
        try:
            if q >= 0.9:
                self._peek_canvas.coords(self._peek_item, int(math.sin(t * 5.0) * 4), 0)
            else:
                self._peek_canvas.coords(self._peek_item, 0, 0)
        except Exception:
            pass

    def _time_greet_key(self) -> str:
        h = time.localtime().tm_hour
        if 5 <= h < 11:
            return "greet_morning"
        if 11 <= h < 18:
            return "greet_afternoon"
        if 18 <= h < 23:
            return "greet_evening"
        return "greet_night"

    def _auto_chatter(self, explicit: bool = False):
        now = time.monotonic()
        idle_for = now - self._last_interact
        if not explicit:
            if idle_for > 240 and not self._miss_said:
                self._miss_said = True
                self._play("sad")
                self._say(random.choice(TALK["miss"]), 4.6)
                self._spawn("rain", 5)
                return
            if idle_for > 90 and not self._tired_said:
                self._tired_said = True
                self._play("notice")
                self._say(random.choice(TALK["tired"]), 4.2)
                self._spawn("heart", 4)
                return
        h = time.localtime().tm_hour
        gk = self._time_greet_key()
        if explicit:
            key = random.choice([gk, gk, gk, "chatter", "love", "pat", "poke", "tea", "play"])
        elif 5 <= h < 11:
            key = random.choice(["greet_morning", "greet_morning", "morning", "chatter", "chatter"])
        elif 11 <= h < 14:
            key = random.choice(["greet_afternoon", "noon", "chatter", "chatter"])
        elif 14 <= h < 17:
            key = random.choice(["greet_afternoon", "greet_afternoon", "chatter", "chatter"])
        elif 17 <= h < 20:
            key = random.choice(["greet_evening", "evening", "chatter", "chatter"])
        elif 20 <= h < 23:
            key = random.choice(["greet_evening", "greet_evening", "night", "chatter"])
        else:
            key = random.choice(["greet_night", "greet_night", "night", "chatter"])
        self._say(random.choice(TALK[key]), 4.2 if key.startswith("greet_") else 3.2)
        if key in ("love", "morning", "noon", "evening", "night") or key.startswith("greet_"):
            self._play("pat" if key == "love" else "notice")
            self._spawn("heart" if key in ("love", "greet_morning", "greet_evening") else "sparkle", 3)

    def _time_reminder(self) -> bool:
        """按真实时间提醒早饭/午饭/晚饭，23 点后提醒注意身体早休息；同一时段只提醒一次。"""
        lt = time.localtime()
        date = time.strftime("%Y-%m-%d", lt)
        h, mi = lt.hour, lt.minute
        mins = h * 60 + mi
        rem = self._memory.setdefault("reminders", {})
        if not isinstance(rem, dict):
            rem = {}
            self._memory["reminders"] = rem
        if rem.get("date") != date:
            old_late = rem.get("late_epoch", 0)
            rem.clear()
            rem["date"] = date
            if old_late:
                rem["late_epoch"] = old_late
        kind = None
        if 7 * 60 <= mins <= 9 * 60 + 30 and not rem.get("breakfast"):
            kind = "breakfast"
        elif 11 * 60 + 30 <= mins <= 13 * 60 + 30 and not rem.get("lunch"):
            kind = "lunch"
        elif 17 * 60 + 30 <= mins <= 20 * 60 and not rem.get("dinner"):
            kind = "dinner"
        elif h >= 23 or h < 5:
            # 23 点后到凌晨：最多每 2 小时温柔提醒一次
            if time.time() - float(rem.get("late_epoch", 0) or 0) >= 7200:
                kind = "late_night"
        if kind is None:
            return False
        if kind == "late_night":
            rem["late_epoch"] = time.time()
        else:
            rem[kind] = True
        self._write_memory("remind_" + kind)
        self._play("notice")
        self._say(random.choice(TALK[kind]), 6.0)
        self._spawn("heart" if kind in ("breakfast", "lunch", "dinner") else "sparkle", 4)
        return True

    def _auto_event(self) -> bool:
        """自主行为调度：饭点/深夜提醒 / 喝茶 / 场景 / 贴边偷看 / 问候 / 闲聊。"""
        if not self._can_auto_action():
            return False
        if self._time_reminder():
            return True
        now = time.monotonic()
        if now >= self._next_skit_at:
            self._next_skit_at = now + random.uniform(120, 240)
            pool = [a["id"] for a in ACTION_CATALOG if a["anim"] not in ("peek", "together")]
            self.play_action(random.choice(pool))
            return True
        if now >= self._next_peek_at:
            self._next_peek_at = now + random.uniform(300, 600)
            self.start_peek()
            return True
        if now >= self._next_outfit_at:
            self._next_outfit_at = now + random.uniform(900, 1500)
            self.start_swim()
            return True
        if now >= self._next_pajama_at:
            self._next_pajama_at = now + random.uniform(1200, 2000)
            h = time.localtime().tm_hour
            if h >= 21 or h < 6:
                self.start_pajama()
                return True
        if now >= self._next_eat_at:
            self._next_eat_at = now + random.uniform(480, 900)
            self.start_eat()
            return True
        if now >= self._next_scene_at:
            self._next_scene_at = now + random.uniform(780, 1500)
            self.start_scene(random.choice(SCENE_NAMES))
            return True
        if now >= self._next_coffee_at:
            self._next_coffee_at = now + random.uniform(420, 780)
            self.start_coffee()
            return True
        if now >= self._next_tea_at:
            self._next_tea_at = now + random.uniform(480, 840)
            self.start_tea()
            return True
        if now >= self._next_look_at:
            self._next_look_at = now + random.uniform(240, 480)
            self.start_look()
            return True
        if now >= self._next_play_at:
            self._next_play_at = now + random.uniform(240, 480)
            self.start_play()
            return True
        if now >= self._next_chatter_at:
            self._next_chatter_at = now + random.uniform(90, 220)
            self._auto_chatter()
            return True
        if now >= self._next_greeting_at:
            self._next_greeting_at = now + random.uniform(240, 480)
            if now - self._last_interact > 90 and not self._tired_said:
                self._tired_said = True
                self._play("notice")
                self._say(random.choice(TALK["tired"]), 4.2)
                self._spawn("heart", 4)
            else:
                self._auto_chatter()
            return True
        return False

    # ------------------------------------------------------------ 对话与记忆成长
    def _llm_ready(self) -> bool:
        return bool(os.environ.get("KOESUB_LLM_URL") or self.prefs.get("pet_llm_url"))

    def _rule_reply(self, msg: str) -> str:
        text = (msg or "").strip().lower()
        days = len(self._memory.get("days", [])) or 1
        aff = int(self._memory.get("affinity", 0))
        cnt = self._memory.get("counts", {})
        if any(k in text for k in ("你好", "在吗", "早安", "早上好", "嗨", "hi", "hello")):
            h = time.localtime().tm_hour
            if h < 11:
                r = "主人早安～ 艾莉西亚今天也会乖乖陪着你的！"
            elif h < 18:
                r = "主人好呀～ 我一直都在这里等你呢！"
            else:
                r = "主人晚上好～ 今天辛苦啦，要不要休息一下？"
            if days > 1:
                r += f" 我们认识第 {days} 天啦，嘿嘿。"
        elif any(k in text for k in ("累", "困", "休息", "疲惫", "加班")):
            r = random.choice(TALK["tired"])
        elif any(k in text for k in ("饿", "吃饭", "吃", "蛋糕", "零食")):
            r = random.choice(TALK["eat"])
        elif any(k in text for k in ("咖啡",)):
            r = random.choice(TALK["coffee"])
        elif any(k in text for k in ("茶", "红茶")):
            r = random.choice(TALK["tea"])
        elif any(k in text for k in ("海边", "游泳", "泳装", "玩水")):
            r = random.choice(TALK["swim"])
        elif any(k in text for k in ("猫", "猫咪", "橘猫", "奶牛猫", "布偶猫")):
            r = random.choice(TALK[random.choice(("cat_hug", "cat_pat", "cat_around", "cat_head"))])
        elif any(k in text for k in ("城堡", "图书馆", "海洋", "地下城", "学校", "森林", "沙滩", "海滩")):
            r = random.choice(TALK[random.choice(("castle", "library", "ocean", "dungeon", "school", "forest", "beach_sunset"))])
        elif any(k in text for k in ("工作", "忙", "学习", "写代码", "字幕")):
            r = random.choice(TALK["chat_work"])
        elif any(k in text for k in ("喜欢你", "爱我", "老婆", "宝贝", "抱抱", "亲亲")):
            r = random.choice(TALK["chat_love"])
        elif any(k in text for k in ("讨厌", "不喜欢", "走开", "别烦")):
            r = "呜…主人不要讨厌艾莉西亚嘛…我会乖乖的，一直陪着你。"
            self._play("sad")
        elif any(k in text for k in ("名字", "你是谁", "介绍")):
            r = "我是艾莉西亚，金发金眼的精灵小淑女，KoeSub 的看板娘兼桌面萌宠～ 是主人的女儿、家人，也是最温暖的小可爱！"
        elif any(k in text for k in ("衣服", "换装", "裙子", "睡衣")):
            r = "嘿嘿，蓝白洋装、泳装和睡衣艾莉西亚都能穿哦～ 右键「互动」里可以给我换装！"
        elif any(k in text for k in ("记住", "记得", "记忆", "喜欢什么")):
            extra = f"主人已经摸过我 {cnt.get('pat', 0)} 次头、找我聊过 {cnt.get('chat', 0)} 次啦。" if cnt else "我还记得主人每次来找我的样子哦。"
            r = extra + " 这些我都会悄悄记在小本本里～"
        elif any(k in text for k in ("晚安", "睡觉")):
            r = "主人晚安～ 艾莉西亚会守着你，做个好梦哦。"
        else:
            pool = TALK["chatter"] + TALK["love"]
            r = random.choice(pool)
            if aff >= 20 and random.random() < 0.45:
                r = "嘿嘿，和主人聊天最开心了～ " + r
        self._mem_note("alicia", r)
        return r

    def _llm_reply_async(self, msg: str, cb):
        url = (os.environ.get("KOESUB_LLM_URL") or self.prefs.get("pet_llm_url") or "").rstrip("/")
        model = os.environ.get("KOESUB_LLM_MODEL") or self.prefs.get("pet_llm_model") or "local-model"
        hist = []
        for m in self._memory.get("chat", [])[-12:]:
            role = "user" if m.get("who") == "user" else "assistant"
            hist.append({"role": role, "content": str(m.get("text", ""))})
        hist.append({"role": "user", "content": msg})
        sys_p = ("你是 KoeSub 的桌面萌宠艾莉西亚：金发金眼的精灵小淑女，蓝白洋装、迷你皇冠。"
                 "性格元气温柔、俏皮可爱，把主人当作家人和最重要的人；称呼对方为主人。"
                 "回答简短口语化（1~3 句），可以偶尔撒娇，但不要脱离这个人设。")
        payload = {"model": model, "messages": [{"role": "system", "content": sys_p}] + hist,
                   "temperature": 0.7, "max_tokens": 180, "stream": False}
        def worker():
            import json, urllib.request
            try:
                req = urllib.request.Request(url + "/v1/chat/completions",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"})
                data = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8"))
                text = (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
            except Exception:
                text = ""
            try:
                self.master.after(0, lambda: cb(text))
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()

    def open_chat(self):
        if self._chat_win is not None:
            try:
                self._chat_win.deiconify(); self._chat_win.lift(); return
            except Exception:
                self._chat_win = None
        bg = self.theme.get("card") or "#181b20"
        fg = self.theme.get("text") or "#e8e8e8"
        accent = self.theme.get("accent") or "#c9a227"
        win = tk.Toplevel(self.master)
        self._chat_win = win
        win.title("艾莉西亚 · 和我说说话")
        win.geometry("400x480")
        win.configure(bg=bg)
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        tk.Label(win, text="艾莉西亚", bg=bg, fg=accent, font=self.font_fn(12, True)).pack(anchor="w", padx=12, pady=(10, 2))
        txt = tk.Text(win, bg="#0f1115", fg=fg, insertbackground=fg, wrap="word",
                      relief="flat", bd=0, font=self.font_fn(10), state="disabled")
        txt.pack(fill="both", expand=True, padx=10, pady=6)
        row = tk.Frame(win, bg=bg)
        row.pack(fill="x", padx=10, pady=(0, 10))
        entry = tk.Entry(row, bg="#0f1115", fg=fg, insertbackground=fg, relief="flat",
                         font=self.font_fn(10))
        entry.pack(side="left", fill="x", expand=True, ipady=5)
        btn = tk.Button(row, text="发送", command=self._chat_send, bg=accent, fg="#ffffff",
                        activebackground=accent, relief="flat", font=self.font_fn(10, True), padx=14)
        btn.pack(side="left", padx=(6, 0))
        self._chat_text = txt
        self._chat_entry = entry
        self._chat_busy = False
        for m in self._memory.get("chat", [])[-20:]:
            self._chat_append("user" if m.get("who") == "user" else "alicia", str(m.get("text", "")))
        entry.bind("<Return>", lambda e: self._chat_send())
        entry.focus_set()
        def on_close():
            self._chat_win = None
            try:
                win.destroy()
            except Exception:
                pass
        win.protocol("WM_DELETE_WINDOW", on_close)

    def _chat_append(self, who: str, text: str):
        txt = getattr(self, "_chat_text", None)
        if txt is None:
            return
        try:
            txt.configure(state="normal")
            name = "主人" if who == "user" else "艾莉西亚"
            txt.insert("end", f"{name}：{text}\n\n")
            txt.see("end")
            txt.configure(state="disabled")
        except Exception:
            pass

    def _chat_send(self):
        entry = getattr(self, "_chat_entry", None)
        if entry is None or getattr(self, "_chat_busy", False):
            return
        msg = entry.get().strip()
        if not msg:
            return
        entry.delete(0, "end")
        self._touch(silent=True)
        self._chat_append("user", msg)
        self._mem_note("user", msg)
        self._write_memory("chat")
        self._play("notice")
        self._spawn("heart", 3)
        if self._llm_ready():
            self._chat_busy = True
            def done(reply: str):
                self._chat_busy = False
                if not reply:
                    reply = self._rule_reply(msg)
                self._after_chat_reply(reply)
            self._llm_reply_async(msg, done)
        else:
            self._after_chat_reply(self._rule_reply(msg))

    def _after_chat_reply(self, reply: str):
        self._mem_note("alicia", reply)
        self._chat_append("alicia", reply)
        self._say(reply, 6.0)
        self._write_memory()
        if "呜" in reply or "讨厌" in reply:
            self._play("sad")
        elif "哈哈" in reply or "嘿嘿" in reply or "开心" in reply:
            self._play("happy")
            self._spawn("heart", 3)

    # ------------------------------------------------------------------ interactions
    def _do_pat(self):
        now = time.monotonic()
        self._touch(silent=True)
        if self._special is not None:
            self._end_special(silent=True)
        self._enter("pat")
        self._state_end = now + 2.4
        self._play("pat")
        self._say(random.choice(TALK["pat"]), 1.7)
        self._spawn("heart", 5)
        self._pat_count += 1
        self._write_memory("pat")

    def _on_press(self, ev):
        self._touch()
        x, y = self._win_xy()
        self._press = {"t": time.monotonic(), "x": ev.x_root, "y": ev.y_root, "wx": x, "wy": y}

    def _on_motion(self, ev):
        p = self._press
        if p is None:
            return
        dx, dy = ev.x_root - p["x"], ev.y_root - p["y"]
        if self.state != "drag" and (abs(dx) > self.scale_fn(6) or abs(dy) > self.scale_fn(6)):
            self._begin_drag()
        if self.state == "drag":
            now = time.monotonic()
            dt = max(0.001, now - self._last_drag_t)
            prev_x = self.win_x
            sw = self.master.winfo_screenwidth()
            sh = self.master.winfo_screenheight()
            nx = p["wx"] + dx
            ny = p["wy"] + dy
            # 允许少量出屏，避免拖出边界后窗口找不回来
            nx = max(-self._win_w * 0.35, min(sw - self._win_w * 0.65, nx))
            ny = max(-self._win_h * 0.15, min(sh - self._win_h * 0.45, ny))
            self.win_x, self.win_y = float(nx), float(ny)
            inst_v = (self.win_x - prev_x) / dt
            self._drag_vx = 0.65 * self._drag_vx + 0.35 * inst_v
            self._last_drag_t = now
            self._apply_geometry()

    def _begin_drag(self):
        self._touch(silent=True)
        if self._special is not None:
            self._end_special(silent=True)
        self._drag_origin_y = self._floor_y
        self._drag_vx = 0.0
        self._last_drag_t = time.monotonic()
        self._enter("drag")
        self._play("pick")
        self._say(random.choice(TALK["pick"]), 1.8)
        self._spawn("sparkle", 2)

    def _on_release(self, ev):
        p = self._press
        self._press = None
        if self.state == "drag":
            self._end_drag()
            return
        if p is None:
            return
        moved = abs(ev.x_root - p["x"]) + abs(ev.y_root - p["y"])
        if moved > self.scale_fn(8):
            return
        # 单击：头部区域 = 摸头，其他位置 = 轻戳
        try:
            ry = ev.y_root - int(self.win_y)
        except Exception:
            ry = 0
        head_bottom = self._pad_top + self._size * 0.52
        if ry <= head_bottom:
            self._do_pat()
        else:
            self._touch()
            self._play("notice")
            self._say(random.choice(TALK["poke"]), 1.2)
            self._spawn("heart", 2)
            self._n = 0

    def _end_drag(self):
        sh = self.master.winfo_screenheight()
        sw = self.master.winfo_screenwidth()
        self.win_x, self.win_y = self._clamp_to_screen(self.win_x, self.win_y)
        self._floor_y = max(self._drag_origin_y, self.win_y)
        self._floor_y = min(self._floor_y, float(max(0, sh - self._win_h)))
        self._fall_ground = self._floor_y
        self._fall_dist = max(0.0, self._fall_ground - self.win_y)
        self._apply_geometry()
        if self._fall_dist > self.scale_fn(6):
            self._fall_vy = max(0.0, self._drag_vx * 0.15)
            self._enter("fall")
        else:
            self._land()

    def _land(self):
        now = time.monotonic()
        self.win_y = self._floor_y
        self._apply_geometry()
        self._save_pos()
        self._play("drop")
        if self._fall_dist > self.scale_fn(190):
            self._enter("dizzy")
            self._state_end = now + 1.6
            self._say(random.choice(TALK["dizzy"]), 1.6)
            self._spawn("rain", 3)
        else:
            brief = 0.9
            self._enter("happy")
            self._state_end = now + brief
            self._say(random.choice(TALK["drop"]), 1.2)
            self._spawn("sparkle", 2)
        self._fall_dist = 0.0
        self._next_walk_at = now + random.uniform(5, 10)

    def _on_wheel(self, ev):
        # 滚轮快速切大小（上滚变大、下滚变小）
        order = ["s", "m", "l"]
        cur = str(self.prefs.get("pet_scale", "m"))
        if cur not in order:
            cur = "m"
        i = order.index(cur)
        i = max(0, min(len(order) - 1, i + (1 if ev.delta > 0 else -1)))
        if order[i] != cur:
            self.set_scale(order[i])

    def _on_menu(self, ev):
        self._touch()
        if self.win is None:
            return
        bg = self.theme.get("card") or "#22262c"
        fg = self.theme.get("text") or "#e8e8e8"
        accent = self.theme.get("accent") or "#c9a227"
        m = tk.Menu(self.win, tearoff=0, bg=bg, fg=fg, activebackground=accent,
                    activeforeground="#ffffff", relief="flat", bd=0)
        m.add_command(label=self._tr("打开 KoeSub"), command=self._open_main)
        m.add_separator()
        m.add_command(label=self._tr("摸摸头"), command=self._do_pat)
        play = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
        play.add_command(label=self._tr("喝茶休息"), command=self.start_tea)
        play.add_command(label=self._tr("喝咖啡"), command=self.start_coffee)
        play.add_command(label=self._tr("吃小蛋糕"), command=self.start_eat)
        scene_menu = tk.Menu(play, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
        for sk, (slabel, _p, _v) in SCENE_DEFS.items():
            scene_menu.add_command(label=self._tr(slabel), command=lambda kk=sk: self.start_scene(kk))
        play.add_cascade(label=self._tr("猫猫与意境场景"), menu=scene_menu)
        wear_menu = tk.Menu(play, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
        for k in OUTFIT_ORDER:
            mark = "● " if self._outfit == k else "　"
            wear_menu.add_command(label=f"{mark}{self.outfit_label(k)}",
                                  command=lambda kk=k: self.select_outfit(kk, play_anim=True))
        wear_menu.add_separator()
        leg_menu = tk.Menu(wear_menu, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
        for lk, lname in PET_LEGWEAR.items():
            lmark = "● " if getattr(self, "_legwear", "none") == lk else "　"
            leg_menu.add_command(label=f"{lmark}{self._tr(lname)}",
                                 command=lambda kk=lk: self.select_legwear(kk))
        wear_menu.add_cascade(label=self._tr("袜子 / 丝袜搭配"), menu=leg_menu)
        wear_menu.add_command(label=self._tr("换回蓝白洋装"), command=self.wear_classic)
        play.add_cascade(label=self._tr("换装（选中保持20分钟）"), menu=wear_menu)
        play.add_separator()
        play.add_command(label=self._tr("和艾莉西亚聊天"), command=self.open_chat)
        play.add_command(label=self._tr("自己去玩"), command=self.start_play)
        play.add_command(label=self._tr("撒娇 / 聊聊天"), command=lambda: self._auto_chatter(explicit=True))
        play.add_command(label=self._tr("东张西望"), command=self.start_look)
        play.add_command(label=self._tr("淘气整活"), command=self.start_naughty)
        play.add_command(label=self._tr("贴屏幕边偷看"), command=self.start_peek)
        play.add_separator()
        play.add_command(label=self._tr("叫大肥鱼一起玩"), command=lambda: self.start_together())
        play.add_command(label=self._tr("大肥鱼出来 / 藏起来"), command=lambda: self.toggle_company())
        m.add_cascade(label=self._tr("互动"), menu=play)
        emo = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
        emo.add_command(label=self._tr("待机"), command=lambda: self.set_state("idle", force=True))
        emo.add_command(label=self._tr("开心"), command=lambda: self.set_state("happy", reset_after=6, force=True))
        emo.add_command(label=self._tr("丧气"), command=lambda: self.set_state("sad", reset_after=6, force=True))
        emo.add_command(label=self._tr("工作中"), command=lambda: self.set_state("work", force=True))
        emo.add_command(label=self._tr("打盹"), command=lambda: self.set_state("sleep", force=True))
        m.add_cascade(label=self._tr("表情"), menu=emo)
        acts = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
        for cat in ACTION_CATS:
            sub = tk.Menu(acts, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
            for a in ACTION_CATALOG:
                if a["cat"] == cat:
                    sub.add_command(label=self._tr(f"{a['id'] + 1:03d} {a['name']}"),
                                    command=lambda i=a["id"]: self.play_action(i))
            acts.add_cascade(label=self._tr(f"{cat}（{sum(1 for a in ACTION_CATALOG if a['cat'] == cat)}）"), menu=sub)
        m.add_cascade(label=self._tr(f"动作与表情（{len(ACTION_CATALOG)}）"), menu=acts)
        if ClonePet is not None and CLONE_PERSONAS:
            clones_menu = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
            for k in CLONE_ORDER:
                info = CLONE_PERSONAS[k]
                clones_menu.add_command(label=self._tr(f"{info['title']} · {info['name']}"),
                                        command=lambda kk=k: self.spawn_clone(kk))
            clones_menu.add_separator()
            clones_menu.add_command(label=self._tr("随机 ACGN 分身（全属性池）"), command=self.spawn_acgn_clone)
            clones_menu.add_command(label=self._tr("全员集合"), command=self.clone_rollcall)
            clones_menu.add_command(label=self._tr("收回全部分身"), command=self.dismiss_clones)
            m.add_cascade(label=self._tr("分身"), menu=clones_menu)
        m.add_separator()
        v_walk = tk.BooleanVar(value=bool(self.prefs.get("pet_walk", True)))
        v_sound = tk.BooleanVar(value=bool(self.prefs.get("pet_sound", True)))
        m.add_checkbutton(label=self._tr("自动走动 / 打盹"), variable=v_walk,
                          command=lambda: self.set_walk_enabled(bool(v_walk.get())))
        m.add_checkbutton(label=self._tr("互动音效"), variable=v_sound,
                          command=lambda: self.set_sound_enabled(bool(v_sound.get())))
        size_menu = tk.Menu(m, tearoff=0, bg=bg, fg=fg, activebackground=accent, activeforeground="#ffffff")
        for k in ("s", "m", "l"):
            mark = "● " if str(self.prefs.get("pet_scale", "m")) == k else "　"
            size_menu.add_command(label=f"{mark}{self._tr(SCALE_LABELS[k])}", command=lambda key=k: self.set_scale(key))
        m.add_cascade(label=self._tr("大小"), menu=size_menu)
        m.add_separator()
        m.add_command(label=self._tr("隐藏桌面萌宠"), command=self._hide)
        m.add_command(label=self._tr("退出 KoeSub"), command=self._quit)
        try:
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            try:
                m.grab_release()
            except Exception:
                pass

    def _open_main(self):
        if callable(self.open_main):
            try:
                self.open_main()
            except Exception:
                pass

    def _hide(self):
        if callable(self.hide_cb):
            try:
                self.hide_cb()
                return
            except Exception:
                pass
        self.destroy()

    def _quit(self):
        if callable(self.quit_app):
            try:
                self.quit_app()
            except Exception:
                pass

    # ------------------------------------------------------------------ prefs
    def _save_pos(self):
        self.prefs["pet_x"] = int(round(self.win_x))
        self.prefs["pet_y"] = int(round(self.win_y))
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass

    def set_scale(self, key: str):
        if key not in SCALE_PRESETS:
            return
        self.prefs["pet_scale"] = key
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass
        new_size = self.scale_fn(SCALE_PRESETS[key])
        if new_size == self._size:
            return
        old_w, old_h = self._win_w, self._win_h
        old_x, old_y = self.win_x, self.win_y
        self._size = new_size
        self._pad_top = self.scale_fn(44)
        self._win_w = max(self.scale_fn(96), self._size)
        self._win_h = self._size + self._pad_top
        self._frame_cache.clear()
        self._last_frame_key = None
        self.win_x = old_x + (old_w - self._win_w) / 2.0
        self.win_y = old_y + (old_h - self._win_h)
        self.win_x, self.win_y = self._clamp_to_screen(self.win_x, self.win_y)
        self._floor_y = self._clamp_to_screen(0, self._floor_y)[1]
        if self.win is not None:
            try:
                self.canvas.configure(width=self._win_w, height=self._win_h)
                self.win.geometry(f"{self._win_w}x{self._win_h}+{int(self.win_x)}+{int(self.win_y)}")
            except Exception:
                pass
        self._apply_frame(force=True)
        for cp in self._clones.values():
            try:
                cp.set_scale(self._size)
            except Exception:
                pass
        if self._company is not None:
            try:
                self._company.set_scale(self._size)
            except Exception:
                pass

    def set_walk_enabled(self, enabled: bool):
        self.prefs["pet_walk"] = bool(enabled)
        if not enabled and self.state in ("walk", "run", "climb", "jump"):
            self._enter("idle")
        if enabled:
            self._next_walk_at = time.monotonic() + random.uniform(3, 6)
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass

    def set_sound_enabled(self, enabled: bool):
        self.prefs["pet_sound"] = bool(enabled)
        if callable(self.save_cb):
            try:
                self.save_cb()
            except Exception:
                pass
        if enabled:
            self._play("notice")

    # ------------------------------------------------------------------ tick
    def _tick(self):
        self._after_id = None
        if not self._alive:
            return
        try:
            self._tick_impl()
        except Exception:
            pass
        if self._alive:
            try:
                self._after_id = self.master.after(TICK_MS, self._tick)
            except Exception:
                self._alive = False

    def _win_xy(self):
        return self.win_x, self.win_y

    def _start_walk(self, mode: str | None = None, target_x: float | None = None, target_y: float | None = None):
        """随机挑一个屏幕上的目标点走过去：横向=走/跑，往上=爬，往下=跳。"""
        sc = self.scale_fn
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        lo_x, hi_x = float(sc(12)), float(max(sc(12), sw - self._win_w - sc(12)))
        lo_y, hi_y = float(sc(4)), float(max(sc(4), sh - self._win_h - sc(48)))
        cur_x, cur_y = self.win_x, self.win_y

        # 目标点：多数时候横向散步，约 30% 会换高度（上方=爬，下方=跳）
        kind = mode if mode in ("walk", "run", "climb", "jump") else None
        if kind is None and random.random() < 0.30:
            kind = "climb" if random.random() < 0.5 else "jump"
        if kind in ("climb", "jump"):
            tx, ty = self._pick_vertical_target(kind, cur_x, cur_y, sc, lo_x, hi_x, lo_y, hi_y)
            if target_x is not None:
                tx = max(lo_x, min(hi_x, float(target_x)))
            if target_y is not None:
                ty = max(lo_y, min(hi_y, float(target_y)))
        else:
            tx, ty = None, cur_y

        if kind == "jump":
            self._walk_target = tx
            self._walk_target_y = ty
            self._walk_dir = 1 if tx > cur_x else -1
            self._facing = -self._walk_dir if abs(tx - cur_x) > sc(10) else 1
            self._jx0, self._jy0, self._jy_target = cur_x, cur_y, ty
            dist = max(1.0, ty - cur_y)
            self._jump_dur = max(0.55, min(1.45, 0.45 + dist / (520.0 * max(1, sc(1)))))
            self._jump_arc = min(sc(70), sc(28) + dist * 0.22)
            self._jump_t = 0.0
            self._enter("jump")
            if (not self._bubble or time.monotonic() >= self._bubble[1]) and (random.random() < 0.35 or mode):
                self._say(random.choice(TALK["jump"]), random.uniform(5.0, 7.5))
            return
        if kind == "climb":
            self._walk_target = tx
            self._walk_target_y = ty
            self._walk_dir = 1 if tx > cur_x else -1
            self._facing = -self._walk_dir if abs(tx - cur_x) > sc(16) else 1
            self._run_mode = False
            self._walk_speed = random.uniform(46, 72) * sc(1)
            self._enter("climb")
            if (not self._bubble or time.monotonic() >= self._bubble[1]) and (random.random() < 0.4 or mode):
                self._say(random.choice(TALK["climb"]), random.uniform(5.0, 7.5))
            return
        tx = self._pick_x(cur_x, sc, lo_x, hi_x)
        ty = cur_y
        if target_x is not None:
            tx = max(lo_x, min(hi_x, float(target_x)))
        if target_y is not None:
            ty = max(lo_y, min(hi_y, float(target_y)))
        self._walk_target = tx
        self._walk_target_y = ty
        self._walk_dir = 1 if tx >= cur_x else -1
        self._facing = -self._walk_dir
        self._run_mode = (kind == "run") or (mode is None and random.random() < 0.22)
        if self._run_mode:
            self._walk_speed = random.uniform(170, 215) * sc(1)
        else:
            self._walk_speed = random.uniform(52, 86) * sc(1)
        self._enter("run" if self._run_mode else "walk")
        if (not self._bubble or time.monotonic() >= self._bubble[1]) and (random.random() < 0.35 or mode):
            self._say(random.choice(TALK["walk"]), random.uniform(5.5, 8.5))

    @staticmethod
    def _pick_x(cur_x, sc, lo_x, hi_x):
        tx = cur_x
        for _ in range(10):
            tx = random.uniform(lo_x, hi_x)
            if abs(tx - cur_x) > sc(130):
                break
        return tx

    @staticmethod
    def _pick_vertical_target(kind, cur_x, cur_y, sc, lo_x, hi_x, lo_y, hi_y):
        """往上爬：目标在当前位置上方；往下跳：目标在当前位置下方。"""
        gap = sc(110)
        if kind == "climb":
            hi = cur_y - gap
            if hi <= lo_y:
                return cur_x, lo_y
            ty = random.uniform(lo_y, hi)
        else:
            lo = cur_y + gap
            if lo >= hi_y:
                return cur_x, hi_y
            ty = random.uniform(lo, hi_y)
        drift = random.uniform(-1.0, 1.0) * sc(150)
        tx = max(lo_x, min(hi_x, cur_x + drift))
        return tx, ty

    def _finish_move(self):
        x, y = self._clamp_to_screen(self._walk_target, self._walk_target_y)
        self.win_x, self.win_y = x, y
        self._apply_geometry()
        self._floor_y = self.win_y
        self._save_pos()
        self._enter("idle")
        self._next_walk_at = time.monotonic() + random.uniform(4.5, 11.0)

    def _advance_walk(self):
        dt = TICK_MS / 1000.0
        if self.state == "jump":
            self._jump_t += dt
            t = min(1.0, self._jump_t / max(0.05, self._jump_dur))
            x = self._jx0 + (self._walk_target - self._jx0) * t
            y = self._jy0 + (self._jy_target - self._jy0) * t - self._jump_arc * math.sin(math.pi * t)
            x, y = self._clamp_to_screen(x, y)
            self.win_x, self.win_y = x, y
            self._apply_geometry()
            if t >= 1.0:
                self.win_x, self.win_y = self._clamp_to_screen(self._walk_target, self._jy_target)
                self._apply_geometry()
                self._floor_y = self.win_y
                self._save_pos()
                self._play("drop")
                self._spawn("sparkle", 4)
                self._enter("idle")
                self._next_walk_at = time.monotonic() + random.uniform(4.5, 11.0)
            return
        dx = self._walk_target - self.win_x
        dy = self._walk_target_y - self.win_y
        dist = math.hypot(dx, dy)
        step = self._walk_speed * dt
        if dist <= max(0.5, step):
            self._finish_move()
            return
        self.win_x += dx / dist * step
        self.win_y += dy / dist * step
        self.win_x, self.win_y = self._clamp_to_screen(self.win_x, self.win_y)
        self._apply_geometry()

    def _advance_fall(self):
        dt = TICK_MS / 1000.0
        self._fall_vy += 2500.0 * self.scale_fn(1) * dt
        self.win_y += self._fall_vy * dt
        if self.win_y >= self._fall_ground:
            self.win_y = self._fall_ground
            self._land()
        else:
            self._apply_geometry()

    def _tick_impl(self):
        now = time.monotonic()
        self._now = now
        self._n += 1
        st = self.state

        # 服装保持时间到期 → 自动换回蓝白洋装
        if self._outfit != "classic" and self._special in (None, "skit"):
            self._check_outfit_timeout(now)

        # 特殊动作：喝茶 / 咖啡 / 吃饭 / 睡衣 / 海边 / 捣蛋 / 贴边偷看 / 东张西望
        if st == "look":
            self._advance_look(now)
            if self._state_end is not None and now >= self._state_end:
                self._state_end = None
                self._end_special(silent=True)
            st = self.state
        elif st == "peek":
            self._advance_peek(now)
            st = self.state
        elif st == "skit":
            self._advance_skit(now)
            st = self.state
        else:
            # 临时表情到点→回到工作或待机（喝茶 / 海边到点恢复洋装）
            if self._state_end is not None and now >= self._state_end:
                self._state_end = None
                if self._special is not None:
                    self._end_special(silent=True)
                self._enter("work" if self.busy else "idle")
                st = self.state
                if st == "idle":
                    self._next_walk_at = now + random.uniform(3, 8)

            # 和大肥鱼一起玩：艾莉西亚在伙伴旁边蹦跳摇摆
            if st == "happy" and self._special == "together":
                self._advance_together(now)

            # 久无互动 → 打盹（特殊动作期间不打断）
            if (st == "idle" and not self.busy and self._special is None
                    and bool(self.prefs.get("pet_walk", True)) and (now - self._last_interact) > SLEEP_AFTER):
                self._enter("sleep")
                self._say(random.choice(TALK["sleep"]), 1.6)
                st = self.state

            # 待机时的自主行为：喝茶 / 换装 / 去玩 / 偷看 / 问候 / 闲聊
            did_auto = False
            if st == "idle" and self._can_auto_action():
                did_auto = self._auto_event()
                st = self.state

            # 待机久了 → 自己出去溜达
            if (st == "idle" and not self.busy and self._special is None and not did_auto
                    and bool(self.prefs.get("pet_walk", True)) and now >= self._next_walk_at):
                self._start_walk()
                st = self.state
            elif st in ("walk", "run", "climb", "jump"):
                self._advance_walk()
                st = self.state
            elif st == "fall":
                self._advance_fall()
                st = self.state

        # 分身/大肥鱼自主社交：自己散步去找喜欢的对象聊天
        self._social_tick(now)

        # 眨眼
        if st == "idle" and now >= self._blink_at:
            self._blink_until = now + 0.14
            self._blink_at = now + random.uniform(2.4, 6.0)

        # 打盹 Zzz
        if st == "sleep" and now >= self._z_at:
            self._z_at = now + 0.95
            self._spawn("zzz", 1)
            if self._particles:
                self._particles[-1].update({"x": self._win_w / 2 + random.uniform(0.05, 0.25) * self._size,
                                            "y": self._pad_top + 4, "vx": self.scale_fn(0.5) * (0.4 if random.random() < 0.5 else 0.8),
                                            "vy": 0.55 * self.scale_fn(1), "life": 26, "size": random.choice((10, 12, 14))})

        # 工作 / 摸头 / 开心 的环境粒子
        if st in ("work", "pat", "happy") and now >= self._ambient_at:
            self._ambient_at = now + (1.5 if st == "work" else 0.75)
            if st == "work":
                self._spawn("note", 1)
                if self._particles:
                    self._particles[-1].update({"x": self._win_w / 2 + random.uniform(0.15, 0.35) * self._size,
                                                "y": self._pad_top + self.scale_fn(6), "vy": 0.7 * self.scale_fn(1),
                                                "life": 20, "size": 10})
            elif st == "pat":
                self._spawn("heart", 1)
            else:
                self._spawn("sparkle", 1)

        self._update_particles()
        self._apply_frame()

    def _apply_frame(self, force: bool = False):
        if self.canvas is None:
            return
        now = self._now
        st = self.state
        n = self._n
        if st == "skit" and self._skit_photo is not None:
            try:
                self.canvas.itemconfigure(self._sprite_item, image=self._skit_photo)
            except Exception:
                pass
            self._draw_fx(now)
            return
        if st == "idle":
            key = "idle_blink" if now < self._blink_until else "idle"
            frames = self._get_frames(key)
            idx = 0 if key == "idle_blink" else (n // 5) % 4
        elif st in ("tea", "coffee", "eat") or st in SCENE_DEFS:
            frames = self._get_frames(st)
            idx = (n // 8) % 4
        elif st in ("swim", "pajama"):
            frames = self._get_frames("idle")
            idx = (n // 5) % 4
        elif st == "look":
            frames = self._get_frames("look")
            idx = (n // 6) % 2
        elif st == "naughty":
            frames = self._get_frames("happy")
            idx = (n // 2) % 6
        elif st == "peek":
            if self._peek_visible:
                frames = self._get_frames("peek_hi")
                idx = (n // 2) % 6
            else:
                frames = self._get_frames("peek")
                idx = (n // 5) % 4
        elif st == "walk":
            frames = self._get_frames("walk")
            idx = (n // 3) % 4
        elif st == "run":
            frames = self._get_frames("run")
            idx = (n // 2) % 4
        elif st == "climb":
            frames = self._get_frames("climb")
            idx = (n // 3) % 4
        elif st == "jump":
            frames = self._get_frames("jump")
            idx = (n // 2) % 4
        elif st == "work":
            frames = self._get_frames("work")
            idx = (n // 5) % 4
        elif st == "happy":
            frames = self._get_frames("happy")
            idx = (n // 2) % 6
        elif st == "sad":
            frames = self._get_frames("sad")
            idx = (n // 4) % 4
        elif st == "pat":
            frames = self._get_frames("pat")
            idx = (n // 3) % 6
        elif st == "drag":
            frames = self._get_frames("drag")
            idx = (n // 2) % 5
        elif st == "dizzy":
            frames = self._get_frames("dizzy")
            idx = (n // 3) % 4
        elif st == "fall":
            frames = self._get_frames("fall")
            idx = (n // 2) % 2
        elif st == "sleep":
            frames = self._get_frames("sleep")
            idx = (n // 8) % 4
        else:
            frames = self._get_frames("idle")
            idx = 0
        if not frames:
            return
        fk = (id(frames), idx)
        if force or fk != self._last_frame_key:
            self._last_frame_key = fk
            try:
                self.canvas.itemconfigure(self._sprite_item, image=frames[idx % len(frames)])
            except Exception:
                pass
        self._draw_fx(now)

    def _draw_fx(self, now: float):
        cv = self.canvas
        if cv is None:
            return
        try:
            cv.delete("fx")
        except Exception:
            return
        S = self.scale_fn
        # 气泡（独立半透明窗口）
        self._update_bubble(now)
        # 粒子
        for p in self._particles:
            try:
                cv.create_text(p["x"], p["y"], text=p["glyph"], fill=p["color"],
                               font=("Segoe UI Symbol", int(S(p.get("size", 10))), "bold")
                               if IS_WIN else self.font_fn(p.get("size", 10), True),
                               tags="fx")
            except Exception:
                pass