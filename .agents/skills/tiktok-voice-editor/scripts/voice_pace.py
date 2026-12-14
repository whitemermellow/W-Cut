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


VOICE_PRESETS = {
    "raw": "",
    "tiktok": (
        "highpass=f=85,"
        "equalizer=f=180:t=q:w=1.0:g=2.5,"
        "equalizer=f=400:t=q:w=1.2:g=-2.0,"
        "equalizer=f=3500:t=q:w=1.0:g=4.0,"
        "treble=g=2.5:f=10000,"
        "acompressor=threshold=-22dB:ratio=3.5:attack=8:release=90:makeup=3"
    ),
    "podcast": (
        "highpass=f=85,"
        "equalizer=f=180:t=q:w=1.0:g=4.5,"
        "equalizer=f=400:t=q:w=1.2:g=-3.0,"
        "equalizer=f=3500:t=q:w=1.0:g=2.5,"
        "treble=g=1.5:f=10000,"
        "acompressor=threshold=-24dB:ratio=4.0:attack=8:release=100:makeup=3.5"
    ),
    "studio": (
        "highpass=f=85,"
        "equalizer=f=180:t=q:w=1.0:g=3.5,"
        "equalizer=f=400:t=q:w=1.2:g=-2.0,"
        "equalizer=f=3500:t=q:w=1.0:g=3.0,"
        "treble=g=2.0:f=10000,"
        "acompressor=threshold=-22dB:ratio=3.2:attack=8:release=90:makeup=3,"
        "aecho=0.88:0.88:16:0.12"
    ),
    "resemble": (
        "highpass=f=85,"
        "equalizer=f=180:t=q:w=1.0:g=3.0,"
        "equalizer=f=400:t=q:w=1.2:g=-3.5,"
        "equalizer=f=3500:t=q:w=1.0:g=4.5,"
        "treble=g=3.5:f=10000,"
        "acompressor=threshold=-25dB:ratio=4.2:attack=6:release=80:makeup=4"
    ),
}


def process_voice(
    input_path: pathlib.Path,
    output_path: pathlib.Path,
    speed: float = 1.1,
    noise_db: str = "-35dB",
    min_silence: float = 0.22,
    preset: str = "tiktok",
) -> float:
    ffmpeg = get_ffmpeg_exe()
    raw_mean, raw_max = measure_volume(ffmpeg, input_path)
    intervals = detect_speech_intervals(ffmpeg, input_path, noise_db=noise_db, min_silence=min_silence)
    if not intervals:
        raise RuntimeError(f"No speech detected in {input_path}")

    parts = []
    labels = []
    for i, (a, b) in enumerate(intervals):
        parts.append(f"[0:a]atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS[s{i}]")
        labels.append(f"[s{i}]")

    # Apply vocal preset (EQ + Compressor + optional Micro Ambience) then Orange Zone (-13 LUFS)
    fx = VOICE_PRESETS.get(preset, VOICE_PRESETS["tiktok"])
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
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        "-filter_complex",
        ";".join(parts),
        "-map",
        "[aout]",
        *codec_args,
        str(output_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\n{res.stderr}")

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
    parser = argparse.ArgumentParser(description="Remove dead air and apply TikTok 1.1x voice pacing.")
    parser.add_argument("input", type=pathlib.Path, help="Raw voiceover file (.mp3/.m4a/.wav)")
    parser.add_argument("output", type=pathlib.Path, help="Processed output file (.mp3/.wav)")
    parser.add_argument("--speed", type=float, default=1.1, help="Playback speed (default: 1.1)")
    parser.add_argument("--noise", default="-35dB", help="Silence threshold (default: -35dB)")
    parser.add_argument("--min-silence", type=float, default=0.22, help="Min silence duration to cut (s)")
    parser.add_argument(
        "--preset",
        default="tiktok",
        choices=list(VOICE_PRESETS.keys()),
        help="Voice mastering preset synced with Voice-Studio.html (default: tiktok)",
    )
    args = parser.parse_args()

    process_voice(args.input.resolve(), args.output.resolve(), args.speed, args.noise, args.min_silence, args.preset)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
