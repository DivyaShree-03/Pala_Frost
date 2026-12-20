"""Verify the redesigned Phase 3 APK on a running Android emulator and capture 6 screenshots."""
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


def find_node_center(
    xml_str: str,
    *,
    exact_text: str | None = None,
    text_contains: str | None = None,
    content_desc: str | None = None,
    resource_id: str | None = None,
) -> tuple[int, int] | None:
    try:
        root = ET.fromstring(xml_str)
    except ET.ParseError:
        return None
    for n in root.iter("node"):
        txt = n.attrib.get("text", "")
        desc = n.attrib.get("content-desc", "")
        rid = n.attrib.get("resource-id", "")
        ok = False
        if exact_text is not None and txt.strip() == exact_text:
            ok = True
        if text_contains and text_contains in txt:
            ok = True
        if content_desc and content_desc in desc:
            ok = True
        if resource_id and resource_id == rid:
            ok = True
        if ok:
            m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.attrib.get("bounds", ""))
            if m:
                x1, y1, x2, y2 = map(int, m.groups())
                return ((x1 + x2) // 2, (y1 + y2) // 2)
    return None


def tap_match(
    serial: str,
    xml_str: str,
    *,
    exact_text: str | None = None,
    text_contains: str | None = None,
    content_desc: str | None = None,
    resource_id: str | None = None,
    wait_s: float = 1.8,
) -> bool:
    pt = find_node_center(
        xml_str,
        exact_text=exact_text,
        text_contains=text_contains,
        content_desc=content_desc,
        resource_id=resource_id,
    )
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


def set_geo_fix(serial: str, lon: float, lat: float) -> None:
    adb_run(serial, "emu", "geo", "fix", f"{lon:.6f}", f"{lat:.6f}", check=False)
    time.sleep(1.5)


def main() -> int:
    if not APK_PATH.is_file():
        raise RuntimeError(f"Missing debug APK at {APK_PATH}")

    cloud_mode = "--cloud" in sys.argv[1:]
    pos_args = [a for a in sys.argv[1:] if a != "--cloud"]
    serial = pos_args[0] if pos_args else detect_emulator()
    boot = adb_run(serial, "shell", "getprop", "sys.boot_completed").stdout.strip()
    if boot != "1":
        raise RuntimeError(f"Device {serial} sys.boot_completed={boot!r}")

    adb_run(serial, "shell", "input", "keyevent", "KEYCODE_WAKEUP", check=False)
    adb_run(serial, "shell", "wm", "dismiss-keyguard", check=False)

    proc: subprocess.Popen[str] | None = None
    tmp_ctx = tempfile.TemporaryDirectory()
    try:
        tmp = tmp_ctx.name
        if not cloud_mode:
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
            time.sleep(3)
            adb_run(serial, "reverse", "tcp:8000", "tcp:8000")
        else:
            # Ensure local backend port forwarding is completely removed so only AWS HTTPS works
            adb_run(serial, "reverse", "--remove-all", check=False)
            print("Cloud mode active: local uvicorn disabled, adb reverse removed.")

        try:
            adb_run(serial, "install", "-r", str(APK_PATH))

            # 0. Fresh offline startup -> all 6 locations selectable -> Churu Insights offline fallback -> reconnect
            adb_run(serial, "shell", "cmd", "connectivity", "airplane-mode", "enable", check=False)
            adb_run(serial, "shell", "pm", "clear", "in.pala.v2", check=False)
            time.sleep(2.0)
            adb_run(serial, "shell", "am", "start", "-W", "-n", "in.pala.v2/.MainActivity")
            time.sleep(4.5)
            xml_off_0 = dump_ui_xml(serial)
            for _ in range(4):
                if "Use my location" in xml_off_0:
                    break
                time.sleep(1.5)
                xml_off_0 = dump_ui_xml(serial)
            tap_match(serial, xml_off_0, text_contains="Choose a Rajasthan area", wait_s=1.5)
            xml_off_dd = dump_ui_xml(serial)
            expected_six = ["Churu", "Bharatpur", "Fatehpur", "Harsawa Bara", "Jhunjhunu", "Nagaur"]
            offline_six_present = all(name in xml_off_dd for name in expected_six)
            screencap(serial, SHOT_DIR / "00a_offline_dropdown.png")
            tap_match(serial, xml_off_dd, exact_text="Churu", wait_s=3.0)
            xml_off_home = dump_ui_xml(serial)
            offline_home_err = "Cannot reach weather service" in xml_off_home and "Retry" in xml_off_home
            tap_match(serial, xml_off_home, text_contains="Insights", wait_s=2.0)
            xml_off_ins = dump_ui_xml(serial)
            offline_insights_ok = (
                "not loaded locally yet" not in xml_off_ins
                and "CHURU" in xml_off_ins.upper()
                and ("Jan 12" in xml_off_ins or "JAN 12" in xml_off_ins or "January" in xml_off_ins)
            )
            screencap(serial, SHOT_DIR / "00b_offline_churu_insights.png")
            # Reconnect and confirm automatic/retry live AWS recovery
            adb_run(serial, "shell", "cmd", "connectivity", "airplane-mode", "disable", check=False)
            time.sleep(5.0)
            tap_match(serial, xml_off_ins, text_contains="Home", wait_s=2.5)
            xml_rec_home = dump_ui_xml(serial)
            if "Retry" in xml_rec_home:
                tap_match(serial, xml_rec_home, exact_text="Retry", wait_s=4.5)
                xml_rec_home = dump_ui_xml(serial)
            for _ in range(5):
                if "Current" in xml_rec_home or "forecast minimum" in xml_rec_home:
                    break
                time.sleep(2.0)
                xml_rec_home = dump_ui_xml(serial)
            reconnected_live_ok = ("Current" in xml_rec_home or "forecast minimum" in xml_rec_home)
            print(
                "0. Offline startup & reconnect:",
                "six_locations=", offline_six_present,
                "offline_err=", offline_home_err,
                "offline_insights_ok=", offline_insights_ok,
                "reconnected_live=", reconnected_live_ok,
            )

            # Reset clean app state for standard fresh online demo flow
            adb_run(serial, "shell", "pm", "clear", "in.pala.v2", check=False)
            # Set Churu coordinates on emulator before launch (lon lat order)
            set_geo_fix(serial, 74.9167, 28.2500)
            adb_run(serial, "shell", "am", "start", "-W", "-n", "in.pala.v2/.MainActivity")
            time.sleep(5)

            # Wait up to 8s for WebView DOM to finish hydrating
            xml_1 = dump_ui_xml(serial)
            for _ in range(4):
                if "Use my location" in xml_1:
                    break
                time.sleep(2.0)
                xml_1 = dump_ui_xml(serial)
            screencap(serial, SHOT_DIR / "01_initial_gps_home.png")
            print("1. Initial home captured, bytes=", len(xml_1))

            # Test runtime permission deny -> error feedback -> grant -> Churu suggestion
            tapped_use_loc = tap_match(serial, xml_1, text_contains="Use my location", wait_s=2.0)
            print("Tapped Use my location (deny test):", tapped_use_loc)
            xml_perm1 = dump_ui_xml(serial)
            denied_ok = tap_match(
                serial,
                xml_perm1,
                resource_id="com.android.permissioncontroller:id/permission_deny_button",
                text_contains="Don",
                wait_s=2.0,
            )
            xml_after_deny = dump_ui_xml(serial)
            print("GPS permission denied check:", denied_ok, "denied banner shown:", "denied" in xml_after_deny.lower())

            # Re-tap Use my location and allow foreground GPS permission
            tap_match(serial, xml_after_deny, text_contains="Use my location", wait_s=2.0)
            xml_perm2 = dump_ui_xml(serial)
            allowed_ok = tap_match(
                serial,
                xml_perm2,
                resource_id="com.android.permissioncontroller:id/permission_allow_foreground_only_button",
                text_contains="While using",
                wait_s=4.5,
            )
            print("GPS permission granted:", allowed_ok)
            set_geo_fix(serial, 74.9167, 28.2500)
            xml_suggest = dump_ui_xml(serial)
            for _ in range(8):
                if "Confirm Churu" in xml_suggest or "Use my location" in xml_suggest:
                    break
                time.sleep(2.0)
                xml_suggest = dump_ui_xml(serial)
            if "Confirm Churu" not in xml_suggest:
                # One retry if first GPS fix took >1s after permission grant
                set_geo_fix(serial, 74.9167, 28.2500)
                tap_match(serial, xml_suggest, text_contains="Use my location", wait_s=4.5)
                xml_suggest = dump_ui_xml(serial)
                for _ in range(8):
                    if "Confirm Churu" in xml_suggest:
                        break
                    time.sleep(2.0)
                    xml_suggest = dump_ui_xml(serial)
            confirmed_churu = tap_match(serial, xml_suggest, exact_text="Confirm Churu", wait_s=3.5)
            print("Confirmed Churu suggestion:", confirmed_churu)

            # 2. Selected Location Home (Churu live weather + assessment)
            xml_2 = dump_ui_xml(serial)
            for _ in range(8):
                if "Fetching live weather" not in xml_2 and ("Current" in xml_2 or "forecast minimum" in xml_2):
                    break
                time.sleep(2.0)
                xml_2 = dump_ui_xml(serial)
            screencap(serial, SHOT_DIR / "02_selected_location_home.png")
            print("2. Selected location home captured, bytes=", len(xml_2), "has current:", "Current" in xml_2)

            # Test central Listen button on Home
            tapped_listen = tap_match(serial, xml_2, text_contains="Listen", content_desc="Listen", wait_s=1.5)
            print("Central Listen tapped:", tapped_listen)

            # 3. Switch to Hindi and capture Hindi Home
            tap_match(serial, xml_2, text_contains="हिंदी", wait_s=2.0)
            xml_3 = dump_ui_xml(serial)
            tap_match(serial, xml_3, text_contains="सुनें", content_desc="सुनें", wait_s=1.5)
            xml_3_after = dump_ui_xml(serial)
            screencap(serial, SHOT_DIR / "03_hindi_home.png")
            print("3. Hindi home captured, bytes=", len(xml_3_after))

            # Switch back to EN for English screenshots of Research, Market, Alerts
            tap_match(serial, xml_3_after, text_contains="EN", wait_s=1.5)
            xml_en = dump_ui_xml(serial)

            # 4. Research / Insights
            tap_match(serial, xml_en, text_contains="Insights", wait_s=2.5)
            screencap(serial, SHOT_DIR / "04_research.png")
            print("4. Research captured")

            # 5. Market (with live AGMARKNET key from backend/.env if configured)
            xml_4 = dump_ui_xml(serial)
            tap_match(serial, xml_4, text_contains="Market", wait_s=4.5)
            xml_5 = dump_ui_xml(serial)
            has_live_inr = "₹" in xml_5
            has_retry = "Retry" in xml_5
            if has_retry:
                tap_match(serial, xml_5, exact_text="Retry", wait_s=2.5)
                xml_5 = dump_ui_xml(serial)
            screencap(serial, SHOT_DIR / "05_market.png")
            print("5. Market captured, live_inr=", has_live_inr, "retry_visible=", has_retry, "status len=", len(xml_5))

            # 6. Alerts (opened via header Alert Bell) + WorkManager Opt-In + Notification Permission Deny/Allow
            tapped_bell = tap_match(serial, xml_5, content_desc="Alerts", wait_s=2.5)
            xml_6 = dump_ui_xml(serial)
            no_dev_buttons = ("Load Jan 12" not in xml_6) and ("Add Test Entry" not in xml_6)

            # Test POST_NOTIFICATIONS permission denial -> toggle stays Off -> grant -> WorkManager scheduled
            notif_denied_shown = False
            notif_enabled_ok = False
            if tap_match(serial, xml_6, exact_text="Off", wait_s=2.0):
                xml_np1 = dump_ui_xml(serial)
                tap_match(
                    serial,
                    xml_np1,
                    resource_id="com.android.permissioncontroller:id/permission_deny_button",
                    text_contains="Don",
                    wait_s=2.0,
                )
                xml_after_np_deny = dump_ui_xml(serial)
                notif_denied_shown = "denied" in xml_after_np_deny.lower()
                if tap_match(serial, xml_after_np_deny, exact_text="Off", wait_s=2.0):
                    xml_np2 = dump_ui_xml(serial)
                    tap_match(
                        serial,
                        xml_np2,
                        exact_text="Allow",
                        wait_s=2.5,
                    )
                    xml_after_np_allow = dump_ui_xml(serial)
                    notif_enabled_ok = ">On<" in xml_after_np_allow or 'text="On"' in xml_after_np_allow

            jobs_out = adb_run(serial, "shell", "dumpsys", "jobscheduler", check=False).stdout
            wm_scheduled = "in.pala.v2" in jobs_out and "SystemJobService" in jobs_out
            xml_6_post_toggle = dump_ui_xml(serial)
            # Test on-device Mark read toggle if an informational entry exists
            toggled_read = tap_match(serial, xml_6_post_toggle, exact_text="Mark read", wait_s=1.2)
            # Tap central Listen button while on Alerts
            tap_match(serial, xml_6_post_toggle, exact_text="Listen", wait_s=1.5)
            screencap(serial, SHOT_DIR / "06_alerts.png")
            print(
                "6. Alerts captured, bell=", tapped_bell,
                "informational_shown=", "Informational update" in xml_6,
                "no_dev_buttons=", no_dev_buttons,
                "notif_denied_ok=", notif_denied_shown,
                "notif_enabled_ok=", notif_enabled_ok,
                "wm_scheduled=", wm_scheduled,
                "toggled_read=", toggled_read,
            )

            # 6b. Test private persistence across force-stop & restart + isolated debug notification tap -> opens Alerts
            adb_run(serial, "shell", "am", "force-stop", "in.pala.v2")
            adb_run(serial, "shell", "am", "start", "-W", "-n", "in.pala.v2/.MainActivity")
            time.sleep(3.0)
            xml_restarted = dump_ui_xml(serial)
            for _ in range(4):
                if "Churu" in xml_restarted:
                    break
                time.sleep(1.5)
                xml_restarted = dump_ui_xml(serial)
            persisted_churu = "Churu" in xml_restarted
            # Trigger clearly labelled isolated debug cold notification (never affects LIVE data)
            adb_run(serial, "shell", "am", "start", "-n", "in.pala.v2/.MainActivity", "--ez", "debug_cold_demo", "true")
            time.sleep(1.5)
            adb_run(serial, "shell", "cmd", "statusbar", "expand-notifications", check=False)
            time.sleep(1.5)
            xml_shade = dump_ui_xml(serial)
            screencap(serial, SHOT_DIR / "09_debug_notification_shade.png")
            tapped_notif = tap_match(serial, xml_shade, text_contains="DEBUG DEMO", wait_s=3.0)
            if not tapped_notif:
                adb_run(serial, "shell", "cmd", "statusbar", "collapse", check=False)
                time.sleep(1.0)
            xml_from_notif = dump_ui_xml(serial)
            opened_alerts_from_notif = "Informational update" in xml_from_notif
            screencap(serial, SHOT_DIR / "10_opened_from_notification.png")
            print(
                "6b. Restart & notification tap:",
                "persisted_churu=", persisted_churu,
                "tapped_debug_notif=", tapped_notif,
                "opened_alerts=", opened_alerts_from_notif,
            )

            # 6c. Test airplane mode offline safety briefly
            adb_run(serial, "shell", "cmd", "connectivity", "airplane-mode", "enable", check=False)
            time.sleep(2.0)
            adb_run(serial, "shell", "cmd", "connectivity", "airplane-mode", "disable", check=False)
            time.sleep(3.0)

            # 7. Switch manually to Harsawa Bara -> verify Home, Research (unavailable + Churu case link)
            xml_pre_hb = dump_ui_xml(serial)
            tapped_home = tap_match(serial, xml_pre_hb, exact_text="Home", wait_s=2.5)
            xml_home_again = dump_ui_xml(serial)
            for _ in range(4):
                if "Change location" in xml_home_again:
                    break
                if "Back" in xml_home_again and "Alerts" in xml_home_again:
                    tap_match(serial, xml_home_again, exact_text="Back", wait_s=1.5)
                else:
                    time.sleep(1.5)
                xml_home_again = dump_ui_xml(serial)
            tapped_change = tap_match(serial, xml_home_again, text_contains="Change location", wait_s=2.0)
            xml_reset = dump_ui_xml(serial)
            # Select Harsawa Bara from manual dropdown
            tap_match(serial, xml_reset, text_contains="Choose a Rajasthan area", wait_s=1.5)
            xml_dropdown = dump_ui_xml(serial)
            tapped_hb = tap_match(serial, xml_dropdown, exact_text="Harsawa Bara", wait_s=4.5)
            xml_hb_home = dump_ui_xml(serial)
            for _ in range(4):
                if "Frost assessment unavailable" in xml_hb_home:
                    break
                time.sleep(2.0)
                xml_hb_home = dump_ui_xml(serial)
            print(
                "7a. Harsawa Bara Home:",
                "selected=", tapped_hb,
                "unavailable_shown=", "Frost assessment unavailable" in xml_hb_home,
            )

            # Insights for Harsawa Bara -> honest unavailable + optional Churu link
            tap_match(serial, xml_hb_home, exact_text="Insights", wait_s=2.0)
            xml_hb_research = dump_ui_xml(serial)
            screencap(serial, SHOT_DIR / "08_harsawa_research.png")
            has_case_link = "View Churu research case study" in xml_hb_research
            print("7b. Harsawa Bara Research:", "unavail=", "Historical validation unavailable" in xml_hb_research, "churu_link=", has_case_link)

            # Test unsupported GPS location (Delhi: 28.6139N, 77.2090E)
            tap_match(serial, xml_hb_research, exact_text="Home", wait_s=1.5)
            xml_hb_back = dump_ui_xml(serial)
            tap_match(serial, xml_hb_back, exact_text="Change location", wait_s=1.5)
            set_geo_fix(serial, 77.2090, 28.6139)
            set_geo_fix(serial, 77.2090, 28.6139)
            xml_reset_delhi = dump_ui_xml(serial)
            tapped_use_delhi = tap_match(serial, xml_reset_delhi, exact_text="Use my location", wait_s=3.0)
            xml_unsupported = dump_ui_xml(serial)
            for _ in range(5):
                if "Checking GPS" not in xml_unsupported:
                    break
                time.sleep(2.0)
                xml_unsupported = dump_ui_xml(serial)
            screencap(serial, SHOT_DIR / "07_unsupported_gps_weather.png")
            print(
                "8. Unsupported GPS weather captured:",
                "home=", tapped_home,
                "change=", tapped_change,
                "use_delhi=", tapped_use_delhi,
                "unavailable_shown=", "Frost assessment unavailable" in xml_unsupported,
                "churu_suggested=", "Confirm Churu" in xml_unsupported,
            )

        finally:
            adb_run(serial, "reverse", "--remove-all", check=False)
            if proc is not None:
                proc.terminate()
                try:
                    out, _ = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    out, _ = proc.communicate()
                print("--- uvicorn log ---")
                print(out)
    finally:
        tmp_ctx.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
