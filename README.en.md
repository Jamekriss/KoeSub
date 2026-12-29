# KoeSub · v0.7.4 "V5 Complete Edition · Stable"

**A local AI subtitle studio × Alicia, a desktop mascot who keeps you company all day**

Local speech recognition (MOSS / Cohere), PP-OCRv6 hard-subtitle OCR, local LLM Japanese→Chinese translation, video preview + waveform timeline + cue-by-cue proofreading, five Galgame dual-track modes, 11 clone personas, 14 cat / scenery scenes — fully offline, no video uploads.

[![Bilibili Demo](https://img.shields.io/badge/Bilibili-Demo-BV1Ck2LzQEya-00A1D6?style=for-the-badge&logo=bilibili&logoColor=white)](https://www.bilibili.com/video/BV1Ck2LzQEya/)
[![Release](https://img.shields.io/badge/Release-v0.7.4-FFB000?style=for-the-badge)](https://github.com/Jamekriss/KoeSub/releases/latest)
[![Usage Guide](https://img.shields.io/badge/Docs-Usage-2F81F7?style=for-the-badge)](docs/USAGE.md)

![KoeSub v0.7.4](docs/images/hero_banner.png)

## Downloads (v0.7.4)

> ⚡ **Recommended: Xunlei Cloud Drive (GitHub part uploads are slow)**
>
> - Link: <https://pan.xunlei.com/s/VPA16iQs9-pJeQ2DKBCXwS-bA1?pwd=rr5m#>
> - Extraction code: `rr5m`
>
> The cloud-drive copy is identical to the Release volumes. GitHub volumes are still uploading; use the Release links below if GitHub is fast for you.

| Package | Files | Notes |
| --- | --- | --- |
| Main executable | `KoeSub.exe` (~125 MB) | For users who already have models / environments. |
| Integration Pack (with core models) | all `[261230-001639] KoeSub v0.7.4-Integration-Pack-With-Models.7z.001`+ volumes listed on the Release | Source, launchers, envs, MOSS, Whisper large-v3-turbo, Cohere C2 2.0, Sakura-Galtransl-7B-v3.7, llama.cpp Vulkan, PP-OCRv6 + FlowOCR runtime, vocab packs. |
| No-Models Pack | all `[261230-001639] KoeSub v0.7.4-No-Models.7z.001`+ volumes listed on the Release | Full app and environments without `init\models` / `init\flowocr_runtime`; download models from the GUI. |

Download **all volumes** into one folder, then open `.001` with 7-Zip. Personal configs, logs, output subtitles and test media are not included.

## Why V5?

![V5 Upgrade Overview](docs/images/v5_upgrade.png)

- **Galgame dual-track · 5 modes**: merged single track, JA+ZH dual-track, JA-only, ZH-only, and **ZH-only (bottom)** using the original `Default` (ASR translation) / `Default1` (OCR translation) styles with automatic collision avoidance.
- **Alicia · 14 scenes**: hug orange cat, pet cow + ragdoll cats, raise cats, cat on head, surrounded by three cats, forest bird, beach cats, plus castle, library, ocean, dungeon, school, forest, sunset beach. Transparent art, no AI marks; all 11 clones support scenes.
- **24h companionship**: morning / afternoon / evening greetings, meal reminders, gentle rest reminders after 23:00.
- **Peek rework**: left & right transparent art; no hover-dismiss; click to catch her; one line per peek.
- **Workflow polish**: Korean→Chinese mode; 12.5% zoom steps, instant cue edit apply, auto-save status, `Ctrl+I` shift-time dialog, full run log.
- **New release shape**: latest `KoeSub.exe`, with-models and no-models packs, rebuilt screenshots and docs.

## Desktop Mascot

![Desktop pet](docs/images/pet_desktop.png)

- **Left click**: head pat; **drag**: pick up and move; **right click**: full menu.
- **Interactions**: tea, coffee, cake, 14 cat/scenery scenes, 13 outfits + 12 legwear options (held for 20 minutes), chat, nap, play, peek from screen edges, hide/exit.
- **11 clones**: independent outfit, hair color, eye color, legwear, actions and scenes.
- **Time care**: greetings and meal / rest reminders.

![Scene menu](docs/images/pet_menu_scene.png)
![Outfit menu](docs/images/pet_menu_outfit.png)
![Clone menu](docs/images/pet_menu_clones.png)
![13 outfits](docs/images/pet_outfits.png)
![Clones](docs/images/pet_clones.png)

## New UI

![Galgame page](docs/images/ui_generate_galgame.png)
![Five modes](docs/images/ui_generate_galgame_modes.png)
![OCR options](docs/images/ui_generate_ocr_options.png)
![Multi-language](docs/images/ui_generate_multi.png)

- Four cards: Main feature (ASR + translation), Hard-subtitle OCR, Galgame OCR + ASR, Multi-language (incl. Korean→Chinese).
- OCR output: `Chinese only` / `Japanese + Chinese bilingual hard-subtitle`.
- Preview & proofreading: zoom, apply edits, auto-save, shift-time dialog, run log.

![Preview](docs/images/ui_preview.png)
![Zoom](docs/images/ui_preview_zoom.png)
![Edit & auto-save](docs/images/ui_preview_edit.png)
![Shift-time dialog](docs/images/ui_preview_shift.png)
![Run log](docs/images/ui_log.png)

## Quick Start

1. Extract the pack (or update with `KoeSub.exe`).
2. Launch `KoeSub.exe`.
3. Pick a video and a mode; choose options in the dropdowns.
4. Click Generate — the app switches to Preview & Proofreading automatically.
5. Edit cues, zoom, shift timing, export SRT / ASS; toggle the desktop pet in Appearance & Layout.

Full Chinese guide with every dropdown and mascot interaction: **[docs/USAGE.md](docs/USAGE.md)**.

## Links

- Bilibili demo: https://www.bilibili.com/video/BV1Ck2LzQEya/
- Releases: https://github.com/Jamekriss/KoeSub/releases
- Issues: https://github.com/Jamekriss/KoeSub/issues

For personal subtitle making and learning; do not resell. Respect local laws and copyright.