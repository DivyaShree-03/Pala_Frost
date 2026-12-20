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


if __name__ == "__main__":
    unittest.main()
