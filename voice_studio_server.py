"""
W-Cut Voice Studio Local Server (DeepFilterNet3 AI Denoiser)
------------------------------------------------------------
Serves Voice-Studio.html & Thai-Pop-Studio.html on http://127.0.0.1:8765
and exposes POST /api/denoise powered by standalone DeepFilterNet3 (bin/deep-filter.exe).

Usage:
    python voice_studio_server.py
    python voice_studio_server.py --port 8765 --no-browser
"""

from __future__ import annotations

import argparse
import http.server
import json
import pathlib
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser

ROOT_DIR = pathlib.Path(__file__).resolve().parent


def find_deep_filter() -> pathlib.Path | None:
    candidates = [
        ROOT_DIR / "bin" / "deep-filter.exe",
        ROOT_DIR / ".agents" / "skills" / "tiktok-voice-editor" / "bin" / "deep-filter.exe",
    ]
    for c in candidates:
        if c.exists():
            return c
    found = shutil.which("deep-filter")
    return pathlib.Path(found) if found else None


def get_ffmpeg() -> str:
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        found = shutil.which("ffmpeg")
        if found:
            return found
        raise RuntimeError("FFmpeg not found. Install: python -m pip install imageio-ffmpeg")


class VoiceStudioHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT_DIR), **kwargs)

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Filename")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            self.send_response(302)
            self.send_header("Location", "/Voice-Studio.html")
            self.end_headers()
            return
        if parsed.path == "/api/health":
            df = find_deep_filter()
            payload = json.dumps(
                {
                    "ok": df is not None,
                    "engine": "DeepFilterNet3 (v0.5.6)",
                    "binary": str(df) if df else None,
                },
                ensure_ascii=False,
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        return super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/denoise":
            self.send_error(404, "Not Found")
            return

        df_exe = find_deep_filter()
        if not df_exe:
            self._send_json(500, {"error": "deep-filter.exe not found in bin/"})
            return

        qs = urllib.parse.parse_qs(parsed.query)
        try:
            atten = max(0, min(100, int(float(qs.get("atten", ["100"])[0]))))
        except ValueError:
            atten = 100
        use_pf = qs.get("pf", ["1"])[0] not in ("0", "false", "False")

        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 200 * 1024 * 1024:
            self._send_json(400, {"error": "Invalid audio size (must be 1B - 200MB)"})
            return

        raw_bytes = self.rfile.read(length)
        orig_name = urllib.parse.unquote(self.headers.get("X-Filename", "input.wav"))
        ext = pathlib.Path(orig_name).suffix.lower()
        if ext not in (".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac", ".webm", ".mp4"):
            ext = ".bin"

        t0 = time.perf_counter()
        try:
            ffmpeg = get_ffmpeg()
            with tempfile.TemporaryDirectory(prefix="df_studio_") as tmp:
                tmp_dir = pathlib.Path(tmp)
                raw_path = tmp_dir / f"raw{ext}"
                wav48_path = tmp_dir / "input_48k.wav"
                out_dir = tmp_dir / "out"
                out_dir.mkdir()
                raw_path.write_bytes(raw_bytes)

                # 1. Convert any input format to 48kHz stereo/mono PCM WAV required by DeepFilterNet3
                r_ff = subprocess.run(
                    [
                        ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                        "-i", str(raw_path),
                        "-ar", "48000", "-c:a", "pcm_s16le",
                        str(wav48_path),
                    ],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                )
                if r_ff.returncode != 0 or not wav48_path.exists():
                    self._send_json(500, {"error": f"FFmpeg decode failed: {r_ff.stderr}"})
                    return

                # 2. Run DeepFilterNet3 standalone Rust binary
                df_cmd = [str(df_exe), "-D", "-a", str(atten), "-o", str(out_dir)]
                if use_pf:
                    df_cmd.append("--pf")
                df_cmd.append(str(wav48_path))

                r_df = subprocess.run(
                    df_cmd,
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                )
                cleaned_path = out_dir / wav48_path.name
                if r_df.returncode != 0 or not cleaned_path.exists():
                    self._send_json(500, {"error": f"DeepFilterNet failed: {r_df.stderr or r_df.stdout}"})
                    return

                cleaned_bytes = cleaned_path.read_bytes()
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})
            return

        elapsed = time.perf_counter() - t0
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(cleaned_bytes)))
        self.send_header("X-Process-Seconds", f"{elapsed:.2f}")
        self.end_headers()
        self.wfile.write(cleaned_bytes)
        print(f"[DeepFilterNet3] Cleaned {orig_name} (atten={atten}dB, pf={use_pf}) in {elapsed:.2f}s")

    def _send_json(self, code: int, obj: dict):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> int:
    parser = argparse.ArgumentParser(description="W-Cut Voice Studio Local Server with DeepFilterNet3")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    df = find_deep_filter()
    print(f"=== W-Cut Voice Studio Server ===")
    print(f"URL:           http://{args.host}:{args.port}/Voice-Studio.html")
    print(f"DeepFilterNet: {df if df else 'NOT FOUND'}")
    print("กด Ctrl+C เพื่อปิดเซิร์ฟเวอร์")

    with ReusableTCPServer((args.host, args.port), VoiceStudioHandler) as httpd:
        if not args.no_browser:
            url = f"http://{args.host}:{args.port}/Voice-Studio.html"
            threading.Timer(0.6, lambda: webbrowser.open(url)).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nServer stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
