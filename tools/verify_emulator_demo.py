"""Verify the redesigned Phase 3 APK on a running Android emulator and capture 6 screen shots."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APK_PATH = ROOT / "frontend" / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
SHOT_DIR = ROOT / "evidence" / "screenshots"


def adb_run(serial: str, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["adb", "-s", serial, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
    )


def screencap(serial: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    raw = subprocess.check_output(["adb", "-s", serial, "exec-out", "screencap", "-p"])
    dest.write_bytes(raw)


def dump_ui_xml(serial: str) -> str:
    adb_run(serial, "shell", "uiautomator", "dump", "/sdcard/pala_ui.xml", check=False)
    return adb_run(serial, "shell", "cat", "/sdcard/pala_ui.xml", check=False).stdout


def find_node_center(xml_str: str, *, text_contains: str | None = None, content_desc: str | None = None) -> tuple[int, int] | None:
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError:
        return None
    for n in root.iter("node"):
        txt = n.attrib.get("text", "")
        desc = n.attrib.get("content-desc", "")
        ok = False
        if text_contains and text_contains in txt:
            ok = True
        if content_desc and content_desc in desc:
            ok = True
        if ok:
            m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.attrib.get("bounds", ""))
            if m:
                x1, y1, x2, y2 = map(int, m.groups())
                return ((x1 + x2) // 2, (y1 + y2) // 2)
    return None


def tap_match(serial: str, xml_str: str, *, text_contains: str | None = None, content_desc: str | None = None, wait_s: float = 1.8) -> bool:
    pt = find_node_center(xml_str, text_contains=text_contains, content_desc=content_desc)
    if not pt:
        return False
    adb_run(serial, "shell", "input", "tap", str(pt[0]), str(pt[1]), check=False)
    time.sleep(wait_s)
    return True


def detect_emulator() -> str:
    out = subprocess.check_output(["adb", "devices"], text=True, encoding="utf-8", errors="replace")
    for line in out.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1] == "device":
            return parts[0]
    raise RuntimeError("No online Android emulator or device found.")


def main() -> int:
    if not APK_PATH.is_file():
        raise RuntimeError(f"Missing debug APK at {APK_PATH}")

    serial = sys.argv[1] if len(sys.argv) > 1 else detect_emulator()
    boot = adb_run(serial, "shell", "getprop", "sys.boot_completed").stdout.strip()
    if boot != "1":
        raise RuntimeError(f"Device {serial} sys.boot_completed={boot!r}")

    # Wake and dismiss lockscreen before launching app
    adb_run(serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP", check=False)
    adb_run(serial, "shell", "wm", "dismiss-keyguard", check=False)

    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ.copy()
        env["PALA_DB_PATH"] = str(Path(tmp) / "emu_verify.sqlite3")
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--app-dir",
                "backend",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        try:
            time.sleep(3)
            adb_run(serial, "reverse", "tcp:8000", "tcp:8000")
            adb_run(serial, "install", "-r", str(APK_PATH))
            adb_run(serial, "shell", "pm", "grant", "in.pala.v2", "android.permission.ACCESS_FINE_LOCATION", check=False)
            adb_run(serial, "shell", "am", "force-stop", "in.pala.v2")
            adb_run(serial, "shell", "am", "start", "-W", "-n", "in.pala.v2/.MainActivity")
            time.sleep(5)

            # 1. Initial GPS Home
            xml_1 = dump_ui_xml(serial)
            screencap(serial, SHOT_DIR / "01_initial_gps_home.png")
            print("1. Initial home captured, bytes=", len(xml_1))

            # Tap Historical Example (Jan 12) or scroll down if needed
            if not tap_match(serial, xml_1, text_contains="View Jan 12 Historical Example", wait_s=2.5):
                adb_run(serial, "shell", "input", "swipe", "540", "1600", "540", "900", "300", check=False)
                time.sleep(1.0)
                xml_1b = dump_ui_xml(serial)
                tap_match(serial, xml_1b, text_contains="View Jan 12 Historical Example", wait_s=2.5)

            # 2. Selected Location Home (Churu confirmed, Jan 12 historical case)
            xml_2 = dump_ui_xml(serial)
            screencap(serial, SHOT_DIR / "02_selected_location_home.png")
            print("2. Selected location home captured, bytes=", len(xml_2))

            # Test central Listen button
            tapped_listen = tap_match(serial, xml_2, text_contains="Listen", content_desc="Listen", wait_s=1.5)
            print("Central Listen tapped:", tapped_listen)

            # 3. Switch to Hindi and capture Hindi Home
            tap_match(serial, xml_2, text_contains="हिंदी", wait_s=1.8)
            xml_3 = dump_ui_xml(serial)
            # Test Hindi सुनें button too
            tap_match(serial, xml_3, text_contains="सुनें", content_desc="सुनें", wait_s=1.5)
            xml_3_after = dump_ui_xml(serial)
            screencap(serial, SHOT_DIR / "03_hindi_home.png")
            print("3. Hindi home captured, bytes=", len(xml_3_after))

            # Switch back to EN for English screenshots of Research, Market, Alerts
            tap_match(serial, xml_3_after, text_contains="EN", wait_s=1.2)
            xml_en = dump_ui_xml(serial)

            # 4. Research / Insights
            tap_match(serial, xml_en, text_contains="Insights", wait_s=2.0)
            screencap(serial, SHOT_DIR / "04_research.png")
            print("4. Research captured")

            # 5. Market
            xml_4 = dump_ui_xml(serial)
            tap_match(serial, xml_4, text_contains="Market", wait_s=2.5)
            screencap(serial, SHOT_DIR / "05_market.png")
            print("5. Market captured")

            # 6. Alerts (opened via header Alert Bell)
            xml_5 = dump_ui_xml(serial)
            tap_match(serial, xml_5, content_desc="Alerts", wait_s=2.0)
            screencap(serial, SHOT_DIR / "06_alerts.png")
            print("6. Alerts captured")

        finally:
            adb_run(serial, "reverse", "--remove-all", check=False)
            proc.terminate()
            try:
                out, _ = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                out, _ = proc.communicate()
            print("--- uvicorn log ---")
            print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
