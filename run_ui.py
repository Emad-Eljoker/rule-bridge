"""
تشغيل واجهة الاستخدام.

الواجهة ملفات ثابتة (HTML/CSS/JS) وبتتكلم مع الـ API عن طريق HTTP بس،
ومبتقراش قاعدة البيانات ولا بتستورد أي كود منها.

    python run_ui.py
"""

from __future__ import annotations

import argparse
import ctypes
import functools
import http.server
import os
import socket
import sys
from pathlib import Path

UI_DIR = Path(__file__).resolve().parent / "ui"


def _setup_console(title: str) -> None:
    try:
        sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass
    if os.name == "nt":
        try:
            ctypes.windll.kernel32.SetConsoleTitleW(title)
        except Exception:
            pass


def local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".webmanifest": "application/manifest+json",
        ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".html": "text/html; charset=utf-8",
        ".svg": "image/svg+xml",
        ".ttf": "font/ttf",
        ".png": "image/png",
    }

    def end_headers(self) -> None:  # noqa: D102
        # ملفات الواجهة تتحدث فورًا أثناء التطوير
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:  # هدوء في الطرفية
        return


def main() -> None:
    _setup_console("RULE BRIDGE UI")
    parser = argparse.ArgumentParser(description="Start RULE BRIDGE Web UI server")
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args()

    handler = functools.partial(Handler, directory=str(UI_DIR))
    with http.server.ThreadingHTTPServer(("0.0.0.0", args.port), handler) as httpd:
        print("=" * 62)
        print("  RULE BRIDGE - Web UI")
        print(f"  PC    : http://127.0.0.1:{args.port}")
        print(f"  Mobile: http://{local_ip()}:{args.port}")
        print("  (Requires RULE BRIDGE API running on port 8000)")
        print("=" * 62)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
