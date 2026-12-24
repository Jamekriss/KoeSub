@echo off
chcp 65001 >nul
cd /d "%~dp0.."
echo ==== 1/5 拼装 Tatoeba 日中对照句库 ====
python tools\build.py pairs
echo ==== 2/5 生成 LoRA 微调 JSONL ====
python tools\build.py finetune
echo ==== 3/5 从开源词库筛 GPT 字典候选 ====
python tools\build.py thesaurus
echo ==== 4/5 词表转 GalTransl 字典 + SubAuto terms ====
python tools\build.py dicts --project Medalist
echo ==== 5/5 生成离线查询台 HTML ====
python tools\build.py html
echo ==== 完成 ====
pause
