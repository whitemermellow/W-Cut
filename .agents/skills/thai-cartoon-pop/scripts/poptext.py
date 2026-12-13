"""Render compact Thai sticker subtitles using libass."""

from math import cos, sin, exp, ceil
from functools import lru_cache
import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path
import shutil
import unicodedata
import imageio_ffmpeg

ASSETS = Path(__file__).resolve().parents[1] / "assets"


THEMES = json.loads((ASSETS / "themes.json").read_text(encoding="utf8"))


def palette(style, theme):
    for idx, (name, variants) in enumerate(THEMES.items()):
        if theme.strip().casefold() in (name.casefold(), f"t{idx}"):
            return [rgb[4:] + rgb[2:4] + rgb[:2] for rgb in variants[style - 1].split()]
    raise ValueError("Unknown theme. Choose " + ", ".join(THEMES))


def stamp(s):
    minutes, cs = divmod(round(s * 100), 6000)
    hours, m = divmod(minutes, 60)
    return f"{hours}:{m:02d}:{cs // 100:02d}.{cs % 100:02d}"


def _mix_bgr(c1, c2, t):
    r = [round(int(c1[i : i + 2], 16) + (int(c2[i : i + 2], 16) - int(c1[i : i + 2], 16)) * t) for i in (0, 2, 4)]
    return "".join(f"{v:02X}" for v in r)


def spread_colors(colors, count, mode="gradient"):
    if count <= 1:
        return [colors[0]]
    if mode == "cycle":
        return [colors[i % len(colors)] for i in range(count)]
    if mode == "accent":
        return ["FFFFFF"] * (count - 1) + [colors[0]]
    if count == 2:
        return [colors[0], colors[2]]
    if count == 3:
        return list(colors[:3])
    out = []
    for i in range(count):
        u = i / (count - 1)
        if u <= 0.5:
            out.append(_mix_bgr(colors[0], colors[1], u * 2))
        else:
            out.append(_mix_bgr(colors[1], colors[2], (u - 0.5) * 2))
    return out


def compose(style, lead, words, start, end, still, theme="Classic", pos="center", color_mode="gradient"):
    if style not in (1, 2) or not 0 <= start < end or not 1 <= len(words) <= 6:
        raise ValueError("Check style, cue times and word count (1-6)")
    for text in [lead, *words]:
        if (
            not text.strip()
            or re.search(r"[{}\\\x00-\x1f]", text)
            or unicodedata.category(text[0]).startswith("M")
        ):
            raise ValueError("Use complete Thai words without markup")
    source = (ASSETS / f"tight{style}.ass").read_text(encoding="utf8")
    first, second, third, edge, shadow = palette(style, theme)
    colors = spread_colors([first, second, third], len(words), color_mode)
    base = palette(style, "Classic")
    mapping = {base[0]: first, base[3]: edge, base[4]: shadow, "241425": edge}
    if style == 2 and edge == base[3]:
        mapping["241425"] = "241425"
    if not still:
        return animate(
            source.split("Dialogue:")[0],
            style,
            lead,
            words,
            start,
            end,
            colors,
            edge,
            shadow,
            pos=pos,
        )
    result = []
    for line in source.splitlines():
        if not line.startswith("Dialogue:"):
            result.append(line)
            continue
        h, body = line.split("}", 1)
        h = re.sub(
            r"&H([A-F0-9]{6})&", lambda m: "&H" + mapping.get(m[1], m[1]) + "&", h
        )
        h = h.replace("0:00:00.00,0:00:03.00", stamp(start) + "," + stamp(end))
        if body == "ด้านหลังมี":
            body = lead
        elif body.startswith("ร่อง"):
            colored = body != "ร่องเก็บสาย"
            body = ""
            for j, word in enumerate(words):
                tags = (r"\1c&H" + colors[j % 3] + "&") if colored and j else ""
                body += ("{" + tags + "}" if tags else "") + word
        result.append(h + "}" + body)
    return "\n".join(result) + "\n"


def prepare_fonts(root):
    fonts = root / "fonts"
    fonts.mkdir()
    for weight in [350, 900]:
        local_cached = ASSETS / "fonts" / f"Noto{weight}.ttf"
        cached = (
            local_cached
            if local_cached.exists()
            else Path.home() / ".codex" / "cartoon-pop-runtime" / f"Noto{weight}.ttf"
        )
        if cached.exists():
            shutil.copyfile(cached, fonts / cached.name)
        else:
            from fontTools.ttLib import TTFont
            from fontTools.varLib.instancer import instantiateVariableFont

            font = next(
                (
                    p
                    for d in [
                        Path.home() / "AppData/Local/Microsoft/Windows/Fonts",
                        Path("C:/Windows/Fonts"),
                    ]
                    for p in d.glob("NotoSansThai-VariableFont*.ttf")
                ),
                None,
            )
            if not font:
                raise FileNotFoundError("Install Noto Sans Thai variable font")
            f = instantiateVariableFont(TTFont(font), dict(wght=weight, wdth=100))
            for rec in f["name"].names:
                if rec.nameID in (1, 2, 4, 6, 16, 17):
                    rec.string = (
                        {
                            2: "Regular",
                            17: "Regular",
                            6: f"NotoSansThaiW{weight}",
                        }.get(rec.nameID, f"Noto Sans Thai W{weight}")
                    ).encode(rec.getEncoding())
            f.save(fonts / cached.name)


@lru_cache(maxsize=64)
def measure(words):
    """Measure shaped ink with the same libass engine used in the output."""
    head = (ASSETS / "tight1.ass").read_text(encoding="utf8").split("Dialogue:")[0]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        prepare_fonts(root)
        for j, word in enumerate(words):
            head += (
                r"Dialogue: 1,0:00:00.00,0:00:01.00,Main,,0,0,0,,"
                + rf"{{\pos(540,{180 + 320 * j})\fnNoto Sans Thai W900\fs180\bord0\shad0}}"
                + word.strip()
                + "\n"
            )
        (root / "measure.ass").write_text(head, encoding="utf8")
        pixels = subprocess.check_output(
            [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=black:s=1080x1920",
                "-vf",
                "ass=measure.ass:fontsdir=fonts",
                "-frames:v",
                "1",
                "-pix_fmt",
                "gray",
                "-f",
                "rawvideo",
                "-",
            ],
            cwd=root,
        )
    bounds = []
    for j in range(len(words)):
        ink = pixels[(20 + 320 * j) * 1080 : (340 + 320 * j) * 1080]
        xs = {i % 1080 for i, v in enumerate(ink) if v > 60}
        if not xs or min(xs) < 2 or max(xs) > 1077:
            raise ValueError("Split long or unsupported words into shorter groups")
        bounds.append((max(xs) - min(xs) + 1, (max(xs) + min(xs) + 1) / 2 - 540))
    return bounds


def animate(head, style, lead, words, start, end, colors, edge, shadow, pos="center"):
    pos_y = {"top": (185, 345), "bottom": (1315, 1475), "center": (1070, 1244 if style == 1 else 1236)}
    lead_y, base_y = pos_y.get(pos, pos_y["center"])
    metrics = measure(tuple(words))
    gaps = [(28 if w.startswith(" ") else 7) if j else 0 for j, w in enumerate(words)]
    fit = min(1, 788 / (sum(w for w, _ in metrics) + sum(gaps)))
    duration = end - start
    events = [head.rstrip()]

    def elastic(u):
        return 0 if u <= 0 else 1 - exp(-10 * u) * cos(19 * u)

    for i in range(ceil(duration * 30)):
        time = i / 30
        t = time * max(1, 1.28 / duration)
        left = stamp(start + time)
        right = stamp(min(end, start + (i + 1) / 30))
        if left == right:
            continue
        exit_scale = min(1, (duration - time) / 0.14)

        def draw(
            layer,
            x,
            y,
            text,
            size,
            color,
            border,
            stroke,
            angle,
            sx,
            sy,
            extra="",
            weight=900,
        ):
            if min(sx, sy) < 0.025:
                return
            tags = (
                rf"\pos({x:.2f},{y:.2f})\fnNoto Sans Thai W{weight}\fs{size}\fscx{sx * 100:.2f}\fscy{sy * 100:.2f}\frz{angle:.2f}\bord{border:.1f}\shad0\1c&H{color}&\3c&H{stroke}&"
                + extra
            )
            events.append(
                f"Dialogue: {layer},{left},{right},Main,,0,0,0,,{{" + tags + "}" + text
            )

        subtitle = elastic(t + 1 / 60) * exit_scale
        draw(
            1, 526, lead_y, lead, 79, "FFFFFF", 6, edge, 0, subtitle, subtitle, weight=350
        )
        poses = []
        for j, (width, offset) in enumerate(metrics):
            u = t - 0.09 - j * (0.135 if style == 1 else 0.16)
            s = elastic(u) * fit * exit_scale
            u = max(u, 0)
            if style == 1:
                beat = (u + 0.05) % 1.06
                jump = max(0, sin(beat * 10)) ** 2 if beat < 0.32 else 0
                sx = s * (1 - 0.045 * jump)
                sy = s * (1 + 0.11 * jump)
                y = base_y - 36 * jump + 8 * sin(6 * u)
                r = (5, 0, -5)[j % 3] + 4 * sin(7 * u) + exp(-9 * u) * 26
            else:
                sx = s * (1 + 0.06 * sin(6 * u))
                sy = s * (1 - 0.075 * sin(6 * u))
                y = base_y + 25 * sin(7 * u) + 130 * exp(-13 * u)
                r = 6 * sin(6 * u)
            poses.append(
                (
                    width * (sx if u > 0.13 else fit * exit_scale),
                    offset * sx,
                    y,
                    r,
                    sx,
                    sy,
                )
            )
        cursor = 526 - (sum(v[0] for v in poses) + sum(gaps) * fit * exit_scale) / 2
        for j, (w, offset, y, r, sx, sy) in enumerate(poses):
            cursor += gaps[j] * fit * exit_scale
            x = cursor + w / 2 - offset
            cursor += w
            c = colors[j % len(colors)]
            first = 4 if style == 1 else 2
            layers = (
                [
                    (16, edge, 21, "FFFFFF"),
                    (14, shadow, 13, edge),
                    (7, shadow, 9, shadow),
                    (0, c, 8, edge),
                ]
                if style == 1
                else [
                    (16, edge, 26, "FFFFFF"),
                    (17, edge, 19, edge),
                    (9, shadow, 15, shadow),
                    (0, c, 9, edge),
                ]
            )
            for k, (dy, color, b, stroke) in enumerate(layers):
                draw(
                    first + k,
                    x,
                    y + dy * fit,
                    words[j].strip(),
                    180,
                    color,
                    b * fit,
                    stroke,
                    r,
                    sx,
                    sy,
                )
            if style == 2 and sx > 0.05:
                z = (0.47 + 0.18 * sin(8 * t + j)) * sx
                draw(
                    9,
                    x + w * 0.43,
                    y - 101 * fit,
                    "m 0 40 l 30 30 40 0 50 30 80 40 50 50 40 80 30 50",
                    20,
                    "FFFFFF",
                    2,
                    edge,
                    38 * sin(6 * t + j),
                    z,
                    z,
                    r"\p1",
                )
            phase = (t - min(1.22, duration * 0.5)) % 2.0
            if phase < 0.78 and t >= min(1.22, duration * 0.5):
                q = int(245 + phase * 1480)
                for thickness, alpha in ((86, "AA"), (32, "48")):
                    clip = rf"\alpha&H{alpha}&\clip(m {q} 0 l {q + thickness} 0 {q + thickness - 370} 1920 {q - 370} 1920)"
                    draw(
                        12,
                        x,
                        y,
                        words[j].strip(),
                        180,
                        "FFFFFF",
                        0,
                        edge,
                        r,
                        sx,
                        sy,
                        clip,
                    )
    return "\n".join(events) + "\n"


def render(src, dst, ass, at=0):
    src, dst = Path(src).resolve(), Path(dst).resolve()
    if not src.is_file() or dst.exists() or dst.suffix.lower() not in (".mp4", ".png"):
        raise ValueError("Provide existing media and a new .png or .mp4 output")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "overlay.ass").write_text(ass, encoding="utf8")
        prepare_fonts(root)
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-n"]
        still = dst.suffix.lower() == ".png"
        if still:
            cmd += ["-ss", str(at)]
        cmd += ["-i", str(src), "-vf", "ass=overlay.ass:fontsdir=fonts"]
        cmd += (
            ["-frames:v", "1"]
            if still
            else [
                "-map",
                "0:v:0",
                "-map",
                "0:a?",
                "-c:v",
                "libx264",
                "-crf",
                "16",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "copy",
                "-movflags",
                "+faststart",
            ]
        )
        subprocess.run(cmd + [str(dst)], cwd=root, check=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--theme", default="Classic", help="T0-T11 or " + ", ".join(THEMES))
    p.add_argument("--pos", default="center", choices=["top", "bottom", "center"])
    p.add_argument("--color-mode", default="gradient", choices=["gradient", "cycle", "accent"])
    p.add_argument("source")
    p.add_argument("output")
    p.add_argument("--style", type=int, choices=[1, 2], required=True)
    p.add_argument("--lead", required=True)
    p.add_argument("--words", nargs="+", required=True)
    p.add_argument("--at", type=float, default=0)
    p.add_argument("--start", type=float, default=0)
    p.add_argument("--end", type=float, default=3)
    a = p.parse_args()
    still = a.output.lower().endswith(".png")
    render(
        a.source,
        a.output,
        compose(
            a.style,
            a.lead,
            a.words,
            0 if still else a.start,
            3 if still else a.end,
            still,
            a.theme,
            pos=a.pos,
            color_mode=a.color_mode,
        ),
        a.at,
    )
