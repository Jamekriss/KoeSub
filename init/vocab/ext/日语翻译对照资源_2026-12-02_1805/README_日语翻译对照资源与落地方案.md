# 日语翻译对照词典 / 语料资源与落地方案

> 承接 `F:\AI\视频识别翻译选型_2026-12-01_1857\`：那轮的结论是「翻译乱翻的根因在识别层专名，不在翻译引擎」。本轮把「找词典 / 电子书让 AI 学习」这件事查清并落地。
> 落盘：`F:\AI\日语翻译对照资源_2026-12-02_1805\`　时间：2026-12-02

---

## 零、结论先行

1. **别找「日中对照电子书」。** 中文译本几乎全有版权，青空文库只有日文原文；唯一接近的开源物是 OpenSakura 轻小说对齐语料，但许可 `other`、上游权利不明、机翻生成，只能研究，不能拿去发布。而且小说文体跟动画字幕口语差太远。
2. **「喂词典让 AI 学习」是误解。** 把词典或 epub 丢给 GalTransl-7B / Sakura，权重不变，模型什么也没学会。真正生效的只有三条：字典注入（零成本、立即生效）、few-shot 检索（中）、LoRA 微调（重、要显卡）。
3. **词典有真货，已下载。** 12,716 条日中对照词库（Unlicense，可商用）+ 16,305 条 Tatoeba 日中句对（CC BY 2.0）已落在本目录，配套查询台、字典生成器、微调样本全部生成。
4. **优先级别搞反：术语表 > 字典 > 语料。** 上轮已实测：把 `ひかる` / `いのり` 在识别层修对，GalTransl 就不会翻出「神崎小光」「祈」。词典是兜底，不是解药。

---

## 一、资源清单（核实过链接与许可）

### A. 词典 / 词库

| 资源 | 内容 | 许可 | 下载 | 评价 |
|---|---|---|---|---|
| **Japanese-Chinese-thesaurus** | **12,716 条真·日中对照词库**，JSON/TXT，UTF-8 | **Unlicense（等同公有领域，可商用）** | https://github.com/lxl66566/Japanese-Chinese-thesaurus | **本轮已下**。唯一免费可商用的日中词库。缺点：混了教材语法条目，必须筛 |
| **JMnedict / ENAMDICT** | **约 74 万条日语专名**（人名/地名/作品名）+ 读音 + 正确汉字写法 | CC BY-SA 3.0/4.0 | https://www.edrdg.org/enamdict/ 、https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project | **最对症你场景的东西**：专名假名→正确汉字，直接修「上崎→神崎」「ひのり→日ノ里」这类 ASR 错误。日英为主，靠词形/读音用，不靠中文释义 |
| JMdict / EDICT / EDICT2 | 21.4 万条日英多语词条，每日更新 | CC BY-SA | https://www.edrdg.org/jmdict/edict.html ；JSON 版 https://github.com/scriptin/jmdict-simplified | 词形/读音/词性权威，可做表记融合。不是日中词典 |
| Kanjidic2 | 1.3 万汉字读音 | CC BY-SA | https://www.edrdg.org/kanjidic/kanjd2index.html | 辅助读音矫正 |
| Kaikki / Wiktionary 抽取 | 可抽日中释义 | CC BY-SA 4.0 | https://kaikki.org/dictionary/rawdata.html | 数据量大但要自己清洗，性价比低 |

> 现实：**没有**既开源、又可商用、又高质量的《日中中日辞典》电子版。商业词典（超级皇冠、小学馆等）的数据别碰。

### B. 平行语料（真正能「训练」的东西）

| 资源 | 规模 | 许可 | 链接 | 适合 |
|---|---|---|---|---|
| **Tatoeba 日中句对** | **本轮拼出 16,305 对**（249,014 日句 + 89,368 中句） | **CC BY 2.0** | https://tatoeba.org/ ；导出 https://downloads.tatoeba.org/exports/per_language/jpn/ 与 `.../cmn/` | **本轮已下**。口语短句，适合 few-shot 检索 / 小规模微调。注意中文混繁体 |
| JEC Basic Sentence Data | 5,304 句，日/英/中**人工翻译** | CC BY 3.0 | https://nlp.ist.i.kyoto-u.ac.jp/EN/index.php?JEC%20Basic%20Sentence%20Data （页面内 Excel 1MB） | 质量最高，量小、书面语、含 `X` 占位符。做评测集比做训练集合适 |
| **OPUS / OpenSubtitles v2018 ja-zh** | 影视字幕对齐句对，百万级 | **许可含糊**：语料研究免费，底层字幕由上传者提供、权利不清 | 老站 https://opus.nlpl.eu/legacy/ → 直链 https://object.pouta.csc.fi/OPUS-OpenSubtitles/v2018/moses/ja-zh.txt.zip | **文体最贴动画字幕**，但只能研究用，商用别碰 |
| OPUS / CCMatrix、WikiMatrix | ja-zh 百万级句对 | WikiMatrix CC BY-SA 4.0 | https://opus.nlpl.eu/datasets/CCMatrix 、https://opus.nlpl.eu/datasets/WikiMatrix | 百科/网页书面语，做大规模微调的合法主力 |
| OpenSakura LN ja-zh ALIGNED | 63.1 万行、7.53GB，轻小说日中对齐 | **license: other**，卡片要求「评估上游权利与再分发限制」 | https://huggingface.co/datasets/OpenSakura/OpenSakura-DS-260220-LN-ja-zh-ALIGNED-Eve | 最接近「双语电子书」的开源物。机翻生成、含成人内容、有错。**研究用** |
| Nexdata 中日平行语料 | 983 万句对 | **商业授权（付费）** | https://huggingface.co/datasets/Nexdata/Chinese-Japanese_Parallel_Corpus_Data | HF 上只有卡片，实际数据要买 |
| Itbanque ScreenTalk JA2ZH-XS | 约 1 万条日语语音 + 中文字幕，30 小时 | 需查 | https://huggingface.co/datasets/Itbanque/ScreenTalk_JA2ZH-XS | 影视对话，偏语音翻译 |

### C. 电子书

- **青空文库** https://www.aozora.gr.jp/ ：日文原文公有领域，**没有官方中文译本**。
- 中文译本（轻小说/文学）几乎全部在版权期内，网上流传的「日中对照 epub」基本是盗版。别拿它当训练语料，更别发布。
- **GalTransl 本身支持直接翻译 epub**（README 明确列出 srt / lrc / vtt / mtool json / t++ excel / **epub**）。电子书是「待翻译输入」，不是「学习材料」，这个定位别搞混。
- 省事替代：**KeywordGacha** https://github.com/neavo/KeywordGacha —— GalTransl 官方推荐，用 AI 从待译文本自动生成词表，比手工建术语表快。

---

## 二、三条真正生效的路径（按投入排序）

### 路径 1：字典注入 —— 今天就能用，优先级最高

GalTransl 字典格式（已从其 README 核实）：

```
GPT字典    每行：日文[TAB]中文[TAB]解释(可省)     ← 只放角色设定和总翻错的词
译前字典    每行：A[TAB]B                        ← 翻译前替换日文（矫正 ASR 错字）
译后字典    每行：A[TAB]B                        ← 翻译后替换中文
条件字典    pre_jp/post_jp[TAB]判断词[TAB]查找词[TAB]替换词
```

`config.yaml` 的 `dictionary` 段：

```yaml
dictionary:
  defaultDictFolder: Dict
  usePreDictInName: false
  usePostDictInName: false
  useGPTDictInName: false
  sortDict: true          # 按查找词长度降序，长词优先
  preDict:
    - (project_dir)项目字典_译前.txt
  gpt.dict:
    - (project_dir)项目GPT字典.txt
  postDict:
    - (project_dir)项目字典_译后.txt
```

本目录已生成 `dicts/Medalist_*.txt` 四件套，放进 GalTransl 项目目录时**去掉 `Medalist_` 前缀**（或改上面配置的文件名）。`(project_dir)` 前缀代表文件在项目文件夹。

SubAuto 侧照旧：`--fix-file dicts/Medalist_terms.txt`（就是上轮 `terms.txt` 的 `错=对` 格式）。

> **别把 10,706 条候选整表塞进 GPT 字典。** GalTransl 官方原话：「不要什么词都往里加，什么都往里加只会害了你，推荐只写各角色的设定和总是会翻错的词。」`dicts/通用GPT字典_候选.tsv` 是给你人工挑的素材，不是成品。

### 路径 2：few-shot 检索 —— 中成本

```bash
python tools/build.py fewshot "逃げるな" -k 5
```
从 16,305 句库里按字符二元组 + 序列相似度检索相似句对，输出可直接粘进 prompt 或 GPT 字典解释的片段。对口语短句有效，对专名无效（专名还是得靠词表）。

### 路径 3：LoRA / QLoRA 微调 —— 最重，收益最不确定

- 已生成 `data/日中对照句库_微调样本.jsonl`（16,305 条，Alpaca 格式），`--format chat` 可出 ShareGPT 格式。
- LLaMA-Factory 的 `dataset_info.json` 登记该文件即可；RTX 3060Ti 8G 跑 7B QLoRA 可行，但**16k 句对只够做风格微调，别指望质变**。要质变得上 CCMatrix / WikiMatrix 百万级，且文体必须匹配（字幕口语 > 小说 > 百科）。
- 微调**不替代字典**：推理时术语表继续挂着。
- Tatoeba 中文混繁体，简体中文字幕训练前先转：
  ```bash
  pip install opencc-python-reimplemented
  python tools/build.py simplify      # 输出 _简体.tsv 与 _简体.jsonl
  ```

---

## 三、本轮落盘清单

| 文件 | 内容 |
|---|---|
| `data/日中词库_final.json` / `.txt` | 12,716 条日中对照词库（Unlicense），`.txt` 可直接导 Anki |
| `data/jpn-cmn_links.tsv.bz2` / `jpn_sentences.tsv.bz2` / `cmn_sentences.tsv.bz2` | Tatoeba 原始导出（CC BY 2.0，2026-11-28 版） |
| `data/日中对照句库_Tatoeba.tsv` | **16,305 条日中对照句对**，UTF-8，`日文<TAB>中文` |
| `data/日中对照句库_微调样本.jsonl` | 16,305 条 Alpaca 格式微调样本 |
| `dicts/词表_模板.tsv` | 一行一条词表模板，换片只改这个 |
| `dicts/Medalist_项目GPT字典.txt` / `_项目字典_译前.txt` / `_项目字典_译后.txt` / `_terms.txt` | **接 GalTransl + SubAuto 的成品字典**（示例译名按自己译名表改） |
| `dicts/通用GPT字典_候选.tsv` | 从开源词库筛出的 10,706 条单词型词条，供人工挑 |
| `tools/build.py` | 7 个子命令：`pairs` / `finetune` / `thesaurus` / `dicts` / `fewshot` / `simplify` / `html`，纯标准库 |
| `一键构建.bat` | 双击重跑全套 |
| `日中对照查询台.html` | **离线单文件**，内嵌 12,716 词 + 16,305 句对，可搜索日文/中文、复制、导出 TSV |

---

## 四、边界与风险（如实说明）

- **没实测字典效果**。本轮只交付资源与工具，没有重跑 GalTransl / Hy-MT3 的翻译 A/B。字典是否真把「神崎小光」修对，要拿上轮的 `Medalist_PV05.通用交集.ja.srt` 跑一遍才知道。
- **JEC Excel 未下载**：该站经本机代理返回 502，只给页面链接，未纳入交付。
- **OpenSubtitles ja-zh zip 未下载**：只验证了老站 302 指向的真实地址，未验证体积与内容；许可含糊，不建议直接用。
- **OpenSakura / Nexdata 未下载**：7.53GB / 商业授权，只列链接。
- **Tatoeba 中文含繁体**（「我們試試看」「什麼」等），`simplify` 子命令需要额外装 opencc，本机未装，所以 `_简体` 文件尚未生成。
- **16,305 句对规模偏小**，且 Tatoeba 是志愿者翻译、风格杂、有错译（例如「犬に石を投げるな。」被译成「往狗狗身上投石头呢。」）。当检索参考可以，当金标准不行。
- **许可**：Tatoeba CC BY 2.0 / JEC CC BY 3.0 要署名；JMdict、JMnedict、WikiMatrix 是 CC BY-SA，衍生词典须同许可；词库 Unlicense 随便用。OpenSubtitles、OpenSakura 研究用，商用前自己清权。

---

## 五、建议下一步

1. 拿 `dicts/Medalist_terms.txt` 走一遍上轮 BAT 的 `--fix-file`，确认 ASR 专名全对。
2. 把三份 `Medalist_*` 字典去掉前缀丢进 GalTransl 项目目录，用同一份 SRT 跑 A/B，看「神崎光 / 日之里」是否稳定。
3. 真想微调，先下 OPUS CCMatrix 的 ja-zh（合法、量大），别拿 16k 句对硬训。
4. 要专名自动化，去 EDRDG 下 JMnedict，写个「假名→正确汉字」映射，接进 `generic_consensus.py` 的 `--fix-file`，这比微调有用得多。
