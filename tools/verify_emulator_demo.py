"""Verify the Phase 3 debug APK on a running Android emulator via ADB reverse."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APK_PATH = ROOT / "frontend" / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"


def detect_emulator() -> str:
    out = subprocess.check_output(["adb", "devices"], text=True, encoding="utf-8", errors="replace")
    for line in out.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1] == "device":
            return parts[0]
    raise RuntimeError("No online Android emulator or device found in `adb devices`.")


def main() -> int:
    if not APK_PATH.is_file():
        raise RuntimeError(f"Missing debug APK at {APK_PATH}")

    serial = sys.argv[1] if len(sys.argv) > 1 else detect_emulator()
    boot = subprocess.check_output(
        ["adb", "-s", serial, "shell", "getprop", "sys.boot_completed"],
        text=True,
    ).strip()
    if boot != "1":
        raise RuntimeError(f"Device {serial} has sys.boot_completed={boot!r}")
    print(f"Using online emulator: {serial} (sys.boot_completed=1)")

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
            subprocess.run(["adb", "-s", serial, "reverse", "tcp:8000", "tcp:8000"], check=True)
            subprocess.run(["adb", "-s", serial, "install", "-r", str(APK_PATH)], check=True)
            subprocess.run(
                ["adb", "-s", serial, "shell", "pm", "grant", "in.pala.v2", "android.permission.ACCESS_FINE_LOCATION"],
                check=False,
            )
            subprocess.run(["adb", "-s", serial, "shell", "am", "force-stop", "in.pala.v2"], check=True)
            subprocess.run(
                ["adb", "-s", serial, "shell", "am", "start", "-W", "-n", "in.pala.v2/.MainActivity"],
                check=True,
            )
            time.sleep(7)
            subprocess.run(["adb", "-s", serial, "shell", "uiautomator", "dump", "/sdcard/pala_ui.xml"], check=False)
            ui_xml = subprocess.run(
                ["adb", "-s", serial, "shell", "cat", "/sdcard/pala_ui.xml"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            ).stdout
            (ROOT / "evidence" / "emulator_phase3_ui.xml").write_text(ui_xml, encoding="utf-8")
            print(f"Captured English UI hierarchy bytes: {len(ui_xml)}")

            # Find center coordinates of 'Listen' and 'हिंदी' buttons and tap them cleanly
            import re, xml.etree.ElementTree as ET
            def find_center(xml_str: str, needle: str) -> tuple[int, int] | None:
                root = ET.fromstring(xml_str)
                for n in root.iter("node"):
                    txt = n.attrib.get("text", "")
                    if needle in txt:
                        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.attrib.get("bounds", ""))
                        if m:
                            x1, y1, x2, y2 = map(int, m.groups())
                            return ((x1 + x2) // 2, (y1 + y2) // 2)
                return None

            listen_pt = find_center(ui_xml, "Listen")
            if listen_pt:
                subprocess.run(["adb", "-s", serial, "shell", "input", "tap", str(listen_pt[0]), str(listen_pt[1])], check=False)
                time.sleep(2)
            hindi_pt = find_center(ui_xml, "हिंदी")
            if hindi_pt:
                subprocess.run(["adb", "-s", serial, "shell", "input", "tap", str(hindi_pt[0]), str(hindi_pt[1])], check=False)
                time.sleep(2)
                subprocess.run(["adb", "-s", serial, "shell", "uiautomator", "dump", "/sdcard/pala_hi_ui.xml"], check=False)
                hi_xml = subprocess.run(
                    ["adb", "-s", serial, "shell", "cat", "/sdcard/pala_hi_ui.xml"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                ).stdout
                sunen_pt = find_center(hi_xml, "सुनें")
                if sunen_pt:
                    subprocess.run(["adb", "-s", serial, "shell", "input", "tap", str(sunen_pt[0]), str(sunen_pt[1])], check=False)
                    time.sleep(2)
                    subprocess.run(["adb", "-s", serial, "shell", "uiautomator", "dump", "/sdcard/pala_hi_ui.xml"], check=False)
                    hi_xml = subprocess.run(
                        ["adb", "-s", serial, "shell", "cat", "/sdcard/pala_hi_ui.xml"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                    ).stdout
                (ROOT / "evidence" / "emulator_phase3_hindi_ui.xml").write_text(hi_xml, encoding="utf-8")
                print(f"Captured Hindi UI hierarchy bytes: {len(hi_xml)}")
        finally:
            subprocess.run(["adb", "-s", serial, "reverse", "--remove-all"], check=False)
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
