# W-Cut — TikTok Affiliate AI Voice-First Video Editor + Thai Cartoon Pop Studio

ชุดเครื่องมือและ Agent Skills สำหรับตัดต่อคลิปนายหน้า TikTok แบบ **พากย์เสียงก่อน → ให้ AI ตัดต่อตามเสียงทีหลัง** ทำงานร่วมกันระหว่าง 2 สกิลและหน้าเว็บพรีวิว **Thai Pop Studio**:

1. **`tiktok-voice-editor`** (`.agents/skills/tiktok-voice-editor/`)
   - ตัดช่วงเงียบ (Dead Air) อัตโนมัติแบบกันหางเสียง/พยัญชนะขาด + เร่งสปีด **`1.1x`** (`atempo=1.1`) + ปรับความดัง **`-16 LUFS`** (`scripts/voice_pace.py`)
   - ตัดต่อคลิปแนวตั้ง **`1080×1920` (9:16) 30fps** พร้อม **Transition `xfade` (0.25s)**, มิกซ์ **SFX 6 เสียง** (`shutter`, `riser_01`, `teleren`, `cartoon_boing`, `sparkle_attack`, `coin` ตอนปักตะกร้า), และวาง **Animation Overlays โปร่งใส 13 แบบ** (`scripts/tiktok_editor.py`)
   - รวมฟอนต์ `Noto Sans Thai` 6 น้ำหนัก (`300`–`800`) พร้อมใช้ทันที

2. **`thai-cartoon-pop`** (`.agents/skills/thai-cartoon-pop/`)
   - เอนจินเรนเดอร์สติกเกอร์ตัวอักษรไทย 3 มิติเคลื่อนไหว **30fps** (`scripts/poptext.py`)
   - รองรับ **01 Sticker Bounce** และ **02 Jelly Pop**, **12 ธีมสี (`T0 Classic` – `T11 Peach`)**, **1–6 ช่องคำแบบไล่สี (`gradient` / `cycle` / `accent`)**, และ **ตำแหน่งแสดงข้อความ บน / ล่าง (`--pos top|bottom|center`)**

3. **`Thai-Pop-Studio.html`**
   - หน้าเว็บออฟไลน์สำหรับทดลองพิมพ์คำ (1–6 ช่อง), เลือกธีม 12 สี, เลือกโหมดไล่สี, เลือกตำแหน่ง **บน / ล่าง / บน+ล่าง**, ทดลองท่าเคลื่อนไหว 12 แบบ แล้วกด **"คัดลอกคำสั่ง"** ส่งให้ AI ตัดต่อได้ทันที

## การติดตั้งเบื้องต้น
```bash
python -m pip install imageio-ffmpeg
```

## โครงสร้างโปรเจกต์
```text
W-Cut/
├── Thai-Pop-Studio.html
├── .agents/
│   └── skills/
│       ├── tiktok-voice-editor/
│       │   ├── SKILL.md
│       │   ├── scripts/ (voice_pace.py, tiktok_editor.py)
│       │   └── assets/  (fonts/, overlays/, sfx/)
│       └── thai-cartoon-pop/
│           ├── SKILL.md
│           ├── README.md
│           ├── scripts/ (poptext.py)
│           ├── assets/  (themes.json, fonts/, Thai-Pop-Studio.html, previews)
│           └── examples/
└── README.md
```
