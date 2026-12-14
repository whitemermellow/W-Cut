"""
TikTok Affiliate Voice-First Video Editor
-----------------------------------------
Renders a 1080x1920 (9:16) 30fps TikTok video from a processed voiceover,
`cut_plan.json` (segments + xfade transitions + SFX timeline + contextual
animated overlays), and animated `.ass` (or `.srt`) highlight subtitles
using multi-weight Noto Sans Thai fonts.

Usage:
    python tiktok_editor.py --project-dir e:/tiktok/project_foo --audio voice_1.1x.mp3 --subs highlights.ass
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

TARGET_WIDTH = 1080
TARGET_HEIGHT = 1920
TARGET_FPS = 30
SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL_SFX_DIR = SKILL_ROOT / "assets" / "sfx"
SKILL_BGM_DIR = SKILL_ROOT / "assets" / "bgm"
SKILL_OVERLAYS_DIR = SKILL_ROOT / "assets" / "overlays"
SKILL_FONTS_DIR = SKILL_ROOT / "assets" / "fonts"


def get_ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        found = shutil.which("ffmpeg")
        if found:
            return found
        raise RuntimeError("ffmpeg not found. Install with: python -m pip install imageio-ffmpeg")


def run_ffmpeg(ffmpeg: str, args: list[str], cwd: pathlib.Path | None = None) -> None:
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\nCMD: {' '.join(cmd)}\nSTDERR:\n{res.stderr}")


def probe_video_info(ffmpeg: str, path: pathlib.Path) -> dict:
    r = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    dur_m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    res_m = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", r.stderr)
    dur = (
        int(dur_m.group(1)) * 3600 + int(dur_m.group(2)) * 60 + float(dur_m.group(3))
        if dur_m
        else 0.0
    )
    return {
        "duration": round(dur, 2),
        "width": int(res_m.group(1)) if res_m else 0,
        "height": int(res_m.group(2)) if res_m else 0,
        "has_audio": "Audio:" in r.stderr,
    }


def resolve_asset(name: str, project_dir: pathlib.Path, skill_dir: pathlib.Path, kind: str) -> pathlib.Path:
    for candidate in (project_dir / name, skill_dir / name):
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"{kind} file not found: {name} (checked {project_dir} and {skill_dir})")


def measure_volume(ffmpeg: str, media_path: pathlib.Path) -> tuple[float, float]:
    """Return (mean_volume_db, max_volume_db) via ffmpeg volumedetect."""
    r = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(media_path), "-af", "volumedetect", "-vn", "-f", "null", "-"],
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


def mix_sfx(
    ffmpeg: str,
    voice_wav: pathlib.Path,
    sfx_events: list[dict],
    project_sfx_dir: pathlib.Path,
    out_wav: pathlib.Path,
    bgm_cfg: dict | None = None,
    project_bgm_dir: pathlib.Path | None = None,
) -> None:
    """Ensure voiceover sits in the Orange Zone (-13 LUFS, peaks -6 to -2 dB) above all SFX & BGM."""
    v_mean, v_max = measure_volume(ffmpeg, voice_wav)
    # Boost voiceover into Orange Zone if quieter than -15 dB; keep peaks safely below red (0 dB)
    voice_filter = "loudnorm=I=-13:TP=-2.0:LRA=9,alimiter=limit=0.84"
    if v_mean < -15.0:
        boost = min(8.0, -13.5 - v_mean)
        voice_filter = f"volume={boost:.1f}dB,{voice_filter}"

    if not sfx_events and not bgm_cfg:
        run_ffmpeg(
            ffmpeg,
            ["-i", str(voice_wav), "-af", voice_filter, "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)],
        )
        return

    inputs = ["-i", str(voice_wav)]
    parts = [f"[0:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,{voice_filter}[v0]"]
    labels = ["[v0]"]
    next_idx = 1

    if bgm_cfg and bgm_cfg.get("file"):
        bgm_path = resolve_asset(
            bgm_cfg["file"],
            project_bgm_dir or (project_sfx_dir.parent / "bgm"),
            SKILL_BGM_DIR,
            "BGM",
        )
        # Keep BGM strictly ~16-18 dB below voiceover (-30 LUFS) so voiceover always dominates
        bgm_vol = float(bgm_cfg.get("volume", 1.0))
        inputs += ["-stream_loop", "-1", "-i", str(bgm_path)]
        parts.append(
            f"[{next_idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"loudnorm=I=-28:TP=-6:LRA=11,volume={bgm_vol * 0.80:.3f}[bgm0]"
        )
        labels.append("[bgm0]")
        next_idx += 1

    for ev in sfx_events:
        sfx_path = resolve_asset(ev["file"], project_sfx_dir, SKILL_SFX_DIR, "SFX")
        delay_ms = max(0, int(round(float(ev["at"]) * 1000)))
        # Keep SFX strictly below voiceover (6-10 dB quieter than Orange Zone voice)
        vol = min(float(ev.get("volume", 0.45)), 0.65)
        inputs += ["-i", str(sfx_path)]
        lbl = f"[s{next_idx}]"
        parts.append(
            f"[{next_idx}:a]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,"
            f"volume={vol:.3f},adelay={delay_ms}|{delay_ms}{lbl}"
        )
        labels.append(lbl)
        next_idx += 1

    parts.append(
        f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:dropout_transition=0:normalize=0,"
        f"alimiter=limit=0.89[aout]"
    )
    run_ffmpeg(
        ffmpeg,
        [*inputs, "-filter_complex", ";".join(parts), "-map", "[aout]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)],
    )
    f_mean, f_max = measure_volume(ffmpeg, out_wav)
    print(f"Audio levels -> voice raw: {v_mean:.1f} dB (peak {v_max:.1f} dB) | final mix: {f_mean:.1f} dB (peak {f_max:.1f} dB)")


def render_segment(ffmpeg: str, clip: pathlib.Path, start: float, duration: float, out_path: pathlib.Path) -> None:
    vf = (
        f"scale={TARGET_WIDTH}:{TARGET_HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={TARGET_WIDTH}:{TARGET_HEIGHT},setsar=1,fps={TARGET_FPS},settb=1/15360"
    )
    run_ffmpeg(
        ffmpeg,
        [
            "-ss", f"{start:.3f}",
            "-t", f"{duration:.3f}",
            "-i", str(clip),
            "-an",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            str(out_path),
        ],
    )


def stitch_segments(
    ffmpeg: str,
    seg_files: list[pathlib.Path],
    segments: list[dict],
    transition_duration: float,
    out_video: pathlib.Path,
    cwd: pathlib.Path,
) -> None:
    has_tr = len(seg_files) > 1 and transition_duration > 0 and any(s.get("transition") for s in segments[:-1])
    if not has_tr:
        clist = cwd / "concat.txt"
        clist.write_text("\n".join(f"file '{p.name}'" for p in seg_files), encoding="utf-8")
        run_ffmpeg(ffmpeg, ["-f", "concat", "-safe", "0", "-i", clist.name, "-c", "copy", out_video.name], cwd=cwd)
        return

    inputs: list[str] = []
    for p in seg_files:
        inputs += ["-i", p.name]

    parts: list[str] = []
    cur = "[0:v]"
    cum = 0.0
    for idx in range(len(seg_files) - 1):
        cum += float(segments[idx]["duration"])
        offset = max(0.0, cum - transition_duration)
        tr = segments[idx].get("transition") or "fade"
        nxt = f"[v{idx + 1}]"
        parts.append(f"{cur}[{idx + 1}:v]xfade=transition={tr}:duration={transition_duration:.3f}:offset={offset:.3f}{nxt}")
        cur = nxt

    run_ffmpeg(
        ffmpeg,
        [*inputs, "-filter_complex", ";".join(parts), "-map", cur, "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", out_video.name],
        cwd=cwd,
    )


def stage_fonts(tmp_dir: pathlib.Path) -> str | None:
    """Copy skill Noto Sans Thai TTF weights into tmp_dir/fonts for reliable libass loading."""
    if not SKILL_FONTS_DIR.exists():
        return None
    ttfs = list(SKILL_FONTS_DIR.glob("*.ttf"))
    if not ttfs:
        return None
    dest = tmp_dir / "fonts"
    dest.mkdir(exist_ok=True)
    for f in ttfs:
        shutil.copyfile(f, dest / f.name)
    return "fonts"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render 9:16 TikTok video with transitions, SFX, animated overlays, and Noto Sans Thai text."
    )
    parser.add_argument("--project-dir", type=pathlib.Path, required=True)
    parser.add_argument("--audio", type=pathlib.Path, required=True, help="Processed 1.1x voiceover file")
    parser.add_argument("--cut-plan", type=pathlib.Path, default=None)
    parser.add_argument("--subs", type=pathlib.Path, default=None, help="Animated .ass or .srt subtitle file")
    parser.add_argument("--output", type=pathlib.Path, default=None)
    args = parser.parse_args()

    proj = args.project_dir.resolve()
    clips_dir = proj / "clips"
    sfx_dir = proj / "sfx"
    overlays_dir = proj / "overlays"
    out_path = (args.output or (proj / "output" / "final_tiktok.mp4")).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path = (args.cut_plan or (proj / "cut_plan.json")).resolve()

    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    segments = plan["segments"]
    sfx_events = plan.get("sfx", [])
    bgm_cfg = plan.get("bgm")
    overlay_events = plan.get("overlays", [])
    tr_dur = float(plan.get("transition_duration", 0.25))

    ffmpeg = get_ffmpeg_exe()
    with tempfile.TemporaryDirectory(prefix="tiktok_skill_") as tmp_s:
        tmp = pathlib.Path(tmp_s)
        voice_wav = tmp / "voice.wav"
        run_ffmpeg(
            ffmpeg,
            ["-i", str(args.audio.resolve()), "-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(voice_wav)],
        )

        mixed_wav = tmp / "mixed.wav"
        mix_sfx(ffmpeg, voice_wav, sfx_events, sfx_dir, mixed_wav, bgm_cfg=bgm_cfg, project_bgm_dir=proj / "bgm")

        use_tr = len(segments) > 1 and tr_dur > 0 and any(s.get("transition") for s in segments[:-1])
        seg_files: list[pathlib.Path] = []
        for idx, seg in enumerate(segments):
            clip_p = clips_dir / seg["clip"]
            if not clip_p.exists():
                raise FileNotFoundError(f"Clip not found: {clip_p}")
            rdur = float(seg["duration"]) + (tr_dur if (use_tr and idx < len(segments) - 1) else 0.0)
            sf = tmp / f"seg_{idx:03d}.mp4"
            render_segment(ffmpeg, clip_p, float(seg.get("clip_start", 0.0)), rdur, sf)
            seg_files.append(sf)

        stitched = tmp / "stitched.mp4"
        stitch_segments(ffmpeg, seg_files, segments, tr_dur, stitched, cwd=tmp)

        # Build final compositing filter_complex: [stitched] + animated overlays + Noto Sans Thai ASS/SRT
        final_inputs: list[str] = ["-i", stitched.name, "-i", mixed_wav.name]
        filter_parts: list[str] = []
        cur_v = "[0:v]"

        for idx, ov in enumerate(overlay_events):
            ov_path = resolve_asset(ov["file"], overlays_dir, SKILL_OVERLAYS_DIR, "Overlay")
            local_ov = tmp / f"ov_{idx}{ov_path.suffix.lower()}"
            shutil.copyfile(ov_path, local_ov)
            in_idx = idx + 2
            if local_ov.suffix.lower() == ".gif":
                final_inputs += ["-ignore_loop", "0", "-i", local_ov.name]
            else:
                final_inputs += ["-stream_loop", "-1", "-i", local_ov.name]

            size = int(ov.get("size", 180))
            start = float(ov["start"])
            end = float(ov["end"])
            x = int(ov.get("x", 820))
            y = int(ov.get("y", 1220))
            ov_lbl = f"[ov{idx}]"
            out_lbl = f"[vo{idx}]"
            filter_parts.append(
                f"[{in_idx}:v]scale={size}:-1:flags=lanczos,format=rgba,"
                f"setpts=PTS-STARTPTS+{start:.3f}/TB{ov_lbl}"
            )
            filter_parts.append(
                f"{cur_v}{ov_lbl}overlay=x={x}:y={y}:enable='between(t,{start:.3f},{end:.3f})':"
                f"eof_action=pass:shortest=0{out_lbl}"
            )
            cur_v = out_lbl

        fonts_rel = stage_fonts(tmp)
        sub_filter: str | None = None
        if args.subs and args.subs.exists():
            sub_ext = args.subs.suffix.lower()
            local_sub = tmp / f"subs{sub_ext}"
            shutil.copyfile(args.subs.resolve(), local_sub)
            if sub_ext == ".ass":
                sub_filter = f"ass={local_sub.name}:fontsdir={fonts_rel}" if fonts_rel else f"ass={local_sub.name}"
            else:
                style = (
                    "FontName=Noto Sans Thai,FontSize=13,Bold=1,PrimaryColour=&H00FFFFFF,"
                    "OutlineColour=&H00000000,BackColour=&H66000000,BorderStyle=1,"
                    "Outline=2,Shadow=1,Alignment=2,MarginV=72,MarginL=24,MarginR=28"
                )
                sub_filter = (
                    f"subtitles={local_sub.name}:fontsdir={fonts_rel}:force_style='{style}'"
                    if fonts_rel
                    else f"subtitles={local_sub.name}:force_style='{style}'"
                )

        if filter_parts or sub_filter:
            if sub_filter:
                filter_parts.append(f"{cur_v}{sub_filter}[vfinal]")
                cur_v = "[vfinal]"
            final_args = [
                *final_inputs,
                "-filter_complex",
                ";".join(filter_parts),
                "-map",
                cur_v,
                "-map",
                "1:a:0",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "19",
                "-pix_fmt",
                "yuv420p",
            ]
        else:
            final_args = [*final_inputs, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy"]

        final_args += ["-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out_path)]
        run_ffmpeg(ffmpeg, final_args, cwd=tmp)

    info = probe_video_info(ffmpeg, out_path)
    print(f"Done: {out_path} ({info['width']}x{info['height']}, {info['duration']}s, audio={info['has_audio']})")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
