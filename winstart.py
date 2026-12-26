"""
تشغيل RULE BRIDGE كله بأمر واحد.

بيشتغل على ويندوز (وبيشتغل على ماك ولينكس برضه):

    python winstart.py

اللي بيعمله بالترتيب:
1. يتأكد إن الـ API شغال، ولو مش شغال بيشغّله في نافذة لوحده.
2. لو قاعدة البيانات فاضية، يحمّل البيانات التجريبية عن طريق الـ API.
3. يشغّل الواجهة في نافذة تانية.
4. يفتح المتصفح، ويطبع عنوان الموبايل على نفس الشبكة.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable
API_PORT = 8000
UI_PORT = 8501

try:  # عشان أي طبع عربي ما يوقفش البرنامج على كونسول مش بيدعمه
    sys.stdout.reconfigure(errors="replace")  # type: ignore[attr-defined]
except Exception:
    pass


def api_url(path: str) -> str:
    return f"http://127.0.0.1:{API_PORT}{path}"


def api_json(path: str, timeout: float = 3.0) -> dict:
    with urllib.request.urlopen(api_url(path), timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def api_up() -> bool:
    try:
        api_json("/api/health", timeout=2)
        return True
    except Exception:
        return False


def api_supports_guide() -> bool:
    try:
        api_json("/api/guide/domains", timeout=2)
        api_json("/api/sources/portals", timeout=2)
        api_json("/api/guide/smart-search?q=test", timeout=2)
        api_json("/api/careers", timeout=2)
        api_json("/api/careers/meta", timeout=2)
        api_json("/api/jobs", timeout=2)
        api_json("/api/exams/catalog", timeout=2)
        api_json("/api/dashboard", timeout=2)
        return True
    except Exception:
        return False


def port_busy(port: int) -> bool:
    """فيه حاجة بتسمع على البورت؟ (مش بالضرورة RULE BRIDGE)"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def wait_for_api(seconds: int = 90) -> bool:
    print("Waiting for the API ...")
    deadline = time.time() + seconds
    while time.time() < deadline:
        if api_up():
            print("  API is up.")
            return True
        time.sleep(1)
    return False


def spawn(args: list[str], title: str) -> subprocess.Popen:
    """بيفتح العملية في نافذة منفصلة على ويندوز، وعادية على باقي الأنظمة."""
    kwargs: dict = {"cwd": str(ROOT)}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    else:
        kwargs["start_new_session"] = True
    print(f"  starting: {title}")
    return subprocess.Popen([PY] + args, **kwargs)


def lan_addresses() -> list[str]:
    """عناوين الجهاز على الشبكة، مرتبة: 192.168 الأول وبعده 10 وبعده 172."""
    found: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            found.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = info[4][0]
            if address not in found:
                found.append(address)
    except OSError:
        pass

    def rank(address: str) -> int:
        if address.startswith("192.168."):
            return 0
        if address.startswith("10."):
            return 1
        if address.startswith("172."):
            return 2
        return 3

    clean = [
        address
        for address in found
        if not address.startswith("127.")
        and not address.startswith("169.254.")
        and address != "0.0.0.0"
    ]
    return sorted(clean, key=rank)


def seed_if_empty() -> None:
    try:
        stats = api_json("/api/stats")
    except Exception as error:  # noqa: BLE001
        print(f"  could not read the stats: {error}")
        return
    if stats.get("rules_total"):
        print(f"  data ready: {stats['rules_total']} rules.")
        return
    print("  the database is empty, loading the sample data ...")
    result = subprocess.run([PY, "seed.py"], cwd=str(ROOT))
    if result.returncode != 0:
        print("  loading the sample data failed. You can run:  python seed.py")
    else:
        print("  sample data loaded.")


def ui_up() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{UI_PORT}/index.html", timeout=2) as response:
            body = response.read(512).decode("utf-8", errors="ignore")
            return "RULE BRIDGE" in body
    except Exception:
        return False


def wait_for_ui(seconds: int = 30) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if ui_up():
            return True
        time.sleep(1)
    return False


def main() -> int:
    if api_up():
        if not api_supports_guide():
            print("An older version of RULE BRIDGE API is still running on port 8000.")
            print("Close the old 'RULE BRIDGE API' window, then run START-RULE-BRIDGE.bat again.")
            return 1
        print("The API is already running.")
    else:
        if port_busy(API_PORT):
            print(f"Port {API_PORT} is already used by another program.")
            print("Close it, then run START-RULE-BRIDGE.bat again.")
            return 1
        spawn(["run_api.py"], "RULE BRIDGE API")
        if not wait_for_api():
            print(f"The API did not answer on port {API_PORT}.")
            print("Open the window titled RULE BRIDGE API and read the message there.")
            return 1

    seed_if_empty()

    if ui_up():
        print("The UI is already running.")
    else:
        if port_busy(UI_PORT):
            print(f"Port {UI_PORT} is already used by another program.")
            print("Close it, then run START-RULE-BRIDGE.bat again.")
            return 1
        spawn(["run_ui.py"], "RULE BRIDGE UI")
        wait_for_ui()

    local = f"http://127.0.0.1:{UI_PORT}/"
    addresses = lan_addresses()
    phone = f"http://{addresses[0]}:{UI_PORT}/" if addresses else ""

    print("")
    print("=" * 62)
    print("  RULE BRIDGE is running.")
    print(f"  PC Web : {local}")
    if phone:
        print(f"  Phone  : {phone}")
        print(f"  API    : http://{addresses[0]}:{API_PORT}")
    print("=" * 62)
    if phone:
        print("  Open the Phone address in your phone browser (or use the API")
        print("  address inside the Android app) on the same Wi-Fi network.")
        if len(addresses) > 1:
            others = ", ".join(addresses[1:4])
            print(f"  If that IP does not connect, try: {others}")
        print("  If blocked, allow Python through Windows Firewall (Private).")
    print("  To stop: close the two windows RULE BRIDGE API and RULE BRIDGE UI.")
    print("=" * 62)

    try:
        webbrowser.open(local)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
