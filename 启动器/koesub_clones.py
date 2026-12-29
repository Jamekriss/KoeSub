# -*- coding: utf-8 -*-
"""艾莉西亚的分身系统：不同发型/体型/服装色调/性格的分身，会自己散步、喝茶、撒娇、互动。
所有贴图来自项目 docs/images，运行时按人格重新染发/调整体型，无任何绝对路径。
"""
from __future__ import annotations

import copy
import math
import random
import sys
import time
import tkinter as tk
from tkinter import simpledialog
from pathlib import Path


def _dark_menu(parent):
    """统一暗黑半透明风格右键菜单（深灰底、亮字、金色高亮、无系统立体边框）。"""
    try:
        return tk.Menu(parent, tearoff=0, bg="#17191f", fg="#e9ecf2",
                       activebackground="#c9a227", activeforeground="#141414",
                       disabledforeground="#8b909c", relief="flat", bd=0,
                       font=("Microsoft YaHei UI", 9))
    except Exception:
        return tk.Menu(parent, tearoff=0)


try:
    from PIL import Image, ImageTk
except Exception:  # pragma: no cover
    Image = None
    ImageTk = None
try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None

WINDOW_KEY = "#010203"

# 分身共用的猫咪/意境场景动作：用透明道具与分身人格立绘动态合成，不需要为每个分身单独出图。
CLONE_SCENE_DEFS = {
    "cat_hug": ("抱橘猫", ["橘猫软乎乎的，抱起来好舒服～", "看，它乖乖窝在我怀里呢。", "抱着猫猫，今天也是好心情～"]),
    "cat_pat": ("摸奶牛猫和布偶猫", ["奶牛猫和布偶猫都来给我摸啦～", "呼噜呼噜…毛茸茸的真治愈。", "要一起摸摸它们吗？"]),
    "cat_raise": ("举高高猫猫", ["举高高！布偶猫和橘猫都稳稳的～", "嘿咻…看我的举猫猫绝技！", "高一点，再高一点！"]),
    "cat_head": ("头顶橘猫", ["头顶一只橘猫，稳稳当当～", "嘿嘿，猫饼牌小帽子，很暖和。", "别笑啦，是它自己跳上来的！"]),
    "cat_around": ("被猫猫包围", ["被三只猫咪包围啦～好幸福！", "橘猫、奶牛猫、布偶猫都围着我转～", "现在是猫猫王国的时间！"]),
    "cat_bird": ("小鸟与布偶猫", ["小鸟落到身边啦～嘘，小声一点。", "有猫咪和小鸟陪着，好热闹呀。", "听，小鸟在唱歌呢。"]),
    "cat_beach": ("海边沙滩与猫", ["海边沙滩上，猫咪们也来玩啦～", "浪花、贝壳，还有三只小可爱～", "要不要一起堆沙堡？"]),
    "castle": ("城堡花园", ["城堡花园里，玫瑰都开得好好～", "在城堡前抱着猫猫，像小公主一样。", "说不定会有骑士猫咪来巡逻哦～"]),
    "library": ("图书馆", ["图书馆里安安静静的，橘猫都睡着了。", "书页沙沙响，猫咪在膝头打呼噜～", "真想在这里待一下午。"]),
    "ocean": ("海洋浅滩", ["浅浅的海水凉凉的，小海豚也来啦！", "贝壳和海星，都是大海送来的礼物。", "海风吹过来，裙摆都在飘呢～"]),
    "dungeon": ("地下城探险", ["地下城探险！有提灯和猫猫就不可怕～", "嘘…前面好像有亮晶晶的水晶。", "奶牛猫负责放哨，橘猫负责卖萌！"]),
    "school": ("学校教室", ["教室的一角，课桌和猫猫都就位啦～", "抱着课本，奶牛猫在桌上陪读呢。", "今天也要好好学习哦！"]),
    "forest": ("森林树桩", ["森林里的树桩和小鸟，空气好清新～", "蘑菇、蕨叶，还有黏人的猫猫。", "阳光从树叶缝隙里落下来啦。"]),
    "beach_sunset": ("黄昏海滩", ["黄昏的海滩好温柔，沙子都变成金色啦～", "抱着布偶猫看夕阳，真想把这一刻留住。", "海鸥飞过，橘猫和奶牛猫在捡贝壳～"]),
}
CLONE_SCENE_NAMES = tuple(CLONE_SCENE_DEFS)

PERSONAS = {
    "silver": {
        "name": "薇尔莉特", "title": "冷艳御姐", "hair": "silver", "body": 1.0, "width": 1.0,
        "outfit": "classic", "favorite_outfit": "classic", "favorite_peer": "艾莉西亚", "favorite_drink": "红茶", "tint": (205, 210, 250),
        "greet": ["哼，主人终于舍得看我了？", "我可不是来陪你的，只是刚好路过。", "姐姐我今天心情不错，准你摸一下头。"],
        "idle": ["别误会，我只是在监督你工作。", "主人，坐直一点，姿态要好看。", "嗯…今天的主人也还算顺眼。"],
        "play": ["勉强陪你玩一会儿吧。", "喂，别跑太快，等等我。"],
        "pat": ["…哼，只许摸一下。", "谁、谁准你摸头了…不过算了。"],
        "tea": ["红茶要配方糖，这是基本礼仪。", "主人，茶凉了就不好喝了。"],
        "coffee": ["黑咖啡才是大人的味道。", "嗯…这杯萃取得不坏。"],
        "eat": ["甜点…勉强吃一口吧。", "哼，摆盘还算用心。"],
        "outfit_lines": ["换上「{outfit}」…这样才配得上我的气质。", "「{outfit}」吗？…眼光还算可以。"],
        "reply": ["{from_name}，说得不错，我勉强赞同。", "嗯，{from_name}，那就按你说的办。"],
        "chat": ["{peer}，红茶要配方糖，你也来一杯吧。", "{peer}，和我一起监督主人工作，怎么样？", "{peer}，今天的主人看起来还挺认真的呢。"],
    },
    "twin": {
        "name": "桃乐丝", "title": "元气小妹", "hair": "pink", "body": 1.0, "width": 1.0,
        "outfit": "swim", "favorite_outfit": "swim", "favorite_peer": "大肥鱼", "favorite_drink": "草莓奶昔", "tint": (255, 232, 224),
        "greet": ["主人主人！桃桃来啦～耶！", "嘿嘿，今天也要一起玩个痛快！", "主人快看我，我学会转圈圈啦！"],
        "idle": ["好无聊呀～主人陪我玩嘛！", "桃桃能量充饱啦！", "嘿嘿，我在偷偷数主人眨了几次眼～"],
        "play": ["冲呀冲呀！抓不到我～", "主人快跟上来呀！"],
        "pat": ["嘿嘿嘿，再摸摸嘛～", "桃桃最喜欢主人啦！"],
        "tea": ["我要加三块方糖！嘿嘿～", "咕嘟咕嘟，甜甜的最好喝！"],
        "coffee": ["咖啡苦苦的…加好多奶和糖才行！", "唔…桃桃还是更喜欢甜的啦。"],
        "eat": ["蛋糕！一大口～啊呜！", "奶油沾到鼻子上了吗？嘿嘿～"],
        "outfit_lines": ["哇！「{outfit}」！桃桃好喜欢！", "换好啦换好啦～「{outfit}」是不是超可爱！"],
        "reply": ["{from_name}！好呀好呀，一起去玩！", "嘿嘿，{from_name}说的我全都同意！"],
        "chat": ["{peer}，一起去玩呀！桃桃发现了好玩的地方！", "{peer}，我们来比赛谁先跑到主人那边～", "{peer}，待会儿一起喝甜茶好不好？"],
    },
    "book": {
        "name": "露西娅", "title": "文静书卷", "hair": "brown", "body": 1.0, "width": 1.0,
        "outfit": "pajama", "favorite_outfit": "pajama", "favorite_peer": "雪音", "favorite_drink": "清茶", "tint": (202, 214, 238),
        "greet": ["主人好…我带了书来，可以坐在你旁边吗？", "打扰了…我会安安静静陪着主人的。", "今天读到一句很温柔的话，想讲给主人听。"],
        "idle": ["书里的故事…好像还差一个结局。", "主人，累的时候可以看看窗外的云。", "我在记笔记…记主人今天辛苦了。"],
        "play": ["那…我也去散步一会儿。", "书签先夹在这里，等我回来。"],
        "pat": ["嗯…很安心，谢谢主人。", "被摸头的话…书会拿不稳的。"],
        "tea": ["一杯清茶，一页书，刚刚好。", "主人要不要也坐下来歇一会儿？"],
        "coffee": ["咖啡的香气…和旧书页很像呢。", "我加一点点牛奶就好，谢谢主人。"],
        "eat": ["一边看书一边吃小饼干，很幸福。", "甜味在舌尖慢慢化开了…"],
        "outfit_lines": ["「{outfit}」…很合身，谢谢你。", "换上了「{outfit}」，我会小心不弄脏的。"],
        "reply": ["{from_name}，嗯…我听着呢。", "好呀，{from_name}，我陪你。"],
        "chat": ["{peer}，我在书里读到一句很温柔的话，想讲给你听。", "{peer}，要不要一起安静地看会儿书？", "{peer}，今天的云很好看…我们去看窗外吧。"],
    },
    "idol": {
        "name": "露娜", "title": "星光偶像", "hair": "azure", "body": 1.0, "width": 1.0,
        "outfit": "magic", "favorite_outfit": "magic", "favorite_peer": "桃乐丝", "favorite_drink": "蜂蜜柠檬水", "tint": (255, 225, 244),
        "greet": ["主人，今天的艾莉·星也闪闪发光哦！", "准备好了吗？专属主人的小偶像登场啦！", "主人快看这边～给你比个心！"],
        "idle": ["要时刻保持笑容才行呢。", "主人，累了就看看我，给你充充电！", "今天的舞台，也想和主人一起站上去。"],
        "play": ["一起来跳支舞吧～", "镜头看这边！茄子！"],
        "pat": ["粉丝福利…只给主人一个人哦。", "摸头要收费的！…骗你的，随便摸。"],
        "tea": ["蜂蜜柠檬水，润喉又甜甜的，偶像必备！", "喝之前先拍张照吧，主人。"],
        "coffee": ["咖啡不能喝太多，会影响状态的呢。", "就一小口…为了主人破例一次。"],
        "eat": ["蛋糕可以，但要记得多练习哦！", "这一口是给主人的，啊——"],
        "outfit_lines": ["换上「{outfit}」！今天的舞台造型，主人给几分？", "「{outfit}」很上镜呢，快夸夸我！"],
        "reply": ["{from_name}，一起闪耀吧！", "{from_name}，你的想法很棒，我举双手赞成！"],
        "chat": ["{peer}，要不要和我一起练习新舞步？", "{peer}，主人看我们的时候，要一起摆最闪亮的姿势哦！", "{peer}，今天的舞台，我们也要一起加油！"],
    },
    "frost": {
        "name": "雪音", "title": "三无少女", "hair": "ice", "body": 1.0, "width": 1.0,
        "outfit": "school", "favorite_outfit": "school", "favorite_peer": "露西娅", "favorite_drink": "白开水", "tint": (220, 240, 255),
        "greet": ["……主人。在。", "嗯。我来了。", "……没有特别想来。只是来了。"],
        "idle": ["…………", "……在看主人。", "……什么都没想。"],
        "play": ["……走一走。", "……嗯。"],
        "pat": ["……嗯。", "……不讨厌。"],
        "tea": ["……白水就好。", "……茶，也可以。"],
        "coffee": ["……苦。", "……不需要加糖。"],
        "eat": ["……一口。", "……甜的。"],
        "outfit_lines": ["……「{outfit}」。换好了。", "「{outfit}」……嗯。"],
        "reply": ["……{from_name}。好。", "……嗯。一起。"],
        "chat": ["{peer}。……一起待着。", "{peer}……不用说话。也可以。", "{peer}。主人……辛苦了。"],
    },
    "sharp": {
        "name": "紫苑", "title": "毒舌少女", "hair": "violet", "body": 1.0, "width": 1.0,
        "outfit": "kimono", "favorite_outfit": "kimono", "favorite_peer": "薇尔莉特", "favorite_drink": "黑咖啡", "tint": (236, 220, 255),
        "greet": ["哟，主人，今天也请多指教啦，别指望我嘴下留情。", "我只是路过，才不是来看你摸鱼的。", "主人，需要我帮忙吗？先声明，我收费很贵的。"],
        "idle": ["主人，你的坐姿可以去参加脊椎弯曲大赛了。", "盯着屏幕发呆可不会让工作自己完成。", "唉…没有我你可怎么办啊。"],
        "play": ["行吧行吧，陪你动两下，别指望我跑太快。", "主人，你的体力看起来像三天没充电。"],
        "pat": ["手拿开…算了，看在你可怜的分上。", "主人，你是不是对每个分身都这么随便？"],
        "tea": ["红茶？太甜腻了。我还是要黑咖啡。", "主人，茶要凉了，你的注意力也一样。"],
        "coffee": ["黑咖啡，不加糖，这才是清醒的代价。", "咖啡都救不了你的效率，主人。"],
        "eat": ["蛋糕？行，我吃，你看着。", "热量会记账的，主人，别幸灾乐祸。"],
        "outfit_lines": ["「{outfit}」？行，起码比主人挑衣服的眼光强。", "换好了，别盯着看太久，会收费。"],
        "reply": ["{from_name}，你这主意勉强能听。", "{from_name}…行吧，一起就一起。"],
        "chat": ["{peer}，主人今天又在摸鱼，我记下来了。", "{peer}，一起去围观主人工作，如何？", "{peer}，黑咖啡配你的闲话，刚好。"],
    },
    "tsundere": {
        "name": "绯月", "title": "傲娇少女", "hair": "orange", "body": 1.0, "width": 1.0,
        "outfit": "maid", "favorite_outfit": "maid", "favorite_peer": "艾莉西亚", "favorite_drink": "草莓牛奶", "tint": (255, 220, 214),
        "greet": ["才、才不是特地来陪你的呢！只是刚好有空！", "哼，主人，你总算发现我了。", "别、别误会啊，我只是来看看你有没有好好干活！"],
        "idle": ["哼，主人都不看我一眼…啊、没什么！", "我才没有在等你叫我呢！", "甜、甜的东西…也不是不能喝啦。"],
        "play": ["谁、谁要陪你玩啊…就一会儿哦！", "别、别走那么快，等等我啦！"],
        "pat": ["呀！别、别突然摸头啊…笨蛋主人。", "哼…再、再摸一下也不是不行。"],
        "tea": ["红茶…也不是不能喝，但我要加草莓牛奶！", "笨蛋，茶烫，慢点喝啦。"],
        "coffee": ["苦死了！谁要喝这个啊…主人你故意的吧！", "就、就尝一口，才不是喜欢。"],
        "eat": ["蛋、蛋糕！…我只是刚好有点饿！", "唔…好吃…才没有很开心！"],
        "outfit_lines": ["「{outfit}」？哼，算、算你有点眼光…", "换、换好了！不许盯着别人看啦，笨蛋主人！"],
        "reply": ["{from_name}…既、既然你都这么说了，那就一起吧！", "哼，{from_name}，我、我才不是特意答应你的！"],
        "chat": ["{peer}，主人今天是不是又冷落我们了？", "{peer}，陪我去看看主人在干嘛，我只是顺路！", "{peer}，一起喝甜甜的东西吧，才不是想和你做朋友！"],
    },
    "lazy": {
        "name": "眠眠", "title": "慵懒猫系", "hair": "mint", "eyes": "薄荷绿瞳", "hairstyle": "低侧马尾",
        "body": 1.0, "width": 1.0, "outfit": "pajama", "favorite_outfit": "pajama",
        "favorite_peer": "露西娅", "favorite_drink": "热可可", "tint": (220, 245, 225),
        "greet": ["唔…主人，再让我睡五分钟嘛…", "呼啊…被叫醒了…有事吗？", "嗯…我就在这里躺着，不吵你。"],
        "idle": ["好困…但还想再赖一会儿。", "主人，你的椅子看起来很好靠…", "今天的空气软绵绵的，适合打盹。"],
        "play": ["散步？…走慢一点哦。", "被拉起来的话…就陪你晃两圈。"],
        "pat": ["唔…摸头好舒服，眼皮更沉了。", "再摸一下…我就睡着了。"],
        "tea": ["热可可…暖暖的，最喜欢了。", "慢慢喝，配一块小饼干。"],
        "coffee": ["咖啡…太清醒了，不要。", "只闻一闻味道就好…"],
        "eat": ["啊呜…甜的东西能让人继续犯困。", "主人喂我的话，我就勉强张嘴。"],
        "outfit_lines": ["「{outfit}」…软软的，适合睡觉。", "换上了「{outfit}」…可以继续躺吗？"],
        "reply": ["{from_name}…嗯，我听着，没睡着。", "那就一起吧，{from_name}，慢慢来。"],
        "chat": ["{peer}，要不要一起找个角落打盹？", "{peer}，你看起来也很困…靠着我吧。", "{peer}，主人好像很久没休息了，我们去提醒他吧。"],
    },
    "calm": {
        "name": "静流", "title": "冷静知性", "hair": "black", "eyes": "深蓝瞳", "hairstyle": "黑长直",
        "body": 1.0, "width": 1.0, "outfit": "ol", "favorite_outfit": "ol",
        "favorite_peer": "薇尔莉特", "favorite_drink": "冰美式", "tint": (210, 220, 240),
        "greet": ["主人，今日计划整理好了，先做哪一项？", "我在。请说，我会记录。", "情绪先放一边，问题我们一个一个处理。"],
        "idle": ["主人，连续工作四十分钟了，建议站起来活动。", "数据不会骗人，但你的疲劳也不会。", "我观察到你的效率正在下降，喝口水吧。"],
        "play": ["可以散步，五分钟，按计划来。", "陪你走一走，正好理清思路。"],
        "pat": ["……记录下来：主人今天有摸头这个需求。", "我没有躲，只是没料到。"],
        "tea": ["清茶也不错，但冰美式更提神。", "茶温七十度，适合慢饮。"],
        "coffee": ["冰美式，不加糖，谢谢。", "咖啡因摄入量我需要替你把关。"],
        "eat": ["糖分能短暂提升注意力，适量即可。", "小蛋糕可以，但先把手头这步做完。"],
        "outfit_lines": ["「{outfit}」符合场合，评价：合格。", "换装完成。外观不会影响我处理事情，但主人喜欢就好。"],
        "reply": ["{from_name}，你的方案逻辑成立，我同意。", "{from_name}，可以，按这个顺序来。"],
        "chat": ["{peer}，主人今天的状态我做了记录，你有空也劝他休息。", "{peer}，和你一起做事很有效率，我很欣赏。", "{peer}，要不要按计划一起巡一圈？"],
    },
    "cold": {
        "name": "霜华", "title": "冷酷剑姬", "hair": "silver", "eyes": "绯红瞳", "hairstyle": "齐耳短发",
        "body": 1.0, "width": 1.0, "outfit": "battle", "favorite_outfit": "battle",
        "favorite_peer": "雪音", "favorite_drink": "冰水", "tint": (225, 235, 255),
        "greet": ["有事说事。", "我来了。别让我等第二次。", "主人，命令就好，不用寒暄。"],
        "idle": ["……没有情况。我就在附近。", "主人，专注一点。", "沉默比废话有用。"],
        "play": ["陪练可以，别喊累。", "走了。跟上。"],
        "pat": ["……手拿开。……算了。", "只此一次。"],
        "tea": ["不喝。太甜。", "有冰水就行。"],
        "coffee": ["黑咖啡。提神。", "可以。"],
        "eat": ["……一口。", "够甜了。"],
        "outfit_lines": ["「{outfit}」。可以。", "换好了。别盯着看。"],
        "reply": ["{from_name}，可行。", "嗯。{from_name}，一起。"],
        "chat": ["{peer}，巡视。一起。", "{peer}，主人需要安静。守着。", "{peer}，你的剑，握稳了。"],
    },
    "warm": {
        "name": "凛音", "title": "外冷内热", "hair": "black", "eyes": "琥珀金瞳", "hairstyle": "黑色高马尾",
        "body": 1.0, "width": 1.0, "outfit": "teacher", "favorite_outfit": "teacher",
        "favorite_peer": "艾莉西亚", "favorite_drink": "热红茶", "tint": (255, 235, 220),
        "greet": ["来了？作业先放桌上。…不是，我是说，坐吧。", "别误会，我只是顺路来看看你有没有熬夜。", "哼，主人，先把外套穿上，空调凉。"],
        "idle": ["主人，别一直盯着屏幕。眼睛不想要了？", "我泡了热红茶，多一点…本来想自己喝的。", "你要是累倒了，麻烦的是我。"],
        "play": ["陪你走两圈，顺便监督你别偷懒。", "快点跟上，别磨蹭。"],
        "pat": ["……谁允许你摸头的。…罢了。", "笨蛋，手别抖。"],
        "tea": ["热红茶。暖胃，你一杯我一杯。", "加点牛奶吧，…只给你加。"],
        "coffee": ["咖啡少喝，对胃不好。", "只许一杯，听见没有。"],
        "eat": ["甜食没收。…开玩笑的，给你留了一半。", "吃慢点，噎着别找我哭。"],
        "outfit_lines": ["「{outfit}」…还算得体。", "换好了。…别让我说第二遍好看。"],
        "reply": ["{from_name}，行，我听你的。", "哼，{from_name}，这次就配合你一下。"],
        "chat": ["{peer}，主人是不是又没按时吃饭？我们一起盯着他。", "{peer}，我泡了红茶，你也过来喝一杯吧。", "{peer}，陪我去看看主人，别让他一个人硬撑。"],
    },
}
PERSONA_ORDER = ["silver", "twin", "book", "idol", "frost", "sharp", "tsundere", "lazy", "calm", "cold", "warm"]
CORE_PERSONA_ORDER = list(PERSONA_ORDER)   # 11 位常驻人格（全员集合只召唤这 11 位，避免越点越卡）
MAX_ACGN_PERSONAS = 8                      # 随机 ACGN 人设最多保留 8 位，超出自动淘汰最旧的
MAX_ACTIVE_CLONES = 14                     # 同屏最多 14 个分身，防止 Tk 窗口过多卡死

# 人格行为倾向：自主活动不再千篇一律，而是按性格决定打盹/去海边/去图书馆/找人聊天等
PERSONA_BEHAVIOR = {
    "silver":  {"nap": 0.10, "nap_gap": (50, 95), "nap_len": (8, 14), "scene": 0.22,
                "scenes": ["castle", "beach_sunset", "cat_pat"], "action": 0.28,
                "actions": ["tea", "pat", "look", "happy", "spin"], "move": 0.28, "run": 0.20, "social": 0.55},
    "twin":    {"nap": 0.02, "nap_gap": (95, 160), "nap_len": (6, 10), "scene": 0.38,
                "scenes": ["ocean", "cat_beach", "beach_sunset", "cat_around"], "action": 0.30,
                "actions": ["happy", "spin", "wave", "eat", "cat_bird"], "move": 0.28, "run": 0.75, "social": 0.95},
    "book":    {"nap": 0.16, "nap_gap": (35, 70), "nap_len": (10, 18), "scene": 0.28,
                "scenes": ["library", "forest", "school", "cat_pat"], "action": 0.30,
                "actions": ["tea", "coffee", "look", "pat", "cat_head"], "move": 0.16, "run": 0.05, "social": 0.35},
    "idol":    {"nap": 0.05, "nap_gap": (70, 120), "nap_len": (7, 12), "scene": 0.26,
                "scenes": ["castle", "beach_sunset", "cat_around", "ocean"], "action": 0.38,
                "actions": ["spin", "happy", "wave", "tea", "cat_bird"], "move": 0.24, "run": 0.50, "social": 0.85},
    "frost":   {"nap": 0.12, "nap_gap": (50, 90), "nap_len": (10, 16), "scene": 0.24,
                "scenes": ["library", "forest", "cat_bird", "beach_sunset"], "action": 0.26,
                "actions": ["look", "tea", "pat", "cat_pat", "cat_hug"], "move": 0.22, "run": 0.10, "social": 0.25},
    "sharp":   {"nap": 0.04, "nap_gap": (65, 110), "nap_len": (7, 12), "scene": 0.20,
                "scenes": ["cat_pat", "school", "dungeon", "castle"], "action": 0.32,
                "actions": ["coffee", "look", "pat", "spin", "happy"], "move": 0.30, "run": 0.25, "social": 0.65},
    "tsundere":{"nap": 0.04, "nap_gap": (65, 110), "nap_len": (7, 12), "scene": 0.24,
                "scenes": ["cat_hug", "cat_around", "school", "beach_sunset"], "action": 0.34,
                "actions": ["happy", "pat", "eat", "tea", "spin"], "move": 0.28, "run": 0.35, "social": 0.75},
    "lazy":    {"nap": 0.34, "nap_gap": (18, 36), "nap_len": (14, 24), "scene": 0.22,
                "scenes": ["library", "forest", "cat_pat", "cat_hug"], "action": 0.22,
                "actions": ["tea", "look", "pat", "eat", "cat_pat"], "move": 0.08, "run": 0.0, "social": 0.18},
    "calm":    {"nap": 0.08, "nap_gap": (50, 90), "nap_len": (9, 15), "scene": 0.22,
                "scenes": ["library", "school", "beach_sunset", "forest"], "action": 0.30,
                "actions": ["coffee", "tea", "look", "pat", "cat_pat"], "move": 0.24, "run": 0.10, "social": 0.45},
    "cold":    {"nap": 0.04, "nap_gap": (65, 110), "nap_len": (8, 13), "scene": 0.24,
                "scenes": ["dungeon", "forest", "castle", "ocean"], "action": 0.28,
                "actions": ["wave", "pat", "coffee", "look", "spin"], "move": 0.34, "run": 0.50, "social": 0.30},
    "warm":    {"nap": 0.10, "nap_gap": (45, 85), "nap_len": (9, 15), "scene": 0.24,
                "scenes": ["forest", "beach_sunset", "school", "cat_pat"], "action": 0.30,
                "actions": ["tea", "coffee", "eat", "pat", "look"], "move": 0.22, "run": 0.15, "social": 0.70},
}


def behavior_for(kind, persona=None):
    """返回某人格的自主行为配置；随机 ACGN 人设按基础人格 + 性格词微调。"""
    persona = persona or PERSONAS.get(kind, {})
    base_kind = persona.get("base_kind", kind)
    prof = dict(PERSONA_BEHAVIOR.get(base_kind, PERSONA_BEHAVIOR["silver"]))
    prof["scenes"] = list(prof["scenes"])
    prof["actions"] = list(prof["actions"])
    if persona.get("is_acgn"):
        words = f"{persona.get('personality', '')} {persona.get('dynamic', '')} {persona.get('pose', '')}"
        if any(w in words for w in ("睡", "困", "慵懒", "懒", "安静", "文静")):
            prof["nap"] = min(0.45, prof["nap"] + 0.14)
            prof["nap_gap"] = (max(12, prof["nap_gap"][0] - 12), prof["nap_gap"][1])
            prof["move"] = max(0.05, prof["move"] - 0.08)
        if any(w in words for w in ("元气", "活泼", "跑", "跳", "热闹", "热情", "开朗")):
            prof["social"] = min(1.0, prof["social"] + 0.25)
            prof["scene"] = min(0.45, prof["scene"] + 0.08)
            prof["move"] = min(0.4, prof["move"] + 0.06)
            for _sc in ("ocean", "cat_beach", "beach_sunset"):
                if _sc not in prof["scenes"]:
                    prof["scenes"].insert(0, _sc)
            prof["scenes"] = prof["scenes"][:5]
    return prof


def prune_acgn_personas(active_keys=(), keep=MAX_ACGN_PERSONAS):
    """淘汰最旧且当前未出场的随机 ACGN 人设，防止菜单/分身无限膨胀。"""
    active = set(active_keys or ())
    acgn = [k for k in list(PERSONA_ORDER) if PERSONAS.get(k, {}).get("is_acgn")]
    removable = [k for k in acgn if k not in active]
    while len(acgn) > keep and removable:
        victim = removable.pop(0)
        try:
            PERSONA_ORDER.remove(victim)
        except ValueError:
            pass
        PERSONAS.pop(victim, None)
        try:
            acgn.remove(victim)
        except ValueError:
            pass
    # 若全都在场上，也硬性限制存储数量（场上对象仍持有自己的 p 字典，不受影响）
    while len(acgn) > keep:
        victim = acgn.pop(0)
        try:
            PERSONA_ORDER.remove(victim)
        except ValueError:
            pass
        PERSONAS.pop(victim, None)

# 每位分身的瞳色/发型设定（AI 立绘按此生成，界面和台词也保持一致）
_PERSONA_LOOK = {
    "silver": ("冰蓝瞳", "银色长直发·侧分刘海·花发饰"),
    "twin": ("玫红瞳", "粉色高双马尾·齐刘海·草帽"),
    "book": ("暖棕瞳", "棕色长直发·轻薄齐刘海"),
    "idol": ("宝蓝瞳", "天蓝色微卷长发·星星发饰"),
    "frost": ("淡紫瞳", "冰白色齐耳短发·呆毛"),
    "sharp": ("紫罗兰瞳", "紫色长直发·姬发式"),
    "tsundere": ("橘红瞳", "橙色双丸子头·侧刘海"),
    "lazy": ("薄荷绿瞳", "薄荷绿蓬松长发·低侧马尾"),
    "calm": ("深蓝瞳", "蓝黑色长直发·细框眼镜"),
    "cold": ("绯红瞳", "银白色齐耳短发"),
    "warm": ("琥珀金瞳", "黑色高马尾·细框眼镜·教师装"),
}
# 100 句随机语录：每人人格专属语气前缀 × 人设基础句，组合成 100 条不重复台词
_PERSONA_PREFIXES = {
    "silver": ["", "哼，", "主人，", "听好了，", "姐姐我提醒你，", "说真的，", "喂，", "今天也", "别误会，", "我再说一遍，"],
    "twin": ["", "嘿嘿，", "主人主人！", "呐呐～", "桃桃说！", "听好啦～", "哇！", "今天也", "好耶！", "悄悄告诉你，"],
    "book": ["", "主人，", "嗯…", "其实，", "我在书里读到，", "轻声说，", "今天也", "如果可以的话，", "我想说，", "呐，"],
    "idol": ["", "主人～", "嘿嘿，", "看这边！", "露娜说！", "闪耀时刻！", "来，", "今天也", "舞台时间！", "悄悄说，"],
    "frost": ["", "……", "嗯。", "……主人。", "没有特别的意思，", "只是，", "……今天也", "不知道，", "……", "嗯……"],
    "sharp": ["", "喂，", "主人，", "我说，", "啧，", "听好了，", "别怪我提醒你，", "说真的，", "哼，", "还有，"],
    "tsundere": ["", "哼，", "笨蛋主人，", "才不是呢，", "我才没有！", "喂喂，", "别、别误会！", "今天也…", "听好了，", "真拿你没办法，"],
    "lazy": ["", "唔…", "主人…", "呼啊…", "再让我躺会儿，", "慢悠悠地说，", "好困…", "其实，", "哈哈…欠，", "软绵绵地，"],
    "calm": ["", "主人，", "从效率上看，", "我建议，", "冷静地讲，", "数据显示，", "顺便提醒，", "今天也", "按计划，", "客观来说，"],
    "cold": ["", "……", "主人。", "听好。", "多余的话不说，", "哼。", "别拖沓。", "现在，", "简单说，", "记住。"],
    "warm": ["", "喂，", "主人，", "别误会，", "我只是顺便，", "听好了，", "哼，", "今天也", "笨蛋，", "说真的，"],
}
for _k, (_eyes, _style) in _PERSONA_LOOK.items():
    if _k in PERSONAS:
        PERSONAS[_k]["eyes"] = _eyes
        PERSONAS[_k]["hairstyle"] = _style

def _build_lines100(p, prefixes):
    base = []
    for key in ("idle", "greet", "play", "pat", "tea", "coffee", "eat"):
        for line in p.get(key, []) or []:
            s = str(line).strip()
            if s and "{" not in s and s not in base:
                base.append(s)
        if len(base) >= 10:
            break
    while len(base) < 10:
        base.append("主人，今天也请多指教。")
    out = []
    for pre in prefixes:
        for b in base:
            head = pre.rstrip("，…。！～")
            s = b if (head and (b.startswith(head) or (len(head) >= 2 and b.startswith(head[:2])))) else pre + b
            if s not in out:
                out.append(s)
    i = 0
    extras = ["真的，", "再说一次，", "主人，", "……", "听着，", "我保证，", "今天，", "嗯，"]
    while len(out) < 100 and base:
        b = base[i % len(base)]
        s = extras[(i // len(base)) % len(extras)] + b
        if s not in out:
            out.append(s)
        i += 1
        if i > 500:
            break
    # 极端情况下补足到 100 条（避免任何人格少于 100 条）
    j = 0
    while len(out) < 100:
        out.append(f"{base[j % len(base)]}（{j}）")
        j += 1
    p["lines100"] = out[:100]

for _k in PERSONA_ORDER:
    _build_lines100(PERSONAS[_k], _PERSONA_PREFIXES.get(_k, _PERSONA_PREFIXES["silver"]))

# ---------------- ACGN 随机属性人设生成器 ----------------
try:
    from koesub_acgn import (HAIR_LENGTH, HAIR_STYLE, BANGS, HAIR_COLORS, HAIR_ACCESSORIES,
                             OUTFIT_SCHOOL, OUTFIT_JOB, OUTFIT_FANTASY, SHOES_SOCKS, ACCESSORIES,
                             POSES, HANDS, EXPRESSIONS, DYNAMIC, PERSONALITIES, RACES,
                             COS_THEMES, EYE_COLORS, NAMES)
except Exception:  # pragma: no cover
    HAIR_LENGTH = HAIR_STYLE = BANGS = HAIR_COLORS = HAIR_ACCESSORIES = []
    OUTFIT_SCHOOL = OUTFIT_JOB = OUTFIT_FANTASY = SHOES_SOCKS = ACCESSORIES = []
    POSES = HANDS = EXPRESSIONS = DYNAMIC = PERSONALITIES = RACES = COS_THEMES = EYE_COLORS = NAMES = []

_ACGN_BASE_STYLES = {
    "silver": ["银色长直发", "侧分长直发", "公主头", "半扎长发", "偏分大波浪"],
    "twin": ["粉色高双马尾", "双马尾", "双丸子", "半丸子双辫"],
    "book": ["棕色长直发", "中长直发", "半披半扎", "侧编发", "发尾内卷"],
    "idol": ["天蓝色微卷长发", "大波浪", "螺旋卷", "公主头"],
    "frost": ["冰白色齐耳短发", "短鲍伯", "波波头", "齐肩短发"],
    "sharp": ["紫色姬发式", "黑长直", "公主切", "发簪盘发"],
    "tsundere": ["橙色双丸子头", "丸子头", "双马尾高低", "半丸子"],
    "lazy": ["薄荷绿低侧马尾", "低马尾", "蓬松长发", "睡醒头"],
    "calm": ["蓝黑色长直发", "黑长直", "中分长直", "低盘发"],
    "cold": ["银白色齐耳短发", "短碎", "短鲍伯", "狼尾"],
    "warm": ["黑色高马尾", "单马尾", "高马尾", "侧扎长发"],
}
_ACGN_BASE_HAIRCOLOR = {
    "silver": ["银白", "银灰", "灰", "白"], "twin": ["樱粉", "玫红", "渐变"], "book": ["棕", "浅棕", "深棕", "奶茶", "亚麻"],
    "idol": ["天蓝", "蓝绿", "蓝"], "frost": ["白", "银白", "冰蓝"], "sharp": ["薰衣草紫", "紫", "紫黑"],
    "tsundere": ["橘金", "橙", "渐变"], "lazy": ["薄荷绿", "草绿", "蓝绿"], "calm": ["蓝黑", "深蓝", "紫黑", "黑"],
    "cold": ["银白", "银灰", "白"], "warm": ["黑", "棕黑", "深棕"],
}
_ACGN_TONE_RULES = [
    (("慵懒", "猫系", "迷糊", "电波", "病弱", "社畜", "摸鱼"), "lazy"),
    (("外冷内热", "照顾人", "母性", "姐系", "大姐姐", "保镖", "忠犬"), "warm"),
    (("毒舌", "腹黑", "小恶魔", "辣妹", "不良", "吐槽役", "乐子人", "怪盗"), "sharp"),
    (("傲娇", "冷娇", "大小姐", "女王", "贵族", "公主", "病娇", "占有欲"), "tsundere"),
    (("三无", "无口", "高冷", "冰山", "沉默", "幽灵", "AI", "仿生人", "机器人", "机械"), "frost"),
    (("偶像", "歌姬", "舞姬", "主播", "Vtuber", "中二", "英雄", "DJ", "乐队", "吟游诗人"), "idol"),
    (("元气", "活泼", "开朗", "热血", "犬系", "社牛", "乐观", "直球", "天然呆"), "twin"),
    (("冷静", "理性", "认真", "严谨", "学霸", "科学家", "侦探", "占星师", "炼金术士", "天才"), "calm"),
    (("冷酷", "杀手", "刺客", "独行侠", "女武神", "战士", "魔王", "反派"), "cold"),
    (("温柔", "治愈", "小天使", "圣母", "圣洁", "纯情", "害羞", "天然", "乖乖女"), "book"),
    (("御姐", "骑士", "领袖", "外交官", "大姐姐", "成熟"), "silver"),
]
_ACGN_DRINKS = ["红茶", "黑咖啡", "草莓奶昔", "蜂蜜柠檬水", "清茶", "白开水", "热可可", "热牛奶", "冰美式", "抹茶拿铁", "果汁", "奶茶"]
_ACGN_PEERS = ["艾莉西亚", "大肥鱼", "薇尔莉特", "桃乐丝", "露西娅", "露娜", "雪音", "紫苑", "绯月", "眠眠", "静流", "霜华", "凛音"]
_ACGN_COUNT = 0

def _acgn_tone_for(personality):
    for words, tone in _ACGN_TONE_RULES:
        if any(w in personality for w in words):
            return tone
    return random.choice(["silver", "twin", "book", "idol", "frost", "sharp", "tsundere", "lazy", "calm", "cold", "warm"])

def make_acgn_persona(active_keys=()):
    """按 ACGN 枚举池随机组合一位新分身（发型/发色/服装/种族/性格/COS/100条语录）。"""
    global _ACGN_COUNT
    if not PERSONALITIES:
        return "silver"
    prune_acgn_personas(active_keys, keep=MAX_ACGN_PERSONAS - 1)
    personality = random.choice(PERSONALITIES)
    tone = _acgn_tone_for(personality)
    base = PERSONAS.get(tone, PERSONAS["silver"])
    _ACGN_COUNT += 1
    key = f"acgn_{_ACGN_COUNT}"
    p = copy.deepcopy(base)
    used_names = {x.get("name") for x in PERSONAS.values()}
    free_names = [n for n in NAMES if n not in used_names]
    name = random.choice(free_names) if free_names else f"星乃{_ACGN_COUNT}"
    race = random.choice(RACES) if RACES else "人类"
    cos = random.choice(COS_THEMES) if COS_THEMES else "女仆"
    hairstyle = random.choice(_ACGN_BASE_STYLES.get(tone, ["长发"]))
    bang = random.choice(BANGS) if BANGS else "齐刘海"
    hair_acc = random.choice(HAIR_ACCESSORIES) if HAIR_ACCESSORIES else ""
    hair_label = random.choice(_ACGN_BASE_HAIRCOLOR.get(tone, ["原色"]))
    pose = random.choice(POSES) if POSES else "站"
    hand = random.choice(HANDS) if HANDS else "挥手"
    expr = random.choice(EXPRESSIONS) if EXPRESSIONS else "微笑"
    dyn = random.choice(DYNAMIC) if DYNAMIC else "散步"
    outfit = random.choice(CLONE_OUTFIT_ORDER)
    p.update({
        "name": name,
        "title": f"{personality}·{cos}",
        "personality": personality,
        "race": race,
        "cos": cos,
        "pose": pose,
        "hand_action": hand,
        "expression": expr,
        "dynamic": dyn,
        "hairstyle": f"{hairstyle}·{bang}" + (f"·{hair_acc}" if hair_acc else ""),
        "hair_label": hair_label,
        "eyes": base.get("eyes", "金色"),
        "base_kind": tone,
        "is_acgn": True,
        "outfit": outfit,
        "favorite_outfit": outfit,
        "favorite_peer": random.choice(_ACGN_PEERS),
        "favorite_drink": random.choice(_ACGN_DRINKS),
        "greet": [f"{personality}的{cos}{name}，{pose}着向你报到。", f"主人，{race}的{name}来了，今天想看我{hand}还是{expr}？"] + base.get("greet", [])[:1],
        "idle": base.get("idle", [])[:3] + [f"{hairstyle}配{outfit}，主人觉得合适吗？", f"作为{race}，{cos}只是我的日常哦。"],
    })
    _build_lines100(p, _PERSONA_PREFIXES.get(tone, _PERSONA_PREFIXES["silver"]))
    PERSONAS[key] = p
    PERSONA_ORDER.append(key)
    return key
# 全部人格通用同一套服装；每个分身在右键菜单里都能自由更换
CLONE_OUTFITS = {
    "classic": ("蓝白洋装", "idle"),
    "swim": ("海边泳装", "swim"),
    "pajama": ("软绵绵睡衣", "pajama"),
    "maid": ("蓝白女仆装", "outfit_maid"),
    "magic": ("魔法少女", "outfit_magic"),
    "kimono": ("樱花和服", "outfit_kimono"),
    "school": ("学院制服", "outfit_school"),
    "teacher": ("老师服装", "outfit_teacher"),
    "ol": ("OL 职业装", "outfit_ol"),
    "battle": ("战斗服", "outfit_battle"),
    "miko": ("巫女装", "outfit_miko"),
    "ninja": ("忍者装", "outfit_ninja"),
    "gothic": ("哥特萝莉", "outfit_gothic"),
}
CLONE_OUTFIT_ORDER = ["classic", "swim", "pajama", "maid", "magic", "kimono", "school",
                      "teacher", "ol", "battle", "miko", "ninja", "gothic"]
# 发色与丝袜可独立叠加到任意服装上
CLONE_HAIR_COLORS = {
    "gold": "原版金发", "silver": "银发", "black": "黑发", "pink": "粉发",
    "brown": "棕发", "azure": "蓝发", "ice": "白发", "violet": "紫发", "orange": "橙发", "mint": "薄荷绿发",
}
CLONE_LEGWEAR = {
    "none": "原样",
    "black_silk": "黑丝（连裤丝袜）",
    "white_silk": "白丝（连裤丝袜）",
    "black_tights": "黑裤袜",
    "white_tights": "白裤袜",
    "fishnet": "渔网袜",
    "overknee_black": "黑过膝袜",
    "overknee_white": "白过膝袜",
    "long_black": "黑长筒袜",
    "long_white": "白长筒袜",
    "short_white": "白短袜",
    "short_black": "黑短袜",
}
# 袜类共同参数：ymin 为从人物底部往上覆盖的起始比例（只作用在腿部，不碰手）
# mode: plain=纯色叠加, fishnet=网格
_LEG_STYLES = {
    "black_silk":      {"col": (26, 28, 36),   "blend": 0.62, "ymin": 0.735, "mode": "plain"},
    "white_silk":      {"col": (238, 240, 246), "blend": 0.66, "ymin": 0.735, "mode": "plain"},
    "black_tights":    {"col": (18, 20, 27),   "blend": 0.92, "ymin": 0.725, "mode": "plain"},
    "white_tights":    {"col": (232, 236, 244), "blend": 0.88, "ymin": 0.725, "mode": "plain"},
    "fishnet":         {"col": (60, 50, 56),   "blend": 0.32, "ymin": 0.735, "mode": "fishnet"},
    "overknee_black":  {"col": (22, 24, 30),   "blend": 0.88, "ymin": 0.780, "mode": "plain"},
    "overknee_white":  {"col": (236, 239, 246), "blend": 0.86, "ymin": 0.780, "mode": "plain"},
    "long_black":      {"col": (24, 26, 32),   "blend": 0.86, "ymin": 0.845, "mode": "plain"},
    "long_white":      {"col": (238, 240, 246), "blend": 0.86, "ymin": 0.845, "mode": "plain"},
    "short_white":     {"col": (242, 244, 248), "blend": 0.92, "ymin": 0.900, "mode": "plain"},
    "short_black":     {"col": (20, 22, 28),   "blend": 0.92, "ymin": 0.900, "mode": "plain"},
}


def apply_legwear_to_image(im, key):
    """对任意全身立绘叠加袜类：仅处理下腿/脚部肤色区域，绝不染到手臂和手。"""
    if np is None or not key or key == "none":
        return im
    st = _LEG_STYLES.get(key)
    if st is None:
        return im
    try:
        arr = np.asarray(im).astype(np.uint8).copy()
        if arr.shape[2] < 4:
            return im
        out = arr
        alpha = out[:, :, 3]
        H0, W0 = alpha.shape
        yy2 = np.arange(H0)[:, None]
        xx2 = np.arange(W0)[None, :]
        r0 = out[:, :, 0].astype(np.int16); g0 = out[:, :, 1].astype(np.int16); b0 = out[:, :, 2].astype(np.int16)
        ch = out[:, :, :3].max(axis=2).astype(np.int16) - out[:, :, :3].min(axis=2).astype(np.int16)
        skin = ((r0 > 120) & (r0 >= g0 + 6) & (g0 >= b0 - 4) & (ch > 12) & (r0 > b0 + 14) & (alpha > 80))
        # 只取画面下方腿部区域：y >= ymin，且避开两侧手臂/手（x 18%~82%）
        band = (xx2 >= W0 * 0.18) & (xx2 <= W0 * 0.82)
        lower_skin = skin & (yy2 >= H0 * 0.70) & band
        # 同一列中腿部皮肤以下的不透明像素是鞋袜，一并覆盖，短袜/长袜才看得见
        lowest = np.where(lower_skin, yy2, -1).max(axis=0)
        footwear = (alpha > 80) & (yy2 > lowest[None, :]) & (lowest[None, :] >= H0 * 0.70) & band
        leg = (lower_skin | footwear) & (yy2 >= H0 * st["ymin"])
        if not leg.any():
            return im
        col = np.array(st["col"], dtype=np.float32)
        blend = float(st["blend"])
        if st["mode"] == "fishnet":
            out[:, :, :3][leg] = np.clip(out[:, :, :3][leg].astype(np.float32) * 0.68 + col * 0.32, 0, 255).astype(np.uint8)
            Yg2, Xg2 = np.indices((H0, W0))
            mesh = (((Xg2 + Yg2) % 6 == 0) | ((Xg2 - Yg2) % 6 == 0))
            lm = leg & mesh
            if lm.any():
                out[:, :, :3][lm] = np.clip(out[:, :, :3][lm].astype(np.float32) * 0.18 + np.array([16, 16, 20], dtype=np.float32) * 0.82, 0, 255).astype(np.uint8)
        else:
            out[:, :, :3][leg] = np.clip(out[:, :, :3][leg].astype(np.float32) * (1.0 - blend) + col * blend, 0, 255).astype(np.uint8)
        return Image.fromarray(out, "RGBA")
    except Exception:
        return im


class ClonePet:
    """一个分身：动态换发色 + 体型比例 + 性格台词。"""

    def __init__(self, master, roots, scale_px, kind="silver", on_say=None, anchor=(400, 400), save_cb=None, on_chat_done=None, on_persona_change=None):
        self.master = master
        self.roots = [Path(r) for r in roots]
        self.scale_px = int(scale_px)
        self.kind = kind if kind in PERSONAS else "silver"
        self.p = PERSONAS[self.kind]
        self.outfit = self.p.get("outfit", "classic")
        self.hair_color = self.p.get("hair", "gold")
        self.legwear = "none"
        self.on_say = on_say
        self.save_cb = save_cb
        self.on_chat_done = on_chat_done
        self.on_persona_change = on_persona_change
        self._chat_peer = None
        # 分身自己的独立气泡窗口（显示在分身头顶，不再借用艾莉西亚主体的气泡）
        self._bub_win = None
        self._bub_cv = None
        self._bub_text = None
        self._bub_until = 0.0
        self._bub_shown = None
        self._bub_w = 0
        self._bub_h = 0
        self.win = None
        self.canvas = None
        self.item = None
        self._after_id = None
        self._alive = False
        self._photo = {}
        self._sprite_cache = {}
        self._prop_cache = {}
        self._state = "idle"
        self._state_t0 = time.monotonic()
        self._state_dur = 4.0
        self._n = 0
        self._facing = 1
        self._home = [float(anchor[0]), float(anchor[1])]
        self.x, self.y = float(anchor[0]), float(anchor[1])
        self._moving = None
        self._next_act = time.monotonic() + random.uniform(2.5, 5.5)
        self._behavior = behavior_for(self.kind, self.p)
        self._next_nap_at = time.monotonic() + random.uniform(*self._behavior.get("nap_gap", (45, 90)))
        # 分身可见身高与艾莉西亚本体一致（约 0.90 × 布局尺寸），随“外观与布局”的大小同步缩放
        # custom_scale 是右键菜单“自定义人物大小”的个人倍率
        self.custom_scale = 1.0
        self._h = int(max(64, min(560, round(self.scale_px * 0.90))))
        self._base_w = int(self.scale_px * 0.95)
        self._w = self._base_w
        self._win_w = max(int(self.scale_px * 1.25), self._w)
        self._win_h = self._h + 26
        self._drag = None
        self._moved = False
        self._clamp_pos()

    # ------------------------------------------------------------------ assets
    def _apply_legwear(self, im):
        """独立丝袜/裤袜/渔网袜叠加层（供 AI 统一立绘与普通立绘共用）。"""
        return apply_legwear_to_image(im, self.legwear)

    def _raw(self, sprite):
        scene = sprite if sprite in CLONE_SCENE_DEFS else None
        use_sprite = "idle" if scene else sprite
        outfit_active = self.outfit in CLONE_OUTFITS and self.outfit != "classic"
        # 只有待机/场景底图才用 AI 人格立绘；happy/pat/sleep/tea/walk/run 等必须用动作帧，
        # 否则分身穿默认服装时点所有动作都还是一样的站姿，看起来就像“点了没反应”。
        plain_base = bool(scene) or use_sprite in ("idle", "blink", "look")
        ai_mode = (plain_base and self.outfit == self.p.get("outfit")
                   and self.hair_color == self.p.get("hair"))
        asset_kind = self.p.get("base_kind", self.kind)
        normal_key = (f"scene:{self.outfit}:{self.hair_color}:{self.legwear}:{scene}" if scene
                      else f"{self.outfit}|{self.hair_color}|{self.legwear}|{sprite}")
        key = normal_key
        if ai_mode:
            key = f"__ai_{asset_kind}_{self.legwear}" + (f"_{scene}" if scene else "")
        cached = self._sprite_cache.get(key)
        if cached is not None:
            return cached
        name = use_sprite
        # 服装贴图只替换待机/场景底图；动作帧优先保留动作本身，头发/袜类仍按人格叠加
        if outfit_active and plain_base and use_sprite not in ("tea", "coffee", "eat"):
            name = CLONE_OUTFITS[self.outfit][1]
        elif name in ("walk", "climb"):
            name = "walk_a"
        p = None
        ai_asset = False
        if ai_mode:
            for r in self.roots:
                cand = r / "docs" / "images" / f"petf_persona_{asset_kind}.png"
                if cand.is_file():
                    p = cand; ai_asset = True; break
            if p is None:
                ai_mode = False
                key = normal_key
                if key in self._sprite_cache:
                    return self._sprite_cache[key]
        if p is None:
            for r in self.roots:
                cand = r / "docs" / "images" / f"petf_{name}.png"
                if cand.is_file():
                    p = cand; break
            if p is None and name != "idle":
                p = self._find("idle")
        if p is None:
            if len(self._sprite_cache) > 32:
                self._sprite_cache.clear()
            self._sprite_cache[key] = None
            return None
        try:
            im = Image.open(p).convert("RGBA")
            if ai_asset:
                try:
                    li = self._apply_legwear(im)
                    if li is not None and li.getchannel("A").getbbox():
                        im = li
                except Exception:
                    pass
            else:
                try:
                    im = self._apply_persona(im, use_sprite)
                except Exception:
                    # 换装/丝袜叠加异常时退回原服装图，绝不让分身凭空消失
                    im = Image.open(p).convert("RGBA")
        except Exception:
            # 最后兜底：直接读取 AI 人格立绘或原版 idle，保证永远有图可渲染
            im = None
            for fbname in (f"petf_persona_{asset_kind}.png", "petf_idle.png"):
                for r in self.roots:
                    cand = r / "docs" / "images" / fbname
                    if cand.is_file():
                        try:
                            im = Image.open(cand).convert("RGBA")
                        except Exception:
                            im = None
                        break
                if im is not None:
                    break
        if im is not None and not im.getchannel("A").getbbox():
            # 空透明图同样回退，避免出现“人没了”
            for fbname in (f"petf_persona_{asset_kind}.png", "petf_idle.png"):
                for r in self.roots:
                    cand = r / "docs" / "images" / fbname
                    if cand.is_file():
                        try:
                            im2 = Image.open(cand).convert("RGBA")
                            if im2.getchannel("A").getbbox():
                                im = im2
                        except Exception:
                            pass
                        break
        if im is not None and scene:
            try:
                im = self._compose_scene(im, scene)
            except Exception:
                pass
        if len(self._sprite_cache) >= 32:
            # 服装×发色×袜类×动作组合很多，限制单分身缓存，避免越点越占内存
            for old_key in list(self._sprite_cache.keys())[:16]:
                self._sprite_cache.pop(old_key, None)
        self._sprite_cache[key] = im
        return im

    def _load_prop(self, name):
        if name in self._prop_cache:
            return self._prop_cache[name]
        im = None
        for r in self.roots:
            cand = r / "docs" / "images" / f"petf_prop_{name}.png"
            if cand.is_file():
                try:
                    im = Image.open(cand).convert("RGBA")
                except Exception:
                    im = None
                break
        if im is not None:
            bb = im.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox()
            if bb:
                im = im.crop(bb)
        self._prop_cache[name] = im
        return im

    def _paste_prop(self, canvas, prop_name, cx, bottom, height, flip=False):
        im = self._load_prop(prop_name)
        if im is None or im.height <= 0:
            return
        k = height / float(im.height)
        w = max(1, int(round(im.width * k)))
        h = max(1, int(round(height)))
        im2 = im.resize((w, h), Image.LANCZOS)
        if flip:
            im2 = im2.transpose(Image.FLIP_LEFT_RIGHT)
        canvas.alpha_composite(im2, (int(round(cx - w / 2.0)), int(round(bottom - h))))

    def _compose_scene(self, base, scene):
        """把分身的 AI 人格立绘与透明猫猫/小鸟道具合成为专属场景立绘。"""
        if base is None or Image is None:
            return base
        W, H = 600, 600
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        b = base.copy()
        bb = b.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox()
        if bb:
            b = b.crop(bb)
        k = min(460.0 / max(1, b.height), 486.0 / max(1, b.width))
        bw = max(1, int(round(b.width * k)))
        bh = max(1, int(round(b.height * k)))
        b = b.resize((bw, bh), Image.LANCZOS)
        canvas.alpha_composite(b, (300 - bw // 2, 546 - bh))
        # (道具名, 中心x, 底部y, 高度, 是否翻转)
        cfg = {
            "cat_hug": [("cat_orange", 300, 596, 176, False), ("cat_ragdoll", 116, 590, 158, False),
                        ("cat_cow", 490, 590, 150, True)],
            "cat_pat": [("cat_ragdoll", 112, 592, 176, False), ("cat_cow", 492, 592, 168, True)],
            "cat_raise": [("cat_loaf", 300, 100, 96, False), ("cat_ragdoll", 112, 592, 166, False),
                          ("cat_orange", 490, 592, 160, True)],
            "cat_head": [("cat_loaf", 300, 101, 94, False), ("cat_orange", 112, 592, 166, False),
                         ("cat_cow", 492, 592, 160, True)],
            "cat_around": [("cat_orange", 108, 592, 164, False), ("cat_cow", 494, 592, 160, True),
                           ("cat_ragdoll", 300, 598, 184, False)],
            "cat_bird": [("bird", 398, 310, 84, False), ("cat_ragdoll", 488, 592, 170, True),
                         ("cat_orange", 112, 592, 156, False)],
            "cat_beach": [("cat_orange", 104, 592, 158, False), ("cat_cow", 496, 592, 154, True),
                          ("cat_ragdoll", 300, 598, 168, False), ("bird", 420, 290, 74, True)],
            "castle": [("cat_ragdoll", 300, 598, 176, False), ("cat_orange", 108, 592, 158, False)],
            "library": [("cat_loaf", 300, 101, 94, False), ("cat_orange", 114, 592, 160, False),
                        ("cat_ragdoll", 492, 592, 172, True)],
            "ocean": [("cat_ragdoll", 490, 592, 166, True), ("cat_orange", 110, 592, 158, False),
                      ("bird", 188, 326, 76, False)],
            "dungeon": [("cat_cow", 108, 592, 166, False), ("cat_orange", 494, 592, 162, True)],
            "school": [("cat_cow", 108, 592, 164, False), ("cat_ragdoll", 492, 592, 168, True),
                       ("bird", 400, 300, 70, False)],
            "forest": [("cat_orange", 110, 592, 160, False), ("cat_ragdoll", 492, 592, 168, True),
                       ("bird", 196, 314, 82, False)],
            "beach_sunset": [("cat_ragdoll", 300, 598, 176, False), ("cat_orange", 106, 592, 156, False),
                             ("cat_cow", 496, 592, 154, True), ("bird", 426, 290, 72, True)],
        }.get(scene, [])
        for prop_name, cx, bottom, height, flip in cfg:
            self._paste_prop(canvas, prop_name, cx, bottom, height, flip)
        return canvas

    def _find(self, name):
        for r in self.roots:
            cand = r / "docs" / "images" / f"petf_{name}.png"
            if cand.is_file():
                return cand
        return None

    def _apply_persona(self, im, sprite):
        """改发色（银/粉/棕）+ 轻微换装色调；不是简单整图染色，保留原立绘细节。"""
        if np is None:
            return im
        arr = np.asarray(im).astype(np.uint8)
        if arr.shape[2] < 4:
            return im
        rgb = arr[:, :, :3].copy()
        alpha = arr[:, :, 3]
        # 先中和绿幕残留偏绿，避免发丝/裙边留下青绿色杂边
        greenish = rgb[:, :, 1].astype(np.int16) > np.maximum(rgb[:, :, 0], rgb[:, :, 2]).astype(np.int16)
        if greenish.any():
            gmax = np.maximum(rgb[:, :, 0], rgb[:, :, 2])[greenish]
            rgb[greenish] = np.stack([rgb[:, :, 0][greenish], gmax, rgb[:, :, 2][greenish]], axis=1)
        hsv = np.asarray(Image.fromarray(rgb, "RGB").convert("HSV")).copy()
        h = hsv[:, :, 0].astype(np.int16)
        s = hsv[:, :, 1].astype(np.int16)
        v = hsv[:, :, 2].astype(np.int16)
        H, W = h.shape
        yy = np.arange(H)[:, None]
        # 角色实际外框：只在“头部区域”识别头发，避免把法杖金饰、耳环、衣裙金边一起染黑。
        ys0, xs0 = np.where(alpha > 24)
        if len(ys0) == 0:
            return im
        y0, y1 = int(ys0.min()), int(ys0.max())
        x0, x1 = int(xs0.min()), int(xs0.max())
        bh0, bw0 = max(1, y1 - y0), max(1, x1 - x0)
        Yg, Xg = np.ogrid[:H, :W]
        zone = yy <= (y0 + bh0 * (0.56 if self.kind != "book" else 0.62))
        # 金发包含高光（低饱和浅金）和阴影/发髻（更偏橙红、更暗的金），
        # 旧范围只认 h15~58 的高亮金，右侧发髻/鬓发会漏成一块黄色，看起来像戴了黑假发。
        mask_core = (h >= 4) & (h <= 62) & (s >= 68) & (v >= 90) & zone
        mask_light = (h >= 6) & (h <= 68) & (s >= 24) & (v >= 150) & zone
        mask = mask_core | mask_light
        # 精确定位左右眼：取脸中部“饱和虹膜色（蓝/紫眼）+ 深色瞳孔/睫毛”连通块中最大的两块。
        # 旧做法按暗像素分位数会把右侧鬓发算成右眼，眼部保护区过大，把鬓发扣成一条黄色。
        eye_sep = 0.0
        face_cx, eye_cy = (x0 + x1) / 2.0, y0 + bh0 * 0.325
        eye_protect = np.zeros((H, W), dtype=bool)
        try:
            from scipy import ndimage as _ndi
            eye_zone = (alpha > 150) & (Yg > y0 + bh0 * 0.20) & (Yg < y0 + bh0 * 0.43)
            iris_col = ((h >= 110) & (h <= 190) & (s >= 40) & (v >= 55)) | (v < 85)
            em = eye_zone & iris_col
            em = _ndi.binary_opening(em, iterations=1)
            elbl, en = _ndi.label(em)
            blobs = []
            if en:
                objs = _ndi.find_objects(elbl)
                for bi in range(1, en + 1):
                    sl = objs[bi - 1]
                    if sl is None:
                        continue
                    area = int((elbl[sl] == bi).sum())
                    if area >= 60:
                        cy_, cx_ = _ndi.center_of_mass(elbl == bi)
                        blobs.append((area, float(cx_), float(cy_)))
            blobs.sort(reverse=True)
            # 只取同一水平带、相距明显的左右两块
            pair = None
            for i in range(min(len(blobs), 4)):
                for j in range(i + 1, min(len(blobs), 5)):
                    a1, x1_, y1_ = blobs[i]; a2, x2_, y2_ = blobs[j]
                    if abs(y1_ - y2_) <= bh0 * 0.09 and abs(x1_ - x2_) >= bw0 * 0.10:
                        pair = ((x1_, y1_), (x2_, y2_))
                        break
                if pair:
                    break
            if pair:
                (c1, cy1_), (c2, cy2_) = pair
                face_cx = float((c1 + c2) / 2.0)
                eye_cy = float((cy1_ + cy2_) / 2.0)
                eye_sep = float(abs(c2 - c1))
                rx_eye = max(10.0, eye_sep * 0.28)
                ry_eye = max(9.0, eye_sep * 0.26)
                for cx_, cy_ in pair:
                    eye_protect |= (((Xg - cx_) / rx_eye) ** 2 + ((Yg - cy_) / ry_eye) ** 2) < 1.0
        except Exception:
            pass
        if not eye_protect.any():
            eye_dx = max(4.0, bw0 * 0.14)
            rx_eye = max(10.0, bw0 * 0.10)
            ry_eye = max(9.0, bh0 * 0.06)
            eye_protect = ((((Xg - (face_cx - eye_dx)) / rx_eye) ** 2 + ((Yg - eye_cy) / ry_eye) ** 2) < 1.0) | \
                          ((((Xg - (face_cx + eye_dx)) / rx_eye) ** 2 + ((Yg - eye_cy) / ry_eye) ** 2) < 1.0)
            eye_sep = max(8.0, eye_dx * 2.0)
        # 椭圆只圈住眼睛中心，用于“排除眼睛连通块”，不再直接扣掉主发区的刘海
        # 脸部皮肤不参与染发：用双眼位置限定“下半张脸椭圆”，而不是全靠颜色阈值。
        # 旧颜色阈值把深肤色/腮红/额前皮肤漏进来，染黑后整张脸/额头会发黑像黑头盔。
        face_oval = ((((Xg - face_cx) / max(10.0, eye_sep * 0.65)) ** 2
                      + ((Yg - (eye_cy + eye_sep * 0.55)) / max(10.0, eye_sep * 0.72)) ** 2) < 1.0)
        skin = (h >= 2) & (h <= 34) & (s >= 10) & (s <= 172) & (v >= 115)
        mask &= ~(face_oval & skin & (Yg > eye_cy - eye_sep * 0.10))
        # 脖子/耳朵等脸部外的暖肤色也保护掉（只保护低饱和肤色，不误保护高饱和的橙金鬓发）
        neck_skin = (h >= 3) & (h <= 26) & (s >= 12) & (s <= 92) & (v >= 145) & (Yg > y0 + bh0 * 0.25)
        mask &= ~neck_skin
        # 连通域过滤：头发是连在头顶主发区的一整片；眼睛、脸皮肤、法杖金饰等孤立暖色块不染。
        # 但部分鬓发/发髻被耳廓/衣领隔开不与头顶相连，只要面积够大且中心在脸部椭圆外就保留。
        try:
            from scipy import ndimage as _ndi
            lbl, n_lbl = _ndi.label(mask)
            if n_lbl > 1:
                seed = mask & (Yg < y0 + bh0 * 0.30)
                keep = set(np.unique(lbl[seed]).tolist()) - {0}
                objs = _ndi.find_objects(lbl)
                for bi in range(1, n_lbl + 1):
                    if bi in keep or objs[bi - 1] is None:
                        continue
                    sl = objs[bi - 1]
                    comp = (lbl[sl] == bi)
                    area = int(comp.sum())
                    if area < 120:
                        continue
                    ys_c, xs_c = np.where(comp)
                    cy_c = float(ys_c.mean()) + sl[0].start
                    cx_c = float(xs_c.mean()) + sl[1].start
                    if not face_oval[int(min(H - 1, max(0, cy_c))), int(min(W - 1, max(0, cx_c)))]:
                        keep.add(bi)
                if keep:
                    mask = np.isin(lbl, list(keep))
        except Exception:
            pass
        # 只改较实像素，避免半透明抗锯齿边缘被染成杂色光边；残留的半透明边统一去色
        mask &= (alpha >= 150)
        hair = self.hair_color
        if hair == "silver":
            h[mask] = 158; s[mask] = np.clip(s[mask] * 0.16, 12, 46); v[mask] = np.clip(v[mask] * 1.04, 0, 255)
        elif hair == "pink":
            h[mask] = 225; s[mask] = np.clip(s[mask] * 1.05, 80, 170); v[mask] = np.clip(v[mask] * 1.02, 0, 255)
        elif hair == "brown":
            h[mask] = 11; s[mask] = np.clip(s[mask] * 0.95, 70, 140); v[mask] = np.clip(v[mask] * 0.52, 30, 160)
        elif hair == "black":
            # 保留明暗层次：旧版 v*0.24 上限 80 把整头压成一块死黑，像戴了黑头套；
            # 改成 34~112 的深灰黑渐变，发丝高光仍能看见。
            h[mask] = 0; s[mask] = np.clip(s[mask] * 0.10, 5, 22); v[mask] = np.clip(34 + v[mask] * 0.30, 34, 112)
        elif hair == "azure":
            h[mask] = 148; s[mask] = np.clip(s[mask] * 0.95, 85, 170); v[mask] = np.clip(v[mask] * 1.06, 0, 255)
        elif hair == "ice":
            h[mask] = 136; s[mask] = np.clip(s[mask] * 0.22, 10, 52); v[mask] = np.clip(v[mask] * 1.14, 0, 255)
        elif hair == "violet":
            h[mask] = 198; s[mask] = np.clip(s[mask] * 0.86, 72, 162); v[mask] = np.clip(v[mask] * 0.86, 0, 255)
        elif hair == "orange":
            h[mask] = 16; s[mask] = np.clip(s[mask] * 1.02, 95, 185); v[mask] = np.clip(v[mask] * 1.06, 0, 255)
        elif hair == "mint":
            h[mask] = 72; s[mask] = np.clip(s[mask] * 0.58, 40, 120); v[mask] = np.clip(v[mask] * 1.02, 0, 255)
        hsv[:, :, 0] = h.astype(np.uint8); hsv[:, :, 1] = s.astype(np.uint8); hsv[:, :, 2] = v.astype(np.uint8)
        rgb2 = np.asarray(Image.fromarray(hsv, "HSV").convert("RGB")).astype(np.float32)
        # 轻微整体色调，让服装/氛围也略有差异
        tint = np.array(self.p.get("tint", (255, 255, 255)), dtype=np.float32) / 255.0
        rgb2 = np.clip(rgb2 * (0.82 + 0.18 * tint), 0, 255)
        out = np.dstack([rgb2.astype(np.uint8), alpha])
        # 丝袜/裤袜/渔网袜统一交给独立叠加层处理，支持全部服装组合
        img = Image.fromarray(out, "RGBA")
        try:
            li = self._apply_legwear(img)
            if li is not None and li.getchannel("A").getbbox():
                img = li
        except Exception:
            pass
        # 体型：更高/更小 + 宽窄差
        w = max(1, int(round(img.width * self.p.get("width", 1.0))))
        hh = max(1, int(round(img.height * self.p.get("body", 1.0))))
        return img.resize((w, hh), Image.LANCZOS)

    def _sprite_img(self, sprite, facing, sx=1.0, sy=1.0, ang=0.0):
        key = (sprite, facing, round(float(sx), 2), round(float(sy), 2), round(float(ang), 1))
        if key in self._photo:
            return self._photo[key]
        im = self._raw(sprite)
        if im is None:
            return None
        # 透明色键窗口只认二值 alpha：先阈值化，避免绿幕残留/半透明雾边形成方块
        im = im.copy()
        im.putalpha(im.getchannel("A").point(lambda v: 255 if v >= 112 else 0))
        # 裁掉透明边后缩放到目标高度
        bbox = im.getchannel("A").point(lambda a: 255 if a > 10 else 0).getbbox()
        if bbox:
            im = im.crop(bbox)
        tw = max(1, int(round(im.width * self._h / im.height)))
        im = im.resize((tw, self._h), Image.LANCZOS)
        if facing < 0:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        if abs(sx - 1.0) > 0.005 or abs(sy - 1.0) > 0.005:
            im = im.resize((max(1, int(round(im.width * sx))), max(1, int(round(im.height * sy)))), Image.LANCZOS)
        if abs(ang) > 0.1:
            im = im.rotate(ang, resample=Image.BICUBIC, expand=True)
        ph = ImageTk.PhotoImage(im)
        if len(self._photo) >= 32:
            self._photo.clear()
        self._photo[key] = ph
        return ph

    # ------------------------------------------------------------------ window
    def _clamp_pos(self):
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        self.x = max(0.0, min(float(max(0, sw - self._win_w)), self.x))
        self.y = max(0.0, min(float(max(0, sh - self._win_h)), self.y))

    def show(self):
        if Image is None or ImageTk is None:
            return False
        if self.win is not None:
            try:
                self.win.deiconify(); self.win.lift(); return True
            except Exception:
                pass
        self.win = tk.Toplevel(self.master)
        self.win.overrideredirect(True)
        try:
            self.win.attributes("-topmost", True)
        except Exception:
            pass
        try:
            self.win.attributes("-transparentcolor", WINDOW_KEY)
        except Exception:
            pass
        self.win.configure(bg=WINDOW_KEY)
        self.canvas = tk.Canvas(self.win, width=self._win_w, height=self._win_h, bg=WINDOW_KEY,
                                highlightthickness=0, bd=0, cursor="hand2")
        self.canvas.pack()
        self.item = self.canvas.create_image(self._win_w // 2, self._win_h // 2, anchor="center")
        for w in (self.win, self.canvas):
            w.bind("<ButtonPress-1>", self._press)
            w.bind("<B1-Motion>", self._motion)
            w.bind("<ButtonRelease-1>", self._release)
            w.bind("<Button-3>", self._menu)
        self._alive = True
        self._set_state("idle", 3.0)
        self._place()
        self._tick()
        return True

    def hide(self):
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
        if self._bub_win is not None:
            try:
                self._bub_win.destroy()
            except Exception:
                pass
        self.win = None; self.canvas = None; self.item = None
        self._bub_win = None; self._bub_cv = None; self._bub_text = None; self._bub_shown = None

    def destroy(self):
        self.hide()

    def _place(self):
        if self.win is None:
            return
        try:
            self.win.geometry(f"{self._win_w}x{self._win_h}+{int(round(self.x))}+{int(round(self.y))}")
        except Exception:
            pass

    def _recompute_size(self):
        """按布局尺寸 × 个人自定义倍率重算可见高度和窗口大小。"""
        h = round(self.scale_px * 0.90 * self.custom_scale)
        self._h = int(max(64, min(560, h)))
        base_w = int(round(self.scale_px * 1.25 * self.custom_scale))
        self._win_w = max(base_w, int(round(self._h * 1.15)), 80)
        self._win_h = self._h + 26
        if self.canvas is not None:
            try:
                self.canvas.configure(width=self._win_w, height=self._win_h)
            except Exception:
                pass

    def set_scale(self, scale_px):
        self.scale_px = int(scale_px)
        self._recompute_size()
        self._photo.clear()
        self._clamp_pos(); self._place()

    def set_custom_scale(self, factor, announce=True):
        """右键自定义人物大小：factor 为相对默认大小的倍率（0.4~2.5）。"""
        try:
            factor = float(factor)
        except Exception:
            return False
        factor = max(0.4, min(2.5, factor))
        # 以脚底中心为锚点缩放，避免人物突然跳走
        cx = self.x + self._win_w / 2.0
        by = self.y + self._win_h
        self.custom_scale = factor
        self._recompute_size()
        self.x = cx - self._win_w / 2.0
        self.y = by - self._win_h
        self._clamp_pos()
        self._photo.clear()
        self._place()
        try:
            self._render(time.monotonic())
        except Exception:
            pass
        if announce:
            self._say(f"调整成 {int(round(factor * 100))}% 大小啦～", 3.2)
        return True

    # ------------------------------------------------------------------ behaviour
    def _say(self, text, sec=4.0):
        """在当前分身头顶显示自己的气泡，不借用主体艾莉西亚的气泡。"""
        self._bub_text = f"{self.p['name']}：{text}"
        dur = max(1.2, float(sec))
        self._bub_until = time.monotonic() + dur
        try:
            self._update_bubble(time.monotonic())
        except Exception:
            pass
        # 独立兜底定时器：即使分身渲染/动画异常，气泡也必须到点自动消失，绝不残留窗口
        try:
            self.master.after(int(dur * 1000) + 150, self._expire_bubble_safe)
        except Exception:
            pass

    def _expire_bubble_safe(self):
        try:
            if time.monotonic() + 0.03 < self._bub_until:
                return
            self._bub_text = ""
            b = getattr(self, "_bub_win", None) or getattr(self, "_bubble_win", None)
            if b is not None:
                try:
                    if b.winfo_exists():
                        b.withdraw()
                except Exception:
                    pass
        except Exception:
            pass

    def _make_bubble(self):
        try:
            b = tk.Toplevel(self.master)
            b.withdraw()
            b.overrideredirect(True)
            try: b.attributes("-topmost", True)
            except Exception: pass
            try: b.attributes("-alpha", 0.90)
            except Exception: pass
            try: b.wm_attributes("-transparentcolor", WINDOW_KEY)
            except Exception: pass
            b.configure(bg=WINDOW_KEY)
            cv = tk.Canvas(b, width=10, height=10, bg=WINDOW_KEY, highlightthickness=0, bd=0)
            cv.pack()
            self._bub_win = b; self._bub_cv = cv; self._bub_shown = None
            self._make_click_through(b)
        except Exception:
            self._bub_win = None; self._bub_cv = None

    def _make_click_through(self, win):
        if not sys.platform.startswith("win"):
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            GWL_EXSTYLE = -20
            add = 0x00000020 | 0x08000000 | 0x00000080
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

    def _render_bubble(self, text):
        cv = self._bub_cv
        if cv is None:
            return
        try:
            cv.delete("all")
            font = ("Microsoft YaHei", 10, "bold")
            tid = cv.create_text(0, 0, text=text, fill="#ffffff", font=font, anchor="nw",
                                 justify="center", width=240)
            bx1, by1, bx2, by2 = cv.bbox(tid)
            tw, th = max(1, bx2 - bx1), max(1, by2 - by1)
            pad_x, pad_y, tail = 12, 7, 6
            bw, bh = int(tw + pad_x * 2), int(th + pad_y * 2)
            m = 2
            ww, wh = bw + m * 2, bh + tail + m * 2
            cv.configure(width=ww, height=wh)
            cv.coords(tid, m + pad_x - bx1, m + pad_y - by1)
            r = min(bh / 2.0, 10.0)
            x0, y0, x1, y1 = m, m, m + bw, m + bh
            pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
                   x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
            cv.create_polygon(pts, smooth=True, splinesteps=12, fill="#12151b", outline="#39414f",
                              width=1, tags="bg")
            cx = x0 + bw / 2.0
            cv.create_polygon(cx - 5, y1 - 1, cx + 5, y1 - 1, cx, y1 + tail + 1,
                              fill="#12151b", outline="#12151b", tags="bg")
            cv.tag_raise(tid)
            self._bub_w, self._bub_h = ww, wh
        except Exception:
            pass

    def _update_bubble(self, now):
        if self._bub_text is None or now >= self._bub_until:
            self._bub_text = None
            if self._bub_win is not None:
                try: self._bub_win.withdraw()
                except Exception: pass
            return
        if self.win is None:
            return
        if self._bub_win is None or not self._bub_win.winfo_exists():
            self._make_bubble()
        if self._bub_cv is None:
            return
        if self._bub_shown != self._bub_text:
            self._bub_shown = self._bub_text
            self._render_bubble(self._bub_text)
        try:
            sw = self.master.winfo_screenwidth()
            sh = self.master.winfo_screenheight()
            x = self.x + (self._win_w - self._bub_w) / 2.0
            x = max(2.0, min(float(sw - self._bub_w - 2), x))
            y = self.y - self._bub_h - 2
            if y < 2:
                y = min(float(sh - self._bub_h - 2), self.y + self._win_h + 2)
            geo = f"+{int(round(x))}+{int(round(y))}"
            self._bub_win.geometry(geo)
            # 画布 resize 会在空闲时改写窗口几何，这里先让布局落定再定位一次，保证气泡立刻贴到分身旁
            try:
                self._bub_win.update_idletasks()
            except Exception:
                pass
            self._bub_win.geometry(geo)
            if not self._bub_win.winfo_viewable():
                self._bub_win.deiconify()
            self._bub_win.tkraise()
        except Exception:
            pass

    def _set_state(self, state, dur=None, facing=None):
        self._state = state
        self._state_t0 = time.monotonic()
        self._state_dur = dur if dur is not None else 4.0
        if facing is not None:
            self._facing = 1 if facing >= 0 else -1

    def speak_random(self, key):
        if key == "idle" and self.p.get("lines100"):
            lines = self.p["lines100"]
        else:
            lines = self.p.get(key) or self.p.get("lines100") or self.p.get("idle") or ["…"]
        self._say(random.choice(lines), 4.0)

    def play_action(self, act="wave"):
        if not self._alive:
            return False
        if act == "sleep":
            self.start_nap()
            return True
        dur = {"wave": 3.2, "happy": 3.2, "pat": 3.0, "tea": 6.0, "coffee": 6.0, "eat": 6.0,
               "spin": 3.8, "look": 3.2}.get(act, 9.0 if act in CLONE_SCENE_DEFS else 3.0)
        self._set_state(act, dur, facing=random.choice((-1, 1)))
        self._moving = None
        self._next_nap_at = max(self._next_nap_at, time.monotonic() + 20.0)
        if act in ("wave", "happy"):
            self.speak_random("greet" if random.random() < 0.5 else "idle")
        elif act in ("tea", "coffee", "eat"):
            self.speak_random(act)
        elif act == "pat":
            self.speak_random("pat")
        elif act in CLONE_SCENE_DEFS:
            self._say(random.choice(CLONE_SCENE_DEFS[act][1]), 4.2)
        return True

    def _profile(self):
        if not hasattr(self, "_behavior") or self._behavior is None:
            self._behavior = behavior_for(self.kind, self.p)
        return self._behavior

    def start_nap(self, dur=None):
        """按性格打盹：慵懒/文静角色更容易困，活泼角色偶尔午睡。"""
        prof = self._profile()
        if dur is None:
            dur = random.uniform(*prof.get("nap_len", (9, 15)))
        now = time.monotonic()
        self._moving = None
        self._chat_peer = None
        self._set_state("sleep", float(dur))
        self._next_nap_at = now + float(dur) + random.uniform(*prof.get("nap_gap", (45, 90)))
        lines = self.p.get("sleep")
        if not lines:
            base_kind = self.p.get("base_kind", self.kind)
            if base_kind == "lazy":
                lines = ["呼噜…再睡五分钟…就五分钟…", "唔…别吵，我在梦里吃热可可…"]
            elif base_kind in ("book", "frost", "calm"):
                lines = ["……稍微眯一会儿。", "安静的地方最适合小睡…"]
            else:
                lines = ["呼…困了，先眯一小会儿。", "眼皮好重…就睡一下下…"]
        self._say(random.choice(lines), min(3.8, max(2.0, dur * 0.5)))
        return True

    def _auto_think(self, now):
        """待机到点后的自主选择：按人格决定打盹、去海边/森林等场景、动作或散步。"""
        self._next_act = now + random.uniform(2.2, 5.5)
        prof = self._profile()
        if now >= self._next_nap_at:
            self.start_nap()
            return
        r = random.random()
        p_nap = float(prof.get("nap", 0.08))
        if r < p_nap:
            self.start_nap()
            return
        r -= p_nap
        p_scene = float(prof.get("scene", 0.24))
        if r < p_scene:
            scenes = prof.get("scenes") or list(CLONE_SCENE_DEFS)
            self.play_action(random.choice(scenes))
            return
        r -= p_scene
        p_action = float(prof.get("action", 0.28))
        if r < p_action:
            actions = prof.get("actions") or ["wave", "happy", "look", "pat", "tea", "spin"]
            self.play_action(random.choice(actions))
            return
        r -= p_action
        p_move = float(prof.get("move", 0.25))
        if r < p_move:
            self.start_walk(run=random.random() < float(prof.get("run", 0.25)))
            return
        r -= p_move
        if r < 0.12:
            opts = [k for k in CLONE_OUTFIT_ORDER if k != self.outfit and self._outfit_available(k)]
            if opts:
                fav = self.p.get("favorite_outfit")
                pick = fav if (fav in opts and random.random() < 0.6) else random.choice(opts)
                self.set_outfit(pick, announce=False)
                self._set_state("happy", 3.2)
                self._say(f"换上了「{CLONE_OUTFITS[pick][0]}」～", 3.2)
                self._next_act = now + random.uniform(5.0, 9.0)
                return
        self.speak_random("idle")
        self._set_state("idle", 2.5)

    def start_walk(self, run=False):
        sw = self.master.winfo_screenwidth()
        direction = random.choice((-1, 1))
        if self.x < 60: direction = 1
        if self.x > sw - self._win_w - 60: direction = -1
        dist = random.uniform(120, 300)
        tx = max(6.0, min(float(sw - self._win_w - 6), self.x + direction * dist))
        dur = max(2.0, min(5.0, dist / (150.0 if run else 78.0)))
        self._set_state("run" if run else "walk", dur + 0.3, facing=-1 if direction > 0 else 1)
        self._moving = {"x0": self.x, "x1": tx, "t0": time.monotonic(), "dur": dur}
        if random.random() < 0.35:
            self.speak_random("play")

    def set_persona(self, kind):
        """切换人格/发型/体型/性格（原地切换，动作保留）。"""
        if kind not in PERSONAS:
            return False
        old_kind = self.kind
        changed = (kind != old_kind)
        if changed:
            self.kind = kind; self.p = PERSONAS[kind]
            self.outfit = self.p.get("outfit", "classic")
            self.hair_color = self.p.get("hair", "gold")
            self.legwear = "none"
            self._behavior = behavior_for(kind, self.p)
            now = time.monotonic()
            self._next_nap_at = now + random.uniform(*self._behavior.get("nap_gap", (45, 90)))
        self._photo.clear(); self._sprite_cache.clear()
        self._state = "idle"; self._n = 0; self._state_t0 = time.monotonic(); self._state_dur = 2.5
        self._moving = None; self._chat_peer = None
        self._recompute_size()
        self._clamp_pos(); self._place()
        # 切换后立即强制重绘一帧并抬到最前，避免旧图被清掉后窗口空白到下一拍
        try:
            self._render(time.monotonic())
            if self.win is not None:
                self.win.lift()
        except Exception:
            pass
        if not self._photo:
            # 极端情况下直接兜底加载：AI 人格立绘或原版 idle，保证切换后立刻有人
            try:
                im = self._raw("idle")
                if im is None:
                    for r in self.roots:
                        cand = r / "docs" / "images" / "petf_idle.png"
                        if cand.is_file():
                            im = Image.open(cand).convert("RGBA"); break
                if im is not None and self.canvas is not None:
                    ph = ImageTk.PhotoImage(im.resize((max(1, int(im.width * self._h / max(1, im.height))), self._h), Image.LANCZOS))
                    self._photo[("fallback",)] = ph
                    self.canvas.itemconfigure(self.item, image=ph)
            except Exception:
                pass
        if changed and callable(self.on_persona_change):
            try:
                self.on_persona_change(old_kind, kind)
            except Exception:
                pass
        if changed:
            self._say(f"人格切换——{self.p['title']} · {self.p['name']}，见过主人。")
        else:
            self._say(f"现在是 {self.p['title']} · {self.p['name']} 哦，已经站好等你啦～", 3.0)
        return True

    def randomize_acgn(self):
        """随机组合一套 ACGN 属性人设（发型/发色/服装/种族/性格/COS/语录）。"""
        key = make_acgn_persona()
        self.set_persona(key)
        return key

    def _outfit_available(self, key):
        if key == "classic":
            return True
        if key not in CLONE_OUTFITS:
            return False
        sprite = CLONE_OUTFITS[key][1]
        return any((r / "docs" / "images" / f"petf_{sprite}.png").is_file() for r in self.roots)

    def set_outfit(self, key, announce=True):
        """更换服装：全部分身共享同一套服装池，表情/台词仍保持各自人格口气。"""
        if key not in CLONE_OUTFITS or not self._outfit_available(key):
            return False
        changed = (key != self.outfit)
        self.outfit = key
        self._photo.clear(); self._sprite_cache.clear()
        try:
            self._render(time.monotonic())
        except Exception:
            pass
        if announce:
            label = CLONE_OUTFITS[key][0]
            if changed:
                lines = self.p.get("outfit_lines") or ["换上了「{outfit}」。"]
                self._say(random.choice(lines).format(outfit=label), 4.0)
            else:
                self._say(f"已经穿着「{label}」啦，主人再看看合不合身～", 3.2)
        return True

    def set_hair_color(self, key, announce=True):
        """独立更换发色，可叠加在任意服装上。"""
        if key not in CLONE_HAIR_COLORS:
            return False
        changed = (key != self.hair_color)
        self.hair_color = key
        self._photo.clear(); self._sprite_cache.clear()
        try:
            self._render(time.monotonic())
        except Exception:
            pass
        if announce:
            if changed:
                self._say(f"换了个「{CLONE_HAIR_COLORS[key]}」的发色，主人觉得好看吗？", 3.8)
            else:
                self._say(f"现在就是「{CLONE_HAIR_COLORS[key]}」啦～", 3.0)
        return True

    def set_legwear(self, key, announce=True):
        """独立叠加黑丝/白丝/黑裤袜，可搭配任意服装。"""
        if key not in CLONE_LEGWEAR:
            return False
        changed = (key != self.legwear)
        self.legwear = key
        self._photo.clear(); self._sprite_cache.clear()
        try:
            self._render(time.monotonic())
        except Exception:
            pass
        if announce:
            if changed:
                self._say(f"换上了「{CLONE_LEGWEAR[key]}」～", 3.6)
            else:
                self._say(f"现在搭配的就是「{CLONE_LEGWEAR[key]}」～", 3.0)
        return True

    def _chat_line(self, peer: str) -> str:
        """按人格去选自己喜欢的聊天话题和口气。"""
        pool = self.p.get("chat") or ["{peer}，好呀，一起去玩！"]
        return random.choice(pool).format(peer=peer)

    def go_chat_with(self, tx: float, ty: float, peer_name: str):
        """自己散步去找喜欢的对象聊天（到地方后打招呼并回传对方）。"""
        if not self._alive:
            return
        sw = self.master.winfo_screenwidth()
        sh = self.master.winfo_screenheight()
        tx = max(6.0, min(float(sw - self._win_w - 6), float(tx)))
        ty = max(20.0, min(float(sh - self._win_h - 20), float(ty)))
        dist = abs(tx - self.x) + abs(ty - self.y) * 0.6
        run = dist > 260
        dur = max(1.4, min(5.5, dist / (150.0 if run else 84.0) + 0.3))
        self._set_state("run" if run else "walk", dur + 0.5, facing=-1 if tx > self.x else 1)
        self._moving = {"x0": self.x, "x1": tx, "y0": self.y, "y1": ty,
                        "t0": time.monotonic(), "dur": dur}
        self._chat_peer = peer_name
        self._next_act = time.monotonic() + random.uniform(6.0, 11.0)

    def respond_to_chat(self, from_name: str, line: str | None = None):
        """被别的分身/大肥鱼/主人搭话时，按自己的人格口气回应。返回说的话。"""
        if not self._alive:
            return ""
        self._set_state("wave", 3.2, facing=1)
        if not line:
            pool = self.p.get("reply") or ["{from_name}，好呀好呀，我们一起去！"]
            line = random.choice(pool).format(from_name=from_name)
        self._say(line, 4.2)
        return line

    def _tick(self):
        if not self._alive:
            return
        try:
            now = time.monotonic()
            self._n += 1
            if self._moving is not None:
                m = self._moving
                p = max(0.0, min(1.0, (now - m["t0"]) / max(0.1, m["dur"])))
                self.x = m["x0"] + (m["x1"] - m["x0"]) * p
                self.y = m["y0"] + (m["y1"] - m["y0"]) * p
                self._place()
                if p >= 1.0:
                    self._moving = None
                    peer = self._chat_peer
                    self._chat_peer = None
                    if peer:
                        self._clamp_pos(); self._place()
                        self._set_state("wave", 3.4, facing=1)
                        self._say(self._chat_line(peer), 4.4)
                        if callable(self.on_chat_done):
                            try:
                                self.on_chat_done(self.kind, peer)
                            except Exception:
                                pass
                        self._next_act = time.monotonic() + random.uniform(5.0, 9.0)
                    else:
                        self._set_state("idle", 2.5)
            elif now - self._state_t0 >= self._state_dur:
                if self._state == "idle" and now >= self._next_act:
                    self._auto_think(now)
                else:
                    self._set_state("idle", 2.5)
            try:
                self._render(now)
            except Exception:
                # 渲染出错不能拖累气泡过期清理
                pass
            try:
                self._update_bubble(now)
            except Exception:
                self._expire_bubble_safe()
            self._after_id = self.master.after(50, self._tick)
        except tk.TclError:
            self._alive = False
            self._expire_bubble_safe()
        except Exception:
            try:
                self._expire_bubble_safe()
                self._after_id = self.master.after(80, self._tick)
            except Exception:
                self._alive = False
                self._expire_bubble_safe()

    def _render(self, now):
        if self.canvas is None or self.item is None:
            return
        st = self._state
        n = self._n
        dx = dy = 0
        sx = sy = 1.0
        ang = 0.0
        if st == "walk":
            sprites = ["walk_1", "walk_2", "walk_3", "walk_4"]; idx = (n // 3) % 4
            dy = (0, -2, -4, -2)[idx]
            sy = (1.0, 0.994, 0.988, 0.994)[idx]
        elif st == "run":
            sprites = ["run_1", "run_2", "run_3", "run_4"]; idx = (n // 2) % 4
            dy = (0, -4, -8, -4)[idx]
            sy = (1.0, 0.992, 0.984, 0.992)[idx]
            sx = 1.025
        elif st in ("tea", "coffee", "eat"):
            sprites = [st, st, st, st]; idx = (n // 6) % 4
            dy = int(round(math.sin(now * 2.2) * 3))
            sy = 1.0 + 0.012 * math.sin(now * 2.2)
        elif st in CLONE_SCENE_DEFS:
            sprites = [st, st, st, st]; idx = (n // 6) % 4
            dy = int(round(math.sin(now * 2.0) * 3))
            sy = 1.0 + 0.012 * math.sin(now * 2.0)
        elif st == "pat":
            sprites = ["pat"] * 6; idx = (n // 2) % 6
            bump = abs(math.sin(now * 4.5))
            dy = 3
            sy = 1.0 - 0.035 * bump
            sx = 1.0 + 0.03 * bump
        elif st == "wave":
            sprites = ["happy"] * 6; idx = (n // 2) % 6
            bump = abs(math.sin(now * 5.0))
            dy = -int(round(bump * 7))
            dx = int(round(math.sin(now * 5.0) * 5))
            sx = 1.0 + 0.02 * bump
        elif st == "happy":
            sprites = ["happy"] * 6; idx = (n // 2) % 6
            bump = abs(math.sin(now * 5.0))
            dy = -int(round(bump * 11))
            sx = sy = 1.0 + 0.035 * bump
            ang = math.sin(now * 5.0) * 3.0
        elif st == "sleep":
            sprites = ["sleep"] * 4; idx = (n // 6) % 4
            dy = 2
            sy = 1.0 + 0.012 * math.sin(now * 1.6)
        elif st == "spin":
            sprites = ["happy", "happy", "walk_a", "walk_b"]; idx = (n // 2) % 4
            dx = int(round(math.sin(now * 6.0) * 8))
            ang = math.sin(now * 5.0) * 6.0
        elif st == "look":
            sprites = ["idle"] * 4; idx = (n // 5) % 4
            dx = int(round(math.sin(now * 2.4) * 8))
            sy = 1.0 + 0.01 * math.sin(now * 2.4)
        else:
            sprites = ["idle", "idle", "blink", "idle"]; idx = (n // 4) % 4
            dy = (0, 1, 2, 1)[idx]
            sy = (1.0, 0.996, 0.992, 0.996)[idx]
        name = sprites[idx % len(sprites)]
        facing = self._facing if st in ("walk", "run", "look") else 1
        ph = self._sprite_img(name, facing, sx, sy, ang)
        if ph is None:
            return
        try:
            self.canvas.coords(self.item, self._win_w // 2 + dx, self._win_h // 2 + dy)
            self.canvas.itemconfigure(self.item, image=ph)
        except Exception:
            pass

    # ------------------------------------------------------------------ mouse/menu
    def _press(self, ev):
        self._drag = (ev.x_root, ev.y_root, self.x, self.y)
        self._moved = False

    def _motion(self, ev):
        if not self._drag:
            return
        ox, oy, wx, wy = self._drag
        dx, dy = ev.x_root - ox, ev.y_root - oy
        if abs(dx) + abs(dy) > 4:
            self._moved = True
        self._moving = None
        self.x, self.y = wx + dx, wy + dy
        self._clamp_pos(); self._place()
        self._set_state("look", 1.5)

    def _release(self, ev):
        moved = self._moved; self._drag = None
        if not moved:
            act = random.choice(["wave", "happy", "pat", "look", "spin"])
            self.play_action(act)

    def _ask_custom_size(self):
        """非阻塞大小调节浮窗：拖动即时生效，失焦/超时自动关闭，不弹错误框。"""
        old = getattr(self, "_size_dlg", None)
        if old is not None:
            try:
                if old.winfo_exists():
                    old.destroy()
            except Exception:
                pass
        try:
            cur = int(round(self.custom_scale * 100))
            top = tk.Toplevel(self.master)
            top.title("自定义人物大小")
            top.overrideredirect(True)
            top.attributes("-topmost", True)
            top.configure(bg="#20232a")
            self._size_dlg = top
            lab = tk.Label(top, text=f"{self.p.get('name', '')} 大小 {cur}%（40~250）", bg="#20232a", fg="#ffffff", font=("Microsoft YaHei", 9, "bold"))
            lab.pack(padx=10, pady=(8, 2))

            def _on_move(v):
                try:
                    pct = int(float(v))
                    lab.configure(text=f"{self.p.get('name', '')} 大小 {pct}%（40~250）")
                    self.set_custom_scale(pct / 100.0, announce=False)
                except Exception:
                    pass

            sc = tk.Scale(top, from_=40, to=250, orient="horizontal", resolution=5, showvalue=False,
                          length=210, bg="#20232a", fg="#ffffff", troughcolor="#454b59", highlightthickness=0,
                          command=_on_move)
            sc.set(cur)
            sc.pack(padx=10, pady=2)
            btn = tk.Button(top, text="确定", width=8, command=lambda t=top: self._close_size_dlg(t),
                            bg="#e0a13b", fg="#1b1b1b", relief="flat", font=("Microsoft YaHei", 9, "bold"))
            btn.pack(pady=(2, 8))

            def _focus_out(ev):
                try:
                    top.after(180, lambda: self._close_size_dlg(top))
                except Exception:
                    pass
            top.bind("<FocusOut>", _focus_out)
            top.bind("<Escape>", lambda ev: self._close_size_dlg(top))
            # 放在分身旁边，8 秒无操作自动收起
            sw = self.master.winfo_screenwidth(); sh = self.master.winfo_screenheight()
            tx = int(max(8, min(sw - 260, self.x + self._win_w + 4)))
            ty = int(max(8, min(sh - 150, self.y + 20)))
            top.geometry(f"240x120+{tx}+{ty}")
            top.deiconify()
            top.after(8000, lambda t=top: self._close_size_dlg(t))
        except Exception:
            try:
                if "top" in locals():
                    top.destroy()
            except Exception:
                pass

    def _close_size_dlg(self, top=None):
        try:
            if top is None:
                top = getattr(self, "_size_dlg", None)
            if top is not None and top.winfo_exists():
                top.destroy()
        except Exception:
            pass
        self._size_dlg = None

    def _menu(self, ev):
        m = _dark_menu(self.win)
        m.add_command(label=f"当前：{self.p['title']} · {self.p['name']}", state="disabled")
        m.add_command(label=f"服装：{CLONE_OUTFITS.get(self.outfit, ('蓝白洋装',))[0]}　发色：{CLONE_HAIR_COLORS.get(self.hair_color, '原版金发')}　瞳色：{self.p.get('eyes', '金色')}　袜子：{CLONE_LEGWEAR.get(self.legwear, '原样')}", state="disabled")
        m.add_command(label=f"发型：{self.p.get('hairstyle', '原版发型')}　语录库：{len(self.p.get('lines100', []))} 条", state="disabled")
        sub = _dark_menu(m)
        for k in PERSONA_ORDER:
            label = ("● " if k == self.kind else "　") + PERSONAS[k]["title"] + " · " + PERSONAS[k]["name"]
            sub.add_command(label=label, command=lambda kk=k: self.set_persona(kk))
        m.add_cascade(label="切换人格 / 默认造型", menu=sub)
        m.add_command(label="随机 ACGN 人设", command=self.randomize_acgn)
        outfit_menu = _dark_menu(m)
        for k in CLONE_OUTFIT_ORDER:
            if not self._outfit_available(k):
                continue
            label = ("● " if k == self.outfit else "　") + CLONE_OUTFITS[k][0]
            if k == self.p.get("favorite_outfit"):
                label += "（最喜欢）"
            outfit_menu.add_command(label=label, command=lambda kk=k: self.set_outfit(kk))
        m.add_cascade(label="更换服装（通用）", menu=outfit_menu)
        hair_menu = _dark_menu(m)
        for k, lab in CLONE_HAIR_COLORS.items():
            hair_menu.add_command(label=("● " if k == self.hair_color else "　") + lab, command=lambda kk=k: self.set_hair_color(kk))
        m.add_cascade(label="更换发色（通用）", menu=hair_menu)
        leg_menu = _dark_menu(m)
        for k, lab in CLONE_LEGWEAR.items():
            leg_menu.add_command(label=("● " if k == self.legwear else "　") + lab, command=lambda kk=k: self.set_legwear(kk))
        m.add_cascade(label="丝袜 / 裤袜（通用）", menu=leg_menu)
        acts = _dark_menu(m)
        for key, label in (("wave", "挥手打招呼"), ("happy", "开心蹦跳"), ("pat", "害羞撒娇"), ("tea", "喝红茶"),
                           ("coffee", "喝咖啡"), ("eat", "吃小蛋糕"), ("look", "东张西望"), ("spin", "转圈圈"),
                           ("sleep", "打盹")):
            acts.add_command(label=label, command=lambda a=key: self.play_action(a))
        cat_menu = _dark_menu(acts)
        for key, (label, _lines) in CLONE_SCENE_DEFS.items():
            cat_menu.add_command(label=label, command=lambda a=key: self.play_action(a))
        acts.add_cascade(label="猫猫与意境场景…", menu=cat_menu)
        m.add_cascade(label="动作 / 表情", menu=acts)
        size_menu = _dark_menu(m)
        for pct, lab in ((75, "小 (75%)"), (100, "默认 (100%)"), (125, "大 (125%)"), (150, "特大 (150%)"), (180, "超大 (180%)")):
            size_menu.add_command(label=("● " if abs(self.custom_scale - pct / 100.0) < 0.02 else "　") + lab,
                                  command=lambda pp=pct: self.set_custom_scale(pp / 100.0))
        size_menu.add_separator()
        size_menu.add_command(label="自定义大小…", command=self._ask_custom_size)
        m.add_cascade(label=f"调整人物大小（当前 {int(round(self.custom_scale * 100))}%）", menu=size_menu)
        m.add_command(label="去散步", command=lambda: self.start_walk(False))
        m.add_command(label="去跑步", command=lambda: self.start_walk(True))
        m.add_separator()
        m.add_command(label="回到主人身边", command=self.come_home)
        m.add_command(label="收回这个分身", command=self.hide)
        try:
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            try:
                m.grab_release()
            except Exception:
                pass

    def set_home_target(self, x, y, move=True):
        """设置新的归位点；move=True 时同时沿 X/Y 两轴跑过去，避免只跑 X 导致全部叠在同一排。"""
        if not self._alive:
            return
        self._home = [float(x), float(y)]
        if not move:
            self.x, self.y = float(x), float(y)
            self._moving = None
            self._clamp_pos(); self._place()
            return
        dx, dy = float(x) - self.x, float(y) - self.y
        dist = abs(dx) + abs(dy) * 0.65
        dur = max(0.7, min(4.2, dist / 150.0 + 0.35))
        self._set_state("run", dur + 0.3, facing=-1 if dx > 0 else 1)
        self._moving = {"x0": self.x, "x1": float(x), "y0": self.y, "y1": float(y),
                        "t0": time.monotonic(), "dur": dur}

    def come_home(self):
        if not self._alive:
            return
        self.set_home_target(self._home[0], self._home[1], move=True)
