---
name: tiktok-voice-editor
description: >-
  Automatically edits TikTok affiliate videos from a raw Thai voiceover and product
  video clips: removes dead air without clipping consonants, speeds voice to 1.1x,
  maps clips to spoken beats with xfade transitions, layers signature SFX (shutter,
  riser_01, teleren, cartoon_boing, sparkle_attack, coin at basket CTA), composites
  contextual transparent animation overlays, and burns in animated highlight-only
  Noto Sans Thai ASS text (text ดุ๊กดิ๊ก with dynamic bold/regular weights) in TikTok
  Safe Zone. Use automatically whenever the user drops or shares a voiceover audio
  file or asks to cut/edit a TikTok affiliate video, even with minimal or no instructions.
---

# TikTok Affiliate Voice-First Video Editor

When the user drops a raw voiceover audio file (or points to a project folder with `audio/` and `clips/`), execute the full pipeline below **automatically without asking routine setup questions**.

## Bundled Assets
- **Fonts (`assets/fonts/`):** Official static `Noto Sans Thai` weights (`300 Light`, `400 Regular`, `500 Medium`, `600 SemiBold`, `700 Bold`, `800 ExtraBold`) — auto-loaded by `tiktok_editor.py` via `fontsdir`.
- **SFX (`assets/sfx/`):** `shutter.wav`, `riser_01.wav`, `teleren.wav`, `cartoon_boing.wav`, `sparkle_attack.wav`, `coin.wav`.
- **BGM (`assets/bgm/`, Mixkit Free Stock Music — mix quietly at `volume: 0.12–0.16` under voiceover via `cut_plan.json` `"bgm": {"file": "...", "volume": 0.14}`):**
  - `comical_playful.mp3` (*Comical – Ahjay Stelino*) — ขี้เล่น ตลก น่ารัก (เหมาะกับแนว Jelly Pop / คลิปสนุก)
  - `owies_ukulele_home.mp3` (*Owies Ukulele – Michael Ramir C.*) — สดใส เป็นกันเอง (เหมาะกับของใช้ในบ้าน / ไลฟ์สไตล์)
  - `close_up_tech.mp3` (*Close Up – Michael Ramir C.*) — ทันสมัย เทคโนโลยี (เหมาะกับอุปกรณ์ไอที / พาวเวอร์แบงก์ / แกดเจ็ต)
- **Transparent Animation Overlays (`assets/overlays/`, 512x512 Apache 2.0 Google Noto Animated Emoji):**
  - `lightning.gif` — fast charging, power, gaming energy
  - `sparkle.gif` — shiny specs, มอก. quality, product reveal
  - `fire.gif` — hot deal, intense gaming, best-seller
  - `checkmark.gif` — มอก. standard, verified authentic, safety
  - `cart.gif` — basket CTA ("ปักตะกร้า / หยิบใส่ตะกร้า")
  - `point_down.gif` — pointing to bottom-left yellow TikTok basket
  - `hundred.gif` — "ของแท้ 100%" / "คุ้มๆ"
  - `battery.gif` — powerbank capacity / endurance
  - `boom.gif` — Hook impact / "กลัวระเบิด"
  - `airplane.gif` — "พกขึ้นเครื่องบินได้" (20,000 mAh / <=100 Wh)
  - `money_wings.gif` — value / deal / price
  - `star.gif` / `party.gif` — highlight accents / celebration

## End-to-End Workflow

### 1. Auto-Process Raw Voiceover (Dead-Air Cut + 1.1x Speed)
Never use raw voiceover audio directly. First run:

```bash
python scripts/voice_pace.py <raw_audio> <project_dir>/audio/voice_1.1x.mp3 --preset tiktok
```

- Strips dead air (`-35dB`, `min_silence=0.22s`) with `45ms` pre-pad + `55ms` post-pad so Thai consonants never clip.
- Applies `atempo=1.1` (natural pitch preserved) + **Vocal Mastering Preset** (`--preset raw|tiktok|podcast|studio|resemble`, 1:1 synced with `Voice-Studio.html`: Warmth EQ 180Hz + De-Mud 400Hz + Presence 3.5kHz + Air 10kHz + Punchy Compressor + optional Studio Room Ambience).
- **Mandatory Audio Level Rule (Voiceover = Loudest, Orange Zone):**
  - Always measure voiceover loudness via `volumedetect` before mixing.
  - Boost voiceover gain into the **Orange Zone (`-13 LUFS`, mean `-12` to `-14 dB`, peaks `-6` to `-2 dB`, safely limited below `0 dB` red clipping)** so it is clearly louder than ALL other audio. If raw voiceover mean is below `-15 dB`, automatically apply makeup gain up into the Orange Zone.
  - **Strict loudness hierarchy:** Voiceover (`-13 LUFS` / Orange Zone) > SFX (`6–10 dB` lower, capped `<= 0.65`) > BGM (`-30 LUFS`, `~16–18 dB` below voiceover).
- Listen to `<project_dir>/audio/voice_1.1x.mp3` with `read_file` to transcribe every beat and exact timestamps.

### 2. Inspect Video Clips Visually
Generate timestamped contact sheets of all files in `<project_dir>/clips/` and inspect with `read_file`. Match each spoken beat to its visual shot (Hook -> Features -> Specs/Endurance -> มอก./Safety -> QR/Authenticity -> Basket CTA).

### 3. Plan Cuts, Transitions, SFX, and Contextual Overlays (`cut_plan.json`)
Write `<project_dir>/cut_plan.json`:
- `transition_duration`: `0.25`. Ensure every non-final segment satisfies `clip_start + duration + 0.25 <= source_clip_duration`.
- Rotate `xfade` transitions: `smoothleft`, `wipeleft`, `slideup`, `smoothright`, `circleopen`, `wiperight`, `fadeblack` (before safety/มอก. reveal), `smoothup`, `slideleft`, `dissolve`.
- Layer SFX (`assets/sfx/`):
  - `shutter.wav` (`vol 0.55`): sharp reveal / QR scan
  - `cartoon_boing.wav` (`vol 0.50-0.55`): playful feature pop-ins
  - `riser_01.wav` (`vol 0.35`): ~2s build-up before model/spec reveal
  - `teleren.wav` (`vol 0.32`): dramatic safety/มอก. reveal
  - `sparkle_attack.wav` (`vol 0.42-0.45`): highlighting specs / มอก.
  - `coin.wav` (`vol 0.55-0.65`): **always at basket CTA ("ปักตะกร้า")** and closing line
- Add contextual `overlays` entries matched to spoken info (keep `size: 160-210`, placed cleanly in Safe Zone without blocking the product or right-side TikTok buttons, e.g. `x: 80-120` left or `x: 780-830` right, `y: 1180-1320`, and `cart.gif` / `point_down.gif` near bottom-left `x: 70-120, y: 1520-1640` during basket CTA).

### 4. Write Highlight-Only Animated Text (`highlights.ass` or `thai-cartoon-pop`)
**Core rule:** Show **supplementary highlight info ONLY** (never word-for-word transcript).

- **Preferred Sticker/Pop Text Engine (`thai-cartoon-pop`):** For colorful multi-layer 3D Thai Cartoon Pop sticker captions (**01 Sticker Bounce** or **02 Jelly Pop**, themes `T0–T6`: Classic, Sunset, Ocean, Matcha, Berry, Neon, Honey), use the sibling skill `e:/tiktok/.agents/skills/thai-cartoon-pop/SKILL.md` (`scripts/poptext.py`, Noto Sans Thai weights `350` lead + `900` main). Default to `01 Sticker Bounce` + `T0 Classic` (or pick a theme matching product/background contrast) unless the user specifies a style/theme.
- **Standard Noto Sans Thai ASS Fallback (`highlights.ass`):** On `1080x1920` canvas with dynamic `\b<weight>` tags:
  - **Hook / Big Claim / มอก. / Basket CTA (Main Line):** ExtraBold (`\b800`, size **`145–152`**, `Outline=13`, `Shadow=5`, `pos(540,1345)`, TikTok yellow `{\c&H0000EAFF&}` on keywords) + **Pop-in & Wiggle (`-3° <-> +3°`)**. Keep lines concise (<= 22 chars) so large text never clips edges.
  - **Key Specs / Features (Main Line):** Bold/ExtraBold (`\b700`–`\b800`, size **`136–148`**, `Outline=12`) + **Pop-in & Pulse (`98% <-> 106%`)**.
  - **Secondary Details / Sub Line:** Bold/SemiBold pure white (`\b600`–`\b700`, size **`110–116`**, `Outline=11`, `Shadow=5`, `pos(540,1525)`) + **Slide-up** (`\move(540,1575,540,1525,0,200)`).
- Avoid inline color emojis in ASS text (use `overlays` GIFs instead!).

### 5. Render & Verify
```bash
python scripts/tiktok_editor.py --project-dir <project_dir> --audio <project_dir>/audio/voice_1.1x.mp3 --subs <project_dir>/audio/highlights.ass
```

Always verify before delivering:
1. Check `volumedetect` on `output/final_tiktok.mp4` confirming voiceover dominates in the **Orange Zone** (`mean_volume` `-12` to `-15 dB`, `max_volume` `-2` to `-1 dB`, zero red clipping at `0 dB`) and clearly louder than SFX & BGM.
2. Extract 4 sample frames into a horizontal preview strip and inspect with `read_file` to confirm `Noto Sans Thai` bold/regular contrast, clean overlay placement, zero clipping, and TikTok Safe Zone compliance.

## TikTok Shop Compliance
Verify product specs against the actual TikTok Shop basket (no exaggerated claims; e.g., 20,000 mAh = airplane-safe, 30,000 mAh = exceeds 100 Wh limit).
