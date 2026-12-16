"""
TikTok Voice Pacing Processor
-----------------------------
Automatically removes dead air from raw Thai voiceover recordings without clipping
initial/final consonants (45ms pre-pad, 55ms post-pad), applies 1.1x energetic
TikTok speed (atempo=1.1, pitch preserved), and normalizes loudness (-16 LUFS).

Usage:
    python voice_pace.py input.mp3 output.mp3
    python voice_pace.py input.mp3 output.mp3 --speed 1.1 --noise -35dB --min-silence 0.22
"""

from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile


def find_deep_filter() -> pathlib.Path | None:
    here = pathlib.Path(__file__).resolve().parent
    candidates = [
        here.parent / "bin" / "deep-filter.exe",
        here.parents[3] / "W-Cut" / "bin" / "deep-filter.exe",
        pathlib.Path(r"E:\tiktok\W-Cut\bin\deep-filter.exe"),
    ]
    for c in candidates:
        if c.exists():
            return c
    found = shutil.which("deep-filter")
    return pathlib.Path(found) if found else None


def run_deep_filter(ffmpeg: str, src_path: pathlib.Path, out_wav: pathlib.Path, atten_db: int = 100) -> pathlib.Path:
    df_exe = find_deep_filter()
    if not df_exe:
        raise RuntimeError("deep-filter.exe not found in bin/")
    with tempfile.TemporaryDirectory(prefix="vp_df_") as tmp:
        tmp_dir = pathlib.Path(tmp)
        wav48 = tmp_dir / "in_48k.wav"
        df_out = tmp_dir / "out"
        df_out.mkdir()
        r1 = subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_path), "-ar", "48000", "-c:a", "pcm_s16le", str(wav48)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if r1.returncode != 0 or not wav48.exists():
            raise RuntimeError(f"FFmpeg 48k conversion failed:\n{r1.stderr}")
        r2 = subprocess.run(
            [str(df_exe), "-D", "--pf", "-a", str(max(0, min(100, atten_db))), "-o", str(df_out), str(wav48)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        cleaned = df_out / wav48.name
        if r2.returncode != 0 or not cleaned.exists():
            raise RuntimeError(f"DeepFilterNet3 failed:\n{r2.stderr or r2.stdout}")
        shutil.copy2(cleaned, out_wav)
    return out_wav


def get_ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        found = shutil.which("ffmpeg")
        if found:
            return found
        raise RuntimeError("ffmpeg not found. Install with: python -m pip install imageio-ffmpeg")


def probe_duration(ffmpeg: str, media_path: pathlib.Path) -> float:
    r = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(media_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    if not m:
        raise RuntimeError(f"Could not read duration of {media_path}")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def detect_speech_intervals(
    ffmpeg: str,
    audio_path: pathlib.Path,
    noise_db: str = "-35dB",
    min_silence: float = 0.22,
    pad_pre: float = 0.045,
    pad_post: float = 0.055,
) -> list[tuple[float, float]]:
    total = probe_duration(ffmpeg, audio_path)
    r = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-i",
            str(audio_path),
            "-af",
            f"silencedetect=noise={noise_db}:d={min_silence}",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    silences: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in r.stderr.splitlines():
        ms = re.search(r"silence_start:\s*([0-9.]+)", line)
        me = re.search(r"silence_end:\s*([0-9.]+)", line)
        if ms:
            cur_start = float(ms.group(1))
        elif me and cur_start is not None:
            silences.append((cur_start, float(me.group(1))))
            cur_start = None
    if cur_start is not None:
        silences.append((cur_start, total))

    speech: list[tuple[float, float]] = []
    pos = 0.0
    for s_start, s_end in silences:
        if s_start - pos > 0.08:
            speech.append((max(0.0, pos - pad_pre), min(total, s_start + pad_post)))
        pos = s_end
    if total - pos > 0.08:
        speech.append((max(0.0, pos - pad_pre), total))

    merged: list[tuple[float, float]] = []
    for a, b in speech:
        if merged and a <= merged[-1][1] + 0.03:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def measure_volume(ffmpeg: str, audio_path: pathlib.Path) -> tuple[float, float]:
    """Return (mean_volume_db, max_volume_db) via ffmpeg volumedetect."""
    r = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(audio_path), "-af", "volumedetect", "-vn", "-f", "null", "-"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    mean_m = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", r.stderr)
    max_m = re.search(r"max_volume:\s*([-\d.]+)\s*dB", r.stderr)
    return (
        float(mean_m.group(1)) if mean_m else -30.0,
        float(max_m.group(1)) if max_m else -10.0,
    )


VOICE_PRESET_PARAMS = {
    "raw":            dict(wind=0,   bass=0.0,  deep=0.0,  body=0.0,  mid=0.0, pres=0.0,  deess=0.0,  air=0.0,  comp=0,  room=0,  gain=0.0),
    "speech_enhance": dict(wind=80,  bass=-1.5, deep=-1.5, body=-1.0, mid=5.0, pres=-0.5, deess=-3.0, air=-3.5, comp=55, room=4,  gain=5.0),
    "tiktok":         dict(wind=110, bass=1.5,  deep=2.5,  body=1.0,  mid=1.5, pres=3.5,  deess=0.0,  air=2.5,  comp=70, room=8,  gain=4.5),
    "podcast":        dict(wind=90,  bass=3.5,  deep=4.5,  body=2.5,  mid=0.5, pres=2.0,  deess=-1.0, air=1.5,  comp=75, room=10, gain=4.0),
    "studio":         dict(wind=100, bass=2.0,  deep=3.5,  body=2.0,  mid=1.0, pres=3.0,  deess=-1.0, air=2.0,  comp=65, room=18, gain=4.0),
    "resemble":       dict(wind=150, bass=1.0,  deep=2.5,  body=1.5,  mid=2.0, pres=4.5,  deess=-1.5, air=3.5,  comp=80, room=6,  gain=5.0),
}


def build_fx_chain(
    preset: str = "tiktok",
    wind_cut: int | None = None,
    bass: float | None = None,
    deep: float | None = None,
    body: float | None = None,
    mid: float | None = None,
    pres: float | None = None,
    deess: float | None = None,
    air: float | None = None,
    comp: int | None = None,
    room: int | None = None,
    gain: float | None = None,
) -> str:
    p = dict(VOICE_PRESET_PARAMS.get(preset, VOICE_PRESET_PARAMS["tiktok"]))
    overrides = {
        "wind": wind_cut, "bass": bass, "deep": deep, "body": body,
        "mid": mid, "pres": pres, "deess": deess, "air": air, "comp": comp, "room": room, "gain": gain,
    }
    for k, v in overrides.items():
        if v is not None:
            p[k] = v

    filters: list[str] = []
    if p["wind"] and p["wind"] > 0:
        # 24 dB/oct steep highpass to cut wind rumble & plosive puffs
        filters.append(f"highpass=f={int(p['wind'])}:poles=2")
        filters.append(f"highpass=f={int(p['wind'])}:poles=2")
    if p["bass"]:
        filters.append(f"bass=g={p['bass']:.1f}:f=90")
    if p["deep"]:
        filters.append(f"equalizer=f=180:t=q:w=1.0:g={p['deep']:.1f}")
    if p["body"]:
        filters.append(f"equalizer=f=320:t=q:w=1.1:g={p['body']:.1f}")
    if p["mid"]:
        filters.append(f"equalizer=f=1200:t=q:w=0.9:g={p['mid']:.1f}")
        if preset == "speech_enhance" and p["mid"] >= 3.0:
            filters.append("equalizer=f=2200:t=q:w=1.1:g=2.2")
    if p["pres"]:
        filters.append(f"equalizer=f=3500:t=q:w=1.0:g={p['pres']:.1f}")
    if p.get("deess"):
        filters.append(f"equalizer=f=6500:t=q:w=1.2:g={p['deess']:.1f}")
    if p["air"]:
        filters.append(f"treble=g={p['air']:.1f}:f=10000")
    if p["comp"] and p["comp"] > 0:
        c_pct = max(0, min(100, int(p["comp"])))
        thresh = -12.0 - (c_pct / 100.0) * 16.0
        ratio = 1.0 + (c_pct / 100.0) * 4.5
        makeup = 1.0 + (c_pct / 100.0) * 3.0
        filters.append(f"acompressor=threshold={thresh:.1f}dB:ratio={ratio:.2f}:attack=8:release=90:makeup={makeup:.1f}")
    if p["room"] and p["room"] > 0:
        r_pct = max(0, min(35, int(p["room"])))
        decay = round(0.06 + (r_pct / 35.0) * 0.24, 3)
        filters.append(f"aecho=0.88:0.88:18:{decay}")
    if p["gain"]:
        filters.append(f"volume={p['gain']:.1f}dB")
    return ",".join(filters)


def process_voice(
    input_path: pathlib.Path,
    output_path: pathlib.Path,
    speed: float = 1.1,
    noise_db: str = "-35dB",
    min_silence: float = 0.22,
    preset: str = "tiktok",
    wind_cut: int | None = None,
    bass: float | None = None,
    deep: float | None = None,
    body: float | None = None,
    mid: float | None = None,
    pres: float | None = None,
    deess: float | None = None,
    air: float | None = None,
    comp: int | None = None,
    room: int | None = None,
    gain: float | None = None,
    ai_denoise: bool = False,
    ai_atten: int = 100,
    no_cut: bool = False,
) -> float:
    ffmpeg = get_ffmpeg_exe()
    raw_mean, raw_max = measure_volume(ffmpeg, input_path)

    tmp_ai_dir = None
    work_input = input_path
    try:
        if ai_denoise:
            tmp_ai_dir = tempfile.TemporaryDirectory(prefix="vp_ai_")
            ai_wav = pathlib.Path(tmp_ai_dir.name) / "ai_cleaned.wav"
            run_deep_filter(ffmpeg, input_path, ai_wav, atten_db=ai_atten)
            work_input = ai_wav
            print(f"  Step 1 [DeepFilterNet3]: AI wind/noise removal complete (atten={ai_atten} dB)")

        if no_cut:
            intervals = [(0.0, probe_duration(ffmpeg, work_input))]
        else:
            intervals = detect_speech_intervals(ffmpeg, work_input, noise_db=noise_db, min_silence=min_silence)
            if not intervals:
                raise RuntimeError(f"No speech detected in {work_input}")

        parts = []
        labels = []
        for i, (a, b) in enumerate(intervals):
            parts.append(f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[s{i}]")
            labels.append(f"[s{i}]")

        fx = build_fx_chain(
            preset=preset, wind_cut=wind_cut, bass=bass, deep=deep, body=body,
            mid=mid, pres=pres, deess=deess, air=air, comp=comp, room=room, gain=gain,
        )
        fx_chain = f"{fx}," if fx else ""
        tail = f"atempo={speed:.3f},{fx_chain}loudnorm=I=-13:TP=-2.0:LRA=9,alimiter=limit=0.84[aout]"
        if len(labels) == 1:
            parts.append(f"{labels[0]}{tail}")
        else:
            parts.append(f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1,{tail}")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        codec_args = (
            ["-c:a", "libmp3lame", "-b:a", "192k"]
            if output_path.suffix.lower() == ".mp3"
            else ["-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le"]
        )
        cmd = [
            ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(work_input),
            "-filter_complex", ";".join(parts),
            "-map", "[aout]",
            *codec_args,
            str(output_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg failed:\n{res.stderr}")
    finally:
        if tmp_ai_dir is not None:
            tmp_ai_dir.cleanup()

    # Auto-check: if voiceover mean is still below -15 dB, apply extra makeup gain into Orange Zone
    out_mean, out_max = measure_volume(ffmpeg, output_path)
    if out_mean < -15.0:
        boost_db = min(8.0, -13.5 - out_mean)
        tmp_boost = output_path.with_suffix(".boost" + output_path.suffix)
        res2 = subprocess.run(
            [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(output_path),
                "-af", f"volume={boost_db:.1f}dB,alimiter=limit=0.84",
                *codec_args, str(tmp_boost),
            ],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if res2.returncode == 0:
            tmp_boost.replace(output_path)
            out_mean, out_max = measure_volume(ffmpeg, output_path)

    raw_dur = probe_duration(ffmpeg, input_path)
    out_dur = probe_duration(ffmpeg, output_path)
    print(
        f"Processed {input_path.name}: {raw_dur:.2f}s -> {out_dur:.2f}s ({len(intervals)} segments, {speed}x)\n"
        f"  Voice level: raw({raw_mean:.1f} dB / peak {raw_max:.1f} dB) -> "
        f"Orange Zone({out_mean:.1f} dB / peak {out_max:.1f} dB)"
    )
    return out_dur


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Wind Removal + EQ + TikTok voice pacing processor.")
    parser.add_argument("input", type=pathlib.Path, help="Raw voiceover file (.mp3/.m4a/.wav)")
    parser.add_argument("output", type=pathlib.Path, help="Processed output file (.mp3/.wav)")
    parser.add_argument("--speed", type=float, default=1.1, help="Playback speed (default: 1.1)")
    parser.add_argument("--noise", default="-35dB", help="Silence threshold (default: -35dB)")
    parser.add_argument("--min-silence", type=float, default=0.22, help="Min silence duration to cut (s)")
    parser.add_argument("--no-cut", action="store_true", help="Skip dead-air silence removal")
    parser.add_argument("--ai-denoise", action="store_true", help="Run DeepFilterNet3 AI wind/noise removal first")
    parser.add_argument("--ai-atten", type=int, default=100, help="DeepFilterNet3 attenuation dB (18/35/100)")
    parser.add_argument(
        "--preset",
        default="tiktok",
        choices=list(VOICE_PRESET_PARAMS.keys()),
        help="Voice mastering preset synced with Voice-Studio.html (default: tiktok)",
    )
    parser.add_argument("--wind-cut", type=int, default=None, help="Wind/plosive highpass cut Hz")
    parser.add_argument("--bass", type=float, default=None, help="Bass EQ gain dB at 90Hz")
    parser.add_argument("--deep", type=float, default=None, help="Deep/Low EQ gain dB at 180Hz")
    parser.add_argument("--body", type=float, default=None, help="Body/Thick EQ gain dB at 320Hz")
    parser.add_argument("--mid", type=float, default=None, help="Mid EQ gain dB at 1.2kHz")
    parser.add_argument("--pres", type=float, default=None, help="Presence EQ gain dB at 3.5kHz")
    parser.add_argument("--deess", type=float, default=None, help="De-Esser / Sibilance cut dB at 6.5kHz")
    parser.add_argument("--air", type=float, default=None, help="Air EQ gain dB at 10kHz")
    parser.add_argument("--comp", type=int, default=None, help="Compressor strength 0-100")
    parser.add_argument("--room", type=int, default=None, help="Studio room ambience 0-35")
    parser.add_argument("--gain", type=float, default=None, help="Extra gain dB before Orange Zone")
    args = parser.parse_args()

    process_voice(
        args.input.resolve(),
        args.output.resolve(),
        args.speed,
        args.noise,
        args.min_silence,
        args.preset,
        args.wind_cut,
        args.bass,
        args.deep,
        args.body,
        args.mid,
        args.pres,
        args.deess,
        args.air,
        args.comp,
        args.room,
        args.gain,
        args.ai_denoise,
        args.ai_atten,
        args.no_cut,
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
