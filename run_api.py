"""
تشغيل الـ API.

    python run_api.py          عادي
    python run_api.py --dev    وضع التجربة (بيسمح بتصفير البيانات من seed.py)

بعد التشغيل:
    http://127.0.0.1:8000/docs      واجهة توثيق الـ API (OpenAPI)
    http://127.0.0.1:8000/api/health فحص سريع
"""

from __future__ import annotations

import argparse
import ctypes
import os
import socket
import sys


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
    """عنوان الجهاز على الشبكة المحلية، عشان الموبايل يقدر يفتح الواجهة."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def main() -> None:
    _setup_console("RULE BRIDGE API")
    parser = argparse.ArgumentParser(description="Start RULE BRIDGE API server")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--dev", action="store_true", help="Enable database reset endpoint for dev/testing")
    args = parser.parse_args()

    if args.dev:
        os.environ["RULEBRIDGE_ALLOW_RESET"] = "1"

    import uvicorn

    ip = local_ip()
    print("=" * 62)
    print("  RULE BRIDGE API")
    print(f"  Local Docs  : http://127.0.0.1:{args.port}/docs")
    print(f"  Local Health: http://127.0.0.1:{args.port}/api/health")
    print(f"  Mobile API  : http://{ip}:{args.port}")
    print("=" * 62)

    uvicorn.run("api.app:app", host="0.0.0.0", port=args.port, reload=False)


if __name__ == "__main__":
    main()
