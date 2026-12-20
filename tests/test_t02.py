"""T02 automated tests: GPS mapping boundaries, confirmation requirement, and manual fallback."""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import create_app  # noqa: E402
from app.weather.location import evaluate_gps_location  # noqa: E402


class T02LocationMappingTests(unittest.TestCase):
    def test_suggests_churu_only_with_confirmation_inside_10km_and_1km_accuracy(self) -> None:
        # Exact Churu station with 250 m accuracy -> suggest Churu, requires_confirmation=True, auto_assigned=False
        res = evaluate_gps_location(latitude=28.2500, longitude=74.9167, accuracy_m=250.0)
        self.assertEqual(res.status, "SUGGEST_CHURU")
        self.assertEqual(res.suggested_location_id, "churu_wmo_42170")
        self.assertTrue(res.requires_confirmation)
        self.assertFalse(res.auto_assigned)

        # ~9.2 km north of Churu with 600 m accuracy -> 9.8 km <= 10.0 km -> suggest Churu
        res_edge = evaluate_gps_location(latitude=28.3327, longitude=74.9167, accuracy_m=600.0)
        self.assertEqual(res_edge.status, "SUGGEST_CHURU")
        self.assertTrue(res_edge.requires_confirmation)

        # Same ~9.2 km north, but 950 m accuracy -> 9.2 + 0.95 = 10.15 km > 10.0 km -> UNSUPPORTED_AREA
        res_over = evaluate_gps_location(latitude=28.3327, longitude=74.9167, accuracy_m=950.0)
        self.assertEqual(res_over.status, "UNSUPPORTED_AREA")
        self.assertIsNone(res_over.suggested_location_id)
        self.assertFalse(res_over.auto_assigned)

    def test_poor_accuracy_invalid_and_unsupported_never_silently_map(self) -> None:
        # Accuracy > 1000 m at Churu center -> POOR_ACCURACY
        poor = evaluate_gps_location(latitude=28.2500, longitude=74.9167, accuracy_m=1001.0)
        self.assertEqual(poor.status, "POOR_ACCURACY")
        self.assertIsNone(poor.suggested_location_id)
        self.assertFalse(poor.auto_assigned)

        # Fatehpur (Sikar) ~28.7 km away -> UNSUPPORTED_AREA
        fatehpur = evaluate_gps_location(latitude=27.9946, longitude=74.9561, accuracy_m=50.0)
        self.assertEqual(fatehpur.status, "UNSUPPORTED_AREA")
        self.assertIsNone(fatehpur.suggested_location_id)

        # Missing / NaN / negative accuracy / invalid lat -> INVALID_COORDINATES
        for kwargs in (
            {"latitude": None, "longitude": 74.9, "accuracy_m": 100.0},
            {"latitude": 28.25, "longitude": 74.91, "accuracy_m": None},
            {"latitude": 28.25, "longitude": 74.91, "accuracy_m": -5.0},
            {"latitude": 95.0, "longitude": 74.91, "accuracy_m": 50.0},
            {"latitude": math.nan, "longitude": 74.91, "accuracy_m": 50.0},
        ):
            bad = evaluate_gps_location(**kwargs)  # type: ignore[arg-type]
            self.assertEqual(bad.status, "INVALID_COORDINATES")
            self.assertIsNone(bad.suggested_location_id)
            self.assertFalse(bad.auto_assigned)

    def test_api_locations_and_gps_endpoint(self) -> None:
        client = TestClient(create_app())
        locs = client.get("/api/locations")
        self.assertEqual(locs.status_code, 200)
        items = locs.json()["locations"]
        self.assertEqual(len(items), 6)
        self.assertEqual(
            [x["name"] for x in items],
            ["Churu", "Bharatpur", "Fatehpur", "Harsawa Bara", "Jhunjhunu", "Nagaur"],
        )
        by_id = {x["location_id"]: x for x in items}
        self.assertEqual(by_id["churu_wmo_42170"]["validation_status"], "preliminary_temp_only")
        for other_id in (
            "bharatpur_demo",
            "fatehpur_sikar_demo",
            "harsawa_bara_sikar_demo",
            "jhunjhunu_demo",
            "nagaur_demo",
        ):
            self.assertEqual(by_id[other_id]["validation_status"], "unvalidated")
            self.assertFalse(by_id[other_id]["has_historical_demo"])

        gps = client.post(
            "/api/locations/check-gps",
            json={"latitude": 28.2500, "longitude": 74.9167, "accuracy_m": 150.0},
        )
        self.assertEqual(gps.status_code, 200)
        self.assertEqual(gps.json()["status"], "SUGGEST_CHURU")
        self.assertTrue(gps.json()["requires_confirmation"])
        self.assertFalse(gps.json()["auto_assigned"])

    def test_gps_weather_pilot_weather_and_no_gps_persistence(self) -> None:
        import os
        import sqlite3
        import tempfile
        from unittest.mock import patch

        sample_point_weather = {
            "current_temperature_c": 16.4,
            "current_observed_time_utc": "2026-12-20T09:00:00Z",
            "tonight_min_temperature_c": 4.2,
            "night_window_ist": "2026-12-20 18:00 IST – 2026-12-21 08:00 IST",
            "model_id": "ecmwf_ifs025",
            "source_name": "Open-Meteo ECMWF IFS",
            "fetched_at_utc": "2026-12-20T09:01:00Z",
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "gps_privacy_check.sqlite3"
            with (
                patch.dict(os.environ, {"PALA_DB_PATH": str(db_file)}, clear=False),
                patch("app.main.fetch_open_meteo_point_weather", return_value=sample_point_weather),
            ):
                client = TestClient(create_app())

                # Unsupported area outside Churu -> local weather returned, frost assessment unavailable
                delhi = client.post(
                    "/api/weather/gps-weather",
                    json={"latitude": 28.6139, "longitude": 77.2090, "accuracy_m": 30.0},
                )
                self.assertEqual(delhi.status_code, 200)
                body = delhi.json()
                self.assertEqual(body["gps"]["status"], "UNSUPPORTED_AREA")
                self.assertFalse(body["assessment_available"])
                self.assertEqual(body["weather"]["current_temperature_c"], 16.4)
                self.assertEqual(body["weather"]["tonight_min_temperature_c"], 4.2)

                # Pilot live weather endpoint
                pilot = client.get("/api/weather/pilot/nagaur_demo/live")
                self.assertEqual(pilot.status_code, 200)
                self.assertFalse(pilot.json()["assessment_available"])
                self.assertEqual(pilot.json()["district"], "Nagaur")

                # Verify precise GPS coordinates (28.6139 / 77.2090) were NOT persisted to SQLite
                conn = sqlite3.connect(db_file)
                try:
                    tables = [
                        row[0]
                        for row in conn.execute(
                            "SELECT name FROM sqlite_master WHERE type='table'"
                        ).fetchall()
                    ]
                    for tbl in tables:
                        rows = conn.execute(f'SELECT * FROM "{tbl}"').fetchall()
                        joined = repr(rows)
                        self.assertNotIn("28.6139", joined)
                        self.assertNotIn("77.209", joined)
                finally:
                    conn.close()


if __name__ == "__main__":
    unittest.main()
