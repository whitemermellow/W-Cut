# W-Cut — TikTok Affiliate AI Voice-First Video Editor + Thai Cartoon Pop & Voice Studio

ชุดเครื่องมือและ Agent Skills สำหรับตัดต่อคลิปนายหน้า TikTok แบบ **พากย์เสียงก่อน → ให้ AI ตัดต่อตามเสียงทีหลัง** ทำงานร่วมกันครบวงจรระหว่าง 2 สกิล และ 2 หน้าเว็บสตูดิโอออฟไลน์ (**Thai Pop Studio** + **Voice Studio**):

1. **`tiktok-voice-editor`** (`.agents/skills/tiktok-voice-editor/`)
   - ตัดช่วงเงียบ (Dead Air) อัตโนมัติแบบกันหางเสียง/พยัญชนะขาด + เร่งสปีด **`1.1x`** (`atempo=1.1`)
   - **Vocal Mastering Presets (`--preset`)**: `raw`, `tiktok` (ป้ายยา เด้งพุ่ง), `podcast` (แน่น ทุ้มนุ่ม), `studio` (ฉ่ำ อบอุ่น), `resemble` (คลีนคมชัดสไตล์ Resemble Enhance)
   - **กฎความดัง Orange Zone (`-13 LUFS`, peaks `-6` ถึง `-2 dB`)**: เสียงพากย์ต้องดังกว่าเสียงทั้งหมด (BGM/SFX) เสมอโดยไม่แตกพร่า
   - ตัดต่อคลิปแนวตั้ง **`1080×1920` (9:16) 30fps** พร้อม **Transition `xfade` (0.25s)**, มิกซ์ **SFX 6 เสียง** (`shutter`, `riser_01`, `teleren`, `cartoon_boing`, `sparkle_attack`, `coin`), คลัง **BGM 3 เพลง** (`comical_jellypop`, `owies_ukulele_home`, `close_up_tech`), และ **Animation Overlays โปร่งใส 13 แบบ** (`scripts/tiktok_editor.py`)

2. **`thai-cartoon-pop`** (`.agents/skills/thai-cartoon-pop/`)
   - เอนจินเรนเดอร์สติกเกอร์ตัวอักษรไทย 3 มิติเคลื่อนไหว **30fps** (`scripts/poptext.py`)
   - รองรับ **01 Sticker Bounce** และ **02 Jelly Pop**, **12 ธีมสี (`T0 Classic` – `T11 Peach`)**, ฟอนต์ไทยในเครื่อง 12 แบบ, โหมดสี (`cluster` / `gradient` / `cycle` / `accent`), แรงขยับ (`--amp`), ความลื่นไหล (`--smooth silky|snappy|lite`), และตำแหน่ง **บน / ล่าง (`--pos top|bottom|center`)**

3. **`Thai-Pop-Studio.html`** (คู่กับ `Voice-Studio.html`)
   - หน้าเว็บออฟไลน์สำหรับทดลองสไตล์ข้อความดุ๊กดิ๊ก, เลือกฟอนต์, ธีมสี 12 แบบ, แรงขยับ, ความลื่น, ตำแหน่ง **บน / ล่าง / บน+ล่าง** แล้วกด **"คัดลอกสไตล์ (ทั้งคลิป)"** ส่งให้ AI ตัดต่อได้ทันที

4. **`Voice-Studio.html`** (คู่กับ `Thai-Pop-Studio.html`)
   - หน้าเว็บสตูดิโอแต่งเสียงพากย์แบบออฟไลน์ในเบราว์เซอร์ (Web Audio API): **Browse / ลากวางไฟล์เสียง** (`.mp3`, `.wav`, `.m4a`)
   - มี **แถบเลือกเสียง 5 Preset**: `ต้นฉบับ`, `TikTok ป้ายยา`, `Podcast แน่น`, `Studio ฉ่ำ`, `Resemble Style`
   - ปรับ EQ (Warmth 180Hz / De-Mud 400Hz / Presence 3.5kHz / Air 10kHz), Compressor, Studio Room, Gain พร้อม **Live VU Meter จุดสีส้ม (`-6` ถึง `-2 dB`)**, สปีด `1.0x–1.15x`, ปุ่มสลับฟัง **A/B Bypass**, กด **Export `.WAV`**, และกด **คัดลอกสูตรเสียงให้ AI**
   - มีสคริปต์เสริม `setup_resemble_enhance.ps1` สำหรับติดตั้ง **Resemble Enhance** (AI Denoiser & Neural Vocal Enhancer) รันบนการ์ดจอ NVIDIA CUDA ในเครื่องได้ทันที

## การติดตั้งเบื้องต้น
```bash
python -m pip install imageio-ffmpeg
```

### ติดตั้ง Resemble Enhance (ตัวเลือกเสริมสำหรับแต่งเสียงด้วย AI บนการ์ดจอ NVIDIA)
```powershell
powershell -ExecutionPolicy Bypass -File .\setup_resemble_enhance.ps1
```

## โครงสร้างโปรเจกต์
```text
W-Cut/
├── Thai-Pop-Studio.html
├── Voice-Studio.html
├── setup_resemble_enhance.ps1
├── .agents/
│   └── skills/
│       ├── tiktok-voice-editor/
│       │   ├── SKILL.md
│       │   ├── scripts/ (voice_pace.py, tiktok_editor.py)
│       │   └── assets/  (Voice-Studio.html, bgm/, fonts/, overlays/, sfx/)
│       └── thai-cartoon-pop/
│           ├── SKILL.md
│           ├── README.md
│           ├── scripts/ (poptext.py)
│           ├── assets/  (themes.json, fonts/, Thai-Pop-Studio.html, Voice-Studio.html, previews)
│           └── examples/
└── README.md
```
