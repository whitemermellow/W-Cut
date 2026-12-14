"""Render compact Thai sticker subtitles using libass (1:1 synced with Thai-Pop-Studio.html)."""

from math import cos, sin, exp, ceil, pi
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

FONT_GLOBS = {
    "kanit": "Kanit-*.ttf",
    "prompt": "Prompt-*.ttf",
    "mitr": "Mitr-*.ttf",
    "playpen sans thai": "PlaypenSansThai-*.ttf",
    "chakra petch": "ChakraPetch-*.ttf",
    "ibm plex sans thai": "IBMPlexSansThai-*.ttf",
    "ibm plex sans thai looped": "IBMPlexSansThaiLooped-*.ttf",
    "sriracha": "Sriracha-*.ttf",
    "pattaya": "Pattaya-*.ttf",
    "leelawadee ui": "Leelaw*.ttf",
    "tahoma": "tahoma*.ttf",
}

EFFECT_CHOICES = [
    "full",
    "bounce",
    "wiggle",
    "squash",
    "stagger",
    "elastic",
    "wave",
    "shine",
    "shake",
    "flip",
    "slideup",
    "pulse",
    "drop",
]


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
    r = [
        round(int(c1[i : i + 2], 16) + (int(c2[i : i + 2], 16) - int(c1[i : i + 2], 16)) * t)
        for i in (0, 2, 4)
    ]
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


def thai_clusters(word):
    """Split text into Thai-safe grapheme clusters (combining marks stay attached to base char)."""
    clusters = []
    for ch in word:
        if clusters and unicodedata.category(ch) in ("Mn", "Mc", "Me"):
            clusters[-1] += ch
        else:
            clusters.append(ch)
    return clusters or [word]


def font_ass_tag(font_name, weight):
    """Return ASS \\fn...\\b... tag for either bundled Noto Sans Thai or installed Windows Thai fonts."""
    if not font_name or font_name.strip().casefold() == "noto sans thai":
        w = 350 if int(weight) <= 450 else 900
        return rf"\fnNoto Sans Thai W{w}"
    return rf"\fn{font_name.strip()}\b{int(weight)}"


def prepare_fonts(root, font_name="Noto Sans Thai"):
    fonts = root / "fonts"
    fonts.mkdir(exist_ok=True)
    for weight in [350, 900]:
        local_cached = ASSETS / "fonts" / f"Noto{weight}.ttf"
        cached = (
            local_cached
            if local_cached.exists()
            else Path.home() / ".codex" / "cartoon-pop-runtime" / f"Noto{weight}.ttf"
        )
        if cached.exists() and not (fonts / cached.name).exists():
            shutil.copyfile(cached, fonts / cached.name)

    key = (font_name or "").strip().casefold()
    pattern = FONT_GLOBS.get(key)
    if pattern:
        search_dirs = [
            ASSETS / "fonts",
            Path.home() / "AppData/Local/Microsoft/Windows/Fonts",
            Path("C:/Windows/Fonts"),
        ]
        for d in search_dirs:
            if not d.exists():
                continue
            for p in d.glob(pattern):
                if not (fonts / p.name).exists():
                    try:
                        shutil.copyfile(p, fonts / p.name)
                    except OSError:
                        pass


@lru_cache(maxsize=64)
def measure(words, font_name="Noto Sans Thai", weight=900):
    """Measure shaped ink on an exact 1080x1920 canvas matching PlayResX/PlayResY."""
    head = (ASSETS / "tight1.ass").read_text(encoding="utf8").split("Dialogue:")[0]
    fn_tag = font_ass_tag(font_name, weight)
    band_h = 280
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        prepare_fonts(root, font_name)
        for j, word in enumerate(words):
            cy = 160 + band_h * j
            head += (
                r"Dialogue: 1,0:00:00.00,0:00:01.00,Main,,0,0,0,,"
                + rf"{{\an5\pos(540,{cy}){fn_tag}\fs180\1c&HFFFFFF&\bord0\shad0}}"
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
                "color=black:s=1080x1920:d=0.04:r=25",
                "-vf",
                "ass=measure.ass:fontsdir=fonts,format=gray",
                "-frames:v",
                "1",
                "-f",
                "rawvideo",
                "-",
            ],
            cwd=root,
        )
    result = []
    for j in range(len(words)):
        y0 = max(0, 20 + band_h * j)
        y1 = min(1920, y0 + band_h)
        band = pixels[y0 * 1080 : y1 * 1080]
        h_rows = y1 - y0
        xs = [x for x in range(1080) if any(band[y * 1080 + x] > 16 for y in range(h_rows))]
        if not xs:
            result.append((180.0, 0.0))
        else:
            left, right = xs[0], xs[-1] + 1
            result.append((right - left, (left + right) / 2 - 540))
    return tuple(result)


def animate(
    head,
    style,
    lead,
    words,
    start,
    end,
    base_colors,
    edge,
    shadow,
    pos="center",
    color_mode="cluster",
    font_name="Noto Sans Thai",
    weight=900,
    amp=1.0,
    smooth="silky",
    effect="full",
):
    pos_y = {
        "top": (185, 345),
        "bottom": (1315, 1475),
        "center": (1070, 1244 if style == 1 else 1236),
    }
    lead_y, base_y = pos_y.get(pos, pos_y["center"])
    metrics = measure(tuple(words), font_name, weight)
    gaps = [(28 if w.startswith(" ") else 7) if j else 0 for j, w in enumerate(words)]
    fit = min(1, 788 / max(1, sum(w for w, _ in metrics) + sum(gaps)))
    duration = end - start
    events = [head.rstrip()]

    # Precompute word/cluster colors
    word_colors = spread_colors(base_colors, len(words), "gradient" if color_mode == "cluster" else color_mode)
    cluster_lists = [thai_clusters(w.strip()) for w in words]
    total_clusters = sum(len(cl) for cl in cluster_lists)
    # 6-step smooth gradient mapped across all Thai grapheme clusters in the phrase
    six_stops = spread_colors(base_colors, 6, "gradient")
    cluster_palette = spread_colors(
        [six_stops[0], six_stops[2], six_stops[5]], max(total_clusters, 1), "gradient"
    )
    word_colored_texts = []
    c_idx = 0
    for j, cl in enumerate(cluster_lists):
        if color_mode == "cluster" and total_clusters > 1:
            colored_str = "".join(
                rf"{{\1c&H{cluster_palette[c_idx + k]}&}}{ch}" for k, ch in enumerate(cl)
            )
            word_colored_texts.append(colored_str)
            c_idx += len(cl)
        else:
            word_colored_texts.append(words[j].strip())

    silky = smooth != "snappy"
    freq = 4.4 if silky else 6.2
    lead_fn = font_ass_tag("Noto Sans Thai" if font_name == "Noto Sans Thai" else font_name, 350 if font_name == "Noto Sans Thai" else 400)
    main_fn = font_ass_tag(font_name, weight)

    def elastic(u):
        if u <= 0:
            return 0.0
        return 1 - exp(-(7.5 if silky else 10.5) * u) * cos((13 if silky else 19) * u)

    for i in range(ceil(duration * 30)):
        time = i / 30
        t = time * max(1, 1.28 / duration)
        left = stamp(start + time)
        right = stamp(min(end, start + (i + 1) / 30))
        if left == right:
            continue
        exit_scale = min(1, (duration - time) / 0.14)

        def draw(layer, x, y, text, size, color, border, stroke, angle, sx, sy, extra="", is_lead=False):
            if min(sx, sy) < 0.025:
                return
            fn = lead_fn if is_lead else main_fn
            tags = (
                rf"\pos({x:.2f},{y:.2f}){fn}\fs{size}\fscx{sx * 100:.2f}\fscy{sy * 100:.2f}\frz{angle:.2f}\bord{border:.1f}\shad0\1c&H{color}&\3c&H{stroke}&"
                + extra
            )
            events.append(f"Dialogue: {layer},{left},{right},Main,,0,0,0,,{{" + tags + "}" + text)

        if lead.strip():
            subtitle = (1.0 if amp < 0.01 else elastic(t + 1 / 60)) * exit_scale
            draw(1, 526, lead_y, lead, 79, "FFFFFF", 6, edge, 0, subtitle, subtitle, is_lead=True)

        poses = []
        for j, (width, offset) in enumerate(metrics):
            stagger = 0.135 if style == 1 else 0.16
            u = t - 0.09 - j * stagger
            if amp < 0.01:
                s = fit * exit_scale
                sx, sy, y, r, alpha_tag = s, s, base_y, 0.0, ""
            else:
                pop = elastic(u) if u < 1.2 else 1.0
                s = (1.0 + (pop - 1.0) * min(1.25, amp)) * fit * exit_scale if u > 0 else 0.0
                u = max(u, 0.0)
                phase = u * freq
                hop = (
                    max(0.0, sin(phase * 0.85)) ** 2.2
                    if silky
                    else (max(0.0, sin(((u + 0.05) % 1.06) * 10)) ** 2 if ((u + 0.05) % 1.06) < 0.32 else 0.0)
                )
                sx, sy, y, r, alpha_tag = s, s, float(base_y), 0.0, ""

                if effect == "full":
                    if style == 1:
                        sx = s * (1 - 0.04 * hop * amp)
                        sy = s * (1 + 0.10 * hop * amp)
                        y = base_y - 34 * hop * amp + 8 * sin(phase) * amp
                        r = ((4, 0, -4)[j % 3] + 3.5 * sin(phase * 0.9)) * amp + exp(-9 * u) * 20 * amp
                    else:
                        sx = s * (1 + 0.05 * sin(phase) * amp)
                        sy = s * (1 - 0.065 * sin(phase) * amp)
                        y = base_y + 22 * sin(phase) * amp + 110 * exp(-11 * u) * amp
                        r = 5.0 * sin(phase * 0.85) * amp
                elif effect == "bounce":
                    y = base_y - 46 * hop * amp
                elif effect == "wiggle":
                    r = 10.0 * sin(phase) * amp
                elif effect == "squash":
                    sx = s * (1 + 0.11 * sin(phase) * amp)
                    sy = s * (1 - 0.16 * sin(phase) * amp)
                elif effect == "wave":
                    y = base_y + 28 * sin(phase) * amp
                elif effect == "pulse":
                    p_sc = 1 + 0.11 * sin(t * 4.5) * amp
                    sx = sy = s * p_sc
                elif effect == "shake":
                    x_j = 12 * sin(t * 48) * max(0.0, sin(t * 3.2)) * amp
                    offset -= x_j
                elif effect == "elastic":
                    q = t % 2.0
                    el_p = 1 - exp(-5.5 * q) * cos(13 * q)
                    sx = sy = fit * exit_scale * (1 + (el_p - 1) * amp)
                elif effect == "slideup":
                    q = min(1.0, u * 2.2)
                    y = base_y + 90 * ((1 - q) ** 2) * amp
                elif effect == "drop":
                    q = u % 2.0
                    dy = -140 * (1 - (q / 0.36) ** 2) if q < 0.36 else -40 * abs(sin((q - 0.36) * 11)) * exp(-4.5 * (q - 0.36))
                    y = base_y + dy * amp
                elif effect == "shine":
                    y = base_y + 6 * sin(phase) * amp

            poses.append((width * (sx if u > 0.13 else fit * exit_scale), offset * sx, y, r, sx, sy))

        cursor = 526 - (sum(v[0] for v in poses) + sum(gaps) * fit * exit_scale) / 2
        for j, (w, offset, y, r, sx, sy) in enumerate(poses):
            cursor += gaps[j] * fit * exit_scale
            x = cursor + w / 2 - offset
            cursor += w
            c = word_colors[j % len(word_colors)]
            first = 4 if style == 1 else 2
            layers = (
                [(16, edge, 21, "FFFFFF"), (14, shadow, 13, edge), (7, shadow, 9, shadow), (0, c, 8, edge)]
                if style == 1
                else [(16, edge, 26, "FFFFFF"), (17, edge, 19, edge), (9, shadow, 15, shadow), (0, c, 9, edge)]
            )
            for k, (dy, color, b, stroke) in enumerate(layers):
                txt = word_colored_texts[j] if k == len(layers) - 1 else words[j].strip()
                draw(first + k, x, y + dy * fit, txt, 180, color, b * fit, stroke, r, sx, sy)

            if style == 2 and sx > 0.05:
                z = (0.47 + 0.18 * sin(8 * t + j) * max(0.3, amp)) * sx
                draw(
                    9,
                    x + w * 0.43,
                    y - 101 * fit,
                    "m 0 40 l 30 30 40 0 50 30 80 40 50 50 40 80 30 50",
                    20,
                    "FFFFFF",
                    2,
                    edge,
                    38 * sin(6 * t + j) * max(0.3, amp),
                    z,
                    z,
                    r"\p1",
                )

            if effect in ("full", "shine"):
                phase_s = (t - min(1.0, duration * 0.4)) % 2.0
                if phase_s < 0.78 and t >= min(1.0, duration * 0.4):
                    q = int(245 + phase_s * 1480)
                    alphas = (("70", "18") if effect == "shine" else ("AA", "48"))
                    for thickness, alpha in ((86, alphas[0]), (32, alphas[1])):
                        clip = rf"\alpha&H{alpha}&\clip(m {q} 0 l {q + thickness} 0 {q + thickness - 370} 1920 {q - 370} 1920)"
                        draw(12, x, y, words[j].strip(), 180, "FFFFFF", 0, edge, r, sx, sy, clip)
    return "\n".join(events) + "\n"


def compose(
    style,
    lead,
    words,
    start,
    end,
    still,
    theme="Classic",
    pos="center",
    color_mode="cluster",
    font_name="Noto Sans Thai",
    weight=900,
    amp=1.0,
    smooth="silky",
    effect="full",
):
    if style not in (1, 2) or not 0 <= start < end or not 1 <= len(words) <= 6:
        raise ValueError("Check style, cue times and word count (1-6)")
    for text in [lead, *words]:
        if text and (re.search(r"[{}\\\x00-\x1f]", text) or unicodedata.category(text[0]).startswith("M")):
            raise ValueError("Use complete Thai words without markup")
    source = (ASSETS / f"tight{style}.ass").read_text(encoding="utf8")
    first, second, third, edge, shadow = palette(style, theme)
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
            [first, second, third],
            edge,
            shadow,
            pos=pos,
            color_mode=color_mode,
            font_name=font_name,
            weight=weight,
            amp=amp,
            smooth=smooth,
            effect=effect,
        )
    colors = spread_colors([first, second, third], len(words), "gradient" if color_mode == "cluster" else color_mode)
    result = []
    for line in source.splitlines():
        if not line.startswith("Dialogue:"):
            result.append(line)
            continue
        h, body = line.split("}", 1)
        h = re.sub(r"&H([A-F0-9]{6})&", lambda m: "&H" + mapping.get(m[1], m[1]) + "&", h)
        h = h.replace("0:00:00.00,0:00:03.00", stamp(start) + "," + stamp(end))
        if body == "ด้านหลังมี":
            body = lead
        elif body.startswith("ร่อง"):
            colored = body != "ร่องเก็บสาย"
            body = ""
            for j, word in enumerate(words):
                tags = (r"\1c&H" + colors[j % len(colors)] + "&") if colored and j else ""
                body += ("{" + tags + "}" if tags else "") + word
        result.append(h + "}" + body)
    return "\n".join(result) + "\n"


def render(src, dst, ass, at=0, font_name="Noto Sans Thai"):
    src, dst = Path(src).resolve(), Path(dst).resolve()
    if not src.is_file() or dst.exists() or dst.suffix.lower() not in (".mp4", ".png"):
        raise ValueError("Provide existing media and a new .png or .mp4 output")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "overlay.ass").write_text(ass, encoding="utf8")
        prepare_fonts(root, font_name)
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-n"]
        still = dst.suffix.lower() == ".png"
        if still:
            cmd += ["-ss", str(at)]
        cmd += ["-i", str(src), "-vf", "ass=overlay.ass:fontsdir=fonts"]
        cmd += (
            ["-frames:v", "1"]
            if still
            else [
                "-map", "0:v:0",
                "-map", "0:a?",
                "-c:v", "libx264",
                "-crf", "16",
                "-preset", "veryfast",
                "-pix_fmt", "yuv420p",
                "-c:a", "copy",
                "-movflags", "+faststart",
            ]
        )
        subprocess.run(cmd + [str(dst)], cwd=root, check=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Thai Cartoon Pop 30fps Sticker Renderer (1:1 with Thai-Pop-Studio.html)")
    p.add_argument("source")
    p.add_argument("output")
    p.add_argument("--style", type=int, choices=[1, 2], required=True)
    p.add_argument("--theme", default="Classic", help="T0-T11 or " + ", ".join(THEMES))
    p.add_argument("--font", default="Noto Sans Thai", help="Installed Thai font family name")
    p.add_argument("--weight", type=int, default=900, help="Font weight (400/600/700/900)")
    p.add_argument("--pos", default="bottom", choices=["top", "bottom", "center"])
    p.add_argument("--color-mode", default="cluster", choices=["cluster", "gradient", "cycle", "accent"])
    p.add_argument("--amp", type=float, default=1.0, help="Motion intensity 0.0-2.0 (e.g. 0.3=30%)")
    p.add_argument("--smooth", default="silky", choices=["silky", "snappy"])
    p.add_argument("--effect", default="full", choices=EFFECT_CHOICES)
    p.add_argument("--lead", default="")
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
            font_name=a.font,
            weight=a.weight,
            amp=a.amp,
            smooth=a.smooth,
            effect=a.effect,
        ),
        a.at,
        font_name=a.font,
    )
